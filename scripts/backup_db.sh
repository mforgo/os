#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${ACADEMIC_API_DATA_DIR:-$ROOT/data}"
OUT_DIR="${1:-$ROOT/backups}"
TS="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$OUT_DIR"

for db in cards.db grades.db jobs.db meta.db; do
  src="$DATA_DIR/$db"
  [ -f "$src" ] || continue
  sqlite3 "$src" ".backup '$OUT_DIR/${db%.db}-$TS.db'"
done

echo "backup ok: $OUT_DIR"
