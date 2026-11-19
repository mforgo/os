"""Hermetic tests for the opt-in DERP monitor (design/07 §7.2.2).

A fake ``tailscale`` command on PATH supplies JSON status; no real Tailscale,
network, root path or secret is involved.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

MONITORING_DIR = Path(__file__).resolve().parents[1]
SCRIPT = MONITORING_DIR / "scripts" / "check_derp.py"

DIRECT = {
    "BackendState": "Running",
    "Peer": {"a": {"HostName": "laptop", "Online": True, "Relay": ""}},
}
RELAYED = {
    "BackendState": "Running",
    "Peer": {
        "a": {"HostName": "laptop", "Online": True, "Relay": "derp1", "LastSeen": "now"},
        "b": {"HostName": "phone", "Online": False, "Relay": "derp2"},
    },
}


def _load_script() -> Any:
    spec = importlib.util.spec_from_file_location("derp_check_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeTailscale:
    def __init__(self, tmp_path: Path):
        self.bin_dir = tmp_path / "fakebin"
        self.bin_dir.mkdir()
        self.command = self.bin_dir / "tailscale"
        self.command.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "code = int(os.environ.get('FAKE_TAILSCALE_EXIT', '0'))\n"
            "if code:\n"
            "    sys.stderr.write('fake tailscale failure\\n')\n"
            "    sys.exit(code)\n"
            "sys.stdout.write(os.environ['FAKE_TAILSCALE_JSON'])\n",
            encoding="utf-8",
        )
        self.command.chmod(0o755)
        self.state = tmp_path / "state" / "derp-state.json"
        self.alerts = tmp_path / "alerts.log"
        self.status_log = tmp_path / "tailscale.jsonl"

    def env(self, status: dict[str, Any], exit_code: int = 0) -> dict[str, str]:
        env = dict(os.environ)
        env["PATH"] = f"{self.bin_dir}:{env.get('PATH', '')}"
        env["FAKE_TAILSCALE_JSON"] = json.dumps(status)
        env["FAKE_TAILSCALE_EXIT"] = str(exit_code)
        return env

    def run(self, status: dict[str, Any], *args: str, exit_code: int = 0) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--tailscale-bin",
                str(self.command),
                "--state-file",
                str(self.state),
                "--alerts-log",
                str(self.alerts),
                *args,
            ],
            env=self.env(status, exit_code),
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    def seed_state(self, since: float, last_seen: float | None = None) -> None:
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.state.write_text(
            json.dumps(
                {
                    "derp_since": since,
                    "last_seen": since if last_seen is None else last_seen,
                    "peers": ["laptop"],
                }
            ),
            encoding="utf-8",
        )


@pytest.fixture
def fake_tailscale(tmp_path: Path) -> FakeTailscale:
    return FakeTailscale(tmp_path)


def test_direct_peer_is_ok_and_reports_no_derp(fake_tailscale: FakeTailscale) -> None:
    result = fake_tailscale.run(DIRECT)
    assert result.returncode == 0, result.stderr
    assert "no active DERP peers" in result.stdout
    state = json.loads(fake_tailscale.state.read_text(encoding="utf-8"))
    assert state["derp_since"] is None
    assert state["peers"] == []
    assert not fake_tailscale.alerts.exists()


def test_new_derp_episode_starts_timer(fake_tailscale: FakeTailscale) -> None:
    result = fake_tailscale.run(RELAYED)
    assert result.returncode == 0, result.stderr
    assert "DERP active" in result.stdout
    assert "derp1" in result.stdout
    state = json.loads(fake_tailscale.state.read_text(encoding="utf-8"))
    assert state["derp_since"] is not None
    assert state["peers"] == ["laptop"]
    assert not fake_tailscale.alerts.exists()


def test_derp_beyond_threshold_warns(fake_tailscale: FakeTailscale) -> None:
    fake_tailscale.seed_state(time.time() - 31 * 60)
    result = fake_tailscale.run(RELAYED)
    assert result.returncode == 1, result.stderr
    assert "WARN derp" in result.stdout
    assert "> 30m" in result.stdout
    alert = fake_tailscale.alerts.read_text(encoding="utf-8")
    assert "WARN derp: DERP active" in alert
    assert "laptop" in alert


def test_warn_threshold_is_configurable(fake_tailscale: FakeTailscale) -> None:
    fake_tailscale.seed_state(time.time() - 10 * 60)
    ok = fake_tailscale.run(RELAYED)
    assert ok.returncode == 0, ok.stderr
    warned = fake_tailscale.run(RELAYED, "--warn-minutes", "5")
    assert warned.returncode == 1, warned.stderr


def test_direct_peer_after_derp_resets_timer(fake_tailscale: FakeTailscale) -> None:
    fake_tailscale.seed_state(time.time() - 45 * 60)
    result = fake_tailscale.run(DIRECT)
    assert result.returncode == 0, result.stderr
    state = json.loads(fake_tailscale.state.read_text(encoding="utf-8"))
    assert state["derp_since"] is None
    assert not fake_tailscale.alerts.exists()


def test_monitoring_gap_starts_new_episode(fake_tailscale: FakeTailscale) -> None:
    old = time.time() - 90 * 60
    fake_tailscale.seed_state(old, last_seen=old)
    result = fake_tailscale.run(RELAYED)
    assert result.returncode == 0, result.stderr
    state = json.loads(fake_tailscale.state.read_text(encoding="utf-8"))
    assert state["derp_since"] > old + 60 * 60


def test_tailscale_failure_is_error_without_touching_state(
    fake_tailscale: FakeTailscale,
) -> None:
    result = fake_tailscale.run(RELAYED, exit_code=2)
    assert result.returncode == 2, result.stderr
    assert "cannot read tailscale status" in result.stderr
    assert "ERROR derp" in fake_tailscale.alerts.read_text(encoding="utf-8")
    assert not fake_tailscale.state.exists()


def test_invalid_status_json_is_error(fake_tailscale: FakeTailscale) -> None:
    env = fake_tailscale.env(RELAYED)
    env["FAKE_TAILSCALE_JSON"] = "not-json"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--tailscale-bin",
            str(fake_tailscale.command),
            "--state-file",
            str(fake_tailscale.state),
            "--alerts-log",
            str(fake_tailscale.alerts),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 2, result.stderr
    assert "invalid JSON" in result.stderr


def test_status_log_records_path_snapshot(fake_tailscale: FakeTailscale) -> None:
    result = fake_tailscale.run(RELAYED, "--status-log", str(fake_tailscale.status_log))
    assert result.returncode == 0, result.stderr
    lines = fake_tailscale.status_log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["state"] == "Running"
    assert record["peers"][0]["Relay"] == "derp1"
    assert "pin" not in record and "secret" not in record


def test_check_helper_ignores_offline_peers() -> None:
    module = _load_script()
    level, message, state = module.check(RELAYED, {}, time.time(), 30, 60)
    assert level == 0
    assert "laptop" in message
    assert "phone" not in message
    assert state["peers"] == ["laptop"]
