"""Admin jobs API blueprint."""

from __future__ import annotations

import json
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, error_response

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
    if get_db is not None:
        try:
            return get_db("jobs")
        except Exception:
            return None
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
                    try:
                        run_id = row["id"]
                        status = row["status"]
                        error = row["error"]
                        started_at = row["started_at"]
                        finished_at = row["finished_at"]
                    except Exception:
                        run_id, status, error, started_at, finished_at = row[:5]
                    summary = error if status == "failed" and error else None
                    if summary is None:
                        try:
                            log_row = conn.execute(
                                "SELECT message FROM job_logs WHERE run_id = ? ORDER BY id DESC LIMIT 1",
                                (run_id,),
                            ).fetchone()
                            if log_row is not None:
                                summary = log_row["message"] if hasattr(log_row, "keys") else log_row[0]
                        except Exception:
                            summary = None
                    last_run = {
                        "id": run_id,
                        "status": status,
                        "summary": summary,
                        "started_at": started_at,
                        "finished_at": finished_at,
                    }
            except Exception:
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
                try:
                    runs.append(
                        {
                            "id": row["id"],
                            "status": row["status"],
                            "started_at": row["started_at"],
                            "finished_at": row["finished_at"],
                            "error": row["error"],
                            "run_key": row["run_key"],
                        }
                    )
                except Exception:
                    runs.append(
                        {
                            "id": row[0],
                            "status": row[1],
                            "started_at": row[2],
                            "finished_at": row[3],
                            "error": row[4],
                            "run_key": row[5],
                        }
                    )
            # get logs for recent runs
            if runs:
                run_ids = [r["id"] for r in runs]
                placeholders = ",".join("?" for _ in run_ids)
                cur = conn.execute(
                    f"SELECT id, run_id, ts, level, message FROM job_logs WHERE run_id IN ({placeholders}) ORDER BY id ASC",
                    run_ids,
                )
                for row in cur.fetchall():
                    try:
                        logs.append(
                            {
                                "id": row["id"],
                                "run_id": row["run_id"],
                                "ts": row["ts"],
                                "level": row["level"],
                                "message": row["message"],
                            }
                        )
                    except Exception:
                        logs.append(
                            {
                                "id": row[0],
                                "run_id": row[1],
                                "ts": row[2],
                                "level": row[3],
                                "message": row[4],
                            }
                        )
        except Exception:
            pass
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
    except Exception as e:
        return {"ok": False, "summary": str(e), "counters": {}, "run_id": None}, 200
    return {
        "ok": bool(result.ok),
        "summary": result.summary,
        "counters": result.counters,
        "run_id": result.run_id,
    }, 200
