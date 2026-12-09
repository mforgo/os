"""Restore-drill tests: newest backup, integrity, row counts, failure paths."""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys

import pytest

from conftest import BACKUP, RESTORE, run


def _env():
    env = os.environ.copy()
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


def _make_db(path, rows=2):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    conn.executemany("INSERT INTO cards(name) VALUES (?)", [(f"card-{i}",) for i in range(rows)])
    conn.commit()
    conn.close()


def _backup(tmp_path, *extra):
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    data_dir.mkdir(exist_ok=True)
    _make_db(data_dir / "cards.db")
    result = run(
        [
            sys.executable,
            BACKUP,
            "--data-dir",
            data_dir,
            "--backup-dir",
            backup_dir,
            "--retention-days",
            "0",
            *extra,
        ],
        env=_env(),
    )
    assert result.returncode == 0, result.stderr
    return backup_dir


def test_restore_help():
    result = run([sys.executable, RESTORE, "--help"])
    assert result.returncode == 0
    assert "--backup-dir" in result.stdout
    assert "Production data is never touched" in result.stdout


def test_restore_drill_after_backup(tmp_path):
    backup_dir = _backup(tmp_path, "--no-compress")
    result = run([sys.executable, RESTORE, "--backup-dir", backup_dir], env=_env())
    assert result.returncode == 0, result.stderr
    assert "integrity=ok" in result.stdout
    assert "cards: 2 rows" in result.stdout
    assert "production untouched" in result.stdout


def test_restore_drill_handles_zstd_when_available(tmp_path):
    if not shutil.which("zstd"):
        pytest.skip("zstd not installed")
    backup_dir = _backup(tmp_path)
    result = run([sys.executable, RESTORE, "--backup-dir", backup_dir], env=_env())
    assert result.returncode == 0, result.stderr
    assert "integrity=ok" in result.stdout
    assert "cards: 2 rows" in result.stdout


def test_restore_drill_fails_without_backups(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    result = run([sys.executable, RESTORE, "--backup-dir", empty], env=_env())
    assert result.returncode != 0
    assert "no restorable backups" in result.stderr


def test_restore_drill_reports_corrupt_backup(tmp_path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "academic-os-broken__20200101T000000Z.db").write_bytes(b"not sqlite")
    result = run([sys.executable, RESTORE, "--backup-dir", backup_dir], env=_env())
    assert result.returncode != 0
    assert "FAILED" in result.stderr
