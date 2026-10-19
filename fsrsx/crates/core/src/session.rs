//! Session planner (design §2.5).
//!
//! Extensions are experimental until validated (design §2.11).

use crate::interleave::{InterleavedEntry, Interleaver, SiblingInterleaver};
use crate::types::CardStateKind;

/// Configuration for session planning.
#[derive(Debug, Clone, PartialEq)]
pub struct SessionPlannerConfig {
    /// Maximum number of reviews in a session.
    pub max_reviews: usize,
    /// Maximum number of new cards in a session.
    pub max_new: usize,
    /// Enable sibling interleaving.
    pub interleave_with_siblings: bool,
    /// Sibling cooldown in positions.
    pub sibling_cooldown: usize,
    /// Easy-day/load balancing factor (0.0 = no reduction).
    pub easy_day_factor: f64,
}

impl Default for SessionPlannerConfig {
    fn default() -> Self {
        Self {
            max_reviews: 20,
            max_new: 10,
            interleave_with_siblings: false,
            sibling_cooldown: 3,
            easy_day_factor: 0.5,
        }
    }
}

/// Statistics about a planned session.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct SessionStats {
    /// Number of new cards.
    pub new_count: usize,
    /// Number of learning cards.
    pub learning_count: usize,
    /// Number of relearning cards.
    pub relearning_count: usize,
    /// Number of review cards.
    pub review_count: usize,
    /// Number of deferred siblings.
    pub deferred_siblings: usize,
}

/// Planned session queue.
#[derive(Debug, Clone, PartialEq)]
pub struct SessionQueue {
    /// Ordered entries for the session.
    pub entries: Vec<InterleavedEntry>,
    /// Session statistics.
    pub stats: SessionStats,
}

/// Session planner that builds queues with knobs.
#[derive(Debug, Clone)]
pub struct SessionPlanner {
    config: SessionPlannerConfig,
}

impl SessionPlanner {
    /// Create a new planner with config.
    pub fn new(config: SessionPlannerConfig) -> Self {
        Self { config }
    }

    /// Build a session queue from candidates.
    pub fn build(&self, candidates: &[InterleavedEntry]) -> SessionQueue {
        let mut stats = SessionStats::default();
        let adjusted: Vec<InterleavedEntry> = candidates.to_vec();

        // Count by state for stats
        for c in &adjusted {
            match c.state.state {
                CardStateKind::New => stats.new_count += 1,
                CardStateKind::Learning => stats.learning_count += 1,
                CardStateKind::Relearning => stats.relearning_count += 1,
                CardStateKind::Review => stats.review_count += 1,
            }
        }

        // Simple deterministic easy-day/load balancing rule: if high load
        // (many reviews), reduce new cards. Documented as simple rule.
        let total_reviews = stats.learning_count + stats.relearning_count + stats.review_count;
        let mut max_new = self.config.max_new;
        if total_reviews > self.config.max_reviews / 2 && self.config.easy_day_factor > 0.0 {
            max_new = ((max_new as f64) * (1.0 - self.config.easy_day_factor.min(1.0))) as usize;
        }

        // Filter to respect limits (deterministic by existing order after interleave)
        let mut limited: Vec<InterleavedEntry> = Vec::new();
        let mut new_added = 0;
        let mut reviews_added = 0;

        // First pass: apply limits - we'll interleave first then limit? Or interleave limited set.
        // Better to interleave all candidates respecting sibling constraints, then truncate.
        let ordered = if self.config.interleave_with_siblings {
            let interleaver = SiblingInterleaver::new(self.config.sibling_cooldown);
            interleaver.interleave(&adjusted)
        } else {
            let mut sorted = adjusted.clone();
            sorted.sort_by(|a, b| {
                a.priority
                    .cmp(&b.priority)
                    .then(a.due_at.cmp(&b.due_at))
                    .then(b.stability.partial_cmp(&a.stability).unwrap_or(std::cmp::Ordering::Equal))
                    .then(a.card_id.cmp(&b.card_id))
            });
            sorted
        };

        for entry in ordered {
            let is_new = matches!(entry.state.state, CardStateKind::New);
            if is_new {
                if new_added >= max_new {
                    stats.deferred_siblings += 1;
                    continue;
                }
                new_added += 1;
            } else {
                if reviews_added >= self.config.max_reviews {
                    stats.deferred_siblings += 1;
                    continue;
                }
                reviews_added += 1;
            }
            limited.push(entry);
        }

        SessionQueue {
            entries: limited,
            stats,
        }
    }

    /// Get config.
    pub fn config(&self) -> &SessionPlannerConfig {
        &self.config
    }
}
