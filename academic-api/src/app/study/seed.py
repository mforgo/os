"""Default personal study courses, seeded outside the schema migration.

Schema migrations must only describe the schema: putting personal course
rows in migration v2 made every fresh database (including the test suite)
start with data no test asked for, and collided with tests that insert their
own course id 1 (``test_exports``) or expect an empty ``courses`` table
(``test_imports``). This module owns that seed data instead.

:func:`seed_default_courses` is idempotent: it inserts a course only when its
``code`` is absent and relies on the ``ux_course_requirements`` unique index
for the thresholds, so re-running it never duplicates rows and never clobbers
a user-edited requirement (an existing row for the same
``course_id``/``component``/``rule_version`` wins).
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

__all__ = [
    "DEFAULT_COURSES",
    "DEFAULT_REQUIREMENTS",
    "seed_default_courses",
]

#: ``(code, name, source, identity_key, exam_required)`` in display order.
DEFAULT_COURSES: tuple[tuple[str, str, str, str | None, bool], ...] = (
    ("NMIN111", "Programming 1", "recodex", None, True),
    ("LA", "Linear Algebra", "gsheet", "mforgo", True),
    ("DM", "Discrete Maths", "pdf", "mforgo", True),
    ("MA1", "Analysis 1", "manual", None, True),
    ("ENG", "English", "manual", None, False),
    ("JUDO", "Judo (PE)", "manual", None, False),
)

#: ``(course_code, component, target, config, rule_version)`` thresholds.
#: ``config`` is stored as JSON; ``effective_from`` is fixed to the start of
#: the 2026-27 academic year so the seeded rules are the ones the overview
#: applies by default.
DEFAULT_REQUIREMENTS: tuple[tuple[str, str, float | None, dict[str, Any]], ...] = (
    ("NMIN111", "points", 70, {"exclude_demo": True}),
    ("NMIN111", "assignments_passed", 3, {"exclude_demo": True, "require_all_tests": True}),
    ("NMIN111", "exam", None, {}),
    ("LA", "points", 70, {"drop_worst": 2, "series_max": 10}),
    ("LA", "exam", None, {}),
    ("DM", "points", 70, {"max_points": 160}),
    ("DM", "exam", None, {}),
    ("MA1", "assessment", 2, {"label": "zápočtové písemky"}),
    ("MA1", "exam", None, {}),
    ("ENG", "assessment", 3, {"items": ["Unit test 1", "Unit test 2", "Essay"]}),
    ("ENG", "attendance", 3, {"max_makeups": 0}),
    ("JUDO", "attendance", 3, {"max_makeups": 3, "max_total": 6}),
)

_RULE_VERSION = "2026-27"
_EFFECTIVE_FROM = "2026-10-01"


def seed_default_courses(conn: sqlite3.Connection) -> None:
    """Insert the default courses and thresholds when they are missing.

    Safe to call on every boot: courses are matched by ``code`` and
    requirements by the unique ``(course_id, component, rule_version)``
    index, so an existing database is left untouched.
    """
    with conn:
        for code, name, source, identity_key, exam_required in DEFAULT_COURSES:
            row = conn.execute(
                "SELECT id FROM courses WHERE code = ? ORDER BY id LIMIT 1",
                (code,),
            ).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO courses "
                    "(code, name, semester, source, identity_key, exam_required) "
                    "VALUES (?, ?, NULL, ?, ?, ?)",
                    (code, name, source, identity_key, int(exam_required)),
                )
                course_id = int(cursor.lastrowid or 0)
            else:
                course_id = int(row[0])

            for req_code, component, target, config in DEFAULT_REQUIREMENTS:
                if req_code != code:
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO course_requirements "
                    "(course_id, component, target, config_json, rule_version, effective_from) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        course_id,
                        component,
                        target,
                        json.dumps(config, ensure_ascii=False, sort_keys=True),
                        _RULE_VERSION,
                        _EFFECTIVE_FROM,
                    ),
                )
