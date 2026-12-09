"""Plan domain logic (design/10 §10.7).

Everything here takes an open ``life.db`` connection and never touches Flask,
so it is unit-testable with a bare connection. The HTTP layer lives in
:mod:`app.api.plan`.

Notable rules:
- ``area_id`` is required (defaults to the seeded Inbox area, id 1) because
  the Area is the task's meaning — there is no separate ``why`` field (O2).
- Priority is importance × urgency, both 1–4; the Eisenhower quadrant is
  derived, never stored (O3).
- Recurring commitments are not materialized: occurrences come from RRULE and
  ``commitment_logs`` records exceptions (design/10 §10.7).
- Dependency cycles are rejected before insert (400).
- Study items are NOT rows here: they are unioned from grades.db at read time
  by :mod:`app.study.service` and completed by delegation (D12/O5).
"""

from __future__ import annotations

import base64
import json
import math
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.errors import ConflictError, NotFoundError, ValidationProblem

try:
    from dateutil.rrule import rrulestr as _rrulestr
except ImportError:  # pragma: no cover - declared dep; keeps import safe
    _rrulestr = None  # type: ignore[assignment]

__all__ = [
    "COMMITMENT_KINDS",
    "COMMITMENT_STATUSES",
    "DEFAULT_AREA_ID",
    "add_dependency",
    "archive",
    "areas",
    "commitments",
    "complete",
    "create_area",
    "create_commitment",
    "create_goal",
    "create_project",
    "delete_commitment",
    "dependencies",
    "goals",
    "habits_adherence",
    "inbox",
    "log_occurrence",
    "projects",
    "remove_dependency",
    "reopen",
    "reschedule",
    "set_tags",
    "tags",
    "triage",
    "update_area",
    "update_commitment",
    "update_goal",
    "update_project",
    "view_board",
    "view_calendar",
    "view_today",
]

#: Stable enums (extensible vocabularies live in meta.db — D11).
COMMITMENT_KINDS: frozenset[str] = frozenset(
    {"task", "habit", "deadline", "chore", "renewal", "errand"}
)
COMMITMENT_STATUSES: frozenset[str] = frozenset(
    {"inbox", "todo", "doing", "waiting", "done", "cancelled"}
)
LOG_STATUSES: frozenset[str] = frozenset({"done", "skipped", "partial"})
GOAL_STATUSES: frozenset[str] = frozenset({"active", "on_hold", "done", "dropped"})
PROJECT_STATUSES: frozenset[str] = frozenset({"idea", "active", "paused", "done", "dropped"})
DEPENDENCY_KINDS: frozenset[str] = frozenset({"blocks", "related"})
DEFAULT_AREA_ID = 1  # seeded "Inbox" area (life_schema migration v2)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


# ---------------------------------------------------------------------------
# Value helpers
# ---------------------------------------------------------------------------


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationProblem("JSON body must be an object")
    return dict(value)


def _req_str(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationProblem(f"{field} is required and must be a non-empty string")
    return value.strip()


def _opt_str(value: object, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ValidationProblem(f"{field} must be a string or null")


def _text(value: object, field: str, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value
    raise ValidationProblem(f"{field} must be a string")


def _int_range(
    value: object, field: str, lo: int, hi: int, default: int
) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationProblem(f"{field} must be an integer between {lo} and {hi}")
    if not lo <= value <= hi:
        raise ValidationProblem(f"{field} must be between {lo} and {hi}")
    return value


def _opt_int(value: object, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationProblem(f"{field} must be an integer or null")
    return value


def _date(value: object, field: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ValidationProblem(f"{field} must be an ISO date (YYYY-MM-DD)")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValidationProblem(f"{field} is not a valid date") from None
    return value


def _datetime(value: object, field: str) -> str | None:
    text = _opt_str(value, field)
    if text is None:
        return None
    try:
        datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationProblem(f"{field} must be an ISO-8601 timestamp") from None
    return text


def _json_load(text: object, default: Any) -> Any:
    if not isinstance(text, str) or not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _enum(value: object, field: str, allowed: frozenset[str], default: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or value not in allowed:
        raise ValidationProblem(
            f"{field} must be one of: {', '.join(sorted(allowed))}"
        )
    return value


def _require_row(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    if table not in ("areas", "goals", "projects", "commitments"):
        raise ValueError(f"unexpected table {table}")
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND deleted_at IS NULL", (row_id,)).fetchone() if table == "commitments" else conn.execute(
        f"SELECT * FROM {table} WHERE id = ?", (row_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"{table[:-1]} {row_id} not found")
    return row


# ---------------------------------------------------------------------------
# Serializers (derived fields computed, never stored)
# ---------------------------------------------------------------------------


def _area_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "kind": row["kind"],
        "color": row["color"],
        "position": row["position"],
        "meta": _json_load(row["meta_json"], {}),
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _goal_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "area_id": row["area_id"],
        "title": row["title"],
        "description": row["description"],
        "horizon": row["horizon"],
        "target_date": row["target_date"],
        "status": row["status"],
        "progress_mode": row["progress_mode"],
        "progress_current": row["progress_current"],
        "progress_target": row["progress_target"],
        "meta": _json_load(row["meta_json"], {}),
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _project_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "area_id": row["area_id"],
        "goal_id": row["goal_id"],
        "title": row["title"],
        "description": row["description"],
        "status": row["status"],
        "start_date": row["start_date"],
        "target_date": row["target_date"],
        "meta": _json_load(row["meta_json"], {}),
        "archived_at": row["archived_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def quadrant(importance: int, urgency: int) -> str:
    """Eisenhower quadrant from the two 1–4 scales (O3)."""
    high_i = importance >= 3
    high_u = urgency >= 3
    if high_i and high_u:
        return "do"
    if high_i:
        return "schedule"
    if high_u:
        return "delegate"
    return "eliminate"


def _commitment_dict(row: sqlite3.Row) -> dict[str, Any]:
    importance = int(row["importance"])
    urgency = int(row["urgency"])
    due = row["due_date"]
    overdue = bool(
        due and row["status"] not in ("done", "cancelled")
        and due < datetime.now(timezone.utc).date().isoformat()
    )
    return {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "notes": row["notes"],
        "area_id": row["area_id"],
        "goal_id": row["goal_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "importance": importance,
        "urgency": urgency,
        "priority_score": importance * urgency,
        "quadrant": quadrant(importance, urgency),
        "due_at": row["due_at"],
        "due_date": due,
        "scheduled_date": row["scheduled_date"],
        "scheduled_time": row["scheduled_time"],
        "estimate_minutes": row["estimate_minutes"],
        "recurrence_rrule": row["recurrence_rrule"],
        "recurrence_tz": row["recurrence_tz"],
        "recurrence_until": row["recurrence_until"],
        "habit_target_count": row["habit_target_count"],
        "habit_unit": row["habit_unit"],
        "parent_id": row["parent_id"],
        "completed_at": row["completed_at"],
        "is_recurring": bool(row["recurrence_rrule"]),
        "overdue": overdue,
        "meta": _json_load(row["meta_json"], {}),
        "source": row["source"],
        "external_id": row["external_id"],
        "deleted_at": row["deleted_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _tag_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "name": row["name"], "color": row["color"]}


# ---------------------------------------------------------------------------
# Areas / goals / projects
# ---------------------------------------------------------------------------


def areas(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        _area_dict(r)
        for r in conn.execute(
            "SELECT * FROM areas WHERE archived_at IS NULL ORDER BY position, id"
        ).fetchall()
    ]


def create_area(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    name = _req_str(data.get("name"), "name")
    base_slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "area"
    slug = _opt_str(data.get("slug"), "slug") or base_slug
    kind = _text(data.get("kind"), "kind", "other")
    color = _opt_str(data.get("color"), "color")
    position = _opt_int(data.get("position"), "position") or 0
    meta = _json_dump(_require_dict(data.get("meta") or {}))
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO areas (name, slug, kind, color, position, meta_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (name, slug, kind, color, position, meta),
            )
    except sqlite3.IntegrityError:
        raise ConflictError(f"area slug '{slug}' already exists") from None
    return _area_dict(_require_row(conn, "areas", int(cur.lastrowid)))


def update_area(conn: sqlite3.Connection, area_id: int, payload: object) -> dict[str, Any]:
    _require_row(conn, "areas", area_id)
    data = _require_dict(payload)
    updates: dict[str, Any] = {}
    if "name" in data:
        updates["name"] = _req_str(data["name"], "name")
    if "kind" in data:
        updates["kind"] = _text(data["kind"], "kind", "other")
    if "color" in data:
        updates["color"] = _opt_str(data["color"], "color")
    if "position" in data:
        updates["position"] = _opt_int(data["position"], "position") or 0
    if "meta" in data:
        updates["meta_json"] = _json_dump(_require_dict(data["meta"] or {}))
    if updates:
        _apply_update(conn, "areas", area_id, updates)
    return _area_dict(_require_row(conn, "areas", area_id))


def goals(conn: sqlite3.Connection, area_id: int | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM goals WHERE archived_at IS NULL"
    args: list[Any] = []
    if area_id is not None:
        sql += " AND area_id = ?"
        args.append(area_id)
    sql += " ORDER BY id"
    return [_goal_dict(r) for r in conn.execute(sql, args).fetchall()]


def create_goal(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    title = _req_str(data.get("title"), "title")
    area_id = _opt_int(data.get("area_id"), "area_id") or DEFAULT_AREA_ID
    _require_row(conn, "areas", area_id)
    fields = {
        "area_id": area_id,
        "title": title,
        "description": _text(data.get("description"), "description"),
        "horizon": _opt_str(data.get("horizon"), "horizon"),
        "target_date": _date(data.get("target_date"), "target_date"),
        "status": _enum(data.get("status"), "status", GOAL_STATUSES, "active"),
        "progress_mode": _text(data.get("progress_mode"), "progress_mode", "manual"),
        "progress_current": data.get("progress_current"),
        "progress_target": data.get("progress_target"),
        "meta_json": _json_dump(_require_dict(data.get("meta") or {})),
    }
    with conn:
        cur = conn.execute(
            "INSERT INTO goals "
            "(area_id, title, description, horizon, target_date, status, progress_mode, "
            "progress_current, progress_target, meta_json) "
            "VALUES (:area_id, :title, :description, :horizon, :target_date, :status, "
            ":progress_mode, :progress_current, :progress_target, :meta_json)",
            fields,
        )
    return _goal_dict(_require_row(conn, "goals", int(cur.lastrowid)))


def projects(
    conn: sqlite3.Connection,
    area_id: int | None = None,
    goal_id: int | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM projects WHERE archived_at IS NULL"
    args: list[Any] = []
    if area_id is not None:
        sql += " AND area_id = ?"
        args.append(area_id)
    if goal_id is not None:
        sql += " AND goal_id = ?"
        args.append(goal_id)
    sql += " ORDER BY id"
    return [_project_dict(r) for r in conn.execute(sql, args).fetchall()]


def create_project(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    title = _req_str(data.get("title"), "title")
    area_id = _opt_int(data.get("area_id"), "area_id") or DEFAULT_AREA_ID
    _require_row(conn, "areas", area_id)
    goal_id = _opt_int(data.get("goal_id"), "goal_id")
    if goal_id is not None:
        _require_row(conn, "goals", goal_id)
    fields = {
        "area_id": area_id,
        "goal_id": goal_id,
        "title": title,
        "description": _text(data.get("description"), "description"),
        "status": _enum(data.get("status"), "status", PROJECT_STATUSES, "idea"),
        "start_date": _date(data.get("start_date"), "start_date"),
        "target_date": _date(data.get("target_date"), "target_date"),
        "meta_json": _json_dump(_require_dict(data.get("meta") or {})),
    }
    with conn:
        cur = conn.execute(
            "INSERT INTO projects "
            "(area_id, goal_id, title, description, status, start_date, target_date, meta_json) "
            "VALUES (:area_id, :goal_id, :title, :description, :status, :start_date, "
            ":target_date, :meta_json)",
            fields,
        )
    return _project_dict(_require_row(conn, "projects", int(cur.lastrowid)))


def _apply_update(
    conn: sqlite3.Connection, table: str, row_id: int, updates: dict[str, Any]
) -> None:
    """Apply a validated ``{column: value}`` update with a fresh updated_at."""
    if table not in ("areas", "goals", "projects", "commitments"):
        raise ValueError(f"unexpected table {table}")
    assignments = ", ".join(f"{col} = ?" for col in updates)
    values = [*updates.values(), row_id]
    with conn:
        conn.execute(
            f"UPDATE {table} SET {assignments}, updated_at = {_SQL_NOW} WHERE id = ?",
            values,
        )


def update_goal(conn: sqlite3.Connection, goal_id: int, payload: object) -> dict[str, Any]:
    _require_row(conn, "goals", goal_id)
    data = _require_dict(payload)
    updates: dict[str, Any] = {}
    for key in ("title", "description", "horizon", "progress_mode"):
        if key in data:
            updates[key] = _req_str(data[key], key) if key == "title" else _text(data[key], key)
    for key in ("target_date",):
        if key in data:
            updates[key] = _date(data[key], key)
    for key in ("progress_current", "progress_target"):
        if key in data:
            value = data[key]
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
                raise ValidationProblem(f"{key} must be a number or null")
            updates[key] = value
    if "status" in data:
        updates["status"] = _enum(data["status"], "status", GOAL_STATUSES, "active")
    if "area_id" in data:
        area_id = _opt_int(data["area_id"], "area_id") or DEFAULT_AREA_ID
        _require_row(conn, "areas", area_id)
        updates["area_id"] = area_id
    if "meta" in data:
        updates["meta_json"] = _json_dump(_require_dict(data["meta"] or {}))
    if updates:
        _apply_update(conn, "goals", goal_id, updates)
    return _goal_dict(_require_row(conn, "goals", goal_id))


def update_project(conn: sqlite3.Connection, project_id: int, payload: object) -> dict[str, Any]:
    _require_row(conn, "projects", project_id)
    data = _require_dict(payload)
    updates: dict[str, Any] = {}
    for key in ("title", "description"):
        if key in data:
            updates[key] = _req_str(data[key], key) if key == "title" else _text(data[key], key)
    for key in ("start_date", "target_date"):
        if key in data:
            updates[key] = _date(data[key], key)
    if "status" in data:
        updates["status"] = _enum(data["status"], "status", PROJECT_STATUSES, "idea")
    if "area_id" in data:
        area_id = _opt_int(data["area_id"], "area_id") or DEFAULT_AREA_ID
        _require_row(conn, "areas", area_id)
        updates["area_id"] = area_id
    if "goal_id" in data:
        goal_id = _opt_int(data["goal_id"], "goal_id")
        if goal_id is not None:
            _require_row(conn, "goals", goal_id)
        updates["goal_id"] = goal_id
    if "meta" in data:
        updates["meta_json"] = _json_dump(_require_dict(data["meta"] or {}))
    if updates:
        _apply_update(conn, "projects", project_id, updates)
    return _project_dict(_require_row(conn, "projects", project_id))


def archive(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    _require_row(conn, table, row_id)
    with conn:
        conn.execute(
            f"UPDATE {table} SET archived_at = ?, updated_at = {_SQL_NOW} WHERE id = ?",
            (_utc_now(), row_id),
        )


# ---------------------------------------------------------------------------
# Commitments
# ---------------------------------------------------------------------------

_COMMITMENT_COLUMNS: tuple[str, ...] = (
    "kind", "title", "notes", "area_id", "goal_id", "project_id", "status",
    "importance", "urgency", "due_at", "due_date", "scheduled_date",
    "scheduled_time", "estimate_minutes", "recurrence_rrule", "recurrence_tz",
    "recurrence_until", "habit_target_count", "habit_unit", "parent_id", "meta_json",
)


def _commitment_fields(
    conn: sqlite3.Connection, payload: object, *, creating: bool
) -> dict[str, Any]:
    data = _require_dict(payload)
    fields: dict[str, Any] = {}

    if creating or "title" in data:
        fields["title"] = _req_str(data.get("title"), "title")
    if creating or "kind" in data:
        fields["kind"] = _enum(data.get("kind"), "kind", COMMITMENT_KINDS, "task")
    if creating or "status" in data:
        fields["status"] = _enum(data.get("status"), "status", COMMITMENT_STATUSES, "inbox")
    if creating or "notes" in data:
        fields["notes"] = _text(data.get("notes"), "notes")

    if creating or "area_id" in data:
        area_id = _opt_int(data.get("area_id"), "area_id") or DEFAULT_AREA_ID
        _require_row(conn, "areas", area_id)
        fields["area_id"] = area_id
    for key, table in (("goal_id", "goals"), ("project_id", "projects"), ("parent_id", "commitments")):
        if creating or key in data:
            ref = _opt_int(data.get(key), key)
            if ref is not None:
                _require_row(conn, table, ref)
            fields[key] = ref

    if creating or "importance" in data:
        fields["importance"] = _int_range(data.get("importance"), "importance", 1, 4, 2)
    if creating or "urgency" in data:
        fields["urgency"] = _int_range(data.get("urgency"), "urgency", 1, 4, 2)

    for key in ("due_date", "scheduled_date"):
        if creating or key in data:
            fields[key] = _date(data.get(key), key)
    for key in ("due_at",):
        if creating or key in data:
            fields[key] = _datetime(data.get(key), key)
    if creating or "scheduled_time" in data:
        fields["scheduled_time"] = _opt_str(data.get("scheduled_time"), "scheduled_time")
    if creating or "estimate_minutes" in data:
        fields["estimate_minutes"] = _opt_int(data.get("estimate_minutes"), "estimate_minutes")

    for key in ("recurrence_rrule", "recurrence_tz", "recurrence_until"):
        if creating or key in data:
            fields[key] = _opt_str(data.get(key), key)
    if creating or "habit_target_count" in data:
        fields["habit_target_count"] = _opt_int(data.get("habit_target_count"), "habit_target_count")
    if creating or "habit_unit" in data:
        fields["habit_unit"] = _opt_str(data.get("habit_unit"), "habit_unit")

    if creating or "meta" in data:
        fields["meta_json"] = _json_dump(_require_dict(data.get("meta") or {}))

    if fields.get("kind") == "habit" and fields.get("habit_target_count") is None:
        fields["habit_target_count"] = 1
    return fields


def create_commitment(
    conn: sqlite3.Connection,
    payload: object,
    *,
    meta_conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Create a commitment. Title is the only required field (friction budget)."""
    fields = _commitment_fields(conn, payload, creating=True)
    placeholders = ", ".join(f":{key}" for key in fields)
    columns = ", ".join(fields)
    with conn:
        cur = conn.execute(
            f"INSERT INTO commitments ({columns}) VALUES ({placeholders})", fields
        )
    commitment_id = int(cur.lastrowid)
    result = _commitment_dict(_require_row(conn, "commitments", commitment_id))

    # Due-task notification (Phase A acceptance): created as pending rows,
    # delivered later by the notification dispatcher (O6).
    if meta_conn is not None and (fields.get("due_at") or fields.get("due_date")):
        from app.notifications import create_due_notification

        create_due_notification(
            meta_conn,
            title=result["title"],
            body=f"Due {result['due_at'] or result['due_date']}",
            due_at=result["due_at"] or result["due_date"],
            commitment_id=commitment_id,
        )
    return result


def update_commitment(
    conn: sqlite3.Connection, commitment_id: int, payload: object
) -> dict[str, Any]:
    _require_row(conn, "commitments", commitment_id)
    fields = _commitment_fields(conn, payload, creating=False)
    data = _require_dict(payload)
    if "completed_at" in data:
        value = _datetime(data["completed_at"], "completed_at")
        fields["completed_at"] = value
    if fields:
        _apply_update(conn, "commitments", commitment_id, fields)
    return _commitment_dict(_require_row(conn, "commitments", commitment_id))


def delete_commitment(conn: sqlite3.Connection, commitment_id: int) -> None:
    _require_row(conn, "commitments", commitment_id)
    with conn:
        conn.execute(
            "UPDATE commitments SET deleted_at = ?, updated_at = " + _SQL_NOW + " WHERE id = ?",
            (_utc_now(), commitment_id),
        )


def _decode_cursor(cursor: str | None) -> int | None:
    if not cursor:
        return None
    try:
        raw = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
    except (ValueError, UnicodeDecodeError):
        raise ValidationProblem("Invalid cursor") from None
    if isinstance(raw, dict) and isinstance(raw.get("id"), int):
        return raw["id"]
    raise ValidationProblem("Invalid cursor")


def _encode_cursor(row_id: int) -> str:
    return base64.urlsafe_b64encode(
        json.dumps({"id": row_id}, separators=(",", ":")).encode()
    ).decode()


def commitments(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    area_id: int | None = None,
    project_id: int | None = None,
    goal_id: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
) -> dict[str, Any]:
    """Filtered, keyset-paginated commitment list."""
    where = ["deleted_at IS NULL"]
    args: list[Any] = []
    for column, value in (
        ("status", status), ("kind", kind), ("area_id", area_id),
        ("project_id", project_id), ("goal_id", goal_id),
    ):
        if value is not None:
            where.append(f"{column} = ?")
            args.append(value)
    if from_date:
        where.append("(due_date IS NOT NULL AND due_date >= ?)")
        args.append(from_date)
    if to_date:
        where.append("(due_date IS NOT NULL AND due_date <= ?)")
        args.append(to_date)
    after_id = _decode_cursor(cursor)
    if after_id is not None:
        where.append("id > ?")
        args.append(after_id)
    limit = min(max(limit, 1), 200)
    rows = conn.execute(
        "SELECT * FROM commitments WHERE " + " AND ".join(where) +
        " ORDER BY (due_date IS NULL), due_date, id LIMIT ?",
        (*args, limit + 1),
    ).fetchall()
    page = rows[:limit]
    return {
        "commitments": [_commitment_dict(r) for r in page],
        "next_cursor": _encode_cursor(page[-1]["id"]) if len(rows) > limit else None,
    }


def complete(
    conn: sqlite3.Connection, commitment_id: int, payload: object = None
) -> dict[str, Any]:
    """Complete a one-off commitment, or log one occurrence of a recurring one."""
    row = _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload or {})
    if row["recurrence_rrule"]:
        occurrence = _date(data.get("occurrence_date"), "occurrence_date") or datetime.now(
            timezone.utc
        ).date().isoformat()
        return log_occurrence(
            conn,
            commitment_id,
            {
                "occurrence_date": occurrence,
                "status": "done",
                "quantity": data.get("quantity"),
                "note": data.get("note"),
            },
        )
    with conn:
        conn.execute(
            "UPDATE commitments SET status = 'done', completed_at = ?, "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (_utc_now(), commitment_id),
        )
    return _commitment_dict(_require_row(conn, "commitments", commitment_id))


def reopen(conn: sqlite3.Connection, commitment_id: int) -> dict[str, Any]:
    _require_row(conn, "commitments", commitment_id)
    with conn:
        conn.execute(
            "UPDATE commitments SET status = 'todo', completed_at = NULL, "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (commitment_id,),
        )
    return _commitment_dict(_require_row(conn, "commitments", commitment_id))


def log_occurrence(
    conn: sqlite3.Connection, commitment_id: int, payload: object
) -> dict[str, Any]:
    """Record a habit/recurring occurrence (done, skipped or partial)."""
    _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload)
    occurrence = _date(data.get("occurrence_date"), "occurrence_date") or datetime.now(
        timezone.utc
    ).date().isoformat()
    status = _enum(data.get("status"), "status", LOG_STATUSES, "done")
    quantity = data.get("quantity")
    if quantity is not None and (
        isinstance(quantity, bool) or not isinstance(quantity, (int, float)) or not math.isfinite(quantity)
    ):
        raise ValidationProblem("quantity must be a finite number or null")
    note = _opt_str(data.get("note"), "note")
    if status == "skipped" and not note:
        raise ValidationProblem("a skip reason (note) is required for skipped occurrences")
    with conn:
        conn.execute(
            "INSERT INTO commitment_logs (commitment_id, occurrence_date, status, quantity, note) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(commitment_id, occurrence_date) DO UPDATE SET "
            "status = excluded.status, quantity = excluded.quantity, note = excluded.note",
            (commitment_id, occurrence, status, quantity, note),
        )
    row = conn.execute(
        "SELECT * FROM commitment_logs WHERE commitment_id = ? AND occurrence_date = ?",
        (commitment_id, occurrence),
    ).fetchone()
    return {
        "id": row["id"],
        "commitment_id": commitment_id,
        "occurrence_date": occurrence,
        "status": status,
        "quantity": quantity,
        "note": note,
        "created_at": row["created_at"],
    }


def reschedule(
    conn: sqlite3.Connection, commitment_id: int, payload: object
) -> dict[str, Any]:
    _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload)
    updates: dict[str, Any] = {}
    for key in ("due_date", "scheduled_date"):
        if key in data:
            updates[key] = _date(data[key], key)
    if "due_at" in data:
        updates["due_at"] = _datetime(data["due_at"], "due_at")
    if "scheduled_time" in data:
        updates["scheduled_time"] = _opt_str(data["scheduled_time"], "scheduled_time")
    if updates:
        _apply_update(conn, "commitments", commitment_id, updates)
    return _commitment_dict(_require_row(conn, "commitments", commitment_id))


# ---------------------------------------------------------------------------
# Inbox / triage / tags
# ---------------------------------------------------------------------------


def inbox(conn: sqlite3.Connection, limit: int = 50) -> dict[str, Any]:
    return commitments(conn, status="inbox", limit=limit)


def triage(
    conn: sqlite3.Connection, commitment_id: int, payload: object
) -> dict[str, Any]:
    """Move a captured item out of the inbox by assigning meaning to it."""
    _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {"status": "todo"}
    if "kind" in data:
        fields["kind"] = _enum(data["kind"], "kind", COMMITMENT_KINDS, "task")
    if "area_id" in data:
        area_id = _opt_int(data["area_id"], "area_id") or DEFAULT_AREA_ID
        _require_row(conn, "areas", area_id)
        fields["area_id"] = area_id
    for key, table in (("goal_id", "goals"), ("project_id", "projects")):
        if key in data:
            ref = _opt_int(data[key], key)
            if ref is not None:
                _require_row(conn, table, ref)
            fields[key] = ref
    if "importance" in data:
        fields["importance"] = _int_range(data["importance"], "importance", 1, 4, 2)
    if "urgency" in data:
        fields["urgency"] = _int_range(data["urgency"], "urgency", 1, 4, 2)
    if "due_date" in data:
        fields["due_date"] = _date(data["due_date"], "due_date")
    if "due_at" in data:
        fields["due_at"] = _datetime(data["due_at"], "due_at")
    if "title" in data:
        fields["title"] = _req_str(data["title"], "title")
    _apply_update(conn, "commitments", commitment_id, fields)
    return _commitment_dict(_require_row(conn, "commitments", commitment_id))


def tags(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_tag_dict(r) for r in conn.execute("SELECT * FROM tags ORDER BY name").fetchall()]


def create_tag(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    name = _req_str(data.get("name"), "name")
    color = _opt_str(data.get("color"), "color")
    try:
        with conn:
            cur = conn.execute("INSERT INTO tags (name, color) VALUES (?, ?)", (name, color))
    except sqlite3.IntegrityError:
        raise ConflictError(f"tag '{name}' already exists") from None
    return _tag_dict(conn.execute("SELECT * FROM tags WHERE id = ?", (cur.lastrowid,)).fetchone())


def set_tags(conn: sqlite3.Connection, commitment_id: int, payload: object) -> list[dict[str, Any]]:
    _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload)
    tag_ids = data.get("tag_ids")
    if not isinstance(tag_ids, list) or any(isinstance(t, bool) or not isinstance(t, int) for t in tag_ids):
        raise ValidationProblem("tag_ids must be a list of integers")
    for tag_id in tag_ids:
        if conn.execute("SELECT 1 FROM tags WHERE id = ?", (tag_id,)).fetchone() is None:
            raise NotFoundError(f"tag {tag_id} not found")
    with conn:
        conn.execute("DELETE FROM commitment_tags WHERE commitment_id = ?", (commitment_id,))
        conn.executemany(
            "INSERT INTO commitment_tags (commitment_id, tag_id) VALUES (?, ?)",
            [(commitment_id, tag_id) for tag_id in tag_ids],
        )
    return [
        _tag_dict(r)
        for r in conn.execute(
            "SELECT t.* FROM tags t JOIN commitment_tags ct ON ct.tag_id = t.id "
            "WHERE ct.commitment_id = ? ORDER BY t.name",
            (commitment_id,),
        ).fetchall()
    ]


# ---------------------------------------------------------------------------
# Dependencies (with cycle rejection)
# ---------------------------------------------------------------------------


def dependencies(conn: sqlite3.Connection, commitment_id: int) -> dict[str, Any]:
    _require_row(conn, "commitments", commitment_id)
    outgoing = conn.execute(
        "SELECT d.*, c.title AS other_title FROM commitment_dependencies d "
        "JOIN commitments c ON c.id = d.depends_on_id "
        "WHERE d.commitment_id = ? ORDER BY d.id",
        (commitment_id,),
    ).fetchall()
    incoming = conn.execute(
        "SELECT d.*, c.title AS other_title FROM commitment_dependencies d "
        "JOIN commitments c ON c.id = d.commitment_id "
        "WHERE d.depends_on_id = ? ORDER BY d.id",
        (commitment_id,),
    ).fetchall()
    return {
        "depends_on": [
            {"id": r["id"], "commitment_id": r["commitment_id"], "other_id": r["depends_on_id"],
             "other_title": r["other_title"], "kind": r["kind"]}
            for r in outgoing
        ],
        "blocks": [
            {"id": r["id"], "commitment_id": r["commitment_id"], "other_id": r["commitment_id"],
             "other_title": r["other_title"], "kind": r["kind"]}
            for r in incoming
        ],
    }


def _would_cycle(conn: sqlite3.Connection, commitment_id: int, depends_on_id: int) -> bool:
    """True when ``depends_on_id`` already (transitively) depends on ``commitment_id``."""
    stack = [depends_on_id]
    seen: set[int] = set()
    while stack:
        node = stack.pop()
        if node == commitment_id:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(
            int(r[0]) for r in conn.execute(
                "SELECT depends_on_id FROM commitment_dependencies WHERE commitment_id = ?",
                (node,),
            ).fetchall()
        )
    return False


def add_dependency(
    conn: sqlite3.Connection, commitment_id: int, payload: object
) -> dict[str, Any]:
    _require_row(conn, "commitments", commitment_id)
    data = _require_dict(payload)
    depends_on_id = data.get("depends_on_id")
    if isinstance(depends_on_id, bool) or not isinstance(depends_on_id, int):
        raise ValidationProblem("depends_on_id must be an integer")
    _require_row(conn, "commitments", depends_on_id)
    if depends_on_id == commitment_id:
        raise ValidationProblem("a commitment cannot depend on itself")
    kind = _enum(data.get("kind"), "kind", DEPENDENCY_KINDS, "blocks")
    if _would_cycle(conn, commitment_id, depends_on_id):
        raise ValidationProblem("dependency would create a cycle")
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO commitment_dependencies (commitment_id, depends_on_id, kind) "
                "VALUES (?, ?, ?)",
                (commitment_id, depends_on_id, kind),
            )
    except sqlite3.IntegrityError:
        raise ConflictError("dependency already exists") from None
    row = conn.execute(
        "SELECT * FROM commitment_dependencies WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return {"id": row["id"], "commitment_id": commitment_id,
            "depends_on_id": depends_on_id, "kind": kind}


def remove_dependency(
    conn: sqlite3.Connection, commitment_id: int, dependency_id: int
) -> None:
    row = conn.execute(
        "SELECT id FROM commitment_dependencies WHERE id = ? AND commitment_id = ?",
        (dependency_id, commitment_id),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"dependency {dependency_id} not found")
    with conn:
        conn.execute("DELETE FROM commitment_dependencies WHERE id = ?", (dependency_id,))


# ---------------------------------------------------------------------------
# Habit adherence
# ---------------------------------------------------------------------------


def _occurrence_dates(rrule: str | None, start: date, end: date) -> list[date]:
    if rrule and _rrulestr is not None:
        try:
            rule = _rrulestr(rrule, dtstart=datetime.combine(start, datetime.min.time()))
            return [dt.date() for dt in rule.between(start, end, inc=True)]
        except (ValueError, TypeError):
            pass
    # Fallback: daily (also the behavior when all-day habits have no RRULE).
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def habits_adherence(
    conn: sqlite3.Connection, from_date: str | None = None, to_date: str | None = None
) -> dict[str, Any]:
    """Per-habit adherence, streak and skip reasons for a date window."""
    end = date.fromisoformat(to_date) if to_date else datetime.now(timezone.utc).date()
    start = date.fromisoformat(from_date) if from_date else end - timedelta(days=6)
    rows = conn.execute(
        "SELECT * FROM commitments WHERE kind = 'habit' AND deleted_at IS NULL ORDER BY id"
    ).fetchall()

    habits: list[dict[str, Any]] = []
    for row in rows:
        occurrences = _occurrence_dates(row["recurrence_rrule"], start, end)
        target = row["habit_target_count"] or 1
        logs = conn.execute(
            "SELECT * FROM commitment_logs WHERE commitment_id = ? "
            "AND occurrence_date BETWEEN ? AND ?",
            (row["id"], start.isoformat(), end.isoformat()),
        ).fetchall()
        by_date: dict[str, list[sqlite3.Row]] = {}
        for log in logs:
            by_date.setdefault(log["occurrence_date"], []).append(log)
        done_total = sum(1 for log in logs if log["status"] == "done")
        skips = [
            {"date": log["occurrence_date"], "reason": log["note"]}
            for log in logs if log["status"] == "skipped"
        ]
        expected_total = len(occurrences) * target
        adherence = (done_total / expected_total) if expected_total else None

        streak = 0
        for day in reversed(occurrences):
            day_logs = by_date.get(day.isoformat(), [])
            if any(log["status"] == "done" for log in day_logs):
                streak += 1
            elif any(log["status"] == "skipped" for log in day_logs):
                continue  # a recorded skip preserves the streak
            else:
                break

        habits.append(
            {
                "id": row["id"],
                "title": row["title"],
                "unit": row["habit_unit"],
                "target_per_occurrence": target,
                "expected": expected_total,
                "done": done_total,
                "adherence": round(adherence, 4) if adherence is not None else None,
                "streak": streak,
                "skips": skips,
                "quantity_total": sum(log["quantity"] or 0 for log in logs if log["quantity"] is not None),
            }
        )
    return {"from": start.isoformat(), "to": end.isoformat(), "habits": habits}


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------


def view_today(conn: sqlite3.Connection, target_date: str | None = None) -> dict[str, Any]:
    day = _date(target_date, "date") or datetime.now(timezone.utc).date().isoformat()
    rows = conn.execute(
        "SELECT * FROM commitments WHERE deleted_at IS NULL "
        "AND status NOT IN ('done', 'cancelled') "
        "ORDER BY (due_date IS NULL), due_date, (importance * urgency) DESC, id"
    ).fetchall()
    overdue: list[dict[str, Any]] = []
    today: list[dict[str, Any]] = []
    for row in rows:
        item = _commitment_dict(row)
        if row["due_date"] and row["due_date"] < day:
            overdue.append(item)
        elif row["scheduled_date"] == day or row["due_date"] == day:
            today.append(item)
    return {"date": day, "overdue": overdue, "today": today}


def view_board(conn: sqlite3.Connection) -> dict[str, Any]:
    columns = {status: [] for status in sorted(COMMITMENT_STATUSES)}
    rows = conn.execute(
        "SELECT * FROM commitments WHERE deleted_at IS NULL "
        "ORDER BY (importance * urgency) DESC, (due_date IS NULL), due_date, id"
    ).fetchall()
    for row in rows:
        columns[row["status"]].append(_commitment_dict(row))
    return {"columns": columns, "statuses": sorted(COMMITMENT_STATUSES)}


def view_calendar(
    conn: sqlite3.Connection, from_date: str | None = None, to_date: str | None = None
) -> dict[str, Any]:
    start = _date(from_date, "from") or datetime.now(timezone.utc).date().isoformat()
    end = _date(to_date, "to") or start
    rows = conn.execute(
        "SELECT * FROM commitments WHERE deleted_at IS NULL "
        "AND ((due_date BETWEEN ? AND ?) OR (scheduled_date BETWEEN ? AND ?)) "
        "ORDER BY due_date, scheduled_date, id",
        (start, end, start, end),
    ).fetchall()
    return {"from": start, "to": end, "items": [_commitment_dict(r) for r in rows]}
