"""Encrypted backup / restore tests (design/10 §10.20, D8).

Verifies the age encryption path end-to-end with a fake ``age`` binary:
- cloud copy is refused without OS_AGE_RECIPIENT (no plaintext finance/medical
  data ever leaves the host),
- a configured recipient requires a real ``age`` binary (no silent downgrade),
- encrypted artifacts carry ``encryption: age`` in the manifest,
- restore refuses encrypted archives without an identity,
- restore with the identity verifies SHA-256 and produces a consistent DB,
- a tampered artifact fails with a hash mismatch.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

from conftest import BACKUP, FakeAge, run

RESTORE_SQLITE = BACKUP.parent / "restore_sqlite.py"


def _base_env() -> dict[str, str]:
    env = os.environ.copy()
    for name in (
        "BACKUP_CLOUD_PREFIX", "BACKUP_LOCAL_DIR", "BACKUP_RETENTION_DAYS",
        "ACADEMIC_API_DATA_DIR", "OS_AGE_RECIPIENT", "OS_AGE_IDENTITY",
    ):
        env.pop(name, None)
    return env


def _make_db(path: Path, rows: int = 3) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    conn.executemany("INSERT INTO cards(name) VALUES (?)", [(f"card-{i}",) for i in range(rows)])
    conn.commit()
    conn.close()


def _setup(tmp_path: Path) -> tuple[Path, Path]:
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir()
    _make_db(data_dir / "cards.db")
    return data_dir, backup_dir


def _backup(data_dir: Path, backup_dir: Path, *extra: str, env: dict[str, str] | None = None):
    return run(
        [sys.executable, BACKUP, "--data-dir", data_dir, "--backup-dir", backup_dir, *extra],
        env=env or _base_env(),
    )


def _restore(backup_dir: Path, data_dir: Path, *extra: str, env: dict[str, str] | None = None):
    return run(
        [sys.executable, RESTORE_SQLITE, "--backup-dir", backup_dir, "--data-dir", data_dir, *extra],
        env=env or _base_env(),
    )


def test_backup_refuses_cloud_copy_without_recipient(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    result = _backup(data_dir, backup_dir, "--cloud-prefix", "cesnet:._backups/sqlite")
    assert result.returncode == 1
    assert "refusing to upload unencrypted" in result.stderr
    assert not backup_dir.exists()


def test_backup_recipient_requires_age_binary(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    env = _base_env()
    env["PATH"] = "/usr/bin:/bin"  # no fake age here; host has no age either
    result = _backup(data_dir, backup_dir, "--age-recipient", "age1EXAMPLE", env=env)
    assert result.returncode == 1
    assert "'age' binary is not on PATH" in result.stderr


def test_backup_encrypts_artifacts_and_records_manifest(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    fake = FakeAge(tmp_path)
    result = _backup(
        data_dir, backup_dir, "--age-recipient", "age1EXAMPLE", "--no-compress",
        env=fake.env(_base_env()),
    )
    assert result.returncode == 0, result.stderr
    manifest = json.loads((backup_dir / "backup_manifest.json").read_text(encoding="utf-8"))
    assert manifest["encryption"] == "age"
    for entry in manifest["databases"]:
        assert entry["encryption"] == "age"
        assert entry["path"].endswith(".age")
        artifact = Path(entry["path"])
        assert artifact.exists()
        # The stored artifact is NOT plaintext SQLite.
        assert not artifact.read_bytes().startswith(b"SQLite format 3")
        assert _sha256(artifact) == entry["sha256"]


def test_restore_requires_identity_for_encrypted_archive(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    fake = FakeAge(tmp_path)
    assert _backup(
        data_dir, backup_dir, "--age-recipient", "age1EXAMPLE", "--no-compress",
        env=fake.env(_base_env()),
    ).returncode == 0

    target = tmp_path / "restore-data"
    target.mkdir()
    result = _restore(backup_dir, target, env=fake.env(_base_env()))
    assert result.returncode == 1
    assert "no OS_AGE_IDENTITY" in result.stderr


def test_restore_with_identity_verifies_and_restores(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    fake = FakeAge(tmp_path)
    env = fake.env(_base_env())
    assert _backup(
        data_dir, backup_dir, "--age-recipient", "age1EXAMPLE", "--no-compress", env=env
    ).returncode == 0

    target = tmp_path / "restore-data"
    target.mkdir()
    result = _restore(backup_dir, target, "--age-identity", str(fake.identity), env=env)
    assert result.returncode == 0, result.stderr
    assert "RESTORED:" in result.stdout

    restored = sqlite3.connect(target / "cards.db")
    try:
        assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert restored.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 3
    finally:
        restored.close()


def test_restore_rejects_tampered_artifact(tmp_path: Path) -> None:
    data_dir, backup_dir = _setup(tmp_path)
    fake = FakeAge(tmp_path)
    env = fake.env(_base_env())
    assert _backup(
        data_dir, backup_dir, "--age-recipient", "age1EXAMPLE", "--no-compress", env=env
    ).returncode == 0

    manifest_path = backup_dir / "backup_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact = Path(manifest["databases"][0]["path"])
    artifact.write_bytes(artifact.read_bytes() + b"tampered")

    target = tmp_path / "restore-data"
    target.mkdir()
    result = _restore(backup_dir, target, "--age-identity", str(fake.identity), env=env)
    assert result.returncode == 1
    assert "SHA-256 mismatch" in result.stderr


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
