#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 2 ]; then
  echo "usage: $0 <backup-db-file> <target-db-name|target-path>" >&2
  exit 2
fi

SRC="$1"
TARGET="$2"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA_DIR="${ACADEMIC_API_DATA_DIR:-$ROOT/data}"

if [[ "$TARGET" != /* ]]; then
  TARGET="$DATA_DIR/$TARGET"
fi

[ -f "$SRC" ] || { echo "missing backup: $SRC" >&2; exit 1; }
mkdir -p "$(dirname "$TARGET")"
cp "$SRC" "$TARGET"
echo "restored $SRC -> $TARGET"
