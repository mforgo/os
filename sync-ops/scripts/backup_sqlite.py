#!/usr/bin/env python3
"""Consistent SQLite backups + manifest + retention (design/07 §7.1.2).

The backup uses :meth:`sqlite3.Connection.backup` (the SQLite online backup
API), so it is consistent even when the source database is in WAL mode and the
application is still writing. A raw file copy is deliberately never used.

Outputs, by default in ``$BACKUP_LOCAL_DIR`` (``~/.local/share/academic-os/backups``):

  academic-os-<db>__<UTC-stamp>.db[.zst][.age]
  backup_manifest.json

The manifest is the machine-readable hand-off to the restore drill and records
paths, sizes, SHA-256 digests, per-database sizes, ``wal_checkpointed_at``,
``created_at``, host, compression and encryption. Only files matching the
tool-owned artifact pattern are ever pruned.

Life OS (design/10 §10.20, D8): when ``OS_AGE_RECIPIENT`` is configured, every
snapshot is encrypted with ``age`` (after optional zstd compression) before it
leaves the host. Cloud copy is REFUSED without a recipient — an unencrypted
finance/medical backup must never reach ownCloud. A configured recipient with
a missing ``age`` binary is a hard error, not a silent downgrade.

Stdlib only. Optional external tools: ``zstd`` (compression), ``age``
(encryption) and ``rclone`` (cloud copy). All are invoked through PATH so tests
can use shims.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_NAME = "backup_manifest.json"
ARTIFACT_RE = re.compile(
    r"^academic-os-(?P<name>.+)__(?P<stamp>\d{8}T\d{6}Z(?:-\d+)?)\.db"
    r"(?P<zst>\.zst)?(?P<age>\.age)?$"
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    return (dt or _utcnow()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot(src: Path, dest: Path) -> None:
    """Make a consistent snapshot of ``src`` at ``dest`` via SQLite backup API."""
    src_conn = sqlite3.connect(str(src), timeout=30)
    try:
        # Best-effort: folding the WAL keeps the snapshot small and records a
        # meaningful wal_checkpointed_at. The backup API itself is WAL-safe
        # even if this is busy and returns without completing.
        try:
            src_conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        except sqlite3.DatabaseError:
            pass
        dest_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dest_conn)
            row = dest_conn.execute("PRAGMA integrity_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                raise RuntimeError(f"integrity_check failed for snapshot of {src.name}: {row!r}")
        finally:
            dest_conn.close()
    finally:
        src_conn.close()


def _unique_artifact(backup_dir: Path, stem: str, stamp: str) -> Path:
    candidate = backup_dir / f"academic-os-{stem}__{stamp}.db"
    counter = 1
    while any(
        Path(f"{candidate}{suffix}").exists()
        for suffix in ("", ".zst", ".age", ".zst.age")
    ):
        candidate = backup_dir / f"academic-os-{stem}__{stamp}-{counter}.db"
        counter += 1
    return candidate


def _encrypt(path: Path, recipient: str, age_bin: str) -> tuple[Path, str]:
    """Encrypt ``path`` to a recipient with age; remove the plaintext."""
    encrypted = Path(f"{path}.age")
    subprocess.run(
        [age_bin, "--encrypt", "--recipient", recipient, "--output", str(encrypted), str(path)],
        check=True,
    )
    path.unlink()
    return encrypted, "age"


def _compress(path: Path, zstd: str | None) -> tuple[Path, str]:
    """Compress ``path`` with zstd if available; return (final_path, mode)."""
    if not zstd:
        return path, "none"
    compressed = Path(f"{path}.zst")
    subprocess.run(
        [zstd, "-19", "-q", "-f", str(path), "-o", str(compressed)],
        check=True,
    )
    path.unlink()
    return compressed, "zstd"


def _prune(backup_dir: Path, retention_days: int, keep: set[Path]) -> list[str]:
    """Delete only tool-owned artifacts older than the retention window."""
    if retention_days <= 0:
        return []
    cutoff = _utcnow().timestamp() - retention_days * 86400
    removed: list[str] = []
    for entry in sorted(backup_dir.iterdir()):
        if not entry.is_file() or entry in keep:
            continue
        if not ARTIFACT_RE.match(entry.name):
            continue
        try:
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed.append(entry.name)
        except FileNotFoundError:
            continue
    return removed


def _cloud_copy(files: list[Path], prefix: str, dry_run: bool) -> None:
    remote_dir = f"{prefix.rstrip('/')}/{_utcnow():%Y/%m}/"
    if dry_run:
        for path in files:
            print(f"DRY-RUN: rclone copy {path} {remote_dir}")
        return
    if not shutil.which("rclone"):
        raise RuntimeError("--cloud-prefix is set but rclone is not on PATH")
    for path in files:
        print(f"CLOUD: rclone copy {path} {remote_dir}")
        subprocess.run(["rclone", "copy", str(path), remote_dir], check=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="backup_sqlite.py",
        description=(
            "Create consistent SQLite snapshots, write backup_manifest.json, "
            "optionally copy to a cloud prefix and prune old local artifacts."
        ),
        epilog=(
            "Environment: ACADEMIC_API_DATA_DIR, BACKUP_LOCAL_DIR, "
            "BACKUP_CLOUD_PREFIX, BACKUP_RETENTION_DAYS. Never prints secrets."
        ),
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("ACADEMIC_API_DATA_DIR", "data"),
        help="directory containing *.db (default: $ACADEMIC_API_DATA_DIR or 'data')",
    )
    parser.add_argument(
        "--backup-dir",
        default=os.environ.get(
            "BACKUP_LOCAL_DIR", "~/.local/share/academic-os/backups"
        ),
        help="local backup directory (default: $BACKUP_LOCAL_DIR)",
    )
    parser.add_argument(
        "--cloud-prefix",
        default=os.environ.get("BACKUP_CLOUD_PREFIX") or None,
        help="rclone prefix, e.g. cesnet:._backups/sqlite (default: $BACKUP_CLOUD_PREFIX; unset = no copy)",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=int(os.environ.get("BACKUP_RETENTION_DAYS", "90")),
        help="prune tool-owned artifacts older than N days (default: $BACKUP_RETENTION_DAYS or 90)",
    )
    parser.add_argument(
        "--no-compress",
        action="store_true",
        help="keep snapshots as plain .db even when zstd is available (tests/debug)",
    )
    parser.add_argument(
        "--age-recipient",
        default=os.environ.get("OS_AGE_RECIPIENT") or None,
        help="age public-key recipient (default: $OS_AGE_RECIPIENT; required for cloud copy)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show what would happen; make no snapshots, manifest, prune or copy",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    data_dir = Path(os.path.expanduser(args.data_dir))
    backup_dir = Path(os.path.expanduser(args.backup_dir)).resolve()
    retention_days = args.retention_days
    cloud_prefix = (args.cloud_prefix or "").strip()
    age_recipient = (args.age_recipient or "").strip()
    age_bin = shutil.which("age")

    if retention_days < 0:
        print("ERROR: --retention-days must be >= 0", file=sys.stderr)
        return 1
    # Life OS §10.20: never upload an unencrypted backup (finance/medical data).
    # A dry run copies nothing, so it needs no recipient.
    if cloud_prefix and not age_recipient and not args.dry_run:
        print(
            "ERROR: --cloud-prefix requires OS_AGE_RECIPIENT (refusing to upload unencrypted backups)",
            file=sys.stderr,
        )
        return 1
    if age_recipient and not age_bin and not args.dry_run:
        print("ERROR: OS_AGE_RECIPIENT is set but the 'age' binary is not on PATH", file=sys.stderr)
        return 1
    if not data_dir.is_dir():
        print(f"ERROR: data directory does not exist: {data_dir}", file=sys.stderr)
        return 1

    sources = sorted(p for p in data_dir.glob("*.db") if p.is_file())
    if not sources:
        print(f"ERROR: no *.db files found in {data_dir}", file=sys.stderr)
        return 1

    if args.dry_run:
        for src in sources:
            print(f"DRY-RUN: would snapshot {src} -> {backup_dir}/academic-os-{src.stem}__<stamp>.db")
        if cloud_prefix:
            print(f"DRY-RUN: would copy artifacts to {cloud_prefix.rstrip('/')}/{_utcnow():%Y/%m}/")
        print("DRY-RUN: no files written")
        return 0

    backup_dir.mkdir(parents=True, exist_ok=True)
    now = _utcnow()
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    zstd = None if args.no_compress else shutil.which("zstd")

    databases: list[dict[str, object]] = []
    files: list[Path] = []
    keep: set[Path] = set()
    wal_checkpointed_at = _iso(now)

    try:
        for src in sources:
            db_path = _unique_artifact(backup_dir, src.stem, stamp)
            try:
                _snapshot(src, db_path)
            except Exception:
                db_path.unlink(missing_ok=True)
                raise
            original_size = db_path.stat().st_size
            final_path, compression = _compress(db_path, zstd)
            encryption = "none"
            if age_recipient and age_bin:
                final_path, encryption = _encrypt(final_path, age_recipient, age_bin)
            keep.add(final_path)
            final_size = final_path.stat().st_size
            entry = {
                "name": src.name,
                "source": str(src.resolve()),
                "path": str(final_path),
                "size": final_size,
                "size_bytes": final_size,
                "uncompressed_size_bytes": original_size,
                "sha256": _sha256(final_path),
                "compression": compression,
                "encryption": encryption,
                "wal_checkpointed_at": wal_checkpointed_at,
            }
            databases.append(entry)
            files.append(final_path)
            print(
                f"BACKUP: {src.name} -> {final_path.name} "
                f"({entry['size_bytes']} bytes, sha256={entry['sha256'][:12]}…, "
                f"{compression}, {encryption})"
            )

        manifest = {
            "created_at": _iso(now),
            "host": socket.gethostname(),
            "compression": (zstd and "zstd") or "none",
            "encryption": "age" if age_recipient else "none",
            "wal_checkpointed_at": wal_checkpointed_at,
            "data_dir": str(data_dir.resolve()),
            "backup_dir": str(backup_dir),
            "retention_days": retention_days,
            "databases": databases,
            "files": [
                {
                    "path": str(path),
                    "name": path.name,
                    "size": path.stat().st_size,
                    "size_bytes": path.stat().st_size,
                    "sha256": _sha256(path),
                }
                for path in files
            ],
        }
        manifest_path = backup_dir / MANIFEST_NAME
        tmp_manifest = backup_dir / f".{MANIFEST_NAME}.tmp"
        tmp_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp_manifest, manifest_path)
        print(f"MANIFEST: {manifest_path}")

        removed = _prune(backup_dir, retention_days, keep)
        for name in removed:
            print(f"PRUNE: removed {name} (older than {retention_days} days)")

        if cloud_prefix:
            _cloud_copy(files + [manifest_path], cloud_prefix, dry_run=False)
    except (OSError, sqlite3.Error, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: backup failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
