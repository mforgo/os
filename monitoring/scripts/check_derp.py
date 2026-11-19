#!/usr/bin/env python3
"""Detect prolonged Tailscale DERP fallback (design/07 §7.2.2).

This is a host-level, opt-in check. It runs ``tailscale status --json`` (a
local CLI call), records the timestamp when a relayed peer first appears in a
state file, and warns once that uninterrupted episode exceeds the documented
30 minute threshold. No secrets, tokens or credentials are read, required or
logged; no network calls are made by this script itself.

Exit status is the protocol: ``0`` OK, ``1`` WARN (DERP active too long),
``2`` ERROR (tailscale unavailable / status unreadable). A WARN or ERROR line
is appended to the alerts log. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OK, WARN, ERROR = 0, 1, 2
LEVEL_NAMES = {OK: "OK", WARN: "WARN", ERROR: "ERROR"}

DEFAULT_WARN_MINUTES = 30
DEFAULT_MAX_GAP_MINUTES = 60
DEFAULT_TAILSCALE_BIN = "tailscale"
DEFAULT_STATE_FILE = "~/.local/state/academic-os/derp-monitor-state.json"
DEFAULT_ALERTS_LOG = "~/.local/state/academic-os/alerts.log"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(ts: float | None = None) -> str:
    value = _utcnow() if ts is None else datetime.fromtimestamp(ts, timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check_derp.py",
        description=(
            "Warn when tailscale status --json shows an online peer on DERP "
            "continuously for longer than the threshold (design/07 §7.2.2). "
            "Exit 0 OK, 1 WARN, 2 ERROR."
        ),
        epilog=(
            "Environment: TAILSCALE_BIN, DERP_STATE_FILE, DERP_ALERTS_LOG, "
            "ALERTS_LOG, DERP_WARN_MINUTES, DERP_MAX_GAP_MINUTES, DERP_STATUS_LOG."
        ),
    )
    parser.add_argument(
        "--tailscale-bin",
        default=os.environ.get("TAILSCALE_BIN", DEFAULT_TAILSCALE_BIN),
        help="tailscale CLI (default: $TAILSCALE_BIN or 'tailscale')",
    )
    parser.add_argument(
        "--state-file",
        default=os.environ.get("DERP_STATE_FILE", DEFAULT_STATE_FILE),
        help="episode state file (default: $DERP_STATE_FILE or " + DEFAULT_STATE_FILE + ")",
    )
    parser.add_argument(
        "--alerts-log",
        default=os.environ.get("DERP_ALERTS_LOG")
        or os.environ.get("ALERTS_LOG")
        or DEFAULT_ALERTS_LOG,
        help="append WARN/ERROR lines here (default: $DERP_ALERTS_LOG, $ALERTS_LOG)",
    )
    parser.add_argument(
        "--warn-minutes",
        type=float,
        default=float(os.environ.get("DERP_WARN_MINUTES", DEFAULT_WARN_MINUTES)),
        help="warn after this many continuous minutes (default: 30, design/07 §7.2.2)",
    )
    parser.add_argument(
        "--max-gap-minutes",
        type=float,
        default=float(os.environ.get("DERP_MAX_GAP_MINUTES", DEFAULT_MAX_GAP_MINUTES)),
        help="reset the episode when checks are further apart than this (default: 60)",
    )
    parser.add_argument(
        "--status-log",
        default=os.environ.get("DERP_STATUS_LOG") or None,
        help="optional JSONL path for the tailscale path snapshot (design/07 §7.2.2)",
    )
    return parser


def _status(tailscale_bin: str) -> dict[str, Any]:
    """Run the local tailscale CLI and return its parsed JSON status."""
    argv = shlex.split(tailscale_bin) + ["status", "--json"]
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RuntimeError(f"tailscale status failed (exit {result.returncode}): {detail}")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError(f"tailscale status returned invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("tailscale status JSON is not an object")
    return payload


def _relayed_peers(status: dict[str, Any]) -> tuple[list[str], list[dict[str, Any]]]:
    """Return names of online, DERP-relayed peers and their path snapshots."""
    peers = status.get("Peer") or {}
    if isinstance(peers, dict):
        values = list(peers.values())
    elif isinstance(peers, list):
        values = peers
    else:
        values = []

    relayed: list[str] = []
    snapshot: list[dict[str, Any]] = []
    for peer in values:
        if not isinstance(peer, dict):
            continue
        online = peer.get("Online")
        relay = str(peer.get("Relay") or "").strip()
        via_derp = bool(relay) and relay.lower() not in {"direct", "none", "-"}
        item = {
            "HostName": peer.get("HostName") or peer.get("Host") or "(unknown)",
            "Online": bool(online),
            "Relay": relay,
            "LastSeen": peer.get("LastSeen"),
        }
        if bool(online) and via_derp:
            relayed.append(str(item["HostName"]))
        snapshot.append(item)
    relayed.sort()
    return relayed, snapshot


def _load_state(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=".derp-", delete=False
    )
    temp_path = Path(handle.name)
    try:
        with handle:
            json.dump(state, handle, sort_keys=True)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _append_line(path: Path, line: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line.rstrip("\n") + "\n")
    except OSError as exc:
        print(f"ERROR: cannot write {path}: {exc}", file=sys.stderr)


def _append_status(path: Path, backend_state: Any, peers: list[dict[str, Any]]) -> None:
    record = {"created_at": _iso(), "state": backend_state, "peers": peers}
    _append_line(path, json.dumps(record, sort_keys=True, separators=(",", ":")))


def check(
    status: dict[str, Any],
    state: dict[str, Any],
    now: float,
    warn_minutes: float,
    max_gap_minutes: float,
) -> tuple[int, str, dict[str, Any]]:
    """Evaluate one status snapshot; return (level, message, new state)."""
    relayed, snapshot = _relayed_peers(status)
    backend_state = status.get("BackendState")

    new_state: dict[str, Any] = {"peers": relayed, "last_seen": now, "derp_since": None}
    if not relayed:
        return OK, f"no active DERP peers (BackendState={backend_state})", new_state

    since = state.get("derp_since")
    previous_seen = state.get("last_seen")
    if (
        isinstance(since, (int, float))
        and isinstance(previous_seen, (int, float))
        and 0 <= now - previous_seen <= max_gap_minutes * 60
        and since <= now
    ):
        new_state["derp_since"] = since
    else:
        new_state["derp_since"] = now

    duration_min = (now - new_state["derp_since"]) / 60.0
    peers = ", ".join(relayed)
    relays = ", ".join(
        sorted({item["Relay"] for item in snapshot if item["Online"] and item["Relay"]})
    )
    message = f"DERP active {duration_min:.1f}m via {relays} (peers: {peers})"
    if duration_min > warn_minutes:
        return WARN, message + f" > {warn_minutes:g}m", new_state
    return OK, message + f" <= {warn_minutes:g}m", new_state


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.warn_minutes <= 0 or args.max_gap_minutes <= 0:
        print("ERROR: --warn-minutes and --max-gap-minutes must be positive", file=sys.stderr)
        return ERROR

    state_path = Path(os.path.expanduser(args.state_file))
    alerts_log = Path(os.path.expanduser(args.alerts_log))
    status_log = Path(os.path.expanduser(args.status_log)) if args.status_log else None

    try:
        status = _status(args.tailscale_bin)
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
        message = f"cannot read tailscale status: {exc}"
        print(f"ERROR derp: {message}", file=sys.stderr)
        _append_line(alerts_log, f"{_iso()} ERROR derp: {message}")
        return ERROR

    if status_log is not None:
        _, peers = _relayed_peers(status)
        _append_status(status_log, status.get("BackendState"), peers)

    state = _load_state(state_path)
    level, message, new_state = check(
        status, state, _utcnow().timestamp(), args.warn_minutes, args.max_gap_minutes
    )
    _write_state(state_path, new_state)

    print(f"{LEVEL_NAMES[level]:<4} derp: {message}")
    if level != OK:
        _append_line(alerts_log, f"{_iso()} {LEVEL_NAMES[level]} derp: {message}")
    return level


if __name__ == "__main__":
    raise SystemExit(main())
