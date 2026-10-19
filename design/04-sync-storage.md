# 4. Sync, Storage & Vault (rclone-only)

## 4.1 Non-negotiable: rclone

CESNET ownCloud has quirks; normal clients (desktop apps) failed. Use **rclone** exclusively. Vendor-specific handling required.

## 4.2 Remote Config (owncloud vendor)

Use `vendor = owncloud` (not generic WebDAV):

```ini
[cesnet]
type = webdav
url = https://owncloud.cesnet.cz/remote.php/webdav/
vendor = owncloud
user = ...
pass = $(rclone obscure ...)
# performance/robustness
# owncloud_exclude_shares = true
# owncloud_exclude_mounts = true
# pacer_min_sleep = 10ms
```

Rationale: owncloud vendor enables MD5+SHA1 checksums, `X-OC-Mtime` (modtime), PROPPATCH propset, streaming uploads ([webdav.go evidence in prior research]). Generic WebDAV lacks reliable hashes/modtimes.

## 4.3 Local Layout

```
~/Vault/              # bisync source (authoritative mirror for app reads)
  ├── AcademicOS/     # app-managed notes/cards exports, generated artifacts
  ├── Obsidian/       # user Obsidian vault (if desired) — synced carefully
  ├── Attachments/    # PDFs/SVGs from iPad Concepts etc
  └── .rclone-check   # access sentinel (see 4.5)
```

App reads from `~/Vault/AcademicOS/` (filesystem) — zero WebDAV latency, avoids VFS reliability issues. User notes in Obsidian/Attachments synced bidirectionally with bisync.

## 4.4 Bidirectional Sync: rclone bisync (hardened)

Use bisync (not sync one-way) with snapshot model + safety net.

**Recommended flags:**
```bash
rclone bisync ~/Vault cesnet:Vault \
  --resilient --recover --max-lock 2m \
  --conflict-resolve newer \
  --conflict-loser num \
  --conflict-suffix {DateOnly}-conflict \
  --check-access \
  --filters-file ~/.config/rclone/obsidian-filters.txt \
  --compare size,modtime,checksum \
  --slow-hash-sync-only \
  --backup-dir1 ~/.local/share/rclone/trash/local \
  --backup-dir2 cesnet:._trash/remote \
  --max-delete 10 \
  --create-empty-src-dirs --track-renames \
  --checkers 16 --transfers 8 \
  --log-file /var/log/rclone/bisync.log --log-level INFO
```

Notes:
- `--compare size,modtime,checksum`: ownCloud can return blank hashes → never checksum-only.
- `--backup-dir1/2`: per-side backups (must be same remote as path).
- `--max-delete 10`: sanity check (prevent mass delete). Consider percentage in prod.
- `--track-renames`: better UX for moving files.
- `--resilient --recover --max-lock 2m`: matches bisync best practice.

**Scheduling:** systemd timer (preferred over cron) every 5–15 min (tunable). On battery/eduroam flakiness, backoff on failures.

## 4.5 Safety Guards

- **check-access**: require matching sentinel files on both sides (e.g. `.rclone-check` with content `AcademicOS:check-access:YYYY-MM-DD:hostname`). Aborts if missing (guards against wrong path/unmounted).
- **Locking**: lock file in `~/.cache/rclone/bisync/` prevents concurrent runs; `--max-lock 2m` prevents stale locks.
- **Exit codes:** alert on 7 (critical, needs human), 2 (syntax), log others.
- **Weekly integrity check:** `rclone check -c ~/Vault cesnet:Vault --filter-from ...` via systemd timer (Sunday 03:00).

## 4.6 Obsidian Filters (critical)

Create `~/.config/rclone/obsidian-filters.txt`:

```text
# volatile per-device state
- .DS_Store
- Thumbs.db
- desktop.ini
- .obsidian/workspace.json
- .obsidian/workspace-mobile.json
- .obsidian/workspaces.json
- .obsidian/cache/*
- .obsidian/plugins/*/data.json
- .trash/*
- .git/*
- *conflict*
+ **
- *
```

Rationale: `.obsidian/workspace*.json` rewritten constantly (open tabs/layout) → write races. Exclude conflict copies from re-syncing. Never sync `.git/` (separates concerns; git for notes is alternative but not required).

## 4.7 Web App Write Rules

- App writes **only** under `~/Vault/AcademicOS/` (and DB files in app data dir).
- Never write to paths under Obsidian/ that are actively edited by Obsidian while bisync runs. Coordinate via “quiet periods” or write to AcademicOS/ exports.
- Bisync snapshot model tolerates external changes; avoid writing the same file from app and user simultaneously.
- If app needs to read user files outside AcademicOS/, use read-only access to local mirror only.
- **No double-sync:** don’t run two sync tools on same vault.

## 4.8 Mount vs Local Mirror

**Recommendation: local mirror (bisync) + filesystem reads.** Do **not** have the web app read directly via `rclone mount` for hot paths.

| Mode | Use | Notes |
|---|---|---|
| Local mirror (bisync) | Default for app I/O | Fast, reliable, retry semantics handled by bisync. App sees consistent state. |
| `rclone mount --vfs-cache-mode full --read-only` | Optional read-only browsing of remote-only trees | Separate cache dir if used; never mount same paths as bisync write targets. |
| `rclone mount --vfs-cache-mode writes` | Avoid for general backend writes | Mount write semantics are fragile vs bisync; not recommended for this app. |

If true real-time remote access needed later, use read-only mount with own cache dir. Never run bisync and a writable mount against same remote subtree.

## 4.9 CESNET-Specific Quirks (to verify in spike)

- ownCloud vendor required (MD5+SHA1, X-OC-Mtime). Generic WebDAV fails checksum/modtime expectations.
- Hashes may be blank on server-side copies → `size,modtime,checksum` is required.
- 1-second modtime precision → `--conflict-resolve newer` may fall back to `none` (both kept) — this is safe.
- Large 500GB tree: need `--fast-list`, `--checkers/transfers` tuned, `--timeout`, `--low-level-retries`. Monitor API call rate.
- Federated shares/mounts: `owncloud_exclude_shares/mounts=true` recommended to avoid noise.
- Authentication: user/pass or bearer token; 2FA? CESNET ownCloud may require app password if 2FA enabled — verify.

## 4.10 Data Integrity

- `rclone check -c` weekly (compare checksums) for critical paths.
- Backup manifests (SHA256) for all export archives (07).
- bisync keeps listing snapshots for `--recover`.
- App DBs: daily backup to ownCloud trash prefix + local copy.