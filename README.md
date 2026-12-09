# Unified Academic OS

Unified Academic OS is a self-hosted Personal OS that grew out of an academic workspace. It covers Plan, Time, Money, Body, Mind, Life and Study in one system, while keeping the existing MFF UK integrations (ReCodEx + Postal Owl + experimental SIS), research-grade FSRS engine, rclone-based sync for CESNET ownCloud, and production-grade operations (backups, monitoring, data export). The journal stays in Obsidian; the OS only connects to it.

**Ego Jinpachi** is the accountability layer: a whole-life mentor that reads the real state of the OS, decides when a commitment is slipping, and texts you on Telegram in a deliberately harsh voice (configurable). Gemini writes the message; a deterministic engine decides when it is warranted, so an LLM outage never silences accountability. See [design/11-ego-jinpachi.md](design/11-ego-jinpachi.md).

**Design before building.** The authoritative design index is [design/README.md](design/README.md).

## Sub-project map

| Sub-project | Type | Responsibility | OSS Candidate |
|---|---|---|---|
| `fsrsx` | Library (Rust + Python/TS bindings) | Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. | **Yes** — core algorithm + bindings |
| `apkg2fsrs` | CLI+Lib | Import Anki .apkg (all 3 formats, fsrsState shortcut), normalize to FSRS review logs, validate migration. | **Yes** |
| `mffkit` | Library | MFF UK integration: ReCodEx API client (sanctioned), Postal Owl read-only web client, SIS automation (experimental, feature-flagged), grade/credit extraction, scholarship calculator. | **Yes** (sanctioned parts; SIS automation behind opt-in + documented caveats) |
| `academic-api` | Backend service | Flask REST API, auth (Tailscale-native + optional session), jobs (scheduler), business logic, integrates fsrsx+mffkit. | No (app-specific) |
| `academic-web` | Frontend | Svelte SPA, KaTeX, drag-drop, session analytics/dashboard, export UI. | No |
| `sync-ops` | Ops package | rclone configs, bisync wrapper, health checks, backup/export scripts, systemd units, Docker images per service. | **Yes** — scripts/units under MIT |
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
├── sync-ops/          # Ops package (MIT)
└── .gitignore
```

## Continuous integration

GitLab CI is authoritative: `.gitlab-ci.yml` runs tests for every sub-project
(Rust, Python, web, compose, skill-tree datasets) plus image builds. The GitHub
workflow in `.github/workflows/ci.yml` only covers the API and web jobs; use
the GitLab pipeline for a full check. Run the same commands locally from the
repo root, for example:

```bash
cargo test --manifest-path fsrsx/Cargo.toml
cargo test --manifest-path apkg2fsrs/Cargo.toml
python -m pytest mffkit/tests -q
python -m pytest academic-api/tests -q
(cd academic-web && npm ci && npm run check && npm run test && npm run build)
python -m pytest sync-ops/tests -q
```

## Status

Status: Phase 7 (OSS release) in progress — see [CHANGELOG.md](CHANGELOG.md). Phase 6 operations hardening is implemented; host-level go-live verification is still pending.

## Design before building

This repo follows a "design before building" principle. All specifications live in [design/](design/). See [design/README.md](design/README.md) for the complete design index, decision log, and roadmap.

## Licensing

- **Open-source candidates (MIT):** `fsrsx/`, `apkg2fsrs/`, `mffkit/`, `sync-ops/` — each ships its own MIT `LICENSE`; Copyright (c) 2026 Academic OS contributors.
- **App-specific (unlicensed / all rights reserved until decided):** `academic-api/`, `academic-web/`, `academic-os/` — no LICENSE file included in these sub-projects at this time.
