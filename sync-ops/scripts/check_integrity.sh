#!/usr/bin/env bash
# -----------------------------------------------------------------------------
# academic-check-integrity — weekly `rclone check -c` (design/04 §4.5/§7.2.1)
#
# Compares local vault checksums with the remote. Nonzero exit means a mismatch
# or an rclone error; systemd's OnFailure hook records the alert.
#
# Uses the same environment as bin/bisync.sh:
#   RCLONE_REMOTE, VAULT_DIR (LOCAL_VAULT), REMOTE_VAULT_PATH
#   (RCLONE_REMOTE_PATH), BISYNC_FILTERS_FILE
#   RCLONE_CHECK_LOG_FILE (default: /var/log/rclone/check.log)
# -----------------------------------------------------------------------------
set -euo pipefail

RCLONE_REMOTE="${RCLONE_REMOTE:-cesnet}"
RCLONE_BIN="${RCLONE_BIN:-rclone}"
VAULT_DIR="${VAULT_DIR:-${LOCAL_VAULT:-$HOME/Vault}}"
REMOTE_VAULT_PATH="${REMOTE_VAULT_PATH:-${RCLONE_REMOTE_PATH:-Vault}}"
FILTERS_FILE="${BISYNC_FILTERS_FILE:-$HOME/.config/rclone/obsidian-filters.txt}"
LOG_FILE="${RCLONE_CHECK_LOG_FILE:-/var/log/rclone/check.log}"
REMOTE_SPEC="${RCLONE_REMOTE%:}:${REMOTE_VAULT_PATH}"

DRY_RUN=false

usage() {
    cat <<'EOF'
Usage: check_integrity.sh [--dry-run]

Run `rclone check -c` between the local vault and the remote using the shared
Obsidian filters. This is the weekly integrity check from design/04 §4.5 and
design/07 §7.2.1.

Options:
  --dry-run   Pass --dry-run to rclone.
  -h, --help  Show this help.

Environment (same as bisync.sh):
  RCLONE_REMOTE        rclone remote name              (default: cesnet)
  VAULT_DIR            local vault directory           (default: $LOCAL_VAULT or ~/Vault)
  REMOTE_VAULT_PATH    path inside the remote          (default: $RCLONE_REMOTE_PATH or Vault)
  BISYNC_FILTERS_FILE  Obsidian filter file            (default: ~/.config/rclone/obsidian-filters.txt)
  RCLONE_CHECK_LOG_FILE rclone log                     (default: /var/log/rclone/check.log)

Exit status: 0 = identical, nonzero = differs or rclone failure.
EOF
}

while (($#)); do
    case "$1" in
        --dry-run) DRY_RUN=true ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; printf 'academic-check: unknown argument: %s\n' "$1" >&2; exit 2 ;;
    esac
    shift
done

command -v "$RCLONE_BIN" >/dev/null 2>&1 || {
    printf 'academic-check: rclone binary not found: %s\n' "$RCLONE_BIN" >&2
    exit 2
}
[[ -d "$VAULT_DIR" ]] || {
    printf 'academic-check: vault directory does not exist: %s\n' "$VAULT_DIR" >&2
    exit 2
}
if [[ ! -s "$FILTERS_FILE" ]]; then
    printf 'academic-check: WARNING: filters file missing or empty: %s\n' "$FILTERS_FILE" >&2
fi

mkdir -p "$(dirname "$LOG_FILE")" 2>/dev/null || \
    printf 'academic-check: WARNING: cannot create log directory for %s\n' "$LOG_FILE" >&2

args=(
    check -c "$VAULT_DIR" "$REMOTE_SPEC"
    --filter-from "$FILTERS_FILE"
    --checkers 8 --transfers 8
    --log-file "$LOG_FILE" --log-level INFO
)
if [[ "$DRY_RUN" == true ]]; then
    args+=(--dry-run)
fi

rc=0
"$RCLONE_BIN" "${args[@]}" || rc=$?

if [[ "$rc" -eq 0 ]]; then
    printf 'academic-check: OK — local and remote checksums match\n'
else
    printf 'academic-check: MISMATCH/FAILURE (exit %s) — inspect %s and design/07 §7.2.1\n' "$rc" "$LOG_FILE" >&2
fi
exit "$rc"
