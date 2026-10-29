"""Health-check tests: state age, integrity, disk, failed jobs, pings, exit codes."""

from __future__ import annotations

import os
import sqlite3
import types
from datetime import datetime, timezone

import pytest

from conftest import HEALTH, load_script

health = load_script("health_check", HEALTH)


@pytest.fixture(autouse=True)
def _clear_health_env(monkeypatch):
    for name in (
        "HEALTHCHECKS_URL",
        "ALERTS_LOG",
        "BISYNC_INTERVAL_MIN",
        "BISYNC_STATE_FILE",
        "ACADEMIC_API_DATA_DIR",
        "VAULT_DIR",
        "LOCAL_VAULT",
        "FAILED_JOBS_WARN",
        "FAILED_JOBS_CRIT",
    ):
        monkeypatch.delenv(name, raising=False)


def _patch_disk(monkeypatch, used: int):
    def fake_disk_usage(_path):
        return types.SimpleNamespace(total=100, used=used, free=100 - used)

    monkeypatch.setattr(health.shutil, "disk_usage", fake_disk_usage)


def _setup(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    conn = sqlite3.connect(data / "cards.db")
    conn.execute("CREATE TABLE cards (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO cards(name) VALUES ('a')")
    conn.commit()
    conn.close()
    vault = tmp_path / "Vault"
    vault.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    state = tmp_path / "state" / "last-sync"
    state.parent.mkdir()
    state.write_text("2026-10-25T00:00:00Z\n", encoding="utf-8")
    return data, vault, root, state, tmp_path / "alerts.log"


def _run(tmp_path, data, vault, root, state, alerts, *extra):
    return health.main(
        [
            "--data-dir",
            str(data),
            "--sync-state-file",
            str(state),
            "--interval-min",
            "15",
            "--vault-dir",
            str(vault),
            "--root-path",
            str(root),
            "--alerts-log",
            str(alerts),
            "--failed-jobs-warn",
            "3",
            "--failed-jobs-crit",
            "10",
            *extra,
        ]
    )


def _age_state(state, minutes):
    timestamp = datetime.now(timezone.utc).timestamp() - minutes * 60
    os.utime(state, (timestamp, timestamp))


def test_health_ok(tmp_path, monkeypatch, capsys):
    data, vault, root, state, alerts = _setup(tmp_path)
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == 0
    output = capsys.readouterr().out
    assert "OVERALL: OK" in output
    assert "integrity ok" in output
    assert not alerts.exists()


def test_health_missing_state_is_crit(tmp_path, monkeypatch, capsys):
    data, vault, root, state, alerts = _setup(tmp_path)
    state.unlink()
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == 2
    assert "missing bisync success" in capsys.readouterr().out
    assert "CRIT health" in alerts.read_text(encoding="utf-8")


@pytest.mark.parametrize(("minutes", "expected"), [(40, 1), (70, 2)])
def test_health_stale_sync_thresholds(tmp_path, monkeypatch, minutes, expected):
    data, vault, root, state, alerts = _setup(tmp_path)
    _age_state(state, minutes)
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == expected


def test_health_bad_integrity_is_crit(tmp_path, monkeypatch):
    data, vault, root, state, alerts = _setup(tmp_path)
    (data / "bad.db").write_bytes(b"this is definitely not a sqlite database")
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == 2


@pytest.mark.parametrize(("used", "expected"), [(90, 1), (96, 2)])
def test_health_disk_thresholds(tmp_path, monkeypatch, used, expected):
    data, vault, root, state, alerts = _setup(tmp_path)
    _patch_disk(monkeypatch, used)
    assert _run(tmp_path, data, vault, root, state, alerts) == expected


def _make_jobs_db(data, failed):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = sqlite3.connect(data / "jobs.db")
    conn.execute(
        "CREATE TABLE job_runs (id INTEGER PRIMARY KEY, job_name TEXT, status TEXT, "
        "finished_at TEXT, started_at TEXT, created_at TEXT)"
    )
    for index in range(failed):
        conn.execute(
            "INSERT INTO job_runs(job_name, status, finished_at, created_at) "
            "VALUES (?, 'failed', ?, ?)",
            (f"job-{index}", now, now),
        )
    conn.commit()
    conn.close()


@pytest.mark.parametrize(("failed", "expected"), [(5, 1), (12, 2)])
def test_health_failed_jobs_thresholds(tmp_path, monkeypatch, failed, expected):
    data, vault, root, state, alerts = _setup(tmp_path)
    _make_jobs_db(data, failed)
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == expected


def test_health_tolerates_jobs_db_without_table(tmp_path, monkeypatch):
    data, vault, root, state, alerts = _setup(tmp_path)
    conn = sqlite3.connect(data / "jobs.db")
    conn.execute("CREATE TABLE unrelated (id INTEGER)")
    conn.commit()
    conn.close()
    _patch_disk(monkeypatch, 10)
    assert _run(tmp_path, data, vault, root, state, alerts) == 0


def test_healthchecks_ping_only_on_success(tmp_path, monkeypatch, capsys):
    data, vault, root, state, alerts = _setup(tmp_path)
    _patch_disk(monkeypatch, 10)
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"ok"

    def fake_urlopen(url, timeout=10):
        calls.append((url, timeout))
        return Response()

    monkeypatch.setattr(health.urllib.request, "urlopen", fake_urlopen)
    code = _run(tmp_path, data, vault, root, state, alerts, "--healthchecks-url", "https://hc.example/ping")
    assert code == 0
    assert calls and calls[0][0] == "https://hc.example/ping"
    assert "healthchecks: ping sent" in capsys.readouterr().out


def test_health_no_ping_when_not_ok(tmp_path, monkeypatch):
    data, vault, root, state, alerts = _setup(tmp_path)
    _age_state(state, 70)
    _patch_disk(monkeypatch, 10)
    calls = []
    monkeypatch.setattr(health.urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    assert _run(tmp_path, data, vault, root, state, alerts, "--healthchecks-url", "https://hc.example/ping") == 2
    assert calls == []


def test_health_missing_data_dir_is_crit(tmp_path, monkeypatch):
    data, vault, root, state, alerts = _setup(tmp_path)
    _patch_disk(monkeypatch, 10)
    missing = tmp_path / "does-not-exist"
    assert _run(tmp_path, missing, vault, root, state, alerts) == 2
