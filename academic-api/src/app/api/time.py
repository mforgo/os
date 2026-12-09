"""Time HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``time`` module
switch: disabling the module 404s every endpoint while leaving data intact.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.errors import ApiError, error_response
from app.modules import require_module
from app.time import service

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

time_bp = Blueprint("time", __name__)


@time_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "life") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


# --- Calendars --------------------------------------------------------------


@time_bp.get("/time/calendars")
def list_calendars():
    require_module("time")
    return {"calendars": service.calendars(_db())}


@time_bp.post("/time/calendars")
def create_calendar():
    require_module("time")
    return service.create_calendar(_db(), _json()), 201


@time_bp.patch("/time/calendars/<int:calendar_id>")
def update_calendar(calendar_id: int):
    require_module("time")
    return service.update_calendar(_db(), calendar_id, _json())


@time_bp.delete("/time/calendars/<int:calendar_id>")
def delete_calendar(calendar_id: int):
    require_module("time")
    service.archive(_db(), "calendars", calendar_id)
    return "", 204


@time_bp.post("/time/calendars/<int:calendar_id>/sync")
def sync_calendar(calendar_id: int):
    require_module("time")
    return service.sync_calendar(_db(), calendar_id)


# --- Events -----------------------------------------------------------------


@time_bp.get("/time/events")
def list_events():
    require_module("time")
    args = request.args
    return {
        "events": service.events(
            _db(),
            from_=args.get("from"),
            to=args.get("to"),
            calendar_id=args.get("calendar", type=int),
            q=args.get("q"),
            limit=args.get("limit", default=500, type=int),
        )
    }


@time_bp.get("/time/events/<int:event_id>")
def get_event(event_id: int):
    require_module("time")
    return service.event(_db(), event_id)


@time_bp.post("/time/events")
def create_event():
    require_module("time")
    return service.create_event(_db(), _json()), 201


@time_bp.patch("/time/events/<int:event_id>")
def update_event(event_id: int):
    require_module("time")
    return service.update_event(_db(), event_id, _json())


@time_bp.delete("/time/events/<int:event_id>")
def delete_event(event_id: int):
    require_module("time")
    service.delete_event(_db(), event_id)
    return "", 204


@time_bp.get("/time/agenda")
def get_agenda():
    require_module("time")
    day = request.args.get("date")
    days = request.args.get("days", default=7, type=int)
    return service.agenda(_db(), day or "", days or 7)


@time_bp.get("/time/free-slots")
def get_free_slots():
    require_module("time")
    args = request.args
    from_ = args.get("from") or ""
    to = args.get("to") or from_
    return service.free_slots(
        _db(), from_, to, minutes=args.get("minutes", default=30, type=int) or 30
    )


@time_bp.get("/time/plan/suggest")
def get_plan_suggestion():
    require_module("time")
    return service.suggest_day(_db(), request.args.get("date") or "")


# --- Timer / entries --------------------------------------------------------


@time_bp.get("/time/entries")
def list_entries():
    require_module("time")
    args = request.args
    return {
        "entries": service.entries(
            _db(),
            from_=args.get("from"),
            to=args.get("to"),
            active_only=args.get("active") in {"1", "true", "True"},
            limit=args.get("limit", default=200, type=int),
        )
    }


@time_bp.post("/time/entries")
def create_entry():
    require_module("time")
    return service.create_entry(_db(), _json()), 201


@time_bp.post("/time/entries/start")
def start_timer():
    require_module("time")
    return service.start_timer(_db(), _json()), 201


@time_bp.patch("/time/entries/<int:entry_id>")
def update_entry(entry_id: int):
    require_module("time")
    return service.update_entry(_db(), entry_id, _json())


@time_bp.delete("/time/entries/<int:entry_id>")
def delete_entry(entry_id: int):
    require_module("time")
    service.delete_entry(_db(), entry_id)
    return "", 204


@time_bp.post("/time/entries/<int:entry_id>/stop")
def stop_timer(entry_id: int):
    require_module("time")
    return service.stop_timer(_db(), entry_id)


# --- Summary ----------------------------------------------------------------


@time_bp.get("/time/summary")
def get_summary():
    require_module("time")
    args = request.args
    from_ = args.get("from") or ""
    to = args.get("to") or from_
    reviews_conn = None
    try:
        reviews_conn = _db("cards")
    except Exception:  # noqa: BLE001 - derived study minutes are optional
        pass
    return service.summary(
        _db(), from_, to, group_by=args.get("group_by", "day"), reviews_conn=reviews_conn
    )
