#!/usr/bin/env python3
"""Local health checks for the academic OS (design/07 §7.2.1).

Signals implemented here:

* last bisync success age (state file touched by ``bin/bisync.sh``)
* ``PRAGMA integrity_check`` for every ``*.db`` in the app data directory
* disk usage for ``/`` and the vault (WARN >85%, CRIT >95%)
* failed ``job_runs`` rows in the last 24 hours
* optional healthchecks.io ping, only when everything is OK

Exit status is the protocol: ``0`` OK, ``1`` WARN, ``2`` CRIT. When the result
is not OK, one human-readable line is appended to ``--alerts-log`` (default
``/var/log/academic-os/alerts.log``; systemd deployments can point it at the
user state directory instead).

Stdlib only; no network access unless ``--healthchecks-url`` is given.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OK, WARN, CRIT = 0, 1, 2
LEVEL_NAMES = {OK: "OK", WARN: "WARN", CRIT: "CRIT"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None = None) -> str:
    return (dt or _utcnow()).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_sync_age(state_file: Path, interval_min: int) -> tuple[int, str]:
    if interval_min <= 0:
        return CRIT, f"invalid interval {interval_min}m"
    if not state_file.exists():
        return CRIT, f"missing bisync success state file {state_file}"
    try:
        mtime = state_file.stat().st_mtime
    except OSError as exc:
        return CRIT, f"cannot stat state file {state_file}: {exc}"
    age_min = max(0.0, (_utcnow().timestamp() - mtime) / 60.0)
    warn_after = 2 * interval_min
    crit_after = 4 * interval_min
    message = f"last bisync success {age_min:.1f}m ago (interval {interval_min}m)"
    if age_min > crit_after:
        return CRIT, message + f" > {crit_after}m"
    if age_min > warn_after:
        return WARN, message + f" > {warn_after}m"
    return OK, message


def check_integrity(data_dir: Path) -> list[tuple[int, str]]:
    results: list[tuple[int, str]] = []
    for db in sorted(data_dir.glob("*.db")):
        try:
            conn = sqlite3.connect(str(db), timeout=10)
            try:
                rows = conn.execute("PRAGMA integrity_check").fetchall()
            finally:
                conn.close()
            ok = len(rows) == 1 and str(rows[0][0]).lower() == "ok"
            if ok:
                results.append((OK, f"{db.name}: integrity ok"))
            else:
                results.append((CRIT, f"{db.name}: integrity_check -> {rows!r}"))
        except sqlite3.Error as exc:
            results.append((CRIT, f"{db.name}: integrity check failed: {exc}"))
    return results


def check_disk(path: Path, warn: int, crit: int) -> tuple[int, str]:
    try:
        usage = shutil.disk_usage(str(path))
    except OSError as exc:
        return WARN, f"disk {path}: unavailable ({exc})"
    percent = (usage.used / usage.total * 100.0) if usage.total else 0.0
    message = f"disk {path}: {percent:.1f}% used"
    if percent > crit:
        return CRIT, message + f" > {crit}%"
    if percent > warn:
        return WARN, message + f" > {warn}%"
    return OK, message


def check_failed_jobs(jobs_db: Path, warn: int, crit: int) -> list[tuple[int, str]]:
    if not jobs_db.exists():
        return []
    try:
        conn = sqlite3.connect(str(jobs_db), timeout=10)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM job_runs "
                "WHERE status = 'failed' "
                "AND datetime(COALESCE(finished_at, started_at, created_at)) "
                ">= datetime('now', '-24 hours')"
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        # Missing table/schema must not take monitoring down.
        return []
    count = int(row[0]) if row else 0
    message = f"failed jobs in last 24h: {count}"
    if count >= crit:
        return [(CRIT, message + f" >= {crit}")]
    if count >= warn:
        return [(WARN, message + f" >= {warn}")]
    return [(OK, message)]


def _ping(url: str) -> str | None:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310 - operator-supplied URL
            response.read()
        return None
    except Exception as exc:  # noqa: BLE001 - ping failures are reported, never raised
        return str(exc)


def _append_alert(alerts_log: Path, level: int, messages: list[str]) -> None:
    line = f"{_iso()} {LEVEL_NAMES[level]} health: " + "; ".join(messages) + "\n"
    try:
        alerts_log.parent.mkdir(parents=True, exist_ok=True)
        with alerts_log.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError as exc:
        print(f"WARN: cannot write alerts log {alerts_log}: {exc}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="health_check.py",
        description="Local health checks per design/07 §7.2.1 (exit 0 OK, 1 WARN, 2 CRIT).",
        epilog=(
            "Environment: ACADEMIC_API_DATA_DIR, BISYNC_STATE_FILE, "
            "BISYNC_INTERVAL_MIN, LOCAL_VAULT/VAULT_DIR, HEALTHCHECKS_URL, ALERTS_LOG."
        ),
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("ACADEMIC_API_DATA_DIR", "data"),
        help="directory containing *.db and jobs.db (default: $ACADEMIC_API_DATA_DIR or 'data')",
    )
    parser.add_argument(
        "--sync-state-file",
        default=os.environ.get(
            "BISYNC_STATE_FILE", "~/.local/state/academic-os/last-sync"
        ),
        help="bisync success timestamp touched by bin/bisync.sh",
    )
    parser.add_argument(
        "--interval-min",
        type=int,
        default=int(os.environ.get("BISYNC_INTERVAL_MIN", "15")),
        help="expected bisync interval in minutes (default: $BISYNC_INTERVAL_MIN or 15)",
    )
    parser.add_argument(
        "--vault-dir",
        default=os.environ.get("VAULT_DIR")
        or os.environ.get("LOCAL_VAULT")
        or "~/Vault",
        help="vault path for the disk check (default: $VAULT_DIR/$LOCAL_VAULT or ~/Vault)",
    )
    parser.add_argument(
        "--root-path",
        default="/",
        help="root filesystem path for the disk check (default: /)",
    )
    parser.add_argument(
        "--alerts-log",
        default=os.environ.get("ALERTS_LOG", "/var/log/academic-os/alerts.log"),
        help="append WARN/CRIT lines here (default: $ALERTS_LOG or /var/log/academic-os/alerts.log)",
    )
    parser.add_argument(
        "--warn-disk",
        type=int,
        default=85,
        help="disk WARN percentage (default: 85)",
    )
    parser.add_argument(
        "--crit-disk",
        type=int,
        default=95,
        help="disk CRIT percentage (default: 95)",
    )
    parser.add_argument(
        "--failed-jobs-warn",
        type=int,
        default=int(os.environ.get("FAILED_JOBS_WARN", "3")),
        help="failed job_runs in 24h for WARN (default: $FAILED_JOBS_WARN or 3)",
    )
    parser.add_argument(
        "--failed-jobs-crit",
        type=int,
        default=int(os.environ.get("FAILED_JOBS_CRIT", "10")),
        help="failed job_runs in 24h for CRIT (default: $FAILED_JOBS_CRIT or 10)",
    )
    parser.add_argument(
        "--healthchecks-url",
        default=os.environ.get("HEALTHCHECKS_URL") or None,
        help="optional healthchecks.io ping URL, used only when all checks are OK",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    data_dir = Path(os.path.expanduser(args.data_dir))
    state_file = Path(os.path.expanduser(args.sync_state_file))
    vault_dir = Path(os.path.expanduser(args.vault_dir))
    root_path = Path(os.path.expanduser(args.root_path))
    alerts_log = Path(os.path.expanduser(args.alerts_log))

    if not (0 < args.warn_disk < args.crit_disk <= 100):
        print("ERROR: require 0 < --warn-disk < --crit-disk <= 100", file=sys.stderr)
        return CRIT
    if not (0 < args.failed_jobs_warn <= args.failed_jobs_crit):
        print("ERROR: require 0 < --failed-jobs-warn <= --failed-jobs-crit", file=sys.stderr)
        return CRIT

    results: list[tuple[str, int, str]] = []

    age_level, age_msg = check_sync_age(state_file, args.interval_min)
    results.append(("sync_age", age_level, age_msg))

    if data_dir.is_dir():
        for level, message in check_integrity(data_dir):
            results.append(("sqlite_integrity", level, message))
    else:
        results.append(("sqlite_integrity", CRIT, f"data directory missing: {data_dir}"))

    results.append(("disk_root", *check_disk(root_path, args.warn_disk, args.crit_disk)))
    results.append(("disk_vault", *check_disk(vault_dir, args.warn_disk, args.crit_disk)))

    for level, message in check_failed_jobs(
        data_dir / "jobs.db", args.failed_jobs_warn, args.failed_jobs_crit
    ):
        results.append(("failed_jobs", level, message))

    level = max(item[1] for item in results)
    for name, item_level, message in results:
        print(f"{LEVEL_NAMES[item_level]:4} {name}: {message}")

    if level == OK and args.healthchecks_url:
        error = _ping(args.healthchecks_url)
        if error is None:
            print("OK   healthchecks: ping sent")
        else:
            level = WARN
            results.append(("healthchecks", WARN, f"ping failed: {error}"))
            print(f"WARN healthchecks: ping failed: {error}")

    if level != OK:
        bad = [message for _, item_level, message in results if item_level == level]
        _append_alert(alerts_log, level, bad)
        print(f"OVERALL: {LEVEL_NAMES[level]}")
    else:
        print("OVERALL: OK")

    return level


if __name__ == "__main__":
    raise SystemExit(main())
