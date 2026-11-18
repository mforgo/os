"""Time domain logic (design/10 §10.8).

Everything here takes an open ``life.db`` connection and never touches Flask,
so it is unit-testable with a bare connection. The HTTP layer lives in
:mod:`app.api.time`.

Rules implemented here:
- Remote calendars are read-only; only local calendars accept writes (D9).
- Imported calendars materialize a ``now-30d .. now+365d`` window; each sync
  replaces that window and is idempotent by UID + checksum.
- One active manual timer at a time; ``time_entries.source='manual'``.
- Derived totals are computed from events, completed commitments (estimate
  fallback) and study reviews — never stored as rows.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from app.errors import ConflictError, NotFoundError, ValidationProblem

__all__ = [
    "agenda",
    "archive",
    "calendar",
    "calendars",
    "create_calendar",
    "create_entry",
    "create_event",
    "delete_entry",
    "delete_event",
    "entries",
    "event",
    "events",
    "free_slots",
    "suggest_day",
    "start_timer",
    "stop_timer",
    "summary",
    "sync_calendar",
    "update_calendar",
    "update_entry",
    "update_event",
]

CALENDAR_KINDS = frozenset({"personal", "study", "work", "birthdays", "holidays", "other"})
CALENDAR_SOURCES = frozenset({"local", "google", "owncloud", "ics"})
EVENT_STATUSES = frozenset({"confirmed", "tentative", "cancelled"})
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
_DATE_RE = 0  # sentinel; validation uses date.fromisoformat


# ---------------------------------------------------------------------------
# Helpers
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


def _bool(value: object, field: str, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ValidationProblem(f"{field} must be a boolean")


def _iso_datetime(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be an ISO-8601 string")
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be an ISO-8601 string") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_date(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date") from exc


def _meta(value: object) -> str:
    if value is None:
        return "{}"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    raise ValidationProblem("meta must be an object")


def _meta_dict(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return {}
        return dict(parsed) if isinstance(parsed, dict) else {}
    return {}


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _get_row(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ? AND deleted_at IS NULL", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table} row {row_id} not found")
    return row


def _calendar_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["writeable"] = bool(data.get("writeable"))
    data["enabled"] = bool(data.get("enabled"))
    data["source_config"] = _meta_dict(data.get("sync_cursor"))
    return data


def _event_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["all_day"] = bool(data.get("all_day"))
    meta = _meta_dict(data.pop("meta_json", None))
    data["meta"] = meta
    data["push_pending"] = bool(meta.get("push_pending"))
    for key in ("attendees_json", "reminders_json", "attachments_json"):
        raw = data.pop(key, None)
        try:
            data[key.removesuffix("_json")] = json.loads(raw) if raw else []
        except (ValueError, TypeError):
            data[key.removesuffix("_json")] = []
    return data


def _entry_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


# ---------------------------------------------------------------------------
# Calendars
# ---------------------------------------------------------------------------


def calendars(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM calendars WHERE enabled = 1 ORDER BY kind, name, id"
    ).fetchall()
    return [_calendar_row(row) for row in rows]


def calendar(conn: sqlite3.Connection, calendar_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM calendars WHERE id = ?", (calendar_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"calendar {calendar_id} not found")
    return _calendar_row(row)


def create_calendar(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    name = _req_str(data.get("name"), "name")
    kind = _req_str(data.get("kind", "personal"), "kind")
    if kind not in CALENDAR_KINDS:
        raise ValidationProblem(f"kind must be one of {sorted(CALENDAR_KINDS)}")
    source = _req_str(data.get("source", "local"), "source")
    if source not in CALENDAR_SOURCES:
        raise ValidationProblem(f"source must be one of {sorted(CALENDAR_SOURCES)}")
    writeable = _bool(data.get("writeable"), "writeable", default=(source == "local"))
    if source != "local" and writeable:
        raise ValidationProblem("remote calendars are read-only (D9)")
    source_config = _meta(data.get("source_config"))
    cursor = conn.execute(
        "INSERT INTO calendars (name, kind, source, external_id, color, writeable, "
        "enabled, push_target, sync_cursor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
        + "?, " + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            name,
            kind,
            source,
            _opt_str(data.get("external_id"), "external_id"),
            _opt_str(data.get("color"), "color"),
            int(writeable),
            int(_bool(data.get("enabled"), "enabled", True)),
            _opt_str(data.get("push_target"), "push_target"),
            source_config,
        ),
    )
    conn.commit()
    return calendar(conn, int(cursor.lastrowid))


def update_calendar(conn: sqlite3.Connection, calendar_id: int, payload: object) -> dict[str, Any]:
    calendar(conn, calendar_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    if "name" in data:
        fields["name"] = _req_str(data["name"], "name")
    if "kind" in data:
        kind = _req_str(data["kind"], "kind")
        if kind not in CALENDAR_KINDS:
            raise ValidationProblem(f"kind must be one of {sorted(CALENDAR_KINDS)}")
        fields["kind"] = kind
    if "color" in data:
        fields["color"] = _opt_str(data["color"], "color")
    if "enabled" in data:
        fields["enabled"] = int(_bool(data["enabled"], "enabled"))
    if "push_target" in data:
        fields["push_target"] = _opt_str(data["push_target"], "push_target")
    if "source_config" in data:
        cfg = _meta(data["source_config"])
        fields["sync_cursor"] = cfg
    if fields:
        fields["updated_at"] = _SQL_NOW
        sets = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(
            f"UPDATE calendars SET {sets} WHERE id = ?",
            (*fields.values(), calendar_id),
        )
        conn.commit()
    return calendar(conn, calendar_id)


def archive(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    """Soft-delete a calendar row by disabling it (data remains)."""
    if table != "calendars":
        raise ValidationProblem(f"cannot archive table {table}")
    calendar(conn, row_id)
    conn.execute(
        "UPDATE calendars SET enabled = 0, updated_at = " + _SQL_NOW + " WHERE id = ?",
        (row_id,),
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------


def _validate_event(data: dict[str, Any]) -> dict[str, Any]:
    title = _req_str(data.get("title"), "title")
    all_day = _bool(data.get("all_day"), "all_day", False)
    start_at = _iso_datetime(data.get("start_at"), "start_at")
    end_at = _iso_datetime(data.get("end_at"), "end_at")
    start_date = _iso_date(data.get("start_date"), "start_date")
    end_date = _iso_date(data.get("end_date"), "end_date")
    if all_day:
        start_date = start_date or (start_at[:10] if start_at else None)
        if not start_date:
            raise ValidationProblem("all-day events need start_date or start_at")
        end_date = end_date or start_date
        if end_date < start_date:
            raise ValidationProblem("end_date must not precede start_date")
    else:
        if not start_at:
            raise ValidationProblem("start_at is required for timed events")
        if end_at is None:
            end_at = start_at
        if end_at < start_at:
            raise ValidationProblem("end_at must not precede start_at")
    status = _req_str(data.get("status", "confirmed"), "status")
    if status not in EVENT_STATUSES:
        raise ValidationProblem(f"status must be one of {sorted(EVENT_STATUSES)}")
    return {
        "title": title,
        "description": _text(data.get("description"), "description"),
        "location": _opt_str(data.get("location"), "location"),
        "start_at": start_at,
        "end_at": end_at,
        "all_day": int(all_day),
        "start_date": start_date,
        "end_date": end_date,
        "tz": _opt_str(data.get("tz"), "tz"),
        "attendees_json": json.dumps(data.get("attendees") or [], ensure_ascii=False),
        "conference_url": _opt_str(data.get("conference_url"), "conference_url"),
        "reminders_json": json.dumps(data.get("reminders") or [], ensure_ascii=False),
        "attachments_json": json.dumps(data.get("attachments") or [], ensure_ascii=False),
        "status": status,
        "meta_json": _meta(data.get("meta")),
    }


def _local_calendar(conn: sqlite3.Connection, calendar_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM calendars WHERE id = ?", (calendar_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"calendar {calendar_id} not found")
    if not row["writeable"] or row["source"] != "local":
        raise ConflictError("only local, writeable calendars accept event writes (D9)")
    return row


def events(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    calendar_id: int | None = None,
    q: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses = ["e.deleted_at IS NULL", "e.status != 'cancelled'"]
    params: list[Any] = []
    if from_:
        fdt = _iso_datetime(from_, "from")
        clauses.append("(e.start_at >= ? OR e.start_date >= ?)")
        params.extend([fdt, (fdt or "")[:10]])
    if to:
        tdt = _iso_datetime(to, "to")
        clauses.append("(e.end_at <= ? OR e.end_date <= ?)")
        params.extend([tdt, (tdt or "")[:10]])
    if calendar_id is not None:
        clauses.append("e.calendar_id = ?")
        params.append(calendar_id)
    if q:
        clauses.append("(LOWER(e.title) LIKE ? OR LOWER(e.description) LIKE ?)")
        params.extend([f"%{q.lower()}%", f"%{q.lower()}%"])
    params.append(limit)
    rows = conn.execute(
        "SELECT e.* FROM events e WHERE " + " AND ".join(clauses) +
        " ORDER BY COALESCE(e.start_at, e.start_date || 'T00:00:00Z') LIMIT ?",
        params,
    ).fetchall()
    return [_event_row(row) for row in rows]


def event(conn: sqlite3.Connection, event_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM events WHERE id = ? AND deleted_at IS NULL", (event_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"event {event_id} not found")
    return _event_row(row)


def create_event(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    calendar_id = data.get("calendar_id")
    if not isinstance(calendar_id, int):
        raise ValidationProblem("calendar_id is required")
    _local_calendar(conn, calendar_id)
    fields = _validate_event(data)
    uid = _req_str(data.get("uid"), "uid") if data.get("uid") else str(uuid.uuid4())
    checksum = hashlib.sha256(
        json.dumps(fields, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    cursor = conn.execute(
        "INSERT INTO events (calendar_id, uid, title, description, location, start_at, "
        "end_at, all_day, start_date, end_date, tz, attendees_json, conference_url, "
        "reminders_json, attachments_json, status, meta_json, source, external_id, "
        "checksum, fetched_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?, ?, ?, ?, ?, ?, 'local', ?, ?, " + _SQL_NOW + ", " + _SQL_NOW +
        ", " + _SQL_NOW + ")",
        (
            calendar_id, uid, fields["title"], fields["description"], fields["location"],
            fields["start_at"], fields["end_at"], fields["all_day"], fields["start_date"],
            fields["end_date"], fields["tz"], fields["attendees_json"],
            fields["conference_url"], fields["reminders_json"], fields["attachments_json"],
            fields["status"], fields["meta_json"], uid, checksum,
        ),
    )
    conn.commit()
    result = event(conn, int(cursor.lastrowid))
    # Local events are queued for one-way push; the push job clears the flag.
    _set_push_pending(conn, int(cursor.lastrowid), True)
    return event(conn, int(cursor.lastrowid))


def update_event(conn: sqlite3.Connection, event_id: int, payload: object) -> dict[str, Any]:
    existing = event(conn, event_id)
    _local_calendar(conn, int(existing["calendar_id"]))
    data = _require_dict(payload)
    merged: dict[str, Any] = {
        **existing,
        **data,
        "calendar_id": existing["calendar_id"],
        "uid": existing["uid"],
    }
    fields = _validate_event(merged)
    fields["updated_at"] = _SQL_NOW
    sets = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE events SET {sets} WHERE id = ?", (*fields.values(), event_id)
    )
    conn.commit()
    _set_push_pending(conn, event_id, True)
    return event(conn, event_id)


def delete_event(conn: sqlite3.Connection, event_id: int) -> None:
    existing = event(conn, event_id)
    _local_calendar(conn, int(existing["calendar_id"]))
    conn.execute(
        "UPDATE events SET deleted_at = " + _SQL_NOW + ", updated_at = " + _SQL_NOW +
        " WHERE id = ?",
        (event_id,),
    )
    conn.commit()
    _set_push_pending(conn, event_id, True, deleted=True)


def _set_push_pending(
    conn: sqlite3.Connection, event_id: int, pending: bool, *, deleted: bool = False
) -> None:
    """Mark/unmark an event for the one-way Google push (meta_json flag)."""
    row = conn.execute("SELECT meta_json FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        return
    meta = _meta_dict(row["meta_json"])
    if pending:
        meta["push_pending"] = True
        if deleted:
            meta["push_delete"] = True
    else:
        meta.pop("push_pending", None)
        meta.pop("push_delete", None)
        meta["pushed_at"] = _utc_now()
    conn.execute(
        "UPDATE events SET meta_json = ? WHERE id = ?",
        (json.dumps(meta, ensure_ascii=False, sort_keys=True), event_id),
    )
    conn.commit()


def sync_calendar(conn: sqlite3.Connection, calendar_id: int) -> dict[str, Any]:
    """Refresh an imported calendar window from its configured ICS source.

    ``source_config`` is stored in ``calendars.sync_cursor`` as JSON with either
    ``ics_path`` (local file) or ``ics_url`` (HTTP GET). Remote calendars stay
    read-only; this only materializes rows in our DB.
    """
    cal = calendar(conn, calendar_id)
    if cal["source"] == "local":
        return {"status": "skipped", "reason": "local calendar has no remote source",
                "added": 0, "updated": 0, "removed": 0}
    config = _meta_dict(cal.get("sync_cursor"))
    path = config.get("ics_path")
    url = config.get("ics_url")
    text: str | None = None
    if path:
        from pathlib import Path

        source = Path(str(path))
        if not source.is_file():
            raise ValidationProblem(f"ICS file not found: {source}")
        text = source.read_text(encoding="utf-8")
    elif url:
        from urllib.request import urlopen

        with urlopen(str(url), timeout=30) as response:  # noqa: S310 - operator-configured URL
            text = response.read().decode("utf-8", errors="replace")
    if text is None:
        return {"status": "skipped", "reason": "no ICS source configured",
                "added": 0, "updated": 0, "removed": 0}

    from app.integrations.ics import parse_ics, window_range

    window_start, window_end = window_range(datetime.now(timezone.utc))
    incoming = parse_ics(text)
    seen: set[str] = set()
    added = updated = 0
    for item in incoming:
        uid = str(item.get("uid") or "")
        if not uid:
            continue
        start = item.get("start_at") or item.get("start_date")
        if not start or not (window_start[:10] <= start[:10] <= window_end[:10]):
            continue
        seen.add(uid)
        row = conn.execute(
            "SELECT id, checksum, deleted_at FROM events WHERE calendar_id = ? AND uid = ?",
            (calendar_id, uid),
        ).fetchone()
        if row is not None and row["checksum"] == item.get("checksum") and row["deleted_at"] is None:
            continue
        values = (
            item.get("title") or uid,
            item.get("description", ""),
            item.get("location"),
            item.get("start_at"),
            item.get("end_at"),
            int(bool(item.get("all_day"))),
            item.get("start_date"),
            item.get("end_date"),
            item.get("tz"),
            json.dumps(item.get("attendees") or [], ensure_ascii=False),
            item.get("conference_url"),
            json.dumps(item.get("reminders") or [], ensure_ascii=False),
            json.dumps(item.get("attachments") or [], ensure_ascii=False),
            item.get("status", "confirmed"),
            json.dumps(item.get("meta") or {}, ensure_ascii=False, sort_keys=True),
            cal["source"],
            uid,
            item.get("checksum"),
            _utc_now(),  # fetched_at
            _utc_now(),  # created_at
            _utc_now(),  # updated_at
        )
        if row is None:
            conn.execute(
                "INSERT INTO events (calendar_id, uid, title, description, location, "
                "start_at, end_at, all_day, start_date, end_date, tz, attendees_json, "
                "conference_url, reminders_json, attachments_json, status, meta_json, "
                "source, external_id, checksum, fetched_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (calendar_id, uid, *values),
            )
            added += 1
        else:
            conn.execute(
                "UPDATE events SET title=?, description=?, location=?, start_at=?, end_at=?, "
                "all_day=?, start_date=?, end_date=?, tz=?, attendees_json=?, "
                "conference_url=?, reminders_json=?, attachments_json=?, status=?, "
                "meta_json=?, source=?, external_id=?, checksum=?, fetched_at=?, "
                "updated_at=?, deleted_at=NULL WHERE id=?",
                (*values[:19], values[20], row["id"]),
            )
            updated += 1
    removed = 0
    existing = conn.execute(
        "SELECT id, uid FROM events WHERE calendar_id = ? AND deleted_at IS NULL "
        "AND (start_at BETWEEN ? AND ? OR start_date BETWEEN ? AND ?)",
        (calendar_id, window_start, window_end, window_start[:10], window_end[:10]),
    ).fetchall()
    for row in existing:
        if row["uid"] not in seen:
            conn.execute(
                "UPDATE events SET deleted_at = ?, updated_at = ? WHERE id = ?",
                (_utc_now(), _utc_now(), row["id"]),
            )
            removed += 1
    conn.execute(
        "UPDATE calendars SET last_sync_at = ?, sync_cursor = ?, updated_at = ? WHERE id = ?",
        (_utc_now(), json.dumps({**config, "last_window": [window_start, window_end]},
                               sort_keys=True), _utc_now(), calendar_id),
    )
    conn.commit()
    return {"status": "ok", "added": added, "updated": updated, "removed": removed,
            "window": [window_start, window_end]}


# ---------------------------------------------------------------------------
# Agenda / free slots
# ---------------------------------------------------------------------------


def _as_day_start(value: str) -> str:
    raw = _iso_date(value, "date") or date.today().isoformat()
    return f"{raw}T00:00:00Z"


def _as_day_end(value: str) -> str:
    raw = _iso_date(value, "date") or date.today().isoformat()
    return f"{raw}T23:59:59Z"


def agenda(
    conn: sqlite3.Connection, day: str, days: int = 7
) -> dict[str, Any]:
    start = date.fromisoformat(_iso_date(day, "date") or date.today().isoformat())
    days = max(1, min(int(days or 7), 31))
    end = start + timedelta(days=days - 1)
    rows = events(conn, from_=_as_day_start(start.isoformat()),
                  to=_as_day_end(end.isoformat()), limit=1000)
    buckets: dict[str, list[dict[str, Any]]] = {
        (start + timedelta(days=i)).isoformat(): [] for i in range(days)
    }
    for item in rows:
        key = (item.get("start_date") or (item.get("start_at") or "")[:10])
        if key in buckets:
            buckets[key].append(item)
    return {
        "date": start.isoformat(),
        "days": [{"date": key, "events": value} for key, value in buckets.items()],
    }


def free_slots(
    conn: sqlite3.Connection,
    from_: str,
    to: str,
    minutes: int = 30,
    *,
    work_start: str = "08:00",
    work_end: str = "18:00",
) -> dict[str, Any]:
    start_day = date.fromisoformat(_iso_date(from_, "from") or date.today().isoformat())
    end_day = date.fromisoformat(_iso_date(to, "to") or start_day.isoformat())
    duration = max(5, min(int(minutes or 30), 480))
    busy = events(conn, from_=_as_day_start(from_), to=_as_day_end(to), limit=2000)
    slots: list[dict[str, Any]] = []
    day = start_day
    while day <= end_day:
        sh, sm = (int(part) for part in work_start.split(":"))
        eh, em = (int(part) for part in work_end.split(":"))
        cursor = datetime.combine(day, time(sh, sm), tzinfo=timezone.utc)
        limit = datetime.combine(day, time(eh, em), tzinfo=timezone.utc)
        day_busy = []
        for item in busy:
            raw = item.get("start_at")
            if not raw:
                continue
            bstart = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            raw_end = item.get("end_at") or raw
            bend = datetime.fromisoformat(raw_end.replace("Z", "+00:00"))
            if bstart.date() == day:
                day_busy.append((bstart, bend))
        day_busy.sort()
        for bstart, bend in day_busy:
            if (bstart - cursor).total_seconds() >= duration * 60:
                slots.append({"start_at": cursor.strftime("%Y-%m-%dT%H:%M:%SZ"),
                              "end_at": bstart.strftime("%Y-%m-%dT%H:%M:%SZ"),
                              "minutes": int((bstart - cursor).total_seconds() // 60)})
            cursor = max(cursor, bend)
        if (limit - cursor).total_seconds() >= duration * 60:
            slots.append({"start_at": cursor.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "end_at": limit.strftime("%Y-%m-%dT%H:%M:%SZ"),
                          "minutes": int((limit - cursor).total_seconds() // 60)})
        day += timedelta(days=1)
    return {"from": from_, "to": to, "minutes": duration, "slots": slots}


def suggest_day(conn: sqlite3.Connection, day: str) -> dict[str, Any]:
    """Read-only "plan my day" suggestion (design/10 §10.8 T7).

    Ranks due/overdue commitments by priority and fits their estimates into
    the first free work slots. Nothing is mutated: the client decides whether
    to accept a suggestion by setting ``scheduled_date`` on the commitment.
    """
    key = date.fromisoformat(_iso_date(day, "date") or date.today().isoformat()).isoformat()
    rows = conn.execute(
        "SELECT id, title, estimate_minutes, due_date, importance * urgency AS priority_score "
        "FROM commitments WHERE deleted_at IS NULL "
        "AND status NOT IN ('done', 'cancelled') AND kind != 'habit' "
        "AND (scheduled_date = ? OR (scheduled_date IS NULL AND due_date <= ?)) "
        "ORDER BY priority_score DESC, (due_date IS NULL), due_date ASC LIMIT 10",
        (key, key),
    ).fetchall()
    slots = free_slots(conn, key, key, 30)["slots"]
    remaining = [dict(slot) for slot in slots]
    suggestions: list[dict[str, Any]] = []
    for row in rows:
        estimate = max(15, min(int(row["estimate_minutes"] or 30), 480))
        chosen: dict[str, Any] | None = None
        for index, candidate in enumerate(remaining):
            if candidate["minutes"] < estimate:
                continue
            chosen = {
                "start_at": candidate["start_at"],
                "end_at": candidate["end_at"],
                "minutes": estimate,
            }
            start = datetime.fromisoformat(candidate["start_at"].replace("Z", "+00:00"))
            candidate["start_at"] = (start + timedelta(minutes=estimate)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            candidate["minutes"] -= estimate
            if candidate["minutes"] < 15:
                remaining.pop(index)
            break
        due = row["due_date"]
        reason = "overdue" if due and due < key else "due today" if due == key else "scheduled"
        suggestions.append(
            {
                "commitment_id": row["id"],
                "title": row["title"],
                "estimate_minutes": estimate,
                "due_date": due,
                "priority_score": row["priority_score"],
                "slot": chosen,
                "reason": reason,
            }
        )
    return {"date": key, "slots": slots, "suggestions": suggestions}


# ---------------------------------------------------------------------------
# Timer / time entries
# ---------------------------------------------------------------------------


def entries(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    active_only: bool = False,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if from_:
        clauses.append("started_at >= ?")
        params.append(_iso_datetime(from_, "from"))
    if to:
        clauses.append("started_at <= ?")
        params.append(_iso_datetime(to, "to"))
    if active_only:
        clauses.append("ended_at IS NULL")
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM time_entries WHERE " + " AND ".join(clauses) +
        " ORDER BY started_at DESC LIMIT ?",
        params,
    ).fetchall()
    return [_entry_row(row) for row in rows]


def _entry_fields(data: dict[str, Any]) -> dict[str, Any]:
    started = _iso_datetime(data.get("started_at"), "started_at")
    if started is None:
        started = _utc_now()
    ended = _iso_datetime(data.get("ended_at"), "ended_at")
    duration = data.get("duration_min")
    if duration is not None:
        if isinstance(duration, bool) or not isinstance(duration, (int, float)):
            raise ValidationProblem("duration_min must be a number")
        duration = float(duration)
    elif ended:
        duration = round(
            (datetime.fromisoformat(ended.replace("Z", "+00:00")) -
             datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds() / 60,
            2,
        )
    commitment_id = data.get("commitment_id")
    project_id = data.get("project_id")
    if commitment_id is not None and not isinstance(commitment_id, int):
        raise ValidationProblem("commitment_id must be an integer")
    if project_id is not None and not isinstance(project_id, int):
        raise ValidationProblem("project_id must be an integer")
    return {
        "commitment_id": commitment_id,
        "project_id": project_id,
        "title": _opt_str(data.get("title"), "title"),
        "started_at": started,
        "ended_at": ended,
        "duration_min": duration,
        "note": _opt_str(data.get("note"), "note"),
        "meta_json": _meta(data.get("meta")),
    }


def create_entry(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    fields = _entry_fields(data)
    cursor = conn.execute(
        "INSERT INTO time_entries (commitment_id, project_id, title, started_at, ended_at, "
        "duration_min, note, meta_json, source, created_at, updated_at) VALUES (?, ?, ?, ?, "
        "?, ?, ?, ?, 'manual', " + _SQL_NOW + ", " + _SQL_NOW + ")",
        tuple(fields.values()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM time_entries WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _entry_row(row)


def start_timer(conn: sqlite3.Connection, payload: object = None) -> dict[str, Any]:
    data = _require_dict(payload if payload is not None else {})
    active = conn.execute(
        "SELECT id FROM time_entries WHERE ended_at IS NULL AND deleted_at IS NULL LIMIT 1"
    ).fetchone()
    if active is not None:
        raise ConflictError(f"timer already running (entry {active['id']})")
    data.setdefault("started_at", _utc_now())
    return create_entry(conn, data)


def stop_timer(conn: sqlite3.Connection, entry_id: int) -> dict[str, Any]:
    row = _get_row(conn, "time_entries", entry_id)
    if row["ended_at"] is not None:
        return _entry_row(row)
    ended = _utc_now()
    started = datetime.fromisoformat(row["started_at"].replace("Z", "+00:00"))
    finish = datetime.fromisoformat(ended.replace("Z", "+00:00"))
    duration = round((finish - started).total_seconds() / 60, 2)
    conn.execute(
        "UPDATE time_entries SET ended_at = ?, duration_min = ?, updated_at = " +
        _SQL_NOW + " WHERE id = ?",
        (ended, max(duration, 0), entry_id),
    )
    conn.commit()
    return _entry_row(conn.execute("SELECT * FROM time_entries WHERE id = ?", (entry_id,)).fetchone())


def update_entry(conn: sqlite3.Connection, entry_id: int, payload: object) -> dict[str, Any]:
    existing = _entry_row(_get_row(conn, "time_entries", entry_id))
    data = _require_dict(payload)
    merged = {**existing, **data}
    fields = _entry_fields(merged)
    fields["updated_at"] = _SQL_NOW
    sets = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(f"UPDATE time_entries SET {sets} WHERE id = ?", (*fields.values(), entry_id))
    conn.commit()
    return _entry_row(conn.execute("SELECT * FROM time_entries WHERE id = ?", (entry_id,)).fetchone())


def delete_entry(conn: sqlite3.Connection, entry_id: int) -> None:
    _get_row(conn, "time_entries", entry_id)
    conn.execute(
        "UPDATE time_entries SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (entry_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Derived summary
# ---------------------------------------------------------------------------


def _minutes_between(start: str, end: str) -> float:
    try:
        a = datetime.fromisoformat(start.replace("Z", "+00:00"))
        b = datetime.fromisoformat(end.replace("Z", "+00:00"))
        return round((b - a).total_seconds() / 60, 2)
    except (ValueError, TypeError):
        return 0.0


def summary(
    conn: sqlite3.Connection,
    from_: str,
    to: str,
    group_by: str = "day",
    *,
    reviews_conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Aggregate manual + derived minutes; nothing is persisted (D10)."""
    if group_by not in {"day", "project", "area"}:
        raise ValidationProblem("group_by must be day, project or area")
    start_day = _iso_date(from_, "from") or date.today().isoformat()
    end_day = _iso_date(to, "to") or start_day
    start_dt = f"{start_day}T00:00:00Z"
    end_dt = f"{end_day}T23:59:59Z"

    buckets: dict[str, dict[str, float]] = {}

    def bucket(key: str) -> dict[str, float]:
        return buckets.setdefault(key, {"manual_minutes": 0.0, "derived_minutes": 0.0})

    # Manual timer entries.
    for row in conn.execute(
        "SELECT * FROM time_entries WHERE deleted_at IS NULL AND started_at BETWEEN ? AND ?",
        (start_dt, end_dt),
    ):
        day = (row["started_at"] or "")[:10]
        if group_by == "day":
            key = day
        elif group_by == "project":
            key = f"project:{row['project_id']}" if row["project_id"] else "project:none"
        else:
            area = None
            if row["project_id"]:
                area = conn.execute(
                    "SELECT area_id FROM projects WHERE id = ?", (row["project_id"],)
                ).fetchone()
            elif row["commitment_id"]:
                area = conn.execute(
                    "SELECT area_id FROM commitments WHERE id = ?", (row["commitment_id"],)
                ).fetchone()
            key = f"area:{area['area_id']}" if area and area["area_id"] else "area:none"
        bucket(key)["manual_minutes"] += float(row["duration_min"] or 0)

    # Derived: calendar events (exclude all-day).
    for row in conn.execute(
        "SELECT start_at, end_at, calendar_id FROM events WHERE deleted_at IS NULL "
        "AND status != 'cancelled' AND all_day = 0 AND start_at BETWEEN ? AND ?",
        (start_dt, end_dt),
    ):
        key = row["start_at"][:10] if group_by == "day" else (
            f"calendar:{row['calendar_id']}" if group_by == "project" else "area:none"
        )
        bucket(key)["derived_minutes"] += _minutes_between(row["start_at"], row["end_at"] or row["start_at"])

    # Derived: completed commitments use their estimate as a fallback when no
    # manual entry is linked to them (avoid double counting).
    for row in conn.execute(
        "SELECT c.id, c.estimate_minutes, c.completed_at, c.project_id, p.area_id "
        "FROM commitments c LEFT JOIN projects p ON p.id = c.project_id "
        "WHERE c.deleted_at IS NULL AND c.status = 'done' AND c.completed_at IS NOT NULL "
        "AND substr(c.completed_at, 1, 10) BETWEEN ? AND ?",
        (start_day, end_day),
    ):
        linked = conn.execute(
            "SELECT 1 FROM time_entries WHERE commitment_id = ? AND deleted_at IS NULL LIMIT 1",
            (row["id"],),
        ).fetchone()
        if linked or not row["estimate_minutes"]:
            continue
        if group_by == "day":
            key = row["completed_at"][:10]
        elif group_by == "project":
            key = f"project:{row['project_id']}" if row["project_id"] else "project:none"
        else:
            key = f"area:{row['area_id']}" if row["area_id"] else "area:none"
        bucket(key)["derived_minutes"] += float(row["estimate_minutes"])

    # Derived: study reviews (cards.db reviews_fsrs.duration_ms).
    if reviews_conn is not None:
        try:
            for row in reviews_conn.execute(
                "SELECT substr(reviewed_at, 1, 10) AS day, SUM(duration_ms) AS ms "
                "FROM reviews_fsrs WHERE substr(reviewed_at, 1, 10) BETWEEN ? AND ? "
                "GROUP BY day",
                (start_day, end_day),
            ):
                key = row["day"] if group_by == "day" else (
                    "study:reviews" if group_by == "project" else "area:none"
                )
                bucket(key)["derived_minutes"] += round(float(row["ms"] or 0) / 60000, 2)
        except sqlite3.Error:
            pass

    rows = [
        {
            "key": key,
            "manual_minutes": round(values["manual_minutes"], 2),
            "derived_minutes": round(values["derived_minutes"], 2),
            "minutes": round(values["manual_minutes"] + values["derived_minutes"], 2),
        }
        for key, values in sorted(buckets.items())
    ]
    return {
        "from": start_day,
        "to": end_day,
        "group_by": group_by,
        "rows": rows,
        "total_minutes": round(sum(item["minutes"] for item in rows), 2),
    }
