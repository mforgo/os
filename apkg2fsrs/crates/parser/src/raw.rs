//! Raw (pre-normalization) collection rows as read from the SQLite database.
//!
//! These types mirror Anki's schema loosely: every field except the primary
//! keys is `Option` so schema drift in future Anki versions degrades to
//! `None` + a warning at the reader layer instead of a hard failure.

use std::collections::HashMap;

use crate::zipx::CollectionFormat;

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawCol {
    pub id: Option<i64>,
    /// Collection creation time (epoch seconds, Anki "local" midnight).
    pub crt: Option<i64>,
    /// Last-modified timestamp (epoch ms).
    pub mod_ts: Option<i64>,
    /// Schema version reported by `col.ver`.
    pub ver: Option<i64>,
    pub conf: Option<String>,
    /// Note-type (model) definitions JSON blob.
    pub models: Option<String>,
    /// Deck definitions JSON blob.
    pub decks: Option<String>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawNote {
    pub id: i64,
    pub mid: Option<i64>,
    pub guid: Option<String>,
    /// Field contents, separated by `\x1f`.
    pub flds: Option<String>,
    pub sfld: Option<String>,
    pub tags: Option<String>,
    pub mod_ts: Option<i64>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawCard {
    pub id: i64,
    pub nid: i64,
    pub did: i64,
    /// Template ordinal (0-based) — `ord` is a keyword in some dialects.
    pub ord: i64,
    /// 0=new, 1=learning, 2=review, 3=relearning.
    pub ctype: i64,
    pub queue: i64,
    pub due: i64,
    /// Interval in days (positive) — see revlog for the negative convention.
    pub ivl: i64,
    /// SM-2 ease factor ×100 (e.g. 2500 = 250%).
    pub factor: i64,
    pub reps: i64,
    pub lapses: i64,
    pub odue: i64,
    pub odid: i64,
    /// Per-card JSON blob; carries `fsrsState` on Anki FSRS ≥23.10.
    pub data: Option<String>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawRevlog {
    /// Review timestamp, epoch ms.
    pub id: i64,
    pub cid: i64,
    /// Rating 1–4 (Again/Hard/Good/Easy).
    pub ease: i64,
    /// Interval: ≥0 days; negative = sub-day learning interval in **ms**.
    pub ivl: i64,
    pub last_ivl: i64,
    /// SM-2 factor ×1000 (legacy; ignored by FSRS normalization).
    pub factor: i64,
    /// Answer reaction time, ms.
    pub time: i64,
    /// Anki revlog type: 0=learning, 1=review, 2=relearning, 3=filtered/cram.
    pub rtype: i64,
    pub usn: Option<i64>,
}

/// A row dropped at read time because its primary keys were unusable.
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawSkipped {
    /// Source table (`notes` / `cards` / `revlog`).
    pub table: String,
    /// Row id when only a secondary key was broken.
    pub id: Option<i64>,
    pub reason: String,
}

/// Whole-database extraction result, produced by [`crate::db::read_collection`].
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct RawCollection {
    pub format: CollectionFormat,
    pub col: Option<RawCol>,
    pub notes: Vec<RawNote>,
    pub cards: Vec<RawCard>,
    pub revlog: Vec<RawRevlog>,
    /// `decks` table rows when the legacy table exists (id → name).
    pub decks_table: HashMap<i64, String>,
    /// `models` table rows when the legacy table exists (id → name).
    pub models_table: HashMap<i64, String>,
    /// Non-fatal problems encountered while reading.
    pub warnings: Vec<String>,
    /// Rows dropped at read time (broken keys), with reasons.
    pub skipped: Vec<RawSkipped>,
}
