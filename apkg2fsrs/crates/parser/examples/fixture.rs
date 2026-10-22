//! Writes a generated Anki collection to disk — used to refresh the
//! `academic-api/tests/fixtures/sample.apkg` integration fixture.
//!
//! ```sh
//! cargo run -p apkg2fsrs-parser --example fixture -- /path/to/sample.apkg
//! ```

use apkg2fsrs_parser::fixtures::{build_apkg, FixtureOpts};

fn main() {
    let path = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "sample.apkg".to_string());
    let bytes = build_apkg("collection.anki2", &FixtureOpts::default());
    std::fs::write(&path, &bytes).expect("write fixture");
    println!("wrote {path} ({} bytes)", bytes.len());
}
