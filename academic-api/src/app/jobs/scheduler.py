"""APScheduler wiring."""

from __future__ import annotations

import logging
import weakref
from datetime import datetime, timezone
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.logging_utils import get_logger, log_exception

from .registry import JobContext, JobRegistry, run_job_now


def _make_trigger(schedule: str | dict[str, Any] | None):
    if schedule is None:
        return None
    if isinstance(schedule, str):
        try:
            parts = schedule.strip().split()
            if len(parts) == 5:
                return CronTrigger(minute=parts[0], hour=parts[1], day=parts[2], month=parts[3], day_of_week=parts[4])
            if len(parts) == 6:
                return CronTrigger(second=parts[0], minute=parts[1], hour=parts[2], day=parts[3], month=parts[4], day_of_week=parts[5])
        except Exception as exc:
            log_exception(get_logger("academic.jobs"), "scheduler.trigger_parse_failed", exc, schedule=schedule)
            return None
        return None
    if isinstance(schedule, dict):
        try:
            if schedule.get("type") == "interval":
                kwargs = {k: v for k, v in schedule.items() if k != "type"}
                return IntervalTrigger(**kwargs)
            if schedule.get("type") == "cron":
                kwargs = {k: v for k, v in schedule.items() if k != "type"}
                return CronTrigger(**kwargs)
        except Exception as exc:
            log_exception(get_logger("academic.jobs"), "scheduler.trigger_build_failed", exc, schedule=schedule)
            return None
    return None


_INTERVAL_UNIT_SECONDS = {
    "weeks": 7 * 24 * 3600,
    "days": 24 * 3600,
    "hours": 3600,
    "minutes": 60,
    "seconds": 1,
}


def scheduled_run_key(name: str, schedule: str | dict[str, Any] | None, now: datetime | None = None) -> str:
    """Deterministic key for one scheduled occurrence: same fire slot ⇒ same key.

    Interval schedules bucket epoch seconds by the interval period; cron schedules
    truncate to the fire grid (minute, or second when the trigger has seconds).
    """
    now = now or datetime.now(timezone.utc)
    if isinstance(schedule, dict) and schedule.get("type") == "interval":
        period = sum(int(schedule[unit]) * mult for unit, mult in _INTERVAL_UNIT_SECONDS.items() if unit in schedule)
        if period > 0:
            return f"scheduled:{name}:{int(now.timestamp()) // period}"
    has_seconds = (isinstance(schedule, dict) and "second" in schedule) or (
        isinstance(schedule, str) and len(schedule.strip().split()) == 6
    )
    fmt = "%Y-%m-%dT%H:%M:%S" if has_seconds else "%Y-%m-%dT%H:%M"
    return f"scheduled:{name}:{now.strftime(fmt)}"


def build_scheduler(registry: JobRegistry, ctx: JobContext, *, timezone: str = "Europe/Prague") -> BackgroundScheduler:
    scheduler = BackgroundScheduler(timezone=timezone)
    logger = ctx.logger or get_logger("academic.jobs")
    for job_def in registry.list():
        if not getattr(job_def, "enabled", True):
            continue
        trigger = _make_trigger(job_def.schedule)
        if trigger is None and job_def.schedule is not None:
            logger.warning("scheduler: skipping job %s due to invalid schedule %r", job_def.name, job_def.schedule)
            continue

        def _make_job(name: str, schedule: str | dict[str, Any] | None):
            def _job():
                try:
                    run_job_now(registry, name, ctx=ctx, force=False, run_key=scheduled_run_key(name, schedule))
                except Exception as exc:
                    log_exception(logger, "scheduler.scheduled_run_failed", exc, job=name)
            return _job

        try:
            scheduler.add_job(
                _make_job(job_def.name, job_def.schedule),
                trigger=trigger,
                id=job_def.name,
                name=job_def.name,
                coalesce=True,
                max_instances=1,
                misfire_grace_time=60,
                replace_existing=True,
            )
        except Exception as exc:
            log_exception(logger, "scheduler.add_job_failed", exc, job=job_def.name)
    return scheduler


def start_scheduler(app) -> BackgroundScheduler | None:
    if not hasattr(app, "extensions"):
        app.extensions = {}
    scheduler = app.extensions.get("academic_scheduler")
    if scheduler is not None and getattr(scheduler, "running", False):
        return scheduler
    logger = getattr(app, "logger", get_logger("academic.jobs"))
    try:
        from .registry import JobContext, JobRegistry
        from .tasks import register_default_jobs

        registry = app.extensions.get("academic_jobs_registry")
        if registry is None:
            registry = JobRegistry()
            register_default_jobs(registry)
            app.extensions["academic_jobs_registry"] = registry
        ctx = app.extensions.get("academic_jobs_ctx") or JobContext(logger=get_logger("academic.jobs"))
        try:
            ctx.app = weakref.proxy(app)
        except TypeError:  # pragma: no cover - non-weakrefable custom app
            ctx.app = app
        app.extensions["academic_jobs_ctx"] = ctx
        scheduler = build_scheduler(registry, ctx)
        app.extensions["academic_scheduler"] = scheduler
    except Exception as exc:
        log_exception(logger, "scheduler.build_failed", exc)
        app.extensions["academic_scheduler_error"] = str(exc) or type(exc).__name__
        return None
    try:
        if not getattr(scheduler, "running", False):
            scheduler.start()
    except Exception as exc:
        log_exception(logger, "scheduler.start_failed", exc)
        app.extensions["academic_scheduler_error"] = str(exc) or type(exc).__name__
        return scheduler
    app.extensions.pop("academic_scheduler_error", None)
    return scheduler


def shutdown_scheduler(app) -> None:
    if not hasattr(app, "extensions"):
        return
    scheduler = app.extensions.get("academic_scheduler")
    if scheduler is None:
        return
    logger = getattr(app, "logger", get_logger("academic.jobs"))
    try:
        if getattr(scheduler, "running", False):
            scheduler.shutdown(wait=False)
    except Exception as exc:
        log_exception(logger, "scheduler.shutdown_failed", exc)
        try:
            scheduler.shutdown()
        except Exception as exc2:
            log_exception(logger, "scheduler.shutdown_forced_failed", exc2)
