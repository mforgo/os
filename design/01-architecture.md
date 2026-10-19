# 1. Architecture

## 1.1 Goals & Constraints

- Single-user, self-hosted on old Lenovo laptop (headless Linux)
- Multi-subproject: libraries + services + ops
- Improved FSRS (research-grade) vs. wrapper
- rclone-only for CESNET ownCloud (WebDAV quirks)
- SIS automation spike + safe fallback
- Operations: backups, monitoring, alerting, data export (offline low priority)

## 1.2 High-Level Topology

```text
Clients (ThinkPad/iPad/mobile)
  ↓ Tailscale (tailscale0 only)
API Gateway (academic-api, Flask)
  ├─ fsrsx (Rust core + Py/TS bindings)  [OSS]
  ├─ mffkit (ReCodEx + SIS)             [OSS parts]
  ├─ academic-web (Svelte SPA, served or proxied)
  ├─ SQLite (cards.db, grades.db, jobs.db, meta.db) — WAL
  └─ Local mirror ~/Vault (bisync target)
rclone bisync (systemd timer/cron) ↔ CESNET ownCloud (vendor=owncloud)
Backups (rclone sync to backup prefix) + monitoring (healthchecks + local)
```

## 1.3 Service Boundaries (Multi-Service)

Recommended split (Docker Compose, multiple services):

| Service | Image | Purpose | Resources (target) |
|---|---|---|---|
| `api` | `academic-os/api` | Flask REST, jobs, business logic | 50–150MB RSS |
| `web` | `academic-os/web` (nginx:alpine) | Serve Svelte build + reverse proxy to api | 5–20MB |
| `sync` | `academic-os/sync` | rclone bisync wrapper (one-shot/systemd timer, not long-lived daemon unless mount) | bursty, <10MB |
| `jobs` | `academic-os/api` (worker) | APScheduler/RQ-style background jobs (scraper, optimizer, backups) | 20–80MB |
| `monitor` | `academic-os/monitor` | Healthcheck pings, log tail, metrics exporter (optional) | <10MB |

Rationale: honors “multiple sub-projects/services”, isolates I/O (sync), keeps blast radius small. On very old hardware can run api+web+jobs on one container in dev, split in prod — topology is configurable.

## 1.4 Data Model (Core)

Databases (SQLite, WAL mode, foreign keys on):

| DB | Tables (high-level) | Notes |
|---|---|---|
| `cards.db` | cards, notes, decks, reviews_fsrs, fsrs_params, card_states, siblings | FSRS state (D,S,R,timestamps), reaction times, interleaving flags |
| `grades.db` | courses, assignments, submissions_recodex, sis_grades, sis_attempts, scholarship_periods, scholarship_results | Normalized MFF data; SIS writes only if validated |
| `jobs.db` | jobs, job_runs, job_logs | Idempotent, retryable, backpressure |
| `meta.db` | config, migrations, export_manifests, backup_manifests | System state, checksums |

Schema details in 02-03.

## 1.5 Interfaces (Contracts)

| Boundary | Contract | Notes |
|---|---|---|
| fsrsx ↔ api | Python/FFI (PyO3) or HTTP (internal) | Prefer PyO3 for perf; internal only |
| mffkit ↔ api | Python API (sync/async) | Feature flags: `SIS_ENABLED`, `SIS_AUTOMATION` |
| api ↔ web | REST (OpenAPI) under `/api/v1` | JSON, cursor pagination |
| sync ↔ ownCloud | rclone bisync (vendor=owncloud) | See 04 |
| ops ↔ external | healthchecks.io ping, log files, export archives (tar.zst+SHA256) | See 07 |

## 1.6 Tech Stack

| Layer | Choice | Rationale |
|---|---|---|
| Core algo | Rust (fsrsx) | Deterministic, fast, testable, bindings |
| Backend | Flask + APScheduler | Simpler than FastAPI for single-user, explicit control |
| Frontend | Svelte + Vite, KaTeX | Lightweight, fast on old hardware |
| DB | SQLite (sqlite3 + WAL) | Perfect single-user, simple backups |
| Sync | rclone (bisync/mount) | Non-negotiable (CESNET) |
| Packaging | Docker (multi-service), systemd timers | Reproducible, cron-like + supervision |
| CI/CD | GitLab CI over Tailscale SSH | Matches proposal (automated deploy on push) |

## 1.7 Security Model

- Network binding: Tailscale `tailscale0` only (API gateway not exposed to LAN/Wi-Fi unless ACL allows). No public internet exposure.
- Auth: Tailscale-native device identity + app session cookie (HttpOnly, Secure, SameSite=Lax). No JWT inside mesh (complexity > benefit). Optional TOTP/PIN if desired.
- Secrets: `.env` template, never committed; Docker secrets or mounted files.
- Principle of least privilege: feature-flag SIS automation; read-only tokens for ReCodEx where possible; rclone uses least-privileged remote path.
- Data minimization: only fetch grades needed for scholarship/zápočet; logs avoid PII where feasible.

## 1.8 Definition of Interfaces (for OSS sub-projects)

- `fsrsx`: semver, `fsrsx-core` (Rust), `fsrsx-py` (PyO3), `fsrsx-ts` (wasm) — public API documented, backward compatible where feasible.
- `apkg2fsrs`: CLI `apkg2fsrs import ...` + library API, JSON schema for normalized review logs.
- `mffkit`: `mffkit.recodex` (sanctioned), `mffkit.sis` (experimental, `SIS_AUTOMATION` gate, emits warnings/caveats in README/docs).