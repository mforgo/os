#!/usr/bin/env python3
"""Restore drill for SQLite backups (design/07 §7.5).

Picks the newest local backup set, restores every database into a temporary
directory (never into the production data directory), runs
``PRAGMA integrity_check`` and prints per-table row counts. This is the
non-production restore test required before go-live.

Stdlib only. Uses external ``zstd -d`` only when the selected artifact is
``.zst`` compressed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST_NAME = "backup_manifest.json"
ARTIFACT_RE = re.compile(
    r"^academic-os-(?P<name>.+)__(?P<stamp>\d{8}T\d{6}Z(?:-\d+)?)\.db(?P<zst>\.zst)?$"
)


def _is_within(path: Path, directory: Path) -> bool:
    try:
        path.resolve().relative_to(directory.resolve())
        return True
    except ValueError:
        return False


def _from_manifest(backup_dir: Path, manifest_path: Path | None = None) -> list[tuple[str, Path]]:
    manifest_path = manifest_path or (backup_dir / MANIFEST_NAME)
    if not manifest_path.exists():
        return []
    base_dir = manifest_path.parent
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries: list[tuple[str, Path]] = []
    for item in data.get("databases", []):
        raw = item.get("path")
        if not raw:
            continue
        name = Path(item.get("name") or raw).name
        candidate = Path(os.path.expanduser(str(raw)))
        if not candidate.is_absolute():
            candidate = base_dir / candidate
        if not candidate.exists():
            candidate = base_dir / Path(raw).name
        if not candidate.exists() or not _is_within(candidate, base_dir):
            continue
        entries.append((name, candidate))
    return entries


def _discover_latest(backup_dir: Path) -> list[tuple[str, Path]]:
    latest: dict[str, tuple[str, float, Path]] = {}
    for entry in backup_dir.iterdir():
        if not entry.is_file():
            continue
        match = ARTIFACT_RE.match(entry.name)
        if not match:
            continue
        name = f"{match.group('name')}.db"
        stamp = match.group("stamp")
        mtime = entry.stat().st_mtime
        current = latest.get(name)
        if current is None or (stamp, mtime) > (current[0], current[1]):
            latest[name] = (stamp, mtime, entry)
    return [(name, item[2]) for name, item in sorted(latest.items())]


def _restore_one(source: Path, target: Path) -> None:
    if source.suffix == ".zst":
        zstd = shutil.which("zstd")
        if not zstd:
            raise RuntimeError(f"cannot decompress {source.name}: zstd not on PATH")
        subprocess.run(
            [zstd, "-d", "-q", "-f", str(source), "-o", str(target)],
            check=True,
        )
    else:
        shutil.copy2(source, target)


def _inspect(db_path: Path) -> tuple[str, dict[str, int]]:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        integrity = str(row[0]) if row else "no result"
        tables = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        counts: dict[str, int] = {}
        for table in tables:
            quoted = '"' + str(table).replace('"', '""') + '"'
            counts[str(table)] = int(conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
        return integrity, counts
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="restore_drill.py",
        description=(
            "Restore the newest local SQLite backup into a temporary directory, "
            "verify integrity and report table row counts. Production data is "
            "never touched."
        ),
        epilog="Environment: BACKUP_LOCAL_DIR. Exit 0 on success, 1 on failure.",
    )
    parser.add_argument(
        "--backup-dir",
        default=os.environ.get(
            "BACKUP_LOCAL_DIR", "~/.local/share/academic-os/backups"
        ),
        help="local backup directory (default: $BACKUP_LOCAL_DIR)",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help=f"explicit manifest path (default: <backup-dir>/{MANIFEST_NAME})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    backup_dir = Path(os.path.expanduser(args.backup_dir)).resolve()

    if not backup_dir.is_dir():
        print(f"ERROR: backup directory does not exist: {backup_dir}", file=sys.stderr)
        return 1

    manifest_path = None
    if args.manifest:
        manifest_path = Path(os.path.expanduser(args.manifest)).resolve()
        if not manifest_path.exists():
            print(f"ERROR: manifest does not exist: {manifest_path}", file=sys.stderr)
            return 1
    entries = _from_manifest(backup_dir, manifest_path)

    source = "manifest"
    if args.manifest and not entries:
        print(f"ERROR: manifest has no usable database entries: {manifest_path}", file=sys.stderr)
        return 1
    if not entries:
        entries = _discover_latest(backup_dir)
        source = "artifact scan"

    if not entries:
        print(f"ERROR: no restorable backups found in {backup_dir}", file=sys.stderr)
        return 1

    print(f"RESTORE DRILL: {len(entries)} database(s) from {source} in {backup_dir}")
    failed = False
    with tempfile.TemporaryDirectory(prefix="academic-os-restore-") as tmp:
        tmp_dir = Path(tmp)
        for name, artifact in entries:
            target = tmp_dir / Path(name).name
            try:
                _restore_one(artifact, target)
                integrity, counts = _inspect(target)
            except (OSError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
                failed = True
                print(f"{name}: FAILED: {exc}", file=sys.stderr)
                continue
            status = "ok" if integrity.lower() == "ok" else "FAILED"
            if status != "ok":
                failed = True
            print(f"{name}: integrity={status} ({artifact.name})")
            for table, count in counts.items():
                print(f"  {table}: {count} rows")

    if failed:
        print("OVERALL: FAILED", file=sys.stderr)
        return 1
    print("OVERALL: restore drill passed (temporary copy only; production untouched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
