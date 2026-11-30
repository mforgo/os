"""Health endpoint tests: liveness + readiness, with and without app.db."""

from __future__ import annotations

import sqlite3
import sys
import types
from collections.abc import MutableMapping
from pathlib import Path
from types import ModuleType
from typing import cast

from flask import Flask
from flask.testing import FlaskClient
from pytest import MonkeyPatch
from werkzeug.test import TestResponse

from app import create_app
from app.config import AppConfig


def _json(resp: TestResponse) -> dict[str, object]:
    """Typed accessor for a response's JSON body."""
    return cast(dict[str, object], resp.get_json())


def test_health_ok(client: FlaskClient) -> None:
    resp = client.get("/api/v1/admin/health")
    assert resp.status_code == 200
    data = _json(resp)
    assert data["status"] == "ok"
    assert data["version"]  # non-empty version string


def test_health_version_matches_app(client: FlaskClient) -> None:
    from app import __version__

    data = _json(client.get("/api/v1/admin/health"))
    assert data["version"] == __version__


def test_ready_without_db_module(client: FlaskClient, monkeypatch: MonkeyPatch) -> None:
    """db module absent (parallel workstream) → degrade gracefully."""
    # None in sys.modules makes `import app.db` raise ImportError.
    modules = cast(MutableMapping[str, ModuleType | None], sys.modules)
    monkeypatch.setitem(modules, "app.db", None)
    resp = client.get("/api/v1/admin/health/ready")
    assert resp.status_code == 200
    data = _json(resp)
    assert data["ready"] is True
    assert data["db"] == "unavailable"
    checks = cast(dict[str, object], data["checks"])
    assert checks["data_dir"] is True


def test_ready_with_db_module(app: Flask, monkeypatch: MonkeyPatch) -> None:
    """db module present → PRAGMA integrity_check on the get_db() connection."""
    fake = types.ModuleType("app.db")
    conn = sqlite3.connect(":memory:")

    def _fake_get_db(*_args: object, **_kwargs: object) -> sqlite3.Connection:
        return conn

    def _fake_close_db(*_args: object, **_kwargs: object) -> None:
        return None

    setattr(fake, "get_db", _fake_get_db)
    setattr(fake, "close_db", _fake_close_db)
    monkeypatch.setitem(sys.modules, "app.db", fake)

    resp = app.test_client().get("/api/v1/admin/health/ready")
    assert resp.status_code == 200
    data = _json(resp)
    assert data["ready"] is True
    assert data["db"] == "ok"
    assert "db_detail" in data
    conn.close()


def test_ready_fails_when_data_dir_missing(tmp_path: Path) -> None:
    """Missing data dir → readiness 503 with a structured check result."""
    cfg = AppConfig(data_dir=tmp_path / "does-not-exist")
    ready_client = create_app(cfg).test_client()
    resp = ready_client.get("/api/v1/admin/health/ready")
    assert resp.status_code == 503
    data = _json(resp)
    assert data["ready"] is False
    checks = cast(dict[str, object], data["checks"])
    assert checks["data_dir"] is False
