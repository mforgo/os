from datetime import datetime as _dt

from app import create_app
from app.config import AppConfig
from app.db import init_db
from app.jobs import JobContext, JobRegistry, JobResult, build_scheduler, start_scheduler, shutdown_scheduler
from app.jobs.tasks import register_default_jobs


def test_scheduler_build_and_start_shutdown(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    registry = JobRegistry()
    register_default_jobs(registry)
    ctx = JobContext()
    scheduler = build_scheduler(registry, ctx)
    # one job per enabled registry entry
    jobs = scheduler.get_jobs()
    enabled_count = sum(1 for j in registry.list() if getattr(j, "enabled", True))
    assert len(jobs) == enabled_count
    # start/shutdown idempotent
    start_scheduler(app)
    start_scheduler(app)
    shutdown_scheduler(app)
    shutdown_scheduler(app)


def test_scheduled_double_fire_deduplicated(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        registry = JobRegistry()

        calls = {"count": 0}

        def dummy(ctx: JobContext) -> JobResult:
            calls["count"] += 1
            return JobResult(ok=True, summary="done")

        registry.register("dummy", dummy, schedule={"type": "cron", "hour": 9, "minute": 0})
        scheduler = build_scheduler(registry, JobContext())
        job = scheduler.get_job("dummy")
        assert job is not None

        class _FixedDateTime(_dt):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 20, 9, 0, 0, tzinfo=tz)

        monkeypatch.setattr("app.jobs.scheduler.datetime", _FixedDateTime)
        job.func()  # first fire of the 09:00 occurrence
        job.func()  # double-fire of the same occurrence
        assert calls["count"] == 1  # deduplicated by deterministic run_key

        class _NextDay(_dt):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 10, 21, 9, 0, 0, tzinfo=tz)

        monkeypatch.setattr("app.jobs.scheduler.datetime", _NextDay)
        job.func()  # next day's 09:00 occurrence has a different key
        assert calls["count"] == 2
