# 7. Operations — Backups, Monitoring, Alerting, Data Export

## 7.1 Backups (required, 3-2-1 friendly)

### 7.1.1 Strategy
Apply 3-2-1: 3 copies (local working + cloud mirror + separate backup), 2 media types, 1 off-site (CESNET ownCloud is off-device relative to laptop disk failure in some cases, but treat as mirror; keep a separate backup prefix/timestamped archives).

### 7.1.2 SQLite Backups (daily + on-demand)

Daily logical + binary-safe backup:
```bash
# sqlite3 .backup (safe with WAL)
sqlite3 /app/data/cards.db ".backup '/tmp/cards-$(date +%F_%H%M%S).db'"
# compress + checksum
zstd -19 /tmp/cards-*.db -o "cards-$(date +%F).db.zst"
sha256sum cards-*.db.zst > cards-$(date +%F).db.zst.sha256
```

Targets:
- Local: `~/.local/share/academic-os/backups/` (retain 30–90 days, rotate)
- Cloud: `cesnet:._backups/sqlite/$(date +%Y/%m)/` via `rclone copy` (separate from bisync vault; not part of bidirectional sync). Also write `backup_manifest.json` (paths, sizes, sha256, db_sizes, wal_checkpointed_at).

Rationale: SQLite backup via `.backup` is consistent even with WAL.

### 7.1.3 Vault Artifacts Backup

- bisync already uses `--backup-dir1/2` for overwritten/deleted files (per-side trash). Treat as short-term recovery (7–14 day retention).
- Long-term: periodic archive of `~/Vault/AcademicOS/` (exports, generated) → timestamped tar.zst + sha256 to backup prefix, retain 90–180 days (configurable).

### 7.1.4 Retention Policy

| Type | Retention | Notes |
|---|---|---|
| SQLite daily | 90 days local + 180 cloud | configurable |
| bisync trash | 14 days | per-side |
| Export archives | Keep user-created (no auto-delete) | user-controlled |
| Integrity check logs | 30 days | rotate |

## 7.2 Monitoring & Alerting (required)

### 7.2.1 Health Checks (external + local)

- **healthchecks.io** (optional but recommended): ping on job success (sync, backup, optimize, mff refresh). Use separate checks per critical job. Alert on missed ping (> expected interval + grace).
- **Local watchdog**: systemd OnFailure hook → email/notify (if local mail set up) or write to `/var/log/academic-os/alerts.log`.

Critical signals:
| Signal | Check | Threshold | Action |
|---|---|---|---|
| Last sync age | `stat` of last bisync success | > 2× interval (e.g. 30 min if 15m) | alert |
| bisync exit code 7 | journal | any occurrence | critical alert (needs human) |
| SQLite integrity | `PRAGMA integrity_check` weekly | != "ok" | critical |
| Disk space | `/`, `~/Vault` | > 85% (warn), > 95% (critical) | alert |
| DERP fallback | `tailscale status --json` | DERP active > 30 min continuously | warn (latency) |
| Jobs failing | job_runs failed count in last 24h | > N (configurable) | warn/critical |
| rclone check mismatch | weekly check | > 0 files differ | critical |

### 7.2.2 DERP Detection (explicit)

Log Tailscale path:
```bash
tailscale status --json | jq -r '
  .BackendState as $s |
  (.Peer // [] | map(select(.Online) | {HostName, Relay, LastSeen})) as $p |
  {"state": $s, "peers": $p}
' >> /var/log/academic-os/tailscale.jsonl
```
Alert if any peer on DERP > 30 min (configurable). Matches proposal requirement.

### 7.2.3 Logging

- rclone: `/var/log/rclone/bisync.log`, `/var/log/rclone/check.log` (rotation: logrotate, 14–30 days)
- app: `/var/log/academic-os/app.jsonl` (structured JSON), rotate
- jobs: `/var/log/academic-os/jobs.jsonl`
- alerts: `/var/log/academic-os/alerts.log`

Use journalctl for systemd units.

## 7.3 Data Export (required)

### 7.3.1 Export Formats

User-triggerable (UI + API). Include manifest with SHA256.

| Scope | Format | Compression | Notes |
|---|---|---|---|
| FSRS cards+reviews | JSON (canonical) + CSV | tar.zst | portable, schema versioned |
| SQLite dumps | `cards.db`, `grades.db`, `jobs.db`, `meta.db` (.backup + raw) | zstd | full fidelity |
| Notes/vault subset | tar of `~/Vault/AcademicOS/` + user-selected Obsidian paths | zstd | includes attachments |
| Grades (ReCodEx/SIS) | JSON + CSV | zstd | normalized, provenance included |
| Config (non-secret) | JSON | zstd | feature flags, params versions (secrets excluded) |
| Full export | combined archive | tar.zst | “everything except secrets/keys” |

### 7.3.2 Export Manifest (required)

```json
{
  "export_id": "uuid",
  "created_at": "2026-10-18T12:34:56Z",
  "created_by": "system",
  "scopes": ["fsrs","grades","vault:academic"],
  "files": [
    {"path":"fsrs/cards.json.zst","size":12345,"sha256":"..."},
    {"path":"manifest.json","size":456,"sha256":"..."}
  ],
  "schema_versions": {"fsrs":2,"grades":1},
  "includes_secrets": false
}
```

### 7.3.3 Export API/UI

- `POST /api/v1/export` → create job, returns `export_id`
- `GET /api/v1/export/{id}` → status/download (auth required)
- UI: Export page (scope checkboxes, format, compression, create/download). Never auto-delete user exports.

## 7.4 Runbooks

### 7.4.1 bisync fails with exit 7 (critical)
1. Check logs: `journalctl -u academic-sync -n 100`
2. Inspect bisync state in `~/.cache/rclone/bisync/` (dry-run first)
3. Verify check-access sentinel exists both sides
4. Run `rclone bisync ... --dry-run` to see changes
5. If safe, run `rclone bisync ... --resync` **once** (never scheduled). Investigate cause before resuming normal schedule.
6. File alert via healthchecks/alerts.log

### 7.4.2 SIS automation fails repeatedly
1. Check `SIS_AUTOMATION` flag, network, rate limits
2. Review last N job logs (shows parse failures)
3. Switch to manual import (fallback) — UI shows warning. Do not force retries aggressively (respect robots.txt intent).
4. Time-box: if >3 consecutive failures in 24h, auto-disable `SIS_AUTOMATION` (safety) and alert.

### 7.4.3 Disk full (>95%)
1. Rotate backups (local) per retention
2. Check bisync trash size (`--backup-dir1/2`)
3. Verify `rclone check` not duplicating
4. Compress old exports if any
5. Alert critical; pause non-essential jobs

### 7.4.4 SQLite corruption
1. Stop app/jobs writing
2. `sqlite3 cards.db "PRAGMA integrity_check;"` → get full report
3. Attempt `.recover` or restore from last good backup (latest `.backup` before corruption)
4. Verify checksums of restored DB
5. Restart services, alert critical

### 7.4.5 DERP stuck >30 min
1. Check Tailscale connectivity (`tailscale status`, `tailscale ping`)
2. Check Eduroam/Wi-Fi; try wired
3. Verify no captive portal; networkManager state
4. If persistent, note latency impact (remote access slower) — not critical for local operation

### 7.4.6 Mass-delete prevented (`--max-delete`)
1. bisync aborts to protect data. Inspect what would be deleted (dry-run/listings)
2. If intentional (e.g. large cleanup), increase `--max-delete` temporarily or adjust filters
3. Never remove guardrail permanently

## 7.5 Operational Checklist (go-live)

- [ ] Backups tested (restore drill on non-prod)
- [ ] `--check-access` sentinels created on both remotes/local
- [ ] Filters file in place (obsidian filters)
- [ ] logrotate configured for all logs
- [ ] systemd timers enabled/started
- [ ] healthchecks.io checks created (or local alerting)
- [ ] Weekly `rclone check` passes once
- [ ] Export creates valid archive + verifies sha256
- [ ] SIS automation time-boxed spike completed; fallback verified

## 7.6 Offline Mode (note on priority)

Per user: offline mode low priority. Design remains filesystem-first (local mirror + SQLite) so core review works without network (Tailscale down/Eduroam down) — app can serve locally on laptop. Sync/export require connectivity; this matches “graceful degradation” without full PWA complexity.