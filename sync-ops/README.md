# sync-ops

**Purpose:** hardened rclone bisync, SQLite backup/restore, health checks and systemd units for the Academic OS host.

**Current status:** Phase 6 — implemented and tested (43 tests, stdlib-only Python + bash).

**Design docs:** [design/04-sync-storage.md](../design/04-sync-storage.md) (bisync/safety/filters) and [design/07-operations.md](../design/07-operations.md) (backups, monitoring, runbooks, go-live checklist). Deployment context is in [design/06-infrastructure.md](../design/06-infrastructure.md).

**Tech stack:** bash, rclone, systemd, stdlib Python 3.9+ (`sqlite3`, `hashlib`, `json`, `urllib`), optional `zstd`. No third-party Python packages.

## What is here

| Path | Purpose |
|---|---|
| `bin/bisync.sh` | The only supported bisync entry point: flock, check-access sentinel, hardened flags, exit-code mapping, manual `--resync`. |
| `config/obsidian-filters.txt` | Exact design/04 §4.6 filter rules (volatile Obsidian state, conflicts, `.git`). |
| `scripts/backup_sqlite.py` | Consistent `sqlite3.Connection.backup()` snapshots, SHA-256 manifest, zstd, retention, optional rclone cloud copy. |
| `scripts/health_check.py` | Local watchdog for sync age, SQLite integrity, disk, failed jobs; optional healthchecks.io ping. |
| `scripts/restore_drill.py` | Non-production restore drill: newest backup → temp dir → integrity + row counts. |
| `scripts/check_integrity.sh` | Weekly `rclone check -c` wrapper sharing the bisync env. |
| `systemd/` | Bisync/check/backup services + timers, failure alert template, env template. |
| `tests/` | Hermetic pytest suite (no network, no real rclone/zstd required, no root paths). |

Runtime files never live in the repository. Defaults are under `~/.local/state/academic-os/`, `~/.local/share/academic-os/` and `~/.cache/rclone/`; `.gitignore` covers accidental local logs/backups.

## Install (host-level)

Prerequisites: `rclone` configured for CESNET (`design/04 §4.2`), `flock` (util-linux), `systemd`, and optionally `zstd` for compression. The scripts never install, enable or start anything themselves.

### 1. Install the executables

The unit files call stable names in `~/.local/bin`; symlinks keep the checkout authoritative:

```bash
mkdir -p ~/.local/bin
ln -sfn "$PWD/sync-ops/bin/bisync.sh"          ~/.local/bin/academic-bisync
ln -sfn "$PWD/sync-ops/scripts/check_integrity.sh" ~/.local/bin/academic-check-integrity
ln -sfn "$PWD/sync-ops/scripts/backup_sqlite.py"   ~/.local/bin/academic-backup
ln -sfn "$PWD/sync-ops/scripts/health_check.py"    ~/.local/bin/academic-health
ln -sfn "$PWD/sync-ops/scripts/restore_drill.py"   ~/.local/bin/academic-restore-drill
```

Alternatively run the scripts directly from `sync-ops/`; only the unit files require the `~/.local/bin` names.

### 2. Environment file

```bash
mkdir -p ~/.config/academic-os
cp sync-ops/systemd/academic-os.env.example ~/.config/academic-os/academic-os.env
chmod 600 ~/.config/academic-os/academic-os.env
# edit absolute paths (systemd EnvironmentFile does not expand "~")
```

The file contains no secrets. rclone credentials remain in `rclone.conf` (mode 600, obscured password — see `secrets/README.md`).

### 3. Filters and check-access sentinel

```bash
mkdir -p ~/.config/rclone
cp sync-ops/config/obsidian-filters.txt ~/.config/rclone/obsidian-filters.txt

# Local sentinel (design/04 §4.5). The remote counterpart must exist too:
printf 'AcademicOS:check-access:%s:%s\n' "$(date -u +%F)" "$(hostname)" > ~/Vault/.rclone-check
rclone copyto ~/Vault/.rclone-check cesnet:Vault/.rclone-check
```

`bisync.sh` refuses to run when `~/Vault/.rclone-check` is missing. This is intentional: it protects against an unmounted/wrong vault path.

### 4. Logs and state

The user units use `~/.local/state/academic-os/alerts.log` as the documented equivalent of `/var/log/academic-os/alerts.log` (a user service cannot write `/var/log` without root). Set `ALERTS_LOG` to an absolute path if you run the units system-wide. rclone log directories are created by the wrapper; for the design paths use:

```bash
sudo install -d -m 0755 /var/log/rclone /var/log/academic-os
# optional but recommended (design/07 §7.2.3): configure logrotate for
# /var/log/rclone/{bisync,check}.log and /var/log/academic-os/*.log
```

### 5. Enable the timers (host-level decision — not done by this code)

```bash
mkdir -p ~/.config/systemd/user
cp sync-ops/systemd/academic-*.service sync-ops/systemd/academic-*.timer \
   ~/.config/systemd/user/
systemctl --user daemon-reload

# Enable only after the smoke tests below pass:
systemctl --user enable --now academic-bisync.timer
systemctl --user enable --now academic-check.timer
systemctl --user enable --now academic-backup.timer

# Run timers while logged out (optional, for a headless host):
loginctl enable-linger "$USER"
```

The same steps are the host-only part of the design/07 §7.5 checklist: enabling timers, creating sentinels on both sides, configuring logrotate and creating healthchecks.io checks are deliberately **not** performed by these scripts.

If your checkout is not at `~/mffuk/os`, adjust `WorkingDirectory=` and `Documentation=` in the unit files.

## Environment variables

Aliases are accepted for compatibility with the repository `.env.example`: `LOCAL_VAULT` → `VAULT_DIR`, `RCLONE_REMOTE_PATH` → `REMOTE_VAULT_PATH`.

| Variable | Default | Used by |
|---|---|---|
| `RCLONE_REMOTE` | `cesnet` | bisync, check |
| `VAULT_DIR` / `LOCAL_VAULT` | `~/Vault` | bisync, check, health |
| `REMOTE_VAULT_PATH` / `RCLONE_REMOTE_PATH` | `Vault` | bisync, check |
| `BISYNC_FILTERS_FILE` | `~/.config/rclone/obsidian-filters.txt` | bisync, check |
| `BISYNC_LOG_FILE` | `/var/log/rclone/bisync.log` | bisync |
| `BISYNC_LOCK_FILE` | `~/.cache/rclone/bisync/academic-os.lock` | bisync |
| `BISYNC_STATE_FILE` | `~/.local/state/academic-os/last-sync` | bisync (writes), health (reads) |
| `BISYNC_BACKUP_DIR1` | `~/.local/share/rclone/trash/local` | bisync |
| `BISYNC_MAX_DELETE` | `10` | bisync (`--max-delete`) |
| `BISYNC_CHECK_ACCESS` | `true` | bisync (sentinel + `--check-access`) |
| `BISYNC_INTERVAL_MIN` | `15` | health threshold; timer cadence via drop-in |
| `RCLONE_CHECK_LOG_FILE` | `/var/log/rclone/check.log` | check |
| `ACADEMIC_API_DATA_DIR` | `data` (repo `./data` under systemd `WorkingDirectory`) | backup, health |
| `BACKUP_LOCAL_DIR` | `~/.local/share/academic-os/backups` | backup, restore |
| `BACKUP_CLOUD_PREFIX` | unset (no copy) | backup |
| `BACKUP_RETENTION_DAYS` | `90` | backup |
| `ALERTS_LOG` | `/var/log/academic-os/alerts.log` (units use `~/.local/state/...`) | health, bisync, alert unit |
| `HEALTHCHECKS_URL` | unset (no ping) | health |
| `HEALTHCHECKS_SYNC_UUID`, `HEALTHCHECKS_BACKUP_UUID`, `HEALTHCHECKS_JOBS_UUID` | unset | operator composition of per-job URLs |
| `FAILED_JOBS_WARN` / `FAILED_JOBS_CRIT` | `3` / `10` | health |

## Usage

```bash
# Manual dry run, then a normal run (never schedule --resync):
~/.local/bin/academic-bisync --dry-run
~/.local/bin/academic-bisync

# Recovery only (design/07 §7.4.1). The wrapper prints a loud warning:
~/.local/bin/academic-bisync --resync

# Weekly integrity check:
~/.local/bin/academic-check-integrity --dry-run
~/.local/bin/academic-check-integrity

# Backup + manifest + retention, optional cloud copy:
~/.local/bin/academic-backup --data-dir /home/me/mffuk/os/data \
  --backup-dir ~/.local/share/academic-os/backups --retention-days 90

# Health (exit 0 OK / 1 WARN / 2 CRIT):
~/.local/bin/academic-health --data-dir /home/me/mffuk/os/data \
  --alerts-log /tmp/academic-alerts.log

# Restore drill (temporary directory only; production data is untouched):
~/.local/bin/academic-restore-drill --backup-dir ~/.local/share/academic-os/backups
```

Every script supports `--help`.

### Backup artifacts and safety

The backup script discovers `*.db` directly under the data directory and uses the SQLite online backup API (`Connection.backup()`), never a raw file copy. Snapshots are named `academic-os-<db>__<UTC-stamp>.db` or `.db.zst`, and `backup_manifest.json` records:

- `created_at`, `host`, `compression`, `wal_checkpointed_at`
- per-database `name`, `source`, `path`, `size_bytes`, `uncompressed_size_bytes`, `sha256`
- a flat `files` list with paths, sizes and SHA-256 digests

If `zstd` is on `PATH` the snapshot is compressed with `zstd -19`; otherwise the plain `.db` is kept and the manifest says `"compression": "none"`. If `BACKUP_CLOUD_PREFIX`/`--cloud-prefix` is set, each new artifact and the manifest are copied to `<prefix>/<YYYY>/<MM>/` with `rclone copy`; when unset, rclone is never invoked.

Retention only deletes files matching the tool-owned `academic-os-*__<UTC-stamp>.db[.zst]` pattern and older than `BACKUP_RETENTION_DAYS`. It never deletes arbitrary files, directories or user exports. A run with no `*.db` exits nonzero (a silent "successful" empty backup would hide a broken mount).

### Health thresholds and exit codes

| Signal | WARN | CRIT |
|---|---|---|
| Last bisync success | age > `2×` `BISYNC_INTERVAL_MIN` | age > `4×` interval, or state file missing |
| SQLite `PRAGMA integrity_check` | — | result != `ok` / unreadable DB |
| Disk `/` and vault | > 85% | > 95% |
| Failed `job_runs` in 24 h | ≥ 3 (`FAILED_JOBS_WARN`) | ≥ 10 (`FAILED_JOBS_CRIT`) |

Exit status is `0` OK, `1` WARN, `2` CRIT. A WARN/CRIT line is appended to `--alerts-log`. With `--healthchecks-url`/`HEALTHCHECKS_URL`, healthchecks.io is pinged only when every other check is OK. Missing `jobs.db` or a missing `job_runs` table is tolerated (no false CRIT on a fresh install).

### Restore drill

`restore_drill.py` prefers `backup_manifest.json`, falls back to scanning the newest artifact per database, copies/decompresses each database into a fresh `TemporaryDirectory`, runs `PRAGMA integrity_check` and prints per-table row counts. It never opens a backup in place and never writes to the production data directory. Nonzero exit means at least one database failed integrity/restore or no backups were found.

### Changing the sync cadence

systemd timer values cannot read environment variables. `academic-bisync.timer` ships with `OnUnitActiveSec=15m` (the `BISYNC_INTERVAL_MIN=15` default). If you change `BISYNC_INTERVAL_MIN`, add a user drop-in:

```bash
mkdir -p ~/.config/systemd/user/academic-bisync.timer.d
cat >~/.config/systemd/user/academic-bisync.timer.d/interval.conf <<EOF
[Timer]
OnUnitActiveSec=${BISYNC_INTERVAL_MIN:-15}min
EOF
systemctl --user daemon-reload
```

The weekly check timer is Sunday 03:00 with `Persistent=true`; the backup timer is daily 02:30 with `Persistent=true`. Both timers use randomized delays to avoid thundering-herd behaviour on old hardware. Services use `Type=oneshot`, `Nice=10`, `IOSchedulingClass=best-effort` and `OnFailure=academic-os-alert@%n.service`.

## Runbook pointers (design/07 §7.4)

| Situation | Action |
|---|---|
| bisync exit 7 (critical) | Read the wrapper's message; `journalctl --user -u academic-bisync -n 100`; inspect `~/.cache/rclone/bisync/`; verify both sentinels; run `academic-bisync --dry-run`; run `--resync` **once** only if safe; investigate before re-enabling the timer. design/07 §7.4.1 |
| Mass delete prevented (`--max-delete`) | Inspect the dry-run/listing; if intentional, temporarily raise `BISYNC_MAX_DELETE` or fix filters; never remove the guard permanently. design/07 §7.4.6 |
| Disk >95% | Run the backup script (prunes old local artifacts), inspect `~/.local/share/rclone/trash/local` and the remote trash, then alert CRIT. design/07 §7.4.3 |
| SQLite corruption | Stop writers; `sqlite3 <db> "PRAGMA integrity_check;"`; restore the latest good snapshot (use `academic-restore-drill` first); verify SHA-256; restart services. design/07 §7.4.4 |
| SIS automation failures | Out of scope here; see design/07 §7.4.2 (feature flag/manual fallback). |
| DERP stuck | Out of scope here; the opt-in host-level check lives in [`../monitoring/`](../monitoring/README.md) (not enabled automatically). See design/07 §7.4.5. |

### Go-live checklist (design/07 §7.5)

- [ ] Restore drill passes on non-production data (`academic-restore-drill`).
- [ ] Sentinels exist locally and remotely (`--check-access`).
- [ ] Filters file installed from `config/obsidian-filters.txt`.
- [ ] logrotate configured for rclone/app/alerts logs.
- [ ] Timers enabled/started (host-level, see install step 5).
- [ ] healthchecks.io checks created, or `ALERTS_LOG` monitoring in place.
- [ ] Weekly `rclone check` passes once (`academic-check-integrity`).
- [ ] Export archive + SHA-256 verification (handled by `academic-api`).
- [ ] SIS spike/fallback verified (out of scope here).

## Tests

The suite is hermetic and needs only Python 3.12+ and pytest. It uses a fake `rclone` shim on `PATH`, real temporary SQLite databases, and skips zstd-specific assertions when zstd is unavailable. No network, no root paths, no production data.

```bash
# From the repository root:
pip install -q pytest
python -m pytest sync-ops/tests -q          # 43 passed

# From inside sync-ops:
cd sync-ops
python -m pytest tests -q                   # 43 passed
```

`bash -n` is run for every shell script by the suite, together with flag/exit-code/lock/sentinel tests. The CI job `test:sync-ops` runs the same command on `python:3.12`.

## Design deviations / notes

1. **Timer cadence:** systemd cannot interpolate `BISYNC_INTERVAL_MIN` into `OnUnitActiveSec`; the unit ships with 15m and the README documents the drop-in. This is a systemd limitation, not a missing script feature.
2. **Alert log path:** user units write `~/.local/state/academic-os/alerts.log` instead of `/var/log/academic-os/alerts.log` because unprivileged user services cannot write `/var/log`. `ALERTS_LOG` overrides it for system-wide deployments; the message format is identical.
3. **Cloud copy granularity:** the backup script invokes `rclone copy` once per new artifact plus the manifest, rather than copying the whole backup directory. That keeps old local backups from being re-uploaded into the current cloud month while still using the required `rclone copy <local> <prefix>/<YYYY>/<MM>/` shape.
4. **Health sync-age levels:** WARN starts at `2×` the interval and CRIT at `4×`; design/07 only specifies ">2× alert", so the split makes the exit-code contract (WARN vs CRIT) explicit.
git -C /home/mf/mffuk/os add sync-ops/README.md && git commit -m "sync-ops: clarify publish scope" 2>&1 | tail -2