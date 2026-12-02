# Changelog

## [Unreleased]
- web: redo the last rating with `R` (and undo with `U`), with rating/duration context and a keyboard-shortcut legend
- web: full Kodokan technique reference view on the Judo page; cleaner `svelte-check` output (0 errors/0 warnings) and released stat-card icon types
- docs: OSS release polish — GitLab CI documented as authoritative, runnable README examples, corrected apkg2fsrs CLI/migration flags and fsrsx benchmark instructions, root license list reconciled with `sync-ops/LICENSE`
- web: inline tag/field editing during review (note-level), undo last rating with `U` or the header button
- api: `POST /reviews/<id>/undo` restores the pre-rating FSRS snapshot, recomputes streak tags, cards schema v4; review responses now include `review_id`
- api: request IDs on responses/errors, structured job + import logging, richer `/admin/health` and `/ready` (per-DB integrity, scheduler, FSRS, auth, config warnings), opt-in strict config validation
- api: durable import job history (`GET /imports`) and persisted scheduler sessions (survive restarts)
- api: review telemetry (`reveal_ms`, `rate_ms`, `session_pos`, `session_id`, `confidence`); cards schema v2/v3, meta v5, jobs v3 migrations
- api: session queues demote three-correct cards instead of hiding them; tag filters match whole tag names; ordering uses last review time
- web: response-latency/confidence/lifecycle analytics and flagged problem cards
- web: Judo syllabus/rank view, review confidence + session streak + deep-link tag prefill, tag chips, YouTube embeds
- ops: GitHub Actions CI for API/web; GitLab CI is authoritative and covers all sub-projects; backup/restore/compose-smoke scripts
- api: attachments + jobs worker, OpenAPI metadata
- web: Svelte SPA (dashboard/review/decks/import/MFF/scholarship/analytics/export/admin)
- ops: compose + Dockerfiles for api/web
- docs: MIT licenses for OSS candidates, migration/benchmarks guides, ethics notes
- Phase 0-6 complete; Phase 7 in progress
