"""Feature-flag / posture config endpoints (non-secret only).

Design: design/05 §5.3 — ``GET/PATCH /admin/config`` (feature flags,
read-only sensitive). design/06 §6.6 — feature flags:
``SIS_ENABLED``, ``SIS_AUTOMATION``.

- ``GET /admin/config`` — returns NON-SECRET runtime posture and feature
  flags. The session secret and PIN are NEVER included (they live only in
  env/mounted files; no plaintext secrets in the repo).
- ``PATCH /admin/config`` — rejected with 501: config is mutated via the
  environment, never via the API (avoids any secret/flag mutation surface).
"""

from __future__ import annotations

from typing import NoReturn, cast

from flask import Blueprint, current_app

from app.config import AppConfig
from app.errors import ApiError

__all__ = ["bp"]

bp = Blueprint("config_api", __name__)


@bp.get("/admin/config")
def get_config() -> dict[str, object]:
    """Non-secret feature flags and runtime posture — NEVER secrets."""
    cfg = cast(AppConfig, current_app.config["ACADEMIC_API"])
    return {
        "version": current_app.config["VERSION"],
        "bind": cfg.bind,
        "port": cfg.port,
        "debug": cfg.debug,
        "flags": cfg.public_flags,
        "warnings": list(current_app.extensions.get("academic_config_warnings") or []),
    }


@bp.patch("/admin/config")
def patch_config() -> NoReturn:
    """Writes are not supported: 501, structured error (never secrets)."""
    raise ApiError(
        "Config is read-only via the API; feature flags are changed through the environment (design/05 §5.3, design/06 §6.6).",
        code="not_implemented",
        status_code=501,
    )
