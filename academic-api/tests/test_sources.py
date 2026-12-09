"""Integration source adapters and manual sync endpoints (design/10 Phase G)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from app import create_app
from app.config import AppConfig
from app.integrations import sources
from app.jobs.registry import JobResult


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    with app.app_context():
        yield


@pytest.fixture
def ctx(app: Flask) -> sources.SourceContext:
    from app.db import get_db

    return sources.SourceContext(
        get_db=get_db, config=app.config["ACADEMIC_API"], logger=lambda _msg: None
    )


def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "OS_GMAIL_IMAP_USER", "OS_GMAIL_IMAP_PASSWORD", "OS_FITBIT_TOKEN",
        "FITBIT_ACCESS_TOKEN", "OS_STRAVA_TOKEN", "STRAVA_ACCESS_TOKEN",
        "OWL_ACCESS_KEY", "OWL_SESSION_COOKIE", "OS_OWNCLOUD_ICS_URL",
        "SIS_ENABLED", "SIS_AUTOMATION",
    ):
        monkeypatch.delenv(name, raising=False)


# --- Registry metadata -------------------------------------------------------


def test_source_metadata_covers_seeded_kinds(app: Flask) -> None:
    from app.db import get_db

    kinds = {row["kind"] for row in get_db("meta").execute("SELECT kind FROM sources")}
    assert kinds == set(sources.SOURCE_INFO)
    assert kinds == set(sources.ADAPTERS)
    for info in sources.SOURCE_INFO.values():
        assert info["manual_fallback"] and info["config_hint"]


def test_unknown_source_fails_loudly(ctx: sources.SourceContext) -> None:
    result = sources.run_source("not_a_source", ctx)
    assert result.status == "error" and "no adapter" in result.message


def test_unconfigured_sources_are_skipped(
    ctx: sources.SourceContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clean_env(monkeypatch)
    for kind in (
        "gmail", "fitbit", "strava", "sis", "moodle", "owl", "owncloud", "psd2",
    ):
        result = sources.run_source(kind, ctx)
        assert result.status == "skipped", (kind, result.message)
        assert result.message.startswith(kind)


# --- Real adapters -----------------------------------------------------------


def test_google_calendar_adapter_imports_ics(
    ctx: sources.SourceContext, tmp_path: Path
) -> None:
    from app.time import service as time_service

    ics = tmp_path / "feed.ics"
    ics.write_text(
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
        "UID:source-g@example.com\r\nDTSTART:20261120T090000Z\r\nDTEND:20261120T100000Z\r\n"
        "SUMMARY:Source meeting\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        encoding="utf-8",
    )
    conn = ctx.get_db("life")
    cal = time_service.create_calendar(conn, {
        "name": "Source feed", "source": "ics",
        "source_config": {"ics_path": str(ics)},
    })
    result = sources.run_source("google_calendar", ctx)
    assert result.status == "ok" and result.counters["added"] == 1
    assert time_service.events(conn, calendar_id=cal["id"])[0]["title"] == "Source meeting"
    again = sources.run_source("google_calendar", ctx)
    assert again.counters["added"] == 0


def test_george_email_adapter_maps_job_result(
    ctx: sources.SourceContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.jobs.tasks as tasks

    monkeypatch.setattr(
        tasks, "finance_email_task",
        lambda _ctx: JobResult(ok=True, summary="finance_email OK", counters={"files": 0}),
    )
    assert sources.run_source("george_email", ctx).status == "skipped"

    monkeypatch.setattr(
        tasks, "finance_email_task",
        lambda _ctx: JobResult(ok=True, summary="finance_email OK", counters={"files": 2, "inserted": 2}),
    )
    result = sources.run_source("george_email", ctx)
    assert result.status == "ok" and result.counters["inserted"] == 2


# --- HTTP endpoints ----------------------------------------------------------


def test_source_endpoints_kill_switch_and_sync(app: Flask) -> None:
    client = app.test_client()
    payload = client.get("/api/v1/system/sources").get_json()["sources"]
    assert payload and payload[0]["manual_fallback"] and payload[0]["config_hint"]

    source = next(row for row in payload if row["kind"] == "moodle")
    assert source["enabled"] is False

    response = client.post(f"/api/v1/system/sources/{source['id']}/sync")
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "source_disabled"

    enabled = client.patch(
        f"/api/v1/system/sources/{source['id']}", json={"enabled": True}
    ).get_json()
    assert enabled["enabled"] is True and enabled["status"] == "idle"

    synced = client.post(f"/api/v1/system/sources/{source['id']}/sync").get_json()
    assert synced["status"] == "skipped" and synced["last_sync_at"]
    assert "manual fallback" in synced["message"].lower() or "moodle" in synced["message"].lower()

    after = client.get("/api/v1/system/sources").get_json()["sources"]
    matching = next(row for row in after if row["id"] == source["id"])
    assert matching["status"] == "skipped" and matching["last_error"] is None

    client.patch(f"/api/v1/system/sources/{source['id']}", json={"enabled": False})
    assert client.post(f"/api/v1/system/sources/{source['id']}/sync").status_code == 409


def test_source_sync_records_error(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.api.system as system_api
    from app.integrations.sources import SourceResult

    monkeypatch.setattr(
        system_api, "run_source",
        lambda _kind, _ctx: SourceResult("error", "upstream refused the token", {"files": 0}),
    )
    client = app.test_client()
    source = next(
        row for row in client.get("/api/v1/system/sources").get_json()["sources"]
        if row["kind"] == "gmail"
    )
    client.patch(f"/api/v1/system/sources/{source['id']}", json={"enabled": True})
    response = client.post(f"/api/v1/system/sources/{source['id']}/sync")
    assert response.status_code == 200
    assert response.get_json()["status"] == "error"
    after = next(
        row for row in client.get("/api/v1/system/sources").get_json()["sources"]
        if row["id"] == source["id"]
    )
    assert after["status"] == "error" and after["last_error"] == "upstream refused the token"
