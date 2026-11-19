"""APScheduler wiring."""

from __future__ import annotations

import logging
import weakref
from datetime import datetime, timezone
from typing import Any

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
except Exception as e:  # pragma: no cover
    raise

from .registry import JobContext, JobRegistry, run_job_now


def _make_trigger(schedule: str | dict[str, Any] | None):
    if schedule is None:
        return None
    if isinstance(schedule, str):
        # 5-field (min hour dom mon dow) or 6-field (sec min hour dom mon dow) cron string
        try:
            parts = schedule.strip().split()
            if len(parts) == 5:
                return CronTrigger(minute=parts[0], hour=parts[1], day=parts[2], month=parts[3], day_of_week=parts[4])
            if len(parts) == 6:
                return CronTrigger(second=parts[0], minute=parts[1], hour=parts[2], day=parts[3], month=parts[4], day_of_week=parts[5])
        except Exception:
            pass
        return None
    if isinstance(schedule, dict):
        if schedule.get("type") == "interval":
            kwargs = {k: v for k, v in schedule.items() if k != "type"}
            return IntervalTrigger(**kwargs)
        if schedule.get("type") == "cron":
            kwargs = {k: v for k, v in schedule.items() if k != "type"}
            return CronTrigger(**kwargs)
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
    # APScheduler uses these params on jobs; set defaults
    for job_def in registry.list():
        if not getattr(job_def, "enabled", True):
            continue
        trigger = _make_trigger(job_def.schedule)

        def _make_job(name: str, schedule: str | dict[str, Any] | None):
            def _job():
                try:
                    run_job_now(registry, name, ctx=ctx, force=False, run_key=scheduled_run_key(name, schedule))
                except Exception:
                    logger = ctx.logger or logging.getLogger("academic.jobs")
                    logger.exception("Scheduled job %s failed", name)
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
        except Exception:
            pass
    return scheduler


def start_scheduler(app) -> BackgroundScheduler | None:
    scheduler = getattr(app.extensions, "get", lambda k, d=None: app.extensions.get(k, d) if hasattr(app, "extensions") else d)("academic_scheduler") if hasattr(app, "extensions") else None
    # easier way
    try:
        if not hasattr(app, "extensions"):
            app.extensions = {}
    except Exception:
        pass
    scheduler = app.extensions.get("academic_scheduler")
    if scheduler is not None:
        try:
            if getattr(scheduler, "running", False):
                return scheduler
        except Exception:
            pass
    # build if not present
    try:
        from .registry import JobRegistry
        from .tasks import register_default_jobs
        from .registry import JobContext

        registry = app.extensions.get("academic_jobs_registry")
        if registry is None:
            registry = JobRegistry()
            register_default_jobs(registry)
            app.extensions["academic_jobs_registry"] = registry
        ctx = app.extensions.get("academic_jobs_ctx") or JobContext()
        # Jobs that need Flask state (e.g. scheduled exports) reach the app
        # through the context; a weak proxy avoids keeping the app (and its
        # scheduler thread) alive after the owner drops it.
        try:
            ctx.app = weakref.proxy(app)
        except TypeError:  # pragma: no cover - non-weakrefable custom app
            ctx.app = None
        app.extensions["academic_jobs_ctx"] = ctx
        scheduler = build_scheduler(registry, ctx)
        app.extensions["academic_scheduler"] = scheduler
    except Exception:
        # create empty scheduler as fallback
        try:
            scheduler = BackgroundScheduler(timezone="Europe/Prague")
            app.extensions["academic_scheduler"] = scheduler
        except Exception:
            pass
    try:
        if scheduler is not None and not getattr(scheduler, "running", False):
            scheduler.start()
    except Exception:
        pass
    return scheduler


def shutdown_scheduler(app) -> None:
    try:
        if not hasattr(app, "extensions"):
            return
        scheduler = app.extensions.get("academic_scheduler")
        if scheduler is None:
            return
        try:
            if getattr(scheduler, "running", False):
                scheduler.shutdown(wait=False)
        except Exception:
            try:
                scheduler.shutdown()
            except Exception:
                pass
        # safe to call twice
    except Exception:
        pass
