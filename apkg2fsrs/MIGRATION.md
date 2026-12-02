# apkg2fsrs Migration Guide

See [fsrsx/MIGRATION.md](../fsrsx/MIGRATION.md) for overall approach.

## Usage
```bash
# from the repo root
cargo build --release --manifest-path apkg2fsrs/Cargo.toml
# binary: ./apkg2fsrs/target/release/apkg2fsrs
# if it is not on PATH, prefix the commands below with ./apkg2fsrs/target/release/

apkg2fsrs import --input deck.apkg --output normalized.json --validate --report
apkg2fsrs export-sql --input deck.apkg --to cards_import.db
```

`export-sql` reads the `.apkg` directly (it re-runs the import internally); pass
the collection, not the normalized JSON. `import` writes the normalized JSON
used for inspection or downstream tooling.

## Supported formats
- APKG format variants encountered in the wild (all 3 common layouts). 
- Prefers `fsrsState` (shortcut). Falls back to SM-2 conversion or full replay.

## Reports
The tool produces a migration report with counts (cards/reviews), shortcut usage, and validation warnings. Treat warnings as actionable.
