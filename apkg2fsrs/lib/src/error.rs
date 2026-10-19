//! Library-level error type: parser failures plus IO at the `inspect` API.

#[derive(Debug, thiserror::Error)]
pub enum ApkgError {
    #[error(transparent)]
    Parse(#[from] apkg2fsrs_parser::ParserError),

    #[error("cannot read input file {path}: {source}")]
    Io {
        path: std::path::PathBuf,
        #[source]
        source: std::io::Error,
    },

    #[error("failed to serialize report: {0}")]
    Serialize(#[from] serde_json::Error),

    #[error("sqlite error: {0}")]
    Sqlite(#[from] rusqlite::Error),

    #[error("cannot write output file {path}: {source}")]
    OutputIo {
        path: std::path::PathBuf,
        #[source]
        source: std::io::Error,
    },
}

impl ApkgError {
    /// Stable error code shared with the CLI exit mapping.
    pub fn code(&self) -> &'static str {
        match self {
            ApkgError::Parse(e) => e.code(),
            ApkgError::Io { .. } => "io",
            ApkgError::OutputIo { .. } => "io",
            ApkgError::Serialize(_) => "serialize",
            ApkgError::Sqlite(_) => "sqlite",
        }
    }
}
