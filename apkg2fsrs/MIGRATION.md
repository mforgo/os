# apkg2fsrs Migration Guide

See [fsrsx/MIGRATION.md](../fsrsx/MIGRATION.md) for overall approach.

## Usage
```bash
apkg2fsrs import --apkg deck.apkg --out normalized.json
apkg2fsrs export-sql --input normalized.json --db cards.db
```

## Supported formats
- APKG format variants encountered in the wild (all 3 common layouts). 
- Prefers `fsrsState` (shortcut). Falls back to SM-2 conversion or full replay.

## Reports
The tool produces a migration report with counts (cards/reviews), shortcut usage, and validation warnings. Treat warnings as actionable.
