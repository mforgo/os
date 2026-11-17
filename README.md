# Unified Academic OS

Unified Academic OS is a self-hosted Personal OS that grew out of an academic workspace. It covers Plan, Time, Money, Body, Mind, Life and Study in one system, while keeping the existing MFF UK integrations (ReCodEx + Postal Owl + experimental SIS), research-grade FSRS engine, rclone-based sync for CESNET ownCloud, and production-grade operations (backups, monitoring, data export). The journal stays in Obsidian; the OS only connects to it.

**Design before building.** The authoritative design index is [design/README.md](design/README.md).

## Sub-project map

| Sub-project | Type | Responsibility | OSS Candidate |
|---|---|---|---|
| `fsrsx` | Library (Rust + Python/TS bindings) | Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. | **Yes** — core algorithm + bindings |
| `apkg2fsrs` | CLI+Lib | Import Anki .apkg (all 3 formats, fsrsState shortcut), normalize to FSRS review logs, validate migration. | **Yes** |
| `mffkit` | Library | MFF UK integration: ReCodEx API client (sanctioned), Postal Owl read-only web client, SIS automation (experimental, feature-flagged), grade/credit extraction, scholarship calculator. | **Yes** (sanctioned parts; SIS automation behind opt-in + documented caveats) |
| `academic-api` | Backend service | Flask REST API, auth (Tailscale-native + optional session), jobs (scheduler), business logic, integrates fsrsx+mffkit. | No (app-specific) |
| `academic-web` | Frontend | Svelte SPA, KaTeX, drag-drop, session analytics/dashboard, export UI. | No |
| `sync-ops` | Ops package | rclone configs, bisync wrapper, health checks, backup/export scripts, systemd units, Docker images per service. | Partially (hardened rclone recipes) |
| `academic-os` | Orchestrator | docker-compose (multi-service), env, secrets template, deployment manifests, integration tests. | No |

## Repo layout

```
os/
├── academic-api/      # Flask REST API (app-specific)
├── academic-os/       # Orchestrator (app-specific)
├── academic-web/      # Svelte SPA (app-specific)
├── apkg2fsrs/         # Anki import (OSS)
├── design/            # Authoritative design docs
├── fsrsx/             # FSRS engine (OSS)
├── mffkit/            # MFF UK integration (OSS)
├── sync-ops/          # Ops package (partially OSS)
└── .gitignore
```

## Status

Status: all roadmap phases complete. Original academic phases 0–6 and Life OS Phases A–H (foundation + Plan/Today, Time + Obsidian Journal, Money, Body, Mind, Life, Integrations, Hardening) implemented per [design/10-life-os.md](design/10-life-os.md); Phase 7 (OSS release readiness) audited against its exit criteria per [design/08-roadmap.md](design/08-roadmap.md). The `origin` remote (GitHub) is configured but nothing has been pushed — publishing the OSS candidates is a deliberate operator decision.

## Design before building

This repo follows a "design before building" principle. All specifications live in [design/](design/). See [design/README.md](design/README.md) for the complete design index, decision log, and roadmap.

## Licensing

- **Open-source candidates (MIT):** `fsrsx/`, `apkg2fsrs/`, `mffkit/` — Copyright (c) 2026 Academic OS contributors.
- **App-specific (unlicensed / all rights reserved until decided):** `academic-api/`, `academic-web/`, `sync-ops/`, `academic-os/` — no LICENSE file included in these sub-projects at this time.
