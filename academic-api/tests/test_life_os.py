"""Life OS Phase A acceptance tests (design/10).

Covers the frozen Phase A contract: six-database migrations + platform seeds,
title-only capture with an Inbox Area, derived quadrants, habit quantity /
streak / skip reason, dependency-cycle 400, read-time study union + delegated
completion into grades.db, module toggle 404 with data intact, due-task
notifications + email dispatch, diacritic search, Today / weekly-review failure
isolation, and the new Life OS export scopes.
"""

from __future__ import annotations

import dataclasses
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from app import create_app
from app.config import AppConfig
from app.db import DB_NAMES, get_db, init_db
from app.migrations import applied_versions
from app.plan import service as plan_service
from app.search import search as search_service
from app.study import service as study_service


def _client(app: Flask):
    return app.test_client()


def _request(client, method: str, path: str, **kwargs):
    return getattr(client, method)(f"/api/v1{path}", **kwargs)


# ---------------------------------------------------------------------------
# Foundation: migrations, seeds, search
# ---------------------------------------------------------------------------


def test_all_six_databases_migrate(app: Flask) -> None:
    assert DB_NAMES == ("cards", "grades", "jobs", "meta", "life", "finance")
    with app.app_context():
        for name in DB_NAMES:
            assert applied_versions(get_db(name), name), f"{name}: no migrations applied"


def test_life_and_finance_tables_present(app: Flask) -> None:
    with app.app_context():
        life = get_db("life")
        tables = {
            row[0]
            for row in life.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        for expected in (
            "areas", "goals", "projects", "commitments", "commitment_dependencies",
            "commitment_logs", "calendars", "events", "time_entries", "measurements",
            "workouts", "nutrition_entries", "journal_index", "reading_items",
            "contacts", "documents", "maintenance_rules", "medical_records",
        ):
            assert expected in tables, f"life.db missing table {expected}"
        finance = get_db("finance")
        finance_tables = {
            row[0]
            for row in finance.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        for expected in ("accounts", "transactions", "budgets", "recurring_series"):
            assert expected in finance_tables, f"finance.db missing table {expected}"


def test_meta_v5_seeds_platform_tables(app: Flask) -> None:
    with app.app_context():
        meta = get_db("meta")
        modules = {r["name"]: bool(r["enabled"]) for r in meta.execute("SELECT * FROM modules")}
        assert set(modules) >= {
            "plan", "time", "money", "body", "mind", "life", "study", "system", "medical"
        }
        assert modules["plan"] is True
        assert modules["medical"] is False  # D8: disabled until age backups
        assert meta.execute("SELECT COUNT(*) FROM vocabularies").fetchone()[0] > 0
        assert meta.execute("SELECT COUNT(*) FROM sources").fetchone()[0] > 0
        assert meta.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='search_fts'"
        ).fetchone() is not None


def test_fts_diacritics_zkouska(app: Flask) -> None:
    with app.app_context():
        meta = get_db("meta")
        from app.search import upsert_document

        upsert_document(meta, "commitment", 1, "Zkouška z lineární algebry", "tělo")
        result = search_service(meta, "zkouska")
        assert result["results"]
        assert result["results"][0]["entity_id"] == 1


# ---------------------------------------------------------------------------
# Plan: capture, quadrant, habits, dependencies
# ---------------------------------------------------------------------------


def test_capture_task_with_title_only(app: Flask) -> None:
    client = _client(app)
    response = _request(client, "post", "/plan/commitments", json={"title": "Koupit mlíko"})
    assert response.status_code == 201
    item = response.get_json()
    assert item["area_id"] == 1  # seeded Inbox (O2: Area is the meaning)
    assert item["status"] == "inbox"
    assert item["kind"] == "task"
    assert item["importance"] == 2 and item["urgency"] == 2


def test_quadrant_is_derived_not_stored(app: Flask) -> None:
    cases = {
        (4, 3): "do",
        (4, 1): "schedule",
        (1, 4): "delegate",
        (1, 1): "eliminate",
    }
    client = _client(app)
    for (importance, urgency), expected in cases.items():
        response = _request(
            client, "post", "/plan/commitments",
            json={"title": f"Task {importance}x{urgency}", "importance": importance, "urgency": urgency},
        )
        assert response.status_code == 201
        item = response.get_json()
        assert item["quadrant"] == expected
        assert item["priority_score"] == importance * urgency
    with app.app_context():
        cols = {r[1] for r in get_db("life").execute("PRAGMA table_info(commitments)")}
        assert "quadrant" not in cols


def test_habit_quantity_streak_and_skip_reason(app: Flask) -> None:
    client = _client(app)
    habit = _request(
        client, "post", "/plan/commitments",
        json={
            "title": "Meditate", "kind": "habit", "recurrence_rrule": "FREQ=DAILY",
            "habit_target_count": 2, "habit_unit": "session",
        },
    ).get_json()
    habit_id = habit["id"]
    assert habit["habit_target_count"] == 2

    done = _request(
        client, "post", f"/plan/commitments/{habit_id}/log",
        json={"occurrence_date": "2026-11-17", "status": "done", "quantity": 2},
    )
    assert done.status_code == 201
    assert done.get_json()["quantity"] == 2

    bad_skip = _request(
        client, "post", f"/plan/commitments/{habit_id}/log",
        json={"occurrence_date": "2026-11-16", "status": "skipped"},
    )
    assert bad_skip.status_code == 400
    good_skip = _request(
        client, "post", f"/plan/commitments/{habit_id}/log",
        json={"occurrence_date": "2026-11-16", "status": "skipped", "note": "ill"},
    )
    assert good_skip.status_code == 201

    adherence = _request(
        client, "get", "/plan/habits/adherence?from=2026-11-16&to=2026-11-17"
    ).get_json()
    habit_summary = adherence["habits"][0]
    assert habit_summary["quantity_total"] == 2
    assert habit_summary["streak"] == 1
    assert habit_summary["skips"] == [{"date": "2026-11-16", "reason": "ill"}]


def test_dependency_cycle_rejected(app: Flask) -> None:
    client = _client(app)
    a = _request(client, "post", "/plan/commitments", json={"title": "A"}).get_json()["id"]
    b = _request(client, "post", "/plan/commitments", json={"title": "B"}).get_json()["id"]
    assert _request(
        client, "post", f"/plan/commitments/{a}/dependencies", json={"depends_on_id": b}
    ).status_code == 201
    cycle = _request(
        client, "post", f"/plan/commitments/{b}/dependencies", json={"depends_on_id": a}
    )
    assert cycle.status_code == 400
    assert "cycle" in cycle.get_json()["error"]["message"]


# ---------------------------------------------------------------------------
# Study union (read-time) + delegated completion (D12 / O5)
# ---------------------------------------------------------------------------


def _seed_assignment(app: Flask, title: str = "HW1") -> int:
    with app.app_context():
        grades = get_db("grades")
        grades.execute("INSERT INTO courses (code, name) VALUES ('TEST', 'Test Course')")
        course_id = grades.execute("SELECT id FROM courses WHERE code = 'TEST'").fetchone()[0]
        grades.execute(
            "INSERT INTO assignments (course_id, title, due_at) VALUES (?, ?, '2026-11-19')",
            (course_id, title),
        )
        grades.commit()
        return int(course_id)


def test_study_union_and_delegated_completion(app: Flask) -> None:
    _seed_assignment(app)
    client = _client(app)

    items = _request(client, "get", "/plan/study-items").get_json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == "assignment:1"
    assert items[0]["source"] == "study"
    assert items[0]["completed"] is False

    completed = _request(client, "post", "/plan/study-items/assignment:1/complete", json={})
    assert completed.status_code == 200
    assert completed.get_json()["completed"] is True

    items_after = _request(client, "get", "/plan/study-items").get_json()["items"]
    assert items_after[0]["completed"] is True

    with app.app_context():
        grades = get_db("grades")
        evidence = grades.execute(
            "SELECT note FROM study_entries WHERE note LIKE '[plan]assignment:%'"
        ).fetchall()
        assert len(evidence) == 1
        # No copy in life.db: study items are never created as commitments.
        life = get_db("life")
        assert life.execute("SELECT COUNT(*) FROM commitments").fetchone()[0] == 0


def test_today_includes_study_deadline_without_copy(app: Flask) -> None:
    _seed_assignment(app)
    client = _client(app)
    today = _request(client, "get", "/today?date=2026-11-18").get_json()
    study_deadlines = [d for d in today["deadlines"] if d["source"] == "study"]
    assert any(d["id"] == "assignment:1" for d in study_deadlines)


# ---------------------------------------------------------------------------
# Module toggle (D14): disabled => 404, data intact
# ---------------------------------------------------------------------------


def test_module_toggle_hides_endpoints_but_keeps_data(app: Flask) -> None:
    client = _client(app)
    _request(client, "post", "/plan/commitments", json={"title": "Keep me"})
    assert _request(client, "get", "/plan/commitments").status_code == 200

    disabled = _request(client, "patch", "/system/modules/plan", json={"enabled": False})
    assert disabled.status_code == 200
    hidden = _request(client, "get", "/plan/commitments")
    assert hidden.status_code == 404
    assert hidden.get_json()["error"]["code"] == "not_found"

    _request(client, "patch", "/system/modules/plan", json={"enabled": True})
    restored = _request(client, "get", "/plan/commitments").get_json()
    assert any(item["title"] == "Keep me" for item in restored["commitments"])


# ---------------------------------------------------------------------------
# Notifications + email dispatch (O6)
# ---------------------------------------------------------------------------


def test_due_task_creates_inapp_and_email_notices(app: Flask) -> None:
    client = _client(app)
    _request(
        client, "post", "/plan/commitments",
        json={"title": "Due soon", "due_date": "2026-11-20"},
    )
    with app.app_context():
        rows = get_db("meta").execute(
            "SELECT channel, status FROM notifications ORDER BY id"
        ).fetchall()
    channels = sorted(row["channel"] for row in rows)
    assert "email" in channels and "inapp" in channels
    assert all(row["status"] == "pending" for row in rows)


def test_email_dispatch_with_fake_mailer(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(app)
    _request(client, "post", "/plan/commitments", json={"title": "Mail me", "due_at": "2026-11-20T09:00:00Z"})

    cfg = dataclasses.replace(
        app.config["ACADEMIC_API"],
        smtp_host="smtp.test",
        smtp_port=587,
        smtp_user="user@test",
        smtp_password="pw",
        notify_email="me@example.com",
    )
    app.config["ACADEMIC_API"] = cfg

    sent: list[tuple[Any, ...]] = []

    def fake_send(host, user, password, recipient, subject, body, port):
        sent.append((host, user, password, recipient, subject, body, port))

    import app.notifications as notifications

    monkeypatch.setattr(notifications, "smtp_send", fake_send)

    response = _request(client, "post", "/system/notifications/dispatch")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "sent": 1, "failed": 0, "skipped": 0}
    assert len(sent) == 1
    assert sent[0][3] == "me@example.com"
    assert sent[0][4] == "Mail me"

    with app.app_context():
        email = get_db("meta").execute(
            "SELECT status, sent_at FROM notifications WHERE channel='email'"
        ).fetchone()
        assert email["status"] == "sent"
        assert email["sent_at"]


def test_dispatch_skips_without_smtp(app: Flask) -> None:
    client = _client(app)
    _request(client, "post", "/plan/commitments", json={"title": "No SMTP", "due_date": "2026-11-20"})
    response = _request(client, "post", "/system/notifications/dispatch")
    assert response.get_json()["status"] == "skipped"
    assert response.get_json()["skipped"] >= 1


# ---------------------------------------------------------------------------
# Today / weekly review failure isolation
# ---------------------------------------------------------------------------


def test_today_isolates_module_failures(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("plan exploded")

    monkeypatch.setattr(plan_service, "view_today", boom)
    client = _client(app)
    response = _request(client, "get", "/today?date=2026-11-17")
    assert response.status_code == 200
    payload = response.get_json()
    assert "error" in payload["plan"]
    assert "study" in payload  # other blocks still present
    assert "deadlines" in payload
    # Phase B: Today events are real agenda rows; failure isolation still holds.
    assert isinstance(payload["events"], list)


def test_weekly_review_shape(app: Flask) -> None:
    client = _client(app)
    response = _request(client, "get", "/review/weekly?week=2026-11-16")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["week_start"] == "2026-11-16"
    assert payload["week_end"] == "2026-11-22"
    for key in ("goals", "projects", "what_got_done", "habit_adherence", "satisfaction"):
        assert key in payload


# ---------------------------------------------------------------------------
# Export scopes (design/10 §10.20)
# ---------------------------------------------------------------------------


def test_life_os_export_scopes(app: Flask, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("compression.zstd", reason="Python 3.14 stdlib compression.zstd required")
    monkeypatch.setenv("ACADEMIC_API_EXPORTS_DIR", str(tmp_path / "exports"))
    journal = tmp_path / "Journal"
    journal.mkdir()
    (journal / "2026-11-17.md").write_text("journal body")
    monkeypatch.setenv("OS_JOURNAL_DIR", str(journal))

    client = _client(app)
    response = _request(
        client, "post", "/export",
        json={"scopes": ["plan", "time", "money", "body", "mind", "life", "medical", "vault:journal", "bogus"]},
    )
    assert response.status_code == 201
    manifest = response.get_json()["manifest"]
    assert set(manifest["scopes"]) >= {
        "plan", "time", "money", "body", "mind", "life", "vault:journal"
    }
    assert "medical" in manifest["unsupported_scopes"]
    assert "bogus" in manifest["unsupported_scopes"]
    assert "medical" in manifest["scope_notes"]
    # New scopes reported with truthful schema versions.
    for scope in ("plan", "money", "medical"):
        assert scope in manifest["schema_versions"]
