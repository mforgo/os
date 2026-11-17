#!/usr/bin/env python3
"""Restore SQLite databases from a backup manifest (design/10 §10.20).

Encrypted archives (``.age``) require an age identity — the restore FAILS
loudly without one instead of silently producing garbage. Compressed archives
(``.zst``) are decompressed first. Every decrypted file is verified against
the SHA-256 recorded in the manifest before it is restored.

Restore uses the SQLite online backup API, so a restored database is
consistent and does not depend on a raw file copy.

External tools: ``age`` (decrypt) and ``zstd`` (decompress), invoked via PATH
so tests can use shims. Stdlib otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST_NAME = "backup_manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decompress(path: Path, zstd_bin: str, work_dir: Path) -> Path:
    target = work_dir / path.name.removesuffix(".zst")
    subprocess.run([zstd_bin, "-d", "-q", "-f", str(path), "-o", str(target)], check=True)
    return target


def _decrypt(path: Path, identity: str, age_bin: str, work_dir: Path) -> Path:
    target = work_dir / path.name.removesuffix(".age")
    subprocess.run(
        [age_bin, "--decrypt", "--identity", identity, "--output", str(target), str(path)],
        check=True,
    )
    return target


def _restore(src: Path, dest: Path) -> None:
    """Consistently copy ``src`` over ``dest`` via the SQLite backup API."""
    src_conn = sqlite3.connect(str(src))
    try:
        row = src_conn.execute("PRAGMA integrity_check").fetchone()
        if not row or str(row[0]).lower() != "ok":
            raise RuntimeError(f"integrity_check failed for {src.name}: {row!r}")
        dest_conn = sqlite3.connect(str(dest))
        try:
            src_conn.backup(dest_conn)
        finally:
            dest_conn.close()
    finally:
        src_conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="restore_sqlite.py",
        description="Restore databases from backup_manifest.json with age/zstd support.",
        epilog="Environment: OS_AGE_IDENTITY (private key path). Never prints secrets.",
    )
    parser.add_argument(
        "--backup-dir",
        default=os.environ.get("BACKUP_LOCAL_DIR", "~/.local/share/academic-os/backups"),
        help="directory holding the manifest and artifacts",
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("ACADEMIC_API_DATA_DIR", "data"),
        help="target SQLite data directory",
    )
    parser.add_argument("--manifest", default=None, help="manifest path (default: <backup-dir>/backup_manifest.json)")
    parser.add_argument(
        "--age-identity",
        default=os.environ.get("OS_AGE_IDENTITY") or None,
        help="age private key file (default: $OS_AGE_IDENTITY; required for .age artifacts)",
    )
    parser.add_argument("--dry-run", action="store_true", help="validate the plan without restoring")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    backup_dir = Path(os.path.expanduser(args.backup_dir)).resolve()
    data_dir = Path(os.path.expanduser(args.data_dir)).resolve()
    manifest_path = Path(args.manifest) if args.manifest else backup_dir / MANIFEST_NAME
    identity = args.age_identity

    if not manifest_path.is_file():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read manifest: {exc}", file=sys.stderr)
        return 1

    databases = manifest.get("databases")
    if not isinstance(databases, list) or not databases:
        print("ERROR: manifest has no database entries", file=sys.stderr)
        return 1

    encrypted = [entry for entry in databases if str(entry.get("path", "")).endswith(".age")]
    if encrypted and not identity:
        print(
            "ERROR: archive is age-encrypted but no OS_AGE_IDENTITY was provided — refusing to restore",
            file=sys.stderr,
        )
        return 1
    if encrypted and not shutil.which("age"):
        print("ERROR: archive is age-encrypted but the 'age' binary is not on PATH", file=sys.stderr)
        return 1
    if any(str(entry.get("path", "")).endswith(".zst") or str(entry.get("path", "")).endswith(".zst.age") for entry in databases) and not shutil.which("zstd"):
        print("ERROR: archive is zstd-compressed but the 'zstd' binary is not on PATH", file=sys.stderr)
        return 1

    if args.dry_run:
        for entry in databases:
            print(f"DRY-RUN: would restore {entry.get('name')} from {entry.get('path')}")
        return 0

    if not data_dir.is_dir():
        print(f"ERROR: data directory does not exist: {data_dir}", file=sys.stderr)
        return 1

    age_bin = shutil.which("age") or "age"
    zstd_bin = shutil.which("zstd") or "zstd"
    try:
        with tempfile.TemporaryDirectory(prefix="academic-restore-") as tmp:
            work_dir = Path(tmp)
            for entry in databases:
                # Resolve against --backup-dir FIRST: manifests record the
                # original absolute path, which would otherwise silently point
                # at another archive when restoring a copied/moved backup set.
                artifact = backup_dir / Path(str(entry["path"])).name
                if not artifact.is_file():
                    artifact = Path(str(entry["path"]))
                # The manifest records the SHA-256 of the artifact AS STORED
                # (encrypted + compressed), so verify it before transforming.
                artifact_sha = _sha256(artifact)
                expected = str(entry.get("sha256", ""))
                if expected and artifact_sha != expected:
                    raise RuntimeError(
                        f"SHA-256 mismatch for {entry.get('name')}: "
                        f"expected {expected[:12]}…, got {artifact_sha[:12]}…"
                    )
                current = artifact
                if current.name.endswith(".age"):
                    current = _decrypt(current, str(identity), age_bin, work_dir)
                if current.name.endswith(".zst"):
                    current = _decompress(current, zstd_bin, work_dir)
                dest = data_dir / str(entry["name"])
                _restore(current, dest)
                print(f"RESTORED: {dest} (sha256={artifact_sha[:12]}…)")
    except (OSError, RuntimeError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f"ERROR: restore failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
