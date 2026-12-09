"""meta.db schema migrations — config, manifests, migration bookkeeping.

Design: design/01 §1.4 (meta.db: config, migrations, export_manifests,
backup_manifests — "System state, checksums"), design/05 §5.3
(``/admin/config`` GET/PATCH feature flags), design/07 §7.1.2 (backup
manifest: paths, sizes, sha256, db_sizes, wal_checkpointed_at),
design/07 §7.3.2 (export manifest: export_id, created_at, created_by,
scopes, files[{path,size,sha256}], schema_versions, includes_secrets),
design/09 §8 (math skill tree: branches, nodes, edges, problems,
progress and checkpoint attempts).

The ``migrations`` bookkeeping table itself is *not* created here — the
runner in :mod:`app.migrations` bootstraps it for every database before
applying this module's migrations.
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# NOTE: only `--` line comments and no semicolons in string literals —
# statements are split on ';' by base.run_script (see its docstring).
_INITIAL_SCHEMA = f"""\
-- Non-secret feature flags / settings for GET/PATCH /admin/config
-- (secrets live in the environment, never here — design/06 §6.6).
CREATE TABLE config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    value_type TEXT NOT NULL DEFAULT 'str',
    description TEXT,
    updated_at TEXT NOT NULL DEFAULT ({_NOW})
);

-- Export manifest (design/07 §7.3.2). `files`, `checksums`, `sizes` and
-- `schema_versions` are JSON documents; `status`/`archive_path` track
-- GET /api/v1/export/{{id}} state (design/07 §7.3.3).
CREATE TABLE export_manifests (
    export_id        TEXT PRIMARY KEY,
    created_at       TEXT NOT NULL,
    created_by       TEXT NOT NULL DEFAULT 'system',
    scopes           TEXT NOT NULL DEFAULT '[]',
    files            TEXT NOT NULL DEFAULT '[]',
    checksums        TEXT NOT NULL DEFAULT '{{}}',
    sizes            TEXT NOT NULL DEFAULT '{{}}',
    schema_versions  TEXT NOT NULL DEFAULT '{{}}',
    includes_secrets INTEGER NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'pending',
    archive_path     TEXT,
    size_bytes       INTEGER,
    sha256           TEXT,
    error            TEXT
);

CREATE INDEX idx_export_manifests_created ON export_manifests(created_at);

-- Backup manifest (design/07 §7.1.2 backup_manifest.json fields:
-- paths, sizes, sha256, db_sizes, wal_checkpointed_at).
CREATE TABLE backup_manifests (
    backup_id          TEXT PRIMARY KEY,
    created_at         TEXT NOT NULL,
    created_by         TEXT NOT NULL DEFAULT 'system',
    destination        TEXT,
    paths              TEXT NOT NULL DEFAULT '[]',
    sizes              TEXT NOT NULL DEFAULT '{{}}',
    sha256             TEXT NOT NULL DEFAULT '{{}}',
    db_sizes           TEXT NOT NULL DEFAULT '{{}}',
    wal_checkpointed_at TEXT,
    retention_days     INTEGER,
    status             TEXT NOT NULL DEFAULT 'ok',
    error              TEXT
);

CREATE INDEX idx_backup_manifests_created ON backup_manifests(created_at);
"""

# The math skill tree lives in meta.db (system state) rather than a fifth
# database: DB_NAMES is part of the design/01 §1.4 contract. The branch/node
# definition is a synced snapshot of design/skill-tree/*.yaml; progress and
# checkpoint attempts are user state and deliberately have NO foreign key to
# the definition tables, so a resync never destroys the ledger.
_SKILLS_SCHEMA = f"""\
CREATE TABLE skill_branches (
    branch       TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    data_version INTEGER NOT NULL DEFAULT 1,
    source_hash  TEXT NOT NULL,
    ordinal      INTEGER NOT NULL DEFAULT 0,
    synced_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE skill_nodes (
    id              TEXT PRIMARY KEY,
    branch          TEXT NOT NULL REFERENCES skill_branches(branch) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    tags            TEXT NOT NULL DEFAULT '[]',
    kind            TEXT NOT NULL,
    prereq          TEXT NOT NULL DEFAULT '[]',
    unlock          TEXT NOT NULL DEFAULT '[]',
    gate_min_solved INTEGER,
    gate_min_stars  INTEGER,
    gate_checkpoint TEXT,
    sources         TEXT NOT NULL DEFAULT '[]',
    ordinal         INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_skill_nodes_branch ON skill_nodes(branch);

CREATE TABLE skill_edges (
    source TEXT NOT NULL REFERENCES skill_nodes(id) ON DELETE CASCADE,
    target TEXT NOT NULL REFERENCES skill_nodes(id) ON DELETE CASCADE,
    PRIMARY KEY (source, target)
);

CREATE INDEX idx_skill_edges_target ON skill_edges(target);

CREATE TABLE skill_problems (
    id      TEXT PRIMARY KEY,
    node_id TEXT NOT NULL REFERENCES skill_nodes(id) ON DELETE CASCADE,
    stars   INTEGER NOT NULL DEFAULT 0,
    ordinal INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_skill_problems_node ON skill_problems(node_id);

-- Ledger rows survive definition resyncs (no FK on purpose):
-- skill_progress.problem_id may outlive a removed problem, which is
-- harmless and keeps a student's history.
CREATE TABLE skill_progress (
    problem_id TEXT PRIMARY KEY,
    solved_at  TEXT NOT NULL,
    stars      INTEGER NOT NULL DEFAULT 0,
    evidence   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE skill_checkpoints (
    node_id      TEXT PRIMARY KEY,
    status       TEXT NOT NULL DEFAULT 'not-attempted',
    score        REAL,
    max_score    REAL,
    attempted_at TEXT,
    note         TEXT NOT NULL DEFAULT ''
);
"""

_SCHEDULER_SESSIONS_SCHEMA = f"""\
CREATE TABLE IF NOT EXISTS scheduler_sessions (
    session_id    TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW}),
    payload       TEXT NOT NULL DEFAULT '{{}}'
);

CREATE INDEX IF NOT EXISTS idx_scheduler_sessions_created ON scheduler_sessions(created_at);
"""

# Life OS platform tables (design/10 §10.13). Module toggles, editable
# vocabularies, integration sources, notifications and metadata-only search.
# The FTS index is maintained explicitly by app.system.search (no triggers:
# the migration runner splits scripts on ';', which trigger bodies contain).
# ``unicode61 remove_diacritics 2`` makes "zkouska" match "zkouška" (C7).
_PLATFORM_SCHEMA = f"""\
CREATE TABLE IF NOT EXISTS modules (
    name         TEXT PRIMARY KEY,
    enabled      INTEGER NOT NULL DEFAULT 1,
    experimental INTEGER NOT NULL DEFAULT 0,
    position     INTEGER NOT NULL DEFAULT 0,
    config_json  TEXT NOT NULL DEFAULT '{{}}',
    updated_at   TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE IF NOT EXISTS vocabularies (
    id        INTEGER PRIMARY KEY,
    namespace TEXT NOT NULL,
    value     TEXT NOT NULL,
    label     TEXT,
    position  INTEGER NOT NULL DEFAULT 0,
    active    INTEGER NOT NULL DEFAULT 1,
    meta_json TEXT NOT NULL DEFAULT '{{}}',
    UNIQUE (namespace, value)
);

CREATE INDEX IF NOT EXISTS idx_vocab_namespace ON vocabularies(namespace, position);

CREATE TABLE IF NOT EXISTS sources (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,
    name         TEXT NOT NULL UNIQUE,
    enabled      INTEGER NOT NULL DEFAULT 0,
    config_json  TEXT NOT NULL DEFAULT '{{}}',
    secret_ref   TEXT,
    status       TEXT NOT NULL DEFAULT 'disabled',
    last_sync_at TEXT,
    last_error   TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE IF NOT EXISTS notifications (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,
    title         TEXT NOT NULL,
    body          TEXT NOT NULL DEFAULT '',
    entity_type   TEXT,
    entity_id     INTEGER,
    scheduled_for TEXT,
    sent_at       TEXT,
    read_at       TEXT,
    channel       TEXT NOT NULL DEFAULT 'inapp',
    status        TEXT NOT NULL DEFAULT 'pending',
    created_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX IF NOT EXISTS idx_notifications_status ON notifications(status, scheduled_for);

CREATE TABLE IF NOT EXISTS search_docs (
    id          INTEGER PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id   INTEGER NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (entity_type, entity_id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    title,
    body,
    content='search_docs',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);
"""

# Module toggles are structural defaults (design/10 §10.13). Medical ships
# disabled until age-encrypted backups are configured (D8).
_MODULE_SEED = """\
INSERT OR IGNORE INTO modules (name, enabled, experimental, position) VALUES
    ('plan', 1, 0, 0),
    ('time', 1, 0, 1),
    ('money', 1, 0, 2),
    ('body', 1, 0, 3),
    ('mind', 1, 0, 4),
    ('life', 1, 0, 5),
    ('study', 1, 0, 6),
    ('system', 1, 0, 7),
    ('medical', 0, 1, 8);
"""

_VOCAB_SEED = """\
INSERT OR IGNORE INTO vocabularies (namespace, value, label, position) VALUES
    ('commitment_kind', 'task', 'Task', 0),
    ('commitment_kind', 'habit', 'Habit', 1),
    ('commitment_kind', 'deadline', 'Deadline', 2),
    ('commitment_kind', 'chore', 'Chore', 3),
    ('commitment_kind', 'renewal', 'Renewal', 4),
    ('commitment_kind', 'errand', 'Errand', 5),
    ('commitment_status', 'inbox', 'Inbox', 0),
    ('commitment_status', 'todo', 'Todo', 1),
    ('commitment_status', 'doing', 'Doing', 2),
    ('commitment_status', 'waiting', 'Waiting', 3),
    ('commitment_status', 'done', 'Done', 4),
    ('commitment_status', 'cancelled', 'Cancelled', 5),
    ('measurement_kind', 'sleep', 'Sleep', 0),
    ('measurement_kind', 'mood', 'Mood', 1),
    ('measurement_kind', 'energy', 'Energy', 2),
    ('measurement_kind', 'weight', 'Weight', 3),
    ('measurement_kind', 'steps', 'Steps', 4),
    ('measurement_kind', 'resting_hr', 'Resting HR', 5),
    ('measurement_kind', 'hrv', 'HRV', 6),
    ('measurement_kind', 'blood_pressure', 'Blood pressure', 7),
    ('reading_kind', 'book', 'Book', 0),
    ('reading_kind', 'paper', 'Paper', 1),
    ('reading_kind', 'course', 'Course', 2),
    ('reading_kind', 'podcast', 'Podcast', 3),
    ('account_kind', 'checking', 'Checking', 0),
    ('account_kind', 'savings', 'Savings', 1),
    ('account_kind', 'cash', 'Cash', 2),
    ('account_kind', 'credit', 'Credit', 3),
    ('account_kind', 'investment', 'Investment', 4),
    ('contact_relation', 'family', 'Family', 0),
    ('contact_relation', 'friend', 'Friend', 1),
    ('contact_relation', 'colleague', 'Colleague', 2),
    ('document_kind', 'id', 'ID', 0),
    ('document_kind', 'passport', 'Passport', 1),
    ('document_kind', 'insurance', 'Insurance', 2),
    ('document_kind', 'contract', 'Contract', 3),
    ('document_kind', 'warranty', 'Warranty', 4),
    ('workout_kind', 'judo', 'Judo', 0),
    ('workout_kind', 'run', 'Run', 1),
    ('workout_kind', 'bike', 'Bike', 2),
    ('workout_kind', 'swim', 'Swim', 3),
    ('workout_kind', 'strength', 'Strength', 4),
    ('workout_kind', 'walk', 'Walk', 5);
"""

_SOURCE_SEED = """\
INSERT OR IGNORE INTO sources (kind, name, enabled) VALUES
    ('google_calendar', 'Google Calendar', 0),
    ('gmail', 'Gmail', 0),
    ('george_email', 'George email notices', 0),
    ('psd2', 'PSD2 aggregator', 0),
    ('fitbit', 'Fitbit Air', 0),
    ('strava', 'Strava', 0),
    ('sis', 'SIS', 0),
    ('moodle', 'Moodle', 0),
    ('owl', 'OWL', 0),
    ('owncloud', 'ownCloud CalDAV', 0);
"""

# Ego Jinpachi accountability agent (design/11 §11.5). Conversations are
# per-channel; nudges carry a unique dedupe key so a retried job can never
# send the same pressure twice. `ego_state` is a generic key/value cursor
# store (Telegram update offset, last nudge timestamp).
_EGO_SCHEMA = f"""\
CREATE TABLE IF NOT EXISTS ego_conversations (
    id          INTEGER PRIMARY KEY,
    channel     TEXT NOT NULL,
    external_id TEXT,
    title       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (channel, external_id)
);

CREATE TABLE IF NOT EXISTS ego_messages (
    id              INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES ego_conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    meta_json       TEXT NOT NULL DEFAULT '{{}}',
    created_at      TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX IF NOT EXISTS idx_ego_messages_conversation
    ON ego_messages(conversation_id, id);

CREATE TABLE IF NOT EXISTS ego_nudges (
    id           INTEGER PRIMARY KEY,
    kind         TEXT NOT NULL,
    severity     INTEGER NOT NULL DEFAULT 1,
    dedupe_key   TEXT NOT NULL UNIQUE,
    message      TEXT NOT NULL,
    context_json TEXT NOT NULL DEFAULT '{{}}',
    channel      TEXT NOT NULL DEFAULT 'telegram',
    status       TEXT NOT NULL DEFAULT 'pending',
    error        TEXT,
    sent_at      TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX IF NOT EXISTS idx_ego_nudges_created ON ego_nudges(created_at);

CREATE TABLE IF NOT EXISTS ego_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ({_NOW})
);
"""

_EGO_MODULE_SEED = """\
INSERT OR IGNORE INTO modules (name, enabled, experimental, position) VALUES
    ('ego', 1, 0, 9);
"""

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_meta_schema",
        up=lambda conn: run_script(conn, _INITIAL_SCHEMA),
    ),
    Migration(
        version=2,
        name="skills_schema",
        up=lambda conn: run_script(conn, _SKILLS_SCHEMA),
    ),
    Migration(
        version=3,
        name="skill_problem_statements",
        up=lambda conn: run_script(
            conn,
            "ALTER TABLE skill_problems ADD COLUMN statement TEXT NOT NULL DEFAULT '';",
        ),
    ),
    Migration(
        version=4,
        name="skill_problem_solutions",
        up=lambda conn: run_script(
            conn,
            "ALTER TABLE skill_problems ADD COLUMN solution TEXT NOT NULL DEFAULT '';"
            "ALTER TABLE skill_problems ADD COLUMN solution_provenance TEXT NOT NULL DEFAULT '';"
            "ALTER TABLE skill_problems ADD COLUMN solution_source TEXT NOT NULL DEFAULT '';",
        ),
    ),
    Migration(
        version=5,
        name="scheduler_sessions",
        up=lambda conn: run_script(conn, _SCHEDULER_SESSIONS_SCHEMA),
    ),
    Migration(
        version=6,
        name="life_os_platform",
        up=lambda conn: run_script(
            conn,
            _PLATFORM_SCHEMA
            + _MODULE_SEED
            + _VOCAB_SEED
            + _SOURCE_SEED,
        ),
    ),
    Migration(
        version=7,
        name="ego_jinpachi",
        up=lambda conn: run_script(conn, _EGO_SCHEMA + _EGO_MODULE_SEED),
    ),
)
