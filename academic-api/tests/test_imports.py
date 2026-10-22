"""Tests for the import endpoints (app.api.imports).

Covers: apkg ingest (binary guard, junk upload, merge helper, optional
end-to-end via the repo's apkg2fsrs binary), SIS manual import (persist +
provenance + idempotent re-import), ReCodEx sync (token gate, honest
failure on unreachable host, stubbed success persisting into grades.db),
and import-job status (real record or 404).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import zipfile
from pathlib import Path

import httpx
import pytest

from app import create_app
from app.api import imports as imports_mod
from app.db import get_db, init_db
from app.errors import UnavailableError

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _open_db(app, name: str) -> sqlite3.Connection:
    conn = sqlite3.connect(app.config["ACADEMIC_API"].data_dir / f"{name}.db")
    conn.row_factory = sqlite3.Row
    return conn


def _apkg2fsrs_or_skip() -> str:
    try:
        return str(imports_mod._find_apkg2fsrs())
    except UnavailableError:
        pytest.skip("apkg2fsrs binary not available")


def _build_tiny_apkg(path: Path) -> None:
    """Minimal schema-11 .apkg (collection.anki2 + media), mirroring the
    synthetic fixtures of apkg2fsrs/crates/parser/src/fixtures.rs."""
    import json as _json

    model_id = 1600000000000
    conf = _json.dumps({"nextPos": 1, "activeDecks": [1], "curDeck": 1, "curModel": model_id})
    models = _json.dumps(
        {
            str(model_id): {
                "id": model_id,
                "name": "Basic",
                "flds": [{"name": "Front", "ord": 0}, {"name": "Back", "ord": 1}],
                "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{Front}}"}],
            }
        }
    )
    decks = _json.dumps({"1": {"id": 1, "name": "Default", "collapsed": False, "dyn": 0, "conf": 1}})
    dconf = _json.dumps(
        {
            "1": {
                "id": 1,
                "name": "Default",
                "new": {"delays": [1, 10], "ints": [1, 4, 0], "perDay": 20},
                "rev": {"perDay": 200},
                "lapse": {"perDay": 0},
            }
        }
    )
    col = sqlite3.connect(":memory:")
    col.executescript(
        """
        CREATE TABLE col (
            id integer primary key, crt integer not null, mod integer not null,
            scm integer not null, ver integer not null, dty integer not null,
            usn integer not null, ls integer not null, conf text not null,
            models text not null, decks text not null, dconf text not null,
            tags text not null);
        CREATE TABLE notes (
            id integer primary key, guid text not null, mid integer not null,
            mod integer not null, usn integer not null, tags text not null,
            flds text not null, sfld text not null, csum integer not null,
            flags integer not null, data text not null);
        CREATE TABLE cards (
            id integer primary key, nid integer not null, did integer not null,
            ord integer not null, mod integer not null, usn integer not null,
            type integer not null, queue integer not null, due integer not null,
            ivl integer not null, factor integer not null, reps integer not null,
            lapses integer not null, left integer not null, odue integer not null,
            odid integer not null, flags integer not null, data text not null);
        CREATE TABLE revlog (
            id integer primary key, cid integer not null, usn integer not null,
            ease integer not null, ivl integer not null, lastIvl integer not null,
            factor integer not null, time integer not null, type integer not null);
        CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
        """
    )
    col.execute(
        "INSERT INTO col VALUES (1,1600000000,1700000000000,1700000000000,11,0,-1,0,?,?,?,?, '{}')",
        (conf, models, decks, dconf),
    )
    fsrs_state = _json.dumps(
        {"timer": 0, "fsrs": {"stability": 12.5, "difficulty": 6.25, "state": 2, "last_review": 19800, "lapses": 1, "reps": 7}}
    )
    col.execute(
        "INSERT INTO notes VALUES (1700000000001,'g1',?,0,-1,' t ','Front\x1fBack','Front',0,0,'')",
        (model_id,),
    )
    col.execute(
        "INSERT INTO cards VALUES (1800000000001,1700000000001,1,0,0,-1,2,2,10,0,2500,7,1,0,0,0,0,?)",
        (fsrs_state,),
    )
    col.execute(
        "INSERT INTO revlog VALUES (1700100000001,1800000000001,-1,3,-300000,-600000,2500,1500,0)"
    )
    col.commit()
    col_path = str(path) + ".col"
    staged = sqlite3.connect(col_path)
    col.backup(staged)
    staged.close()
    col.close()
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(col_path, "collection.anki2")
        zf.writestr("media", "{}")
    os.unlink(col_path)


# Export-database schema exactly as written by apkg2fsrs export-sql
# (apkg2fsrs/lib/src/export_sql.rs): a strict subset of cards.db columns.
_EXPORT_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE decks (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE notes (
    id INTEGER PRIMARY KEY, model_id INTEGER, flds TEXT, sfld TEXT, tags TEXT,
    source TEXT NOT NULL DEFAULT 'apkg');
CREATE TABLE cards (
    id INTEGER PRIMARY KEY, note_id INTEGER NOT NULL, deck_id INTEGER,
    ord INTEGER NOT NULL DEFAULT 0, due INTEGER, source TEXT NOT NULL DEFAULT 'apkg');
CREATE TABLE card_states (
    card_id INTEGER PRIMARY KEY, difficulty REAL NOT NULL, stability REAL NOT NULL,
    state INTEGER NOT NULL, lapses INTEGER NOT NULL, reps INTEGER NOT NULL,
    last_review INTEGER NOT NULL, migration_path TEXT NOT NULL);
CREATE TABLE reviews_fsrs (
    id INTEGER PRIMARY KEY, card_id INTEGER NOT NULL, review_time INTEGER NOT NULL,
    delta_t REAL NOT NULL, rating INTEGER NOT NULL, review_state INTEGER NOT NULL,
    duration_ms INTEGER NOT NULL, sibling_key TEXT, UNIQUE (card_id, review_time));
CREATE TABLE siblings (sibling_key TEXT PRIMARY KEY, card_count INTEGER NOT NULL);
CREATE TABLE fsrs_params (
    id INTEGER PRIMARY KEY CHECK (id = 1), params TEXT NOT NULL,
    desired_retention REAL NOT NULL);
"""

_EXPORT_ROWS = """
INSERT INTO meta VALUES ('generator', 'apkg2fsrs-test');
INSERT INTO decks VALUES (1, 'Default');
INSERT INTO notes VALUES (11, 100, 'flds', 'sfld', ' tag ', 'apkg');
INSERT INTO cards VALUES (1000, 11, 1, 0, 5, 'apkg');
INSERT INTO card_states VALUES (1000, 6.25, 12.5, 2, 1, 7, 19800, 'replay');
INSERT INTO reviews_fsrs VALUES (1, 1000, 1730000000000, 0.5, 4, 2, 1500, 'nid:11');
INSERT INTO reviews_fsrs VALUES (2, 1000, 1730003600000, 1.0, 4, 2, 1200, 'nid:11');
INSERT INTO siblings VALUES ('nid:11', 1);
INSERT INTO fsrs_params VALUES (1, '[0.4]', 0.9);
"""


def _build_export_db(path: Path, rows: bool = True) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(_EXPORT_SCHEMA)
    if rows:
        conn.executescript(_EXPORT_ROWS)
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# apkg
# ---------------------------------------------------------------------------


def test_apkg_import_rejects_nonzip(client):
    r = client.post("/api/v1/import/apkg", data={"file": (io.BytesIO(b"not a zip"), "test.txt")})
    assert r.status_code == 400
    assert r.get_json()["error"]["code"] == "validation_error"


def test_apkg_import_missing_binary_returns_503(app, api_client, monkeypatch, tmp_path):
    monkeypatch.setenv("APKG2FSRS_BIN", str(tmp_path / "no-such-binary"))
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("test.txt", "hello")
    bio.seek(0)
    r = api_client.post("/import/apkg", data={"file": (bio, "test.apkg")})
    assert r.status_code == 503
    body = r.get_json()
    assert body["error"]["code"] == "unavailable"
    assert "apkg2fsrs binary not found" in body["error"]["message"]


def test_apkg_import_junk_zip_returns_400(app, api_client):
    _apkg2fsrs_or_skip()
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("test.txt", "hello")
    bio.seek(0)
    r = api_client.post("/import/apkg", data={"file": (bio, "test.apkg")})
    assert r.status_code == 400
    assert "apkg2fsrs" in r.get_json()["error"]["message"]


def test_merge_apkg_export_copies_all_tables_idempotently(app, tmp_path):
    init_db(app)
    export_path = tmp_path / "export.db"
    _build_export_db(export_path)

    with app.app_context():
        conn = get_db("cards")
        counts1 = imports_mod.merge_apkg_export(conn, export_path)
        counts2 = imports_mod.merge_apkg_export(conn, export_path)
        assert set(counts1) == set(imports_mod.APKG_MERGE_TABLES)
        assert counts1["cards"] == 1
        assert counts1["reviews_fsrs"] == 2
        assert counts2 == counts1
        # No lingering ATTACH after the merge.
        attached = [row[1] for row in conn.execute("PRAGMA database_list")]
        assert attached == ["main"]

    db = _open_db(app, "cards")
    try:
        assert db.execute("SELECT count(*) FROM meta").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM decks").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM notes").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM cards").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM card_states").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM reviews_fsrs").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM siblings").fetchone()[0] == 1
        # Export fsrs_params lacks version/source/is_active/created_at —
        # cards.db DEFAULTs fill them in.
        row = db.execute(
            "SELECT version, source, is_active, created_at, desired_retention FROM fsrs_params"
        ).fetchone()
        assert row["version"] is None
        assert row["source"] == "apkg2fsrs"
        assert row["is_active"] == 0
        assert row["created_at"]
        assert row["desired_retention"] == 0.9
        # Generated aliases stay computed from the merged canonical columns.
        rev = db.execute("SELECT delta_t, delta_t_days, reviewed_at FROM reviews_fsrs WHERE id = 1").fetchone()
        assert rev["delta_t_days"] == rev["delta_t"]
        assert rev["reviewed_at"]
    finally:
        db.close()


def test_apkg_end_to_end_with_repo_binary(app, api_client, tmp_path):
    _apkg2fsrs_or_skip()
    init_db(app)
    apkg_path = tmp_path / "tiny.apkg"
    _build_tiny_apkg(apkg_path)

    def _post():
        with open(apkg_path, "rb") as fh:
            return api_client.post("/import/apkg", data={"file": (io.BytesIO(fh.read()), "tiny.apkg")})

    r = _post()
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["merged"]["cards"] == 1
    assert body["merged"]["reviews_fsrs"] == 1

    db = _open_db(app, "cards")
    try:
        first = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in imports_mod.APKG_MERGE_TABLES}
    finally:
        db.close()
    assert first["cards"] == 1
    assert first["notes"] == 1
    assert first["card_states"] == 1
    assert first["meta"] >= 1

    # Idempotent re-import: same rows, no duplicates.
    r = _post()
    assert r.status_code == 200
    db = _open_db(app, "cards")
    try:
        second = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in imports_mod.APKG_MERGE_TABLES}
    finally:
        db.close()
    assert second == first

    status = api_client.get(f"/import/{body['job_id']}")
    assert status.status_code == 200
    assert status.get_json()["status"] == "completed"
    assert status.get_json()["kind"] == "apkg"


# ---------------------------------------------------------------------------
# SIS manual import
# ---------------------------------------------------------------------------

_SIS_CSV = (
    "course_code,course_name,semester,control_type,grade_value,credits,recognized,attempt,passed\n"
    "NPRG005,Programovani 1,ZS 2025/26,exam,1,6,false,1,true\n"
    "NPRG005,Programovani 1,ZS 2025/26,zapocet,1,2,false,1,true\n"
)


def test_sis_csv_import_persists_with_provenance(app, api_client):
    init_db(app)
    r = api_client.post("/mff/sis", data={"file": (io.BytesIO(_SIS_CSV.encode()), "grades.csv")})
    assert r.status_code == 200
    body = r.get_json()
    assert body["count"] == 2
    assert body["inserted"] == 2
    assert body["updated"] == 0
    assert body["grades"][0]["source"] == "manual"

    db = _open_db(app, "grades")
    try:
        rows = db.execute(
            "SELECT course_code, semester, control_type, grade_value, credits, recognized, "
            "attempt, passed, source, checksum, parsed_at, imported_at FROM sis_grades ORDER BY control_type"
        ).fetchall()
    finally:
        db.close()
    assert len(rows) == 2
    expected_checksum = hashlib.sha256(_SIS_CSV.encode()).hexdigest()
    for row in rows:
        assert row["course_code"] == "NPRG005"
        assert row["semester"] == "ZS 2025/26"
        assert row["source"] == "manual"
        assert row["checksum"] == expected_checksum
        assert row["parsed_at"]
        assert row["imported_at"]
        assert row["passed"] == 1
        assert row["recognized"] == 0
    assert {row["control_type"] for row in rows} == {"exam", "zapocet"}

    status = api_client.get(f"/import/{body['job_id']}")
    assert status.status_code == 200
    status_body = status.get_json()
    assert status_body["job_id"] == body["job_id"]
    assert status_body["status"] == "completed"
    assert status_body["kind"] == "sis"
    assert status_body["summary"] == {"count": 2, "inserted": 2, "updated": 0}


def test_sis_csv_reimport_is_idempotent(app, api_client):
    init_db(app)
    first = api_client.post("/mff/sis", data={"file": (io.BytesIO(_SIS_CSV.encode()), "grades.csv")})
    assert first.status_code == 200
    second = api_client.post("/mff/sis", data={"file": (io.BytesIO(_SIS_CSV.encode()), "grades.csv")})
    assert second.status_code == 200
    body = second.get_json()
    assert body["count"] == 2
    assert body["inserted"] == 0
    assert body["updated"] == 2

    db = _open_db(app, "grades")
    try:
        count = db.execute("SELECT count(*) FROM sis_grades").fetchone()[0]
    finally:
        db.close()
    assert count == 2


def test_sis_json_body_import(app, api_client):
    init_db(app)
    payload = {
        "grades": [
            {
                "course_code": "NMAI059",
                "course_name": "Pravdepodobnost",
                "semester": "LS 2025/26",
                "control_type": "exam",
                "grade_value": 2,
                "credits": 6,
                "recognized": False,
                "attempt": 1,
                "passed": True,
            }
        ]
    }
    r = api_client.post("/mff/sis", json=payload)
    assert r.status_code == 200
    assert r.get_json()["count"] == 1

    db = _open_db(app, "grades")
    try:
        row = db.execute("SELECT course_code, grade_value FROM sis_grades").fetchone()
    finally:
        db.close()
    assert row["course_code"] == "NMAI059"
    assert row["grade_value"] == 2


# ---------------------------------------------------------------------------
# ReCodEx sync
# ---------------------------------------------------------------------------


def _clear_recodex_env(monkeypatch):
    for var in ("RECODEX_ACCESS_TOKEN", "RECODEX_TOKEN"):
        monkeypatch.delenv(var, raising=False)


def test_recodex_sync_refuses_without_token(client, monkeypatch):
    _clear_recodex_env(monkeypatch)
    r = client.post("/api/v1/mff/recodex")
    assert r.status_code == 401
    assert r.get_json()["error"]["code"] == "unauthorized"


def test_recodex_unreachable_host_returns_unavailable(app, api_client, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")

    class _UnreachableClient:
        def __init__(self, config=None):
            pass

        def __enter__(self):
            raise httpx.ConnectError(
                "connection refused", request=httpx.Request("GET", "https://recodex.invalid/api")
            )

        def __exit__(self, *exc):
            return False

    import mffkit.recodex

    monkeypatch.setattr(mffkit.recodex, "ReCodexClient", _UnreachableClient)

    r = api_client.post("/mff/recodex")
    assert r.status_code == 503
    body = r.get_json()
    assert body["error"]["code"] == "unavailable"
    assert "unreachable" in body["error"]["message"]


def test_recodex_sync_persists_submissions(app, api_client, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")

    from mffkit.recodex.models import Assignment, CourseInstance, Submission

    class _FakeClient:
        def __init__(self, config=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def list_instances(self):
            return [
                CourseInstance.model_validate(
                    {"id": "i1", "course_code": "NPRG005", "name": "Prog 1", "semester": "ZS 2025/26"}
                )
            ]

        def get_instance(self, instance_id):
            return CourseInstance.model_validate(
                {"id": instance_id, "course_code": "NZUN001", "name": "X", "semester": "ZS 2025/26"}
            )

        def list_assignments(self, instance_id):
            return [
                Assignment.model_validate(
                    {"id": "a1", "name": "HW1", "first_deadline": "2026-01-15T12:00:00Z", "max_points": 20.0}
                )
            ]

        def list_submissions(self, assignment_id, user_id=None):
            return [Submission.model_validate({"id": "s1", "submitted_at": "2026-01-10T09:00:00Z", "points": 18.0})]

    import mffkit.recodex

    monkeypatch.setattr(mffkit.recodex, "ReCodexClient", _FakeClient)

    r = api_client.post("/mff/recodex")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["synced"] == {"instances": 1, "assignments": 1, "submissions": 1, "skipped": 0}

    db = _open_db(app, "grades")
    try:
        course = db.execute("SELECT id, code, name, semester, source FROM courses").fetchone()
        assignment = db.execute(
            "SELECT id, recodex_id, title, max_points, course_id, source FROM assignments"
        ).fetchone()
        sub = db.execute(
            "SELECT recodex_id, assignment_id, submitted_at, points_awarded, points_total, "
            "source, checksum, raw, graded_at FROM submissions_recodex"
        ).fetchone()
    finally:
        db.close()
    assert (course["code"], course["source"]) == ("NPRG005", "recodex")
    assert (assignment["recodex_id"], assignment["title"], assignment["max_points"]) == ("a1", "HW1", 20.0)
    assert assignment["course_id"] == course["id"]
    assert assignment["source"] == "recodex"
    assert sub["recodex_id"] == "s1"
    assert sub["assignment_id"] == assignment["id"]
    assert sub["points_awarded"] == 18.0
    assert sub["points_total"] == 20.0
    assert sub["source"] == "recodex"
    assert len(sub["checksum"]) == 64
    assert json.loads(sub["raw"])["id"] == "s1"
    assert sub["graded_at"] is None

    # Re-sync upserts, never duplicates.
    r = api_client.post("/mff/recodex")
    assert r.status_code == 200
    db = _open_db(app, "grades")
    try:
        n = db.execute("SELECT count(*) FROM submissions_recodex").fetchone()[0]
    finally:
        db.close()
    assert n == 1

    # Scoped sync through the optional instance_ids body.
    r = api_client.post("/mff/recodex", json={"instance_ids": ["abc"]})
    assert r.status_code == 200
    assert r.get_json()["synced"]["instances"] == 1
    db = _open_db(app, "grades")
    try:
        codes = {row["code"] for row in db.execute("SELECT code FROM courses")}
    finally:
        db.close()
    assert codes == {"NPRG005", "NZUN001"}

    status = api_client.get(f"/import/{body['job_id']}")
    assert status.status_code == 200
    assert status.get_json()["status"] == "completed"
    assert status.get_json()["kind"] == "recodex"


def test_recodex_invalid_instance_ids_body_rejected(app, api_client, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")
    r = api_client.post("/mff/recodex", json={"instance_ids": [123]})
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Import job status
# ---------------------------------------------------------------------------


def test_import_status_unknown_job_404(client):
    r = client.get("/api/v1/import/does-not-exist")
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"
