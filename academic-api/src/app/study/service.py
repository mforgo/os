"""Study-overview domain logic.

Derives per-course progress from three evidence families:

- ``recodex``: best submission per assignment plus the assignment test counters
  (read directly from ``assignments`` / ``submissions_recodex``),
- ``gsheet`` / ``pdf``: a cached ``course_progress`` row written by the explicit
  refresh endpoint,
- ``manual``: ``study_entries`` (assessments, absences, exams).

Thresholds are data, not code: the latest ``course_requirements`` row per
``(course_id, component)`` — ordered by ``effective_from DESC, id DESC`` — is
the rule applied. The functions here take an open ``sqlite3.Connection`` and
never touch Flask, so they stay unit-testable and reusable outside a request.
"""

from __future__ import annotations

import importlib
import json
import math
import sqlite3
from datetime import datetime, timezone
from typing import Any

from app.errors import NotFoundError, ValidationProblem

__all__ = [
    "COMPONENT_ORDER",
    "ENTRY_KINDS",
    "add_entry",
    "build_overview",
    "complete_item",
    "delete_entry",
    "refresh_courses",
    "study_items",
    "update_requirements",
    "utc_now",
]

#: Canonical component order used in every course payload.
COMPONENT_ORDER: tuple[str, ...] = (
    "points",
    "assignments_passed",
    "assessment",
    "attendance",
    "exam",
)

#: Manual-entry kinds accepted by ``POST /study/courses/{id}/entries``.
ENTRY_KINDS: frozenset[str] = frozenset({"assessment", "absence", "exam", "points"})

#: Entry kind → component it contributes evidence to.
_ENTRY_COMPONENT: dict[str, str] = {
    "assessment": "assessment",
    "absence": "attendance",
    "exam": "exam",
    "points": "points",
}

#: Default rule version when a course/component has no requirement yet.
DEFAULT_RULE_VERSION = "2026-27"

_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


# ---------------------------------------------------------------------------
# Small value helpers
# ---------------------------------------------------------------------------


def utc_now() -> str:
    """Current UTC timestamp in the API's ``...Z`` shape."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _number(value: object) -> int | float | None:
    """Coerce a stored/API value to a finite JSON number (or ``None``).

    Integral floats collapse to ``int`` so payloads read naturally
    (``70`` instead of ``70.0``). Booleans are not numbers here.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        as_float = float(value)
    elif isinstance(value, str):
        try:
            as_float = float(value)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(as_float):
        return None
    return int(as_float) if as_float.is_integer() else as_float


def _optional_str(value: object, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ValidationProblem(f"{field} must be a string or null")


def _validated_number(value: object, field: str) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationProblem(f"{field} must be a number or null")
    if not math.isfinite(float(value)):
        raise ValidationProblem(f"{field} must be finite")
    return _number(value)


def _json_load(text: object, default: Any) -> Any:
    if not isinstance(text, str) or not text:
        return default
    try:
        loaded = json.loads(text)
    except (TypeError, ValueError):
        return default
    return loaded


def _json_safe(value: Any) -> Any:
    """Recursively make ``value`` JSON-serializable without NaN/Infinity."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def _json_dump(value: Any) -> str:
    return json.dumps(_json_safe(value), ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------------------
# Requirements
# ---------------------------------------------------------------------------


def _latest_requirements(
    conn: sqlite3.Connection, course_id: int
) -> dict[str, dict[str, Any]]:
    """Latest requirement per component (``effective_from DESC, id DESC``)."""
    rows = conn.execute(
        "SELECT * FROM course_requirements WHERE course_id = ? "
        "ORDER BY effective_from DESC, id DESC",
        (course_id,),
    ).fetchall()
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        component = str(row["component"])
        if component in latest:
            continue
        latest[component] = {
            "id": int(row["id"]),
            "component": component,
            "target": _number(row["target"]),
            "config": _json_load(row["config_json"], {}),
            "rule_version": str(row["rule_version"]),
            "effective_from": row["effective_from"],
        }
    return latest


def _default_rule_version(latest: dict[str, dict[str, Any]]) -> str:
    if not latest:
        return DEFAULT_RULE_VERSION
    best = max(
        latest.values(),
        key=lambda req: (req["effective_from"] or "", req["id"]),
    )
    return str(best["rule_version"]) or DEFAULT_RULE_VERSION


def _require_course(conn: sqlite3.Connection, course_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"course {course_id} not found")
    return row


# ---------------------------------------------------------------------------
# Entries
# ---------------------------------------------------------------------------


def _entry_dict(row: sqlite3.Row) -> dict[str, Any]:
    passed = row["passed"]
    return {
        "id": int(row["id"]),
        "course_id": int(row["course_id"]),
        "kind": str(row["kind"]),
        "name": row["name"],
        "score": _number(row["score"]),
        "max_score": _number(row["max_score"]),
        "passed": None if passed is None else bool(passed),
        "occurred_at": row["occurred_at"],
        "note": row["note"],
    }


def _load_entries(conn: sqlite3.Connection, course_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM study_entries WHERE course_id = ? "
        "ORDER BY occurred_at IS NULL, occurred_at, id",
        (course_id,),
    ).fetchall()
    return [_entry_dict(row) for row in rows]


def add_entry(
    conn: sqlite3.Connection, course_id: int, payload: object
) -> dict[str, Any]:
    """Validate and insert one manual entry; returns the stored row."""
    _ = _require_course(conn, course_id)
    if not isinstance(payload, dict):
        raise ValidationProblem("JSON body must be an object")

    kind = payload.get("kind")
    if not isinstance(kind, str) or kind not in ENTRY_KINDS:
        raise ValidationProblem(
            "kind must be one of: " + ", ".join(sorted(ENTRY_KINDS))
        )
    name = _optional_str(payload.get("name"), "name")
    score = _validated_number(payload.get("score"), "score")
    max_score = _validated_number(payload.get("max_score"), "max_score")
    passed = payload.get("passed")
    if passed is not None and not isinstance(passed, bool):
        raise ValidationProblem("passed must be a boolean or null")
    occurred_at = _optional_str(payload.get("occurred_at"), "occurred_at")
    note = _optional_str(payload.get("note"), "note")

    with conn:
        cur = conn.execute(
            "INSERT INTO study_entries "
            "(course_id, kind, name, score, max_score, passed, occurred_at, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                course_id,
                kind,
                name,
                score,
                max_score,
                None if passed is None else int(passed),
                occurred_at,
                note,
            ),
        )
    entry_id = cur.lastrowid
    if entry_id is None:  # pragma: no cover - SQLite always returns one
        raise NotFoundError("entry could not be created")
    row = conn.execute(
        "SELECT * FROM study_entries WHERE id = ?", (int(entry_id),)
    ).fetchone()
    if row is None:  # pragma: no cover - defensive
        raise NotFoundError("entry could not be created")
    return _entry_dict(row)


def delete_entry(conn: sqlite3.Connection, entry_id: int) -> None:
    row = conn.execute(
        "SELECT id FROM study_entries WHERE id = ?", (entry_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"entry {entry_id} not found")
    with conn:
        conn.execute("DELETE FROM study_entries WHERE id = ?", (entry_id,))


def update_requirements(
    conn: sqlite3.Connection, course_id: int, payload: object
) -> dict[str, Any]:
    """Upsert requirements on ``(course_id, component, rule_version)``."""
    _ = _require_course(conn, course_id)
    if not isinstance(payload, dict):
        raise ValidationProblem("JSON body must be an object")
    raw = payload.get("requirements")
    if not isinstance(raw, list):
        raise ValidationProblem("requirements must be a list")

    latest = _latest_requirements(conn, course_id)
    fallback_rule_version = _default_rule_version(latest)
    normalized: list[dict[str, Any]] = []

    with conn:
        for item in raw:
            if not isinstance(item, dict):
                raise ValidationProblem("each requirement must be an object")
            component = item.get("component")
            if component not in COMPONENT_ORDER:
                raise ValidationProblem(
                    "component must be one of: " + ", ".join(COMPONENT_ORDER)
                )
            target = _validated_number(item.get("target"), "target")
            config = item.get("config")
            if config is None:
                config = {}
            if not isinstance(config, dict):
                raise ValidationProblem("config must be an object")
            config = _json_safe(config)

            rule_version = item.get("rule_version")
            if rule_version is None:
                existing = latest.get(component)
                rule_version = (
                    existing["rule_version"] if existing else fallback_rule_version
                )
            if not isinstance(rule_version, str) or not rule_version:
                raise ValidationProblem("rule_version must be a non-empty string")

            existing_row = conn.execute(
                "SELECT id FROM course_requirements "
                "WHERE course_id = ? AND component = ? AND rule_version = ?",
                (course_id, component, rule_version),
            ).fetchone()
            if existing_row is not None:
                conn.execute(
                    "UPDATE course_requirements SET target = ?, config_json = ?, "
                    "updated_at = " + _SQL_NOW + " WHERE id = ?",
                    (target, _json_dump(config), int(existing_row["id"])),
                )
            else:
                conn.execute(
                    "INSERT INTO course_requirements "
                    "(course_id, component, target, config_json, rule_version, "
                    "effective_from) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        course_id,
                        component,
                        target,
                        _json_dump(config),
                        rule_version,
                        _today(),
                    ),
                )
            normalized.append(
                {
                    "component": component,
                    "target": target,
                    "config": config,
                    "rule_version": rule_version,
                }
            )

    return {"requirements": normalized}


# ---------------------------------------------------------------------------
# Status rules
# ---------------------------------------------------------------------------


def _points_status(current: object, required: object) -> str:
    current_num = _number(current)
    required_num = _number(required)
    if current_num is None or required_num is None:
        return "unknown"
    return "ok" if current_num >= required_num else "at_risk"


def _attendance_status(
    current: object, target: object, maximum: object
) -> str:
    current_num = _number(current)
    target_num = _number(target)
    maximum_num = _number(maximum)
    if current_num is None or target_num is None:
        return "unknown"
    if current_num <= target_num:
        return "ok"
    if maximum_num is not None and current_num <= maximum_num:
        return "at_risk"
    return "failed"


def _overall_status(components: list[dict[str, Any]]) -> str:
    statuses = [str(component["status"]) for component in components]
    if not statuses:
        return "unknown"
    if "failed" in statuses:
        return "failed"
    if "at_risk" in statuses:
        return "at_risk"
    if all(status == "unknown" for status in statuses):
        return "unknown"
    return "ok"


# ---------------------------------------------------------------------------
# ReCodEx evidence
# ---------------------------------------------------------------------------


def _best_submissions(conn: sqlite3.Connection, course_id: int) -> dict[int, dict[str, Any]]:
    """Best submission per assignment (max awarded points incl. bonus)."""
    rows = conn.execute(
        "SELECT s.assignment_id, s.points_awarded, s.bonus_points, s.tests_total, "
        "s.tests_passed, s.verdict "
        "FROM submissions_recodex s "
        "JOIN assignments a ON a.id = s.assignment_id "
        "WHERE a.course_id = ?",
        (course_id,),
    ).fetchall()
    best: dict[int, dict[str, Any]] = {}
    best_key: dict[int, tuple[float, float]] = {}
    for row in rows:
        assignment_id = int(row["assignment_id"])
        points = _number(row["points_awarded"])
        bonus = _number(row["bonus_points"])
        total = _total_points(points, bonus)
        tests_passed = _number(row["tests_passed"])
        key = (
            float(total) if total is not None else 0.0,
            float(tests_passed) if tests_passed is not None else 0.0,
        )
        if assignment_id not in best or key > best_key[assignment_id]:
            best_key[assignment_id] = key
            best[assignment_id] = {
                "points": points,
                "bonus_points": bonus,
                "total_points": total,
                "tests_total": _number(row["tests_total"]),
                "tests_passed": tests_passed,
                "verdict": row["verdict"],
            }
    return best


def _total_points(points: object, bonus: object) -> int | float | None:
    """Awarded points plus teacher bonus; ``None`` only when both are absent."""
    base = _number(points)
    extra = _number(bonus)
    if base is None and extra is None:
        return None
    return _number((base or 0) + (extra or 0))


def _assignment_status(assignment: dict[str, Any]) -> str:
    points = _number(assignment["total_points"])
    maximum = _number(assignment["max_points"])
    tests_total = _number(assignment["tests_total"])
    tests_passed = _number(assignment["tests_passed"])
    if (
        points is not None
        and maximum is not None
        and points >= maximum
    ) or (
        tests_total is not None
        and tests_total > 0
        and tests_passed is not None
        and tests_passed == tests_total
    ):
        return "ok"
    if points is not None and points > 0:
        return "at_risk"
    return "unknown"


def _recodex_progress(
    conn: sqlite3.Connection, course_id: int, config: dict[str, Any]
) -> dict[str, Any]:
    exclude_demo = bool(config.get("exclude_demo", False))
    require_all_tests = bool(config.get("require_all_tests", False))

    rows = conn.execute(
        "SELECT id, title, due_at, max_points, is_bonus, is_demo FROM assignments "
        "WHERE course_id = ? ORDER BY due_at IS NULL, due_at, title",
        (course_id,),
    ).fetchall()
    best = _best_submissions(conn, course_id)

    assignments: list[dict[str, Any]] = []
    included: list[dict[str, Any]] = []
    for row in rows:
        assignment_id = int(row["id"])
        submission = best.get(assignment_id, {})
        assignment = {
            "id": assignment_id,
            "title": str(row["title"]),
            "due_at": row["due_at"],
            "max_points": _number(row["max_points"]),
            "points": submission.get("points"),
            "bonus_points": submission.get("bonus_points"),
            "total_points": submission.get("total_points"),
            "is_bonus": bool(row["is_bonus"]),
            "tests_passed": submission.get("tests_passed"),
            "tests_total": submission.get("tests_total"),
            "verdict": submission.get("verdict"),
        }
        assignment["status"] = _assignment_status(assignment)
        assignments.append(assignment)

        is_demo = bool(row["is_demo"])
        # A one-point bonus task is not a demo even if an older sync inferred
        # that from its low cap (``is_demo`` is sticky in the assignments row).
        if exclude_demo and is_demo and not assignment["is_bonus"]:
            continue
        included.append(assignment)

    points_current = sum(
        _number(assignment["total_points"]) or 0 for assignment in included
    )
    # Bonus assignments (and per-solution bonus points) add to the earned
    # total without raising the course's available maximum.
    maximum = sum(
        _number(assignment["max_points"]) or 0
        for assignment in included
        if not assignment["is_bonus"]
    )
    passed = 0
    for assignment in included:
        tests_total = _number(assignment["tests_total"])
        tests_passed = _number(assignment["tests_passed"])
        if tests_total is None or tests_total <= 0 or tests_passed is None:
            continue
        if require_all_tests:
            if tests_passed == tests_total:
                passed += 1
        elif tests_passed > 0:
            passed += 1

    return {
        "assignments": assignments,
        "points": _number(points_current),
        "maximum": _number(maximum),
        "passed": passed,
        "included_count": len(included),
    }


# ---------------------------------------------------------------------------
# Cached progress
# ---------------------------------------------------------------------------


def _course_progress(
    conn: sqlite3.Connection, course_id: int, component: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM course_progress WHERE course_id = ? AND component = ?",
        (course_id, component),
    ).fetchone()


def _course_refreshed_at(conn: sqlite3.Connection, course_id: int) -> str | None:
    row = conn.execute(
        "SELECT MAX(fetched_at) AS refreshed_at FROM course_progress "
        "WHERE course_id = ? AND fetched_at IS NOT NULL",
        (course_id,),
    ).fetchone()
    if row is None:
        return None
    value = row["refreshed_at"]
    return str(value) if value is not None else None


def _progress_component(
    conn: sqlite3.Connection,
    course_id: int,
    target: object,
) -> dict[str, Any]:
    row = _course_progress(conn, course_id, "points")
    if row is None:
        return {
            "component": "points",
            "current": None,
            "required": _number(target),
            "maximum": None,
            "status": "unknown",
            "detail": {"message": "refresh required"},
        }
    required = _number(target)
    if required is None:
        required = _number(row["required"])
    current = _number(row["current"])
    maximum = _number(row["maximum"])
    detail = _json_load(row["detail_json"], {})
    return {
        "component": "points",
        "current": current,
        "required": required,
        "maximum": maximum,
        "status": _points_status(current, required),
        "detail": detail if isinstance(detail, dict) else {},
    }


# ---------------------------------------------------------------------------
# Component assembly
# ---------------------------------------------------------------------------


def _build_component(
    conn: sqlite3.Connection,
    course_id: int,
    name: str,
    requirement: dict[str, Any] | None,
    entries: list[dict[str, Any]],
    source: str,
    recodex: dict[str, Any],
) -> dict[str, Any]:
    target = requirement["target"] if requirement is not None else None
    config = requirement["config"] if requirement is not None else {}
    if not isinstance(config, dict):
        config = {}

    if name == "points":
        if source == "recodex":
            current = recodex["points"]
            maximum = recodex["maximum"]
            return {
                "component": name,
                "current": current,
                "required": target,
                "maximum": maximum,
                "status": _points_status(current, target),
                "detail": {},
            }
        if source in ("gsheet", "pdf"):
            return _progress_component(conn, course_id, target)
        point_entries = [entry for entry in entries if entry["kind"] == "points"]
        if point_entries:
            current = sum(_number(entry["score"]) or 0 for entry in point_entries)
            maximum = sum(
                _number(entry["max_score"]) or 0 for entry in point_entries
            )
            return {
                "component": name,
                "current": _number(current),
                "required": target,
                "maximum": _number(maximum) if maximum else None,
                "status": _points_status(current, target),
                "detail": {},
            }
        progress = _progress_component(conn, course_id, target)
        if progress["detail"].get("message") != "refresh required":
            return progress
        return {
            "component": name,
            "current": None,
            "required": target,
            "maximum": None,
            "status": "unknown",
            "detail": {},
        }

    if name == "assignments_passed":
        if source != "recodex":
            return {
                "component": name,
                "current": None,
                "required": target,
                "maximum": None,
                "status": "unknown",
                "detail": {},
            }
        current = recodex["passed"]
        return {
            "component": name,
            "current": current,
            "required": target,
            "maximum": recodex["included_count"],
            "status": _points_status(current, target),
            "detail": {},
        }

    if name == "assessment":
        current = sum(
            1
            for entry in entries
            if entry["kind"] == "assessment" and entry["passed"] is True
        )
        return {
            "component": name,
            "current": current,
            "required": target,
            "maximum": None,
            "status": _points_status(current, target),
            "detail": {},
        }

    if name == "attendance":
        current = sum(1 for entry in entries if entry["kind"] == "absence")
        max_total = _number(config.get("max_total"))
        max_makeups = _number(config.get("max_makeups")) or 0
        if max_total is None and target is not None:
            max_total = _number(target + max_makeups)
        return {
            "component": name,
            "current": current,
            "required": target,
            "maximum": max_total,
            "status": _attendance_status(current, target, max_total),
            "detail": {},
        }

    # exam
    passed = any(
        entry["kind"] == "exam" and entry["passed"] is True for entry in entries
    )
    if requirement is None:
        status = "unknown"
    else:
        status = "ok" if passed else "unknown"
    return {
        "component": name,
        "current": 1 if passed else 0,
        "required": target,
        "maximum": 1,
        "status": status,
        "detail": {},
    }


def _build_course(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    course_id = int(row["id"])
    source = str(row["source"] or "manual")
    requirements = _latest_requirements(conn, course_id)
    entries = _load_entries(conn, course_id)

    points_config = requirements.get("points", {}).get("config", {})
    if not isinstance(points_config, dict):
        points_config = {}
    recodex = _recodex_progress(conn, course_id, points_config)

    names = set(requirements)
    names.update(
        _ENTRY_COMPONENT[entry["kind"]]
        for entry in entries
        if entry["kind"] in _ENTRY_COMPONENT
    )
    if source == "recodex":
        names.update(("points", "assignments_passed"))
    elif source in ("gsheet", "pdf"):
        names.add("points")

    components = [
        _build_component(
            conn,
            course_id,
            name,
            requirements.get(name),
            entries,
            source,
            recodex,
        )
        for name in COMPONENT_ORDER
        if name in names
    ]

    return {
        "id": course_id,
        "code": str(row["code"]),
        "name": str(row["name"] or ""),
        "semester": row["semester"],
        "source": source,
        "exam_required": bool(row["exam_required"]),
        "status": _overall_status(components),
        "components": components,
        "assignments": recodex["assignments"] if source == "recodex" else [],
        "entries": entries,
        "refreshed_at": _course_refreshed_at(conn, course_id),
        "detail": {},
    }


# ---------------------------------------------------------------------------
# Imported SIS grades
# ---------------------------------------------------------------------------


def _grade_value(value: object) -> int | float | str | None:
    """Normalize a stored ``grade_value`` (number, numeric string, or letter)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, str):
        try:
            float(value)
        except ValueError:
            return value
        return _number(value)
    return str(value)


def _grade_dict(row: sqlite3.Row) -> dict[str, Any]:
    recognized = row["recognized"]
    passed = row["passed"]
    return {
        "id": int(row["id"]),
        "course_code": row["course_code"],
        "course_name": row["course_name"],
        "semester": row["semester"],
        "control_type": row["control_type"],
        "grade_value": _grade_value(row["grade_value"]),
        "credits": _number(row["credits"]),
        "recognized": None if recognized is None else bool(recognized),
        "attempt": row["attempt"],
        "passed": None if passed is None else bool(passed),
        "imported_at": row["imported_at"],
        "source": row["source"],
        "checksum": row["checksum"],
        "parsed_at": row["parsed_at"],
    }


def _course_key(grade: dict[str, Any]) -> str | None:
    code = grade["course_code"]
    return code if isinstance(code, str) and code else None


def _grades_overview(
    conn: sqlite3.Connection,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Aggregate ``sis_grades`` into a study-wide summary plus normalized rows."""
    rows = conn.execute(
        "SELECT * FROM sis_grades "
        "ORDER BY (semester IS NULL), semester DESC, course_code, id"
    ).fetchall()
    grades = [_grade_dict(row) for row in rows]

    max_credits: dict[str, float] = {}
    earned: set[str] = set()
    attempted: set[str] = set()
    recognized_courses: set[str] = set()
    passed_status: dict[str, dict[str, bool]] = {}
    graded_courses: set[str] = set()
    weighted_sum = 0.0
    weighted_credits = 0.0

    for grade in grades:
        code = _course_key(grade)
        credits = grade["credits"]
        recognized = grade["recognized"]
        passed = grade["passed"]

        if code is not None:
            attempted.add(code)
            if credits is not None:
                previous = max_credits.get(code)
                if previous is None or credits > previous:
                    max_credits[code] = float(credits)
            if passed is True or recognized is True:
                earned.add(code)
            if recognized is True:
                recognized_courses.add(code)
            status = passed_status.setdefault(
                code, {"has_passed": False, "has_failed": False}
            )
            if passed is True:
                status["has_passed"] = True
            elif passed is False:
                status["has_failed"] = True

        grade_value = grade["grade_value"]
        control_type = grade["control_type"]
        if (
            isinstance(grade_value, (int, float))
            and not isinstance(grade_value, bool)
            and 1 <= grade_value <= 4
            and credits is not None
            and credits > 0
            and recognized is False
            and isinstance(control_type, str)
            and control_type
        ):
            weighted_sum += float(grade_value) * float(credits)
            weighted_credits += float(credits)
            if code is not None:
                graded_courses.add(code)

    credits_earned = sum(max_credits.get(code, 0.0) for code in earned)
    credits_attempted = sum(max_credits.get(code, 0.0) for code in attempted)
    weighted_average = (
        weighted_sum / weighted_credits if weighted_credits > 0 else None
    )
    failed_courses = sum(
        1
        for status in passed_status.values()
        if status["has_failed"] and not status["has_passed"]
    )

    summary = {
        "credits_earned": _number(credits_earned),
        "credits_attempted": _number(credits_attempted),
        "weighted_average": _number(weighted_average),
        "graded_courses": len(graded_courses),
        "failed_courses": failed_courses,
        "recognized_courses": len(recognized_courses),
    }
    return summary, grades


def build_overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return the full study overview payload for every course."""
    rows = conn.execute("SELECT * FROM courses ORDER BY id").fetchall()
    summary, grades = _grades_overview(conn)
    return {
        "generated_at": utc_now(),
        "summary": summary,
        "grades": grades,
        "courses": [_build_course(conn, row) for row in rows],
    }


# ---------------------------------------------------------------------------
# Refresh (explicit pull of gsheet/pdf sources)
# ---------------------------------------------------------------------------


def _result_field(result: object, name: str, default: Any = None) -> Any:
    if isinstance(result, dict):
        return result.get(name, default)
    return getattr(result, name, default)


def _resolve_courses_config(config_module: object) -> object:
    """Resolve env-aware ``CoursesConfig`` while keeping module injection testable."""
    config_class = getattr(config_module, "CoursesConfig", None)
    from_env = getattr(config_class, "from_env", None)
    if callable(from_env):
        return from_env()
    return config_module


def _source_url(config: object, source: str) -> str:
    if source == "gsheet":
        candidates = (
            "LINEAR_ALGEBRA_SHEET_URL",
            "GSHEET_URL",
            "linear_algebra_sheet_url",
            "DEFAULT_LINEAR_ALGEBRA_SHEET_URL",
        )
    else:
        candidates = (
            "DISCRETE_MATHS_PDF_URL",
            "PDF_URL",
            "discrete_maths_pdf_url",
            "DEFAULT_DISCRETE_MATHS_PDF_URL",
        )
    for attribute in candidates:
        value = getattr(config, attribute, None)
        if isinstance(value, str) and value.strip():
            return value
    raise ValueError(f"{source} source URL is not configured")


def _study_identity(
    config_module: object, resolved_config: object, fallback: object
) -> str:
    """Resolve identity from injected module, env-aware config, or the course row."""
    for config in (config_module, resolved_config):
        value = getattr(config, "STUDY_IDENTITY", None)
        if not isinstance(value, str) or not value:
            value = getattr(config, "study_identity", None)
        if isinstance(value, str) and value.strip():
            return value
    value = getattr(config_module, "DEFAULT_STUDY_IDENTITY", None)
    if isinstance(value, str) and value.strip():
        return value
    return fallback if isinstance(fallback, str) and fallback else ""


def _int_config(value: object, default: int) -> int:
    number = _number(value)
    return int(number) if number is not None else default


def _upsert_progress(
    conn: sqlite3.Connection,
    course_id: int,
    *,
    current: object,
    required: object,
    maximum: object,
    status: str,
    detail: object,
    source: str,
    checksum: object,
    fetched_at: str,
) -> None:
    conn.execute(
        "INSERT INTO course_progress "
        "(course_id, component, current, required, maximum, status, detail_json, "
        "source, checksum, fetched_at, updated_at) "
        "VALUES (?, 'points', ?, ?, ?, ?, ?, ?, ?, ?, " + _SQL_NOW + ") "
        "ON CONFLICT(course_id, component) DO UPDATE SET "
        "current = excluded.current, required = excluded.required, "
        "maximum = excluded.maximum, status = excluded.status, "
        "detail_json = excluded.detail_json, source = excluded.source, "
        "checksum = excluded.checksum, fetched_at = excluded.fetched_at, "
        "updated_at = excluded.updated_at",
        (
            course_id,
            _number(current),
            _number(required),
            _number(maximum),
            status,
            _json_dump(detail if isinstance(detail, dict) else {}),
            source,
            checksum if isinstance(checksum, str) else None,
            fetched_at,
        ),
    )


def refresh_courses(conn: sqlite3.Connection) -> dict[str, Any]:
    """Re-pull ``gsheet``/``pdf`` courses; never fail the whole request.

    ReCodEx and manual courses need no network and are reported as recomputed.
    Each external course is isolated: an exception is recorded per course and
    the request answers ``partial`` (some sources failed) or ``error`` (every
    attempted source failed) instead of a 500.
    """
    rows = conn.execute("SELECT * FROM courses ORDER BY id").fetchall()
    now = utc_now()
    courses: list[dict[str, Any]] = []
    errors: list[str] = []
    attempted = 0
    failed = 0
    config_module: object | None = None
    sources_module: object | None = None
    courses_config: object | None = None

    for row in rows:
        course_id = int(row["id"])
        source = str(row["source"] or "manual")
        if source not in ("gsheet", "pdf"):
            courses.append(
                {
                    "id": course_id,
                    "source": source,
                    "status": "ok",
                    "message": None,
                }
            )
            continue

        attempted += 1
        try:
            if config_module is None or sources_module is None:
                config_module = importlib.import_module("mffkit.courses.config")
                sources_module = importlib.import_module("mffkit.courses.sources")
                courses_config = _resolve_courses_config(config_module)

            requirement = _latest_requirements(conn, course_id).get("points")
            config = requirement["config"] if requirement else {}
            if not isinstance(config, dict):
                config = {}
            required = requirement["target"] if requirement else None
            url = _source_url(courses_config, source)
            identity = _study_identity(config_module, courses_config, row["identity_key"])

            if source == "gsheet":
                fetch_gsheet_points = getattr(sources_module, "fetch_gsheet_points")
                result = fetch_gsheet_points(
                    url,
                    identity,
                    drop_worst=_int_config(config.get("drop_worst"), 2),
                    series_max=_int_config(config.get("series_max"), 10),
                )
            else:
                fetch_pdf_points = getattr(sources_module, "fetch_pdf_points")
                result = fetch_pdf_points(url, identity)

            current = _result_field(result, "points")
            maximum = _result_field(result, "max_points")
            detail = _result_field(result, "detail", {})
            checksum = _result_field(result, "checksum")
            result_source = _result_field(result, "source", None) or source
            status = _points_status(current, required)
            _upsert_progress(
                conn,
                course_id,
                current=current,
                required=required,
                maximum=maximum,
                status=status,
                detail=detail,
                source=str(result_source),
                checksum=checksum,
                fetched_at=now,
            )
            conn.commit()
            courses.append(
                {
                    "id": course_id,
                    "source": source,
                    "status": "ok",
                    "message": None,
                }
            )
        except Exception as exc:  # noqa: BLE001 — per-course isolation
            conn.rollback()
            failed += 1
            message = str(exc) or exc.__class__.__name__
            errors.append(f"{row['code']}: {message}")
            courses.append(
                {
                    "id": course_id,
                    "source": source,
                    "status": "error",
                    "message": message,
                }
            )

    if failed == 0:
        overall = "ok"
    elif failed >= attempted:
        overall = "error"
    else:
        overall = "partial"
    return {"status": overall, "courses": courses, "errors": errors}


# ---------------------------------------------------------------------------
# Life OS study union (design/10 §10.7, D12/O5)
# ---------------------------------------------------------------------------
# Plan never copies courses/assignments: these helpers read grades.db at
# request time and present assignments + exam entries as task-like items.
# Completing one delegates back here so grades.db stays the single authority.

#: Prefix used on the manual study entry that records a Plan completion.
PLAN_COMPLETION_PREFIX = "[plan]"


def study_items(
    conn: sqlite3.Connection,
    from_date: str | None = None,
    to_date: str | None = None,
) -> list[dict[str, Any]]:
    """Return assignment + exam-deadline items as task-like dicts.

    ``id`` is ``assignment:<id>`` or ``study:<id>`` so the Plan API can route
    completion back to :func:`complete_item`. Rows are never copied into
    life.db. An assignment counts as completed when a manual study entry
    carrying the ``[plan]`` marker exists for it.
    """
    items: list[dict[str, Any]] = []

    assignment_rows = conn.execute(
        "SELECT a.id, a.title, a.due_at, a.course_id, c.code AS course_code, "
        "c.name AS course_name "
        "FROM assignments a LEFT JOIN courses c ON c.id = a.course_id "
        "ORDER BY a.due_at IS NULL, a.due_at, a.id"
    ).fetchall()
    marked = {
        str(row[0]).removeprefix(PLAN_COMPLETION_PREFIX)
        for row in conn.execute(
            "SELECT note FROM study_entries WHERE note LIKE ?",
            (PLAN_COMPLETION_PREFIX + "assignment:%",),
        ).fetchall()
    }
    for row in assignment_rows:
        due = row["due_at"]
        day = str(due)[:10] if due else None
        if from_date and (day is None or day < from_date):
            continue
        if to_date and (day is not None and day > to_date):
            continue
        ref_id = int(row["id"])
        items.append(
            {
                "id": f"assignment:{ref_id}",
                "ref_type": "assignment",
                "ref_id": ref_id,
                "title": str(row["title"]),
                "course_code": row["course_code"],
                "course_name": row["course_name"],
                "due_at": due,
                "due_date": day,
                "completed": f"assignment:{ref_id}" in marked,
                "status": "done" if f"assignment:{ref_id}" in marked else "todo",
                "source": "study",
            }
        )

    exam_rows = conn.execute(
        "SELECT s.id, s.name, s.occurred_at, s.passed, s.course_id, "
        "c.code AS course_code, c.name AS course_name "
        "FROM study_entries s LEFT JOIN courses c ON c.id = s.course_id "
        "WHERE s.kind = 'exam' ORDER BY s.occurred_at IS NULL, s.occurred_at, s.id"
    ).fetchall()
    for row in exam_rows:
        occurred = row["occurred_at"]
        day = str(occurred)[:10] if occurred else None
        if from_date and (day is None or day < from_date):
            continue
        if to_date and (day is not None and day > to_date):
            continue
        ref_id = int(row["id"])
        passed = bool(row["passed"])
        items.append(
            {
                "id": f"study:{ref_id}",
                "ref_type": "study_entry",
                "ref_id": ref_id,
                "title": str(row["name"] or "Exam"),
                "course_code": row["course_code"],
                "course_name": row["course_name"],
                "due_at": occurred,
                "due_date": day,
                "completed": passed,
                "status": "done" if passed else "todo",
                "source": "study",
            }
        )

    items.sort(key=lambda item: (item["due_date"] is None, item["due_date"] or "", item["id"]))
    return items


def complete_item(
    conn: sqlite3.Connection, ref: str, note: str | None = None
) -> dict[str, Any]:
    """Mark a study-union item complete by writing evidence into grades.db.

    Delegated from Plan (O5): Plan owns no copy, it only calls this function.
    Idempotent — completing the same item twice returns the same row.
    """
    if not isinstance(ref, str) or ":" not in ref:
        raise ValidationProblem("item ref must be 'assignment:<id>' or 'study:<id>'")
    ref_type, _, raw_id = ref.partition(":")
    if not raw_id.isdigit():
        raise ValidationProblem("item ref id must be an integer")
    ref_id = int(raw_id)

    if ref_type == "study":
        row = conn.execute(
            "SELECT s.id, s.name, s.passed FROM study_entries s WHERE s.id = ? AND s.kind = 'exam'",
            (ref_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"study item {ref} not found")
        if not row["passed"]:
            with conn:
                conn.execute(
                    "UPDATE study_entries SET passed = 1, note = COALESCE(note, ?) WHERE id = ?",
                    (note or "completed from Plan", ref_id),
                )
        return {
            "id": ref,
            "completed": True,
            "status": "done",
            "title": row["name"],
        }

    if ref_type == "assignment":
        row = conn.execute(
            "SELECT a.id, a.title, a.course_id FROM assignments a WHERE a.id = ?",
            (ref_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"study item {ref} not found")
        marker = f"{PLAN_COMPLETION_PREFIX}assignment:{ref_id}"
        existing = conn.execute(
            "SELECT id FROM study_entries WHERE course_id = ? AND note = ? LIMIT 1",
            (row["course_id"], marker),
        ).fetchone()
        if existing is None:
            with conn:
                conn.execute(
                    "INSERT INTO study_entries "
                    "(course_id, kind, name, passed, occurred_at, note) "
                    "VALUES (?, 'assessment', ?, 1, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), ?)",
                    (row["course_id"], f"Done: {row['title']}", marker),
                )
        return {"id": ref, "completed": True, "status": "done", "title": row["title"]}

    raise ValidationProblem("item ref type must be 'assignment' or 'study'")
