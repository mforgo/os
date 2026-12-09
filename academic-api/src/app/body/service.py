"""Body domain logic (design/10 §10.10).

Capture priority is device → form → journal; all three write the same
``measurements`` table with a distinct ``source``. Measurement kinds are
vocabulary-driven, so the API passes the active ``meta.db`` vocabulary and
this module only supplies defaults for bare-connection tests.

Medical records are deliberately not implemented in this phase (D8): the API
returns 404 unless ``OS_MEDICAL_ENABLED`` is explicitly set.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.errors import ConflictError, NotFoundError, ValidationProblem

__all__ = [
    "bulk_measurements",
    "create_measurement",
    "create_medical",
    "create_nutrition",
    "create_workout",
    "delete_measurement",
    "delete_medical",
    "delete_nutrition",
    "delete_workout",
    "foods_search",
    "measurements",
    "medical_records",
    "nutrition_entries",
    "summary",
    "update_medical",
    "update_nutrition",
    "update_workout",
    "workouts",
]

DEFAULT_MEASUREMENT_KINDS = frozenset({
    "sleep", "mood", "energy", "weight", "weight_kg", "steps",
    "resting_hr", "hrv", "blood_pressure", "sleep_hours", "height",
    "body_fat", "vo2max",
})
DEFAULT_WORKOUT_KINDS = frozenset({
    "judo", "run", "bike", "swim", "strength", "walk", "other",
})
MEAL_KINDS = frozenset({"breakfast", "lunch", "dinner", "snack", "other"})
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# Canonical keys used by Today / weekly review. Journal frontmatter uses
# weight_kg and sleep_hours; devices use weight and sleep.
_KIND_ALIASES = {"weight_kg": "weight", "sleep_hours": "sleep"}
_KIND_LABELS = {
    "weight": ("weight_kg", "kg"),
    "sleep": ("sleep_hours", "h"),
    "mood": ("mood", ""),
    "energy": ("energy", ""),
    "steps": ("steps", "count"),
    "resting_hr": ("resting_hr", "bpm"),
    "hrv": ("hrv", "ms"),
    "blood_pressure": ("blood_pressure", "mmHg"),
    "body_fat": ("body_fat", "%"),
    "vo2max": ("vo2max", "ml/kg/min"),
}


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


def _num(value: object, field: str) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationProblem(f"{field} must be a number")
    return float(value)


def _date(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date") from exc


def _timestamp(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be an ISO-8601 timestamp")
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def _list(raw: object, field: str) -> list[Any]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    try:
        parsed = json.loads(str(raw))
    except (ValueError, TypeError):
        raise ValidationProblem(f"{field} must be a list") from None
    return list(parsed) if isinstance(parsed, list) else []


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _get(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table} row {row_id} not found")
    return row


def _measurement_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _workout_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    data["pr"] = _meta_dict(data.pop("pr_json", None))
    return data


def _nutrition_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _check_kind(
    kind: str,
    allowed: frozenset[str] | set[str],
    field: str,
    *,
    aliases: dict[str, str] | None = None,
) -> str:
    value = kind.strip().casefold()
    lowered = {item.casefold() for item in allowed}
    canonical = (aliases or {}).get(value, value)
    if allowed and value not in lowered and canonical not in lowered:
        raise ValidationProblem(f"unknown {field} {kind!r}; add it to the vocabulary first")
    return value


# ---------------------------------------------------------------------------
# Measurements
# ---------------------------------------------------------------------------


def measurements(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if kind:
        canonical = _KIND_ALIASES.get(kind.casefold(), kind.casefold())
        clauses.append("(LOWER(kind) = ? OR LOWER(kind) = ?)")
        params.extend([kind.casefold(), canonical])
    if from_:
        clauses.append("recorded_date >= ?")
        params.append(_date(from_, "from"))
    if to:
        clauses.append("recorded_date <= ?")
        params.append(_date(to, "to"))
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM measurements WHERE " + " AND ".join(clauses) +
        " ORDER BY recorded_date DESC, id DESC LIMIT ?", params,
    ).fetchall()
    return [_measurement_row(row) for row in rows]


def insert_measurement(
    conn: sqlite3.Connection,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | set[str] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Insert one measurement. Returns (row, inserted?) — idempotent by external id."""
    data = _require_dict(payload)
    kind = _check_kind(
        _req_str(data.get("kind"), "kind"),
        allowed_kinds or DEFAULT_MEASUREMENT_KINDS, "measurement kind",
        aliases=_KIND_ALIASES,
    )
    recorded_at = _timestamp(data.get("recorded_at"), "recorded_at")
    recorded_date = _date(data.get("recorded_date"), "recorded_date")
    if recorded_date is None:
        recorded_date = (recorded_at or _utc_now())[:10]
    source = _req_str(data.get("source", "manual"), "source")
    external_id = _opt_str(data.get("external_id"), "external_id")
    value_num = _num(data.get("value_num"), "value_num")
    value_text = _opt_str(data.get("value_text"), "value_text")
    if value_num is None and value_text is None:
        raise ValidationProblem("value_num or value_text is required")

    if external_id:
        existing = conn.execute(
            "SELECT * FROM measurements WHERE source = ? AND external_id = ? AND deleted_at IS NULL",
            (source, external_id),
        ).fetchone()
        if existing is not None:
            return _measurement_row(existing), False

    cur = conn.execute(
        "INSERT INTO measurements (kind, value_num, value_text, unit, recorded_at, recorded_date, "
        "note, meta_json, source, external_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        + _SQL_NOW + ")",
        (kind, value_num, value_text, _opt_str(data.get("unit"), "unit"), recorded_at,
         recorded_date, _opt_str(data.get("note"), "note"), _meta(data.get("meta")),
         source, external_id),
    )
    return _measurement_row(_get(conn, "measurements", int(cur.lastrowid))), True


def create_measurement(
    conn: sqlite3.Connection,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    row, inserted = insert_measurement(conn, payload, allowed_kinds=allowed_kinds)
    conn.commit()
    if not inserted:
        return row
    return _measurement_row(_get(conn, "measurements", int(row["id"])))


def bulk_measurements(
    conn: sqlite3.Connection,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("measurements"), list):
        items = payload["measurements"]
    else:
        raise ValidationProblem("expected a list of measurements")
    results: list[dict[str, Any]] = []
    inserted = 0
    for item in items:
        row, was_inserted = insert_measurement(conn, item, allowed_kinds=allowed_kinds)
        results.append(row)
        inserted += int(was_inserted)
    conn.commit()
    return {"measurements": results, "inserted": inserted,
            "duplicates": len(results) - inserted}


def delete_measurement(conn: sqlite3.Connection, measurement_id: int) -> None:
    _get(conn, "measurements", measurement_id)
    conn.execute(
        "UPDATE measurements SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (measurement_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Workouts
# ---------------------------------------------------------------------------


def workouts(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    kind: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if from_:
        clauses.append("started_at >= ?")
        params.append(_timestamp(from_, "from"))
    if to:
        clauses.append("started_at <= ?")
        params.append(_timestamp(to, "to"))
    if kind:
        clauses.append("LOWER(kind) = ?")
        params.append(kind.casefold())
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM workouts WHERE " + " AND ".join(clauses) +
        " ORDER BY started_at DESC, id DESC LIMIT ?", params,
    ).fetchall()
    return [_workout_row(row) for row in rows]


def _workout_fields(data: dict[str, Any], *, allowed_kinds: frozenset[str] | set[str]) -> dict[str, Any]:
    kind = _check_kind(_req_str(data.get("kind", "other"), "kind"), allowed_kinds, "workout kind")
    started = _timestamp(data.get("started_at"), "started_at")
    ended = _timestamp(data.get("ended_at"), "ended_at")
    duration = _num(data.get("duration_min"), "duration_min")
    if duration is None and started and ended:
        duration = round(
            (datetime.fromisoformat(ended.replace("Z", "+00:00")) -
             datetime.fromisoformat(started.replace("Z", "+00:00"))).total_seconds() / 60, 2
        )
    fields = {
        "kind": kind,
        "title": _opt_str(data.get("title"), "title"),
        "started_at": started,
        "ended_at": ended,
        "duration_min": duration,
        "distance_m": _num(data.get("distance_m"), "distance_m"),
        "avg_hr": _num(data.get("avg_hr"), "avg_hr"),
        "max_hr": _num(data.get("max_hr"), "max_hr"),
        "calories": _num(data.get("calories"), "calories"),
        "rpe": _num(data.get("rpe"), "rpe"),
        "training_load": _num(data.get("training_load"), "training_load"),
        "plan_ref": _opt_str(data.get("plan_ref"), "plan_ref"),
        "pr_json": _meta(data.get("pr")),
        "notes": _opt_str(data.get("notes"), "notes"),
        "meta_json": _meta(data.get("meta")),
        "source": _req_str(data.get("source", "manual"), "source"),
        "external_id": _opt_str(data.get("external_id"), "external_id"),
    }
    digest_source = {key: value for key, value in fields.items() if key != "meta_json"}
    fields["checksum"] = hashlib.sha256(
        json.dumps(digest_source, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    return fields


def create_workout(
    conn: sqlite3.Connection,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    data = _require_dict(payload)
    fields = _workout_fields(data, allowed_kinds=allowed_kinds or DEFAULT_WORKOUT_KINDS)
    if fields["external_id"]:
        existing = conn.execute(
            "SELECT * FROM workouts WHERE source = ? AND external_id = ? AND deleted_at IS NULL",
            (fields["source"], fields["external_id"]),
        ).fetchone()
        if existing is not None:
            return _workout_row(existing)
    keys = list(fields)
    cur = conn.execute(
        f"INSERT INTO workouts ({', '.join(keys)}, created_at, updated_at) VALUES "
        f"({', '.join(['?'] * len(keys))}, {_SQL_NOW}, {_SQL_NOW})",
        tuple(fields.values()),
    )
    conn.commit()
    return _workout_row(_get(conn, "workouts", int(cur.lastrowid)))


def update_workout(
    conn: sqlite3.Connection,
    workout_id: int,
    payload: object,
    *,
    allowed_kinds: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    existing = _workout_row(_get(conn, "workouts", workout_id))
    data = _require_dict(payload)
    merged = {**existing, **data}
    fields = _workout_fields(merged, allowed_kinds=allowed_kinds or DEFAULT_WORKOUT_KINDS)
    fields["updated_at"] = _SQL_NOW
    conn.execute(
        f"UPDATE workouts SET {', '.join(f'{key} = ?' for key in fields)} WHERE id = ?",
        (*fields.values(), workout_id),
    )
    conn.commit()
    return _workout_row(_get(conn, "workouts", workout_id))


def delete_workout(conn: sqlite3.Connection, workout_id: int) -> None:
    _get(conn, "workouts", workout_id)
    conn.execute(
        "UPDATE workouts SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (workout_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Nutrition
# ---------------------------------------------------------------------------


def nutrition_entries(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    meal: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if meal:
        value = meal.strip().casefold()
        if value not in MEAL_KINDS:
            raise ValidationProblem(f"meal must be one of {sorted(MEAL_KINDS)}")
        clauses.append("LOWER(meal) = ?")
        params.append(value)
    if from_:
        clauses.append("eaten_at >= ?")
        params.append(_timestamp(from_, "from"))
    if to:
        clauses.append("eaten_at <= ?")
        params.append(_timestamp(to, "to"))
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM nutrition_entries WHERE " + " AND ".join(clauses) +
        " ORDER BY eaten_at DESC, id DESC LIMIT ?", params,
    ).fetchall()
    return [_nutrition_row(row) for row in rows]


def _nutrition_fields(data: dict[str, Any]) -> dict[str, Any]:
    eaten_at = _timestamp(data.get("eaten_at"), "eaten_at") or _utc_now()
    meal = data.get("meal")
    if meal is not None:
        meal = _req_str(meal, "meal").casefold()
        if meal not in MEAL_KINDS:
            raise ValidationProblem(f"meal must be one of {sorted(MEAL_KINDS)}")
    return {
        "eaten_at": eaten_at,
        "meal": meal,
        "description": _opt_str(data.get("description"), "description"),
        "quantity_g": _num(data.get("quantity_g"), "quantity_g"),
        "kcal": _num(data.get("kcal"), "kcal"),
        "protein_g": _num(data.get("protein_g"), "protein_g"),
        "carbs_g": _num(data.get("carbs_g"), "carbs_g"),
        "fat_g": _num(data.get("fat_g"), "fat_g"),
        "food_ref": _opt_str(data.get("food_ref"), "food_ref"),
        "meta_json": _meta(data.get("meta")),
        "source": _req_str(data.get("source", "manual"), "source"),
        "external_id": _opt_str(data.get("external_id"), "external_id"),
    }


def create_nutrition(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    fields = _nutrition_fields(data)
    if fields["external_id"]:
        existing = conn.execute(
            "SELECT * FROM nutrition_entries WHERE source = ? AND external_id = ? "
            "AND deleted_at IS NULL", (fields["source"], fields["external_id"]),
        ).fetchone()
        if existing is not None:
            return _nutrition_row(existing)
    keys = list(fields)
    cur = conn.execute(
        f"INSERT INTO nutrition_entries ({', '.join(keys)}, created_at) VALUES "
        f"({', '.join(['?'] * len(keys))}, {_SQL_NOW})",
        tuple(fields.values()),
    )
    conn.commit()
    return _nutrition_row(_get(conn, "nutrition_entries", int(cur.lastrowid)))


def update_nutrition(conn: sqlite3.Connection, entry_id: int, payload: object) -> dict[str, Any]:
    existing = _nutrition_row(_get(conn, "nutrition_entries", entry_id))
    fields = _nutrition_fields({**existing, **_require_dict(payload)})
    fields["eaten_at"] = fields["eaten_at"] or existing["eaten_at"]
    conn.execute(
        f"UPDATE nutrition_entries SET {', '.join(f'{key} = ?' for key in fields)} WHERE id = ?",
        (*fields.values(), entry_id),
    )
    conn.commit()
    return _nutrition_row(_get(conn, "nutrition_entries", entry_id))


def delete_nutrition(conn: sqlite3.Connection, entry_id: int) -> None:
    _get(conn, "nutrition_entries", entry_id)
    conn.execute(
        "UPDATE nutrition_entries SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (entry_id,)
    )
    conn.commit()


def foods_search(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict[str, Any]]:
    pattern = f"%{q.strip()}%" if q and q.strip() else "%"
    rows = conn.execute(
        "SELECT * FROM food_cache WHERE LOWER(name) LIKE LOWER(?) OR LOWER(brand) LIKE LOWER(?) "
        "ORDER BY name LIMIT ?", (pattern, pattern, limit),
    ).fetchall()
    return [_row(row) for row in rows]


# ---------------------------------------------------------------------------
# Medical (API-gated; D8)
# ---------------------------------------------------------------------------


def medical_records(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_row(row) for row in conn.execute(
        "SELECT * FROM medical_records WHERE deleted_at IS NULL ORDER BY occurred_on DESC, id DESC"
    ).fetchall()]


def create_medical(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    cur = conn.execute(
        "INSERT INTO medical_records (kind, title, provider, occurred_on, notes, document_path, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, " + _SQL_NOW + ")",
        (
            _req_str(data.get("kind", "other"), "kind"),
            _opt_str(data.get("title"), "title"),
            _opt_str(data.get("provider"), "provider"),
            _date(data.get("occurred_on"), "occurred_on"),
            _opt_str(data.get("notes"), "notes"),
            _opt_str(data.get("document_path"), "document_path"),
        ),
    )
    conn.commit()
    return _row(_get(conn, "medical_records", int(cur.lastrowid)))


def update_medical(conn: sqlite3.Connection, record_id: int, payload: object) -> dict[str, Any]:
    _get(conn, "medical_records", record_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("kind", "title", "provider", "notes", "document_path"):
        if key in data:
            fields[key] = data[key] if key == "kind" else _opt_str(data[key], key)
    if "occurred_on" in data:
        fields["occurred_on"] = _date(data["occurred_on"], "occurred_on")
    if fields:
        conn.execute(
            f"UPDATE medical_records SET {', '.join(f'{key} = ?' for key in fields)} WHERE id = ?",
            (*fields.values(), record_id),
        )
        conn.commit()
    return _row(_get(conn, "medical_records", record_id))


def delete_medical(conn: sqlite3.Connection, record_id: int) -> None:
    _get(conn, "medical_records", record_id)
    conn.execute(
        "UPDATE medical_records SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (record_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Derived summary
# ---------------------------------------------------------------------------


def _period(period: str, anchor: str) -> tuple[str, str]:
    day = date.fromisoformat(_date(anchor, "date") or date.today().isoformat())
    if period == "day":
        return day.isoformat(), day.isoformat()
    if period == "week":
        start = day - timedelta(days=day.weekday())
        return start.isoformat(), (start + timedelta(days=6)).isoformat()
    if period == "month":
        last = calendar.monthrange(day.year, day.month)[1]
        return f"{day.year}-{day.month:02d}-01", f"{day.year}-{day.month:02d}-{last:02d}"
    raise ValidationProblem("period must be day, week or month")


def summary(conn: sqlite3.Connection, period: str = "week", anchor: str | None = None) -> dict[str, Any]:
    start, end = _period(period, anchor or "")
    rows = conn.execute(
        "SELECT kind, value_num, unit, recorded_date FROM measurements "
        "WHERE deleted_at IS NULL AND recorded_date BETWEEN ? AND ? "
        "ORDER BY recorded_date, id", (start, end),
    ).fetchall()
    grouped: dict[str, list[float]] = defaultdict(list)
    latest: dict[str, tuple[str, float, str | None]] = {}
    units: dict[str, str | None] = {}
    for row in rows:
        raw_kind = row["kind"].casefold()
        canonical = _KIND_ALIASES.get(raw_kind, raw_kind)
        if row["value_num"] is None:
            continue
        value = float(row["value_num"])
        grouped[canonical].append(value)
        units[canonical] = row["unit"]
        if canonical not in latest or row["recorded_date"] >= latest[canonical][0]:
            latest[canonical] = (row["recorded_date"], value, row["unit"])

    measurement_summary: dict[str, Any] = {}
    for canonical in sorted(set(grouped) | set(_KIND_LABELS)):
        key, default_unit = _KIND_LABELS.get(canonical, (canonical, ""))
        values = grouped.get(canonical, [])
        last = latest.get(canonical)
        measurement_summary[key] = {
            "latest": round(last[1], 2) if last else None,
            "latest_date": last[0] if last else None,
            "avg": round(sum(values) / len(values), 2) if values else None,
            "min": round(min(values), 2) if values else None,
            "max": round(max(values), 2) if values else None,
            "samples": len(values),
            "unit": (last[2] if last and last[2] else units.get(canonical)) or default_unit,
        }

    workout_rows = conn.execute(
        "SELECT kind, duration_min, distance_m, training_load FROM workouts "
        "WHERE deleted_at IS NULL AND substr(started_at, 1, 10) BETWEEN ? AND ?",
        (start, end),
    ).fetchall()
    by_kind: dict[str, dict[str, float]] = defaultdict(
        lambda: {"count": 0, "duration_min": 0.0, "training_load": 0.0}
    )
    for row in workout_rows:
        item = by_kind[row["kind"]]
        item["count"] += 1
        item["duration_min"] += float(row["duration_min"] or 0)
        item["training_load"] += float(row["training_load"] or 0)
    workout_summary = {
        "count": len(workout_rows),
        "duration_min": round(sum(float(r["duration_min"] or 0) for r in workout_rows), 2),
        "distance_m": round(sum(float(r["distance_m"] or 0) for r in workout_rows), 2),
        "training_load": round(sum(float(r["training_load"] or 0) for r in workout_rows), 2),
        "by_kind": [
            {"kind": kind, **{key: round(value, 2) for key, value in values.items()}}
            for kind, values in sorted(by_kind.items())
        ],
    }

    nutrition_rows = conn.execute(
        "SELECT kcal, protein_g, carbs_g, fat_g FROM nutrition_entries "
        "WHERE deleted_at IS NULL AND substr(eaten_at, 1, 10) BETWEEN ? AND ?",
        (start, end),
    ).fetchall()
    nutrition_summary = {
        "entries": len(nutrition_rows),
        "kcal": round(sum(float(r["kcal"] or 0) for r in nutrition_rows), 2),
        "protein_g": round(sum(float(r["protein_g"] or 0) for r in nutrition_rows), 2),
        "carbs_g": round(sum(float(r["carbs_g"] or 0) for r in nutrition_rows), 2),
        "fat_g": round(sum(float(r["fat_g"] or 0) for r in nutrition_rows), 2),
    }

    return {
        "period": period,
        "from": start,
        "to": end,
        "measurements": measurement_summary,
        "workouts": workout_summary,
        "nutrition": nutrition_summary,
    }
