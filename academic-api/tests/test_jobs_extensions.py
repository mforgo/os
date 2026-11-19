"""Real behaviour for the previously stubbed scheduled jobs (design/02, §07).

All tests are offline: no healthcheck network calls and no writes outside the
tmp data dir / tmp export dir.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest

from app import create_app
from app.config import AppConfig
from app.db import get_db, init_db
from app.jobs import JobContext
from app.jobs.tasks import exports_task, health_ping_task, optimizer_task


def _ctx(app, config: AppConfig | None = None) -> JobContext:
    return JobContext(
        config=config or app.config["ACADEMIC_API"],
        get_db=get_db,
        logger=app.logger,
        app=app,
    )


def test_app_config_fsrs_flags_from_env_and_public_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("FSRSX_ENABLE_RT", "true")
    monkeypatch.setenv("FSRSX_INTERLEAVE_WITH_SIBLINGS", "1")
    cfg = AppConfig.from_env()
    assert cfg.fsrsx_enable_rt is True
    assert cfg.fsrsx_interleave_with_siblings is True
    assert cfg.public_flags["fsrsx_enable_rt"] is True
    assert cfg.public_flags["fsrsx_interleave_with_siblings"] is True

    safe = AppConfig.test_config(tmp_path)
    assert safe.fsrsx_enable_rt is False
    assert safe.fsrsx_interleave_with_siblings is False


def test_optimizer_task_stores_flagged_session_plan(tmp_path):
    cfg = AppConfig.test_config(
        tmp_path,
        fsrsx_enable_rt=True,
        fsrsx_interleave_with_siblings=True,
    )
    app = create_app(cfg)
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        conn = get_db("cards")
        with conn:
            conn.execute("INSERT INTO notes (id, flds, sfld, tags) VALUES (1, 'a', 'a', '')")
            conn.execute("INSERT INTO cards (id, note_id, deck_id) VALUES (10, 1, NULL)")
            conn.execute(
                "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review) "
                "VALUES (10, 5.0, 12.0, 2, 0, 3, 1700000000)"
            )
            conn.execute(
                "INSERT INTO reviews_fsrs (id, card_id, review_time, delta_t, rating, review_state, duration_ms, sibling_key) "
                "VALUES (1, 10, 1700000000000, 1.0, 3, 2, 2500, 'nid:1')"
            )

    result = optimizer_task(_ctx(app, cfg))
    assert result.ok
    assert result.counters["cards"] == 1
    assert result.counters["queued"] == 1
    assert result.counters["stored"] is True
    assert result.counters["fsrsx_enable_rt"] is True
    assert result.counters["fsrsx_interleave_with_siblings"] is True

    with app.app_context():
        row = get_db("meta").execute(
            "SELECT value, value_type FROM config WHERE key = 'fsrs.optimizer.last'"
        ).fetchone()
    assert row is not None
    assert row["value_type"] == "json"
    plan = json.loads(row["value"])
    assert plan["fsrsx_enable_rt"] is True
    assert plan["fsrsx_interleave_with_siblings"] is True
    assert plan["queue"][0]["card_id"] == 10
    assert plan["rt"]["count"] == 1


def test_exports_task_creates_manifest_and_artifact(tmp_path, monkeypatch):
    pytest.importorskip("compression", reason="optional zstd backend not installed")
    exports_dir = tmp_path / "scheduled-exports"
    monkeypatch.setenv("ACADEMIC_API_EXPORTS_DIR", str(exports_dir))
    monkeypatch.delenv("ACADEMIC_API_EXPORT_SCOPES", raising=False)
    monkeypatch.delenv("EXPORT_SCOPES", raising=False)
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)

    result = exports_task(_ctx(app))
    assert result.ok
    assert result.counters["exports"] == "created"
    assert result.counters["export_id"]
    assert "vault" not in " ".join(result.counters["scopes"])

    with app.app_context():
        row = get_db("meta").execute(
            "SELECT status, archive_path FROM export_manifests WHERE export_id = ?",
            (result.counters["export_id"],),
        ).fetchone()
    assert row is not None
    assert row["status"] == "ready"
    assert Path(row["archive_path"]).is_file()


def test_exports_task_calls_service_with_request_context(tmp_path, monkeypatch):
    """The job drives the real exports route function signature, offline."""
    fake = types.ModuleType("app.api.exports")
    fake.SUPPORTED_SCOPES = ("fsrs", "grades", "jobs", "meta", "config", "vault:academic")

    def fake_create_export():
        from flask import has_request_context, request

        assert has_request_context()
        scopes = (request.get_json(silent=True) or {}).get("scopes", [])
        return {
            "export_id": "scheduled-1",
            "manifest": {"files": [{"path": "cards.db"}]},
        }, 201

    fake.create_export = fake_create_export
    monkeypatch.setitem(sys.modules, "app.api.exports", fake)
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)

    result = exports_task(_ctx(app))
    assert result.ok
    assert result.counters["exports"] == "created"
    assert result.counters["export_id"] == "scheduled-1"
    assert result.counters["files"] == 1
    assert "vault:academic" not in result.counters["scopes"]


def test_health_ping_never_calls_network_in_testing(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    monkeypatch.setenv("MONITORING_ENABLED", "true")
    monkeypatch.setenv("HEALTHCHECKS_URL", "https://example.invalid/ping-secret")

    def _forbidden(*args, **kwargs):
        raise AssertionError("health_ping_task must not perform network I/O in tests")

    monkeypatch.setattr("httpx.get", _forbidden)
    result = health_ping_task(_ctx(app))
    assert result.ok
    assert result.counters["pinged"] is False
    assert result.counters["configured"] is True
    assert "example.invalid" not in result.summary
    assert "ping-secret" not in result.summary


def test_health_ping_without_url_is_skipped(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    monkeypatch.delenv("HEALTHCHECKS_URL", raising=False)
    monkeypatch.delenv("HEALTHCHECK_URL", raising=False)
    result = health_ping_task(_ctx(app))
    assert result.ok
    assert result.counters["pinged"] is False
