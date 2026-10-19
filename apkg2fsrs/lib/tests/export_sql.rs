//! `export-sql` tests: schema, content, provenance, idempotency.

use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};

use apkg2fsrs::{export_sql, inspect_bytes, migrate};
use apkg2fsrs_parser::fixtures as fx;
use apkg2fsrs_parser::fixtures::FixtureOpts;
use rusqlite::Connection;

fn tmp_db() -> PathBuf {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    std::env::temp_dir().join(format!("apkg2fsrs-export-{}-{n}.db", std::process::id()))
}

fn count(conn: &Connection, table: &str) -> i64 {
    conn.query_row(&format!("SELECT count(*) FROM {table}"), [], |r| r.get(0))
        .expect("count query")
}

#[test]
fn export_creates_cards_db_schema_with_content() {
    let bytes = fx::build_apkg("collection.anki21b", &FixtureOpts::default());
    let extraction = inspect_bytes(&bytes, "fixture.apkg").expect("inspect");
    let result = migrate(&extraction);

    let path = tmp_db();
    export_sql(&result, &extraction, &path).expect("export");
    let conn = Connection::open(&path).expect("open exported db");
    let _ = std::fs::remove_file(&path);

    assert_eq!(count(&conn, "cards"), 3);
    assert_eq!(count(&conn, "notes"), 2);
    assert_eq!(count(&conn, "card_states"), 3);
    assert_eq!(count(&conn, "reviews_fsrs"), 4);
    assert_eq!(count(&conn, "siblings"), 2);
    assert_eq!(count(&conn, "fsrs_params"), 1);
    assert!(count(&conn, "decks") >= 1);

    let (difficulty, stability, state, path_name): (f64, f64, i64, String) = conn
        .query_row(
            "SELECT difficulty, stability, state, migration_path FROM card_states WHERE card_id = ?1",
            [fx::CARD_1],
            |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
        )
        .expect("card_states row");
    assert!((difficulty - 6.25).abs() < 1e-9);
    assert!((stability - 12.5).abs() < 1e-9);
    assert_eq!(state, 1, "design §2.3 Review encoding");
    assert_eq!(path_name, "fsrs_state");

    let checksum: String = conn
        .query_row("SELECT value FROM meta WHERE key = 'checksum_sha256'", [], |r| r.get(0))
        .expect("checksum meta");
    assert_eq!(checksum.len(), 64);
    let format: String = conn
        .query_row("SELECT value FROM meta WHERE key = 'collection_format'", [], |r| r.get(0))
        .expect("format meta");
    assert_eq!(format, "collection.anki21b");
    let paths_json: String = conn
        .query_row("SELECT value FROM meta WHERE key = 'migration_paths'", [], |r| r.get(0))
        .expect("paths meta");
    assert!(paths_json.contains("fsrs_state"));

    let rf: i64 = conn
        .query_row(
            "SELECT rating FROM reviews_fsrs WHERE card_id = ?1 AND review_time = ?2",
            rusqlite::params![fx::CARD_1, fx::REV_LEARNING],
            |r| r.get(0),
        )
        .expect("review row");
    assert_eq!(rf, 3, "learning ease preserved");
}

#[test]
fn export_is_idempotent_over_existing_file() {
    let bytes = fx::build_apkg("collection.anki2", &FixtureOpts::default());
    let extraction = inspect_bytes(&bytes, "fixture.apkg").expect("inspect");
    let result = migrate(&extraction);

    let path = tmp_db();
    export_sql(&result, &extraction, &path).expect("first export");
    export_sql(&result, &extraction, &path).expect("second export");

    let conn = Connection::open(&path).expect("open exported db");
    let _ = std::fs::remove_file(&path);

    assert_eq!(count(&conn, "cards"), 3);
    assert_eq!(count(&conn, "card_states"), 3);
    assert_eq!(count(&conn, "reviews_fsrs"), 4);
    assert_eq!(count(&conn, "meta"), 9);
}
