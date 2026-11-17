#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# academic-bisync — hardened rclone bisync wrapper (design/04 §4.4/§4.5)
#
# This script is the ONLY supported way to run bisync for the academic vault.
# It enforces the check-access sentinel, a flock against concurrent runs and
# the full hardened flag set. It never runs --resync unless the operator asks
# for it explicitly (resync must never be scheduled).
#
# Environment (all optional; safe defaults shown):
#   RCLONE_REMOTE          cesnet
#   VAULT_DIR              ${LOCAL_VAULT:-$HOME/Vault}
#   REMOTE_VAULT_PATH      ${RCLONE_REMOTE_PATH:-Vault}
#   BISYNC_FILTERS_FILE    ~/.config/rclone/obsidian-filters.txt
#   BISYNC_LOG_FILE        /var/log/rclone/bisync.log
#   BISYNC_LOCK_FILE       ~/.cache/rclone/bisync/academic-os.lock
#   BISYNC_STATE_FILE      ~/.local/state/academic-os/last-sync
#   BISYNC_MAX_DELETE      10
#   BISYNC_CHECK_ACCESS    true
#   BISYNC_BACKUP_DIR1     ~/.local/share/rclone/trash/local
#   ALERTS_LOG             ~/.local/state/academic-os/alerts.log
#
# Exit codes: 0 success, 75 another run holds the lock (skipped),
#             7 rclone critical (needs human, design/07 §7.4.1),
#             2 configuration/usage error, otherwise rclone's exit status.
# -----------------------------------------------------------------------------
set -euo pipefail

RCLONE_REMOTE="${RCLONE_REMOTE:-cesnet}"
# Newer rclone is installed under ~/.local/bin, which systemd user units do not
# put on PATH. Set RCLONE_BIN there (or leave as "rclone" for PATH lookup).
RCLONE_BIN="${RCLONE_BIN:-rclone}"
VAULT_DIR="${VAULT_DIR:-${LOCAL_VAULT:-$HOME/Vault}}"
REMOTE_VAULT_PATH="${REMOTE_VAULT_PATH:-${RCLONE_REMOTE_PATH:-Vault}}"
FILTERS_FILE="${BISYNC_FILTERS_FILE:-$HOME/.config/rclone/obsidian-filters.txt}"
LOG_FILE="${BISYNC_LOG_FILE:-/var/log/rclone/bisync.log}"
LOCK_FILE="${BISYNC_LOCK_FILE:-$HOME/.cache/rclone/bisync/academic-os.lock}"
STATE_FILE="${BISYNC_STATE_FILE:-$HOME/.local/state/academic-os/last-sync}"
MAX_DELETE="${BISYNC_MAX_DELETE:-10}"
CHECK_ACCESS="${BISYNC_CHECK_ACCESS:-true}"
BACKUP_DIR1="${BISYNC_BACKUP_DIR1:-$HOME/.local/share/rclone/trash/local}"
ALERTS_LOG="${ALERTS_LOG:-$HOME/.local/state/academic-os/alerts.log}"

# Normalise "cesnet:" / "cesnet" to a single remote prefix.
REMOTE_PREFIX="${RCLONE_REMOTE%:}"
REMOTE_SPEC="${REMOTE_PREFIX}:${REMOTE_VAULT_PATH}"
TRASH_REMOTE="${REMOTE_PREFIX}:._trash/remote"
SENTINEL="${VAULT_DIR%/}/.rclone-check"

DRY_RUN=false
RESYNC=false

usage() {
    cat <<'EOF'
Usage: bisync.sh [--dry-run] [--resync]

Hardened rclone bisync wrapper for the academic vault (design/04 §4.4).

Options:
  --dry-run   Pass --dry-run to rclone; no state file is written.
  --resync    MANUAL RECOVERY ONLY. Passes --resync to rclone. Never schedule
              this mode; see design/07 §7.4.1 for the exit-7 runbook.
  -h, --help  Show this help.

Environment:
  RCLONE_BIN           rclone binary/path              (default: rclone on PATH)
  RCLONE_REMOTE        rclone remote name              (default: cesnet)
  VAULT_DIR            local vault directory           (default: $LOCAL_VAULT or ~/Vault)
  REMOTE_VAULT_PATH    path inside the remote          (default: $RCLONE_REMOTE_PATH or Vault)
  BISYNC_FILTERS_FILE  Obsidian filter file            (default: ~/.config/rclone/obsidian-filters.txt)
  BISYNC_LOG_FILE      rclone log                      (default: /var/log/rclone/bisync.log)
  BISYNC_LOCK_FILE     concurrency lock                (default: ~/.cache/rclone/bisync/academic-os.lock)
  BISYNC_STATE_FILE    success timestamp for health    (default: ~/.local/state/academic-os/last-sync)
  BISYNC_MAX_DELETE    mass-delete guard               (default: 10)
  BISYNC_CHECK_ACCESS  require .rclone-check sentinel  (default: true)
  BISYNC_BACKUP_DIR1   local bisync trash              (default: ~/.local/share/rclone/trash/local)
  ALERTS_LOG           local alert log                 (default: ~/.local/state/academic-os/alerts.log)

The remote trash is always <RCLONE_REMOTE>:._trash/remote (design/04 §4.4).
EOF
}

die() {
    printf 'academic-bisync: %s\n' "$*" >&2
    exit 2
}

is_true() {
    case "${1,,}" in
        1|true|yes|on) return 0 ;;
        0|false|no|off|'') return 1 ;;
        *) die "invalid boolean value: $1" ;;
    esac
}

append_alert() {
    local level="$1" message="$2" line
    line="$(date -u +%Y-%m-%dT%H:%M:%SZ) ${level} bisync: ${message}"
    mkdir -p "$(dirname "$ALERTS_LOG")" 2>/dev/null || true
    printf '%s\n' "$line" >>"$ALERTS_LOG" 2>/dev/null || true
    printf '%s\n' "$line" >&2
}

while (($#)); do
    case "$1" in
        --dry-run) DRY_RUN=true ;;
        --resync) RESYNC=true ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unknown argument: $1" ;;
    esac
    shift
done

command -v "$RCLONE_BIN" >/dev/null 2>&1 || die "rclone binary not found: $RCLONE_BIN"
command -v flock >/dev/null 2>&1 || die "flock not found on PATH (util-linux required)"

[[ -d "$VAULT_DIR" ]] || die "vault directory does not exist: $VAULT_DIR"
if [[ ! -s "$FILTERS_FILE" ]]; then
    # rclone itself rejects a missing --filters-file; warn here so the real
    # failure (and exit code) still comes from rclone.
    printf 'academic-bisync: WARNING: filters file missing or empty: %s\n' "$FILTERS_FILE" >&2
    printf 'academic-bisync: install sync-ops/config/obsidian-filters.txt before relying on this run\n' >&2
fi

if is_true "$CHECK_ACCESS"; then
    if [[ ! -e "$SENTINEL" ]]; then
        cat >&2 <<EOF
academic-bisync: check-access sentinel is missing: $SENTINEL

Refusing to run: --check-access protects against a wrong path or an unmounted
vault. Create the sentinel on this host with content like:
  printf 'AcademicOS:check-access:%s:%s\n' "\$(date -u +%F)" "\$(hostname)" >"$SENTINEL"
and create/verify the matching sentinel at <remote>:$REMOTE_VAULT_PATH/.rclone-check.
Design: design/04 §4.5.
EOF
        exit 2
    fi
fi

[[ "$MAX_DELETE" =~ ^[0-9]+$ ]] || die "BISYNC_MAX_DELETE must be a non-negative integer"

mkdir -p "$(dirname "$LOG_FILE")" 2>/dev/null || \
    printf 'academic-bisync: WARNING: cannot create log directory for %s\n' "$LOG_FILE" >&2
mkdir -p "$(dirname "$LOCK_FILE")" || die "cannot create lock directory for $LOCK_FILE"

# Hold fd 9 for the lifetime of the process; flock -n gives us a non-blocking
# whole-file lock. Exit 75 is the conventional "temporarily unavailable" code.
exec 9>"$LOCK_FILE" || die "cannot open lock file: $LOCK_FILE"
if ! flock -n 9; then
    printf 'academic-bisync: another run already holds %s; skipping\n' "$LOCK_FILE" >&2
    exit 75
fi

args=(
    bisync "$VAULT_DIR" "$REMOTE_SPEC"
    --resilient --recover --max-lock 2m
    --conflict-resolve newer
    --conflict-loser num
    --conflict-suffix '{DateOnly}-conflict'
)

if is_true "$CHECK_ACCESS"; then
    # Our sentinel is .rclone-check (design/04 §4.5), not rclone's default
    # RCLONE_TEST — without this flag rclone looks for the wrong file.
    args+=(--check-access --check-filename .rclone-check)
fi

args+=(
    --filters-file "$FILTERS_FILE"
    --compare size,modtime,checksum
    --slow-hash-sync-only
    --backup-dir1 "$BACKUP_DIR1"
    --backup-dir2 "$TRASH_REMOTE"
    --max-delete "$MAX_DELETE"
    --create-empty-src-dirs --track-renames
    --checkers 16 --transfers 8
    --log-file "$LOG_FILE" --log-level INFO
)

if [[ "$RESYNC" == true ]]; then
    cat >&2 <<'EOF'
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
WARNING: --resync is a MANUAL RECOVERY MODE.

It rewrites bisync state and can propagate deletions. It must NEVER be placed
in a timer, cron entry or automated retry. Read design/07 §7.4.1, verify the
check-access sentinels, take a --dry-run first, and run it only once.
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
EOF
    args+=(--resync)
fi

if [[ "$DRY_RUN" == true ]]; then
    args+=(--dry-run)
    printf 'academic-bisync: dry run, rclone will make no changes\n' >&2
fi

rc=0
"$RCLONE_BIN" "${args[@]}" || rc=$?

case "$rc" in
    0)
        if [[ "$DRY_RUN" == false ]]; then
            mkdir -p "$(dirname "$STATE_FILE")" || die "cannot create state directory for $STATE_FILE"
            tmp_state="${STATE_FILE}.tmp.$$"
            date -u +%Y-%m-%dT%H:%M:%SZ >"$tmp_state"
            mv -f "$tmp_state" "$STATE_FILE"
        fi
        printf 'academic-bisync: OK\n'
        exit 0
        ;;
    7)
        append_alert CRIT "rclone exit 7 (critical, human required) — see design/07 §7.4.1"
        printf 'academic-bisync: CRITICAL (exit 7). Do not retry blindly; follow design/07 §7.4.1.\n' >&2
        exit 7
        ;;
    2)
        printf 'academic-bisync: rclone exit 2 — syntax/configuration error; fix flags or rclone.conf.\n' >&2
        exit 2
        ;;
    *)
        append_alert ERROR "rclone exited ${rc}; inspect ${LOG_FILE} and journalctl"
        printf 'academic-bisync: failed with exit %s; inspect %s\n' "$rc" "$LOG_FILE" >&2
        exit "$rc"
        ;;
esac
