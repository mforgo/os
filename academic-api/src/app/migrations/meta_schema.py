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
CREATE TABLE scheduler_sessions (
    session_id    TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW}),
    payload       TEXT NOT NULL DEFAULT '{{}}'
);

CREATE INDEX idx_scheduler_sessions_created ON scheduler_sessions(created_at);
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
)
