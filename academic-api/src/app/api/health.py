"""Health (liveness) and readiness endpoints.

Design: design/05 §5.3 — ``GET /admin/health`` (liveness/readiness).

- ``GET /admin/health`` — liveness. Never touches dependencies.
- ``GET /admin/health/ready`` — readiness: data dir exists (design/06 §6.3,
  ``./data``) and, when the ``app.db`` module is importable, runs
  ``PRAGMA integrity_check`` on the connection from ``app.db.get_db()``
  (meta.db, design/01 §1.4). Degrades gracefully to ``"db": "unavailable"``
  with ``ready: true`` while the db module (parallel workstream) is absent.

SQLite expectations enforced by ``app.db.get_db()`` (design/01 §1.4,
design/06 §6.7): journal_mode=WAL, synchronous=NORMAL, busy_timeout=5000,
foreign_keys=ON. This module only consumes the connection defensively — it
never configures pragmas itself.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Sequence
from typing import Protocol, cast

from flask import Blueprint, current_app

from app.config import AppConfig

__all__ = ["bp", "health_bp"]

bp = Blueprint("health", __name__)
# Alias kept for early callers importing `health_bp`.
health_bp = bp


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


def _db_status() -> str:
    """``"ok" | "error" | "unavailable"`` for the DB readiness check."""
    get_db = _get_db_callable()
    if get_db is None:
        return "unavailable"
    try:
        try:
            raw_conn = get_db()
        except TypeError:
            # Tolerate a required db-name argument (e.g. get_db("meta")).
            raw_conn = get_db("meta")
        conn = cast(_Connection, raw_conn)
        row = conn.execute("PRAGMA integrity_check").fetchone()
    except Exception:  # noqa: BLE001 — readiness must never raise
        return "error"
    if row is None or str(row[0]).lower() != "ok":
        return "error"
    return "ok"


@bp.get("/admin/health")
def health() -> dict[str, str]:
    """Liveness: process is up and serving JSON."""
    return {"status": "ok", "version": current_app.config["VERSION"]}


@bp.get("/admin/health/ready")
def ready() -> tuple[dict[str, object], int]:
    """Readiness: data dir present + DB integrity (see module docstring)."""
    cfg = cast(AppConfig, current_app.config["ACADEMIC_API"])
    data_dir_ok = cfg.data_dir.exists()
    db_status = _db_status()
    # "unavailable" degrades gracefully (db module not landed yet);
    # "error" fails readiness — the module exists but the DB is unhealthy.
    is_ready = data_dir_ok and db_status in ("ok", "unavailable")
    payload: dict[str, object] = {
        "ready": is_ready,
        "db": db_status,
        "checks": {"data_dir": data_dir_ok},
    }
    return payload, (200 if is_ready else 503)
