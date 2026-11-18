"""Tailscale-native auth middleware: session gate, PIN, TOTP (design/05 §5.2).

The Tailscale device identity is the *network* boundary (design/06 §6.2);
this module is app-level defense-in-depth on top of it. No JWT — the app
session is the signed ``HttpOnly`` cookie ``session`` issued by
``POST /api/v1/auth/login``.

Modes (exact documented behavior):

- **Presence mode** — ``cfg.pin`` and ``cfg.totp_secret`` both empty: no
  app-level factor is configured, so the gate is DISABLED and every
  ``/api/v1`` request is allowed without logging in (trust-on-network,
  presence behind Tailscale; tests that never log in are never locked out).
  Login still succeeds and still issues the session cookie so downstream
  code can rely on it.
- **Gate mode** — at least one of PIN/TOTP configured: non-exempt
  ``/api/v1`` requests must carry a session cookie from a successful login,
  otherwise the guard raises ``ApiError(401, "unauthorized")`` →
  ``{"error": {"code": "unauthorized", "message": ...}}``.

- **Step-up re-auth** — ``OS_REAUTH_MINUTES=N`` (default 0 = off): in gate
  mode only, requests to ``/api/v1/money/*`` and ``/api/v1/body/medical*``
  require a login within the last N minutes, otherwise ``ApiError(401,
  "reauth_required")`` (design/10 §10.21). Presence mode has no app-level
  factor to step up and ignores the flag. ``POST /auth/login`` records the
  timestamp; the web client's existing 401 handler shows the login prompt.

Exempt paths (never gated): ``/api/v1/auth/*`` (login/status/logout),
``/api/v1/admin/health`` + ``/ready`` (probes must not require auth), and
``/api/v1/admin/config`` (non-secret posture flags, design/05 §5.3 — kept
open like health so unauthenticated posture checks keep working).

Session signing: Flask signs ``session`` with ``app.config["SECRET_KEY"]``,
sourced by ``create_app`` from ``cfg.session_secret``; when that is empty
(pure dev/test), ``create_app`` falls back to an EPHEMERAL per-process
secret (``secrets.token_hex(32)`` — runtime-generated, never hardcoded,
never in git). Ephemeral keys mean sessions do not survive a process
restart; production must set ``ACADEMIC_API_SESSION_SECRET`` (§6.6).

TOTP (RFC 6238): stdlib-only HMAC-SHA1, 30 s step, 6 digits, ±1 step
clock-skew window. Active only when ``cfg.totp_secret`` (base32, env
``ACADEMIC_API_TOTP_SECRET``) is set; when unset TOTP is not required.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import struct
import time
from collections.abc import Callable
from functools import wraps
from typing import ParamSpec, TypeVar, cast

from flask import Flask, current_app, request, session

from .config import AppConfig
from .errors import ApiError

_P = ParamSpec("_P")
_R = TypeVar("_R")

__all__ = [
    "AUTH_PATH_PREFIX",
    "EXEMPT_PATHS",
    "gate_enabled",
    "install_auth_guard",
    "is_authenticated",
    "require_auth",
    "totp_code",
    "verify_totp",
]

EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/v1/admin/health",
        "/api/v1/admin/health/ready",
        "/api/v1/admin/config",
    }
)
AUTH_PATH_PREFIX = "/api/v1/auth"

_STEP_SECONDS = 30
_DIGITS = 6
_TOTP_WINDOW = 1  # accepted clock skew: adjacent steps only


def get_config() -> AppConfig:
    """The :class:`AppConfig` bound to the current app."""
    return cast(AppConfig, current_app.config["ACADEMIC_API"])


def gate_enabled(cfg: AppConfig | None = None) -> bool:
    """True when a PIN and/or TOTP factor is configured (gate mode)."""
    active = cfg if cfg is not None else get_config()
    return bool(active.pin or active.totp_secret)


def is_authenticated() -> bool:
    """True when the current request carries a logged-in session cookie."""
    return bool(session.get("authenticated"))


def _is_exempt(path: str) -> bool:
    return (
        path in EXEMPT_PATHS
        or path == AUTH_PATH_PREFIX
        or path.startswith(AUTH_PATH_PREFIX + "/")
    )


def _is_step_up_path(path: str) -> bool:
    """Sensitive endpoints subject to opt-in re-auth (design/10 §10.27)."""
    return (
        path == "/api/v1/money"
        or path.startswith("/api/v1/money/")
        or path.startswith("/api/v1/body/medical")
    )


def check_request_auth() -> None:
    """Raise ``ApiError(401)`` unless the current request may proceed.

    Core of both the ``before_request`` guard and the :func:`require_auth`
    decorator; see the module docstring for the mode semantics. When
    ``OS_REAUTH_MINUTES`` is set, an authenticated session that is older than
    that many minutes must re-login before touching money/medical endpoints;
    the web client turns the resulting 401 into its normal re-login prompt.
    """
    path = request.path
    if path != "/api/v1" and not path.startswith("/api/v1/"):
        return
    if _is_exempt(path):
        return
    if not gate_enabled():
        return  # presence mode: the Tailscale boundary is the factor
    if not is_authenticated():
        raise ApiError(
            "Authentication required: POST /api/v1/auth/login to obtain a session cookie (design/05 §5.2).",
            code="unauthorized",
            status_code=401,
        )
    cfg = get_config()
    if cfg.reauth_minutes > 0 and _is_step_up_path(path):
        authenticated_at = session.get("authenticated_at")
        now = time.time()
        if (
            not isinstance(authenticated_at, (int, float))
            or now - float(authenticated_at) > cfg.reauth_minutes * 60
        ):
            raise ApiError(
                f"Sensitive data requires a recent login (within {cfg.reauth_minutes} min).",
                code="reauth_required",
                status_code=401,
            )


def require_auth(view: Callable[_P, _R]) -> Callable[_P, _R]:
    """Decorator form of :func:`check_request_auth` for individual views."""

    @wraps(view)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        check_request_auth()
        return view(*args, **kwargs)

    return wrapper


def install_auth_guard(app: Flask) -> None:
    """Register the session guard as an app-level ``before_request`` hook.

    App-level (not blueprint-level) on purpose: resource blueprints are
    module-level singletons nested once per process, while tests build a
    fresh app per fixture — a blueprint hook would accumulate duplicates.
    """
    _ = app.before_request(check_request_auth)


def _b32_key(secret_b32: str) -> bytes:
    """Decode a base32 TOTP secret (tolerates case, spaces, hyphens, padding)."""
    normalized = "".join(ch for ch in secret_b32.strip() if ch not in " -\t").upper()
    normalized += "=" * (-len(normalized) % 8)
    return base64.b32decode(normalized)  # binascii.Error (a ValueError) on garbage


def totp_code(secret_b32: str, for_time: float | None = None) -> str:
    """RFC 6238 TOTP code (HMAC-SHA1, 30 s step, 6 digits) — stdlib only."""
    key = _b32_key(secret_b32)
    timestamp = time.time() if for_time is None else for_time
    counter = int(timestamp // _STEP_SECONDS)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 10 ** _DIGITS:0{_DIGITS}d}"


def verify_totp(secret_b32: str, code: str, for_time: float | None = None) -> bool:
    """True when ``code`` matches this step or a ±1-step neighbour."""
    if len(code) != _DIGITS or not code.isascii() or not code.isdigit():
        return False
    timestamp = time.time() if for_time is None else for_time
    for step in range(-_TOTP_WINDOW, _TOTP_WINDOW + 1):
        expected = totp_code(secret_b32, timestamp + step * _STEP_SECONDS)
        if hmac.compare_digest(expected, code):
            return True
    return False
