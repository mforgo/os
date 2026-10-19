//! SQLite access: open extracted collection bytes and read raw rows.
//!
//! Reads are drift-tolerant: columns are resolved by (case-insensitive)
//! name from `SELECT *` result sets, missing columns degrade to `None`
//! plus a warning, and required tables missing entirely is the only
//! structural error. `collection.anki21b` bytes arrive already decompressed
//! by [`crate::zipx`]; the caller opens them through a temp file because
//! rusqlite works on paths.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

use rusqlite::types::ValueRef;
use rusqlite::{Connection, OpenFlags, Row, Statement};

use crate::error::ParserError;
use crate::raw::{RawCard, RawCol, RawCollection, RawNote, RawRevlog, RawSkipped};
use crate::zipx::CollectionFormat;

// ---------------------------------------------------------------------------
// Temp file plumbing (no global state: each call owns its own file)
// ---------------------------------------------------------------------------

static TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

/// A temp copy of the SQLite file, deleted on drop.
pub struct TempDb {
    path: PathBuf,
}

impl TempDb {
    pub fn from_bytes(bytes: &[u8]) -> Result<Self, ParserError> {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0);
        let n = TEMP_COUNTER.fetch_add(1, Ordering::Relaxed);
        let path = std::env::temp_dir().join(format!(
            "apkg2fsrs-{}-{}-{}.sqlite",
            std::process::id(),
            nanos,
            n
        ));
        std::fs::write(&path, bytes).map_err(ParserError::TempFile)?;
        Ok(Self { path })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for TempDb {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

/// Decompressed SQLite bytes → [`RawCollection`]. Pure w.r.t. caller state:
/// uses only its own temp file, removed on return.
pub fn read_collection(
    sqlite_bytes: &[u8],
    format: CollectionFormat,
) -> Result<RawCollection, ParserError> {
    let tmp = TempDb::from_bytes(sqlite_bytes)?;
    let conn = Connection::open_with_flags(tmp.path(), OpenFlags::SQLITE_OPEN_READ_ONLY)
        .map_err(ParserError::SqliteOpen)?;
    read_tables(&conn, format)
}

/// End-to-end: `.apkg` path → raw collection (zip → zstd → sqlite → rows).
pub fn extract_raw_file(path: &Path) -> Result<(CollectionFormat, RawCollection), ParserError> {
    let (format, bytes) = crate::zipx::extract_collection_file(path)?;
    let raw = read_collection(&bytes, format)?;
    Ok((format, raw))
}

/// End-to-end over in-memory `.apkg` bytes (used heavily by tests).
pub fn extract_raw_bytes(apkg_bytes: &[u8]) -> Result<(CollectionFormat, RawCollection), ParserError> {
    let (format, bytes) = crate::zipx::extract_collection_bytes(apkg_bytes)?;
    let raw = read_collection(&bytes, format)?;
    Ok((format, raw))
}

// ---------------------------------------------------------------------------
// Column helpers (drift-tolerant)
// ---------------------------------------------------------------------------

fn col_index(cols: &[String], name: &str) -> Option<usize> {
    cols.iter().position(|c| c.eq_ignore_ascii_case(name))
}

fn get_i64(row: &Row, cols: &[String], name: &str) -> Option<i64> {
    let i = col_index(cols, name)?;
    match row.get_ref(i).ok()? {
        ValueRef::Integer(v) => Some(v),
        ValueRef::Real(v) => Some(v as i64),
        ValueRef::Text(t) => std::str::from_utf8(t).ok()?.parse().ok(),
        _ => None,
    }
}

fn get_str(row: &Row, cols: &[String], name: &str) -> Option<String> {
    let i = col_index(cols, name)?;
    match row.get_ref(i).ok()? {
        ValueRef::Text(t) => Some(String::from_utf8_lossy(t).into_owned()),
        ValueRef::Integer(v) => Some(v.to_string()),
        ValueRef::Real(v) => Some(v.to_string()),
        _ => None,
    }
}

/// First present column among `candidates`, coerced to string.
fn get_str_any(row: &Row, cols: &[String], candidates: &[&str]) -> Option<String> {
    candidates.iter().find_map(|c| get_str(row, cols, c))
}

fn get_i64_any(row: &Row, cols: &[String], candidates: &[&str]) -> Option<i64> {
    candidates.iter().find_map(|c| get_i64(row, cols, c))
}

fn column_names(stmt: &Statement) -> Vec<String> {
    stmt.column_names()
        .iter()
        .map(|s| (*s).to_string())
        .collect()
}

/// Warn (once per message) about expected columns absent from a table.
fn warn_missing_columns(
    warnings: &mut Vec<String>,
    table: &'static str,
    actual: &[String],
    expected: &[&str],
) {
    for want in expected {
        if col_index(actual, want).is_none() {
            let msg = format!("{table}: expected column `{want}` not found (schema drift)");
            if !warnings.contains(&msg) {
                warnings.push(msg);
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Table reading
// ---------------------------------------------------------------------------

const REQUIRED_TABLES: [&str; 4] = ["col", "notes", "cards", "revlog"];

const COL_COLUMNS: [&str; 13] = [
    "id", "crt", "mod", "scm", "ver", "dty", "usn", "ls", "conf", "models", "decks", "dconf",
    "tags",
];
const NOTE_COLUMNS: [&str; 11] = [
    "id", "guid", "mid", "mod", "usn", "tags", "flds", "sfld", "csum", "flags", "data",
];
const CARD_COLUMNS: [&str; 18] = [
    "id", "nid", "did", "ord", "mod", "usn", "type", "queue", "due", "ivl", "factor", "reps",
    "lapses", "left", "odue", "odid", "flags", "data",
];
const REVLOG_COLUMNS: [&str; 9] = [
    "id", "cid", "usn", "ease", "ivl", "lastIvl", "factor", "time", "type",
];

fn table_exists(conn: &Connection, name: &str) -> Result<bool, ParserError> {
    conn.query_row(
        "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = ?1",
        [name],
        |r| r.get::<_, i64>(0),
    )
    .map(|n| n > 0)
    .map_err(|source| map_sqlite_error("sqlite_master", source))
}

/// A non-database file surfaces on the first statement as SQLITE_NOTADB;
/// report it as an open failure (validation error), not a query glitch.
fn map_sqlite_error(table: &'static str, source: rusqlite::Error) -> ParserError {
    if let rusqlite::Error::SqliteFailure(err, _) = &source {
        if err.code == rusqlite::ffi::ErrorCode::NotADatabase {
            return ParserError::SqliteOpen(source);
        }
    }
    ParserError::Query { table, source }
}

fn warn_bogus_ids(
    warnings: &mut Vec<String>,
    skipped: &mut Vec<RawSkipped>,
    table: &'static str,
    reason: &str,
) {
    let msg = format!("{table}: row skipped — {reason}");
    if !warnings.contains(&msg) {
        warnings.push(msg);
    }
    skipped.push(RawSkipped {
        table: table.to_string(),
        id: None,
        reason: reason.to_string(),
    });
}

fn read_tables(conn: &Connection, format: CollectionFormat) -> Result<RawCollection, ParserError> {
    let mut warnings = Vec::new();
    let mut skipped = Vec::new();

    for t in REQUIRED_TABLES {
        if !table_exists(conn, t)? {
            return Err(ParserError::MissingTable(match t {
                "col" => "col",
                "notes" => "notes",
                "cards" => "cards",
                _ => "revlog",
            }));
        }
    }

    // --- col -------------------------------------------------------------
    let col = {
        let mut stmt = conn
            .prepare("SELECT * FROM col LIMIT 1")
            .map_err(|source| ParserError::Query { table: "col", source })?;
        let cols = column_names(&stmt);
        warn_missing_columns(&mut warnings, "col", &cols, &COL_COLUMNS);
        let mut rows = stmt
            .query([])
            .map_err(|source| ParserError::Query { table: "col", source })?;
        match rows
            .next()
            .map_err(|source| ParserError::MalformedRow { table: "col", source })?
        {
            Some(row) => Some(RawCol {
                id: get_i64(row, &cols, "id"),
                crt: get_i64(row, &cols, "crt"),
                mod_ts: get_i64(row, &cols, "mod"),
                ver: get_i64(row, &cols, "ver"),
                conf: get_str(row, &cols, "conf"),
                models: get_str(row, &cols, "models"),
                decks: get_str(row, &cols, "decks"),
            }),
            None => {
                warnings.push("col: table is empty".to_string());
                None
            }
        }
    };

    // --- notes -----------------------------------------------------------
    let notes = {
        let mut stmt = conn
            .prepare("SELECT * FROM notes")
            .map_err(|source| ParserError::Query { table: "notes", source })?;
        let cols = column_names(&stmt);
        warn_missing_columns(&mut warnings, "notes", &cols, &NOTE_COLUMNS);
        let mut rows = stmt
            .query([])
            .map_err(|source| ParserError::Query { table: "notes", source })?;
        let mut out = Vec::new();
        while let Some(row) = rows
            .next()
            .map_err(|source| ParserError::MalformedRow { table: "notes", source })?
        {
            match get_i64(row, &cols, "id") {
                Some(id) => out.push(RawNote {
                    id,
                    mid: get_i64(row, &cols, "mid"),
                    guid: get_str(row, &cols, "guid"),
                    flds: get_str(row, &cols, "flds"),
                    sfld: get_str(row, &cols, "sfld"),
                    tags: get_str(row, &cols, "tags"),
                    mod_ts: get_i64(row, &cols, "mod"),
                }),
                None => warn_bogus_ids(
                    &mut warnings,
                    &mut skipped,
                    "notes",
                    "missing/invalid `id`",
                ),
            }
        }
        out
    };

    // --- cards -----------------------------------------------------------
    let cards = {
        let mut stmt = conn
            .prepare("SELECT * FROM cards")
            .map_err(|source| ParserError::Query { table: "cards", source })?;
        let cols = column_names(&stmt);
        warn_missing_columns(&mut warnings, "cards", &cols, &CARD_COLUMNS);
        let mut rows = stmt
            .query([])
            .map_err(|source| ParserError::Query { table: "cards", source })?;
        let mut out = Vec::new();
        while let Some(row) = rows
            .next()
            .map_err(|source| ParserError::MalformedRow { table: "cards", source })?
        {
            let id = get_i64(row, &cols, "id");
            let nid = get_i64(row, &cols, "nid");
            match (id, nid) {
                (Some(id), Some(nid)) => out.push(RawCard {
                    id,
                    nid,
                    did: get_i64(row, &cols, "did").unwrap_or(0),
                    ord: get_i64(row, &cols, "ord").unwrap_or(0),
                    ctype: get_i64(row, &cols, "type").unwrap_or(0),
                    queue: get_i64(row, &cols, "queue").unwrap_or(0),
                    due: get_i64(row, &cols, "due").unwrap_or(0),
                    ivl: get_i64(row, &cols, "ivl").unwrap_or(0),
                    factor: get_i64(row, &cols, "factor").unwrap_or(0),
                    reps: get_i64(row, &cols, "reps").unwrap_or(0),
                    lapses: get_i64(row, &cols, "lapses").unwrap_or(0),
                    odue: get_i64(row, &cols, "odue").unwrap_or(0),
                    odid: get_i64(row, &cols, "odid").unwrap_or(0),
                    data: get_str(row, &cols, "data"),
                }),
                _ => warn_bogus_ids(
                    &mut warnings,
                    &mut skipped,
                    "cards",
                    "missing/invalid `id` or `nid`",
                ),
            }
        }
        out
    };

    // --- revlog ----------------------------------------------------------
    let revlog = {
        let mut stmt = conn
            .prepare("SELECT * FROM revlog")
            .map_err(|source| ParserError::Query { table: "revlog", source })?;
        let cols = column_names(&stmt);
        warn_missing_columns(&mut warnings, "revlog", &cols, &REVLOG_COLUMNS);
        let mut rows = stmt
            .query([])
            .map_err(|source| ParserError::Query { table: "revlog", source })?;
        let mut out = Vec::new();
        while let Some(row) = rows
            .next()
            .map_err(|source| ParserError::MalformedRow { table: "revlog", source })?
        {
            let id = get_i64(row, &cols, "id");
            let cid = get_i64(row, &cols, "cid");
            match (id, cid) {
                (Some(id), Some(cid)) => out.push(RawRevlog {
                    id,
                    cid,
                    ease: get_i64(row, &cols, "ease").unwrap_or(0),
                    ivl: get_i64(row, &cols, "ivl").unwrap_or(0),
                    last_ivl: get_i64_any(row, &cols, &["lastIvl", "lastivl"]).unwrap_or(0),
                    factor: get_i64(row, &cols, "factor").unwrap_or(0),
                    time: get_i64(row, &cols, "time").unwrap_or(0),
                    rtype: get_i64(row, &cols, "type").unwrap_or(-1),
                    usn: get_i64(row, &cols, "usn"),
                }),
                _ => warn_bogus_ids(
                    &mut warnings,
                    &mut skipped,
                    "revlog",
                    "missing/invalid `id` or `cid`",
                ),
            }
        }
        out
    };

    // --- legacy decks/models tables (optional; JSON blobs are the fallback)
    let decks_table = read_id_name_table(conn, "decks", &mut warnings)?;
    let models_table = read_id_name_table(conn, "models", &mut warnings)?;

    Ok(RawCollection {
        format,
        col,
        notes,
        cards,
        revlog,
        decks_table,
        models_table,
        warnings,
        skipped,
    })
}

/// Read a legacy `decks`/`models` table (id, name) if present.
fn read_id_name_table(
    conn: &Connection,
    table: &'static str,
    warnings: &mut Vec<String>,
) -> Result<HashMap<i64, String>, ParserError> {
    let mut out = HashMap::new();
    if !table_exists(conn, table)? {
        return Ok(out);
    }
    let mut stmt = conn
        .prepare(&format!("SELECT * FROM {table}"))
        .map_err(|source| ParserError::Query { table, source })?;
    let cols = column_names(&stmt);
    let mut rows = stmt
        .query([])
        .map_err(|source| ParserError::Query { table, source })?;
    while let Some(row) = rows
        .next()
        .map_err(|source| ParserError::MalformedRow { table, source })?
    {
        let id = get_i64_any(row, &cols, &["id", "oid", "did"]);
        let name = get_str_any(row, &cols, &["name", "deck"]);
        match (id, name) {
            (Some(id), Some(name)) => {
                out.insert(id, name);
            }
            _ => {
                let msg = format!("{table}: row without id/name skipped");
                if !warnings.contains(&msg) {
                    warnings.push(msg);
                }
            }
        }
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn temp_db_is_removed_on_drop() {
        {
            let tmp = TempDb::from_bytes(b"not a database at all").unwrap();
            assert!(tmp.path().exists());
        }
        // Path is unique per call; ensure the previous one is gone by
        // checking that creating and dropping leaves no file behind.
        let tmp = TempDb::from_bytes(b"").unwrap();
        let p = tmp.path().to_path_buf();
        drop(tmp);
        assert!(!p.exists());
    }

    #[test]
    fn non_sqlite_bytes_rejected() {
        let err = read_collection(b"garbage bytes", CollectionFormat::Anki2).unwrap_err();
        assert_eq!(err.code(), "sqlite_open");
    }
}
