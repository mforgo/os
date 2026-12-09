"""Shell wrapper tests: syntax, hardened flags, sentinel, locking, exit codes."""

from __future__ import annotations

import shutil
import stat

import pytest

from conftest import (
    BIN_DIR,
    BISYNC,
    CHECK_INTEGRITY,
    CONFIG_DIR,
    SCRIPTS_DIR,
    run,
)

SHELL_SCRIPTS = sorted([*BIN_DIR.glob("*.sh"), *SCRIPTS_DIR.glob("*.sh")])


def _bisync_env(tmp_path, fake, *, sentinel=True):
    vault = tmp_path / "Vault"
    vault.mkdir()
    filters = tmp_path / "filters.txt"
    filters.write_text("- .DS_Store\n+ **\n- *\n", encoding="utf-8")
    if sentinel:
        (vault / ".rclone-check").write_text(
            "AcademicOS:check-access:2026-10-25:test\n", encoding="utf-8"
        )
    env = fake.env()
    env.update(
        {
            "RCLONE_REMOTE": "cesnet",
            "VAULT_DIR": str(vault),
            "REMOTE_VAULT_PATH": "Vault",
            "BISYNC_FILTERS_FILE": str(filters),
            "BISYNC_LOG_FILE": str(tmp_path / "logs" / "bisync.log"),
            "BISYNC_LOCK_FILE": str(tmp_path / "lock" / "bisync.lock"),
            "BISYNC_STATE_FILE": str(tmp_path / "state" / "last-sync"),
            "BISYNC_MAX_DELETE": "10",
            "BISYNC_CHECK_ACCESS": "true",
            "BISYNC_BACKUP_DIR1": str(tmp_path / "trash" / "local"),
            "ALERTS_LOG": str(tmp_path / "alerts.log"),
        }
    )
    return env, vault


def _flag_value(argv, flag):
    return argv[argv.index(flag) + 1]


@pytest.mark.parametrize("path", SHELL_SCRIPTS, ids=lambda p: p.name)
def test_shell_syntax(path):
    result = run(["bash", "-n", path])
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", SHELL_SCRIPTS, ids=lambda p: p.name)
def test_shell_scripts_are_executable(path):
    assert path.stat().st_mode & stat.S_IXUSR


def test_bisync_help():
    result = run(["bash", BISYNC, "--help"])
    assert result.returncode == 0
    assert "Usage: bisync.sh" in result.stdout
    assert "BISYNC_MAX_DELETE" in result.stdout
    assert "never schedule" in result.stdout.lower()


def test_check_integrity_help():
    result = run(["bash", CHECK_INTEGRITY, "--help"])
    assert result.returncode == 0
    assert "rclone check -c" in result.stdout


def test_filters_match_design_order():
    lines = [
        line.strip()
        for line in (CONFIG_DIR / "obsidian-filters.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    expected = [
        "- .DS_Store",
        "- Thumbs.db",
        "- desktop.ini",
        "- .obsidian/workspace.json",
        "- .obsidian/workspace-mobile.json",
        "- .obsidian/workspaces.json",
        "- .obsidian/cache/*",
        "- .obsidian/plugins/*/data.json",
        "- .trash/*",
        "- .git/*",
        "- *conflict*",
        "+ **",
        "- *",
    ]
    assert lines == expected


def test_bisync_refuses_without_check_access_sentinel(tmp_path, fake_rclone):
    env, _ = _bisync_env(tmp_path, fake_rclone, sentinel=False)
    result = run(["bash", BISYNC], env=env)
    assert result.returncode == 2
    assert ".rclone-check" in result.stderr
    assert fake_rclone.invocations() == []


def test_bisync_hardened_argv(tmp_path, fake_rclone):
    env, vault = _bisync_env(tmp_path, fake_rclone)
    result = run(["bash", BISYNC], env=env)
    assert result.returncode == 0, result.stderr
    invocations = fake_rclone.invocations()
    assert len(invocations) == 1
    argv = invocations[0]
    assert argv[0] == "bisync"
    assert argv[1] == str(vault)
    assert argv[2] == "cesnet:Vault"
    for flag in [
        "--resilient",
        "--recover",
        "--check-access",
        "--check-filename",
        "--slow-hash-sync-only",
        "--create-empty-src-dirs",
        "--track-renames",
    ]:
        assert flag in argv
    assert _flag_value(argv, "--check-filename") == ".rclone-check"
    assert _flag_value(argv, "--max-lock") == "2m"
    assert _flag_value(argv, "--conflict-resolve") == "newer"
    assert _flag_value(argv, "--conflict-loser") == "num"
    assert _flag_value(argv, "--conflict-suffix") == "{DateOnly}-conflict"
    assert _flag_value(argv, "--filters-file") == env["BISYNC_FILTERS_FILE"]
    assert _flag_value(argv, "--compare") == "size,modtime,checksum"
    assert _flag_value(argv, "--backup-dir1") == env["BISYNC_BACKUP_DIR1"]
    assert _flag_value(argv, "--backup-dir2") == "cesnet:._trash/remote"
    assert _flag_value(argv, "--max-delete") == "10"
    assert _flag_value(argv, "--checkers") == "16"
    assert _flag_value(argv, "--transfers") == "8"
    assert _flag_value(argv, "--log-file") == env["BISYNC_LOG_FILE"]
    assert _flag_value(argv, "--log-level") == "INFO"
    assert "--resync" not in argv
    assert "--dry-run" not in argv
    state = (tmp_path / "state" / "last-sync").read_text(encoding="utf-8")
    assert state.strip().endswith("Z")


def test_bisync_dry_run_does_not_write_state(tmp_path, fake_rclone):
    env, _ = _bisync_env(tmp_path, fake_rclone)
    result = run(["bash", BISYNC, "--dry-run"], env=env)
    assert result.returncode == 0, result.stderr
    argv = fake_rclone.invocations()[0]
    assert "--dry-run" in argv
    assert "--resync" not in argv
    assert not (tmp_path / "state" / "last-sync").exists()


def test_bisync_resync_is_loud(tmp_path, fake_rclone):
    env, _ = _bisync_env(tmp_path, fake_rclone)
    result = run(["bash", BISYNC, "--resync"], env=env)
    assert result.returncode == 0, result.stderr
    assert "--resync" in fake_rclone.invocations()[0]
    assert "MANUAL RECOVERY MODE" in result.stderr
    assert "never" in result.stderr.lower()


@pytest.mark.parametrize(
    ("code", "needle"),
    [(7, "design/07"), (2, "syntax"), (12, "exit 12")],
)
def test_bisync_propagates_exit_codes(tmp_path, fake_rclone, code, needle):
    fake_rclone.exit_code = code
    env, _ = _bisync_env(tmp_path, fake_rclone)
    result = run(["bash", BISYNC], env=env)
    assert result.returncode == code
    assert needle in result.stderr


def test_bisync_exit_7_writes_alert(tmp_path, fake_rclone):
    fake_rclone.exit_code = 7
    env, _ = _bisync_env(tmp_path, fake_rclone)
    result = run(["bash", BISYNC], env=env)
    assert result.returncode == 7
    alerts = (tmp_path / "alerts.log").read_text(encoding="utf-8")
    assert "CRIT" in alerts and "exit 7" in alerts


@pytest.mark.skipif(not shutil.which("flock"), reason="flock (util-linux) unavailable")
def test_bisync_lock_contention(tmp_path, fake_rclone):
    fcntl = pytest.importorskip("fcntl")
    env, _ = _bisync_env(tmp_path, fake_rclone)
    lock = tmp_path / "lock" / "bisync.lock"
    lock.parent.mkdir()
    with lock.open("w") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = run(["bash", BISYNC], env=env)
    assert result.returncode == 75
    assert "already holds" in result.stderr
    assert fake_rclone.invocations() == []


def test_check_integrity_argv(tmp_path, fake_rclone):
    vault = tmp_path / "Vault"
    vault.mkdir()
    filters = tmp_path / "filters.txt"
    filters.write_text("+ **\n- *\n", encoding="utf-8")
    env = fake_rclone.env()
    env.update(
        {
            "VAULT_DIR": str(vault),
            "REMOTE_VAULT_PATH": "Vault",
            "BISYNC_FILTERS_FILE": str(filters),
            "RCLONE_CHECK_LOG_FILE": str(tmp_path / "logs" / "check.log"),
        }
    )
    result = run(["bash", CHECK_INTEGRITY, "--dry-run"], env=env)
    assert result.returncode == 0, result.stderr
    argv = fake_rclone.invocations()[0]
    assert argv[0] == "check"
    assert "-c" in argv
    assert _flag_value(argv, "--filter-from") == str(filters)
    assert "--dry-run" in argv
