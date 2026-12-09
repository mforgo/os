# Unified Academic OS — Complete Design Plan (v3)

## 1. Purpose

This document is the index for the full design plan requested: a complete technical specification to build an improved, multi-subproject academic OS that integrates MFF UK data (ReCodEx + experimental SIS automation), a research-grade FSRS engine, rclone-based sync for CESNET ownCloud, and production-grade operations (backups, monitoring, data export).

**Principle: Design before building.** Every subsystem is specified in enough detail to implement directly from these files.

## 2. Core Principles

1. **Risk-first** — validate SIS automation as a time-boxed spike (see roadmap). Never hard-block core FSRS/sync on SIS success.
2. **Improve, don't just wrap** — FSRS will be extended with reaction-time, sibling-aware interleaving, session planning and cost-based parameter fitting.
3. **rclone is non-negotiable** — CESNET ownCloud has quirks; only rclone (bisync/mount modes with explicit flags) is assumed compatible. Normal desktop clients have failed.
4. **Multi-subproject architecture** — split into independent packages/libraries with clear boundaries and publish selected ones as open-source.
5. **Pragmatic for old laptop** — resource-aware, avoid unnecessary process explosion while honoring multi-container/subproject split.
6. **Operations-first** — backups, monitoring, alerting and data export are specified up-front, not afterthoughts. Offline is low priority per user.
7. **Design for evolution** — sub-projects are versioned, documented, tested in isolation.

## 3. Sub-Project Map

| Sub-project | Type | Responsibility | OSS Candidate |
|---|---|---|---|
| `fsrsx` | Library (Rust + Python/TS bindings) | Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. | **Yes** — core algorithm + bindings |
| `apkg2fsrs` | CLI+Lib | Import Anki .apkg (all 3 formats, fsrsState shortcut), normalize to FSRS review logs, validate migration. | **Yes** |
| `mffkit` | Library | MFF UK integration: ReCodEx API client (sanctioned), SIS automation (experimental, feature-flagged), grade/credit extraction, scholarship calculator. | **Yes** (sanctioned parts; SIS automation behind opt-in + documented caveats) |
| `academic-api` | Backend service | Flask REST API, auth (Tailscale-native + optional session), jobs (scheduler), business logic, integrates fsrsx+mffkit. | No (app-specific) |
| `academic-web` | Frontend | Svelte SPA, KaTeX, drag-drop, session analytics/dashboard, export UI. | No |
| `sync-ops` | Ops package | rclone configs, bisync wrapper, health checks, backup/export scripts, systemd units, Docker images per service. | Partially (hardened rclone recipes) |
| `academic-os` | Orchestrator | docker-compose (multi-service), env, secrets template, deployment manifests, integration tests. | No |

**Rationale (multi-subproject):** clean boundaries for testing, reuse (fsrsx + mffkit reusable by others), selective OSS release, independent CI per package, easier to maintain on old hardware via targeted containers.

## 4. Document Index

1. [01-architecture.md](./01-architecture.md) — System topology, containers vs modular monolith tradeoff, data model, interfaces, tech stack
2. [02-fsrs-engine.md](./02-fsrs-engine.md) — Improved FSRS (reaction-time, difficulty/stability updates, interleaving/sibling constraints, session planner, cost-based optimizer, API surface)
3. [03-data-pipeline.md](./03-data-pipeline.md) — apkg import, ReCodEx client, SIS automation (spike + production fallback), scholarship calc, validation
4. [04-sync-storage.md](./04-sync-storage.md) — rclone bisync (hardened), CESNET quirks, vault layout, write rules, conflict handling, mount vs local mirror
5. [05-web-application.md](./05-web-application.md) — Flask API, Svelte SPA, auth model, KaTeX, analytics, drag-drop, export endpoints
6. [06-infrastructure.md](./06-infrastructure.md) — Hardware, Eduroam, Tailscale, Docker multi-service, GitLab CI/CD over Tailscale SSH, systemd, security
7. [07-operations.md](./07-operations.md) — Backups (3-2-1), monitoring/alerting (healthchecks.io + local), data export, retention, runbooks
8. [08-roadmap.md](./08-roadmap.md) — Phased plan with acceptance criteria, time-boxed spikes, parallelization, definition of done
9. [09-math-skill-tree.md](./09-math-skill-tree.md) — Math skill tree: solve-to-unlock problem-based progression, MFF first-year spine (Hencl MA 1 / Stovíček LA 1 / Fiala DM) + Řešitel competition gates
10. [10-life-os.md](./10-life-os.md) — Whole-life Personal OS: Plan/Time/Money/Body/Mind/Life domains, Obsidian journal contract, integrations, data model, phases and acceptance criteria (Phases A–H implemented)
11. [11-ego-jinpachi.md](./11-ego-jinpachi.md) — Ego Jinpachi: whole-life mentor and accountability agent (Gemini brain, Telegram transport, deterministic nudge engine, meta.db v7, API, jobs, privacy/safety)

## 5. Decision Log

| Decision | Rationale | Status |
|---|---|---|
| Attempt SIS automation (time-boxed spike) | User wants to try. Must not block core features; include legal/ToS caveats + fallback (manual import). | Approved |
| Improve FSRS (not wrap) | Room for improvement (reaction-time, session planning, interleaving). | Approved |
| rclone-only for CESNET | Normal clients failed; CESNET quirks require explicit vendor flags + bisync/mount control. | Non-negotiable |
| Multi-subproject + selective OSS | Reuse + community value; some app code stays closed. | Approved |
| Multi-service (not single container only) | Supports independent scaling/dev, clean boundaries; still resource-aware (can run few services on old laptop). | Approved |
| Tailscale-native auth, no JWT inside mesh | Redundant complexity; add second factor at app if needed. | Approved |
| Backups/monitoring/export required; offline low priority | Matches user requirements. | Approved |

**Last updated:** 2026-12-09
