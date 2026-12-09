"""Auth endpoints: login gate, logout, session status (design/05 §5.2).

Blueprint contract (``app/api/__init__.py``): unique name ``auth``, routes
relative to ``/api/v1``, no ``url_prefix`` — auto-registered by
``create_app`` via ``OPTIONAL_RESOURCE_MODULES`` (``app.api.auth``).

- ``POST /auth/login`` — ``{"pin": "<string>", "totp": "<optional 6-digit>"}``.
  Presence mode (``cfg.pin`` empty): succeeds WITHOUT a PIN (documented) and
  still issues the session cookie. Gate mode: PIN compared constant-time via
  ``hmac.compare_digest``; wrong/missing → 401. TOTP is active only when
  ``cfg.totp_secret`` is set — then it is REQUIRED and verified (±1 step
  skew); wrong/missing → 401; when disabled the ``totp`` field is ignored.
  Fields are type-validated only in the mode where they apply; non-string →
  400 ``validation_error``.
- ``POST /auth/logout`` — clears the session cookie.
- ``GET /auth/status`` — ``{"authenticated", "pin_required",
  "totp_required"}`` booleans; never any secrets.

Session cookie: Flask-signed ``session`` — ``Secure``/``HttpOnly``/
``SameSite=Lax`` flags installed by ``create_app``.
"""

from __future__ import annotations

import hmac
import time
from typing import cast

from flask import Blueprint, Response, make_response, request, session

from app.auth import get_config, is_authenticated, verify_totp
from app.config import AppConfig
from app.errors import ApiError

__all__ = ["bp"]

bp = Blueprint("auth", __name__)


def _error(message: str, code: str, status: int) -> ApiError:
    return ApiError(message, code=code, status_code=status)


def _status_payload(cfg: AppConfig, authenticated: bool) -> dict[str, object]:
    return {
        "authenticated": authenticated,
        "pin_required": bool(cfg.pin),
        "totp_required": bool(cfg.totp_secret),
    }


@bp.post("/auth/login")
def login() -> dict[str, object]:
    """Validate PIN/TOTP and issue the signed session cookie."""
    cfg = get_config()
    raw: object = request.get_json(silent=True)
    if raw is None:
        data: dict[str, object] = {}
    elif isinstance(raw, dict):
        data = cast("dict[str, object]", raw)
    else:
        raise _error(
            "Request body must be a JSON object: {\"pin\"?: string, \"totp\"?: string}.",
            "validation_error",
            400,
        )

    pin = data.get("pin")
    totp = data.get("totp")

    if cfg.pin:
        if pin is not None and not isinstance(pin, str):
            raise _error("'pin' must be a string.", "validation_error", 400)
        provided = pin if isinstance(pin, str) else ""
        if not hmac.compare_digest(provided.encode("utf-8"), cfg.pin.encode("utf-8")):
            raise _error("Invalid PIN.", "unauthorized", 401)

    if cfg.totp_secret:
        if totp is not None and not isinstance(totp, str):
            raise _error("'totp' must be a string.", "validation_error", 400)
        if not isinstance(totp, str):
            raise _error("TOTP code required.", "unauthorized", 401)
        try:
            valid = verify_totp(cfg.totp_secret, totp)
        except ValueError:
            raise _error(
                "TOTP is enabled but ACADEMIC_API_TOTP_SECRET is not valid base32.",
                "unavailable",
                503,
            ) from None
        if not valid:
            raise _error("Invalid TOTP code.", "unauthorized", 401)

    session.clear()  # prevent session fixation: drop anything pre-login
    session["authenticated"] = True
    # Step-up timestamp for OS_REAUTH_MINUTES (design/10 §10.27). Set in every
    # mode; only consulted in gate mode when the flag is on.
    session["authenticated_at"] = time.time()
    return _status_payload(cfg, authenticated=True)


@bp.post("/auth/logout")
def logout() -> Response:
    """Clear the session cookie (name/flags fixed by design/05 §5.2)."""
    cfg = get_config()
    session.clear()
    response = make_response(_status_payload(cfg, authenticated=False))
    response.delete_cookie("session", secure=True, httponly=True, samesite="Lax")
    return response


@bp.get("/auth/status")
def status() -> dict[str, object]:
    """Session state + which factors are configured — never secrets."""
    return _status_payload(get_config(), authenticated=is_authenticated())
