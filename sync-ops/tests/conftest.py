"""Shared helpers for the sync-ops test suite (stdlib + pytest only)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

OPS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = OPS_DIR.parent
BIN_DIR = OPS_DIR / "bin"
SCRIPTS_DIR = OPS_DIR / "scripts"
CONFIG_DIR = OPS_DIR / "config"

BISYNC = BIN_DIR / "bisync.sh"
CHECK_INTEGRITY = SCRIPTS_DIR / "check_integrity.sh"
BACKUP = SCRIPTS_DIR / "backup_sqlite.py"
HEALTH = SCRIPTS_DIR / "health_check.py"
RESTORE = SCRIPTS_DIR / "restore_drill.py"


def run(cmd, *, cwd=None, env=None, timeout=20):
    return subprocess.run(
        [str(part) for part in cmd],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def load_script(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(f"sync_ops_{module_name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeRclone:
    def __init__(self, tmp_path: Path):
        self.bin_dir = tmp_path / "fakebin"
        self.bin_dir.mkdir()
        self.log = tmp_path / "fake-rclone.log"
        self.exit_code = 0
        script = self.bin_dir / "rclone"
        script.write_text(
            "#!/usr/bin/env bash\n"
            "{\n"
            "  printf '%s\\n' \"$@\"\n"
            "  printf '%s\\n' '---'\n"
            "} >> \"${FAKE_RCLONE_LOG:?}\"\n"
            "exit \"${FAKE_RCLONE_EXIT:-0}\"\n",
            encoding="utf-8",
        )
        script.chmod(0o755)

    def env(self, base: dict[str, str] | None = None) -> dict[str, str]:
        env = dict(base or os.environ)
        env["PATH"] = f"{self.bin_dir}:{env.get('PATH', '')}"
        env["FAKE_RCLONE_LOG"] = str(self.log)
        env["FAKE_RCLONE_EXIT"] = str(self.exit_code)
        return env

    def invocations(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        blocks = [block for block in self.log.read_text(encoding="utf-8").split("---\n") if block.strip()]
        return [block.strip().splitlines() for block in blocks]


@pytest.fixture
def fake_rclone(tmp_path):
    return FakeRclone(tmp_path)
