"""Module enable/disable gate for the Life OS (design/10 §D14, §10.14).

A disabled module must 404 its endpoints while its data remains untouched.
The authoritative state lives in ``meta.db.modules`` (seeded by migration
v5); reading it on every request means a PATCH takes effect immediately,
without a cache invalidation dance.

This module is deliberately tiny and dependency-light so every blueprint can
call :func:`require_module` at the top of a handler.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .errors import ApiError, NotFoundError

__all__ = ["is_module_enabled", "modules_state", "require_module"]

try:
    from .db import get_db as _get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    _get_db = None  # type: ignore[assignment]


def _meta_db() -> Any:
    if _get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return _get_db("meta")


def _module_row(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM modules WHERE name = ?", (name,)).fetchone()


def is_module_enabled(name: str) -> bool:
    """Return True when ``name`` is a known, enabled module.

    Unknown modules are treated as disabled: a typo in a route guard must
    hide the endpoint, not expose it. When the database layer is unavailable
    the gate fails open (module toggles are a UX feature, not auth).
    """
    if _get_db is None:
        return True
    row = _module_row(_meta_db(), name)
    return bool(row["enabled"]) if row is not None else False


def require_module(name: str) -> None:
    """Raise 404 when ``name`` is disabled (or unknown).

    Blueprints call this at the start of every handler so disabling a module
    hides its whole API surface while leaving its rows in place.
    """
    if not is_module_enabled(name):
        raise NotFoundError(f"module '{name}' is disabled")


def modules_state() -> list[dict[str, Any]]:
    """All modules in display order (used by ``GET /system/modules``)."""
    if _get_db is None:
        return []
    conn = _meta_db()
    rows = conn.execute("SELECT * FROM modules ORDER BY position, name").fetchall()
    return [
        {
            "name": row["name"],
            "enabled": bool(row["enabled"]),
            "experimental": bool(row["experimental"]),
            "position": int(row["position"]),
            "config": row["config_json"],
            "updated_at": row["updated_at"],
        }
        for row in rows
    ]
