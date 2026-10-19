# 6. Infrastructure (Laptop, Network, Deployment)

## 6.1 Hardware

- Old Lenovo laptop, headless Linux (Arch/Debian minimal)
- Lid-close sleep disabled: `HandleLidSwitch=ignore`, `LidSwitchIgnoreInhibited=no` in `/etc/systemd/logind.conf.d/` (or appropriate)
- Storage: SSD preferred (for SQLite WAL + bisync). 500GB CESNET used as cloud mirror.
- RAM: target minimum 4–8GB; old hardware — keep services lean (see 01).

## 6.2 Network (Eduroam + Tailscale)

**Eduroam 802.1X:** use NetworkManager/wpa_supplicant with correct profile. **Do NOT** enable MAC address randomization for this connection (prevents radius blacklisting per proposal). Document rationale.
- Ensure MAC stable per network
- Use PEAP/MSCHAPv2 or TTLS as per UK/MFF setup
- Fallback: wired if available

**Tailscale:** run as systemd service. Bind API only to `tailscale0`. Log `tailscale status --json` periodically for DERP relay detection (direct peer-to-peer vs DERP). Alert if falling back to DERP for extended periods (high latency).

**Firewall:** ufw/nftables allow only Tailscale (`tailscale0`) inbound to API ports (e.g. 8080 behind reverse proxy, or 5000). Block other interfaces.

## 6.3 Deployment Topology (Docker Compose)

Multi-service compose (dev/prod variants):

```yaml
services:
  api:
    build: ./academic-api
    volumes: [./data:/app/data, ~/Vault:/vault:ro? or rw as needed]
    environment: [...]
    depends_on: [web? no, api independent]
    network_mode: service:tailscale? or bind to tailscale0 via host network + firewall
  web:
    build: ./academic-web
    ports: [] # behind reverse proxy or bind to tailscale0 only
  jobs:
    build: ./academic-api
    command: ["python", "-m", "app.jobs.worker"]
    volumes: [./data:/app/data, ~/Vault:/vault]
  sync:
    build: ./sync-ops
    command: ["systemd-timer"] or one-shot; or run as systemd unit on host
```

Notes:
- Bind to `tailscale0` only: use `127.0.0.1` + Tailscale IP via `--bind` or `network_mode: host` with firewall. Alternatively run Caddy/nginx on host bound to Tailscale IP.
- `sync` can run as **systemd timer** on host (closer to cron semantics, easier for rclone + lockfiles) instead of long-lived container — both supported; prefer host systemd for rclone bisync.
- Data persisted in `./data/` (SQLite) and `~/Vault/` (mirror).

## 6.4 GitLab CI/CD over Tailscale SSH

Match proposal:
- Push to `main` → GitLab CI triggers
- Pipeline connects to laptop via **Tailscale SSH** (machine already in tailnet)
- Steps: `git pull`, `docker compose build`, `docker compose up -d` (or `systemd` reload)
- Use `tailscale ssh` or standard SSH over Tailscale IP (no public ingress)
- Secrets: `SSH_PRIVATE_KEY` (deploy key), Tailscale auth not needed if already connected; use `ssh -o StrictHostKeyChecking=no` carefully or known_hosts
- Build caching (buildx) to speed on old hardware
- Rollback: keep previous image tags

Example job (concept):
```yaml
deploy:
  only: [main]
  script:
    - ssh $DEPLOY_USER@$LAPTOP_TS_IP "cd /home/mf/mffuk/os && git pull && docker compose build && docker compose up -d && docker compose ps"
```

## 6.5 systemd Units (recommended for sync/monitor)

Prefer systemd for:
- `academic-sync.timer` + `academic-sync.service` (rclone bisync, `Type=oneshot`, `Nice=10`, `IOSchedulingClass=2`)
- `academic-sync-check.timer` (weekly `rclone check`)
- `academic-backup.timer` (daily SQLite backups)
- `academic-monitor.timer` (health pings)
- `tailscale-status-exporter.service` (DERP detection)

Benefits: logging via journal, restart policies, locking, timer semantics.

## 6.6 Secrets & Config

- `.env.example` with all vars (no secrets)
- `rclone.conf` mode 600
- SSH keys for deploy
- Feature flags: `SIS_ENABLED`, `SIS_AUTOMATION`, `BACKUP_ENABLED`, `MONITORING_ENABLED`
- Healthchecks.io UUID (if used)

## 6.7 Resource Management

- `--cpus`/`--memory` limits in compose for old hardware
- `nice`/`ionice` for sync jobs
- SQLite `journal_mode=WAL`, `synchronous=NORMAL` (safe single-user), `busy_timeout=5000`
- Avoid parallelism spikes (bisync `checkers/transfers` tunable)

## 6.8 Observability Baseline

- Logs: journald + file logs in `/var/log/rclone/`, `/var/log/academic-os/`
- Metrics minimal (counters: reviews/day, jobs ok/fail, last sync age)
- DERP detection: export `tailscale status --json | jq '.BackendState,.Peer[...]'` to metrics

## 6.9 Security Notes

- MAC randomization disabled on eduroam (documented)
- Tailscale ACLs restrict access to tailnet users only
- No public ports
- App binds to Tailscale IP only
- Secrets never in git
- bisync `--max-delete` to prevent accidental mass deletion
- Weekly integrity checks

## 6.10 Dev vs Prod

- Dev: single container or fewer services, hot reload (Vite/Flask debug off in prod)
- Prod: multi-service, nginx reverse proxy bound to Tailscale IP, systemd timers for ops, strict firewall