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
        monkeypatch.delenv("RECODEX_ACCESS_TOKEN", raising=False)
        monkeypatch.delenv("RECODEX_TOKEN", raising=False)
        monkeypatch.setenv("SIS_AUTOMATION", "false")
        monkeypatch.setenv("SIS_ENABLED", "false")
        res = mff_refresh_task(JobContext())
        assert res.ok
        assert "skipped" in res.summary.lower() or "SIS" in res.summary


def test_mff_refresh_skips_recodex_without_token(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        monkeypatch.delenv("RECODEX_ACCESS_TOKEN", raising=False)
        monkeypatch.delenv("RECODEX_TOKEN", raising=False)
        monkeypatch.setenv("SIS_AUTOMATION", "false")
        monkeypatch.setenv("SIS_ENABLED", "false")

        res = mff_refresh_task(JobContext())

        assert res.ok
        assert res.counters["recodex"] == "skipped"
        assert "not configured" in res.summary


def test_mff_refresh_runs_recodex_sync_with_fake_client(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")
        monkeypatch.setenv("SIS_AUTOMATION", "false")
        monkeypatch.setenv("SIS_ENABLED", "false")

        import app.api.imports as imports_api
        import mffkit.recodex as recodex

        class FakeClient:
            def __init__(self, config):
                self.config = config

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            @property
            def authenticated_user_id(self):
                return "user-1"

            def list_instances(self):
                return ["inst"]

        seen = {}

        def fake_sync(db, client, instances, user_id):
            seen["instances"] = instances
            seen["user_id"] = user_id
            return {
                "instances": 1,
                "assignments": 2,
                "submissions": 3,
                "skipped": 0,
            }

        monkeypatch.setattr(recodex, "ReCodexClient", FakeClient)
        monkeypatch.setattr(imports_api, "_sync_recodex", fake_sync)

        res = mff_refresh_task(JobContext())

        assert res.ok
        assert res.counters["recodex"] == {
            "instances": 1,
            "assignments": 2,
            "submissions": 3,
            "skipped": 0,
        }
        assert seen == {"instances": ["inst"], "user_id": "user-1"}
        assert "recodex synced" in res.summary


def test_mff_refresh_reports_recodex_failure(tmp_path, monkeypatch):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
        monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "test-token")
        monkeypatch.setenv("SIS_AUTOMATION", "false")
        monkeypatch.setenv("SIS_ENABLED", "false")

        import mffkit.recodex as recodex

        class FailingClient:
            def __init__(self, config):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            @property
            def authenticated_user_id(self):
                return "user-1"

            def list_instances(self):
                raise RuntimeError("upstream down")

        monkeypatch.setattr(recodex, "ReCodexClient", FailingClient)

        res = mff_refresh_task(JobContext())

        assert not res.ok
        assert res.counters["recodex"] == "error"
        assert "upstream down" in res.summary
