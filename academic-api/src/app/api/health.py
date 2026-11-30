"""Health (liveness) and readiness endpoints.

Design: design/05 §5.3 — ``GET /admin/health`` (liveness/readiness).

- ``GET /admin/health`` — liveness. Never touches dependencies.
- ``GET /admin/health/ready`` — readiness: data dir exists (design/06 §6.3,
  ``./data``) and DB integrity checks pass when the DB module is importable.
  DB/module unavailability is reported explicitly; readiness fails only on
  concrete failures (missing data dir, integrity error, scheduler failure).

SQLite expectations enforced by ``app.db.get_db()`` (design/01 §1.4,
design/06 §6.7): journal_mode=WAL, synchronous=NORMAL, busy_timeout=5000,
foreign_keys=ON. This module only consumes connections defensively.
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable, Sequence
from typing import Any, Protocol, cast

from flask import Blueprint, current_app

from app.config import AppConfig

__all__ = ["bp", "health_bp"]

bp = Blueprint("health", __name__)
# Alias kept for early callers importing `health_bp`.
health_bp = bp

DB_NAMES: tuple[str, ...] = ("cards", "grades", "jobs", "meta")


class _Cursor(Protocol):
    def fetchone(self) -> Sequence[object] | None: ...


class _Connection(Protocol):
    def execute(self, sql: str, *args: object, **kwargs: object) -> _Cursor: ...


def _get_db_callable() -> Callable[..., object] | None:
    """``app.db.get_db`` or None — defensive: db module is a workstream.

    Loaded via importlib so this module has no static import edge into
    ``app.db`` (whose future dependencies are not ours to assume) and no
    import cycle back into the ``app`` package root.
    """
    try:
        db_module = importlib.import_module("app.db")
    except ImportError:
        return None
    return cast(
        "Callable[..., object] | None", getattr(db_module, "get_db", None)
    )


def _db_status() -> dict[str, Any]:
    """Per-db integrity status: ok/error/unavailable."""
    get_db = _get_db_callable()
    if get_db is None:
        return {
            "status": "unavailable",
            "reason": "db_module_unavailable",
            "databases": {name: "unavailable" for name in DB_NAMES},
        }
    statuses: dict[str, str] = {}
    for name in DB_NAMES:
        try:
            raw_conn = get_db(name)
            conn = cast(_Connection, raw_conn)
            row = conn.execute("PRAGMA integrity_check").fetchone()
            statuses[name] = "ok" if row is not None and str(row[0]).lower() == "ok" else "error"
        except Exception:  # noqa: BLE001 — readiness must never raise
            statuses[name] = "error"
    if all(status == "ok" for status in statuses.values()):
        overall = "ok"
    elif any(status == "error" for status in statuses.values()):
        overall = "error"
    else:
        overall = "unavailable"
    return {"status": overall, "databases": statuses}


def _fsrs_status() -> dict[str, Any]:
    try:
        from app import fsrs
    except Exception as e:  # pragma: no cover - defensive
        return {"status": "unavailable", "error": type(e).__name__}
    return {
        "status": "ok",
        "using_rust_bindings": bool(getattr(fsrs, "USING_RUST_BINDINGS", False)),
        "binding_error": getattr(fsrs, "BINDING_IMPORT_ERROR", None),
    }


def _scheduler_status() -> dict[str, Any]:
    error = current_app.extensions.get("academic_scheduler_error")
    scheduler = current_app.extensions.get("academic_scheduler")
    running = bool(getattr(scheduler, "running", False)) if scheduler is not None else False
    if error:
        return {"status": "error", "message": str(error), "running": running}
    if scheduler is None:
        return {"status": "disabled_or_unavailable", "running": False}
    return {"status": "ok" if running else "stopped", "running": running}


def _auth_status(cfg: AppConfig) -> dict[str, Any]:
    mode = "presence" if not (cfg.pin or cfg.totp_secret) else "gate"
    ack = (cfg.auth_mode_ack or "").strip().lower()
    return {
        "mode": mode,
        "acknowledged": ack == "presence" if mode == "presence" else True,
        "session_secret_configured": bool(cfg.session_secret),
    }


def _config_status(cfg: AppConfig) -> dict[str, Any]:
    warnings = list(current_app.extensions.get("academic_config_warnings") or [])
    return {
        "warnings": warnings,
        "strict": (os.environ.get("ACADEMIC_API_STRICT_CONFIG") or "").strip().lower() in {"1", "true", "yes", "on"},
        "data_dir": str(cfg.data_dir),
    }


@bp.get("/admin/health")
def health() -> dict[str, Any]:
    """Liveness: process is up and serving JSON."""
    cfg = cast(AppConfig, current_app.config["ACADEMIC_API"])
    return {
        "status": "ok",
        "version": current_app.config["VERSION"],
        "auth": _auth_status(cfg),
        "scheduler": _scheduler_status(),
        "fsrs": _fsrs_status(),
        "config": _config_status(cfg),
    }


@bp.get("/admin/health/ready")
def ready() -> tuple[dict[str, object], int]:
    """Readiness: data dir present + DB/scheduler checks."""
    cfg = cast(AppConfig, current_app.config["ACADEMIC_API"])
    data_dir_ok = cfg.data_dir.exists()
    db_detail = _db_status()
    scheduler = _scheduler_status()
    db_status = str(db_detail["status"])
    db_ok = db_status in ("ok", "unavailable")
    scheduler_ok = scheduler["status"] != "error"
    is_ready = data_dir_ok and db_ok and scheduler_ok
    payload: dict[str, object] = {
        "ready": is_ready,
        "db": db_status,
        "db_detail": db_detail,
        "checks": {
            "data_dir": data_dir_ok,
            "db": db_status,
            "scheduler": scheduler["status"],
        },
        "scheduler": scheduler,
        "fsrs": _fsrs_status(),
        "auth": _auth_status(cfg),
        "config": _config_status(cfg),
    }
    return payload, (200 if is_ready else 503)
