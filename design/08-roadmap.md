# 8. Roadmap, Phases & Acceptance Criteria

Risk-first ordering. SIS automation is a **time-boxed spike**, never a blocking dependency. Core recall works from the local mirror even if remote is down.

## Phase 0 — Scaffolding (this design)
**Deliverable:** `design/` complete; repo skeleton.
**Exit criteria:** All design docs reviewed/approved; sub-project directories defined; `.env.example`, license choices, CI skeleton.

## Phase 1 — Infrastructure + Risk Spikes
**Goal:** de-risk the environment and the two external unknowns (rclone quirks vs CESNET, SIS automation).

Tasks:
1. OS + headless setup, lid-close disabled (logind), SSH.
2. Eduroam 802.1X profile; MAC randomization disabled for this network; firewall only tailscale0.
3. Tailscale up; API bind to tailscale0; DERP logging.
4. GitLab CI/CD: push → Tailscale SSH → pull → compose up. Smoke test.
5. **rclone spike:** `rclone config` with `vendor=owncloud`; verify setup (hashes, times); run a small bisync round-trip; document real quirks. Confirm blank-hash behavior.
6. **SIS spike (time-box 1–2 days):** attempt session login + one data extraction (e.g. grades or timetable ical); validate parse; record findings + rate behavior. If blocked (2FA/CAPTCHA/ToS), stop and default to manual import. Do not burn more than the box.
7. Backup + monitoring baseline (so no data exists uncontrolled).

**Exit criteria:**
- Laptop reachable over Tailscale; a trivial API is deployable via CI.
- bisync round-trip with real flags works (documented quirks).
- SIS spike: success (path proven) or documented failure with fallback decided.
- Daily SQLite backup + healthcheck configured for the trivial API.

## Phase 2 — FSRS Engine + Migration (fsrsx, apkg2fsrs)
**Goal:** correct, tested core + migratable real data.

Tasks:
1. `fsrsx` core in Rust: schedule/review/params; fixtures from reference (import test vectors).
2. Extensions (behind flags): sibling interleaving, session planner, reaction-time handling (start with logging only), cost-based optimizer w/ guardrails.
3. `fsrsx-py` (PyO3) bindings.
4. `apkg2fsrs`: parse all 3 formats; prefer `fsrsState`; SM-2 fallback; full replay fallback; migration report + validation.
5. Migrate one real deck; compare migrated states vs Anki (fixture/spot check).

**Exit criteria:**
- `fsrsx` passes reference fixtures (schedule/review parity within tolerance on the standard case).
- `.apkg` import report (counts, shortcut usage) is clean; states sane (bounded).
- Reaction times, siblings, reviews present in normalized DB.
- Property tests: no panic, monotonic review counts, clamping honored.

## Phase 3 — mffkit (ReCodEx + SIS + scholarship)
Tasks:
1. ReCodEx client (sanctioned) with token auth, read-only, rate-limited.
2. SIS: manual import path (CSV/JSON) = first-class; automation only if Phase 1 spike proved it.
3. Scholarship calculator (versioned rules for čl. 32 + Dean's measure 17/2026).
4. Normalize to `grades.db` with provenance + schema validation.

**Exit criteria:**
- ReCodEx sync fetches assignments/submissions with stored token; idempotent.
- Manual SIS import produces correct model; automation (if enabled) documented with caveats.
- Scholarship computation on real data matches manual calculation.
- No CAS credential automation.

## Phase 4 — API + Jobs (academic-api)
Tasks:
1. Flask app: resources per 05; OpenAPI.
2. SQLite schemas + migrations; WAL settings.
3. APScheduler jobs: mff refresh, optimizer, backups, exports; job_runs/logs.
4. fsrsx integration (review, session build).
5. Auth (Tailscale + optional PIN/TOTP).

**Exit criteria:**
- `/admin/health`, CRUD, session build, review action all pass integration tests.
- Job scheduler runs with idempotency + logs; failures visible.
- Sessions behind Tailscale; no plaintext secrets.

## Phase 5 — Frontend (academic-web)
Tasks:
1. Svelte SPA + Vite; dashboard, review flow (reaction-time capture + KaTeX), decks/cards.
2. Import (drag-drop `.apkg`), MFF views, scholarship view.
3. Session analytics (retention, RT by subject, cognitive load).
4. Export UI.

**Exit criteria:**
- Review flow records rating + duration; schedules correctly via fsrsx.
- KaTeX renders math in review; drag-drop `.apkg`/PDF/SVG works.
- Analytics reflect DB data; responsive (iPad/mobile/ThinkPad).
- Export creates + downloads a valid manifest.

## Phase 6 — Operations Hardening
Tasks: bisync systemd timers + guards, weekly check, DERP alerts, all runbooks tested; restore drill.
**Exit criteria:** Checklist in 07 §7.5 fully green; restore drill succeeded from backup; alert received on simulated failure.

## Phase 7 — OSS Release + Docs
Extract/test/publish: `fsrsx`, `apkg2fsrs`, `mffkit` (sanctioned + experimental clearly separated), sync tooling. Add benchmarks, migration guides, ethics/ToS notes for SIS.
**Exit criteria:** Each public repo builds, has CI, README, and at least one usage example.

## Dependency Graph / Parallelization

```text
Phase0 ─ Phase1 ─┬─ Phase2 ─┬─ Phase4 ─ Phase5 ─ Phase6 ─ Phase7
                 │           │
                 └─ Phase3 ──┘
```
- Phase 2 and Phase 3 are independent → parallelizable.
- Phase 4 needs 2 + 3 interfaces.
- Phase 6 can start the moment Phase 1 completes (backups/monitor exist early); finalize after 4/5.
- Phases 2/3 core tools can be developed without the laptop (local dev) while Phase 1 hardware work proceeds.

## Global Definition of Done
- Tests: unit + integration on all sub-projects; CI green.
- Migrations idempotent; reports produced.
- Backups/integrity verified.
- Security: no secrets in git; bound to tailscale0; feature flags default-safe.
- Docs: per-subproject README + this design updated.
- Rollback path documented (image tags, DB backup).

## Status Log
- 2026-10-18: design docs 00–08 authored. Awaiting approval to begin Phase 0/1.
- 2026-10-19: Phase 0 (scaffolding) committed. Phase 2 (`fsrsx` + `apkg2fsrs`) implemented and green: FSRS-6 core with reference parity, extensions (interleave/session/RT/optimizer), PyO3 bindings, and the full 3-format import/migration/export-sql pipeline. 32 fsrsx + 53 apkg2fsrs tests passing.
- 2026-10-20: Phase 3 (`mffkit`) implemented and green — 57 tests passing (24 calc + 10 sis + 23 recodex). `recodex`: sanctioned read-only REST client (token via env, GET-only, `min_interval` spacing + 429 `Retry-After` backoff, error mapping, tolerant pydantic models). `sis`: manual import (CSV/JSON/XLSX) as first-class path with provenance (`source`/SHA-256 `checksum`/`parsed_at`); automation behind default-off flags, no-op stub, documented caveats. `calc`: deterministic scholarship calculator per SZŘ UK čl. 32 + Dean's measure 17/2026 (versioned thresholds 2026/27, groups Ia/Ib/II/III, floor + credit rules). No CAS credential automation.
- 2026-10-22: Phase 4 (`academic-api`) implemented and green — 189 tests passing, 2 skipped (the pure-Python fallback tests, skipped because the Rust bindings are present). Flask 3 app factory with boot-time idempotent migrations over 4 SQLite DBs (`cards`/`grades`/`jobs`/`meta`) in WAL mode (`synchronous=NORMAL`, `busy_timeout=5000`, `foreign_keys=ON`). `/api/v1` surface: decks, cards, reviews, notes, grades/SIS, ReCodEx, scholarship, scheduler sessions, apkg import, exports, admin jobs/health/config, plus an OpenAPI 3.1 description generated from the live url_map (36 operations, 44 schemas) so it cannot drift. APScheduler background scheduler (health ping, backups, mff refresh, exports, optimizer) with keyed idempotency, `job_runs`/`job_logs` and failures surfaced in health/readiness. Auth: Tailscale-native + optional PIN/TOTP session; no secrets in git. Full Phase 2 → Phase 4 chain verified end-to-end: `.apkg` upload → `apkg2fsrs export-sql` → merge → decks/cards served → review persisted → session planned. Exports conform to design/07 §7.3.1: `tar.zst` container (zstd level 19) whose members are themselves zstd payloads under a `.zst` path, JSON + CSV companions for the `fsrs`/`grades` scopes, `.backup` + raw SQLite dumps, and the `vault:academic` scope over `~/Vault/AcademicOS/` (symlinks escaping the vault are skipped, never followed). `academic-api` requires Python ≥3.14 for the stdlib `compression.zstd`.
- 2026-10-25: Phase 5 (`academic-web` + attachment API) implemented and verified — Svelte 5 + Vite 7 + strict TypeScript SPA with hash routing, session auth, dashboard/review/decks/cards/import/MFF/scholarship/analytics/export/admin views, KaTeX rendering, sanitized Anki field HTML, and native SVG charts. Backend gained `/api/v1/attachments` upload/list/download (extension/size validation, safe basenames, collision suffixes, symlink containment) and OpenAPI metadata. Verification: `academic-api` 204 passed / 2 skipped, `academic-web` 26 Vitest tests + `svelte-check` 0 errors/warnings + production build + Playwright smoke against a live API. Compose now includes `web` (nginx same-origin `/api` proxy) and `compose.yaml` parses with services `api`, `web`, `jobs`.
- 2026-10-25: Phase 6 (`sync-ops`) implemented and tested — guarded rclone bisync wrapper, integrity checker, SQLite online backup with retention/cloud copy, healthcheck/alert scripts, restore drill, and systemd service/timer units. Verification: 43 stdlib-only Python/bash tests passing; CI gained `test:sync-ops` and `build:web`. Host-level deployment and Docker image builds remain unverified locally (Docker not installed; no git remote).
- 2026-10-31: Study overview + math skill tree landed on the API/data side. API `/api/v1/study*` derives per-course status from ReCodEx, cached gsheet/pdf snapshots and manual entries; the personal default courses are now seeded idempotently at boot (`ACADEMIC_API_SEED_STUDY`) instead of inside migration v2, so fresh DBs and tests start clean. `/api/v1/skills*` serves the 57-node DAG from `design/skill-tree/*.yaml` via `meta.db`, with progress/checkpoint ledgers; the SPA client plumbing (day-plan/mint helpers and skill types) is in place, but the Study/Skills views themselves are being implemented in a separate workstream and are not in `academic-web` yet. Streak tags now clear on the first review that breaks the streak. `health_ping` is registered as a scheduled hook and reads the configured healthchecks.io URL, but the actual GET is being implemented in another workstream — like the other scheduled hooks, it currently logs a no-op. Verification: `academic-api` 233 passed / 2 skipped (Docker, Python 3.14); `academic-web` 33 Vitest tests + `svelte-check` 0 errors/warnings + production build; `fsrsx` 69 and `sync-ops` 43 tests green; skill-tree validator reports 57 nodes / 88 edges / valid DAG.
- 2026-12-02: Review-flow + release polish. Web: redo the just-undone rating with `R` (button + shortcut) with rating/duration context, keyboard-shortcut legend, and a full Kodokan technique reference toggle on the Judo page. `svelte-check` is clean (0 errors/0 warnings); the earlier unrelated diagnostics are fixed rather than deferred. Docs: GitLab CI documented as authoritative (`test:*` for every sub-project), quickstarts made runnable from the repo root, `apkg2fsrs` CLI/migration flags and `fsrsx` benchmark instructions corrected, and the root license list now matches `sync-ops/LICENSE`. Verification: `academic-api` 284 passed / 18 skipped (Python 3.12); `academic-web` `svelte-check` 0/0, 33 Vitest tests, production build (Node 22). Not pushed (no GitHub credentials); GitHub workflow still covers API/web only by design.
- 2026-12-01: In-session review editing: the SPA can tag or edit the current note's fields (note-level, affecting sibling cards) without leaving the review, and can undo the just-submitted rating with the undo button or `U`. API: `POST /reviews/<id>/undo` restores the pre-rating FSRS snapshot stored on the review row (cards schema v4), recomputes streak tags, and rejects older/legacy reviews with 409; review submissions now return `review_id`. Verification: `academic-api` 284 passed / 18 skipped (Python 3.12); `academic-web` 33 Vitest tests + production build under Node 22 (pre-existing `svelte-check` warnings/errors in unrelated views remain).
- 2026-11-30: Hardening/polish batch (work landed 2026-11-25/26) committed. API: request IDs on every response/error, structured job/import logging (`app.logging_utils`), and health/readiness now reports per-DB integrity, scheduler state, FSRS bindings, auth mode and config warnings; opt-in strict config (`ACADEMIC_API_STRICT_CONFIG`) plus explicit presence-mode acknowledgement (`ACADEMIC_API_AUTH_MODE_ACK`). Import-job polling and scheduler sessions are durable in `jobs.db`/`meta.db` (survive restarts; new `GET /api/v1/imports` history). Review telemetry (`reveal_ms`, `rate_ms`, `session_pos`, `session_id`, `confidence`) with idempotent migrations (cards v2/v3, jobs v3, meta v5); session queues demote three-correct cards instead of hiding them, tag filters match whole tag names, and ordering uses last review time. Web: response-latency/confidence/lifecycle analytics and problem-card flags, Judo syllabus/rank view, review confidence + session streak + deep-link tag prefill, tag chips, YouTube embeds. Ops: GitHub Actions CI plus backup/restore/compose-smoke scripts. Verification: `academic-api` 280 passed / 18 skipped across 31 modules (Python 3.12); `academic-web` checks were not re-run in this environment (Node absent), but the batch had previously been built and deployed.
- 2026-12-09: Life OS revived onto master and Ego Jinpachi (design/11) implemented. Life OS merge resolved keeping both sides (meta v6 platform, scheduler sessions v5); Ego adds meta v7 (`ego_conversations`/`ego_messages`/`ego_nudges`/`ego_state` + `ego` module seed), a read-only whole-life context snapshot, a deterministic accountability scan (severity, quiet hours, cooldown, dedupe), Gemini chat/nudges with a deterministic in-character fallback, Telegram send + long-poll/offset persistence, in-app notification mirroring, `/api/v1/ego/*` (documented, module-gated), scheduled `ego_nudge`/`ego_daily_brief`/`ego_telegram_poll` jobs, and a web Ego view. Verification: `academic-api` 448 passed / 19 skipped; `academic-web` `svelte-check` 0/0, 128 Vitest tests, production build.
