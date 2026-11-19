from app import create_app
from app.config import AppConfig
from app.db import init_db


def test_admin_jobs_endpoints(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    with app.app_context():
        init_db(app)
    client = app.test_client()

    # list
    resp = client.get("/api/v1/admin/jobs")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "jobs" in data
    assert isinstance(data["jobs"], list)
    # should have default jobs
    names = {j["name"] for j in data["jobs"]}
    assert "mff_refresh" in names
    assert "apkg_import" in names  # manual-only queued job is registered too
    assert next(j for j in data["jobs"] if j["name"] == "apkg_import")["enabled"] is False
    mff_refresh = next(j for j in data["jobs"] if j["name"] == "mff_refresh")
    assert mff_refresh["schedule"] == {"type": "cron", "hour": "*/6", "minute": 17}

    # detail
    resp = client.get("/api/v1/admin/jobs/mff_refresh")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "job" in data
    assert "runs" in data
    assert "logs" in data

    # run — manual invocations are ad-hoc and must execute every time
    resp = client.post("/api/v1/admin/jobs/mff_refresh/run", json={})
    assert resp.status_code == 200
    data = resp.get_json()
    assert "ok" in data
    assert "summary" in data
    assert "counters" in data
    assert "run_id" in data
    resp = client.post("/api/v1/admin/jobs/mff_refresh/run", json={})
    assert resp.status_code == 200
    second = resp.get_json()
    assert second["summary"] != "skipped (already succeeded)"
    assert second["run_id"] != data["run_id"]  # each manual POST executed and recorded its own run

    resp = client.get("/api/v1/admin/jobs/mff_refresh")
    assert resp.status_code == 200
    runs = resp.get_json()["runs"]
    assert len(runs) >= 2  # each manual POST recorded its own job_runs row

    # list reports the most recent run (job_runs has no summary column; use error/log tail)
    resp = client.get("/api/v1/admin/jobs")
    assert resp.status_code == 200
    jobs = {job["name"]: job for job in resp.get_json()["jobs"]}
    last_run = jobs["mff_refresh"]["last_run"]
    assert last_run is not None
    assert last_run["status"] == "succeeded"
    assert last_run["summary"]

    # unknown job
    resp = client.get("/api/v1/admin/jobs/does_not_exist")
    assert resp.status_code == 404
    data = resp.get_json()
    assert "error" in data
