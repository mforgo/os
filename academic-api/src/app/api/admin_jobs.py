"""Admin jobs API blueprint."""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, error_response
from app.logging_utils import get_logger, log_exception

try:
    from app.db import get_db
except Exception:
    get_db = None  # type: ignore

from app.jobs import JobContext, JobRegistry, JobResult, run_job_now
from app.jobs.tasks import register_default_jobs

bp = Blueprint("admin_jobs", __name__)


@bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _get_registry() -> JobRegistry:
    try:
        if hasattr(current_app, "extensions") and current_app.extensions.get("academic_jobs_registry") is not None:
            return current_app.extensions["academic_jobs_registry"]
    except Exception:
        pass
    registry = JobRegistry()
    register_default_jobs(registry)
    try:
        if hasattr(current_app, "extensions"):
            current_app.extensions["academic_jobs_registry"] = registry
    except Exception:
        pass
    return registry


def _get_ctx() -> JobContext:
    try:
        if hasattr(current_app, "extensions") and current_app.extensions.get("academic_jobs_ctx") is not None:
            return current_app.extensions["academic_jobs_ctx"]
    except Exception:
        pass
    ctx = JobContext()
    try:
        if hasattr(current_app, "extensions"):
            current_app.extensions["academic_jobs_ctx"] = ctx
    except Exception:
        pass
    return ctx


def _get_jobs_conn():
    if get_db is None:
        return None
    try:
        return get_db("jobs")
    except Exception as exc:
        log_exception(get_logger("academic.jobs"), "jobs.db_unavailable", exc)
        return None


@bp.get("/admin/jobs")
def list_jobs():
    registry = _get_registry()
    conn = _get_jobs_conn()
    jobs = []
    for job_def in registry.list():
        last_run = None
        if conn is not None:
            try:
                cur = conn.execute(
                    "SELECT id, status, started_at, finished_at, error "
                    "FROM job_runs WHERE job_name = ? ORDER BY id DESC LIMIT 1",
                    (job_def.name,),
                )
                row = cur.fetchone()
                if row is not None:
                    run_id = row["id"] if hasattr(row, "keys") else row[0]
                    status = row["status"] if hasattr(row, "keys") else row[1]
                    started_at = row["started_at"] if hasattr(row, "keys") else row[2]
                    finished_at = row["finished_at"] if hasattr(row, "keys") else row[3]
                    error = row["error"] if hasattr(row, "keys") else row[4]
                    summary = error if status == "failed" and error else None
                    if summary is None:
                        try:
                            log_row = conn.execute(
                                "SELECT message FROM job_logs WHERE run_id = ? ORDER BY id DESC LIMIT 1",
                                (run_id,),
                            ).fetchone()
                            if log_row is not None:
                                summary = log_row["message"] if hasattr(log_row, "keys") else log_row[0]
                        except Exception as exc:
                            log_exception(get_logger("academic.jobs"), "jobs.last_run_log_failed", exc, job=job_def.name, run_id=run_id)
                    last_run = {
                        "id": run_id,
                        "status": status,
                        "summary": summary,
                        "started_at": started_at,
                        "finished_at": finished_at,
                    }
            except Exception as exc:
                log_exception(get_logger("academic.jobs"), "jobs.last_run_query_failed", exc, job=job_def.name)
                last_run = None
        jobs.append(
            {
                "name": job_def.name,
                "description": job_def.description,
                "schedule": job_def.schedule,
                "enabled": job_def.enabled,
                "idempotency_scope": job_def.idempotency_scope,
                "last_run": last_run,
            }
        )
    return {"jobs": jobs}, 200


@bp.get("/admin/jobs/<name>")
def get_job(name: str):
    registry = _get_registry()
    job_def = registry.get(name)
    if job_def is None:
        raise NotFoundError(f"Job {name} not found")
    conn = _get_jobs_conn()
    runs = []
    logs = []
    if conn is not None:
        try:
            cur = conn.execute(
                "SELECT id, status, started_at, finished_at, error, run_key FROM job_runs WHERE job_name = ? ORDER BY id DESC LIMIT 20",
                (name,),
            )
            for row in cur.fetchall():
                runs.append(
                    {
                        "id": row["id"] if hasattr(row, "keys") else row[0],
                        "status": row["status"] if hasattr(row, "keys") else row[1],
                        "started_at": row["started_at"] if hasattr(row, "keys") else row[2],
                        "finished_at": row["finished_at"] if hasattr(row, "keys") else row[3],
                        "error": row["error"] if hasattr(row, "keys") else row[4],
                        "run_key": row["run_key"] if hasattr(row, "keys") else row[5],
                    }
                )
            if runs:
                run_ids = [r["id"] for r in runs]
                placeholders = ",".join("?" for _ in run_ids)
                cur = conn.execute(
                    f"SELECT id, run_id, ts, level, message FROM job_logs WHERE run_id IN ({placeholders}) ORDER BY id ASC",
                    run_ids,
                )
                for row in cur.fetchall():
                    logs.append(
                        {
                            "id": row["id"] if hasattr(row, "keys") else row[0],
                            "run_id": row["run_id"] if hasattr(row, "keys") else row[1],
                            "ts": row["ts"] if hasattr(row, "keys") else row[2],
                            "level": row["level"] if hasattr(row, "keys") else row[3],
                            "message": row["message"] if hasattr(row, "keys") else row[4],
                        }
                    )
        except Exception as exc:
            log_exception(get_logger("academic.jobs"), "jobs.detail_query_failed", exc, job=name)
    return {
        "job": {
            "name": job_def.name,
            "description": job_def.description,
            "schedule": job_def.schedule,
            "enabled": job_def.enabled,
            "idempotency_scope": job_def.idempotency_scope,
        },
        "runs": runs,
        "logs": logs,
    }, 200


@bp.post("/admin/jobs/<name>/run")
def run_job(name: str):
    """Trigger a job synchronously.

    Manual invocations are ad-hoc (``run_key=None``) and always execute; the
    ``force`` body flag is accepted for backward compatibility and passed through.
    Unknown job → 404 structured error; job raising → 200 with ``ok:false``.
    """
    registry = _get_registry()
    job_def = registry.get(name)
    if job_def is None:
        raise NotFoundError(f"Job {name} not found")
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force", False)) if isinstance(data, dict) else False
    ctx = _get_ctx()
    try:
        result = run_job_now(registry, name, ctx=ctx, force=force)
    except Exception as exc:
        log_exception(get_logger("academic.jobs"), "jobs.run_failed", exc, job=name)
        return {"ok": False, "summary": "Job execution failed", "error_type": type(exc).__name__, "counters": {}, "run_id": None}, 200
    return {
        "ok": bool(result.ok),
        "summary": result.summary,
        "counters": result.counters,
        "run_id": result.run_id,
    }, 200
