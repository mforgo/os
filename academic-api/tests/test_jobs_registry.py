from app import create_app
from app.config import AppConfig
from app.db import init_db
from app.jobs import JobContext, JobRegistry, JobResult, run_job_now
from app.jobs.tasks import register_default_jobs


def test_registry_registration_and_lookup():
    registry = JobRegistry()
    register_default_jobs(registry)
    names = set(registry.names())
    for expected in [
        "apkg_import",
        "mff_refresh",
        "optimizer",
        "backups",
        "exports",
        "health_ping",
    ]:
        assert expected in names
    # The apkg import job is manual-only: queued by the endpoint, never fired
    # by the background scheduler.
    assert registry.get("apkg_import").enabled is False
    assert registry.get("apkg_import").schedule is None
    job = registry.get("mff_refresh")
    assert job is not None
    assert job.name == "mff_refresh"


def test_manual_runs_always_execute_and_record_null_run_keys(tmp_path):
    """Consecutive manual runs (run_key=None) all execute; each records a NULL run_key row."""
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        registry = JobRegistry()

        calls = {"count": 0}

        def dummy(ctx: JobContext) -> JobResult:
            calls["count"] += 1
            return JobResult(ok=True, summary="done", counters={"n": calls["count"]})

        registry.register("dummy", dummy)
        res1 = run_job_now(registry, "dummy", force=False)
        assert res1.ok
        assert "skipped" not in res1.summary
        res2 = run_job_now(registry, "dummy", force=False)
        assert res2.ok
        assert "skipped" not in res2.summary
        assert calls["count"] == 2  # both manual runs executed
        res3 = run_job_now(registry, "dummy", force=True)
        assert res3.ok
        assert calls["count"] == 3  # force remains accepted on the manual path

        # SQLite UNIQUE(job_name, run_key) treats NULLs as distinct → one row per manual run
        from app.db import get_db

        conn = get_db("jobs")
        rows = conn.execute("SELECT run_key FROM job_runs WHERE job_name='dummy' ORDER BY id").fetchall()
        assert len(rows) == 3
        assert all(row["run_key"] is None for row in rows)


def test_keyed_run_skipped_after_success_force_reruns(tmp_path):
    """Same supplied run_key: second run skipped after success; force=True re-runs."""
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        registry = JobRegistry()

        calls = {"count": 0}

        def dummy(ctx: JobContext) -> JobResult:
            calls["count"] += 1
            return JobResult(ok=True, summary="done", counters={"n": calls["count"]})

        registry.register("dummy", dummy)
        key = "scheduled:2026-10-20T09:00"
        res1 = run_job_now(registry, "dummy", force=False, run_key=key)
        assert res1.ok
        assert "skipped" not in res1.summary
        res2 = run_job_now(registry, "dummy", force=False, run_key=key)
        assert res2.ok
        assert res2.summary == "skipped (already succeeded)"
        assert calls["count"] == 1  # second keyed run deduplicated
        res3 = run_job_now(registry, "dummy", force=True, run_key=key)
        assert res3.ok
        assert "skipped" not in res3.summary
        assert calls["count"] == 2  # force bypasses keyed idempotency


def test_failed_keyed_run_does_not_block_retry(tmp_path):
    """A failed run records 'failed' and does NOT block a later retry with the same run_key."""
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        registry = JobRegistry()

        calls = {"count": 0}

        def flaky(ctx: JobContext) -> JobResult:
            calls["count"] += 1
            if calls["count"] == 1:
                raise ValueError("deliberate failure")
            return JobResult(ok=True, summary="recovered")

        registry.register("flaky", flaky)
        key = "scheduled:2026-10-20T03:00"
        res1 = run_job_now(registry, "flaky", run_key=key)
        assert not res1.ok
        assert "deliberate failure" in res1.summary
        res2 = run_job_now(registry, "flaky", run_key=key)
        assert res2.ok
        assert res2.summary == "recovered"  # only SUCCESS blocks; the failure was retried
        assert calls["count"] == 2

        from app.db import get_db

        conn = get_db("jobs")
        cur = conn.execute(
            "SELECT status FROM job_runs WHERE job_name='flaky' AND run_key=? ORDER BY id DESC LIMIT 1",
            (key,),
        )
        row = cur.fetchone()
        assert row is not None
        assert row["status"] == "succeeded"
