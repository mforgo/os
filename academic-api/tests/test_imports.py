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
import time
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


def _wait_for_import(client, job_id: str, timeout: float = 15.0) -> dict:
    """Poll GET /import/<job_id> until the queued worker finishes."""
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/import/{job_id}")
        assert response.status_code == 200
        last = response.get_json()
        if last["status"] in ("completed", "failed"):
            return last
        time.sleep(0.02)
    pytest.fail(f"import job {job_id} did not finish (last status: {last})")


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


def test_apkg_import_failure_is_reported_via_polling(app, api_client, tmp_path, monkeypatch):
    """apkg2fsrs failures happen in the worker and surface through status."""
    init_db(app)
    binary = tmp_path / "failing-apkg2fsrs"
    binary.write_text("#!/bin/sh\necho 'synthetic export failure' >&2\nexit 7\n")
    binary.chmod(0o755)
    monkeypatch.setenv("APKG2FSRS_BIN", str(binary))

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("collection.anki2", b"not really an anki db")
    bio.seek(0)
    r = api_client.post("/import/apkg", data={"file": (bio, "test.apkg")})
    assert r.status_code == 202
    job_id = r.get_json()["job_id"]

    status = _wait_for_import(api_client, job_id)
    assert status["status"] == "failed"
    assert status["run_status"] == "failed"
    assert "synthetic export failure" in status["error"]
    assert status["log"]  # useful worker detail preserved in job_logs
    assert not list((app.config["ACADEMIC_API"].data_dir / "imports").glob("*.apkg"))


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
    assert r.status_code == 202
    body = r.get_json()
    assert body["status"] == "queued"
    job_id = body["job_id"]
    first_status = _wait_for_import(api_client, job_id)
    assert first_status["status"] == "completed"
    assert first_status["merged"]["cards"] == 1
    assert first_status["merged"]["reviews_fsrs"] == 1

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
    assert r.status_code == 202
    second_status = _wait_for_import(api_client, r.get_json()["job_id"])
    assert second_status["status"] == "completed"
    db = _open_db(app, "cards")
    try:
        second = {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in imports_mod.APKG_MERGE_TABLES}
    finally:
        db.close()
    assert second == first

    status = api_client.get(f"/import/{job_id}")
    assert status.status_code == 200
    assert status.get_json()["status"] == "completed"
    assert status.get_json()["kind"] == "apkg"
    assert status.get_json()["run_status"] == "succeeded"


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


def test_recodex_sync_persists_groups_assignments_and_results(app, api_client, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")

    from mffkit.recodex.models import (
        Assignment,
        AssignmentSolution,
        CourseInstance,
        Group,
        Submission,
        SubmissionResult,
    )

    def _test_results() -> list[dict[str, str]]:
        return [{"testName": f"t{i}", "status": "OK"} for i in range(5)]

    assignments_by_group = {
        "g-empty": [],
        "g-1": [
            Assignment.model_validate(
                {
                    "id": "a1",
                    "localizedTexts": [
                        {
                            "locale": "cs",
                            "name": "Úloha 1",
                            "description": "První úloha",
                        }
                    ],
                    "firstDeadline": "2026-01-15T12:00:00Z",
                    "secondDeadline": "2026-01-22T12:00:00Z",
                    "maxPointsBeforeFirstDeadline": 10,
                    "maxPointsBeforeSecondDeadline": 8,
                    "isBonus": False,
                }
            ),
            Assignment.model_validate(
                {
                    "id": "a-demo",
                    "localizedTexts": [
                        {"locale": "cs", "name": "Ukázková úloha"}
                    ],
                    "maxPointsBeforeFirstDeadline": 1,
                }
            ),
        ],
    }
    points_by_assignment = {"a1": 10.0, "a-demo": 1.0}
    bonus_by_assignment = {"a1": 1.0, "a-demo": 0.0}

    class _FakeClient:
        authenticated_user_id = "u-1"

        def __init__(self, config=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def list_instances(self):
            return [
                CourseInstance.model_validate(
                    {
                        "id": "i1",
                        "course_code": "IGNORED",
                        "name": "Instance",
                        "semester": "ZS 2025/26",
                    }
                )
            ]

        def get_instance(self, instance_id):
            return CourseInstance.model_validate(
                {
                    "id": instance_id,
                    "course_code": "IGNORED",
                    "name": "Instance",
                    "semester": "ZS 2025/26",
                }
            )

        def list_groups(self, instance_id=None):
            assert instance_id in {"i1", "abc"}
            return [
                Group.model_validate(
                    {"id": "g-empty", "description": "No course code here"}
                ),
                Group.model_validate(
                    {
                        "id": "g-1",
                        "name": "legacy name",
                        "externalId": "ext-g1",
                        "localizedTexts": [
                            {
                                "locale": "cs",
                                "name": "Programming 1 (Fri, 12:20, N11)",
                                "description": (
                                    "Skupina vytvořená z rozvrhového lístku SISu "
                                    "`26aNMIN111x05` pro předmět `NMIN111`."
                                ),
                            }
                        ],
                    }
                ),
            ]

        def list_group_assignments(self, group_id):
            return assignments_by_group[group_id]

        def list_user_solutions(self, assignment_id, user_id):
            assert user_id == "u-1"
            return [
                AssignmentSolution.model_validate(
                    {
                        "id": f"sol-{assignment_id}",
                        "assignmentId": assignment_id,
                        "actualPoints": points_by_assignment[assignment_id],
                        "bonusPoints": bonus_by_assignment[assignment_id],
                    }
                )
            ]

        def list_submissions(self, assignment_id, user_id=None):
            assert user_id == "u-1"
            return [
                Submission.model_validate(
                    {
                        "id": f"sub-{assignment_id}",
                        "assignmentSolutionId": f"sol-{assignment_id}",
                        "submittedAt": "2026-01-10T09:00:00Z",
                    }
                )
            ]

        def get_submission_result(self, submission_id):
            assignment_id = submission_id.removeprefix("sub-")
            return SubmissionResult.model_validate(
                {
                    "id": f"res-{assignment_id}",
                    "assignmentSolutionId": f"sol-{assignment_id}",
                    "verdict": "OK",
                    "evaluation": {
                        "points": points_by_assignment[assignment_id],
                        "maxPoints": points_by_assignment[assignment_id],
                        "testResults": _test_results(),
                    },
                }
            )

    import mffkit.recodex

    monkeypatch.setattr(mffkit.recodex, "ReCodexClient", _FakeClient)

    r = api_client.post("/mff/recodex")
    assert r.status_code == 200
    body = r.get_json()
    assert body["status"] == "ok"
    assert body["synced"] == {
        "instances": 1,
        "assignments": 2,
        "submissions": 2,
        "skipped": 1,
    }

    db = _open_db(app, "grades")
    try:
        courses = db.execute(
            "SELECT id, code, name, semester, source, external_id, identity_key "
            "FROM courses WHERE code = 'NMIN111'"
        ).fetchall()
        assignments = db.execute(
            "SELECT id, recodex_id, title, description, max_points, course_id, "
            "second_deadline, is_bonus, is_demo, recodex_group_id "
            "FROM assignments ORDER BY recodex_id"
        ).fetchall()
        subs = db.execute(
            "SELECT recodex_id, assignment_id, solution_id, submitted_at, "
            "points_awarded, points_total, result_max_points, bonus_points, "
            "tests_total, tests_passed, verdict, source, checksum, raw "
            "FROM submissions_recodex ORDER BY recodex_id"
        ).fetchall()
    finally:
        db.close()
    assert len(courses) == 1
    course = courses[0]
    assert course["name"] == "Programming 1 (Fri, 12:20, N11)"
    assert course["semester"] == "ZS 2025/26"
    assert course["source"] == "recodex"
    assert course["external_id"] == "ext-g1"
    assert course["identity_key"] == "NMIN111"

    by_recodex = {row["recodex_id"]: row for row in assignments}
    assert set(by_recodex) == {"a1", "a-demo"}
    first = by_recodex["a1"]
    assert (first["title"], first["description"]) == ("Úloha 1", "První úloha")
    assert first["max_points"] == 10.0
    assert first["second_deadline"] == "2026-01-22T12:00:00Z"
    assert first["is_bonus"] == 0
    assert first["is_demo"] == 0
    assert first["recodex_group_id"] == "g-1"
    assert first["course_id"] == course["id"]

    demo = by_recodex["a-demo"]
    assert demo["title"] == "Ukázková úloha"
    assert demo["max_points"] == 1.0
    assert demo["is_demo"] == 1
    assert demo["course_id"] == course["id"]

    subs_by_recodex = {row["recodex_id"]: row for row in subs}
    assert set(subs_by_recodex) == {"sub-a1", "sub-a-demo"}
    for recodex_id, row in subs_by_recodex.items():
        assignment_id = recodex_id.removeprefix("sub-")
        assert row["assignment_id"] == by_recodex[assignment_id]["id"]
        assert row["solution_id"] == f"sol-{assignment_id}"
        assert row["submitted_at"] == "2026-01-10T09:00:00Z"
        assert row["points_awarded"] == points_by_assignment[assignment_id]
        assert row["points_total"] == points_by_assignment[assignment_id]
        assert row["result_max_points"] == points_by_assignment[assignment_id]
        assert row["bonus_points"] == bonus_by_assignment[assignment_id]
        assert (row["tests_total"], row["tests_passed"]) == (5, 5)
        assert row["verdict"] == "OK"
        assert row["source"] == "recodex"
        assert len(row["checksum"]) == 64
        assert json.loads(row["raw"])["id"] == recodex_id

    # Re-sync upserts, never duplicates.
    r = api_client.post("/mff/recodex")
    assert r.status_code == 200
    db = _open_db(app, "grades")
    try:
        n_courses = db.execute("SELECT count(*) FROM courses WHERE code = 'NMIN111'").fetchone()[0]
        n_assignments = db.execute("SELECT count(*) FROM assignments").fetchone()[0]
        n_submissions = db.execute("SELECT count(*) FROM submissions_recodex").fetchone()[0]
    finally:
        db.close()
    assert (n_courses, n_assignments, n_submissions) == (1, 2, 2)

    # Scoped sync through the optional instance_ids body.
    r = api_client.post("/mff/recodex", json={"instance_ids": ["abc"]})
    assert r.status_code == 200
    assert r.get_json()["synced"]["instances"] == 1
    db = _open_db(app, "grades")
    try:
        codes = {row["code"] for row in db.execute("SELECT code FROM courses")}
    finally:
        db.close()
    assert "NMIN111" in codes

    status = api_client.get(f"/import/{body['job_id']}")
    assert status.status_code == 200
    assert status.get_json()["status"] == "completed"
    assert status.get_json()["kind"] == "recodex"


def test_group_course_code_reads_every_localized_description():
    from app.api.imports import _group_course_code
    from mffkit.recodex.models import Group

    english = Group.model_validate(
        {
            "id": "g-en",
            "localizedTexts": [
                {"locale": "en", "description": "for course `NMIN111`."}
            ],
        }
    )
    czech = Group.model_validate(
        {
            "id": "g-cs",
            "localizedTexts": [
                {
                    "locale": "cs",
                    "description": "pro předmět `NMIN111`.",
                }
            ],
        }
    )
    no_code = Group.model_validate(
        {"id": "g-none", "externalId": "", "description": "no code here"}
    )

    assert _group_course_code(english) == "NMIN111"
    assert _group_course_code(czech) == "NMIN111"
    assert _group_course_code(no_code) == "g-none"


def test_recodex_sync_dedupes_course_code_across_groups(app, api_client, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")

    from mffkit.recodex.models import (
        Assignment,
        AssignmentSolution,
        CourseInstance,
        Group,
        Submission,
        SubmissionResult,
    )

    def _assignment(assignment_id: str) -> Assignment:
        return Assignment.model_validate(
            {
                "id": assignment_id,
                "localizedTexts": [
                    {"locale": "en", "name": f"Task {assignment_id}"}
                ],
                "maxPointsBeforeFirstDeadline": 10,
            }
        )

    groups = {
        "g-fri": _assignment("a-fri"),
        "g-tue": _assignment("a-tue"),
    }

    class _FakeClient:
        authenticated_user_id = "u-1"

        def __init__(self, config=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def list_instances(self):
            return [
                CourseInstance.model_validate(
                    {"id": "i1", "semester": "ZS 2025/26"}
                )
            ]

        def list_groups(self, instance_id=None):
            return [
                Group.model_validate(
                    {
                        "id": group_id,
                        "description": "lab for course `NMIN111`",
                    }
                )
                for group_id in groups
            ]

        def list_group_assignments(self, group_id):
            return [groups[group_id]]

        def list_user_solutions(self, assignment_id, user_id):
            return [
                AssignmentSolution.model_validate(
                    {
                        "id": f"sol-{assignment_id}",
                        "actualPoints": 10,
                    }
                )
            ]

        def list_submissions(self, assignment_id, user_id=None):
            return [
                Submission.model_validate({"id": f"sub-{assignment_id}"})
            ]

        def get_submission_result(self, submission_id):
            assignment_id = submission_id.removeprefix("sub-")
            return SubmissionResult.model_validate(
                {
                    "assignmentSolutionId": f"sol-{assignment_id}",
                    "verdict": "OK",
                    "evaluation": {"points": 10, "testResults": []},
                }
            )

    import mffkit.recodex

    monkeypatch.setattr(mffkit.recodex, "ReCodexClient", _FakeClient)

    r = api_client.post("/mff/recodex")
    assert r.status_code == 200
    assert r.get_json()["synced"]["assignments"] == 2

    db = _open_db(app, "grades")
    try:
        courses = db.execute(
            "SELECT id FROM courses WHERE code = 'NMIN111'"
        ).fetchall()
        course_ids = {
            row["course_id"]
            for row in db.execute("SELECT course_id FROM assignments")
        }
        group_ids = {
            row["recodex_group_id"]
            for row in db.execute("SELECT recodex_group_id FROM assignments")
        }
    finally:
        db.close()
    assert len(courses) == 1
    assert course_ids == {courses[0]["id"]}
    assert group_ids == {"g-fri", "g-tue"}


def test_recodex_sync_never_erases_known_points_with_null(app, monkeypatch):
    init_db(app)
    _clear_recodex_env(monkeypatch)
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")

    from mffkit.recodex.models import (
        Assignment,
        AssignmentSolution,
        CourseInstance,
        Group,
        Submission,
        SubmissionResult,
    )

    state = {"with_points": True}

    class _FakeClient:
        authenticated_user_id = "u-1"

        def __init__(self, config=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def list_instances(self):
            return [CourseInstance.model_validate({"id": "i1"})]

        def list_groups(self, instance_id=None):
            return [
                Group.model_validate(
                    {"id": "g-1", "description": "for course `NMIN111`"}
                )
            ]

        def list_group_assignments(self, group_id):
            return [
                Assignment.model_validate(
                    {
                        "id": "a1",
                        "localizedTexts": [{"locale": "cs", "name": "Úloha 1"}],
                        "maxPointsBeforeFirstDeadline": 10,
                    }
                )
            ]

        def list_user_solutions(self, assignment_id, user_id):
            points = 10 if state["with_points"] else None
            return [
                AssignmentSolution.model_validate(
                    {"id": "sol-1", "actualPoints": points}
                )
            ]

        def list_submissions(self, assignment_id, user_id=None):
            return [
                Submission.model_validate(
                    {"id": "sub-1", "assignmentSolutionId": "sol-1"}
                )
            ]

        def get_submission_result(self, submission_id):
            evaluation = (
                {"points": 10, "testResults": [{"status": "OK"}]}
                if state["with_points"]
                else {}
            )
            return SubmissionResult.model_validate(
                {"assignmentSolutionId": "sol-1", "evaluation": evaluation}
            )

    import mffkit.recodex

    monkeypatch.setattr(mffkit.recodex, "ReCodexClient", _FakeClient)

    r = app.test_client().post("/api/v1/mff/recodex")
    assert r.status_code == 200
    state["with_points"] = False
    r = app.test_client().post("/api/v1/mff/recodex")
    assert r.status_code == 200

    db = _open_db(app, "grades")
    try:
        row = db.execute(
            "SELECT points_awarded, points_total, result_max_points, tests_total, "
            "tests_passed FROM submissions_recodex WHERE recodex_id = 'sub-1'"
        ).fetchone()
    finally:
        db.close()
    assert row["points_awarded"] == 10
    assert row["points_total"] == 10
    assert row["result_max_points"] == 10
    assert row["tests_total"] == 1
    assert row["tests_passed"] == 1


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

def test_import_job_persists_across_cache_clear(app, api_client):
    init_db(app)
    from app.api import imports as imports_mod
    with app.app_context():
        job_id = imports_mod._record_job("sis", {"count": 1, "inserted": 1, "updated": 0})
    imports_mod._IMPORT_JOBS.clear()
    r = api_client.get(f"/import/{job_id}")
    assert r.status_code == 200
    body = r.get_json()
    assert body["job_id"] == job_id
    assert body["status"] == "completed"

def test_list_imports_returns_durable_records(app, api_client):
    init_db(app)
    from app.api import imports as imports_mod
    with app.app_context():
        imports_mod._record_job("sis", {"count": 2, "inserted": 2, "updated": 0})
    r = api_client.get("/imports?limit=10")
    assert r.status_code == 200
    body = r.get_json()
    assert "items" in body
    assert any(item["kind"] == "sis" for item in body["items"])
