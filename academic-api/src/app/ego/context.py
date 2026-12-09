"""Read-only context snapshot for Ego Jinpachi (design/11 §11.6).

Everything here is defensive: a missing table, a disabled domain or a broken
sibling module contributes an empty section, never a 500. The snapshot is
bounded (14-day horizon, at most 12 rows per section) so prompts stay cheap and
the agent cannot enumerate the user's whole life in one message.

Privacy: only titles/metadata are read — never journal bodies, notes or medical
records (design/10 D8, design/11 §11.13).
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__all__ = ["build_context", "local_now", "render_context"]

GetDb = Callable[[str], sqlite3.Connection]

_HORIZON_DAYS = 14
_LIMIT = 12


def _tz_name() -> str:
    import os

    return os.environ.get("OS_EGO_TZ", "").strip() or "Europe/Prague"


def local_now(now: datetime | None = None) -> datetime:
    """Return ``now`` (UTC by default) in the user's configured timezone."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(_tz_name())
    except (ZoneInfoNotFoundError, ValueError):
        tz = timezone.utc
    return moment.astimezone(tz)


def _safe(fn: Callable[[], Any], default: Any) -> Any:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - context must never break a request/job
        return default


def _rows(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    try:
        return list(conn.execute(sql, params).fetchall())
    except sqlite3.Error:
        return []


def _one(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    rows = _rows(conn, sql, params)
    return rows[0][0] if rows else None


def _commitment(row: sqlite3.Row, day: date) -> dict[str, Any]:
    due = row["due_date"]
    days_overdue = 0
    if due:
        try:
            days_overdue = max((day - date.fromisoformat(str(due)[:10])).days, 0)
        except ValueError:
            days_overdue = 0
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "kind": str(row["kind"]) if row["kind"] else "task",
        "status": str(row["status"]) if row["status"] else "todo",
        "importance": int(row["importance"] or 0),
        "urgency": int(row["urgency"] or 0),
        "due_date": due,
        "scheduled_date": row["scheduled_date"],
        "scheduled_time": row["scheduled_time"],
        "estimate_minutes": row["estimate_minutes"],
        "days_overdue": days_overdue,
    }


def _commitments(conn: sqlite3.Connection, day: date) -> tuple[list[dict], list[dict]]:
    rows = _rows(
        conn,
        "SELECT * FROM commitments WHERE deleted_at IS NULL "
        "AND status NOT IN ('done', 'cancelled') "
        "ORDER BY (due_date IS NULL), due_date, (importance * urgency) DESC, id",
    )
    overdue: list[dict[str, Any]] = []
    today: list[dict[str, Any]] = []
    iso = day.isoformat()
    for row in rows:
        item = _commitment(row, day)
        if item["due_date"] and str(item["due_date"])[:10] < iso:
            overdue.append(item)
        elif item["scheduled_date"] == iso or item["due_date"] == iso:
            today.append(item)
    overdue.sort(key=lambda item: (-item["days_overdue"], -item["importance"] * item["urgency"]))
    return overdue[:_LIMIT], today[:_LIMIT]


def _habits(conn: sqlite3.Connection, day: date) -> list[dict[str, Any]]:
    rows = _rows(
        conn,
        "SELECT * FROM commitments WHERE deleted_at IS NULL AND kind = 'habit' "
        "AND status NOT IN ('done', 'cancelled') ORDER BY id LIMIT ?",
        (_LIMIT,),
    )
    result: list[dict[str, Any]] = []
    for row in rows:
        commitment_id = int(row["id"])
        logged_today = bool(
            _one(
                conn,
                "SELECT 1 FROM commitment_logs WHERE commitment_id = ? "
                "AND occurrence_date = ? AND status = 'done' LIMIT 1",
                (commitment_id, day.isoformat()),
            )
        )
        streak = 0
        for offset in range(0, 60):
            current = day - timedelta(days=offset)
            done = _one(
                conn,
                "SELECT 1 FROM commitment_logs WHERE commitment_id = ? "
                "AND occurrence_date = ? AND status = 'done' LIMIT 1",
                (commitment_id, current.isoformat()),
            )
            if done:
                streak += 1
            elif offset > 0:
                break
        result.append(
            {
                "id": commitment_id,
                "title": str(row["title"]),
                "target": int(row["habit_target_count"] or 1),
                "unit": row["habit_unit"],
                "logged_today": logged_today,
                "streak": streak,
            }
        )
    return result


def _goals(conn: sqlite3.Connection, day: date) -> list[dict[str, Any]]:
    horizon = (day + timedelta(days=30)).isoformat()
    rows = _rows(
        conn,
        "SELECT * FROM goals WHERE archived_at IS NULL AND status = 'active' "
        "AND target_date IS NOT NULL AND target_date <= ? "
        "ORDER BY target_date, id LIMIT ?",
        (horizon, _LIMIT),
    )
    result: list[dict[str, Any]] = []
    for row in rows:
        current = float(row["progress_current"] or 0)
        target = float(row["progress_target"] or 0)
        ratio = (current / target) if target > 0 else 0.0
        result.append(
            {
                "id": int(row["id"]),
                "title": str(row["title"]),
                "horizon": row["horizon"],
                "target_date": row["target_date"],
                "progress": round(min(max(ratio, 0.0), 1.0), 3),
                "progress_current": current,
                "progress_target": target,
            }
        )
    return result


def _study(get_db: GetDb, day: date) -> list[dict[str, Any]]:
    horizon = (day + timedelta(days=_HORIZON_DAYS)).isoformat()
    try:
        from app.study import service as study_service  # noqa: PLC0415

        items = study_service.study_items(get_db("grades"), day.isoformat(), horizon)
    except Exception:  # noqa: BLE001 - study is a best-effort cross-DB read
        return []
    result = []
    for item in items:
        if item.get("completed"):
            continue
        due = item.get("due_date")
        if not due or str(due)[:10] > horizon:
            continue
        result.append(
            {
                "id": str(item.get("id")),
                "title": str(item.get("title")),
                "due_date": due,
                "course": item.get("course_code") or item.get("course_name"),
                "ref_type": item.get("ref_type"),
            }
        )
        if len(result) >= _LIMIT:
            break
    return result


def _money(get_db: GetDb, day: date) -> dict[str, Any]:
    try:
        from app.money import service as money_service  # noqa: PLC0415

        budgets = money_service.budgets(get_db("finance"), month=day.strftime("%Y-%m"))
    except Exception:  # noqa: BLE001
        return {"budget_overruns": [], "budget_count": 0}
    overruns = [
        {
            "category": item.get("category") or item.get("name") or "uncategorized",
            "spent_minor": int(item.get("spent_minor") or 0),
            "budget_minor": int(item.get("amount_minor") or 0),
            "currency": item.get("currency") or "CZK",
        }
        for item in budgets
        if int(item.get("spent_minor") or 0) > int(item.get("amount_minor") or 0)
    ]
    return {"budget_overruns": overruns[:8], "budget_count": len(budgets)}


def _body(get_db: GetDb, day: date) -> dict[str, Any]:
    conn = get_db("life")
    week_ago = (day - timedelta(days=6)).isoformat()
    workouts = _one(
        conn,
        "SELECT COUNT(*) FROM workouts WHERE deleted_at IS NULL "
        "AND substr(COALESCE(started_at, created_at), 1, 10) BETWEEN ? AND ?",
        (week_ago, day.isoformat()),
    )
    last_measurement = _one(
        conn,
        "SELECT MAX(recorded_date) FROM measurements WHERE deleted_at IS NULL",
    )
    return {"workouts_7d": int(workouts or 0), "last_measurement": last_measurement}


def _events(conn: sqlite3.Connection, day: date) -> list[dict[str, Any]]:
    iso = day.isoformat()
    rows = _rows(
        conn,
        "SELECT title, start_at, start_date, location FROM events "
        "WHERE deleted_at IS NULL AND status != 'cancelled' "
        "AND (substr(COALESCE(start_at, ''), 1, 10) = ? OR start_date = ?) "
        "ORDER BY COALESCE(start_at, start_date) LIMIT ?",
        (iso, iso, _LIMIT),
    )
    return [
        {
            "title": str(row["title"]),
            "start": row["start_at"] or row["start_date"],
            "location": row["location"],
        }
        for row in rows
    ]


def build_context(get_db: GetDb, *, now: datetime | None = None) -> dict[str, Any]:
    """Return the bounded, JSON-serialisable snapshot described in design/11 §11.6."""
    moment = local_now(now)
    day = moment.date()

    life = _safe(lambda: get_db("life"), None)
    meta = _safe(lambda: get_db("meta"), None)

    overdue, today = ([], [])
    habits: list[dict[str, Any]] = []
    goals: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    inbox_count = 0
    if life is not None:
        overdue, today = _safe(lambda: _commitments(life, day), ([], []))
        habits = _safe(lambda: _habits(life, day), [])
        goals = _safe(lambda: _goals(life, day), [])
        events = _safe(lambda: _events(life, day), [])
        inbox_count = int(
            _safe(
                lambda: _one(
                    life,
                    "SELECT COUNT(*) FROM commitments WHERE status = 'inbox' "
                    "AND deleted_at IS NULL",
                ),
                0,
            )
            or 0
        )

    unread = 0
    if meta is not None:
        unread = int(
            _safe(
                lambda: _one(
                    meta,
                    "SELECT COUNT(*) FROM notifications WHERE read_at IS NULL",
                ),
                0,
            )
            or 0
        )

    return {
        "now": moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "local_date": day.isoformat(),
        "timezone": _tz_name(),
        "overdue": overdue,
        "today": today,
        "events": events,
        "habits": habits,
        "goals": goals,
        "study": _safe(lambda: _study(get_db, day), []),
        "money": _safe(lambda: _money(get_db, day), {"budget_overruns": [], "budget_count": 0}),
        "body": _safe(lambda: _body(get_db, day), {"workouts_7d": 0, "last_measurement": None}),
        "inbox_count": inbox_count,
        "notification_count": unread,
    }


def _line_items(items: list[dict[str, Any]], renderer: Callable[[dict[str, Any]], str]) -> str:
    if not items:
        return "  none"
    return "\n".join(f"  - {renderer(item)}" for item in items)


def render_context(context: dict[str, Any]) -> str:
    """Deterministic plain-text rendering of a snapshot (used in prompts)."""
    overdue = context.get("overdue") or []
    today = context.get("today") or []
    habits = context.get("habits") or []
    goals = context.get("goals") or []
    study = context.get("study") or []
    events = context.get("events") or []
    money = context.get("money") or {}
    body = context.get("body") or {}
    lines = [
        f"Current local date: {context.get('local_date')} ({context.get('timezone')})",
        f"Overdue commitments ({len(overdue)}):",
        _line_items(
            overdue,
            lambda item: (
                f'#{item["id"]} "{item["title"]}" — {item["days_overdue"]} day(s) overdue, '
                f'{item["kind"]}, importance {item["importance"]}/urgency {item["urgency"]}'
            ),
        ),
        f"Due or scheduled today ({len(today)}):",
        _line_items(
            today,
            lambda item: (
                f'#{item["id"]} "{item["title"]}"'
                + (f' at {item["scheduled_time"]}' if item.get("scheduled_time") else "")
                + f' ({item["kind"]})'
            ),
        ),
        f"Habits ({len(habits)}):",
        _line_items(
            habits,
            lambda item: (
                f'"{item["title"]}" target {item["target"]}'
                + (f' {item["unit"]}' if item.get("unit") else "")
                + f', {"logged" if item["logged_today"] else "NOT logged"} today, '
                f'streak {item["streak"]}'
            ),
        ),
        f"Goals due soon ({len(goals)}):",
        _line_items(
            goals,
            lambda item: (
                f'"{item["title"]}" target {item["target_date"]}, '
                f'{int(round(item["progress"] * 100))}% done'
            ),
        ),
        f"Study deadlines ({len(study)}):",
        _line_items(
            study,
            lambda item: (
                f'"{item["title"]}" due {item["due_date"]}'
                + (f' ({item["course"]})' if item.get("course") else "")
            ),
        ),
        f"Today's events ({len(events)}):",
        _line_items(events, lambda item: f'"{item["title"]}" at {item["start"]}'),
    ]
    overruns = money.get("budget_overruns") or []
    if overruns:
        lines.append("Budget overruns:")
        for item in overruns:
            lines.append(
                f'  - {item["category"]}: {item["spent_minor"] / 100:.2f} '
                f'of {item["budget_minor"] / 100:.2f} {item["currency"]}'
            )
    else:
        lines.append("Budget overruns: none")
    lines.append(
        f'Body: {body.get("workouts_7d", 0)} workout(s) in the last 7 days; '
        f'last measurement {body.get("last_measurement") or "none"}'
    )
    lines.append(f'Inbox: {context.get("inbox_count", 0)} unprocessed item(s)')
    lines.append(f'Unread notifications: {context.get("notification_count", 0)}')
    return "\n".join(lines)
