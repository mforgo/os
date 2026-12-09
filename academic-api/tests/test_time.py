"""Time domain tests (design/10 Phase B, §10.8 / §10.14 / O4 / D9 / D10)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from flask import Flask

from app.db import get_db
from app.errors import ConflictError, ValidationProblem
from app.plan import service as plan_service
from app.time import service


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    """Bind each test to its own app context so get_db uses the test data dir."""
    with app.app_context():
        yield


def _life(app: Flask):
    return get_db("life")


def _calendar(app: Flask, source: str = "local", **kwargs):
    payload = {"name": kwargs.pop("name", "Test"), "source": source, **kwargs}
    return service.create_calendar(_life(app), payload)


# --- Calendars --------------------------------------------------------------


def test_local_calendar_is_writeable_remote_is_readonly(app: Flask) -> None:
    local = _calendar(app)
    assert local["writeable"] is True
    remote = _calendar(app, source="ics", name="Remote")
    assert remote["writeable"] is False
    with pytest.raises(ValidationProblem):
        _calendar(app, source="ics", name="Bad", writeable=True)


def test_disabling_calendar_hides_it_from_list(app: Flask) -> None:
    cal = _calendar(app)
    service.update_calendar(_life(app), cal["id"], {"enabled": False})
    assert cal["id"] not in {item["id"] for item in service.calendars(_life(app))}


# --- Events -----------------------------------------------------------------


def test_event_crud_local_only(app: Flask) -> None:
    local = _calendar(app)
    created = service.create_event(_life(app), {
        "calendar_id": local["id"],
        "title": "Doctors",
        "start_at": "2026-11-20T09:00:00Z",
        "end_at": "2026-11-20T10:00:00Z",
    })
    assert created["title"] == "Doctors"
    assert created["push_pending"] is True
    updated = service.update_event(_life(app), created["id"], {"title": "Doctor (moved)"})
    assert updated["title"] == "Doctor (moved)"
    remote = _calendar(app, source="google", name="Google")
    with pytest.raises(ConflictError):
        service.create_event(_life(app), {
            "calendar_id": remote["id"], "title": "Nope",
            "start_at": "2026-11-20T09:00:00Z",
        })


def test_all_day_event_validation(app: Flask) -> None:
    cal = _calendar(app)
    event = service.create_event(_life(app), {
        "calendar_id": cal["id"], "title": "Day off",
        "all_day": True, "start_date": "2026-12-24", "end_date": "2026-12-26",
    })
    assert event["all_day"] is True and event["start_date"] == "2026-12-24"
    with pytest.raises(ValidationProblem):
        service.create_event(_life(app), {
            "calendar_id": cal["id"], "title": "Bad", "all_day": True,
            "start_date": "2026-12-26", "end_date": "2026-12-24",
        })


def test_agenda_and_free_slots(app: Flask) -> None:
    cal = _calendar(app)
    service.create_event(_life(app), {
        "calendar_id": cal["id"], "title": "Busy",
        "start_at": "2026-11-20T09:00:00Z", "end_at": "2026-11-20T10:30:00Z",
    })
    agenda = service.agenda(_life(app), "2026-11-20", 1)
    assert len(agenda["days"]) == 1
    assert agenda["days"][0]["events"][0]["title"] == "Busy"
    slots = service.free_slots(_life(app), "2026-11-20", "2026-11-20", 30)
    starts = [slot["start_at"] for slot in slots["slots"]]
    assert "2026-11-20T08:00:00Z" in starts
    assert "2026-11-20T10:30:00Z" in starts
    assert not any(slot["start_at"] == "2026-11-20T09:00:00Z" for slot in slots["slots"])


def test_suggest_day_ranks_due_work_and_fits_free_slots(app: Flask) -> None:
    cal = _calendar(app)
    service.create_event(_life(app), {
        "calendar_id": cal["id"], "title": "Busy",
        "start_at": "2026-11-20T09:00:00Z", "end_at": "2026-11-20T10:30:00Z",
    })
    low = plan_service.create_commitment(_life(app), {
        "title": "Low priority", "due_date": "2026-11-20",
        "estimate_minutes": 30, "importance": 1, "urgency": 1,
    })
    high = plan_service.create_commitment(_life(app), {
        "title": "High priority", "due_date": "2026-11-19",
        "estimate_minutes": 60, "importance": 4, "urgency": 4,
    })
    suggestion = service.suggest_day(_life(app), "2026-11-20")
    assert suggestion["date"] == "2026-11-20"
    assert [item["commitment_id"] for item in suggestion["suggestions"]] == [high["id"], low["id"]]
    first, second = suggestion["suggestions"]
    assert first["reason"] == "overdue"
    assert first["slot"]["start_at"] == "2026-11-20T08:00:00Z"
    assert first["slot"]["minutes"] == 60
    # The 08:00 slot was consumed; the next suggestion after the busy event.
    assert second["reason"] == "due today"
    assert second["slot"]["start_at"] == "2026-11-20T10:30:00Z"
    assert second["slot"]["minutes"] == 30
    # Read-only: no commitment was scheduled as a side effect.
    assert all(row["scheduled_date"] is None for row in _life(app).execute("SELECT scheduled_date FROM commitments"))


def test_suggest_day_ignores_done_habits_and_future_dates(app: Flask) -> None:
    day = "2026-11-21"
    done = plan_service.create_commitment(_life(app), {
        "title": "Done", "due_date": day, "estimate_minutes": 30,
        "importance": 4, "urgency": 4, "status": "done",
    })
    habit = plan_service.create_commitment(_life(app), {
        "title": "Habit", "kind": "habit", "estimate_minutes": 30,
        "importance": 4, "urgency": 4,
    })
    future = plan_service.create_commitment(_life(app), {
        "title": "Future", "due_date": "2026-12-01", "estimate_minutes": 30,
        "importance": 4, "urgency": 4,
    })
    titles = [item["title"] for item in service.suggest_day(_life(app), day)["suggestions"]]
    assert titles == []
    assert all(item["id"] > 0 for item in (done, habit, future))


def test_suggest_day_endpoint_and_validation(app: Flask) -> None:
    resp = app.test_client().get("/api/v1/time/plan/suggest?date=2026-11-20")
    assert resp.status_code == 200
    assert resp.get_json()["date"] == "2026-11-20"
    bad = app.test_client().get("/api/v1/time/plan/suggest?date=not-a-date")
    assert bad.status_code == 400
    assert bad.get_json()["error"]["code"] == "validation_error"


def test_ics_sync_is_idempotent_and_replaces_window(app: Flask, tmp_path: Path) -> None:
    ics_path = tmp_path / "feed.ics"
    ics_path.write_text(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
        "UID:a@example.com\r\nDTSTART:20261120T090000Z\r\nDTEND:20261120T100000Z\r\n"
        "SUMMARY:Imported meeting\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        encoding="utf-8",
    )
    cal = service.create_calendar(_life(app), {
        "name": "Imported", "source": "ics",
        "source_config": {"ics_path": str(ics_path)},
    })
    first = service.sync_calendar(_life(app), cal["id"])
    assert first["added"] == 1
    second = service.sync_calendar(_life(app), cal["id"])
    assert second["updated"] == 0 and second["added"] == 0
    events = service.events(_life(app), calendar_id=cal["id"])
    assert len(events) == 1 and events[0]["title"] == "Imported meeting"
    ics_path.write_text("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n", encoding="utf-8")
    third = service.sync_calendar(_life(app), cal["id"])
    assert third["removed"] == 1
    assert service.events(_life(app), calendar_id=cal["id"]) == []


# --- Timer / summary --------------------------------------------------------


def test_timer_one_active_and_stop_computes_duration(app: Flask) -> None:
    first = service.start_timer(_life(app), {"title": "Focus", "started_at": "2026-11-20T09:00:00Z"})
    with pytest.raises(ConflictError):
        service.start_timer(_life(app), {})
    stopped = service.stop_timer(_life(app), first["id"])
    assert stopped["ended_at"] is not None
    assert stopped["duration_min"] is not None and stopped["duration_min"] >= 0
    second = service.start_timer(_life(app), {"started_at": "2026-11-20T10:00:00Z"})
    assert second["id"] != first["id"]


def test_disabling_time_module_404s_endpoints_but_keeps_data(app: Flask) -> None:
    from app.db import get_db

    cal = _calendar(app)
    meta = get_db("meta")
    meta.execute("UPDATE modules SET enabled = 0 WHERE name = 'time'")
    meta.commit()
    with app.test_client() as client:
        response = client.get(f"/api/v1/time/events?calendar={cal['id']}")
        assert response.status_code == 404
    meta.execute("UPDATE modules SET enabled = 1 WHERE name = 'time'")
    meta.commit()
    assert service.calendars(_life(app)), "data must survive a module toggle"


def test_calendar_push_outbox_is_exactly_once(app: Flask, tmp_path: Path) -> None:
    import json

    from app.jobs.registry import JobContext
    from app.jobs.tasks import calendar_push_task

    conn = _life(app)
    cal = _calendar(app)
    created = service.create_event(conn, {
        "calendar_id": cal["id"], "title": "Push me",
        "start_at": "2026-11-21T09:00:00Z", "end_at": "2026-11-21T10:00:00Z",
    })
    assert created["push_pending"] is True
    ctx = JobContext(config=type("Cfg", (), {"data_dir": str(tmp_path)})(),
                     get_db=get_db)
    first = calendar_push_task(ctx)
    second = calendar_push_task(ctx)
    outbox = tmp_path / "calendar_push_outbox.jsonl"
    lines = outbox.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event_id"] == created["id"]
    assert first.counters["emitted"] == 1
    assert second.counters["emitted"] == 0
    assert service.event(conn, created["id"])["push_pending"] is False


def test_summary_combines_manual_and_derived_without_double_count(app: Flask) -> None:
    conn = _life(app)
    cal = _calendar(app)
    service.create_event(conn, {
        "calendar_id": cal["id"], "title": "Meeting",
        "start_at": "2026-11-20T09:00:00Z", "end_at": "2026-11-20T10:30:00Z",
    })
    service.create_entry(conn, {
        "title": "Focus", "started_at": "2026-11-20T11:00:00Z",
        "ended_at": "2026-11-20T11:45:00Z",
    })
    area = conn.execute("SELECT id FROM areas LIMIT 1").fetchone()["id"]
    cur = conn.execute(
        "INSERT INTO commitments (title, area_id, estimate_minutes, status, completed_at, "
        "created_at, updated_at) VALUES (?, ?, 60, 'done', ?, "
        "strftime('%Y-%m-%dT%H:%M:%SZ','now'), strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
        ("Finished task", area, "2026-11-20T12:00:00Z"),
    )
    conn.commit()
    linked = service.create_entry(conn, {
        "commitment_id": cur.lastrowid, "started_at": "2026-11-20T12:00:00Z",
        "ended_at": "2026-11-20T12:20:00Z",
    })
    assert linked["commitment_id"] == cur.lastrowid
    result = service.summary(conn, "2026-11-20", "2026-11-20", "day")
    row = next(item for item in result["rows"] if item["key"] == "2026-11-20")
    # 90 event + 45 manual + 20 linked manual; the 60 min estimate is skipped.
    assert row["derived_minutes"] == pytest.approx(90)
    assert row["manual_minutes"] == pytest.approx(65)
    assert result["total_minutes"] == pytest.approx(155)
