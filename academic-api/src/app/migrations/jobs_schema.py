"""jobs.db schema migrations — jobs, runs (idempotent), logs.

Design: design/01 §1.4 (jobs.db: "Idempotent, retryable, backpressure"),
design/05 §5.3 (APScheduler jobs; long-running imports via job id +
polling; ``/admin/jobs`` lists runs/logs), design/07 §7.2.1 (alerting on
"job_runs failed count in last 24h").

Idempotency: ``job_runs`` carries ``job_name`` + ``run_key`` with a
``UNIQUE (job_name, run_key)`` constraint — SQLite treats NULLs as
distinct, so ad-hoc runs (``run_key IS NULL``) stay unlimited while keyed
runs (e.g. ``backup:2026-10-20``) can only be scheduled once.

``status`` conventions (no CHECK constraint, so schedulers stay free to
extend): ``queued`` → ``running`` → ``succeeded`` | ``failed`` |
``cancelled``. Log levels: ``debug`` | ``info`` | ``warning`` | ``error``.
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# NOTE: only `--` line comments and no semicolons in string literals —
# statements are split on ';' by base.run_script (see its docstring).
_INITIAL_SCHEMA = f"""\
CREATE TABLE jobs (
    id                 INTEGER PRIMARY KEY,
    name               TEXT NOT NULL UNIQUE,
    kind               TEXT NOT NULL DEFAULT 'recurring',
    schedule           TEXT,
    enabled            INTEGER NOT NULL DEFAULT 1,
    config             TEXT NOT NULL DEFAULT '{{}}',
    max_attempts       INTEGER NOT NULL DEFAULT 3,
    backpressure_limit INTEGER,
    description        TEXT,
    created_at         TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at         TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE job_runs (
    id           INTEGER PRIMARY KEY,
    job_id       INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    job_name     TEXT NOT NULL,
    run_key      TEXT,
    status       TEXT NOT NULL DEFAULT 'queued',
    attempt      INTEGER NOT NULL DEFAULT 1,
    scheduled_at TEXT,
    started_at   TEXT,
    finished_at  TEXT,
    error        TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (job_name, run_key)
);

CREATE TABLE job_logs (
    id      INTEGER PRIMARY KEY,
    run_id  INTEGER NOT NULL REFERENCES job_runs(id) ON DELETE CASCADE,
    ts      TEXT NOT NULL DEFAULT ({_NOW}),
    level   TEXT NOT NULL DEFAULT 'info',
    message TEXT NOT NULL,
    context TEXT
);
"""

# Migration 2: indexes for the hot queries of design/05 §5.3 (/admin/jobs)
# and design/07 §7.2.1 (failed runs in the last 24h, per-run log tail).
_MONITORING_INDEXES = """\
CREATE INDEX idx_job_runs_status_started ON job_runs(status, started_at);
CREATE INDEX idx_job_runs_job ON job_runs(job_name, created_at);
CREATE INDEX idx_job_logs_run ON job_logs(run_id, ts);
"""

_IMPORT_JOBS_SCHEMA = f"""\
CREATE TABLE import_jobs (
    job_id      TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    status      TEXT NOT NULL,
    run_id      INTEGER REFERENCES job_runs(id) ON DELETE SET NULL,
    summary     TEXT NOT NULL DEFAULT '{{}}',
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_import_jobs_created ON import_jobs(created_at DESC);
CREATE INDEX idx_import_jobs_kind_status ON import_jobs(kind, status, created_at DESC);
"""

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_jobs_schema",
        up=lambda conn: run_script(conn, _INITIAL_SCHEMA),
    ),
    Migration(
        version=2,
        name="jobs_monitoring_indexes",
        up=lambda conn: run_script(conn, _MONITORING_INDEXES),
    ),
    Migration(
        version=3,
        name="import_jobs",
        up=lambda conn: run_script(conn, _IMPORT_JOBS_SCHEMA),
    ),
)
