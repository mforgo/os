//! # apkg2fsrs
//!
//! Import Anki `.apkg` archives (all three collection formats), normalize
//! revlogs to FSRS review logs, migrate cards to FSRS memory state (paths
//! 1–3 of design 03 §3.2), and produce migration reports.
//!
//! Pipeline: [`inspect`] (parse + normalize) → [`migrate`] (FSRS state) →
//! [`import`] (write JSON) / [`export_sql`] (write SQLite).

pub mod error;
pub mod export_sql;
pub mod fsrs_state;
pub mod inspect;
pub mod migrate;
pub mod normalize;
pub mod types;

pub use apkg2fsrs_parser::{
    detect_collection, extract_raw_bytes, extract_raw_file, CollectionFormat, ParserError,
    RawCollection,
};
pub use error::ApkgError;
pub use export_sql::export_sql;
pub use fsrs_state::{parse_card_fsrs_state, FsrsShortcut};
pub use inspect::{inspect, inspect_bytes, Extraction};
pub use migrate::{import, migrate, validate_migration, ImportDocument, MigrationResult};
pub use normalize::{normalize, Normalized};
pub use types::{
    CountsReport, ExportedNote, ExtractedCard, FsrsState, MigratedCard, MigratedState,
    MigrationPath, MigrationReport, NoteTypeSummary, NormalizedReview, PathCounts, SkippedItem,
    SourceReport, SCHEMA_VERSION,
};
