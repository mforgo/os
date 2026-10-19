//! `export-sql`: emit a SQLite database suitable for the academic-api
//! `cards.db` (design 03 §3.2 CLI, design 01 §SQLite table list).
//!
//! The emitted file is a self-contained import artifact: decks/notes/cards,
//! the migrated FSRS `card_states`, the normalized `reviews_fsrs` log, the
//! `siblings` interleaving index, default `fsrs_params`, and a `meta` table
//! carrying provenance (checksum, format, report). All writes are
//! `INSERT OR REPLACE`, so re-exporting over an existing file is idempotent.

use std::collections::BTreeMap;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use fsrsx_core::{DEFAULT_PARAMS, SchedulerConfig};
use rusqlite::{params, Connection};

use crate::error::ApkgError;
use crate::inspect::Extraction;
use crate::migrate::MigrationResult;
use crate::types::SCHEMA_VERSION;

const SCHEMA: &str = "
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decks (
    id   INTEGER PRIMARY KEY,
    name TEXT
);
CREATE TABLE IF NOT EXISTS notes (
    id       INTEGER PRIMARY KEY,
    model_id INTEGER,
    flds     TEXT,
    sfld     TEXT,
    tags     TEXT,
    source   TEXT NOT NULL DEFAULT 'apkg'
);
CREATE TABLE IF NOT EXISTS cards (
    id      INTEGER PRIMARY KEY,
    note_id INTEGER NOT NULL,
    deck_id INTEGER,
    ord     INTEGER NOT NULL DEFAULT 0,
    due     INTEGER,
    source  TEXT NOT NULL DEFAULT 'apkg'
);
CREATE TABLE IF NOT EXISTS card_states (
    card_id        INTEGER PRIMARY KEY,
    difficulty     REAL    NOT NULL,
    stability      REAL    NOT NULL,
    state          INTEGER NOT NULL,
    lapses         INTEGER NOT NULL,
    reps           INTEGER NOT NULL,
    last_review    INTEGER NOT NULL,
    migration_path TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews_fsrs (
    id           INTEGER PRIMARY KEY,
    card_id      INTEGER NOT NULL,
    review_time  INTEGER NOT NULL,
    delta_t      REAL    NOT NULL,
    rating       INTEGER NOT NULL,
    review_state INTEGER NOT NULL,
    duration_ms  INTEGER NOT NULL,
    sibling_key  TEXT,
    UNIQUE (card_id, review_time)
);
CREATE TABLE IF NOT EXISTS siblings (
    sibling_key TEXT PRIMARY KEY,
    card_count  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS fsrs_params (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    params            TEXT    NOT NULL,
    desired_retention REAL    NOT NULL
);
";

/// Write `result` (plus `extraction` for notes/cards context) to `out_path`.
pub fn export_sql(
    result: &MigrationResult,
    extraction: &Extraction,
    out_path: &Path,
) -> Result<(), ApkgError> {
    let mut conn = Connection::open(out_path)?;
    let tx = conn.transaction()?;
    tx.execute_batch(SCHEMA)?;

    let mut deck_names: BTreeMap<i64, Option<String>> = BTreeMap::new();
    let mut card_context: BTreeMap<i64, (i64, i64)> = BTreeMap::new();
    for card in &extraction.cards {
        deck_names
            .entry(card.deck_id)
            .or_insert_with(|| card.deck.clone());
        card_context.insert(card.card_id, (card.ord, card.due));
    }

    {
        let mut stmt = tx.prepare("INSERT OR REPLACE INTO decks (id, name) VALUES (?1, ?2)")?;
        for (id, name) in &deck_names {
            stmt.execute(params![id, name])?;
        }
    }

    {
        let mut stmt = tx.prepare(
            "INSERT OR REPLACE INTO notes (id, model_id, flds, sfld, tags, source)
             VALUES (?1, ?2, ?3, ?4, ?5, 'apkg')",
        )?;
        for note in &extraction.notes {
            stmt.execute(params![note.id, note.model_id, note.flds, note.sfld, note.tags])?;
        }
    }

    {
        let mut stmt = tx.prepare(
            "INSERT OR REPLACE INTO cards (id, note_id, deck_id, ord, due, source)
             VALUES (?1, ?2, ?3, ?4, ?5, 'apkg')",
        )?;
        for card in &result.cards {
            let (ord, due) = card_context.get(&card.card_id).copied().unwrap_or((0, 0));
            stmt.execute(params![card.card_id, card.note_id, card.deck_id, ord, due])?;
        }
    }

    {
        let mut stmt = tx.prepare(
            "INSERT OR REPLACE INTO card_states
             (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8)",
        )?;
        for card in &result.cards {
            stmt.execute(params![
                card.card_id,
                card.state.difficulty,
                card.state.stability,
                card.state.state,
                card.state.lapses,
                card.state.reps,
                card.state.last_review,
                path_name(card.path),
            ])?;
        }
    }

    {
        let mut stmt = tx.prepare(
            "INSERT OR REPLACE INTO reviews_fsrs
             (card_id, review_time, delta_t, rating, review_state, duration_ms, sibling_key)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
        )?;
        for r in &result.reviews {
            stmt.execute(params![
                r.card_id,
                r.review_time,
                r.delta_t_days,
                r.rating,
                r.review_state,
                r.duration_ms,
                r.sibling_key,
            ])?;
        }
    }

    {
        let mut counts: BTreeMap<&str, i64> = BTreeMap::new();
        for card in &result.cards {
            *counts.entry(card.sibling_key.as_str()).or_insert(0) += 1;
        }
        let mut stmt =
            tx.prepare("INSERT OR REPLACE INTO siblings (sibling_key, card_count) VALUES (?1, ?2)")?;
        for (key, count) in counts {
            stmt.execute(params![key, count])?;
        }
    }

    {
        let params_json = serde_json::to_string(&DEFAULT_PARAMS)?;
        let retention = SchedulerConfig::default().desired_retention;
        tx.execute(
            "INSERT OR REPLACE INTO fsrs_params (id, params, desired_retention) VALUES (1, ?1, ?2)",
            params![params_json, retention],
        )?;
    }

    write_meta(&tx, result, extraction)?;

    tx.commit()?;
    Ok(())
}

fn write_meta(
    tx: &rusqlite::Transaction<'_>,
    result: &MigrationResult,
    extraction: &Extraction,
) -> Result<(), ApkgError> {
    let report_json = serde_json::to_string(&result.report)?;
    let paths_json = serde_json::to_string(&result.report.migration_paths)?;
    let imported_at = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as i64)
        .unwrap_or(0);

    let entries: [(&str, String); 9] = [
        ("generator", format!("apkg2fsrs {}", env!("CARGO_PKG_VERSION"))),
        ("schema_version", SCHEMA_VERSION.to_string()),
        ("source_input", extraction.report.source.input.clone()),
        (
            "checksum_sha256",
            extraction.report.source.checksum_sha256.clone(),
        ),
        (
            "collection_format",
            extraction.report.source.collection_format.clone(),
        ),
        (
            "col_ver",
            extraction
                .report
                .source
                .col_ver
                .map(|v| v.to_string())
                .unwrap_or_else(|| "unknown".to_string()),
        ),
        ("imported_at_ms", imported_at.to_string()),
        ("migration_paths", paths_json),
        ("migration_report", report_json),
    ];

    let mut stmt = tx.prepare("INSERT OR REPLACE INTO meta (key, value) VALUES (?1, ?2)")?;
    for (key, value) in entries {
        stmt.execute(params![key, value])?;
    }
    Ok(())
}

fn path_name(path: crate::types::MigrationPath) -> &'static str {
    match path {
        crate::types::MigrationPath::FsrsState => "fsrs_state",
        crate::types::MigrationPath::Sm2 => "sm2",
        crate::types::MigrationPath::Replay => "replay",
        crate::types::MigrationPath::New => "new",
    }
}
