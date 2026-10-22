"""Job registry, context, results, and execution logic."""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

try:
    from app.db import get_db
except Exception:  # pragma: no cover - defensive
    get_db = None  # type: ignore


class JobError(Exception):
    """Base exception for job-related errors."""


@dataclass
class JobContext:
    """Context passed to jobs."""

    config: Any = None
    get_db: Callable[[str], sqlite3.Connection] | None = None
    logger: logging.Logger | None = None

    def __post_init__(self) -> None:
        if self.get_db is None:
            if get_db is not None:
                self.get_db = get_db  # type: ignore
        if self.logger is None:
            self.logger = logging.getLogger("academic.jobs")


@dataclass
class JobResult:
    """Result of a job execution."""

    ok: bool
    summary: str
    counters: dict[str, Any] = field(default_factory=dict)
    run_id: int | None = None


@dataclass
class JobDefinition:
    name: str
    func: Callable[[JobContext], JobResult]
    description: str = ""
    schedule: str | dict[str, Any] | None = None
    idempotency_scope: str = "manual"
    enabled_by_default: bool = True
    enabled: bool = True


class JobRegistry:
    """Registry mapping job name to callable + metadata."""

    def __init__(self) -> None:
        self._jobs: dict[str, JobDefinition] = {}

    def register(
        self,
        name: str,
        func: Callable[[JobContext], JobResult],
        *,
        description: str = "",
        schedule: str | dict[str, Any] | None = None,
        idempotency_scope: str = "manual",
        enabled_by_default: bool = True,
        enabled: bool | None = None,
    ) -> None:
        if enabled is None:
            enabled = enabled_by_default
        self._jobs[name] = JobDefinition(
            name=name,
            func=func,
            description=description,
            schedule=schedule,
            idempotency_scope=idempotency_scope,
            enabled_by_default=enabled_by_default,
            enabled=bool(enabled),
        )

    def get(self, name: str) -> JobDefinition | None:
        return self._jobs.get(name)

    def list(self) -> list[JobDefinition]:
        return list(self._jobs.values())

    def names(self) -> list[str]:
        return list(self._jobs.keys())


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _get_jobs_db(ctx: JobContext) -> sqlite3.Connection | None:
    if ctx.get_db is not None:
        try:
            return ctx.get_db("jobs")
        except Exception:
            return None
    if get_db is not None:
        try:
            return get_db("jobs")
        except Exception:
            return None
    return None


def _ensure_job_row(conn: sqlite3.Connection, job_name: str) -> int | None:
    try:
        cur = conn.execute("SELECT id FROM jobs WHERE name = ?", (job_name,))
        row = cur.fetchone()
        if row is not None:
            # sqlite3.Row or tuple
            try:
                return int(row["id"])  # type: ignore
            except Exception:
                return int(row[0])  # type: ignore
        conn.execute(
            "INSERT OR IGNORE INTO jobs (name, kind, schedule, enabled, config, description) VALUES (?, ?, ?, ?, ?, ?)",
            (job_name, "recurring", None, 1, "{}", ""),
        )
        conn.commit()
        cur = conn.execute("SELECT id FROM jobs WHERE name = ?", (job_name,))
        row = cur.fetchone()
        if row is None:
            return None
        try:
            return int(row["id"])  # type: ignore
        except Exception:
            return int(row[0])  # type: ignore
    except Exception:
        return None


def run_job_now(
    registry: JobRegistry,
    name: str,
    *,
    ctx: JobContext | None = None,
    force: bool = False,
    run_key: str | None = None,
) -> JobResult:
    """Execute a job synchronously with logging and idempotency.

    Idempotency contract: ``run_key=None`` (manual/ad-hoc) always executes and
    records a NULL ``run_key``; a supplied ``run_key`` (one scheduled occurrence)
    is skipped when the same ``(job_name, run_key)`` already *succeeded*, unless
    ``force=True``. Failed or still-running attempts never block a retry with the
    same key.
    """
    if ctx is None:
        ctx = JobContext()
    if ctx.logger is None:
        ctx.logger = logging.getLogger("academic.jobs")

    job_def = registry.get(name)
    if job_def is None:
        raise JobError(f"Unknown job: {name}")

    conn = _get_jobs_db(ctx)
    persistence_available = conn is not None

    existing_run_id = None
    if conn is not None and run_key is not None:
        try:
            cur = conn.execute(
                "SELECT id, status FROM job_runs WHERE job_name = ? AND run_key = ? ORDER BY id DESC LIMIT 1",
                (name, run_key),
            )
            existing = cur.fetchone()
            if existing is not None:
                try:
                    existing_run_id = int(existing["id"])  # type: ignore
                    existing_status = existing["status"]  # type: ignore
                except Exception:
                    existing_run_id = int(existing[0])  # type: ignore
                    existing_status = existing[1]  # type: ignore
                if existing_status == "succeeded" and not force:
                    return JobResult(
                        ok=True,
                        summary="skipped (already succeeded)",
                        counters={"skipped": 1},
                        run_id=existing_run_id,
                    )
        except Exception:
            existing_run_id = None

    job_id = None
    run_id = None
    started_at = _utcnow_iso()
    if persistence_available and conn is not None:
        try:
            job_id = _ensure_job_row(conn, name)
            if existing_run_id is not None:
                # UNIQUE(job_name, run_key): a keyed retry/force reuses the row
                conn.execute(
                    "UPDATE job_runs SET status = 'running', attempt = attempt + 1, started_at = ?, finished_at = NULL, error = NULL WHERE id = ?",
                    (started_at, existing_run_id),
                )
                run_id = existing_run_id
            else:
                cur = conn.execute(
                    "INSERT INTO job_runs (job_id, job_name, run_key, status, attempt, started_at, created_at) VALUES (?, ?, ?, 'running', 1, ?, ?)",
                    (job_id, name, run_key, started_at, started_at),
                )
                run_id = cur.lastrowid
            conn.commit()
            # log start
            try:
                conn.execute(
                    "INSERT INTO job_logs (run_id, ts, level, message) VALUES (?, ?, 'info', ?)",
                    (run_id, started_at, f"Job {name} started"),
                )
                conn.commit()
            except Exception:
                pass
        except Exception:
            persistence_available = False  # mark as unavailable if writing fails

    try:
        result = job_def.func(ctx)
        finished_at = _utcnow_iso()
        if persistence_available and conn is not None and run_id is not None:
            try:
                status = "succeeded" if result.ok else "failed"
                conn.execute(
                    "UPDATE job_runs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
                    (status, finished_at, None if result.ok else result.summary, run_id),
                )
                conn.execute(
                    "INSERT INTO job_logs (run_id, ts, level, message) VALUES (?, ?, ?, ?)",
                    (run_id, finished_at, "info" if result.ok else "error", result.summary),
                )
                conn.commit()
            except Exception:
                pass
        if result.run_id is None and run_id is not None:
            result.run_id = run_id
        return result
    except Exception as e:
        finished_at = _utcnow_iso()
        err_msg = str(e)
        if persistence_available and conn is not None and run_id is not None:
            try:
                conn.execute(
                    "UPDATE job_runs SET status = 'failed', finished_at = ?, error = ? WHERE id = ?",
                    (finished_at, err_msg, run_id),
                )
                conn.execute(
                    "INSERT INTO job_logs (run_id, ts, level, message) VALUES (?, ?, 'error', ?)",
                    (run_id, finished_at, err_msg),
                )
                conn.commit()
            except Exception:
                pass
        return JobResult(ok=False, summary=err_msg, counters={}, run_id=run_id)
