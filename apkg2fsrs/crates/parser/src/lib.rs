//! # apkg2fsrs-parser
//!
//! Extraction layer for Anki `.apkg` archives (Wave 1 of apkg2fsrs):
//! zip reading, format detection by priority (first `collection.anki21b`,
//! then `collection.anki21`, then `collection.anki2`), zstd decompression
//! of `anki21b`, and drift-tolerant raw reads of the embedded SQLite
//! database (`col`, `notes`, `cards`, `revlog`, legacy `decks`/`models`
//! tables when present).
//!
//! This crate only *extracts* — normalization to FSRS review semantics
//! (revlog mapping, sibling keys, fsrsState shortcut) lives in the `apkg2fsrs`
//! library crate.

pub mod db;
pub mod error;
pub mod fixtures;
pub mod raw;
pub mod zipx;

pub use db::{extract_raw_bytes, extract_raw_file, read_collection, TempDb};
pub use error::ParserError;
pub use raw::{RawCard, RawCol, RawCollection, RawNote, RawRevlog, RawSkipped};
pub use zipx::{
    detect_collection, extract_collection_bytes, extract_collection_file, CollectionFormat,
    DETECTION_PRIORITY,
};
