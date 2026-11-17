"""Connection-management tests for :mod:`app.db`.

Covers design/01 §1.4 (four databases), design/06 §6.7 (WAL,
``synchronous=NORMAL``, ``busy_timeout=5000``, foreign keys ON), and the
module contract: cached-per-app-context ``get_db``, safe ``close_db``,
``init_db`` from app and tests, ``db_path`` resolution — always against a
tmp data directory (never the real one).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask

from app import db as db_module
from app.db import DB_NAMES, close_db, db_path, get_db, init_db


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A tmp data directory (exists, so connections can open files)."""
    directory = tmp_path / "data"
    directory.mkdir()
    return directory


@pytest.fixture
def db_app(data_dir: Path) -> Flask:
    """Minimal Flask app rooted at a tmp data dir, fully migrated."""
    app = Flask("test-db")
    app.config["DATA_DIR"] = str(data_dir)
    init_db(app)
    return app


def test_db_names_matches_design() -> None:
    # design/10 §10.6 extends the registry with life.db and finance.db.
    assert DB_NAMES == ("cards", "grades", "jobs", "meta", "life", "finance")


def test_db_path_resolution(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # mapping config (Flask app.config style)
    assert db_path("cards", {"DATA_DIR": str(data_dir)}) == data_dir / "cards.db"
    # AppConfig-like object (attribute style)
    assert db_path("jobs", SimpleNamespace(data_dir=data_dir)) == data_dir / "jobs.db"
    # bare path
    assert db_path("meta", str(data_dir)) == data_dir / "meta.db"
    # env fallback outside any app context
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(data_dir))
    assert db_path("grades") == data_dir / "grades.db"
    with pytest.raises(ValueError, match="unknown database"):
        _ = db_path("nope")


def test_get_db_applies_pragmas_in_app_context(db_app: Flask) -> None:
    with db_app.app_context():
        conn = get_db("cards")
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert conn.row_factory is sqlite3.Row
        # Row factory actually works
        rows: list[sqlite3.Row] = conn.execute("SELECT 1 AS one").fetchall()
        assert len(rows) == 1
        assert rows[0]["one"] == 1


def test_get_db_applies_pragmas_outside_app_context(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(data_dir))
    conn = get_db("meta")  # no app context → fresh connection
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA synchronous").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()


def test_get_db_cached_per_app_context(db_app: Flask) -> None:
    with db_app.app_context():
        first = get_db("meta")
        assert get_db("meta") is first  # same name → cached
        other = get_db("jobs")
        assert other is not first  # different name → different connection
    with db_app.app_context():
        assert get_db("meta") is not first  # new context → new connection
    with pytest.raises(sqlite3.ProgrammingError):
        _ = first.execute("SELECT 1")  # teardown closed the old one


def test_get_db_outside_context_returns_fresh_connections(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(data_dir))
    first = get_db("meta")
    second = get_db("meta")
    try:
        assert first is not second
    finally:
        first.close()
        second.close()


def test_get_db_rejects_unknown_name(db_app: Flask) -> None:
    with db_app.app_context():
        with pytest.raises(ValueError, match="unknown database"):
            _ = get_db("nope")


def test_close_db_is_safe_without_app_context() -> None:
    # No app context, no prior connection — must not raise (contract).
    close_db()
    close_db(None)
    close_db(RuntimeError("boom"))


def test_close_db_closes_context_connections(db_app: Flask) -> None:
    with db_app.app_context():
        conn = get_db("meta")
        close_db()
        with pytest.raises(sqlite3.ProgrammingError):
            _ = conn.execute("SELECT 1")
        # store was cleared → a later get_db hands out a fresh connection
        assert get_db("meta") is not conn


def test_single_connection_helper_opens_all_connections() -> None:
    """No code path may open a connection without the pragma helper."""
    source = Path(db_module.__file__).read_text(encoding="utf-8")
    assert source.count("sqlite3.connect(") == 1
    assert "_connect(" in source


def test_init_db_from_app_creates_every_database(tmp_path: Path) -> None:
    app = Flask("test-init")
    app.config["DATA_DIR"] = str(tmp_path / "data")
    init_db(app)
    for name in DB_NAMES:
        assert (tmp_path / "data" / f"{name}.db").exists()
    # idempotent — a second run migrates nothing new and does not fail
    init_db(app)


def test_init_db_without_app_uses_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "env-data"
    monkeypatch.setenv("ACADEMIC_API_DATA_DIR", str(target))
    init_db()
    assert target.is_dir()
    for name in DB_NAMES:
        assert (target / f"{name}.db").exists()


def test_foreign_keys_enforced_cards(db_app: Flask) -> None:
    with db_app.app_context():
        conn = get_db("cards")
        _ = conn.execute("INSERT INTO notes (id, flds) VALUES (1, 'f')")
        _ = conn.execute("INSERT INTO cards (id, note_id) VALUES (1, 1)")
        with pytest.raises(sqlite3.IntegrityError):
            _ = conn.execute("INSERT INTO cards (id, note_id) VALUES (2, 404)")
        conn.rollback()


def test_foreign_keys_enforced_grades(db_app: Flask) -> None:
    with db_app.app_context():
        conn = get_db("grades")
        with pytest.raises(sqlite3.IntegrityError):
            _ = conn.execute(
                "INSERT INTO assignments (course_id, title) VALUES (404, 'hw')"
            )
        conn.rollback()
