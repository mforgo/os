"""life.db schema — Plan, Time, Body, Mind and Life domains.

Design: design/10 §10.6 (database split), §10.7 (Plan), §10.8 (Time),
§10.10 (Body), §10.11 (Mind), §10.12 (Life). All five domains share one
SQLite file; cross-database references (study, finance) are soft, never FKs.

Conventions (design/10 §10.5):
- integer primary keys; ``(source, external_id)`` for sync identity,
- ISO-8601 UTC text timestamps, IANA ``tz`` where local semantics matter,
- soft delete via ``deleted_at``,
- every entity carries ``meta_json TEXT NOT NULL DEFAULT '{}'`` (D11).

The ``migrations`` bookkeeping table is bootstrapped by the runner, not here.
Only ``--`` line comments and no semicolons inside string literals: the
runner splits scripts on ';' (see :mod:`app.migrations.base`).
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# ---------------------------------------------------------------------------
# Plan (design/10 §10.7)
# ---------------------------------------------------------------------------
_PLAN_SCHEMA = f"""\
CREATE TABLE areas (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    slug        TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL DEFAULT 'other',
    color       TEXT,
    position    INTEGER NOT NULL DEFAULT 0,
    meta_json   TEXT NOT NULL DEFAULT '{{}}',
    archived_at TEXT,
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE goals (
    id                INTEGER PRIMARY KEY,
    area_id           INTEGER REFERENCES areas(id) ON DELETE SET NULL,
    title             TEXT NOT NULL,
    description       TEXT NOT NULL DEFAULT '',
    horizon           TEXT,
    target_date       TEXT,
    status            TEXT NOT NULL DEFAULT 'active',
    progress_mode     TEXT NOT NULL DEFAULT 'manual',
    progress_current  REAL,
    progress_target   REAL,
    meta_json         TEXT NOT NULL DEFAULT '{{}}',
    created_at        TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at        TEXT NOT NULL DEFAULT ({_NOW}),
    archived_at       TEXT
);

CREATE INDEX idx_goals_area ON goals(area_id, status);

CREATE TABLE projects (
    id           INTEGER PRIMARY KEY,
    area_id      INTEGER REFERENCES areas(id) ON DELETE SET NULL,
    goal_id      INTEGER REFERENCES goals(id) ON DELETE SET NULL,
    title        TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'idea',
    start_date   TEXT,
    target_date  TEXT,
    meta_json    TEXT NOT NULL DEFAULT '{{}}',
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW}),
    archived_at  TEXT
);

CREATE INDEX idx_projects_area ON projects(area_id, status);
CREATE INDEX idx_projects_goal ON projects(goal_id);

-- `why` was deliberately dropped (design/10 O2): the Area IS the meaning.
CREATE TABLE commitments (
    id                 INTEGER PRIMARY KEY,
    kind               TEXT NOT NULL DEFAULT 'task',
    title              TEXT NOT NULL,
    notes              TEXT NOT NULL DEFAULT '',
    area_id            INTEGER REFERENCES areas(id) ON DELETE SET NULL,
    goal_id            INTEGER REFERENCES goals(id) ON DELETE SET NULL,
    project_id         INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    status             TEXT NOT NULL DEFAULT 'inbox',
    importance         INTEGER NOT NULL DEFAULT 2,
    urgency            INTEGER NOT NULL DEFAULT 2,
    due_at             TEXT,
    due_date           TEXT,
    scheduled_date     TEXT,
    scheduled_time     TEXT,
    estimate_minutes   INTEGER,
    recurrence_rrule   TEXT,
    recurrence_tz      TEXT,
    recurrence_until   TEXT,
    habit_target_count INTEGER,
    habit_unit         TEXT,
    parent_id          INTEGER REFERENCES commitments(id) ON DELETE CASCADE,
    completed_at       TEXT,
    meta_json          TEXT NOT NULL DEFAULT '{{}}',
    source             TEXT NOT NULL DEFAULT 'local',
    external_id        TEXT,
    checksum           TEXT,
    fetched_at         TEXT,
    deleted_at         TEXT,
    created_at         TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at         TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_commitments_status_due ON commitments(status, due_date);
CREATE INDEX idx_commitments_area ON commitments(area_id, status);
CREATE INDEX idx_commitments_project ON commitments(project_id, status);
CREATE INDEX idx_commitments_priority ON commitments(importance, urgency);
CREATE INDEX idx_commitments_kind ON commitments(kind, status);

CREATE TABLE commitment_dependencies (
    id             INTEGER PRIMARY KEY,
    commitment_id  INTEGER NOT NULL REFERENCES commitments(id) ON DELETE CASCADE,
    depends_on_id  INTEGER NOT NULL REFERENCES commitments(id) ON DELETE CASCADE,
    kind           TEXT NOT NULL DEFAULT 'blocks',
    created_at     TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (commitment_id, depends_on_id),
    CHECK (commitment_id <> depends_on_id)
);

CREATE INDEX idx_depends_on ON commitment_dependencies(depends_on_id);

CREATE TABLE commitment_logs (
    id              INTEGER PRIMARY KEY,
    commitment_id   INTEGER NOT NULL REFERENCES commitments(id) ON DELETE CASCADE,
    occurrence_date TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'done',
    quantity        REAL,
    note            TEXT,
    created_at      TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (commitment_id, occurrence_date)
);

CREATE INDEX idx_commitment_logs_ref ON commitment_logs(commitment_id, occurrence_date);

CREATE TABLE tags (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    color TEXT
);

CREATE TABLE commitment_tags (
    commitment_id INTEGER NOT NULL REFERENCES commitments(id) ON DELETE CASCADE,
    tag_id        INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (commitment_id, tag_id)
);
"""

# The default "Inbox" area is structural (every standalone task needs a
# meaning — design/10 O2), so it is seeded here with a stable id. It is not
# personal data: users may rename it but not lose the id-1 anchor.
_INBOX_SEED = """\
INSERT OR IGNORE INTO areas (id, name, slug, kind, color, position)
VALUES (1, 'Inbox', 'inbox', 'other', '#94a3b8', 0);
"""

# ---------------------------------------------------------------------------
# Time (design/10 §10.8)
# ---------------------------------------------------------------------------
_TIME_SCHEMA = f"""\
CREATE TABLE calendars (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL DEFAULT 'personal',
    source        TEXT NOT NULL DEFAULT 'local',
    external_id   TEXT,
    color         TEXT,
    writeable     INTEGER NOT NULL DEFAULT 0,
    enabled       INTEGER NOT NULL DEFAULT 1,
    sync_cursor   TEXT,
    last_sync_at  TEXT,
    push_target   TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE events (
    id              INTEGER PRIMARY KEY,
    calendar_id     INTEGER NOT NULL REFERENCES calendars(id) ON DELETE CASCADE,
    series_id       TEXT,
    uid             TEXT NOT NULL,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    location        TEXT,
    start_at        TEXT,
    end_at          TEXT,
    all_day         INTEGER NOT NULL DEFAULT 0,
    start_date      TEXT,
    end_date        TEXT,
    tz              TEXT,
    attendees_json  TEXT NOT NULL DEFAULT '[]',
    conference_url  TEXT,
    reminders_json  TEXT NOT NULL DEFAULT '[]',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    status          TEXT NOT NULL DEFAULT 'confirmed',
    meta_json       TEXT NOT NULL DEFAULT '{{}}',
    source          TEXT NOT NULL DEFAULT 'local',
    external_id     TEXT,
    checksum        TEXT,
    fetched_at      TEXT,
    deleted_at      TEXT,
    created_at      TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at      TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (calendar_id, uid)
);

CREATE INDEX idx_events_window ON events(start_at, end_at);
CREATE INDEX idx_events_calendar ON events(calendar_id, start_at);

CREATE TABLE time_entries (
    id             INTEGER PRIMARY KEY,
    commitment_id  INTEGER REFERENCES commitments(id) ON DELETE SET NULL,
    project_id     INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    title          TEXT,
    started_at     TEXT NOT NULL,
    ended_at       TEXT,
    duration_min   REAL,
    note           TEXT,
    meta_json      TEXT NOT NULL DEFAULT '{{}}',
    source         TEXT NOT NULL DEFAULT 'manual',
    external_id    TEXT,
    created_at     TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at     TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at     TEXT
);

CREATE INDEX idx_time_entries_started ON time_entries(started_at);
"""

# ---------------------------------------------------------------------------
# Body (design/10 §10.10)
# ---------------------------------------------------------------------------
_BODY_SCHEMA = f"""\
CREATE TABLE measurements (
    id             INTEGER PRIMARY KEY,
    kind           TEXT NOT NULL,
    value_num      REAL,
    value_text     TEXT,
    unit           TEXT,
    recorded_at    TEXT,
    recorded_date  TEXT NOT NULL,
    note           TEXT,
    meta_json      TEXT NOT NULL DEFAULT '{{}}',
    source         TEXT NOT NULL DEFAULT 'manual',
    external_id    TEXT,
    created_at     TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at     TEXT
);

CREATE INDEX idx_measurements_kind_date ON measurements(kind, recorded_date);

CREATE TABLE workouts (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL DEFAULT 'other',
    title         TEXT,
    started_at    TEXT,
    ended_at      TEXT,
    duration_min  REAL,
    distance_m    REAL,
    avg_hr        REAL,
    max_hr        REAL,
    calories      REAL,
    rpe           REAL,
    training_load REAL,
    plan_ref      TEXT,
    pr_json       TEXT NOT NULL DEFAULT '{{}}',
    notes         TEXT,
    meta_json     TEXT NOT NULL DEFAULT '{{}}',
    source        TEXT NOT NULL DEFAULT 'manual',
    external_id   TEXT,
    checksum      TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at    TEXT
);

CREATE INDEX idx_workouts_started ON workouts(started_at);

CREATE TABLE nutrition_entries (
    id           INTEGER PRIMARY KEY,
    eaten_at     TEXT NOT NULL,
    meal         TEXT,
    description  TEXT,
    quantity_g   REAL,
    kcal         REAL,
    protein_g    REAL,
    carbs_g      REAL,
    fat_g        REAL,
    food_ref     TEXT,
    meta_json    TEXT NOT NULL DEFAULT '{{}}',
    source       TEXT NOT NULL DEFAULT 'manual',
    external_id  TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at   TEXT
);

CREATE INDEX idx_nutrition_eaten ON nutrition_entries(eaten_at);

CREATE TABLE food_cache (
    id          INTEGER PRIMARY KEY,
    ref         TEXT NOT NULL UNIQUE,
    name        TEXT,
    brand       TEXT,
    kcal_100g   REAL,
    protein_100g REAL,
    carbs_100g  REAL,
    fat_100g    REAL,
    fetched_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE medical_records (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL DEFAULT 'other',
    title         TEXT,
    provider      TEXT,
    occurred_on   TEXT,
    notes         TEXT,
    document_path TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at    TEXT
);
"""

# ---------------------------------------------------------------------------
# Mind (design/10 §10.11)
# ---------------------------------------------------------------------------
_MIND_SCHEMA = f"""\
CREATE TABLE journal_index (
    id               INTEGER PRIMARY KEY,
    path             TEXT NOT NULL UNIQUE,
    entry_date       TEXT NOT NULL UNIQUE,
    title            TEXT,
    content_hash     TEXT,
    word_count       INTEGER,
    frontmatter_json TEXT NOT NULL DEFAULT '{{}}',
    mtime_ns         INTEGER,
    indexed_at       TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at       TEXT
);

CREATE INDEX idx_journal_date ON journal_index(entry_date);

CREATE TABLE reading_items (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL DEFAULT 'book',
    title        TEXT NOT NULL,
    creator      TEXT,
    status       TEXT NOT NULL DEFAULT 'planned',
    started_on   TEXT,
    finished_on  TEXT,
    rating       INTEGER,
    notes        TEXT,
    quotes       TEXT,
    progress_pct REAL,
    external_ref TEXT,
    meta_json    TEXT NOT NULL DEFAULT '{{}}',
    source       TEXT NOT NULL DEFAULT 'local',
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at   TEXT
);

CREATE INDEX idx_reading_kind ON reading_items(kind, status);

CREATE TABLE learning_tracks (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    domain      TEXT NOT NULL DEFAULT 'other',
    deck_id     INTEGER,
    area_id     INTEGER REFERENCES areas(id) ON DELETE SET NULL,
    status      TEXT NOT NULL DEFAULT 'active',
    notes       TEXT,
    target_date TEXT,
    meta_json   TEXT NOT NULL DEFAULT '{{}}',
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at  TEXT
);
"""

# ---------------------------------------------------------------------------
# Life (design/10 §10.12)
# ---------------------------------------------------------------------------
_LIFE_SCHEMA = f"""\
CREATE TABLE contacts (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    relation            TEXT,
    birthday            TEXT,
    phone               TEXT,
    email               TEXT,
    notes               TEXT,
    gift_ideas          TEXT,
    last_contact_on     TEXT,
    contact_cadence_days INTEGER,
    source              TEXT NOT NULL DEFAULT 'local',
    external_id         TEXT,
    meta_json           TEXT NOT NULL DEFAULT '{{}}',
    created_at          TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at          TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at          TEXT
);

CREATE TABLE contact_interactions (
    id          INTEGER PRIMARY KEY,
    contact_id  INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    occurred_on TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'other',
    note        TEXT,
    created_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_interactions_contact ON contact_interactions(contact_id, occurred_on);

CREATE TABLE documents (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL DEFAULT 'other',
    title        TEXT NOT NULL,
    issuer       TEXT,
    issued_on    TEXT,
    expires_on   TEXT,
    reference    TEXT,
    file_path    TEXT,
    notes        TEXT,
    meta_json    TEXT NOT NULL DEFAULT '{{}}',
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at   TEXT
);

CREATE INDEX idx_documents_expiry ON documents(expires_on);

CREATE TABLE inventory_items (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL,
    category       TEXT,
    location       TEXT,
    serial         TEXT,
    purchased_on   TEXT,
    price_minor    INTEGER,
    currency       TEXT,
    warranty_until TEXT,
    document_id    INTEGER REFERENCES documents(id) ON DELETE SET NULL,
    notes          TEXT,
    meta_json      TEXT NOT NULL DEFAULT '{{}}',
    created_at     TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at     TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at     TEXT
);

CREATE TABLE maintenance_rules (
    id            INTEGER PRIMARY KEY,
    target_type   TEXT NOT NULL DEFAULT 'other',
    target_id     INTEGER,
    title         TEXT NOT NULL,
    interval_days INTEGER,
    last_done_on  TEXT,
    next_due_on   TEXT,
    notes         TEXT,
    enabled       INTEGER NOT NULL DEFAULT 1,
    meta_json     TEXT NOT NULL DEFAULT '{{}}',
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_maintenance_due ON maintenance_rules(next_due_on);
"""

# Phase H hardening: the Today/weekly deadline window filters on
# (deleted_at IS NULL, due_date BETWEEN) and orders by due_date. The existing
# (status, due_date) index cannot serve the status NOT IN (...) predicate, so
# this covering index removes the full scan / temp B-tree on that hot path.
_HARDENING_INDEXES = """\
CREATE INDEX IF NOT EXISTS idx_commitments_deleted_due ON commitments(deleted_at, due_date);
"""

MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="life_plan_schema", up=lambda conn: run_script(conn, _PLAN_SCHEMA)),
    Migration(version=2, name="life_inbox_seed", up=lambda conn: run_script(conn, _INBOX_SEED)),
    Migration(version=3, name="life_time_schema", up=lambda conn: run_script(conn, _TIME_SCHEMA)),
    Migration(version=4, name="life_body_schema", up=lambda conn: run_script(conn, _BODY_SCHEMA)),
    Migration(version=5, name="life_mind_schema", up=lambda conn: run_script(conn, _MIND_SCHEMA)),
    Migration(version=6, name="life_life_schema", up=lambda conn: run_script(conn, _LIFE_SCHEMA)),
    Migration(version=7, name="life_hardening_indexes", up=lambda conn: run_script(conn, _HARDENING_INDEXES)),
)
