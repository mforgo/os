# apkg2fsrs

**Purpose:** Import Anki .apkg (all 3 formats, fsrsState shortcut), normalize to FSRS review logs, migrate cards to FSRS memory state, validate migration.

**Current status:** Phase 2 — implemented and tested.

**Design docs:** See [../design/03-data-pipeline.md](../design/03-data-pipeline.md) for import/migration details.

## What works

- **Extraction** (`crates/parser`): zip → collection detection by priority
  (`collection.anki21b` > `collection.anki21` > `collection.anki2`), zstd
  decompression of `anki21b`, drift-tolerant raw reads of
  `col`/`notes`/`cards`/`revlog` (+ legacy `decks`/`models` tables).
- **Normalization** (`lib`): revlog → FSRS review mapping (rating, state,
  delta days, duration), sibling keys (`nid:{nid}`), deck/model resolution,
  and the `cards.data` `fsrsState` shortcut (Anki FSRS ≥23.10).
- **Migration** (`lib::migrate`): per-card cascade over the three design
  paths plus a new-card fallback.
  1. `fsrsState` shortcut (no replay) — validated non-empty.
  2. SM-2 only — `fsrsx-core::memory_state_from_sm2` (guardrailed: skips
     corrupt factors/intervals, falls back to replay).
  3. Full revlog replay — deterministic `fsrsx-core` scheduler replay.
  4. No history — stays a new card.
  States are clamped to the scheduler bounds; the report records cards
  migrated per path, skips and warnings.
- **CLI** (`cli`, binary `apkg2fsrs`): `inspect`, `import`, `export-sql`.

## CLI

Build the binary from the repo root (or run `cargo build --release` inside
`apkg2fsrs/`):

```bash
cargo build --release --manifest-path apkg2fsrs/Cargo.toml
# binary: ./apkg2fsrs/target/release/apkg2fsrs
# if it is not on PATH, prefix the commands below with ./apkg2fsrs/target/release/
```

```bash
apkg2fsrs import --input deck.apkg --output ./import.json --validate --report
apkg2fsrs inspect --input deck.apkg [--json]
apkg2fsrs export-sql --input deck.apkg --to ./cards_import.db
```

- `import` writes versioned JSON (cards with migrated FSRS state, normalized
  reviews, report); `--report` prints a human-readable migration report;
  `--validate` exits non-zero on validation failure.
- `export-sql` emits a SQLite database suitable for the academic-api
  `cards.db` (`decks`, `notes`, `cards`, `card_states`, `reviews_fsrs`,
  `siblings`, `fsrs_params`, plus a `meta` provenance table). Idempotent.

## Development

- Build/test: `cargo test --manifest-path apkg2fsrs/Cargo.toml` (from repo root) or `cargo test` here.
- Lint: `cargo clippy --manifest-path apkg2fsrs/Cargo.toml --all-targets -- -D warnings`.
- Depends on the read-only `fsrsx-core` scheduler (path `../fsrsx/crates/core`);
  only the core API (`schedule`/`review`/`memory_state_from_sm2`) is used.
- Tests use synthetic `.apkg` fixtures only (`crates/parser/src/fixtures.rs`) —
  no real user data. Coverage spans all 3 collection formats and all 3
  migration paths.
