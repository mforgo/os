//! Scheduler configuration and feature flags.
//!
//! The defaults reproduce open-spaced-repetition/fsrs-rs behavior exactly.
//! Extension flags are opt-in (design §2.2): `interleave_with_siblings` is
//! consumed by [`crate::SessionPlanner`] via `SessionPlannerConfig`, while
//! `rt_weight` is carried on the sanitized scheduler config for the
//! experimental reaction-time metrics/logging layer (design §2.6). Neither
//! changes the reference scheduling math.

/// Feature flags and knobs for a scheduler instance (design §2.2/§2.4).
#[derive(Debug, Clone, PartialEq)]
pub struct SchedulerConfig {
    /// Target recall probability used to derive intervals (FSRS default 0.9).
    pub desired_retention: f64,
    /// When true (default, reference behavior), same-day reviews use the
    /// FSRS-6 short-term-memory formulas. When false, elapsed time is clamped
    /// to a minimum of one day for both state updates and intervals.
    pub enable_short_term: bool,
    /// Extension flag: disperse siblings sharing a `sibling_key` in a
    /// session. Carried here for introspection; the core session planner
    /// takes its own `SessionPlannerConfig` with the same flag (default
    /// false).
    pub interleave_with_siblings: bool,
    /// Extension flag: weight of the experimental reaction-time model
    /// (`duration_ms`). Kept on the sanitized scheduler config for RT
    /// logging/metrics; it does not change the scheduling math (default
    /// 0.0 = disabled).
    pub rt_weight: f64,
    /// Recall probability assumed when converting SM-2 state (Anki uses 0.9).
    pub sm2_retention: f64,
    /// Number of relearning steps assumed for parameter clipping; the
    /// reference scheduling configuration uses 1.
    pub num_relearning_steps: usize,
}

impl Default for SchedulerConfig {
    fn default() -> Self {
        Self {
            desired_retention: 0.9,
            enable_short_term: true,
            interleave_with_siblings: false,
            rt_weight: 0.0,
            sm2_retention: 0.9,
            num_relearning_steps: 1,
        }
    }
}

impl SchedulerConfig {
    /// Configuration that reproduces fsrs-rs reference behavior exactly.
    pub fn reference() -> Self {
        Self::default()
    }

    /// Validate and sanitize knobs; returns a config with all values in range.
    pub fn sanitized(&self) -> Self {
        let desired_retention = if self.desired_retention.is_finite() {
            self.desired_retention.clamp(0.0001, 0.9999)
        } else {
            0.9
        };
        let sm2_retention = if self.sm2_retention.is_finite() {
            self.sm2_retention.clamp(0.01, 0.99)
        } else {
            0.9
        };
        let rt_weight = if self.rt_weight.is_finite() {
            self.rt_weight.max(0.0)
        } else {
            0.0
        };
        Self {
            desired_retention,
            enable_short_term: self.enable_short_term,
            interleave_with_siblings: self.interleave_with_siblings,
            rt_weight,
            sm2_retention,
            num_relearning_steps: self.num_relearning_steps.max(1),
        }
    }
}
