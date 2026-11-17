"""Mind HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``mind`` module
switch: disabling the module 404s every endpoint while leaving data intact.
Journal content stays in the filesystem vault (D1); the index only supplies
metadata.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, error_response
from app.mind import service
from app.modules import require_module

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

mind_bp = Blueprint("mind", __name__)


@mind_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "life") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _int_arg(name: str, default: int) -> int:
    value = request.args.get(name, type=int)
    return default if value is None else value


def _journal_dir() -> Path | None:
    cfg = current_app.config.get("ACADEMIC_API")
    return getattr(cfg, "journal_dir", None) if cfg is not None else None


def _deck_names() -> dict[int, str]:
    """Best-effort deck labels from cards.db — never modifies that schema."""
    try:
        rows = _db("cards").execute("SELECT id, name FROM decks").fetchall()
        return {int(row["id"]): str(row["name"]) for row in rows}
    except Exception:  # noqa: BLE001 - deck labels are enrichment, not storage
        return {}


# --- Journal ----------------------------------------------------------------


@mind_bp.get("/mind/journal")
def list_journal():
    require_module("mind")
    args = request.args
    return {"entries": service.journal_entries(
        _db(), from_=args.get("from"), to=args.get("to"),
        limit=_int_arg("limit", 200),
    )}


@mind_bp.get("/mind/journal/<day>")
def get_journal_day(day: str):
    require_module("mind")
    return service.journal_day(_db(), day, journal_dir=_journal_dir())


@mind_bp.post("/mind/journal/reindex")
def reindex_journal():
    require_module("mind")
    return service.reindex_journal(_db(), journal_dir=_journal_dir())


# --- Reading ----------------------------------------------------------------


@mind_bp.get("/mind/reading")
def list_reading():
    require_module("mind")
    args = request.args
    return {"items": service.reading_items(
        _db(), kind=args.get("kind"), status=args.get("status"),
        q=args.get("q"), limit=_int_arg("limit", 200),
    )}


@mind_bp.post("/mind/reading")
def create_reading():
    require_module("mind")
    return service.create_reading(_db(), _json()), 201


@mind_bp.patch("/mind/reading/<int:item_id>")
def update_reading(item_id: int):
    require_module("mind")
    return service.update_reading(_db(), item_id, _json())


@mind_bp.delete("/mind/reading/<int:item_id>")
def delete_reading(item_id: int):
    require_module("mind")
    service.delete_reading(_db(), item_id)
    return "", 204


# --- Learning ---------------------------------------------------------------


@mind_bp.get("/mind/learning")
def list_learning():
    require_module("mind")
    args = request.args
    return {"tracks": service.learning_tracks(
        _db(), domain=args.get("domain"), status=args.get("status"),
        deck_names=_deck_names(), limit=_int_arg("limit", 200),
    )}


@mind_bp.post("/mind/learning")
def create_learning():
    require_module("mind")
    return service.create_learning(_db(), _json(), deck_names=_deck_names()), 201


@mind_bp.patch("/mind/learning/<int:track_id>")
def update_learning(track_id: int):
    require_module("mind")
    return service.update_learning(_db(), track_id, _json(), deck_names=_deck_names())


@mind_bp.delete("/mind/learning/<int:track_id>")
def delete_learning(track_id: int):
    require_module("mind")
    service.delete_learning(_db(), track_id)
    return "", 204
