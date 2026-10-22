"""meta.db schema migrations — config, manifests, migration bookkeeping.

Design: design/01 §1.4 (meta.db: config, migrations, export_manifests,
backup_manifests — "System state, checksums"), design/05 §5.3
(``/admin/config`` GET/PATCH feature flags), design/07 §7.1.2 (backup
manifest: paths, sizes, sha256, db_sizes, wal_checkpointed_at),
design/07 §7.3.2 (export manifest: export_id, created_at, created_by,
scopes, files[{path,size,sha256}], schema_versions, includes_secrets).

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

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_meta_schema",
        up=lambda conn: run_script(conn, _INITIAL_SCHEMA),
    ),
)
