//! # fsrsx-core
//!
//! Research-grade FSRS-6 spaced repetition scheduler core for the fsrsx
//! engine (design `02-fsrs-engine.md`). The FSRS-6 math is a direct port of
//! open-spaced-repetition/fsrs-rs; see `docs/reference-parity.md` at the
//! workspace root for the vendored commit and parity tolerances.
//!
//! ```
//! use fsrsx_core::{Fsrs6Scheduler, CardState, ReviewInput, Scheduler};
//!
//! let scheduler = Fsrs6Scheduler::default();
//! let card = CardState::new_card();
//! let plan = scheduler.schedule(&card, 0);
//! let good = plan.good;
//! assert!(good.interval_days > 0.0);
//! let next = scheduler.review(&card, ReviewInput::new(3, 0.0));
//! ```

#![deny(missing_docs)]

mod config;
mod interleave;
mod optimizer;
mod params;
mod rt;
mod scheduler;
mod session;
mod types;

pub use config::SchedulerConfig;
pub use interleave::{InterleavedEntry, Interleaver, SiblingInterleaver};
pub use optimizer::{
    OptimizationResult, Optimizer, OptimizerConfig, OptimizerStats, ReplayEntry, ReplaySequence,
};
pub use params::{
    D_MAX, D_MIN, DEFAULT_PARAMS, FSRS6_DEFAULT_DECAY, INIT_S_MAX, PARAM_COUNT, S_MAX, S_MIN,
    clamp_params, param_bounds,
};
pub use rt::{RtMetrics, RtStats};
pub use scheduler::{Fsrs6Scheduler, Scheduler};
pub use session::{SessionPlanner, SessionPlannerConfig, SessionQueue, SessionStats};
pub use types::{
    CardState, CardStateKind, RatingOutcome, Review, ReviewInput, SchedulingResult,
};
