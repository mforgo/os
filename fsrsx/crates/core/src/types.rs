//! Core data types for the fsrsx engine, per design `02-fsrs-engine.md` §2.3/§2.4.

/// Lifecycle kind of a card in the scheduler.
///
/// Numeric encoding used by [`Review::review_state`]: `0` New, `1` Review,
/// `2` Relearning, `3` Learning (design §2.3).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum CardStateKind {
    /// Never reviewed.
    #[default]
    New,
    /// In the learning phase (introduced, not yet graduated).
    Learning,
    /// Graduated; scheduled by stability-based intervals.
    Review,
    /// Lapsed and being relearned.
    Relearning,
}

impl CardStateKind {
    /// Stable numeric encoding used in normalized review logs (design §2.3).
    pub const fn as_u8(self) -> u8 {
        match self {
            Self::New => 0,
            Self::Review => 1,
            Self::Relearning => 2,
            Self::Learning => 3,
        }
    }

    /// Decode the design §2.3 numeric encoding.
    pub const fn from_u8(value: u8) -> Option<Self> {
        match value {
            0 => Some(Self::New),
            1 => Some(Self::Review),
            2 => Some(Self::Relearning),
            3 => Some(Self::Learning),
            _ => None,
        }
    }
}

/// Memory state of a card (design §2.3).
///
/// `stability` is the number of days until recall probability drops to 0.9;
/// `difficulty` is on a 1–10 scale; `retrievability` is the estimated recall
/// probability at the most recent review moment, when known.
#[derive(Debug, Clone, PartialEq)]
pub struct CardState {
    /// Memory stability in days (FSRS stability).
    pub stability: f64,
    /// Memory difficulty on the FSRS 1–10 scale.
    pub difficulty: f64,
    /// Estimated recall probability at the last review, if computed.
    pub retrievability: Option<f64>,
    /// Timestamp of the last review in epoch milliseconds; `0` for new cards.
    pub last_review: i64,
    /// Number of lapses (Again answers while in `Review` state).
    pub lapses: u32,
    /// Total number of reviews applied.
    pub reps: u32,
    /// Current lifecycle phase.
    pub state: CardStateKind,
}

impl Default for CardState {
    fn default() -> Self {
        Self {
            stability: 0.0,
            difficulty: 0.0,
            retrievability: None,
            last_review: 0,
            lapses: 0,
            reps: 0,
            state: CardStateKind::New,
        }
    }
}

impl CardState {
    /// A brand-new card, never reviewed.
    pub fn new_card() -> Self {
        Self::default()
    }

    /// True when the card has no memory state yet (never reviewed).
    pub const fn is_new(&self) -> bool {
        matches!(self.state, CardStateKind::New) && self.stability <= 0.0
    }
}

/// Normalized review log entry (design §2.3).
#[derive(Debug, Clone, PartialEq)]
pub struct Review {
    /// Card identifier.
    pub card_id: i64,
    /// Review timestamp in epoch milliseconds (from Anki `revlog.id`).
    pub review_time: i64,
    /// Elapsed days since the previous review (fractional days allowed).
    pub delta_t_days: f64,
    /// Grade: 1 Again, 2 Hard, 3 Good, 4 Easy.
    pub rating: u8,
    /// Review-state encoding at review time (see [`CardStateKind::as_u8`]).
    pub review_state: u8,
    /// Answer duration in milliseconds (reaction time; unused by default config).
    pub duration_ms: i32,
    /// Sibling grouping key (note-id based); reserved for interleaving (wave 2).
    pub sibling_key: Option<String>,
}

/// Input for applying a single answer to a card (design §2.4).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ReviewInput {
    /// Grade: 1 Again, 2 Hard, 3 Good, 4 Easy (values outside are clamped).
    pub rating: u8,
    /// Days since the previous review; negative values are treated as 0.
    pub delta_t_days: f64,
    /// Answer duration in milliseconds (read by the future RT model).
    pub duration_ms: i32,
    /// When true, the review happened the same day as the previous one and
    /// `delta_t_days` is forced to 0 (short-term-memory branch).
    pub same_day: bool,
}

impl ReviewInput {
    /// Build a review input from an answer grade and elapsed days.
    pub fn new(rating: u8, delta_t_days: f64) -> Self {
        Self {
            rating,
            delta_t_days,
            duration_ms: 0,
            same_day: delta_t_days <= 0.0,
        }
    }

    /// Effective elapsed days after applying the `same_day` flag and clamping.
    pub fn effective_delta_t(&self) -> f64 {
        if self.same_day {
            0.0
        } else {
            self.delta_t_days.max(0.0)
        }
    }
}

/// The hypothetical post-review state and interval for one answer grade.
#[derive(Debug, Clone, PartialEq)]
pub struct RatingOutcome {
    /// Card state after applying this answer (reps incremented, `last_review`
    /// set to the scheduling time, lifecycle transition applied).
    pub state: CardState,
    /// Scheduled interval in days (fractional, as computed by the model;
    /// hosts decide rounding/minimums).
    pub interval_days: f64,
}

/// Result of [`crate::Scheduler::schedule`]: one outcome per answer grade.
#[derive(Debug, Clone, PartialEq)]
pub struct SchedulingResult {
    /// Outcome for rating 1 (Again).
    pub again: RatingOutcome,
    /// Outcome for rating 2 (Hard).
    pub hard: RatingOutcome,
    /// Outcome for rating 3 (Good).
    pub good: RatingOutcome,
    /// Outcome for rating 4 (Easy).
    pub easy: RatingOutcome,
}

impl SchedulingResult {
    /// Outcome for a rating grade (1–4); out-of-range grades clamp to the ends.
    pub fn for_rating(&self, rating: u8) -> &RatingOutcome {
        match rating.clamp(1, 4) {
            1 => &self.again,
            2 => &self.hard,
            3 => &self.good,
            _ => &self.easy,
        }
    }
}
