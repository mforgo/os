//! Scheduler configuration and feature flags.
//!
//! The defaults reproduce open-spaced-repetition/fsrs-rs behavior exactly;
//! extension flags (`interleave_with_siblings`, `rt_weight`) are declared now
//! but only take effect in later waves (design §2.2).

/// Feature flags and knobs for a scheduler instance (design §2.2/§2.4).
#[derive(Debug, Clone, PartialEq)]
pub struct SchedulerConfig {
    /// Target recall probability used to derive intervals (FSRS default 0.9).
    pub desired_retention: f64,
    /// When true (default, reference behavior), same-day reviews use the
    /// FSRS-6 short-term-memory formulas. When false, elapsed time is clamped
    /// to a minimum of one day for both state updates and intervals.
    pub enable_short_term: bool,
    /// Wave-2 flag: disperse siblings sharing a `sibling_key` in a session.
    /// Declared now; ignored by the core scheduler (default false).
    pub interleave_with_siblings: bool,
    /// Wave-2 flag: weight of the reaction-time model (`duration_ms`).
    /// Declared now; ignored by the core scheduler (default 0.0 = disabled).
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
