import tempfile
from pathlib import Path

from app import create_app
from app.config import AppConfig
from app.db import init_db
from app.jobs import JobContext, JobRegistry, JobResult, run_job_now
from app.jobs.tasks import backups_task, mff_refresh_task, register_default_jobs


def test_job_runs_written_with_success_and_failure(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        registry = JobRegistry()

        def ok_job(ctx: JobContext) -> JobResult:
            return JobResult(ok=True, summary="ok", counters={"x": 1})

        def fail_job(ctx: JobContext) -> JobResult:
            raise ValueError("deliberate failure")

        registry.register("ok_job", ok_job)
        registry.register("fail_job", fail_job)

        res_ok = run_job_now(registry, "ok_job")
        assert res_ok.ok

        res_fail = run_job_now(registry, "fail_job")
        assert not res_fail.ok
        assert "deliberate failure" in res_fail.summary

        # Check DB
        from app.db import get_db

        conn = get_db("jobs")
        cur = conn.execute("SELECT status FROM job_runs WHERE job_name='ok_job' ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        assert row is not None
        status = row["status"] if hasattr(row, "status") else row[0]
        assert status == "succeeded"

        cur = conn.execute("SELECT status, error FROM job_runs WHERE job_name='fail_job' ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        assert row is not None
        status = row["status"] if hasattr(row, "status") else row[0]
        error = row["error"] if hasattr(row, "error") else row[1]
        assert status == "failed"
        assert error is not None


def test_backups_produces_db_and_sha256(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        from app import db

        ctx = JobContext()
        res = backups_task(ctx)
        assert res.ok
        backups_dir = Path.home() / ".local" / "share" / "academic-os" / "backups"
        found_db = list(backups_dir.glob("*.db"))
        found_sha = list(backups_dir.glob("*.sha256"))
        assert len(found_db) > 0
        assert len(found_sha) > 0
        import hashlib

        for dbf in found_db:
            shaf = dbf.with_suffix(dbf.suffix + ".sha256")
            if shaf.exists():
                content = shaf.read_text()
                h = hashlib.sha256(dbf.read_bytes()).hexdigest()
                assert h in content


def test_mff_refresh_skips_sis_when_flags_off(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        monkeypatch.delenv("SIS_AUTOMATION", raising=False)
        monkeypatch.delenv("SIS_ENABLED", raising=False)
        monkeypatch.setenv("SIS_AUTOMATION", "false")
        monkeypatch.setenv("SIS_ENABLED", "false")
        res = mff_refresh_task(JobContext())
        assert res.ok
        assert "skipped" in res.summary.lower() or "SIS" in res.summary
