"""grades.db schema migrations — normalized MFF courses, grades, scholarship.

Design: design/01 §1.4 (grades.db table list), design/03 §3.3.2 (SIS data
model: ``sis_grades(course_code, course_name, semester, control_type,
grade_value, credits, recognized, attempt, passed, imported_at)`` with
provenance ``source``/``checksum``/``parsed_at``), design/03 §3.3.3
(versioned scholarship rules — ``scholarship_rule_version``,
``effective_from``), design/03 §3.4 (provenance + checksums on all
external data).

SisGrade compatibility (integration contract with Phase 3):
``mffkit.sis.models.SisGrade`` fields map field-for-field onto
``sis_grades``: course_code, course_name, semester, control_type,
grade_value, credits, recognized, attempt, passed, source, checksum,
parsed_at — plus the design-mandated ``imported_at`` (the model carries
provenance but not the import timestamp).

Column typing notes:
- ``grade_value`` is declared with *no type* (BLOB affinity) because
  ``SisGrade.grade_value`` is typed ``object`` (numeric 1–4 / 1.5 or a
  letter string); affinity-free storage round-trips both shapes.
- Booleans (``recognized``, ``passed``) are stored as SQLite ``0``/``1`` —
  SQLite has no boolean type; the Python driver maps ``bool`` ⇄ ``int``.
- ``source`` mirrors the ``Literal["manual", "automation"]`` provenance.
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# NOTE: only `--` line comments and no semicolons in string literals —
# statements are split on ';' by base.run_script (see its docstring).
_INITIAL_SCHEMA = f"""\
CREATE TABLE courses (
    id         INTEGER PRIMARY KEY,
    code       TEXT NOT NULL,
    name       TEXT,
    semester   TEXT,
    source     TEXT NOT NULL DEFAULT 'recodex',
    checksum   TEXT,
    created_at TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_courses_code ON courses(code);

CREATE TABLE assignments (
    id           INTEGER PRIMARY KEY,
    course_id    INTEGER REFERENCES courses(id) ON DELETE CASCADE,
    recodex_id   TEXT,
    title        TEXT NOT NULL,
    due_at       TEXT,
    max_points   REAL,
    source       TEXT NOT NULL DEFAULT 'recodex',
    imported_at  TEXT NOT NULL DEFAULT ({_NOW}),
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_assignments_course ON assignments(course_id);
CREATE UNIQUE INDEX ux_assignments_recodex ON assignments(recodex_id);

CREATE TABLE submissions_recodex (
    id             INTEGER PRIMARY KEY,
    assignment_id  INTEGER REFERENCES assignments(id) ON DELETE CASCADE,
    recodex_id     TEXT,
    submitted_at   TEXT,
    points_awarded REAL,
    points_total   REAL,
    graded_at      TEXT,
    raw            TEXT,
    source         TEXT NOT NULL DEFAULT 'recodex',
    checksum       TEXT,
    imported_at    TEXT NOT NULL DEFAULT ({_NOW}),
    created_at     TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_submissions_assignment ON submissions_recodex(assignment_id);
CREATE UNIQUE INDEX ux_submissions_recodex ON submissions_recodex(recodex_id);

-- SIS grades: SisGrade fields + design/03 §3.3.2 imported_at (see module
-- docstring for the field-for-field mapping and typing notes).
CREATE TABLE sis_grades (
    id           INTEGER PRIMARY KEY,
    course_code  TEXT NOT NULL,
    course_name  TEXT,
    semester     TEXT,
    control_type TEXT,
    grade_value,
    credits      REAL NOT NULL DEFAULT 0,
    recognized   INTEGER NOT NULL DEFAULT 0,
    attempt      INTEGER,
    passed       INTEGER,
    imported_at  TEXT NOT NULL DEFAULT ({_NOW}),
    source       TEXT NOT NULL DEFAULT 'manual',
    checksum     TEXT NOT NULL,
    parsed_at    TEXT NOT NULL
);

CREATE INDEX idx_sis_grades_course ON sis_grades(course_code, semester);

-- Per-course attempt history (design/01 §1.4 table list).
CREATE TABLE sis_attempts (
    id           INTEGER PRIMARY KEY,
    course_code  TEXT NOT NULL,
    attempt      INTEGER NOT NULL,
    semester     TEXT,
    control_type TEXT,
    grade_value,
    credits      REAL NOT NULL DEFAULT 0,
    recognized   INTEGER NOT NULL DEFAULT 0,
    passed       INTEGER,
    source       TEXT NOT NULL DEFAULT 'manual',
    checksum     TEXT,
    parsed_at    TEXT NOT NULL,
    imported_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_sis_attempts_course ON sis_attempts(course_code);

-- Versioned scholarship rules (design/03 §3.3.3: thresholds are
-- versioned via scholarship_rule_version + effective_from).
CREATE TABLE scholarship_periods (
    id                 INTEGER PRIMARY KEY,
    period_key         TEXT NOT NULL UNIQUE,
    academic_year      TEXT,
    rule_version       TEXT NOT NULL,
    effective_from     TEXT NOT NULL,
    effective_to       TEXT,
    thresholds         TEXT NOT NULL DEFAULT '{{}}',
    min_credits_year   REAL,
    min_credits_semester REAL,
    floor_pct          REAL NOT NULL DEFAULT 0.10,
    notes              TEXT,
    created_at         TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at         TEXT NOT NULL DEFAULT ({_NOW})
);

-- Cached results of deterministic scholarship calculations
-- (mffkit.calc.ScholarshipResult — one row per computation).
CREATE TABLE scholarship_results (
    id                       INTEGER PRIMARY KEY,
    period_id                INTEGER REFERENCES scholarship_periods(id) ON DELETE SET NULL,
    created_at               TEXT NOT NULL DEFAULT ({_NOW}),
    rule_version             TEXT NOT NULL,
    effective_from           TEXT NOT NULL,
    request                  TEXT NOT NULL DEFAULT '{{}}',
    weighted_average         REAL,
    total_credits_included   REAL NOT NULL DEFAULT 0,
    total_weighted_sum       REAL NOT NULL DEFAULT 0,
    gradeable_results_count  INTEGER NOT NULL DEFAULT 0,
    base_eligible            INTEGER NOT NULL DEFAULT 0,
    best_group               TEXT,
    amount_kc                INTEGER,
    groups                   TEXT NOT NULL DEFAULT '[]',
    checks                   TEXT NOT NULL DEFAULT '[]',
    notes                    TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX idx_scholarship_results_period ON scholarship_results(period_id);
"""

# Cached progress is only for pull sources; ReCodEx progress derives from assignments/submissions.
_STUDY_OVERVIEW_SCHEMA = f"""\
ALTER TABLE courses ADD COLUMN external_id TEXT;
ALTER TABLE courses ADD COLUMN identity_key TEXT;
ALTER TABLE courses ADD COLUMN exam_required INTEGER NOT NULL DEFAULT 0;

ALTER TABLE assignments ADD COLUMN description TEXT;
ALTER TABLE assignments ADD COLUMN second_deadline TEXT;
ALTER TABLE assignments ADD COLUMN is_bonus INTEGER;
ALTER TABLE assignments ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0;
ALTER TABLE assignments ADD COLUMN recodex_group_id TEXT;

ALTER TABLE submissions_recodex ADD COLUMN solution_id TEXT;
ALTER TABLE submissions_recodex ADD COLUMN tests_total INTEGER;
ALTER TABLE submissions_recodex ADD COLUMN tests_passed INTEGER;
ALTER TABLE submissions_recodex ADD COLUMN verdict TEXT;
ALTER TABLE submissions_recodex ADD COLUMN result_max_points REAL;

CREATE TABLE course_requirements (
    id             INTEGER PRIMARY KEY,
    course_id      INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    component      TEXT NOT NULL,
    target         REAL,
    config_json    TEXT NOT NULL DEFAULT '{{}}',
    rule_version   TEXT NOT NULL DEFAULT '2026-27',
    effective_from TEXT,
    created_at     TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at     TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE UNIQUE INDEX ux_course_requirements
    ON course_requirements(course_id, component, rule_version);

CREATE TABLE course_progress (
    id          INTEGER PRIMARY KEY,
    course_id   INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    component   TEXT NOT NULL,
    current     REAL,
    required    REAL,
    maximum     REAL,
    status      TEXT NOT NULL DEFAULT 'unknown',
    detail_json TEXT NOT NULL DEFAULT '{{}}',
    source      TEXT NOT NULL,
    checksum    TEXT,
    fetched_at  TEXT,
    updated_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE UNIQUE INDEX ux_course_progress ON course_progress(course_id, component);

CREATE TABLE study_entries (
    id          INTEGER PRIMARY KEY,
    course_id   INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    name        TEXT,
    score       REAL,
    max_score   REAL,
    passed      INTEGER,
    occurred_at TEXT,
    note        TEXT,
    created_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_study_entries_course ON study_entries(course_id, kind);
"""

# ReCodEx keeps teacher-assigned bonus points on the assignment *solution*,
# separate from the submission evaluation's base points. Store them beside the
# awarded points so the study overview can report 10+1 without losing the base.
_RECODEX_BONUS_SCHEMA = f"""\
ALTER TABLE submissions_recodex ADD COLUMN bonus_points REAL;
"""

# Postal Owl (owl.mff.cuni.cz) is read-only in this project: a parsed snapshot
# of the student's courses, topic scores and comment threads. It is kept in
# dedicated tables (rather than folded into courses/assignments) because OWL
# identifies courses as (semester, course ident) and has no SIS course codes.
_OWL_SCHEMA = f"""\
CREATE TABLE owl_courses (
    id            INTEGER PRIMARY KEY,
    sident        TEXT NOT NULL,
    cident        TEXT NOT NULL,
    name          TEXT NOT NULL,
    semester      TEXT,
    url           TEXT,
    is_teacher    INTEGER NOT NULL DEFAULT 0,
    total_points  REAL,
    total_max     REAL,
    pass_threshold REAL,
    source        TEXT NOT NULL DEFAULT 'owl',
    checksum      TEXT,
    synced_at     TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE UNIQUE INDEX ux_owl_courses ON owl_courses(sident, cident);

CREATE TABLE owl_topics (
    id            INTEGER PRIMARY KEY,
    course_id     INTEGER NOT NULL REFERENCES owl_courses(id) ON DELETE CASCADE,
    tident        TEXT NOT NULL,
    title         TEXT NOT NULL,
    url           TEXT,
    type          TEXT,
    deadline      TEXT,
    deadline_raw  TEXT,
    points        REAL,
    points_raw    TEXT,
    max_points    REAL,
    binary        INTEGER NOT NULL DEFAULT 0,
    position      INTEGER,
    checksum      TEXT,
    synced_at     TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE UNIQUE INDEX ux_owl_topics ON owl_topics(course_id, tident);

CREATE TABLE owl_posts (
    id            INTEGER PRIMARY KEY,
    topic_id      INTEGER NOT NULL REFERENCES owl_topics(id) ON DELETE CASCADE,
    post_key      TEXT NOT NULL,
    author        TEXT,
    kind          TEXT,
    posted_at     TEXT,
    posted_at_raw TEXT,
    points        REAL,
    points_raw    TEXT,
    comment       TEXT,
    checksum      TEXT,
    synced_at     TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE UNIQUE INDEX ux_owl_posts ON owl_posts(topic_id, post_key);

CREATE TABLE owl_sync_runs (
    id          INTEGER PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,
    courses     INTEGER NOT NULL DEFAULT 0,
    topics      INTEGER NOT NULL DEFAULT 0,
    posts       INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    source      TEXT NOT NULL DEFAULT 'owl'
);
"""


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_grades_schema",
        up=lambda conn: run_script(conn, _INITIAL_SCHEMA),
    ),
    Migration(
        version=2,
        name="study_overview",
        up=lambda conn: run_script(conn, _STUDY_OVERVIEW_SCHEMA),
    ),
    Migration(
        version=3,
        name="recodex_bonus_points",
        up=lambda conn: run_script(conn, _RECODEX_BONUS_SCHEMA),
    ),
    Migration(
        version=4,
        name="owl_snapshot",
        up=lambda conn: run_script(conn, _OWL_SCHEMA),
    ),
)
