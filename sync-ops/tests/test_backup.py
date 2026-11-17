"""SQLite backup, manifest, retention and cloud-copy tests."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from conftest import BACKUP, FakeAge, run

ARTIFACT_RE = re.compile(
    r"^academic-os-(?P<name>.+)__(?P<stamp>\d{8}T\d{6}Z(?:-\d+)?)\.db"
    r"(?P<zst>\.zst)?(?P<age>\.age)?$"
)


def _base_env(fake=None):
    env = fake.env() if fake else os.environ.copy()
    for name in (
        "BACKUP_CLOUD_PREFIX",
        "BACKUP_LOCAL_DIR",
        "BACKUP_RETENTION_DAYS",
        "ACADEMIC_API_DATA_DIR",
        "OS_AGE_RECIPIENT",
        "OS_AGE_IDENTITY",
    ):
        env.pop(name, None)
    return env


def _make_db(path: Path, rows: int = 2, keep_open: bool = False):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    conn.executemany("INSERT INTO cards(name) VALUES (?)", [(f"card-{i}",) for i in range(rows)])
    conn.commit()
    if not keep_open:
        conn.close()
        return None
    return conn


def _run_backup(data_dir, backup_dir, *extra, env=None):
    return run(
        [
            sys.executable,
            BACKUP,
            "--data-dir",
            data_dir,
            "--backup-dir",
            backup_dir,
            *extra,
        ],
        env=env or _base_env(),
    )


def _manifest(backup_dir: Path) -> dict:
    return json.loads((backup_dir / "backup_manifest.json").read_text(encoding="utf-8"))


def test_backup_help():
    result = run([sys.executable, BACKUP, "--help"])
    assert result.returncode == 0
    assert "--cloud-prefix" in result.stdout
    assert "--retention-days" in result.stdout


def test_backup_wal_snapshot_and_manifest(tmp_path):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    conn = _make_db(data_dir / "cards.db", rows=3, keep_open=True)
    try:
        result = _run_backup(data_dir, backup_dir, "--no-compress")
    finally:
        conn.close()
    assert result.returncode == 0, result.stderr

    manifest = _manifest(backup_dir)
    assert manifest["host"]
    assert manifest["compression"] == "none"
    assert manifest["created_at"].endswith("Z")
    assert manifest["wal_checkpointed_at"].endswith("Z")
    assert len(manifest["databases"]) == 1
    entry = manifest["databases"][0]
    artifact = Path(entry["path"])
    assert artifact.exists()
    assert entry["name"] == "cards.db"
    assert entry["size_bytes"] == artifact.stat().st_size
    assert entry["sha256"] == hashlib.sha256(artifact.read_bytes()).hexdigest()

    restored = sqlite3.connect(artifact)
    try:
        assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert restored.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 3
    finally:
        restored.close()


def test_backup_retention_only_removes_tool_artifacts(tmp_path):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    backup_dir.mkdir()
    _make_db(data_dir / "cards.db")

    old_stamp = "20200101T000000Z"
    old_artifact = backup_dir / f"academic-os-cards__{old_stamp}.db"
    old_artifact.write_bytes(b"old backup")
    arbitrary = backup_dir / "notes.txt"
    arbitrary.write_text("not mine", encoding="utf-8")
    arbitrary_dir = backup_dir / "keep-dir"
    arbitrary_dir.mkdir()
    ancient = time.time() - 10 * 86400
    for path in (old_artifact, arbitrary):
        os.utime(path, (ancient, ancient))
    os.utime(arbitrary_dir, (ancient, ancient))

    result = _run_backup(data_dir, backup_dir, "--no-compress", "--retention-days", "1")
    assert result.returncode == 0, result.stderr
    assert not old_artifact.exists()
    assert arbitrary.exists()
    assert arbitrary_dir.exists()
    current = [p for p in backup_dir.glob("academic-os-cards__*") if p != old_artifact]
    assert current, "new backup artifact missing"


def test_backup_skips_cloud_when_prefix_unset(tmp_path, fake_rclone):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    _make_db(data_dir / "cards.db")
    env = _base_env(fake_rclone)
    result = _run_backup(data_dir, backup_dir, "--no-compress", env=env)
    assert result.returncode == 0, result.stderr
    assert fake_rclone.invocations() == []


def test_backup_copies_to_cloud_prefix_when_set(tmp_path, fake_rclone):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    _make_db(data_dir / "cards.db")
    # design/10 §10.20: cloud copy requires age encryption.
    fake_age = FakeAge(tmp_path)
    env = fake_age.env(_base_env(fake_rclone))
    result = _run_backup(
        data_dir,
        backup_dir,
        "--no-compress",
        "--age-recipient",
        "age1EXAMPLE",
        "--cloud-prefix",
        "cesnet:._backups/sqlite",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    invocations = fake_rclone.invocations()
    assert invocations
    for argv in invocations:
        assert argv[0] == "copy"
        assert re.search(r"cesnet:\._backups/sqlite/\d{4}/\d{2}/$", argv[2])
    copied = [Path(argv[1]).name for argv in invocations]
    assert "backup_manifest.json" in copied


def test_backup_dry_run_writes_nothing(tmp_path, fake_rclone):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    _make_db(data_dir / "cards.db")
    env = _base_env(fake_rclone)
    result = _run_backup(
        data_dir,
        backup_dir,
        "--dry-run",
        "--cloud-prefix",
        "cesnet:._backups/sqlite",
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "DRY-RUN" in result.stdout
    assert not backup_dir.exists()
    assert fake_rclone.invocations() == []


def test_backup_compresses_with_zstd_when_available(tmp_path):
    if not shutil.which("zstd"):
        pytest.skip("zstd not installed")
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    _make_db(data_dir / "cards.db")
    result = _run_backup(data_dir, backup_dir, "--retention-days", "0")
    assert result.returncode == 0, result.stderr
    manifest = _manifest(backup_dir)
    assert manifest["compression"] == "zstd"
    artifact = Path(manifest["databases"][0]["path"])
    assert artifact.suffix == ".zst"
    unpacked = tmp_path / "unpacked.db"
    zstd = shutil.which("zstd")
    run([zstd, "-d", "-q", "-f", artifact, "-o", unpacked])
    conn = sqlite3.connect(unpacked)
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 2
    finally:
        conn.close()


def test_backup_fails_without_databases(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    result = _run_backup(data_dir, tmp_path / "backups", "--no-compress")
    assert result.returncode != 0
    assert "no *.db" in result.stderr
