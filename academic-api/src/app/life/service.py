"""Life domain logic (design/10 §10.12).

Contacts, documents, inventory and maintenance use fixed tables with a
``meta_json`` escape hatch (D11). All alerting (birthdays, document expiries,
maintenance due) is derived at read time from the 14-day window. ``today`` is
injectable so tests stay deterministic.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from typing import Any

from app.errors import NotFoundError, ValidationProblem

__all__ = [
    "birthdays",
    "contact_interactions",
    "contacts",
    "create_contact",
    "create_document",
    "create_interaction",
    "create_inventory",
    "create_maintenance",
    "delete_contact",
    "delete_document",
    "delete_inventory",
    "delete_maintenance",
    "documents",
    "expiring_documents",
    "inventory",
    "maintenance",
    "maintenance_due",
    "update_contact",
    "update_document",
    "update_inventory",
    "update_maintenance",
]

_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
DOCUMENT_KINDS = frozenset({"id", "passport", "insurance", "contract", "warranty", "other"})
INTERACTION_KINDS = frozenset({"call", "meet", "message", "other"})
TARGET_TYPES = frozenset({"inventory", "vehicle", "home", "account", "other"})
DEFAULT_RELATIONS = frozenset({"family", "friend", "colleague"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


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


def _date(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date") from exc


def _int(value: object, field: str, *, minimum: int = 0) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationProblem(f"{field} must be an integer")
    if float(value) != int(value):
        raise ValidationProblem(f"{field} must be an integer")
    result = int(value)
    if result < minimum:
        raise ValidationProblem(f"{field} is out of range")
    return result


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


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


def _enum(
    value: object, field: str, allowed: frozenset[str], default: str
) -> str:
    raw = default if value is None else _req_str(value, field).casefold()
    if raw not in allowed:
        raise ValidationProblem(f"{field} must be one of {sorted(allowed)}")
    return raw


def _row(row: sqlite3.Row, *, meta: bool = False) -> dict[str, Any]:
    data = dict(row)
    if meta:
        data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _get(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table} row {row_id} not found")
    return row


def _today(today: date | None) -> date:
    return today or date.today()


def _days_away(iso: str, today: date) -> int:
    return (date.fromisoformat(iso) - today).days


def _insert(
    conn: sqlite3.Connection, table: str, fields: dict[str, Any]
) -> int:
    keys = list(fields)
    cur = conn.execute(
        f"INSERT INTO {table} (" + ", ".join(keys) + ", created_at, updated_at) VALUES (" +
        ", ".join(["?"] * len(keys)) + ", " + _SQL_NOW + ", " + _SQL_NOW + ")",
        tuple(fields.values()),
    )
    conn.commit()
    return int(cur.lastrowid)


def _update(
    conn: sqlite3.Connection, table: str, row_id: int, fields: dict[str, Any]
) -> None:
    fields = {**fields, "updated_at": _SQL_NOW}
    conn.execute(
        f"UPDATE {table} SET " + ", ".join(f"{key} = ?" for key in fields) + " WHERE id = ?",
        (*fields.values(), row_id),
    )
    conn.commit()


def _soft_delete(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    _get(conn, table, row_id)
    conn.execute(
        f"UPDATE {table} SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (row_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Contacts
# ---------------------------------------------------------------------------


def _contact_view(row: sqlite3.Row, today: date) -> dict[str, Any]:
    data = _row(row, meta=True)
    cadence = data.get("contact_cadence_days")
    last = data.get("last_contact_on")
    data["overdue_contact"] = bool(
        cadence and (not last or _days_away(last, today) < -int(cadence))
    )
    return data


def contacts(
    conn: sqlite3.Connection,
    *,
    relation: str | None = None,
    q: str | None = None,
    limit: int = 200,
    today: date | None = None,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if relation:
        clauses.append("LOWER(relation) = ?")
        params.append(relation.strip().casefold())
    if q and q.strip():
        clauses.append("(LOWER(name) LIKE ? OR LOWER(email) LIKE ?)")
        pattern = f"%{q.strip().casefold()}%"
        params.extend([pattern, pattern])
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM contacts WHERE " + " AND ".join(clauses) +
        " ORDER BY name COLLATE NOCASE LIMIT ?", params,
    ).fetchall()
    current = _today(today)
    return [_contact_view(row, current) for row in rows]


def _contact_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _req_str(data.get("name"), "name"),
        "relation": _opt_str(data.get("relation"), "relation"),
        "birthday": _date(data.get("birthday"), "birthday"),
        "phone": _opt_str(data.get("phone"), "phone"),
        "email": _opt_str(data.get("email"), "email"),
        "notes": _opt_str(data.get("notes"), "notes"),
        "gift_ideas": _opt_str(data.get("gift_ideas"), "gift_ideas"),
        "last_contact_on": _date(data.get("last_contact_on"), "last_contact_on"),
        "contact_cadence_days": _int(
            data.get("contact_cadence_days"), "contact_cadence_days", minimum=1
        ),
        "source": _req_str(data.get("source", "local"), "source"),
        "external_id": _opt_str(data.get("external_id"), "external_id"),
        "meta_json": _meta(data.get("meta")),
    }


def create_contact(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    row_id = _insert(conn, "contacts", _contact_fields(_require_dict(payload)))
    return _contact_view(_get(conn, "contacts", row_id), date.today())


def update_contact(conn: sqlite3.Connection, contact_id: int, payload: object) -> dict[str, Any]:
    existing = _contact_view(_get(conn, "contacts", contact_id), date.today())
    _update(conn, "contacts", contact_id, _contact_fields({**existing, **_require_dict(payload)}))
    return _contact_view(_get(conn, "contacts", contact_id), date.today())


def delete_contact(conn: sqlite3.Connection, contact_id: int) -> None:
    _soft_delete(conn, "contacts", contact_id)


def contact_interactions(
    conn: sqlite3.Connection, contact_id: int, limit: int = 200
) -> list[dict[str, Any]]:
    _get(conn, "contacts", contact_id)
    rows = conn.execute(
        "SELECT * FROM contact_interactions WHERE contact_id = ? "
        "ORDER BY occurred_on DESC, id DESC LIMIT ?", (contact_id, limit),
    ).fetchall()
    return [_row(row) for row in rows]


def create_interaction(
    conn: sqlite3.Connection, contact_id: int, payload: object
) -> dict[str, Any]:
    _get(conn, "contacts", contact_id)
    data = _require_dict(payload)
    occurred = _date(data.get("occurred_on"), "occurred_on") or date.today().isoformat()
    kind = _enum(data.get("kind"), "kind", INTERACTION_KINDS, "other")
    note = _opt_str(data.get("note"), "note")
    cur = conn.execute(
        "INSERT INTO contact_interactions (contact_id, occurred_on, kind, note) "
        "VALUES (?, ?, ?, ?)", (contact_id, occurred, kind, note),
    )
    # Keep the denormalised last-contact stamp in sync (Phase F acceptance).
    conn.execute(
        "UPDATE contacts SET last_contact_on = ?, updated_at = " + _SQL_NOW +
        " WHERE id = ? AND (last_contact_on IS NULL OR last_contact_on < ?)",
        (occurred, contact_id, occurred),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM contact_interactions WHERE id = ?", (int(cur.lastrowid),)
    ).fetchone()
    return _row(row)


def birthdays(
    conn: sqlite3.Connection, *, days: int = 14, today: date | None = None
) -> list[dict[str, Any]]:
    current = _today(today)
    end = current + timedelta(days=days)
    rows = conn.execute(
        "SELECT * FROM contacts WHERE deleted_at IS NULL AND birthday IS NOT NULL"
    ).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        born = _birth_date(str(row["birthday"]))
        if born is None:
            continue
        for year in (current.year, current.year + 1):
            try:
                upcoming = date(year, born.month, born.day)
            except ValueError:  # 29 Feb in a non-leap year
                upcoming = date(year, 2, 28)
            if current <= upcoming <= end:
                results.append({
                    "contact_id": row["id"],
                    "name": row["name"],
                    "birthday": row["birthday"],
                    "date": upcoming.isoformat(),
                    "days_away": (upcoming - current).days,
                    "age": upcoming.year - born.year if born.year else None,
                })
                break
    return sorted(results, key=lambda item: (item["date"], item["name"]))


def _birth_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    try:
        return date.strptime(value, "%m-%d").replace(year=2000)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------


def documents(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if kind:
        clauses.append("LOWER(kind) = ?")
        params.append(_enum(kind, "kind", DOCUMENT_KINDS, kind).casefold())
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM documents WHERE " + " AND ".join(clauses) +
        " ORDER BY COALESCE(expires_on, '9999-12-31'), title LIMIT ?", params,
    ).fetchall()
    return [_row(row, meta=True) for row in rows]


def _document_fields(
    data: dict[str, Any], allowed_kinds: frozenset[str] | None = None
) -> dict[str, Any]:
    return {
        "kind": _enum(
            data.get("kind"), "kind", allowed_kinds or DOCUMENT_KINDS, "other"
        ),
        "title": _req_str(data.get("title"), "title"),
        "issuer": _opt_str(data.get("issuer"), "issuer"),
        "issued_on": _date(data.get("issued_on"), "issued_on"),
        "expires_on": _date(data.get("expires_on"), "expires_on"),
        "reference": _opt_str(data.get("reference"), "reference"),
        "file_path": _opt_str(data.get("file_path"), "file_path"),
        "notes": _opt_str(data.get("notes"), "notes"),
        "meta_json": _meta(data.get("meta")),
    }


def create_document(
    conn: sqlite3.Connection,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | None = None,
) -> dict[str, Any]:
    row_id = _insert(
        conn, "documents", _document_fields(_require_dict(payload), allowed_kinds)
    )
    return _row(_get(conn, "documents", row_id), meta=True)


def update_document(
    conn: sqlite3.Connection,
    document_id: int,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | None = None,
) -> dict[str, Any]:
    existing = _row(_get(conn, "documents", document_id), meta=True)
    _update(
        conn, "documents", document_id,
        _document_fields({**existing, **_require_dict(payload)}, allowed_kinds),
    )
    return _row(_get(conn, "documents", document_id), meta=True)


def delete_document(conn: sqlite3.Connection, document_id: int) -> None:
    _soft_delete(conn, "documents", document_id)


def expiring_documents(
    conn: sqlite3.Connection, *, days: int = 14, today: date | None = None
) -> list[dict[str, Any]]:
    current = _today(today)
    end = (current + timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT id, title, kind, expires_on FROM documents "
        "WHERE deleted_at IS NULL AND expires_on IS NOT NULL AND expires_on <= ? "
        "ORDER BY expires_on LIMIT 200", (end,),
    ).fetchall()
    return [
        {**_row(row), "days_away": _days_away(row["expires_on"], current)}
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Inventory
# ---------------------------------------------------------------------------


def inventory(
    conn: sqlite3.Connection,
    *,
    category: str | None = None,
    q: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if category:
        clauses.append("LOWER(category) = ?")
        params.append(category.strip().casefold())
    if q and q.strip():
        clauses.append("(LOWER(name) LIKE ? OR LOWER(serial) LIKE ? OR LOWER(location) LIKE ?)")
        pattern = f"%{q.strip().casefold()}%"
        params.extend([pattern, pattern, pattern])
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM inventory_items WHERE " + " AND ".join(clauses) +
        " ORDER BY name COLLATE NOCASE LIMIT ?", params,
    ).fetchall()
    return [_row(row, meta=True) for row in rows]


def _inventory_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _req_str(data.get("name"), "name"),
        "category": _opt_str(data.get("category"), "category"),
        "location": _opt_str(data.get("location"), "location"),
        "serial": _opt_str(data.get("serial"), "serial"),
        "purchased_on": _date(data.get("purchased_on"), "purchased_on"),
        "price_minor": _int(data.get("price_minor"), "price_minor"),
        "currency": _opt_str(data.get("currency"), "currency"),
        "warranty_until": _date(data.get("warranty_until"), "warranty_until"),
        "document_id": _int(data.get("document_id"), "document_id", minimum=1),
        "notes": _opt_str(data.get("notes"), "notes"),
        "meta_json": _meta(data.get("meta")),
    }


def create_inventory(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    row_id = _insert(conn, "inventory_items", _inventory_fields(_require_dict(payload)))
    return _row(_get(conn, "inventory_items", row_id), meta=True)


def update_inventory(
    conn: sqlite3.Connection, item_id: int, payload: object
) -> dict[str, Any]:
    existing = _row(_get(conn, "inventory_items", item_id), meta=True)
    _update(
        conn, "inventory_items", item_id,
        _inventory_fields({**existing, **_require_dict(payload)}),
    )
    return _row(_get(conn, "inventory_items", item_id), meta=True)


def delete_inventory(conn: sqlite3.Connection, item_id: int) -> None:
    _soft_delete(conn, "inventory_items", item_id)


# ---------------------------------------------------------------------------
# Maintenance
# ---------------------------------------------------------------------------


def _maintenance_view(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row, meta=True)
    data["enabled"] = bool(data.get("enabled"))
    return data


def _maintenance_fields(data: dict[str, Any]) -> dict[str, Any]:
    target_type = _enum(
        data.get("target_type"), "target_type", TARGET_TYPES, "other"
    )
    interval = _int(data.get("interval_days"), "interval_days", minimum=1)
    last_done = _date(data.get("last_done_on"), "last_done_on")
    next_due = _date(data.get("next_due_on"), "next_due_on")
    if last_done and interval:
        # Recompute from the last completion (design/10 §10.12 rule).
        next_due = (date.fromisoformat(last_done) + timedelta(days=interval)).isoformat()
    return {
        "target_type": target_type,
        "target_id": _int(data.get("target_id"), "target_id", minimum=1),
        "title": _req_str(data.get("title"), "title"),
        "interval_days": interval,
        "last_done_on": last_done,
        "next_due_on": next_due,
        "notes": _opt_str(data.get("notes"), "notes"),
        "enabled": 1 if _bool(data.get("enabled", True)) else 0,
        "meta_json": _meta(data.get("meta")),
    }


def maintenance(
    conn: sqlite3.Connection,
    *,
    target_type: str | None = None,
    status: str | None = None,
    limit: int = 200,
    today: date | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if target_type:
        clauses.append("LOWER(target_type) = ?")
        params.append(_enum(target_type, "target_type", TARGET_TYPES, target_type).casefold())
    if status == "disabled":
        clauses.append("enabled = 0")
    elif status == "active":
        clauses.append("enabled = 1")
    elif status == "due":
        clauses.append("enabled = 1 AND next_due_on <= ?")
        params.append((_today(today) + timedelta(days=14)).isoformat())
    elif status is not None:
        raise ValidationProblem("status must be one of active|due|disabled")
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM maintenance_rules" + where +
        " ORDER BY COALESCE(next_due_on, '9999-12-31'), title LIMIT ?", params,
    ).fetchall()
    return [_maintenance_view(row) for row in rows]


def create_maintenance(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    row_id = _insert(conn, "maintenance_rules", _maintenance_fields(_require_dict(payload)))
    return _maintenance_view(_get(conn, "maintenance_rules", row_id))


def update_maintenance(
    conn: sqlite3.Connection, rule_id: int, payload: object
) -> dict[str, Any]:
    existing = _maintenance_view(_get(conn, "maintenance_rules", rule_id))
    _update(
        conn, "maintenance_rules", rule_id,
        _maintenance_fields({**existing, **_require_dict(payload)}),
    )
    return _maintenance_view(_get(conn, "maintenance_rules", rule_id))


def delete_maintenance(conn: sqlite3.Connection, rule_id: int) -> None:
    _get(conn, "maintenance_rules", rule_id)
    conn.execute("DELETE FROM maintenance_rules WHERE id = ?", (rule_id,))
    conn.commit()


def maintenance_due(
    conn: sqlite3.Connection, *, days: int = 14, today: date | None = None
) -> list[dict[str, Any]]:
    current = _today(today)
    end = (current + timedelta(days=days)).isoformat()
    rows = conn.execute(
        "SELECT id, title, target_type, target_id, next_due_on FROM maintenance_rules "
        "WHERE enabled = 1 AND next_due_on IS NOT NULL AND next_due_on <= ? "
        "ORDER BY next_due_on LIMIT 200", (end,),
    ).fetchall()
    return [
        {**_row(row), "days_away": _days_away(row["next_due_on"], current)}
        for row in rows
    ]
