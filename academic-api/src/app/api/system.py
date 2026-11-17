"""System HTTP endpoints (design/10 §10.14): modules, vocabularies, sources,
notifications, search and vault status. These power the System nav group and
the platform-level acceptance criteria (module toggle 404, diacritic search,
email notification delivery, journal path guard).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, ValidationProblem, error_response
from app.integrations.sources import SOURCE_INFO, SourceContext, run_source
from app.modules import modules_state
from app.notifications import (
    dispatch_pending,
    list_notifications,
    mark_read,
)
from app.search import search

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

system_bp = Blueprint("system", __name__)


@system_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "meta") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


# --- Modules ----------------------------------------------------------------


@system_bp.get("/system/modules")
def get_modules():
    return {"modules": modules_state()}


@system_bp.patch("/system/modules/<name>")
def patch_module(name: str):
    data = _json()
    if "enabled" not in data and "experimental" not in data and "position" not in data:
        raise ValidationProblem("enabled, experimental or position is required")
    conn = _db()
    row = conn.execute("SELECT * FROM modules WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise NotFoundError(f"module '{name}' not found")
    updates: dict[str, Any] = {}
    for key in ("enabled", "experimental"):
        if key in data:
            if not isinstance(data[key], bool):
                raise ValidationProblem(f"{key} must be a boolean")
            updates[key] = int(data[key])
    if "position" in data:
        value = data["position"]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationProblem("position must be an integer")
        updates["position"] = value
    assignments = ", ".join(f"{key} = ?" for key in updates)
    with conn:
        conn.execute(
            f"UPDATE modules SET {assignments}, updated_at = "
            "strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE name = ?",
            (*updates.values(), name),
        )
    return modules_state()[next(i for i, m in enumerate(modules_state()) if m["name"] == name)]


# --- Vocabularies -----------------------------------------------------------


@system_bp.get("/system/vocabularies")
def get_vocabularies():
    namespace = request.args.get("namespace")
    sql = "SELECT * FROM vocabularies"
    args: list[Any] = []
    if namespace:
        sql += " WHERE namespace = ?"
        args.append(namespace)
    sql += " ORDER BY namespace, position, id"
    rows = _db().execute(sql, args).fetchall()
    return {
        "vocabularies": [
            {
                "id": r["id"], "namespace": r["namespace"], "value": r["value"],
                "label": r["label"], "position": r["position"], "active": bool(r["active"]),
            }
            for r in rows
        ]
    }


@system_bp.patch("/system/vocabularies/<int:vocab_id>")
def patch_vocabulary(vocab_id: int):
    conn = _db()
    if conn.execute("SELECT 1 FROM vocabularies WHERE id = ?", (vocab_id,)).fetchone() is None:
        raise NotFoundError(f"vocabulary {vocab_id} not found")
    data = _json()
    updates: dict[str, Any] = {}
    for key in ("label", "value"):
        if key in data:
            if not isinstance(data[key], str) or not data[key]:
                raise ValidationProblem(f"{key} must be a non-empty string")
            updates[key] = data[key]
    if "active" in data:
        if not isinstance(data["active"], bool):
            raise ValidationProblem("active must be a boolean")
        updates["active"] = int(data["active"])
    if "position" in data:
        if isinstance(data["position"], bool) or not isinstance(data["position"], int):
            raise ValidationProblem("position must be an integer")
        updates["position"] = data["position"]
    if updates:
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with conn:
            conn.execute(
                f"UPDATE vocabularies SET {assignments} WHERE id = ?",
                (*updates.values(), vocab_id),
            )
    row = conn.execute("SELECT * FROM vocabularies WHERE id = ?", (vocab_id,)).fetchone()
    return {
        "id": row["id"], "namespace": row["namespace"], "value": row["value"],
        "label": row["label"], "position": row["position"], "active": bool(row["active"]),
    }


# --- Sources ----------------------------------------------------------------


def _source_view(row: Any) -> dict[str, Any]:
    info = SOURCE_INFO.get(str(row["kind"]), {})
    return {
        "id": row["id"],
        "kind": row["kind"],
        "name": row["name"],
        "enabled": bool(row["enabled"]),
        "status": row["status"],
        "last_sync_at": row["last_sync_at"],
        "last_error": row["last_error"],
        "description": info.get("description", ""),
        "config_hint": info.get("config_hint", ""),
        "manual_fallback": info.get("manual_fallback", ""),
    }


@system_bp.get("/system/sources")
def get_sources():
    rows = _db().execute("SELECT * FROM sources ORDER BY name").fetchall()
    return {"sources": [_source_view(row) for row in rows]}


@system_bp.patch("/system/sources/<int:source_id>")
def patch_source(source_id: int):
    """Kill switch: disabling a source blocks its manual sync immediately."""
    data = _json()
    if "enabled" not in data or not isinstance(data["enabled"], bool):
        raise ValidationProblem("enabled (boolean) is required")
    conn = _db()
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"source {source_id} not found")
    enabled = data["enabled"]
    status = "disabled" if not enabled else ("idle" if row["status"] == "disabled" else row["status"])
    from app.notifications import utc_now

    with conn:
        conn.execute(
            "UPDATE sources SET enabled = ?, status = ?, last_error = NULL, updated_at = ? "
            "WHERE id = ?",
            (int(enabled), status, utc_now(), source_id),
        )
    updated = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    return _source_view(updated)


@system_bp.post("/system/sources/<int:source_id>/sync")
def sync_source(source_id: int):
    """Run the adapter for one source and record honest health state.

    A failure marks ``status='error'`` with ``last_error``; Today blocks are
    already loaded in isolation, so one broken source never breaks the page.
    """
    conn = _db()
    row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"source {source_id} not found")
    if not row["enabled"]:
        raise ApiError(
            f"source '{row['name']}' is disabled", code="source_disabled", status_code=409
        )
    from app.notifications import utc_now

    cfg = current_app.config.get("ACADEMIC_API")
    if get_db is None:  # pragma: no cover - defensive
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    result = run_source(
        str(row["kind"]),
        SourceContext(
            get_db=get_db,
            config=cfg,
            logger=lambda message: current_app.logger.warning(message),
        ),
    )
    now = utc_now()
    with conn:
        conn.execute(
            "UPDATE sources SET last_sync_at = ?, status = ?, last_error = ?, updated_at = ? "
            "WHERE id = ?",
            (now, result.status, result.message if result.status == "error" else None,
             now, source_id),
        )
    return {
        "id": row["id"],
        "name": row["name"],
        "status": result.status,
        "last_sync_at": now,
        "message": result.message,
        "counters": result.counters,
    }


# --- Notifications ----------------------------------------------------------


@system_bp.get("/system/notifications")
def get_notifications():
    return {
        "notifications": list_notifications(
            _db(), include_read=request.args.get("include_read", "1") != "0"
        )
    }


@system_bp.post("/system/notifications/<int:notification_id>/read")
def read_notification(notification_id: int):
    return mark_read(_db(), notification_id)


@system_bp.post("/system/notifications/dispatch")
def dispatch_notifications():
    """Deliver pending email notices (manual trigger + jobs use the same fn)."""
    return dispatch_pending(_db(), current_app._get_current_object())


# --- Search -----------------------------------------------------------------


@system_bp.get("/system/search")
def search_endpoint():
    return search(_db(), request.args.get("q", ""), request.args.get("limit", default=50, type=int))


# --- Vault status -----------------------------------------------------------


@system_bp.get("/system/vault/status")
def vault_status():
    """Report the journal paths and whether the write guard is configured.

    Only metadata (paths, counts, flags) is returned — never journal content
    (design/10 §10.16, privacy posture).
    """
    cfg = current_app.config.get("ACADEMIC_API")
    journal_dir: Path | None = getattr(cfg, "journal_dir", None)
    write_dir: Path | None = getattr(cfg, "journal_write_dir", None)
    result: dict[str, Any] = {
        "journal_dir": str(journal_dir) if journal_dir else None,
        "write_dir": str(write_dir) if write_dir else None,
        "readable": bool(journal_dir and journal_dir.is_dir()),
        "writable_configured": bool(write_dir),
        "write_guard": "only OS_JOURNAL_WRITE_DIR may be written",
        "entry_count": 0,
    }
    if journal_dir and journal_dir.is_dir():
        result["entry_count"] = sum(1 for _ in journal_dir.rglob("*.md"))
    # Phase B: index metadata (counts, last run, pending changes) — never content.
    try:
        from app.journal.indexer import journal_status

        result["index"] = journal_status(_db("life"), journal_dir, write_dir)
    except Exception as exc:  # noqa: BLE001 - vault metadata is best-effort
        result["index"] = {"error": str(exc)}
    return result
