# 3. Data Pipeline (apkg2fsrs + mffkit)

## 3.1 Overview

Pipeline: Import Anki → normalize to FSRS reviews → ingest into cards.db. Academic data: ReCodEx (sanctioned) + SIS (experimental automation with fallback). Scholarship: deterministic per SZŘ UK + current Dean's measure.

## 3.2 apkg2fsrs (CLI + Library) — OSS

### Format support
Handle all three .apkg generations (MuJing/APKG.md reference):
- Legacy1: `collection.anki2` (v11)
- Legacy2: `collection.anki21` (v11–v18)
- Latest: `collection.anki21b` (v18, Zstd-compressed SQLite) + `meta` + media map/protobuf

### Extraction
- Unzip (.apkg = zip). Detect collection file by name priority: `collection.anki21b` > `collection.anki21` > `collection.anki2`.
- If `collection.anki21b` zstd, decompress to temp SQLite first.
- Read `col`, `notes`, `cards`, `revlog`, `decks`, `models`.

### Revlog mapping (schema >=18 aware)
From genanki schema + MuJing:

| revlog | FSRS Review | Notes |
|---|---|---|
| `id` (ms) | `review_time` | epoch ms |
| `cid` | `card_id` | FK to cards.id |
| `ease` (1-4) | `rating` | Again/Hard/Good/Easy |
| `ivl` (days; neg=ms learning) | `delta_t_days` (derived) | convert negative to sub-day delta (or treat same-day) |
| `lastIvl` | — | optional |
| `factor` (×1000 SM-2) | — | ignored for FSRS |
| `time` (ms) | `duration_ms` | reaction time |
| `type` (0/1/2/3) | `review_state` (New/Review/Relearning/Learning) | normalize |
| `fsrsState` (text, schema>=18) | per-card state | **shortcut** if present |

Sibling key: `nid` (note id) → `sibling_key = "nid:{nid}"`.

### Migration paths
1. **fsrsState present (Anki FSRS, >=23.10)** — extract per-card final (D,S, state, lapses, reps, last review). Prefer this (no history replay). Validate non-empty.
2. **SM-2 only** — call `fsrsx.memory_state_from_sm2(factor/1000 or ease_factor, ivl, lapses)` per card (fsrs-rs approach). Guardrail: skip cards with obviously corrupt values.
3. **Full replay** — build `Vec<Review>` per card ordered by `review_time`, compute states via `fsrsx.review()` (deterministic). Used as fallback/validation.

### CLI

```bash
apkg2fsrs import --input deck.apkg --output ./import.json --validate --report
apkg2fsrs inspect --input deck.apkg
apkg2fsrs export-sql --input deck.apkg --to ./cards_import.db
```

Outputs: migration report (counts, shortcut used %, skipped, checksum), warnings. Exit non-zero on validation failure.

## 3.3 mffkit — MFF UK Integration

Split into sanctioned vs experimental.

### 3.3.1 ReCodEx Client (sanctioned, OSS)

Use documented REST API (recodex.github.io/api, OpenAPI). Auth: UI-generated JWT/API token (preferred) or email+password (non-interactive discouraged). Library: thin wrapper over `recodex-pylib` where useful, or direct httpx with rate-aware backpressure.

**Endpoints (minimal):**
- Auth: login/refresh, external-login (CAS) — not automated; token provided via config.
- Users/groups/instances, exercises, assignments, submissions, results.
- SIS extension endpoints (read-only where relevant).

**Constraints:** read-only where feasible, low frequency (poll every 15–60 min max), respect functional limits (submission counts), no aggressive parallelism. No CAS credential automation.

### 3.3.2 SIS Automation (experimental, time-boxed spike + feature-flagged)

**Goal:** attempt automated extraction (per user request) with hard safety rails. **Not guaranteed to work long-term.**

#### Spike (time-box 1–2 days, see 08)
Approach A (session-based scraping, documented by community):
- GET login page `https://is.cuni.cz/studium/` → extract hidden fields (`accode`, `tstmp`, CSRF-like)
- POST `https://is.cuni.cz/studium/verif.php` with credentials → capture session cookie/redirect (32-hex session id)
- Fetch study data: e.g. `rozvrhng/roz_muj_micro.php?id=<sid>&fak=11320&ical=1` (timetable), or pages under `/studium/` for grades (parse HTML with BeautifulSoup/lxml). Be selective.

Approach B (rozvrhng REST) — requires shared secret `sis.secret` (institution-granted). Treat as unavailable unless explicitly configured; never attempt to guess.

**Safety/caveats (MUST be documented):**
- `/studium/rozvrhng/` disallowed by `is.cuni.cz/robots.txt` (intent). Automated access may violate ToS/usage policy; use only for personal, low-rate access.
- Credential automation against CAS is fragile and can trigger lockout (5 failed → 20 min). Prefer session-based with stored cookie, or manual import.
- HTML structure changes frequently (semester breaks) → schema validation + alerting on parse failures.

**Flags:**
```env
SIS_ENABLED=false
SIS_AUTOMATION=false
SIS_RATE_LIMIT_PER_MIN=1
SIS_USER_AGENT="AcademicOS/0.1 (+personal)"
SIS_FALLBACK_TO_MANUAL=true
```

**Fallback:** if automation fails or disabled → manual import UI (CSV/JSON/XLSX exported from IS UK “Moje studium”/reports). Parser for manual exports takes priority.

#### SIS data model
Normalized tables: `sis_grades(course_code, course_name, semester, control_type, grade_value, credits, recognized, attempt, passed, imported_at)`, `sis_terms`, with provenance (`source: manual|automation`, `checksum`, `parsed_at`).

### 3.3.3 Scholarship Calculator (deterministic)

Implement per SZŘ UK čl. 32 + Opatření děkana č. 17/2026 (effective 1 Oct 2026):

**Weighted average:**
`p = (∑ grade_value * credits) / (∑ credits)` over exams + classified zápočets including failures (failed=4/F), excluding recognized (`uznané`) courses. Plain zápočets excluded.

**Groups + thresholds (2026/27):**
| Group | Qualifying | Higher (avg≤) | Amount (Kč) | Lower (avg≤) | Amount (Kč) |
|---|---|---|---|---|---|
| Ia (1st Bc) | 1st sem | 1.2 | 15 000 | 1.5 | 10 000 |
| Ib (2nd Bc) | 2nd sem year1 | 1.2 | 15 000 | 1.5 | 10 000 |
| II (3rd Bc/1st NMgr) | previous year | 1.1 | 20 000 | 1.3 | 12 000 |
| III (2nd NMgr) | previous year | 1.1 | 20 000 | 1.2 | 12 000 |

Base: standard duration not exceeded, ≥60 credits/year (or ≥30/sem Ia/Ib), excluding recognized, at least one gradeable result, ≥10% floor rule. Make thresholds/versioned (`scholarship_rule_version`, `effective_from`) to handle future changes.

## 3.4 Validation & Data Quality

- Schema validation on import (apkg + SIS)
- Checksum (SHA256) of imported artifacts
- Provenance fields on all external data
- Idempotent upserts, migration report with counts
- Reject obviously corrupt states (clamp, bounds checks)

## 3.5 Package Layout (mffkit/apkg2fsrs)

```
apkg2fsrs/
  crates/parser/ (zip+zstd), lib/, cli/, tests/fixtures/
mffkit/
  recodex/ (httpx, models, auth token), sis/ (experimental, parsers, feature-flagged), calc/ (scholarship), common/
```