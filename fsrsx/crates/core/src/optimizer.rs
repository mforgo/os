//! Cost-based optimizer (design §2.7).
//!
//! Extensions are experimental until validated (design §2.11).

use crate::params::{PARAM_COUNT, clamp_params};
use crate::scheduler::{Fsrs6Scheduler, Scheduler};
use crate::types::{CardState, CardStateKind, Review, ReviewInput};

/// Configuration for the optimizer.
#[derive(Debug, Clone, PartialEq)]
pub struct OptimizerConfig {
    /// Maximum number of optimization iterations.
    pub max_iterations: usize,
    /// Convergence tolerance (relative improvement).
    pub tolerance: f64,
    /// Learning rate for gradient-based optimization.
    pub learning_rate: f64,
    /// Minimum number of review-state reviews required.
    pub min_reviews: usize,
    /// Epsilon for guardrail: reject if cost(new) >= cost(incumbent)*(1+eps).
    pub eps: f64,
    /// Cost weight for lapses.
    pub weight_lapses: f64,
    /// Cost weight for total time in milliseconds.
    pub weight_time_ms: f64,
    /// Cost weight for intervals.
    pub weight_intervals: f64,
}

impl Default for OptimizerConfig {
    fn default() -> Self {
        Self {
            max_iterations: 100,
            tolerance: 1e-4,
            learning_rate: 1e-3,
            min_reviews: 400,
            eps: 0.01,
            weight_lapses: 1.0,
            weight_time_ms: 0.0,
            weight_intervals: 0.0,
        }
    }
}

/// Replay entry for building training sequences.
#[derive(Debug, Clone, PartialEq)]
pub struct ReplayEntry {
    /// Card state before review.
    pub card_state: CardState,
    /// Review applied.
    pub review: Review,
}

/// Replay sequence per card (ordered by review_time).
#[derive(Debug, Clone, PartialEq)]
pub struct ReplaySequence {
    /// Card id.
    pub card_id: i64,
    /// Entries in order.
    pub entries: Vec<ReplayEntry>,
}

/// Optimization result.
#[derive(Debug, Clone, PartialEq)]
pub struct OptimizationResult {
    /// Optimized parameters.
    pub params: [f64; PARAM_COUNT],
    /// Number of reviews used.
    pub n_reviews: usize,
    /// Cost before optimization.
    pub cost_before: f64,
    /// Cost after optimization.
    pub cost_after: f64,
    /// Training timestamp (caller-supplied; None if not set).
    pub trained_at: Option<i64>,
    /// Parameters version.
    pub params_version: u32,
    /// True if rejected by guardrail.
    pub rejected: bool,
    /// True if insufficient data.
    pub insufficient_data: bool,
}

/// Optimizer statistics.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct OptimizerStats {
    /// Number of iterations performed.
    pub iterations: usize,
    /// Final cost.
    pub final_cost: f64,
}

/// Cost-based optimizer.
#[derive(Debug, Clone)]
pub struct Optimizer {
    config: OptimizerConfig,
}

impl Optimizer {
    /// Create a new optimizer.
    pub fn new(config: OptimizerConfig) -> Self {
        Self { config }
    }

    /// Build replay sequences from reviews (grouped by card_id, ordered by review_time).
    pub fn build_sequences(&self, reviews: &[Review]) -> Vec<ReplaySequence> {
        let mut by_card: std::collections::HashMap<i64, Vec<Review>> = std::collections::HashMap::new();
        for r in reviews {
            by_card.entry(r.card_id).or_default().push(r.clone());
        }

        let mut sequences: Vec<ReplaySequence> = Vec::new();
        for (card_id, mut revs) in by_card {
            revs.sort_by_key(|a| a.review_time);
            // Build entries by replaying from initial state
            let mut state = CardState::new_card();
            let mut entries: Vec<ReplayEntry> = Vec::new();
            for r in &revs {
                entries.push(ReplayEntry {
                    card_state: state.clone(),
                    review: r.clone(),
                });
                // Apply review to get next state
                let scheduler = Fsrs6Scheduler::default();
                let input = ReviewInput {
                    rating: r.rating,
                    delta_t_days: r.delta_t_days,
                    duration_ms: r.duration_ms,
                    same_day: r.delta_t_days <= 0.0,
                };
                state = scheduler.review(&state, input);
            }
            sequences.push(ReplaySequence { card_id, entries });
        }
        sequences
    }

    /// Compute cost over replayed history.
    pub fn compute_cost(&self, params: [f64; PARAM_COUNT], sequences: &[ReplaySequence]) -> f64 {
        let scheduler = Fsrs6Scheduler::new(params, crate::config::SchedulerConfig::default());
        let mut cost: f64 = 0.0;
        let _total_reviews: usize = 0;

        for seq in sequences {
            let mut state = CardState::new_card();
            for entry in &seq.entries {
                let _ = &entry.review;
                let input = ReviewInput {
                    rating: entry.review.rating,
                    delta_t_days: entry.review.delta_t_days,
                    duration_ms: entry.review.duration_ms,
                    same_day: entry.review.delta_t_days <= 0.0,
                };
                let next = scheduler.review(&state, input);
                // Cost components
                let is_lapse = entry.review.rating == 1
                    && matches!(entry.card_state.state, CardStateKind::Review);
                if is_lapse {
                    cost += self.config.weight_lapses;
                }
                cost += (entry.review.duration_ms as f64) * self.config.weight_time_ms;
                // interval cost - penalize very short/long? simple: add interval magnitude scaled
                let interval = if next.last_review > state.last_review {
                    ((next.last_review - state.last_review) as f64) / (86_400_000.0)
                } else {
                    0.0
                };
                cost += interval.abs() * self.config.weight_intervals;
                state = next;
                let _ = 1; // no-op to keep structure clear
            }
        }
        cost
    }

    /// Fit parameters. This is a simple gradient-free/naive approach for the
    /// required API shape; the implementation is deterministic and bounded.
    /// For the purpose of meeting the interface and guardrails with small
    /// fixtures, we do a bounded random-walk style local search (deterministic
    /// via fixed seed behavior by not using RNG - just iterate). Or simpler:
    /// do a few iterations of coordinate descent with small steps.
    pub fn fit(
        &self,
        incumbent: [f64; PARAM_COUNT],
        reviews: &[Review],
    ) -> OptimizationResult {
        let sequences = self.build_sequences(reviews);
        let n_reviews = reviews.len();

        // Count review-state reviews (Review state at review time)
        let mut review_state_count = 0;
        for seq in &sequences {
            for entry in &seq.entries {
                if matches!(
                    CardStateKind::from_u8(entry.review.review_state),
                    Some(CardStateKind::Review)
                ) {
                    review_state_count += 1;
                }
            }
        }

        if review_state_count < self.config.min_reviews {
            return OptimizationResult {
                params: incumbent,
                n_reviews,
                cost_before: self.compute_cost(incumbent, &sequences),
                cost_after: self.compute_cost(incumbent, &sequences),
                trained_at: None,
                params_version: 1,
                rejected: false,
                insufficient_data: true,
            };
        }

        let cost_before = self.compute_cost(incumbent, &sequences);
        let mut best = incumbent;
        let mut best_cost = cost_before;
        let mut current = incumbent;
        let mut current_cost = cost_before;

        // Simple deterministic optimization: coordinate descent with fixed step
        let bounds = crate::params::param_bounds(true);
        for _iter in 0..self.config.max_iterations {
            let mut improved = false;
            for i in 0..PARAM_COUNT {
                let mut candidate = current;
                let step = self.config.learning_rate * (bounds[i].1 - bounds[i].0).abs().max(1e-6);
                candidate[i] += step;
                let clamped_cand = clamp_params(candidate, true);
                let cand_cost = self.compute_cost(clamped_cand, &sequences);
                if cand_cost < current_cost - self.config.tolerance {
                    current = clamped_cand;
                    current_cost = cand_cost;
                    improved = true;
                    if cand_cost < best_cost {
                        best = clamped_cand;
                        best_cost = cand_cost;
                    }
                } else {
                    // try negative
                    let mut candidate2 = current;
                    candidate2[i] -= step;
                    let clamped_cand2 = clamp_params(candidate2, true);
                    let cand_cost2 = self.compute_cost(clamped_cand2, &sequences);
                    if cand_cost2 < current_cost - self.config.tolerance {
                        current = clamped_cand2;
                        current_cost = cand_cost2;
                        improved = true;
                        if cand_cost2 < best_cost {
                            best = clamped_cand2;
                            best_cost = cand_cost2;
                        }
                    }
                }
            }
            if !improved {
                break;
            }
        }

        let cost_after = best_cost;
        // Guardrail
        if cost_after >= cost_before * (1.0 + self.config.eps) {
            return OptimizationResult {
                params: incumbent,
                n_reviews,
                cost_before,
                cost_after,
                trained_at: None,
                params_version: 1,
                rejected: true,
                insufficient_data: false,
            };
        }

        OptimizationResult {
            params: best,
            n_reviews,
            cost_before,
            cost_after,
            trained_at: None,
            params_version: 1,
            rejected: false,
            insufficient_data: false,
        }
    }

    /// Get config.
    pub fn config(&self) -> &OptimizerConfig {
        &self.config
    }
}
