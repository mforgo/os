//! High-level `inspect` API: `.apkg` → normalized cards/reviews + report.

use std::path::Path;

use sha2::Digest;

use crate::error::ApkgError;
use crate::normalize::normalize;
use crate::types::{
    CountsReport, ExportedNote, MigrationReport, SourceReport, SCHEMA_VERSION,
};

/// Everything an inspection produces: normalized data plus the migration
/// report. `cards`/`reviews` stay independent of the report so a Wave 2
/// `migrate(cards, reviews, fsrsx_api)` step can consume them directly.
#[derive(Debug, Clone, serde::Serialize)]
pub struct Extraction {
    pub cards: Vec<crate::types::ExtractedCard>,
    pub reviews: Vec<crate::types::NormalizedReview>,
    pub notes: Vec<ExportedNote>,
    /// `col.crt` (epoch seconds, Anki local midnight) — used to convert
    /// Anki's relative `last_review` day counts to epoch ms during migration.
    pub col_crt_secs: Option<i64>,
    pub report: MigrationReport,
}

/// Inspect an `.apkg` on disk (design 03 CLI `inspect`).
pub fn inspect(path: &Path) -> Result<Extraction, ApkgError> {
    let bytes = std::fs::read(path).map_err(|source| ApkgError::Io {
        path: path.to_path_buf(),
        source,
    })?;
    inspect_bytes(&bytes, &path.display().to_string())
}

/// Inspect in-memory `.apkg` bytes. Pure: no global state.
pub fn inspect_bytes(bytes: &[u8], label: &str) -> Result<Extraction, ApkgError> {
    let checksum_sha256 = sha256_hex(bytes);
    let (format, raw) = apkg2fsrs_parser::extract_raw_bytes(bytes)?;
    let col_ver = raw.col.as_ref().and_then(|c| c.ver);
    let col_crt_secs = raw.col.as_ref().and_then(|c| c.crt);

    let norm = normalize(&raw);

    let mut skipped = norm.skipped;
    let skipped_cards = skipped.iter().filter(|s| s.kind == "card").count();
    let skipped_reviews = skipped.iter().filter(|s| s.kind == "review").count();

    // Parser-level skips of notes are already inside `skipped`; counts below
    // are normalized survivors (design 03 §3.4: checksum card/review counts).
    let report = MigrationReport {
        schema_version: SCHEMA_VERSION,
        source: SourceReport {
            input: label.to_string(),
            checksum_sha256,
            collection_format: format.name().to_string(),
            col_ver,
        },
        counts: CountsReport {
            cards: norm.cards.len(),
            notes: raw.notes.len(),
            reviews: norm.reviews.len(),
            skipped_cards,
            skipped_reviews,
            cards_with_fsrs_state: norm.cards_with_fsrs_state,
        },
        shortcut_used_percent: if norm.cards.is_empty() {
            0.0
        } else {
            100.0 * norm.cards_with_fsrs_state as f64 / norm.cards.len() as f64
        },
        migration_paths: None,
        note_types: norm.note_types,
        skipped: std::mem::take(&mut skipped),
        warnings: norm.warnings,
    };

    let notes = raw
        .notes
        .iter()
        .map(|n| ExportedNote {
            id: n.id,
            model_id: n.mid,
            flds: n.flds.clone(),
            sfld: n.sfld.clone(),
            tags: n.tags.clone(),
        })
        .collect();

    Ok(Extraction {
        cards: norm.cards,
        reviews: norm.reviews,
        notes,
        col_crt_secs,
        report,
    })
}

fn sha256_hex(bytes: &[u8]) -> String {
    let digest = sha2::Sha256::digest(bytes);
    let mut out = String::with_capacity(digest.len() * 2);
    for b in digest {
        out.push_str(&format!("{b:02x}"));
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sha256_matches_known_vector() {
        // SHA-256("abc")
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
    }
}
