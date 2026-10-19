use std::path::PathBuf;
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};

use apkg2fsrs_parser::fixtures::{FixtureOpts, TempFixture};
use apkg2fsrs_parser::fixtures as fx;

fn bin() -> Command {
    Command::new(env!("CARGO_BIN_EXE_apkg2fsrs"))
}

fn fixture_apkg(opts: &FixtureOpts) -> TempFixture {
    TempFixture::write(&fx::build_apkg("collection.anki21b", opts), ".apkg")
}

fn tmp_out(suffix: &str) -> PathBuf {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let n = COUNTER.fetch_add(1, Ordering::Relaxed);
    std::env::temp_dir().join(format!("apkg2fsrs-cli-{}-{n}{suffix}", std::process::id()))
}

#[test]
fn inspect_human_table_exits_zero() {
    let tmp = fixture_apkg(&FixtureOpts::default());
    let out = bin()
        .args(["inspect", "--input"])
        .arg(tmp.path())
        .output()
        .expect("run binary");
    assert!(out.status.success(), "stderr: {}", String::from_utf8_lossy(&out.stderr));
    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(stdout.contains("apkg2fsrs inspect report"));
    assert!(stdout.contains("collection.anki21b"));
    assert!(stdout.contains("shortcut used"));
    assert!(stdout.contains("checksum sha256"));
}

#[test]
fn inspect_json_emits_versioned_report() {
    let tmp = fixture_apkg(&FixtureOpts::default());
    let out = bin()
        .args(["inspect", "--input"])
        .arg(tmp.path())
        .arg("--json")
        .output()
        .expect("run binary");
    assert!(out.status.success());
    let value: serde_json::Value = serde_json::from_slice(&out.stdout).expect("valid JSON");
    assert_eq!(value["schema_version"], 1);
    assert_eq!(value["counts"]["reviews"], 4);
    assert_eq!(value["counts"]["cards"], 3);
    assert_eq!(value["source"]["collection_format"], "collection.anki21b");
    assert!(value["source"]["checksum_sha256"].as_str().unwrap().len() == 64);
}

#[test]
fn inspect_corrupt_input_exits_nonzero() {
    let tmp = TempFixture::write(b"this is not a zip file at all", ".apkg");
    let out = bin()
        .args(["inspect", "--input"])
        .arg(tmp.path())
        .output()
        .expect("run binary");
    assert!(!out.status.success());
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(stderr.contains("not_zip"), "stderr: {stderr}");
}

#[test]
fn inspect_missing_file_exits_nonzero() {
    let out = bin()
        .args(["inspect", "--input", "/nonexistent/deck.apkg"])
        .output()
        .expect("run binary");
    assert!(!out.status.success());
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(stderr.contains("[io]"), "stderr: {stderr}");
}

#[test]
fn import_writes_json_and_prints_migration_report() {
    let apkg = fixture_apkg(&FixtureOpts::default());
    let out_path = tmp_out(".json");
    let out = bin()
        .args(["import", "--input"])
        .arg(apkg.path())
        .arg("--output")
        .arg(&out_path)
        .args(["--validate", "--report"])
        .output()
        .expect("run binary");
    assert!(
        out.status.success(),
        "stderr: {}",
        String::from_utf8_lossy(&out.stderr)
    );

    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(stdout.contains("apkg2fsrs migration report"));
    assert!(stdout.contains("path 1 fsrsState"));

    let json: serde_json::Value =
        serde_json::from_slice(&std::fs::read(&out_path).expect("output written")).expect("json");
    let _ = std::fs::remove_file(&out_path);

    assert_eq!(json["schema_version"], 1);
    assert_eq!(json["cards"].as_array().unwrap().len(), 3);
    assert_eq!(json["reviews"].as_array().unwrap().len(), 4);
    assert_eq!(json["report"]["migration_paths"]["fsrs_state"], 1);
    assert_eq!(json["report"]["migration_paths"]["replay"], 2);
}

#[test]
fn import_missing_input_exits_nonzero() {
    let out = bin()
        .args([
            "import",
            "--input",
            "/nonexistent/deck.apkg",
            "--output",
            "/tmp/unused.json",
        ])
        .output()
        .expect("run binary");
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("[io]"));
}

#[test]
fn export_sql_writes_sqlite_database() {
    let apkg = fixture_apkg(&FixtureOpts::default());
    let db_path = tmp_out(".db");
    let out = bin()
        .args(["export-sql", "--input"])
        .arg(apkg.path())
        .arg("--to")
        .arg(&db_path)
        .output()
        .expect("run binary");
    assert!(
        out.status.success(),
        "stderr: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(String::from_utf8_lossy(&out.stdout).contains("exported 3 cards"));

    let bytes = std::fs::read(&db_path).expect("db written");
    let _ = std::fs::remove_file(&db_path);
    assert_eq!(&bytes[..16], b"SQLite format 3\0");
}

#[test]
fn export_sql_missing_input_exits_nonzero() {
    let out = bin()
        .args(["export-sql", "--input", "deck.apkg", "--to", "/tmp/unused.db"])
        .output()
        .expect("run binary");
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("[io]"));
}
