//! Error types for the apkg2fsrs extraction layer.
//!
//! Every failure mode that a user-supplied `.apkg` can trigger maps to a
//! variant here — library code must never panic on malformed input.

use std::path::PathBuf;

#[derive(Debug, thiserror::Error)]
pub enum ParserError {
    #[error("cannot read input file {path}: {source}")]
    Io {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },

    #[error("input is not a valid zip archive: {0}")]
    NotZip(#[source] zip::result::ZipError),

    #[error("zip archive contains no collection file (expected collection.anki21b, collection.anki21 or collection.anki2)")]
    NoCollectionFile,

    #[error("zstd decompression of {name} failed: {source}")]
    Zstd {
        name: &'static str,
        #[source]
        source: std::io::Error,
    },

    #[error("cannot open SQLite database: {0}")]
    SqliteOpen(#[source] rusqlite::Error),

    #[error("failed to create temporary database file: {0}")]
    TempFile(#[source] std::io::Error),

    #[error("query on table `{table}` failed: {source}")]
    Query {
        table: &'static str,
        #[source]
        source: rusqlite::Error,
    },

    #[error("required table `{0}` is missing from the collection database")]
    MissingTable(&'static str),

    #[error("malformed SQLite row in table `{table}`: {source}")]
    MalformedRow {
        table: &'static str,
        #[source]
        source: rusqlite::Error,
    },
}

impl ParserError {
    /// Stable, machine-readable error code for CLI/report consumption.
    pub fn code(&self) -> &'static str {
        match self {
            ParserError::Io { .. } => "io",
            ParserError::NotZip(_) => "not_zip",
            ParserError::NoCollectionFile => "no_collection_file",
            ParserError::Zstd { .. } => "zstd",
            ParserError::SqliteOpen(_) => "sqlite_open",
            ParserError::TempFile(_) => "temp_file",
            ParserError::Query { .. } => "query",
            ParserError::MissingTable(_) => "missing_table",
            ParserError::MalformedRow { .. } => "malformed_row",
        }
    }
}
