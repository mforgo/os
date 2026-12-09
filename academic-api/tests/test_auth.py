"""Phase 4 auth workstream tests — Tailscale-native session gate (design/05 §5.2).

Covers the required matrix: PIN login (correct/wrong/typed), presence mode
(empty PIN, gate disabled, nothing locked out), enforcement on protected
``/api/v1`` routes (401 → 200 after login), open health probes in every mode,
constant-time PIN comparison + zero secret leakage from ``/auth/status`` and
``/admin/config``, optional RFC 6238 TOTP (wrong/correct/disabled), and the
opt-in step-up re-auth for money/medical endpoints (design/10 §10.21).

Protected-route probes use a test-owned route plus whatever resource
blueprints are registered — never another workstream's module internals, so
concurrent rewrites of e.g. ``decks.py`` cannot flip these results.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import inspect
import struct
import time
from pathlib import Path
from typing import cast

import pytest
from flask import Flask
from werkzeug.test import TestResponse

from app import create_app
from app.config import AppConfig

_TOTP_SECRET = "JBSWY3DPEHPK3PXP"  # test-only base32 secret (not a real credential)
_RFC6238_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # base32(ASCII "12345678901234567890")
_CANARY_PIN = "PIN-CANARY-9271"
_CANARY_SESSION = "SESSION-SECRET-CANARY-DO-NOT-LEAK"


def _build(
    tmp_path: Path,
    *,
    pin: str = "",
    totp_secret: str = "",
    session_secret: str = "",
    reauth_minutes: int = 0,
) -> Flask:
    cfg = AppConfig(
        data_dir=tmp_path,
        pin=pin,
        totp_secret=totp_secret,
        session_secret=session_secret,
        reauth_minutes=reauth_minutes,
    )
    application = create_app(cfg)
    application.config["TESTING"] = True
    return application


def _add_reauth_probes(app: Flask) -> None:
    """Register harmless probe routes on both step-up and plain path families."""

    @app.get("/api/v1/money/_auth_probe")
    def _money_probe() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/body/medical/_auth_probe")
    def _medical_probe() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/api/v1/_plain_probe")
    def _plain_probe() -> dict[str, bool]:
        return {"ok": True}


def _json(resp: TestResponse) -> dict[str, object]:
    """Typed accessor for a response's JSON body (mirrors test_config_api)."""
    return cast(dict[str, object], resp.get_json())


def _error_of(resp: TestResponse) -> dict[str, object]:
    return cast("dict[str, object]", _json(resp)["error"])


def _totp_at(secret_b32: str, when: float) -> str:
    """Independent RFC 6238 oracle computed in the test (not app code)."""
    key = base64.b32decode(secret_b32)
    counter = int(when // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def _wrong_code(*valid_codes: str) -> str:
    """A 6-digit code guaranteed to differ from every accepted step."""
    code = "000000"
    while code in valid_codes:
        code = f"{(int(code) + 1) % 1_000_000:06d}"
    return code


# --- (i) configured PIN ----------------------------------------------------


def test_login_wrong_pin_returns_401_structured(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="246813")
    resp = app.test_client().post("/api/v1/auth/login", json={"pin": "111111"})
    assert resp.status_code == 401
    assert set(_json(resp)) == {"error"}
    error = _error_of(resp)
    assert {"code","message"}.issubset(set(error))
    assert error["code"] == "unauthorized"
    assert error["message"]


def test_login_correct_pin_issues_cookie_status_and_logout(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="246813")
    client = app.test_client()

    resp = client.post("/api/v1/auth/login", json={"pin": "246813"})
    assert resp.status_code == 200
    assert resp.get_json() == {
        "authenticated": True,
        "pin_required": True,
        "totp_required": False,
    }
    session_cookies = [
        c for c in resp.headers.getlist("Set-Cookie") if c.startswith("session=")
    ]
    assert session_cookies, "login must issue the session cookie"
    cookie = session_cookies[0]
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "SameSite=Lax" in cookie

    status = client.get("/api/v1/auth/status")
    assert status.status_code == 200
    assert status.get_json() == {
        "authenticated": True,
        "pin_required": True,
        "totp_required": False,
    }

    out = client.post("/api/v1/auth/logout")
    assert out.status_code == 200
    assert out.get_json()["authenticated"] is False
    assert any(
        c.startswith("session=") for c in out.headers.getlist("Set-Cookie")
    ), "logout must touch the session cookie"
    after = client.get("/api/v1/auth/status")
    assert after.get_json()["authenticated"] is False


def test_login_pin_must_be_a_string_when_pin_gate_active(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="246813")
    resp = app.test_client().post("/api/v1/auth/login", json={"pin": 246813})
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "validation_error"


def test_login_non_object_body_rejected(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="246813")
    resp = app.test_client().post("/api/v1/auth/login", json=["not", "an", "object"])
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "validation_error"


# --- (ii) presence mode (empty PIN) ---------------------------------------


def test_presence_mode_login_succeeds_without_pin(tmp_path: Path) -> None:
    app = _build(tmp_path)
    client = app.test_client()

    resp = client.post("/api/v1/auth/login", json={})
    assert resp.status_code == 200
    assert resp.get_json()["authenticated"] is True
    assert any(c.startswith("session=") for c in resp.headers.getlist("Set-Cookie"))

    status = client.get("/api/v1/auth/status")
    assert status.status_code == 200
    data = _json(status)
    assert set(data) == {"authenticated", "pin_required", "totp_required"}
    assert data == {"authenticated": True, "pin_required": False, "totp_required": False}


def test_presence_mode_never_locks_out_unauthenticated_requests(tmp_path: Path) -> None:
    """Documented behavior: with no PIN/TOTP configured the guard is off."""
    app = _build(tmp_path)

    @app.get("/api/v1/_presence_probe")
    def _probe() -> dict[str, bool]:
        return {"ok": True}

    resp = app.test_client().get("/api/v1/_presence_probe")
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True}


# --- (iii) enforcement on protected routes --------------------------------


def test_protected_route_401_unauthenticated_200_after_login(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="135724")

    @app.get("/api/v1/_auth_probe")
    def _probe() -> dict[str, bool]:
        return {"ok": True}

    client = app.test_client()
    unauth = client.get("/api/v1/_auth_probe")
    assert unauth.status_code == 401
    error = _error_of(unauth)
    assert {"code","message"}.issubset(set(error))
    assert error["code"] == "unauthorized"

    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    authed = client.get("/api/v1/_auth_probe")
    assert authed.status_code == 200
    assert authed.get_json() == {"ok": True}


@pytest.mark.parametrize(
    "resource_path",
    ["/decks", "/reviews", "/cards", "/admin/jobs"],
)
def test_registered_resource_routes_gated_when_unauthenticated(
    tmp_path: Path, resource_path: str
) -> None:
    """Real resource routes must 401 pre-login whenever they are registered
    (the guard short-circuits before the view, so parallel rewrites of the
    view itself cannot affect this result)."""
    app = _build(tmp_path, pin="135724")
    if not any(
        rule.rule == f"/api/v1{resource_path}"
        for rule in app.url_map.iter_rules()
    ):
        pytest.skip(f"{resource_path} not registered yet (parallel workstream)")
    client = app.test_client()

    unauth = client.get(f"/api/v1{resource_path}")
    assert unauth.status_code == 401
    assert unauth.get_json()["error"]["code"] == "unauthorized"

    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    logged_in = client.get(f"/api/v1{resource_path}")
    assert logged_in.status_code != 401, "guard must pass once authenticated"


# --- (iv) health stays open ------------------------------------------------


@pytest.mark.parametrize(
    ("pin", "totp_secret"),
    [("", ""), ("424242", ""), ("424242", _TOTP_SECRET)],
    ids=["presence", "pin", "pin+totp"],
)
def test_health_endpoints_open_without_auth(
    tmp_path: Path, pin: str, totp_secret: str
) -> None:
    app = _build(tmp_path, pin=pin, totp_secret=totp_secret)
    client = app.test_client()

    live = client.get("/api/v1/admin/health")
    assert live.status_code == 200
    assert live.get_json()["status"] == "ok"

    ready = client.get("/api/v1/admin/health/ready")
    assert ready.status_code == 200
    assert ready.get_json()["ready"] is True


def test_auth_status_reachable_without_session_in_gate_mode(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="246813")
    resp = app.test_client().get("/api/v1/auth/status")
    assert resp.status_code == 200
    assert resp.get_json() == {
        "authenticated": False,
        "pin_required": True,
        "totp_required": False,
    }


# --- (v) constant-time compare + no secret leakage ------------------------


def test_pin_comparison_is_constant_time_digest() -> None:
    from app.api import auth as auth_api

    source = inspect.getsource(auth_api.login)
    assert "hmac.compare_digest" in source


def test_no_secret_leakage_from_status_and_config(tmp_path: Path) -> None:
    app = _build(
        tmp_path,
        pin=_CANARY_PIN,
        session_secret=_CANARY_SESSION,
        totp_secret=_TOTP_SECRET,
    )
    client = app.test_client()
    login = client.post(
        "/api/v1/auth/login",
        json={"pin": _CANARY_PIN, "totp": _totp_at(_TOTP_SECRET, time.time())},
    )
    assert login.status_code == 200

    for path in ("/api/v1/auth/status", "/api/v1/admin/config"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        body = resp.get_data(as_text=True)
        assert _CANARY_PIN not in body, path
        assert _CANARY_SESSION not in body, path
        assert _TOTP_SECRET not in body, path

    status = _json(client.get("/api/v1/auth/status"))
    assert set(status) == {"authenticated", "pin_required", "totp_required"}


def test_config_open_and_secretless_in_gate_mode(tmp_path: Path) -> None:
    app = _build(tmp_path, pin=_CANARY_PIN, session_secret=_CANARY_SESSION)
    resp = app.test_client().get("/api/v1/admin/config")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert _CANARY_PIN not in body
    assert _CANARY_SESSION not in body


def test_secret_key_from_env_or_ephemeral_never_empty(tmp_path: Path) -> None:
    assert _build(tmp_path).config["SECRET_KEY"], "ephemeral per-process fallback"
    assert (
        _build(tmp_path, session_secret=_CANARY_SESSION).config["SECRET_KEY"]
        == _CANARY_SESSION
    )


# --- (vi) TOTP ------------------------------------------------------------


def test_totp_rfc6238_reference_vector() -> None:
    from app.auth import totp_code

    # RFC 6238 Appendix B (SHA-1, T = 59 s → counter 1): 8-digit 94287082.
    assert totp_code(_RFC6238_SECRET, for_time=59) == "287082"


def test_totp_wrong_and_missing_rejected_correct_accepted(tmp_path: Path) -> None:
    app = _build(tmp_path, totp_secret=_TOTP_SECRET)
    client = app.test_client()
    now = time.time()
    accepted = tuple(_totp_at(_TOTP_SECRET, now + s * 30) for s in (-1, 0, 1))
    wrong = _wrong_code(*accepted)

    wrong_resp = client.post("/api/v1/auth/login", json={"totp": wrong})
    assert wrong_resp.status_code == 401
    assert wrong_resp.get_json()["error"]["code"] == "unauthorized"

    missing_resp = client.post("/api/v1/auth/login", json={})
    assert missing_resp.status_code == 401
    assert missing_resp.get_json()["error"]["code"] == "unauthorized"

    good_resp = client.post("/api/v1/auth/login", json={"totp": accepted[1]})
    assert good_resp.status_code == 200
    assert good_resp.get_json() == {
        "authenticated": True,
        "pin_required": False,
        "totp_required": True,
    }


def test_totp_combined_with_pin(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="481516", totp_secret=_TOTP_SECRET)
    client = app.test_client()
    now = time.time()
    good = _totp_at(_TOTP_SECRET, now)
    wrong = _wrong_code(
        *(_totp_at(_TOTP_SECRET, now + s * 30) for s in (-1, 0, 1))
    )

    assert (
        client.post(
            "/api/v1/auth/login", json={"pin": "481516", "totp": wrong}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"pin": "000000", "totp": good}
        ).status_code
        == 401
    )
    resp = client.post("/api/v1/auth/login", json={"pin": "481516", "totp": good})
    assert resp.status_code == 200
    assert resp.get_json()["totp_required"] is True


def test_totp_disabled_is_ignored(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="481516")
    client = app.test_client()
    resp = client.post(
        "/api/v1/auth/login", json={"pin": "481516", "totp": "000000"}
    )
    assert resp.status_code == 200
    data = _json(resp)
    assert data["authenticated"] is True
    assert data["totp_required"] is False


def test_totp_malformed_when_enabled_returns_401(tmp_path: Path) -> None:
    app = _build(tmp_path, totp_secret=_TOTP_SECRET)
    resp = app.test_client().post("/api/v1/auth/login", json={"totp": "abc"})
    assert resp.status_code == 401
    assert resp.get_json()["error"]["code"] == "unauthorized"


# --- (vi) optional step-up re-auth (design/10 §10.21) ----------------------


def test_reauth_off_by_default_allows_stale_session(tmp_path: Path) -> None:
    """OS_REAUTH_MINUTES=0 (default) must not change any live behavior."""
    app = _build(tmp_path, pin="135724")  # reauth_minutes defaults to 0
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    with client.session_transaction() as sess:
        sess["authenticated_at"] = time.time() - 86400
    assert client.get("/api/v1/money/_auth_probe").status_code == 200
    assert client.get("/api/v1/body/medical/_auth_probe").status_code == 200


def test_reauth_fresh_session_passes_sensitive_paths(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    assert client.get("/api/v1/money/_auth_probe").status_code == 200
    assert client.get("/api/v1/body/medical/_auth_probe").status_code == 200


@pytest.mark.parametrize(
    "path", ["/api/v1/money/_auth_probe", "/api/v1/body/medical/_auth_probe"]
)
def test_reauth_stale_session_returns_401_reauth_required(
    tmp_path: Path, path: str
) -> None:
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    with client.session_transaction() as sess:
        sess["authenticated_at"] = time.time() - (15 * 60 + 60)
    resp = client.get(path)
    assert resp.status_code == 401
    error = _error_of(resp)
    assert error["code"] == "reauth_required"
    assert "recent login" in str(error["message"])


def test_reauth_missing_timestamp_requires_login(tmp_path: Path) -> None:
    """A legacy/pre-flag session has no timestamp and must step up."""
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    with client.session_transaction() as sess:
        sess.pop("authenticated_at", None)
    resp = client.get("/api/v1/money/_auth_probe")
    assert resp.status_code == 401
    assert _error_of(resp)["code"] == "reauth_required"


def test_reauth_relogin_refreshes_step_up(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    with client.session_transaction() as sess:
        sess["authenticated_at"] = time.time() - 86400
    assert _error_of(client.get("/api/v1/money/_auth_probe"))["code"] == "reauth_required"
    # Re-login refreshes the timestamp; no special reauth endpoint is needed.
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    assert client.get("/api/v1/money/_auth_probe").status_code == 200
    with client.session_transaction() as sess:
        assert time.time() - float(sess["authenticated_at"]) < 60


def test_reauth_does_not_gate_plain_paths(tmp_path: Path) -> None:
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.post("/api/v1/auth/login", json={"pin": "135724"}).status_code == 200
    with client.session_transaction() as sess:
        sess["authenticated_at"] = time.time() - 86400
    assert client.get("/api/v1/_plain_probe").status_code == 200
    assert client.get("/api/v1/plan/commitments").status_code == 200


def test_reauth_ignored_in_presence_mode(tmp_path: Path) -> None:
    """Presence mode has no app-level factor to step up; the flag is inert."""
    app = _build(tmp_path, reauth_minutes=15)  # no PIN => gate disabled
    _add_reauth_probes(app)
    client = app.test_client()
    assert client.get("/api/v1/money/_auth_probe").status_code == 200
    assert client.get("/api/v1/body/medical/_auth_probe").status_code == 200


def test_reauth_unauthenticated_still_returns_unauthorized(tmp_path: Path) -> None:
    """Step-up must never weaken the base session gate."""
    app = _build(tmp_path, pin="135724", reauth_minutes=15)
    _add_reauth_probes(app)
    resp = app.test_client().get("/api/v1/money/_auth_probe")
    assert resp.status_code == 401
    assert _error_of(resp)["code"] == "unauthorized"


@pytest.mark.parametrize("bad", [-1, 1441])
def test_reauth_minutes_range_validated(tmp_path: Path, bad: int) -> None:
    with pytest.raises(ValueError, match="OS_REAUTH_MINUTES"):
        AppConfig(data_dir=tmp_path, reauth_minutes=bad)


def test_reauth_minutes_env_loading(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """OS_REAUTH_MINUTES is read from the environment, defaulting to off."""
    monkeypatch.delenv("OS_MEDICAL_ENABLED", raising=False)
    monkeypatch.setenv("OS_REAUTH_MINUTES", "15")
    assert AppConfig.from_env().reauth_minutes == 15
    monkeypatch.setenv("OS_REAUTH_MINUTES", "0")
    assert AppConfig.from_env().reauth_minutes == 0


def test_reauth_minutes_in_public_posture(tmp_path: Path) -> None:
    """The non-secret flag is surfaced in /admin/config, never the secret itself."""
    cfg = AppConfig(data_dir=tmp_path, reauth_minutes=15)
    assert cfg.public_flags["reauth_minutes"] == 15
    app = create_app(cfg)
    app.config["TESTING"] = True
    resp = app.test_client().get("/api/v1/admin/config")
    assert resp.status_code == 200
    assert _json(resp)["flags"]["reauth_minutes"] == 15
