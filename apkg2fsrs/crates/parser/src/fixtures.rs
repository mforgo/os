//! Synthetic `.apkg` fixture builders for tests.
//!
//! Builds a realistic schema-11-like Anki collection with rusqlite, wraps it
//! in a real zip (zstd-compressed when the entry is `collection.anki21b`),
//! so tests exercise the actual zip → zstd → SQLite extraction path with
//! zero copyrighted deck data.

use std::io::{Cursor, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

pub const MODEL_ID: i64 = 1_600_000_000_000;
pub const DECK_ID: i64 = 1;
pub const NOTE_1: i64 = 1_700_000_000_001;
pub const NOTE_2: i64 = 1_700_000_000_002;
pub const CARD_1: i64 = 1_800_000_000_001;
pub const CARD_2: i64 = 1_800_000_000_002;
pub const CARD_3: i64 = 1_800_000_000_003;
pub const ORPHAN_CARD: i64 = 1_800_000_000_004;
pub const ORPHAN_NID: i64 = 999;

pub const REV_LEARNING: i64 = 1_700_100_000_001;
pub const REV_REVIEW: i64 = 1_700_100_000_002;
pub const REV_RELEARN: i64 = 1_700_100_000_003;
pub const REV_CRAM: i64 = 1_700_100_000_004;
pub const REV_ORPHAN: i64 = 1_700_100_000_005;

/// `REV_LEARNING` interval: 5 minutes encoded as negative milliseconds.
pub const NEGATIVE_IVL_MS: i64 = -300_000;

pub const FSRS_DATA_JSON: &str =
    r#"{"timer":0,"fsrs":{"stability":12.5,"difficulty":6.25,"state":2,"last_review":19800,"lapses":1,"reps":7}}"#;

/// SM-2-era scheduler fields for CARD_1, applied after the default insert.
/// Used by migration-path-2 tests (SM-2 state without an `fsrsState` shortcut).
#[derive(Debug, Clone)]
pub struct Sm2Card {
    pub ctype: i64,
    pub ivl: i64,
    pub factor: i64,
    pub reps: i64,
    pub lapses: i64,
}

#[derive(Debug, Clone)]
pub struct FixtureOpts {
    /// Put `fsrsState` JSON into CARD_1's `cards.data` (Anki FSRS ≥23.10).
    pub fsrs_state: bool,
    /// Exact `cards.data` for CARD_1; overrides `fsrs_state` when set.
    pub card1_data: Option<String>,
    /// Override CARD_1's SM-2 scheduler fields (type/ivl/factor/reps/lapses).
    pub card1_sm2: Option<Sm2Card>,
    /// Insert the standard revlog rows. Disable for no-history fixtures.
    pub include_reviews: bool,
    /// Add a card whose note does not exist, plus a review of that card.
    pub orphan_card: bool,
    /// Create legacy `decks`/`models` tables whose names override `col.*` JSON.
    pub legacy_tables: bool,
    pub col_ver: i64,
}

impl Default for FixtureOpts {
    fn default() -> Self {
        Self {
            fsrs_state: true,
            card1_data: None,
            card1_sm2: None,
            include_reviews: true,
            orphan_card: false,
            legacy_tables: false,
            col_ver: 11,
        }
    }
}

const DDL: &str = "
CREATE TABLE col (
    id integer primary key, crt integer not null, mod integer not null,
    scm integer not null, ver integer not null, dty integer not null,
    usn integer not null, ls integer not null, conf text not null,
    models text not null, decks text not null, dconf text not null,
    tags text not null
);
CREATE TABLE notes (
    id integer primary key, guid text not null, mid integer not null,
    mod integer not null, usn integer not null, tags text not null,
    flds text not null, sfld text not null, csum integer not null,
    flags integer not null, data text not null
);
CREATE TABLE cards (
    id integer primary key, nid integer not null, did integer not null,
    ord integer not null, mod integer not null, usn integer not null,
    type integer not null, queue integer not null, due integer not null,
    ivl integer not null, factor integer not null, reps integer not null,
    lapses integer not null, left integer not null, odue integer not null,
    odid integer not null, flags integer not null, data text not null
);
CREATE TABLE revlog (
    id integer primary key, cid integer not null, usn integer not null,
    ease integer not null, ivl integer not null, lastIvl integer not null,
    factor integer not null, time integer not null, type integer not null
);
CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
CREATE INDEX ix_notes_usn ON notes (usn);
CREATE INDEX ix_cards_nid ON cards (nid);
CREATE INDEX ix_cards_sched ON cards (did, queue, due);
CREATE INDEX ix_revlog_cid ON revlog (cid);
";

fn unique_path(suffix: &str) -> PathBuf {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    std::env::temp_dir().join(format!(
        "apkg2fsrs-fixture-{}-{}-{}{}",
        std::process::id(),
        nanos,
        n,
        suffix
    ))
}

/// Fixture file on disk, deleted on drop.
pub struct TempFixture {
    path: PathBuf,
}

impl TempFixture {
    pub fn write(bytes: &[u8], suffix: &str) -> Self {
        let path = unique_path(suffix);
        std::fs::write(&path, bytes).expect("fixture temp write");
        Self { path }
    }

    pub fn path(&self) -> &Path {
        &self.path
    }
}

impl Drop for TempFixture {
    fn drop(&mut self) {
        let _ = std::fs::remove_file(&self.path);
    }
}

fn decks_json() -> String {
    serde_json::json!({
        "1": {"id": 1, "name": "Default", "collapsed": false, "dyn": 0, "conf": 1},
        "1700000000100": {"id": 1700000000100u64, "name": "Fixture::Nested", "collapsed": false, "dyn": 0, "conf": 1}
    })
    .to_string()
}

fn models_json() -> String {
    serde_json::json!({
        "1600000000000": {
            "id": MODEL_ID,
            "name": "Basic",
            "type": 0,
            "mod": 0,
            "usn": 0,
            "sortf": 0,
            "flds": [
                {"name": "Front", "ord": 0, "sticky": false, "rtl": false, "font": "Arial", "size": 20},
                {"name": "Back", "ord": 1, "sticky": false, "rtl": false, "font": "Arial", "size": 20}
            ],
            "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{FrontSide}}<hr id=answer>{{Back}}"}]
        }
    })
    .to_string()
}

fn conf_json() -> String {
    serde_json::json!({"nextPos": 1, "estTimes": true, "activeDecks": [1], "sortType": "noteFld",
        "timeLim": 0, "sortBackwards": false, "addToCur": true, "curDeck": 1,
        "newBury": true, "newSpread": 0, "dueCounter": false, "curModel": MODEL_ID}).to_string()
}

fn dconf_json() -> String {
    serde_json::json!({"1": {"id": 1, "name": "Default", "mod": 0, "usn": 0,
        "maxTaken": 60, "autoplay": true, "timer": 0, "replayq": true,
        "new": {"bury": true, "delays": [1, 10], "initialFactor": 2500, "ints": [1, 4, 0], "order": 1, "perDay": 20, "separate": true},
        "rev": {"bury": true, "ease4": 1.3, "fuzz": 0.05, "ivlFct": 1, "maxIvl": 36500, "minSpace": 1, "perDay": 200},
        "lapse": {"delays": [10], "leechAction": 0, "leechFails": 8, "minInt": 1, "mult": 0}, "dyn": 0}}).to_string()
}

fn insert_note(conn: &rusqlite::Connection, id: i64, flds: &str) {
    conn.execute(
        "INSERT INTO notes (id, guid, mid, mod, usn, tags, flds, sfld, csum, flags, data)
         VALUES (?1, ?2, ?3, 0, -1, ' fixture ', ?4, ?5, 0, 0, '')",
        rusqlite::params![id, format!("guid-{id}"), MODEL_ID, flds, flds.split('\u{1f}').next().unwrap_or(flds)],
    )
    .expect("fixture note insert");
}

fn insert_card(conn: &rusqlite::Connection, id: i64, nid: i64, ctype: i64, data: &str) {
    conn.execute(
        "INSERT INTO cards (id, nid, did, ord, mod, usn, type, queue, due, ivl, factor,
                            reps, lapses, left, odue, odid, flags, data)
         VALUES (?1, ?2, ?3, 0, 0, -1, ?4, ?4, 10, 0, 2500, 0, 0, 0, 0, 0, 0, ?5)",
        rusqlite::params![id, nid, DECK_ID, ctype, data],
    )
    .expect("fixture card insert");
}

struct RevlogRow {
    id: i64,
    cid: i64,
    ease: i64,
    ivl: i64,
    last_ivl: i64,
    time: i64,
    rtype: i64,
}

fn insert_revlog(conn: &rusqlite::Connection, r: RevlogRow) {
    conn.execute(
        "INSERT INTO revlog (id, cid, usn, ease, ivl, lastIvl, factor, time, type)
         VALUES (?1, ?2, -1, ?3, ?4, ?5, 2500, ?6, ?7)",
        rusqlite::params![r.id, r.cid, r.ease, r.ivl, r.last_ivl, r.time, r.rtype],
    )
    .expect("fixture revlog insert");
}

/// Build the collection SQLite bytes (uncompressed).
pub fn build_sqlite(opts: &FixtureOpts) -> Vec<u8> {
    let path = unique_path(".sqlite");
    let conn = rusqlite::Connection::open(&path).expect("fixture sqlite create");
    conn.execute_batch(DDL).expect("fixture ddl");

    conn.execute(
        "INSERT INTO col (id, crt, mod, scm, ver, dty, usn, ls, conf, models, decks, dconf, tags)
         VALUES (1, 1600000000, 1700000000000, 1700000000000, ?1, 0, -1, 0, ?2, ?3, ?4, ?5, '{}')",
        rusqlite::params![opts.col_ver, conf_json(), models_json(), decks_json(), dconf_json()],
    )
    .expect("fixture col insert");

    insert_note(&conn, NOTE_1, "Front of note one\u{1f}Back of note one");
    insert_note(&conn, NOTE_2, "Front of note two\u{1f}Back of note two");

    let card1_data = match &opts.card1_data {
        Some(data) => data.as_str(),
        None if opts.fsrs_state => FSRS_DATA_JSON,
        None => "",
    };
    insert_card(&conn, CARD_1, NOTE_1, 2, card1_data);
    insert_card(&conn, CARD_2, NOTE_1, 1, "");
    insert_card(&conn, CARD_3, NOTE_2, 0, "");
    if let Some(sm2) = &opts.card1_sm2 {
        conn.execute(
            "UPDATE cards SET type = ?1, ivl = ?2, factor = ?3, reps = ?4, lapses = ?5
             WHERE id = ?6",
            rusqlite::params![sm2.ctype, sm2.ivl, sm2.factor, sm2.reps, sm2.lapses, CARD_1],
        )
        .expect("fixture sm2 override");
    }
    if opts.orphan_card {
        insert_card(&conn, ORPHAN_CARD, ORPHAN_NID, 2, "");
    }

    if opts.include_reviews {
        insert_revlog(
            &conn,
            RevlogRow {
                id: REV_LEARNING,
                cid: CARD_1,
                ease: 3,
                ivl: NEGATIVE_IVL_MS,
                last_ivl: -600_000,
                time: 1_500,
                rtype: 0,
            },
        );
        insert_revlog(
            &conn,
            RevlogRow {
                id: REV_REVIEW,
                cid: CARD_1,
                ease: 4,
                ivl: 1,
                last_ivl: NEGATIVE_IVL_MS,
                time: 2_300,
                rtype: 1,
            },
        );
        insert_revlog(
            &conn,
            RevlogRow {
                id: REV_RELEARN,
                cid: CARD_2,
                ease: 1,
                ivl: -600_000,
                last_ivl: -600_000,
                time: 4_000,
                rtype: 2,
            },
        );
        insert_revlog(
            &conn,
            RevlogRow {
                id: REV_CRAM,
                cid: CARD_3,
                ease: 2,
                ivl: 3,
                last_ivl: 1,
                time: 5_000,
                rtype: 3,
            },
        );
        if opts.orphan_card {
            insert_revlog(
                &conn,
                RevlogRow {
                    id: REV_ORPHAN,
                    cid: ORPHAN_CARD,
                    ease: 3,
                    ivl: 1,
                    last_ivl: 1,
                    time: 1_000,
                    rtype: 1,
                },
            );
        }
    }

    if opts.legacy_tables {
        conn.execute_batch(
            "CREATE TABLE decks (id integer primary key, name text not null);
             CREATE TABLE models (id integer primary key, name text not null);
             INSERT INTO decks VALUES (1, 'Default (table)');
             INSERT INTO models VALUES (1600000000000, 'Basic (table)');",
        )
        .expect("fixture legacy tables");
    }

    drop(conn);
    let bytes = std::fs::read(&path).expect("fixture sqlite read");
    let _ = std::fs::remove_file(&path);
    bytes
}

/// Wrap SQLite bytes in a real zip under the given collection entry names.
/// Entries named `collection.anki21b` are zstd-compressed (real format).
pub fn build_apkg_multi(names: &[&str], opts: &FixtureOpts) -> Vec<u8> {
    let sqlite = build_sqlite(opts);
    let mut cursor = Cursor::new(Vec::new());
    {
        let mut zw = zip::ZipWriter::new(&mut cursor);
        for name in names {
            let fopts = zip::write::SimpleFileOptions::default();
            zw.start_file(*name, fopts).expect("fixture zip entry");
            if name.ends_with("anki21b") {
                let compressed = zstd::encode_all(&sqlite[..], 0).expect("fixture zstd");
                zw.write_all(&compressed).expect("fixture zip write");
            } else {
                zw.write_all(&sqlite).expect("fixture zip write");
            }
        }
        zw.start_file::<_, ()>("media", Default::default())
            .expect("fixture media entry");
        zw.write_all(b"{}").expect("fixture media write");
        zw.finish().expect("fixture zip finish");
    }
    cursor.into_inner()
}

/// Single-entry `.apkg` (auto-zstd when `collection_name` is `collection.anki21b`).
pub fn build_apkg(collection_name: &str, opts: &FixtureOpts) -> Vec<u8> {
    build_apkg_multi(&[collection_name], opts)
}

/// Zip with no collection entry (only `media`).
pub fn build_zip_without_collection() -> Vec<u8> {
    let mut cursor = Cursor::new(Vec::new());
    {
        let mut zw = zip::ZipWriter::new(&mut cursor);
        zw.start_file::<_, ()>("media", Default::default())
            .expect("fixture zip entry");
        zw.write_all(b"{}").expect("fixture zip write");
        zw.finish().expect("fixture zip finish");
    }
    cursor.into_inner()
}

/// Zip whose `collection.anki2` entry holds arbitrary non-SQLite bytes.
pub fn build_apkg_with_garbage_collection() -> Vec<u8> {
    let mut cursor = Cursor::new(Vec::new());
    {
        let mut zw = zip::ZipWriter::new(&mut cursor);
        zw.start_file::<_, ()>("collection.anki2", Default::default())
            .expect("fixture zip entry");
        zw.write_all(b"definitely not a sqlite database")
            .expect("fixture zip write");
        zw.finish().expect("fixture zip finish");
    }
    cursor.into_inner()
}

/// Zip whose `collection.anki2` is a valid but table-less SQLite file.
pub fn build_apkg_with_empty_database() -> Vec<u8> {
    let path = unique_path(".sqlite");
    {
        let conn = rusqlite::Connection::open(&path).expect("fixture empty db");
        conn.execute_batch("CREATE TABLE placeholder (x integer); DELETE FROM placeholder;")
            .expect("fixture empty db init");
    }
    let sqlite = std::fs::read(&path).expect("fixture empty db read");
    let _ = std::fs::remove_file(&path);

    let mut cursor = Cursor::new(Vec::new());
    {
        let mut zw = zip::ZipWriter::new(&mut cursor);
        zw.start_file::<_, ()>("collection.anki2", Default::default())
            .expect("fixture zip entry");
        zw.write_all(&sqlite).expect("fixture zip write");
        zw.finish().expect("fixture zip finish");
    }
    cursor.into_inner()
}
