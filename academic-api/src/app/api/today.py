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

    from app.time import service as time_service

    payload["events"] = _isolated(lambda: time_service.agenda(_db("life"), day, 1)["days"][0]["events"])

    def _journal_today() -> dict[str, Any]:
        row = _db("life").execute(
            "SELECT entry_date, frontmatter_json, word_count FROM journal_index "
            "WHERE entry_date = ? AND deleted_at IS NULL",
            (day,),
        ).fetchone()
        if row is None:
            return {"written": False, "date": day}
        import json

        front = json.loads(row["frontmatter_json"] or "{}")
        return {
            "written": True,
            "date": row["entry_date"],
            "word_count": row["word_count"],
            "mood": front.get("mood"),
            "energy": front.get("energy"),
            "wins": front.get("wins") or [],
            "gratitude": front.get("gratitude") or [],
        }

    payload["journal"] = _isolated(_journal_today)

    def _money_today() -> dict[str, Any]:
        from app.money import service as money_service

        month = day[:7]
        conn = _db("finance")
        overview = money_service.overview(conn, month)
        net = money_service.net_worth(conn)
        return {
            "month": month,
            "spent_minor": overview["expense_minor"],
            "budget_minor": sum(int(b["amount_minor"]) for b in overview["budgets"]),
            "net_worth_minor": net["total_minor"],
            "currency": net["currency"],
            "uncategorized": len(money_service.uncategorized(conn)),
        }

    payload["money"] = _isolated(_money_today)

    def _body_today() -> dict[str, Any]:
        from app.body import service as body_service

        view = body_service.summary(_db("life"), "day", day)
        measurements = view["measurements"]
        return {
            "date": day,
            "weight_kg": measurements.get("weight_kg", {}).get("latest"),
            "sleep_hours": measurements.get("sleep_hours", {}).get("latest"),
            "mood": measurements.get("mood", {}).get("latest"),
            "energy": measurements.get("energy", {}).get("latest"),
            "steps": measurements.get("steps", {}).get("latest"),
            "resting_hr": measurements.get("resting_hr", {}).get("latest"),
            "hrv": measurements.get("hrv", {}).get("latest"),
            "workouts": view["workouts"],
            "nutrition": view["nutrition"],
        }

    payload["body"] = _isolated(_body_today)

    def _life_alerts() -> dict[str, Any]:
        from app.life import service as life_service

        current = date.fromisoformat(day)
        connection = _db("life")
        return {
            "birthdays": life_service.birthdays(connection, days=14, today=current),
            "documents": life_service.expiring_documents(connection, days=14, today=current),
            "maintenance": life_service.maintenance_due(connection, days=14, today=current),
        }

    payload["life"] = _isolated(_life_alerts)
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

    def _journal_week() -> dict[str, Any]:
        import json

        rows = conn.execute(
            "SELECT entry_date, frontmatter_json FROM journal_index "
            "WHERE entry_date BETWEEN ? AND ? AND deleted_at IS NULL ORDER BY entry_date",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        wins, gratitude, highlight = [], [], []
        for row in rows:
            front = json.loads(row["frontmatter_json"] or "{}")
            for key, target in (("wins", wins), ("gratitude", gratitude), ("highlight", highlight)):
                value = front.get(key)
                if isinstance(value, list):
                    target.extend({"date": row["entry_date"], "text": str(item)} for item in value)
                elif value:
                    target.append({"date": row["entry_date"], "text": str(value)})
        return {"days_written": len(rows), "wins": wins, "gratitude": gratitude, "highlight": highlight}

    payload["journal_days"] = _isolated(_journal_week)

    def _reading_week() -> dict[str, Any]:
        from app.mind import service as mind_service

        items = mind_service.reading_items(conn)
        window = (start.isoformat(), end.isoformat())
        return {
            "finished": [
                {"id": item["id"], "title": item["title"], "rating": item["rating"]}
                for item in items
                if item["status"] == "finished"
                and item["finished_on"] and window[0] <= item["finished_on"] <= window[1]
            ],
            "in_progress": [
                {"id": item["id"], "title": item["title"], "progress_pct": item["progress_pct"]}
                for item in items if item["status"] == "reading"
            ],
            "planned": len([item for item in items if item["status"] == "planned"]),
        }

    payload["reading"] = _isolated(_reading_week)

    def _life_week() -> dict[str, Any]:
        from app.life import service as life_service

        return {
            "birthdays": life_service.birthdays(conn, days=14, today=start),
            "documents": life_service.expiring_documents(conn, days=14, today=start),
            "maintenance": life_service.maintenance_due(conn, days=14, today=start),
        }

    payload["life_alerts"] = _isolated(_life_week)

    def _sleep_mood() -> dict[str, Any]:
        rows = conn.execute(
            "SELECT kind, AVG(value_num) AS avg_value, COUNT(*) AS n FROM measurements "
            "WHERE recorded_date BETWEEN ? AND ? AND source = 'journal' "
            "AND kind IN ('mood', 'energy', 'sleep_hours', 'weight_kg') GROUP BY kind",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        return {row["kind"]: {"avg": row["avg_value"], "days": row["n"]} for row in rows}

    payload["sleep_mood"] = _isolated(_sleep_mood)
    # "what was done + satisfaction" — the two things explicitly requested.
    payload["satisfaction"] = {
        "status": "prompt",
        "prompt": "How satisfied are you with this week?",
        "journal_days": payload["journal_days"].get("days_written", 0)
        if isinstance(payload["journal_days"], dict) else 0,
    }

    def _spend_vs_budget() -> dict[str, Any]:
        from app.money import service as money_service

        conn = _db("finance")
        month = start.strftime("%Y-%m")
        view = money_service.overview(conn, month)
        return {
            "month": month,
            "income_minor": view["income_minor"],
            "expense_minor": view["expense_minor"],
            "by_category": view["by_category"],
            "budgets": view["budgets"],
        }

    payload["spend_vs_budget"] = _isolated(_spend_vs_budget)
    def _net_worth_delta() -> dict[str, Any]:
        from app.money import service as money_service

        return money_service.net_worth_delta(
            _db("finance"), start.isoformat(), end.isoformat()
        )

    payload["net_worth_delta"] = _isolated(_net_worth_delta)

    def _workouts_week() -> dict[str, Any]:
        from app.body import service as body_service

        return body_service.summary(conn, "week", start.isoformat())["workouts"]

    payload["workouts"] = _isolated(_workouts_week)
    return payload
