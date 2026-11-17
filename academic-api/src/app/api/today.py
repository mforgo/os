"""Today and weekly-review HTTP endpoints (design/10 §10.15).

Each module block is loaded independently: a broken source contributes
``{"error": ...}`` for its own key instead of turning the whole response into
a 500. Study items are unioned from grades.db at read time (never copied).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from flask import Blueprint, current_app, request

from app.errors import error_response
from app.plan import service as plan_service
from app.study import service as study_service

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

today_bp = Blueprint("today", __name__)


@today_bp.errorhandler(Exception)
def _handle_unexpected(exc: Exception):  # pragma: no cover - defensive
    from app.errors import ApiError

    if isinstance(exc, ApiError):
        return error_response(exc)
    current_app.logger.exception("Today aggregation failed")
    return {"error": {"code": "internal_error", "message": "Internal server error"}}, 500


def _db(name: str) -> Any:
    if get_db is None:
        raise RuntimeError("database unavailable")
    return get_db(name)


def _isolated(loader: Callable[[], Any]) -> Any:
    """Run one module loader, converting its failure into an error block."""
    try:
        return loader()
    except Exception as exc:  # noqa: BLE001 - per-module isolation is the point
        current_app.logger.warning("Today module failed: %s", exc)
        return {"error": str(exc) or exc.__class__.__name__}


def _today_date() -> str:
    raw = request.args.get("date")
    if raw:
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    return datetime.now(timezone.utc).date().isoformat()


def _deadlines(conn: Any, day: str) -> list[dict[str, Any]]:
    """Plan + study deadlines inside the next 14 days (union, no copies)."""
    horizon = (date.fromisoformat(day) + timedelta(days=14)).isoformat()
    result: list[dict[str, Any]] = []
    rows = conn.execute(
        "SELECT id, title, due_date, kind FROM commitments "
        "WHERE deleted_at IS NULL AND status NOT IN ('done', 'cancelled') "
        "AND due_date BETWEEN ? AND ? ORDER BY due_date",
        (day, horizon),
    ).fetchall()
    result.extend(
        {"source": "plan", "id": r["id"], "title": r["title"], "due_date": r["due_date"],
         "kind": r["kind"]}
        for r in rows
    )
    for item in study_service.study_items(_db("grades"), day, horizon):
        result.append(
            {"source": "study", "id": item["id"], "title": item["title"],
             "due_date": item["due_date"], "kind": "assignment"}
        )
    result.sort(key=lambda item: (item["due_date"] or "", str(item["id"])))
    return result


@today_bp.get("/today")
def get_today():
    day = _today_date()
    payload: dict[str, Any] = {"date": day}

    payload["plan"] = _isolated(lambda: plan_service.view_today(_db("life"), day))
    payload["overdue"] = payload["plan"].get("overdue", []) if isinstance(payload["plan"], dict) else []
    payload["today"] = payload["plan"].get("today", []) if isinstance(payload["plan"], dict) else []
    payload["habits"] = _isolated(lambda: plan_service.habits_adherence(_db("life")))
    payload["deadlines"] = _isolated(lambda: _deadlines(_db("life"), day))
    payload["inbox_count"] = _isolated(
        lambda: _db("life").execute(
            "SELECT COUNT(*) AS n FROM commitments WHERE status = 'inbox' AND deleted_at IS NULL"
        ).fetchone()["n"]
    )
    payload["study"] = _isolated(
        lambda: {
            "items": [
                item for item in study_service.study_items(_db("grades"))
                if not item["completed"]
            ]
        }
    )
    from app.notifications import list_notifications

    payload["notifications"] = _isolated(lambda: list_notifications(_db("meta"), limit=10))

    # Phases B–F: blocks are present but explicitly pending, so the UI can
    # render a stable Today layout without faking data.
    pending = {"status": "pending", "note": "ships in a later phase"}
    payload["events"] = dict(pending)
    payload["body"] = dict(pending)
    payload["money"] = dict(pending)
    payload["journal"] = dict(pending)
    return payload


@today_bp.get("/review/weekly")
def weekly_review():
    raw_week = request.args.get("week")
    today = date.fromisoformat(_today_date())
    start = today - timedelta(days=today.weekday())
    if raw_week:
        try:
            start = date.fromisoformat(raw_week)
        except ValueError:
            pass
    end = start + timedelta(days=6)

    payload: dict[str, Any] = {
        "week_start": start.isoformat(),
        "week_end": end.isoformat(),
    }
    conn = _db("life")
    payload["goals"] = _isolated(lambda: plan_service.goals(conn))
    payload["projects"] = _isolated(lambda: plan_service.projects(conn))
    payload["habit_adherence"] = _isolated(
        lambda: plan_service.habits_adherence(conn, start.isoformat(), end.isoformat())
    )
    payload["what_got_done"] = _isolated(
        lambda: [
            {"id": r["id"], "title": r["title"], "kind": r["kind"], "completed_at": r["completed_at"]}
            for r in conn.execute(
                "SELECT id, title, kind, completed_at FROM commitments "
                "WHERE status = 'done' AND completed_at IS NOT NULL "
                "AND substr(completed_at, 1, 10) BETWEEN ? AND ? ORDER BY completed_at",
                (start.isoformat(), end.isoformat()),
            ).fetchall()
        ]
    )
    payload["stale_projects"] = _isolated(
        lambda: [
            {"id": r["id"], "title": r["title"]}
            for r in conn.execute(
                "SELECT id, title FROM projects "
                "WHERE archived_at IS NULL AND status = 'active' "
                "AND (updated_at IS NULL OR substr(updated_at, 1, 10) < ?)",
                ((today - timedelta(days=21)).isoformat(),),
            ).fetchall()
        ]
    )
    payload["study"] = _isolated(lambda: {"items": study_service.study_items(_db("grades"))})
    # "what was done + satisfaction" — the two things explicitly requested;
    # satisfaction is currently a prompt for the journal, not stored here.
    payload["satisfaction"] = {"status": "prompt", "prompt": "How satisfied are you with this week?"}

    pending = {"status": "pending", "note": "ships in a later phase"}
    for key in ("spend_vs_budget", "net_worth_delta", "sleep_mood", "workouts", "journal_days"):
        payload[key] = dict(pending)
    return payload
