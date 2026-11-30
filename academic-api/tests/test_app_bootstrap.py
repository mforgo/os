"""App-factory bootstrap lifecycle: migrations at boot + scheduler lifecycle.

Phase 4 exit gate (design/08): a freshly-booted app must serve the resource
endpoints against a real schema (no "no such table" 500s), and the APScheduler
background scheduler must start with the app and stop with it.

Every test builds its own app rooted in ``tmp_path`` — the real data directory
is never touched.
"""

from __future__ import annotations

import gc
import sqlite3
from pathlib import Path
from typing import Protocol, cast

from flask import Flask
from flask.testing import FlaskClient
from pytest import MonkeyPatch
from werkzeug.test import TestResponse

from app import create_app
from app.config import AppConfig
from app.jobs.scheduler import shutdown_scheduler


class _Scheduler(Protocol):
    """The APScheduler surface these tests assert on."""

    @property
    def running(self) -> bool: ...


def _tables(db_file: Path) -> set[str]:
    """Table names of a SQLite database file."""
    with sqlite3.connect(str(db_file)) as conn:
        rows = cast(
            "list[tuple[str, ...]]",
            conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall(),
        )
    return {row[0] for row in rows}


def _scheduler_of(app: Flask) -> _Scheduler | None:
    """The scheduler the factory started for ``app``, if any."""
    return cast("_Scheduler | None", app.extensions.get("academic_scheduler"))


def _json(resp: TestResponse) -> dict[str, object]:
    """Typed accessor for a response's JSON body."""
    return cast("dict[str, object]", resp.get_json())


def test_factory_applies_migrations_without_explicit_init_db(tmp_path: Path) -> None:
    """Boot alone must migrate: no explicit init_db() call anywhere."""
    app = create_app(AppConfig.test_config(tmp_path))
    client: FlaskClient = app.test_client()

    for name in ("cards", "grades", "jobs", "meta"):
        assert (tmp_path / f"{name}.db").exists(), f"{name}.db was not created"

    assert {"decks", "cards", "reviews_fsrs"} <= _tables(tmp_path / "cards.db")
    assert "sis_grades" in _tables(tmp_path / "grades.db")
    assert {"jobs", "job_runs"} <= _tables(tmp_path / "jobs.db")
    assert "migrations" in _tables(tmp_path / "meta.db")

    # The whole point: resource endpoints answer instead of 500-ing on a
    # missing table.
    decks = client.get("/api/v1/decks")
    assert decks.status_code == 200, decks.get_data(as_text=True)
    cards = client.get("/api/v1/cards")
    assert cards.status_code == 200, cards.get_data(as_text=True)


def test_factory_applies_migrations_to_an_existing_empty_data_dir(tmp_path: Path) -> None:
    """A brand-new (empty) data directory is migrated on boot."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app(AppConfig(data_dir=data_dir, enable_scheduler=False))
    assert (data_dir / "cards.db").exists()
    assert app.test_client().get("/api/v1/decks").status_code == 200


def test_factory_starts_scheduler_when_enabled(tmp_path: Path) -> None:
    """``enable_scheduler=True`` boots the APScheduler background thread."""
    app = create_app(AppConfig(data_dir=tmp_path, enable_scheduler=True))
    try:
        scheduler = _scheduler_of(app)
        assert scheduler is not None
        assert scheduler.running is True
        assert app.extensions.get("academic_scheduler_error") is None
    finally:
        shutdown_scheduler(app)


def test_factory_does_not_start_scheduler_in_test_config(tmp_path: Path) -> None:
    """The test config disables the scheduler: no background thread per test."""
    cfg = AppConfig.test_config(tmp_path)
    assert cfg.enable_scheduler is False

    app = create_app(cfg)
    scheduler = _scheduler_of(app)
    assert scheduler is None or scheduler.running is False
    assert app.extensions.get("academic_scheduler_error") is None


def test_shutdown_stops_scheduler_and_is_idempotent(tmp_path: Path) -> None:
    """Shutdown stops the thread and is safe to call twice."""
    app = create_app(AppConfig(data_dir=tmp_path, enable_scheduler=True))
    scheduler = _scheduler_of(app)
    assert scheduler is not None
    assert scheduler.running is True

    shutdown_scheduler(app)
    assert scheduler.running is False

    shutdown_scheduler(app)
    assert scheduler.running is False


def test_scheduler_stops_when_the_app_is_garbage_collected(tmp_path: Path) -> None:
    """The scheduler thread must not outlive the app object."""
    app = create_app(AppConfig(data_dir=tmp_path, enable_scheduler=True))
    scheduler = _scheduler_of(app)
    assert scheduler is not None
    assert scheduler.running is True

    del app
    gc.collect()

    assert scheduler.running is False


def test_scheduler_start_failure_is_visible_on_the_health_surface(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """A dead scheduler still serves requests, but never silently."""
    import app.jobs.scheduler as scheduler_module

    def _boom(_app: Flask) -> None:
        raise RuntimeError("apscheduler unavailable")

    monkeypatch.setattr(scheduler_module, "start_scheduler", _boom)

    app = create_app(AppConfig(data_dir=tmp_path, enable_scheduler=True))
    client = app.test_client()

    live = client.get("/api/v1/admin/health")
    assert live.status_code == 200
    scheduler_state = cast("dict[str, object]", _json(live)["scheduler"])
    assert scheduler_state["status"] == "error"
    assert "apscheduler unavailable" in str(scheduler_state["message"])

    ready = client.get("/api/v1/admin/health/ready")
    assert ready.status_code == 503
    ready_payload = _json(ready)
    assert ready_payload["ready"] is False
    checks = cast("dict[str, object]", ready_payload["checks"])
    assert checks["scheduler"] in (False, "error", "disabled") or ready_payload.get("scheduler", {}).get("status") == "error"
