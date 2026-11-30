"""Config endpoint tests + the structured JSON error contract."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, cast

from flask import Flask
from werkzeug.test import TestResponse

from app import create_app
from app.config import AppConfig
from app.errors import ApiError

if TYPE_CHECKING:
    from tests.conftest import ApiClient


def _json(resp: TestResponse) -> dict[str, object]:
    """Typed accessor for a response's JSON body."""
    return cast(dict[str, object], resp.get_json())


def test_config_returns_non_secret_flags(api_client: ApiClient) -> None:
    resp = api_client.get("/admin/config")
    assert resp.status_code == 200
    data = _json(resp)
    flags = cast(dict[str, object], data["flags"])
    assert flags["tailscale_only"] is True
    assert flags["sis_enabled"] is False
    assert flags["sis_automation"] is False
    # Non-secret runtime posture is fine to expose.
    assert data["port"] == 8080
    assert data["bind"] == "127.0.0.1"


def test_config_never_leaks_secrets(tmp_path: Path) -> None:
    """Session secret and PIN must never appear in the response."""
    secret = "SESSION-SECRET-CANARY-DO-NOT-LEAK"
    pin = "987654"
    cfg = AppConfig(
        data_dir=tmp_path,
        session_secret=secret,
        pin=pin,
    )
    resp = create_app(cfg).test_client().get("/api/v1/admin/config")
    assert resp.status_code == 200

    body = resp.get_data(as_text=True)
    assert secret not in body
    assert pin not in body

    data = _json(resp)
    flags = cast(dict[str, object], data["flags"])
    flat_keys = set(data) | set(flags)
    assert "session_secret" not in flat_keys
    assert "pin" not in flat_keys
    assert secret.lower() not in body.lower()


def test_patch_config_rejected(api_client: ApiClient) -> None:
    """Config mutation via API is not supported: 501 structured error."""
    resp = api_client.patch("/admin/config", json={"sis_enabled": True})
    assert resp.status_code == 501
    error = cast(dict[str, object], _json(resp)["error"])
    assert error["code"] == "not_implemented"
    assert error["message"]


def test_unknown_route_returns_structured_json_404(api_client: ApiClient) -> None:
    resp = api_client.get("/no-such-route")
    assert resp.status_code == 404
    data = _json(resp)
    assert set(data) == {"error"}
    error = cast(dict[str, object], data["error"])
    assert error["code"] == "not_found"
    assert error["message"]
    assert "request_id" in error


def test_domain_error_handler_shape(app: Flask, api_client: ApiClient) -> None:
    """A raised domain error renders the same structured JSON shape."""

    @app.route("/api/v1/_test/boom")
    def _boom() -> NoReturn:
        raise ApiError("kaboom", code="boom", status_code=418)

    resp = api_client.get("/_test/boom")
    assert resp.status_code == 418
    data = _json(resp)
    assert data["error"]["code"] == "boom"
    assert data["error"]["message"] == "kaboom"
    assert "request_id" in data["error"]

def test_config_includes_warnings(tmp_path: Path) -> None:
    cfg = AppConfig(data_dir=tmp_path)
    resp = create_app(cfg).test_client().get("/api/v1/admin/config")
    assert resp.status_code == 200
    data = _json(resp)
    assert "warnings" in data
