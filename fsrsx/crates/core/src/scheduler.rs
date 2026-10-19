//! FSRS-6 scheduler: the `Scheduler` trait (design §2.4) and the reference
//! FSRS-6 implementation.
//!
//! The math is a direct port of open-spaced-repetition/fsrs-rs (commit recorded
//! in `docs/reference-parity.md`), computed in `f32` exactly like the reference
//! so that parity is bit-comparable. All public entry points clamp inputs and
//! never panic on bad data.

use crate::config::SchedulerConfig;
use crate::params::{
    D_MAX, D_MIN, DEFAULT_PARAMS, INIT_S_MAX, PARAM_COUNT, S_MAX, S_MIN, clamp_params,
};
use crate::types::{
    CardState, CardStateKind, RatingOutcome, ReviewInput, SchedulingResult,
};

const MS_PER_DAY: f64 = 86_400_000.0;

/// Spaced-repetition scheduler API (design §2.4).
///
/// Implementations must be deterministic: no wall-clock reads (time is passed
/// explicitly) and no hash-iteration-order dependence.
pub trait Scheduler {
    /// Compute the post-review state and interval for every answer grade,
    /// without mutating the card. `now` is the current time in epoch
    /// milliseconds; elapsed days are derived from `card.last_review`.
    fn schedule(&self, card: &CardState, now: i64) -> SchedulingResult;

    /// Apply one answer to the card and return the new state.
    fn review(&self, card: &CardState, review: ReviewInput) -> CardState;

    /// Approximate a memory state from legacy SM-2 values (`ease` as Anki's
    /// ease factor, e.g. 2.5; `interval` in whole days; `lapses` copied into
    /// the returned state). Returns `None` when the conversion is undefined
    /// (non-finite inputs).
    fn memory_state_from_sm2(&self, ease: f32, interval: i32, lapses: u32) -> Option<CardState>;
}

/// FSRS-6 scheduler with configurable parameters and feature flags.
///
/// The default configuration reproduces fsrs-rs FSRS-6 behavior exactly
/// (21 default parameters, short-term memory enabled, desired retention 0.9).
#[derive(Debug, Clone, PartialEq)]
pub struct Fsrs6Scheduler {
    w: [f32; PARAM_COUNT],
    config: SchedulerConfig,
}

impl Default for Fsrs6Scheduler {
    fn default() -> Self {
        Self::new(DEFAULT_PARAMS, SchedulerConfig::default())
    }
}

impl Fsrs6Scheduler {
    /// Build a scheduler from raw parameters and config. Parameters are
    /// clamped into the reference fsrs-rs bounds; non-finite knobs fall back
    /// to defaults. Never panics.
    pub fn new(params: [f64; PARAM_COUNT], config: SchedulerConfig) -> Self {
        let config = config.sanitized();
        let clamped = clamp_params(params, config.enable_short_term);
        Self {
            w: clamped.map(|v| v as f32),
            config,
        }
    }

    /// The 21 default FSRS-6 parameters.
    pub const fn default_params() -> [f64; PARAM_COUNT] {
        DEFAULT_PARAMS
    }

    /// The effective (clamped) parameters in use, as `f64`.
    pub fn params(&self) -> [f64; PARAM_COUNT] {
        self.w.map(f64::from)
    }

    /// The sanitized configuration in use.
    pub fn config(&self) -> &SchedulerConfig {
        &self.config
    }

    /// Estimated recall probability of a state after `elapsed_days`.
    pub fn retrievability(&self, stability: f64, elapsed_days: f64) -> f64 {
        if stability <= 0.0 || !stability.is_finite() {
            return f64::NAN;
        }
        f64::from(self.retrievability_f32(stability as f32, elapsed_days as f32))
    }

    /// Next interval (fractional days) for a stability at the configured
    /// desired retention.
    pub fn interval_at_retention(&self, stability: f64, desired_retention: f64) -> f64 {
        let dr = if desired_retention.is_finite() {
            (desired_retention as f32).clamp(0.0001, 0.9999)
        } else {
            0.9
        };
        f64::from(next_interval_f32(&self.w, stability as f32, dr))
    }

    /// Apply one answer step to a raw (stability, difficulty) memory pair,
    /// returning the updated pair. Exposed for advanced replay tooling.
    pub fn step(&self, stability: f64, difficulty: f64, delta_t_days: f64, rating: u8) -> (f64, f64) {
        let rating = rating.clamp(1, 4);
        let delta_t = if self.config.enable_short_term {
            (delta_t_days.max(0.0)) as f32
        } else {
            (delta_t_days.max(0.0) as f32).max(1.0)
        };
        let state = MemoryPair {
            stability: (stability as f32).clamp(S_MIN as f32, S_MAX as f32),
            difficulty: (difficulty as f32).clamp(D_MIN as f32, D_MAX as f32),
        };
        if state.stability <= 0.0 || stability <= 0.0 {
            let (s, d) = init_state_f32(&self.w, rating);
            return (f64::from(s), f64::from(d));
        }
        let next = next_state_f32(&self.w, state, delta_t, rating);
        (f64::from(next.stability), f64::from(next.difficulty))
    }

    fn retrievability_f32(&self, stability: f32, elapsed_days: f32) -> f32 {
        let t = if self.config.enable_short_term {
            elapsed_days.max(0.0)
        } else {
            elapsed_days.max(0.0).max(1.0)
        };
        power_forgetting_curve_f32(&self.w, t, stability)
    }

    /// Core state update used by both `schedule` and `review`.
    fn apply_review(&self, card: &CardState, rating: u8, delta_t_days: f64, now: i64) -> CardState {
        let rating = rating.clamp(1, 4);
        let delta_t = if self.config.enable_short_term {
            delta_t_days.max(0.0) as f32
        } else {
            (delta_t_days.max(0.0) as f32).max(1.0)
        };

        let (stability, difficulty, retrievability) = if card.is_new() {
            let (s, d) = init_state_f32(&self.w, rating);
            (s, d, Some(1.0_f64))
        } else {
            let last = MemoryPair {
                stability: (card.stability as f32).clamp(S_MIN as f32, S_MAX as f32),
                difficulty: (card.difficulty as f32).clamp(D_MIN as f32, D_MAX as f32),
            };
            let r = power_forgetting_curve_f32(&self.w, delta_t, last.stability);
            let next = next_state_f32(&self.w, last, delta_t, rating);
            (next.stability, next.difficulty, Some(f64::from(r)))
        };

        let is_lapse = rating == 1 && card.state == CardStateKind::Review;
        CardState {
            stability: f64::from(stability),
            difficulty: f64::from(difficulty),
            retrievability,
            last_review: now,
            lapses: card.lapses + u32::from(is_lapse),
            reps: card.reps.saturating_add(1),
            state: next_kind(card.state, rating),
        }
    }
}

impl Scheduler for Fsrs6Scheduler {
    fn schedule(&self, card: &CardState, now: i64) -> SchedulingResult {
        let elapsed_days = if card.is_new() {
            0.0
        } else {
            (now.saturating_sub(card.last_review) as f64 / MS_PER_DAY).max(0.0)
        };
        let outcome = |rating: u8| {
            let state = self.apply_review(card, rating, elapsed_days, now);
            let interval = if self.config.enable_short_term {
                next_interval_f32(&self.w, state.stability as f32, self.config.desired_retention as f32)
            } else {
                next_interval_f32(&self.w, state.stability as f32, self.config.desired_retention as f32)
                    .max(1.0)
            };
            RatingOutcome {
                state,
                interval_days: f64::from(interval),
            }
        };
        SchedulingResult {
            again: outcome(1),
            hard: outcome(2),
            good: outcome(3),
            easy: outcome(4),
        }
    }

    fn review(&self, card: &CardState, review: ReviewInput) -> CardState {
        let now = if card.is_new() {
            // Preserve the caller-provided timeline for new cards.
            card.last_review
        } else {
            card.last_review
                .saturating_add((review.effective_delta_t() * MS_PER_DAY) as i64)
        };
        self.apply_review(card, review.rating, review.effective_delta_t(), now)
    }

    fn memory_state_from_sm2(&self, ease: f32, interval: i32, lapses: u32) -> Option<CardState> {
        if !ease.is_finite() {
            return None;
        }
        let interval = (interval as f32).max(0.0);
        let retention = self.config.sm2_retention as f32;
        let (stability, difficulty) =
            memory_state_from_sm2_f32(&self.w, ease, interval, retention)?;
        Some(CardState {
            stability: f64::from(stability),
            difficulty: f64::from(difficulty),
            retrievability: Some(f64::from(retention)),
            last_review: 0,
            lapses,
            reps: 0,
            state: if interval > 0.0 {
                CardStateKind::Review
            } else {
                CardStateKind::New
            },
        })
    }
}

/// Lifecycle transition for an applied answer (host-scheduler level; the
/// memory model itself is stateless, as in fsrs-rs).
fn next_kind(current: CardStateKind, rating: u8) -> CardStateKind {
    use CardStateKind::*;
    match (current, rating) {
        (New, 1) => Learning,
        (New, _) => Review,
        (Learning, 1 | 2) => Learning,
        (Learning, _) => Review,
        (Review, 1) => Relearning,
        (Review, _) => Review,
        (Relearning, 1 | 2) => Relearning,
        (Relearning, _) => Review,
    }
}

// ---------------------------------------------------------------------------
// FSRS-6 scalar math, ported from fsrs-rs model_v6.rs (f32, same op order).
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy)]
struct MemoryPair {
    stability: f32,
    difficulty: f32,
}

fn power_forgetting_curve_f32(w: &[f32; PARAM_COUNT], t: f32, s: f32) -> f32 {
    let s = s.max(S_MIN as f32);
    let decay = -w[20];
    let factor = 0.9f32.powf(1.0 / decay) - 1.0;
    let t = t.max(0.0).round();
    (t / s).mul_add(factor, 1.0).powf(decay)
}

fn next_interval_f32(w: &[f32; PARAM_COUNT], stability: f32, desired_retention: f32) -> f32 {
    let stability = stability.max(S_MIN as f32);
    let desired_retention = desired_retention.clamp(0.0001, 0.9999);
    let decay = -w[20];
    let factor = 0.9f32.powf(1.0 / decay) - 1.0;
    (stability / factor * (desired_retention.powf(1.0 / decay) - 1.0))
        .clamp(0.0, S_MAX as f32)
}

fn init_stability_f32(w: &[f32; PARAM_COUNT], rating: u8) -> f32 {
    w[(rating.clamp(1, 4) - 1) as usize].clamp(S_MIN as f32, INIT_S_MAX as f32)
}

fn init_difficulty_f32(w: &[f32; PARAM_COUNT], rating: u8) -> f32 {
    (w[4] - (w[5] * f32::from(rating.clamp(1, 4) - 1)).exp() + 1.0).clamp(D_MIN as f32, D_MAX as f32)
}

fn init_state_f32(w: &[f32; PARAM_COUNT], rating: u8) -> (f32, f32) {
    (
        init_stability_f32(w, rating),
        init_difficulty_f32(w, rating),
    )
}

fn stability_after_success_f32(w: &[f32; PARAM_COUNT], s: f32, r: f32, d: f32, rating: usize) -> f32 {
    let hard_penalty = if rating == 2 { w[15] } else { 1.0 };
    let easy_bonus = if rating == 4 { w[16] } else { 1.0 };
    (s * (w[8].exp()
        * (11.0 - d)
        * s.powf(-w[9])
        * (((1.0 - r) * w[10]).exp() - 1.0)
        * hard_penalty
        * easy_bonus
        + 1.0))
    .clamp(S_MIN as f32, S_MAX as f32)
}

fn stability_after_failure_f32(w: &[f32; PARAM_COUNT], s: f32, r: f32, d: f32) -> f32 {
    let new_s_min = s / (w[17] * w[18]).exp();
    let new_s =
        w[11] * d.powf(-w[12]) * ((s + 1.0).powf(w[13]) - 1.0) * ((1.0 - r) * w[14]).exp();
    new_s.min(new_s_min).clamp(S_MIN as f32, S_MAX as f32)
}

fn next_difficulty_f32(w: &[f32; PARAM_COUNT], d: f32, rating: usize) -> f32 {
    let delta_d = -w[6] * (rating as f32 - 3.0);
    let new_d = d + ((10.0 - d) / 9.0) * delta_d;
    // mean reversion toward the initial difficulty of Easy
    let init = w[4] - (w[5] * 3.0).exp() + 1.0;
    (w[7] * init + (1.0 - w[7]) * new_d).clamp(D_MIN as f32, D_MAX as f32)
}

fn next_state_f32(
    w: &[f32; PARAM_COUNT],
    state: MemoryPair,
    delta_t: f32,
    rating: u8,
) -> MemoryPair {
    let rating = rating.clamp(1, 4) as usize;
    let delta_t = delta_t.max(0.0).round();
    let s = state.stability.clamp(S_MIN as f32, S_MAX as f32);
    let d = state.difficulty.clamp(D_MIN as f32, D_MAX as f32);
    let r = power_forgetting_curve_f32(w, delta_t, s);
    let stability = if delta_t == 0.0 {
        // short-term memory branch (same-day reviews)
        let sinc = (w[17] * (rating as f32 - 3.0 + w[18])).exp() * s.powf(-w[19]);
        (s * if rating >= 2 { sinc.max(1.0) } else { sinc })
            .clamp(S_MIN as f32, S_MAX as f32)
    } else if rating == 1 {
        stability_after_failure_f32(w, s, r, d)
    } else {
        stability_after_success_f32(w, s, r, d, rating)
    };
    MemoryPair {
        stability,
        difficulty: next_difficulty_f32(w, d, rating),
    }
}

fn memory_state_from_sm2_f32(
    w: &[f32; PARAM_COUNT],
    ease_factor: f32,
    interval: f32,
    sm2_retention: f32,
) -> Option<(f32, f32)> {
    let decay = -w[20];
    let factor = 0.9f32.powf(1.0 / decay) - 1.0;
    let stability =
        interval.max(S_MIN as f32) * factor / (sm2_retention.powf(1.0 / decay) - 1.0);
    let difficulty = 11.0
        - (ease_factor - 1.0)
            / (w[8].exp() * stability.powf(-w[9]) * ((1.0 - sm2_retention) * w[10]).exp_m1());
    if stability.is_finite() && difficulty.is_finite() {
        Some((stability, difficulty.clamp(D_MIN as f32, D_MAX as f32)))
    } else {
        None
    }
}
