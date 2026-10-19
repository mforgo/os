//! Normalized output types (design 02 §2.3 `Review`, design 03 §3.4 report).
//!
//! These are the stable public surface a future `migrate(cards, reviews,
//! fsrsx_api)` step (Wave 2) will consume — keep them independent of the
//! extraction internals.

/// JSON schema version stamped into every serialized report.
pub const SCHEMA_VERSION: u32 = 1;

/// Normalized review log — mirrors `Review` from design 02 §2.3.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct NormalizedReview {
    pub card_id: i64,
    /// Epoch milliseconds (from `revlog.id`).
    pub review_time: i64,
    /// Elapsed days since previous review; negative `revlog.ivl` learning
    /// intervals (stored in ms) become fractional days.
    pub delta_t_days: f64,
    /// 1–4 = Again/Hard/Good/Easy (`revlog.ease`).
    pub rating: u8,
    /// 0 New, 1 Review, 2 Relearning, 3 Learning (design 02 §2.3 encoding).
    pub review_state: u8,
    /// Answer reaction time (`revlog.time`), ms.
    pub duration_ms: i32,
    /// `"nid:{note id}"` — sibling grouping key (design 03 §3.2).
    pub sibling_key: Option<String>,
}

/// Per-card FSRS memory state extracted from the `fsrsState` shortcut
/// (Anki FSRS ≥ 23.10). Fields are `Option` because the on-disk JSON shape
/// varies across Anki versions — absent fields are recorded as warnings by
/// the extractor rather than failing the import.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize, Default)]
pub struct FsrsState {
    /// FSRS difficulty (D).
    pub difficulty: Option<f64>,
    /// FSRS stability (S), days.
    pub stability: Option<f64>,
    /// Card state as stored by Anki (numeric encoding preserved verbatim).
    pub state: Option<u8>,
    pub lapses: Option<u32>,
    pub reps: Option<u32>,
    /// Last review, epoch ms when derivable (see extractor for units).
    pub last_review: Option<i64>,
}

/// True when the state carries at least one recognized FSRS field.
impl FsrsState {
    pub fn is_meaningful(&self) -> bool {
        self.difficulty.is_some() || self.stability.is_some() || self.state.is_some()
    }
}

/// A card row after normalization.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct ExtractedCard {
    pub card_id: i64,
    pub note_id: i64,
    /// Anki deck id (`cards.did`).
    pub deck_id: i64,
    /// Deck display name when resolvable from `decks`/`col.decks`.
    pub deck: Option<String>,
    /// Template ordinal (0-based, `cards.ord`).
    pub ord: i64,
    /// `cards.type` clamped to 0..=3 (0 New, 1 Learning, 2 Review, 3 Relearning).
    pub state: u8,
    pub due: i64,
    /// SM-2 ease ×100 as stored in `cards.factor` (e.g. 2500 = 250%).
    pub ease: i64,
    pub ivl: i64,
    pub lapses: i64,
    pub reps: i64,
    pub fsrs_state: Option<FsrsState>,
    /// `"nid:{note id}"`.
    pub sibling_key: String,
}

#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct SkippedItem {
    /// `card` or `review`.
    pub kind: String,
    pub id: Option<i64>,
    pub reason: String,
}

#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct CountsReport {
    pub cards: usize,
    pub notes: usize,
    pub reviews: usize,
    pub skipped_cards: usize,
    pub skipped_reviews: usize,
    /// Cards whose `fsrsState` shortcut was present and recognized.
    pub cards_with_fsrs_state: usize,
}

#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct SourceReport {
    /// Path as given on the command line (synthetic label for byte inputs).
    pub input: String,
    /// SHA-256 of the input `.apkg` file (design 03 §3.4).
    pub checksum_sha256: String,
    /// `collection.anki21b` | `collection.anki21` | `collection.anki2`.
    pub collection_format: String,
    /// `col.ver` as found in the database, when readable.
    pub col_ver: Option<i64>,
}

#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct NoteTypeSummary {
    pub id: i64,
    pub name: Option<String>,
    pub fields: Vec<String>,
}

/// Note row carried through to `export-sql` (cards.db `notes` table).
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct ExportedNote {
    pub id: i64,
    pub model_id: Option<i64>,
    /// Field contents separated by `\x1f`.
    pub flds: Option<String>,
    pub sfld: Option<String>,
    pub tags: Option<String>,
}

/// Which migration path produced a card's memory state (design 03 §3.2).
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum MigrationPath {
    /// Path 1: `fsrsState` shortcut (Anki FSRS ≥23.10).
    FsrsState,
    /// Path 2: SM-2 conversion via `fsrsx.memory_state_from_sm2`.
    Sm2,
    /// Path 3: full revlog replay through the scheduler.
    Replay,
    /// No history at all — card stays new.
    New,
}

/// Migrated FSRS memory state, serialized with the design §2.3 encoding
/// (`state`: 0 New, 1 Review, 2 Relearning, 3 Learning).
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct MigratedState {
    pub difficulty: f64,
    pub stability: f64,
    pub state: u8,
    pub lapses: u32,
    pub reps: u32,
    /// Epoch ms; 0 when unknown (new card or no timing information).
    pub last_review: i64,
}

/// A card with its final FSRS memory state after migration.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct MigratedCard {
    pub card_id: i64,
    pub note_id: i64,
    /// Anki deck id (`cards.did`).
    pub deck_id: i64,
    pub deck: Option<String>,
    pub sibling_key: String,
    pub path: MigrationPath,
    pub state: MigratedState,
}

/// Cards migrated per path (design 03 §3.2 migration report).
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct PathCounts {
    pub fsrs_state: usize,
    pub sm2: usize,
    pub replay: usize,
    pub new: usize,
}

impl PathCounts {
    pub fn total(&self) -> usize {
        self.fsrs_state + self.sm2 + self.replay + self.new
    }
}

/// Migration report (design 03 §3.4): counts, shortcut usage, per-format
/// detection, skipped items + reasons, warnings, checksum.
#[derive(Debug, Clone, PartialEq, serde::Serialize, serde::Deserialize)]
pub struct MigrationReport {
    pub schema_version: u32,
    pub source: SourceReport,
    pub counts: CountsReport,
    /// % of cards with a recognized `fsrsState` shortcut (0–100).
    pub shortcut_used_percent: f64,
    /// Per-path counts; `None` until a migration has run (`inspect` only
    /// normalizes, it does not migrate).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub migration_paths: Option<PathCounts>,
    pub note_types: Vec<NoteTypeSummary>,
    pub skipped: Vec<SkippedItem>,
    pub warnings: Vec<String>,
}
