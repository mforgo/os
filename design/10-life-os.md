# 10. Life OS — Whole-Life Expansion

**Status:** v4 (2026-11-17) — contract frozen, O1–O7 resolved; Phases A–H shipped.
**Extends:** `01-architecture.md` from one academic domain to a multi-domain personal system.
**Related:** 01, 04, 05, 06, 07, 08, 09.
**Worksheet:** `design/10-module-questions.md` (raw answers preserved in §10.29).

---

## 10.1 Purpose

The system stops being "an app for university" and becomes a single-user personal OS:
study **plus** plan, time, money, body, mind and life. The academic domain is kept and
wired into the rest; it is not rebuilt.

Inherited constraints: single user, multiple devices, self-hosted, Flask + SQLite (WAL)
+ Svelte, Tailscale-only, PIN/TOTP session auth, rclone/ownCloud vault, design-first.

## 10.2 Locked decisions

| ID | Decision | Value |
|---|---|---|
| D1 | Obsidian source of truth | Filesystem vault is canonical for the Journal. LiveSync/CouchDB may not write the same files. |
| D2 | Vault remote path | Create `cesnet:Vault`, initial `--resync`. Local `~/Vault` is canonical. |
| D3 | Journal layout | `Journal/YYYY/YYYY-MM-DD.md` (user) + `Journal/_system/YYYY-MM-DD.md` (app). |
| D4 | Domain order | Plan → Time+Journal → Money → Body → Mind → Life → Integrations. |
| D5 | DB split | `life.db` + `finance.db`. |
| D6 | Naming | Internal `academic-*` stays; new config uses `OS_*`. |
| D7 | Money | Integer minor units + ISO-4217 currency. |
| D8 | Medical | Ships disabled; requires `age` backup recipient. |
| D9 | Calendar ownership | Remote calendars read-only; local calendars app-owned; write path is **one-way push to a dedicated "Personal OS" Google calendar** (no pull-back). |
| D10 | Time tracking | **Both**: derived totals + optional manual start/stop entries. |
| D11 | Flexibility model | Fixed schema + `meta_json` per entity + editable vocabularies. **No EAV / custom-fields UI.** Structural change = code change. |
| D12 | Study integration | Union at read time + delegated actions. No duplication of courses/assignments. |
| D13 | UI | Keep current look. Light theme first, dark mode later. Laptop/tablet/phone. Mixed Czech/English labels. |
| D14 | Definition of Done | Two tiers: **Core** (must ship) and **Full** (may lag). See §10.24. |

### 10.2.1 Requirements decisions (from worksheet)

**Platform**
- Capture: one global inbox **plus** module quick-add (C2=c).
- Today: fixed curated layout first, configurable widgets later (C3=a→b).
- Notifications: in-app + email now; ntfy/Telegram later behind adapters (C4).
- Search: metadata/titles only (C5=a); journal body not indexed (privacy + simplicity).
- Configurable without code: statuses/kinds, categories/tags, measurement kinds,
  nav order, widget set, recurrence presets, CSV mappings (C6=all) — via vocabularies
  and config, **not** custom fields (D11).
- Anti-requirement: **friction must stay below perceived gain** (C7). Enforced as a
  budget in every phase (§10.3a).
- Experimental per-module flags: yes (F3=a).

**Plan**
- All commitment kinds: tasks, habits, deadlines, chores, renewals (P1).
- Areas → Goals → Projects → Tasks; every link optional except Area (P1/P2).
  A task without a project still carries an Area — the Area *is* the "why" (O2).
- Priority = **importance and urgency as 1–4 scales**, quadrant derived (P3).
- Due date + scheduled slot + estimate (P4=c).
- Full RRULE (P5), shared with Google Calendar.
- Habits: binary **and** quantity, streaks, skip reasons, multiple per day (P6=c).
- Views: list, board, calendar (P7=d).
- Subtasks **and** dependencies (P8=c).
- States: inbox/todo/doing/waiting/done/cancelled (P9=a).

**Time**
- Read Google via secret ICS first (T1=a); ownCloud CalDAV spike later.
- Local events are app-owned and may be pushed one-way to Google (T2/T4).
- Views: agenda, month, week grid, day timeline (T3=all).
- Manual start/stop timer **and** derived totals (T5=b+a).
- All event fields: title/time/location, description, attendees, conference link,
  reminders, color, attachments (T6=all).
- Daily plan: auto-suggestion + manual edit (T7=a+b). Week starts Monday; Europe/Prague.

**Money**
- Accounts: George (checking), cash, Portu (investment), optional savings (M1).
- CZK primary, EUR allowed, no FX conversion engine (M2=b-lite).
- Automation-first: George **email notification parsing**, then PSD2 aggregator;
  CSV is fallback, not the main path (M3).
- Monthly per-category budgets (M4=a).
- Simple net worth from balance snapshots (M5=b).
- Fixed starter categories, editable (M6=a).
- Recurring list + pre-charge alerts + cashflow forecast (M7=a+b).
- Optional receipt/PDF attach (M8=a).
- No shared expenses (M9=a).
- Insights view: direction of finances, trends, focus suggestions (M10, rule-based).

**Body**
- Metrics: sleep, mood, energy, weight, steps, resting HR, HRV, blood pressure,
  plus extensible kinds (B1).
- Device: **Fitbit Air** → steps, heart rate / resting HR, HRV and sleep. Weight and BP stay manual.
- Nutrition: kcal + macros (B3=b).
- Workouts: log, RPE, plan/periodization, PRs (B4=all).
- Goals: weight, strength, judo, consistency (B5=all).
- Medical: off for now (B6=a). Encryption prerequisite stands.
- Capture priority: device → form → journal (B7).

**Mind**
- Journal daily; frontmatter: mood, energy, sleep, weight, wins, gratitude, highlight (N1/N2).
- Daily + weekly review (N3=a).
- Reading: books, papers, courses, podcasts (N4).
- Learning: English, German, Czech, certs, math competitions, quantum computing (N5).
- Skills: cooking, learning-how-to-learn, self/other care (N6) — expressed as habits/goals,
  not skill-tree nodes.
- No ideas/links inbox; Obsidian owns it (N7=a).
- Weekly review asks: what was done + satisfaction (N8).

**Life**
- Contacts: birthdays, last-contact cadence, gifts/notes, interaction log (L1=d).
- Documents: IDs, insurance, contracts, warranties with expiry reminders + optional files (L2).
- Inventory: everything valuable (L3=b).
- Home: chores, bills, maintenance (L4=all). Car included as an inventory/maintenance target (L5).
- Life admin: high priority, many recurring deadlines (L6).

**Study**
- Deep integration: courses ≈ projects, assignments ≈ tasks, via union (S1=c, D12).
- Timetable via ICS into calendar (S2=a).
- Exams: deadlines only for now (S3=a).
- Keep and later upgrade grades/scholarship/skills views (S4).

**Integrations**
- Order: calendar → SIS → ownCloud → Gmail → Strava → Fitbit.
- Google Calendar: default one-way push + read-only pull (see Open Question O1).
- Gmail extraction: bank notices, receipts, deadlines/confirmations.
- University: Moodle, SIS, OWL, professor websites — scraping behind flags with clear
  breakage risk; ICS/PDF/CSV preferred.
- Privacy: keep as little as possible on the server and in the cloud; accept the rest.

## 10.3 Principles

1. **One domain at a time.** A phase is usable end-to-end before the next begins.
2. **Local-first.** Records work without network; integrations enrich.
3. **Manual import is first-class.** Every integration has a documented manual path.
4. **Single writer per entity/file.** Remote calendars/banks/devices own their data;
   local modules own theirs; Obsidian owns journal files.
5. **Union over duplication.** Study and calendar data are read from their owners, never copied.
6. **Template, not bespoke.** Every domain implements the same contract (§10.24).
7. **Module switches.** Every module can be hidden without deleting data.
8. **Today is the product.** Anything not reachable from Today or the weekly review is suspect.

### 10.3.1 Friction budget (C7)

- Capture: ≤ 2 taps / ≤ 10 s from any screen.
- Today: server response < 300 ms; first paint < 1 s on the tablet.
- No required field besides a title.
- Manual metric entry: one form, remembered last values.
- A feature that adds > 1 tap to a daily flow must ship behind a toggle.
- Every phase includes one "remove friction" item; if none exists, the phase is not done.

**Per-phase friction item (retrospective record, §10.24 DoD):**

| Phase | Item removed |
|---|---|
| A | Global quick capture: one required field (title), ≤ 10 s from any screen; curated Today needs no configuration. |
| B | Remote calendars read-only + local one-way push — no double entry; one active manual timer. |
| C | Integer minor units + CSV / George `.eml` import — transactions are not typed by hand. |
| D | Device → form → journal capture priority; one measurement form with remembered last values. |
| E | Obsidian stays canonical for the journal (no second write); learning tracks reference decks softly — no `cards.db` schema change. |
| F | 14-day derived windows for birthdays / expiries / maintenance — no manual scanning; `next_due_on` advances itself. |
| G | Kill switch + documented manual fallback per source; a failed source degrades Today instead of breaking it. |
| H | Indexed deadline window (no full scan) + read-only weekly aggregation — no manual cross-domain review. |

## 10.4 Module map

| Module | Domains | Owns |
|---|---|---|
| **Plan** | tasks, projects, goals, areas, habits, deadlines, chores, renewals | commitments |
| **Time** | calendars, agenda, free slots, time entries | events, timers |
| **Money** | accounts, balances, transactions, categories, budgets, subscriptions, insights | finance records |
| **Body** | sleep, weight, steps, HR, HRV, BP, workouts, nutrition, mood, medical | measurements |
| **Mind** | journal index, reading/media, learning tracks | journals, reading |
| **Life** | contacts, documents, inventory, maintenance | people, stuff |
| **Study** | existing academic domain (unchanged, integrated) | cards, grades, skills |
| **System** | modules, vocabularies, sources, search, notifications, exports, jobs | platform |

## 10.5 Cross-cutting conventions

- **IDs:** `id INTEGER PRIMARY KEY`; sync identity via partial unique `(source, external_id)`.
- **Timestamps:** ISO-8601 UTC text; IANA `tz` where local semantics matter; all-day as dates.
- **Provenance:** `source`, `external_id`, `checksum`, `fetched_at`, `deleted_at`.
- **Soft delete:** `deleted_at`; nightly purge > 90 days.
- **Recurrence:** RFC 5545 `RRULE` + `dateutil`; imported calendar events materialized
  for a rolling 12-month window.
- **Money:** integer minor units; no stored balances except explicit snapshots.
- **Enums:** stable sets get `CHECK`; extensible sets live in `vocabularies`.
- **Extensibility:** every entity table has `meta_json TEXT NOT NULL DEFAULT '{}'`.
  Fields are promoted to columns when they earn it (D11).
- **Pagination:** `limit` (default 50, max 200) + opaque `cursor`.

## 10.6 Database topology

```
cards.db    unchanged   FSRS, Anki notes/cards/reviews
grades.db   unchanged   courses, ReCodEx, SIS, OWL, skill tree
jobs.db     unchanged   APScheduler jobs, runs, logs
meta.db     extended    modules, vocabularies, sources, notifications, search, manifests
life.db     new         plan, time, body, mind, life
finance.db  new         accounts, balances, transactions, budgets
```

Cross-DB references are soft. Study data is never copied into `life.db`.

---

## 10.7 `life.db` — Plan

```
areas(id PK, name, slug UNIQUE, kind, color, position,
      meta_json, archived_at, created_at, updated_at)
  kind: study|money|body|mind|life|work|other

goals(id PK, area_id FK, title, description, horizon, target_date,
      status, progress_mode, progress_current, progress_target,
      meta_json, created_at, updated_at, archived_at)

projects(id PK, area_id FK, goal_id FK NULL, title, description, status,
         start_date, target_date, meta_json,
         created_at, updated_at, archived_at)
  status: idea|active|paused|done|dropped

commitments(id PK, kind, title, notes,
            area_id FK NULL, goal_id FK NULL, project_id FK NULL,
            status, importance INTEGER, urgency INTEGER,
            due_at, due_date, scheduled_date, scheduled_time, estimate_minutes,
            recurrence_rrule, recurrence_tz, recurrence_until,
            habit_target_count, habit_unit,
            parent_id FK NULL, completed_at, meta_json,
            source, external_id, checksum, fetched_at, deleted_at,
            created_at, updated_at)
  kind:     task|habit|deadline|chore|renewal|errand
  status:   inbox|todo|doing|waiting|done|cancelled
  importance: 1..4   urgency: 1..4
  priority_score = importance * urgency (derived, not stored)

commitment_dependencies(id PK, commitment_id FK, depends_on_id FK, kind,
                        created_at, UNIQUE(commitment_id, depends_on_id))
  kind: blocks|related

commitment_logs(id PK, commitment_id FK, occurrence_date, status,
                quantity NUMERIC NULL, note, created_at)
  status: done|skipped|partial
  UNIQUE(commitment_id, occurrence_date)

tags(id PK, name UNIQUE, color)
commitment_tags(commitment_id FK, tag_id FK, PRIMARY KEY(commitment_id, tag_id))
```

Rules:

- `area_id` is required and is the task's meaning (O2); there is no separate `why` field.
  `goal_id`/`project_id` are optional.
- A task inherits its goal from its project unless set explicitly.
- `status='inbox'` is the capture state; triage assigns kind/area/dates.
- One-off completion sets `status='done'` + `completed_at`.
- Recurring items are not materialized; occurrences are computed from `RRULE` and
  `commitment_logs` records completions/exceptions.
- Habit adherence = completed / expected occurrences; `quantity` supports counted habits.
- **Study items are not rows here.** `/plan` unions commitments with course assignments
  and deadlines read from `grades.db`; actions are delegated to the study service (D12).

Indexes: `(status, due_date)`, `(area_id, status)`, `(project_id, status)`,
`(importance, urgency)`, `(kind, status)`.

## 10.8 `life.db` — Time

```
calendars(id PK, name, kind, source, external_id, color, writeable, enabled,
          sync_cursor, last_sync_at, push_target, created_at, updated_at)
  kind:   personal|study|work|birthdays|holidays|other
  source: local|google|owncloud|ics

events(id PK, calendar_id FK, series_id TEXT NULL, uid TEXT,
       title, description, location,
       start_at, end_at, all_day, start_date, end_date, tz,
       attendees_json, conference_url, reminders_json, attachments_json,
       status, meta_json, source, external_id, checksum, fetched_at, deleted_at,
       created_at, updated_at)
  status: confirmed|tentative|cancelled
  UNIQUE(calendar_id, uid)

time_entries(id PK, commitment_id FK NULL, project_id FK NULL, title,
             started_at, ended_at, duration_min, note, meta_json,
             source, external_id, created_at, updated_at, deleted_at)
  source: manual|derived
```

Rules:

- Imported calendars materialize `now-30d .. now+365d`; each sync replaces the window.
- Local calendars are app-owned. `push_target` (optional) mirrors local events one-way
  to a dedicated Google calendar; remote calendars stay read-only (D9).
- `time_entries` is the manual timer (`source='manual'`). Derived totals are computed
  from events (duration), completed commitments (estimate fallback) and study reviews;
  they are not stored as rows.
- Free slots computed from events + working hours config.

## 10.9 `finance.db` — Money

```
accounts(id PK, name, kind, institution, currency, iban_last4,
         opening_balance_minor, source, external_id, meta_json,
         archived_at, created_at, updated_at)
  kind: checking|savings|cash|credit|investment|other

account_balances(id PK, account_id FK, as_of_date, balance_minor, currency,
                 note, source, external_id, created_at, deleted_at)
  UNIQUE(account_id, as_of_date) WHERE external_id IS NULL

categories(id PK, name, parent_id FK NULL, kind, color, archived_at)
  kind: expense|income|transfer

transactions(id PK, account_id FK, posted_at, amount_minor, currency,
             description, counterparty, category_id FK NULL,
             transfer_group_id TEXT NULL, dedupe_hash, meta_json,
             source, external_id, checksum, imported_at,
             created_at, updated_at, deleted_at)
  UNIQUE(account_id, dedupe_hash)
  UNIQUE(account_id, external_id) WHERE external_id IS NOT NULL

import_profiles(id PK, account_id FK, name, delimiter, encoding, date_format,
                decimal_sep, invert_amount, skip_rows, column_map_json,
                enabled, created_at, updated_at)

import_batches(id PK, account_id FK, profile_id FK, filename, file_hash,
               row_count, inserted, skipped_duplicate, skipped_invalid,
               error_json, created_at)

transaction_rules(id PK, priority, match_field, match_op, match_value,
                  set_category_id FK, set_tags_json, enabled, created_at, updated_at)

budgets(id PK, category_id FK, period, amount_minor, currency,
        start_date, end_date, rollover, created_at, updated_at)

recurring_series(id PK, account_id FK, merchant_key, cadence,
                 amount_minor_avg, next_expected_at, last_seen_at,
                 category_id FK, status, confidence, created_at, updated_at)
```

Rules:

- `dedupe_hash = sha256(account_id | posted_at | amount_minor | normalized_description)`.
- Transaction accounts: balance = opening + sum(transactions).
- Investment accounts (Portu): no transaction import; `account_balances` snapshots
  (manual or statement). Net worth = latest snapshot per non-transaction account +
  computed balances.
- Categorization: manual → rules by priority → uncategorized.
- Subscriptions = `recurring_series` promoted after 3 consistent occurrences.
- Ingestion order: email notice parser → PSD2 adapter → CSV upload. All paths write
  through the same transaction/dedupe pipeline.
- Insights are **computed** (no table): month-over-month category drift, budget burn
  rate, projected month-end, recurring burden, top movers.

## 10.10 `life.db` — Body

```
measurements(id PK, kind, value_num, value_text, unit,
             recorded_at, recorded_date, note, meta_json,
             source, external_id, created_at, deleted_at)

workouts(id PK, kind, title, started_at, ended_at, duration_min,
         distance_m, avg_hr, max_hr, calories, rpe, training_load,
         plan_ref, pr_json, notes, meta_json,
         source, external_id, checksum, created_at, updated_at, deleted_at)
  kind: judo|run|bike|swim|strength|walk|other

nutrition_entries(id PK, eaten_at, meal, description, quantity_g,
                  kcal, protein_g, carbs_g, fat_g, food_ref, meta_json,
                  source, external_id, created_at, deleted_at)

food_cache(id PK, ref UNIQUE, name, brand, kcal_100g, protein_100g,
           carbs_100g, fat_100g, fetched_at)

medical_records(id PK, kind, title, provider, occurred_on, notes,
                document_path, created_at, deleted_at)
```

Rules:

- Measurement kinds are vocab-driven (`measurement_kind`) so "others" can be added
  without a migration.
- Capture priority: device → form → journal. Journal frontmatter is still parsed and
  upserts `(kind, recorded_date, source='journal')`.
- Fitbit Air supplies steps, HR/resting HR, HRV and sleep via the Fitbit Web API.
  Weight and blood pressure stay manual.
- Workouts support RPE, training load, a free-form plan reference, and PR records.
- Open Food Facts on demand with a proper `User-Agent`; cached.
- Medical: disabled; documents under `data/medical/` (700), encrypted backups only.

## 10.11 `life.db` — Mind

```
journal_index(id PK, path UNIQUE, entry_date UNIQUE, title,
              content_hash, word_count, frontmatter_json, mtime_ns,
              indexed_at, deleted_at)

reading_items(id PK, kind, title, creator, status, started_on, finished_on,
              rating, notes, quotes, progress_pct, external_ref, meta_json,
              source, created_at, updated_at, deleted_at)
  kind: book|paper|course|podcast|other

learning_tracks(id PK, name, domain, deck_id INTEGER NULL, area_id FK NULL,
                status, notes, target_date, meta_json,
                created_at, updated_at, deleted_at)
  domain: language|cert|math|quantum|other
```

Rules:

- `journal_index` stores metadata only; the markdown file is the content.
- `deck_id` is a soft reference into `cards.db`; learning reuses FSRS unchanged.
- Soft skills (cooking, learning-how-to-learn, self/other care) are modeled as
  areas + habits/goals, not as skill-tree nodes.

## 10.12 `life.db` — Life

```
contacts(id PK, name, relation, birthday, phone, email, notes, gift_ideas,
         last_contact_on, contact_cadence_days,
         source, external_id, meta_json, created_at, updated_at, deleted_at)

contact_interactions(id PK, contact_id FK, occurred_on, kind, note, created_at)
  kind: call|meet|message|other

documents(id PK, kind, title, issuer, issued_on, expires_on, reference,
          file_path, notes, meta_json, created_at, updated_at, deleted_at)
  kind: id|passport|insurance|contract|warranty|other

inventory_items(id PK, name, category, location, serial, purchased_on,
                price_minor, currency, warranty_until, document_id FK NULL,
                notes, meta_json, created_at, updated_at, deleted_at)

maintenance_rules(id PK, target_type, target_id, title, interval_days,
                  last_done_on, next_due_on, notes, enabled, meta_json,
                  created_at, updated_at)
  target_type: inventory|vehicle|home|account|other
```

Rules: `next_due_on` recomputed when `last_done_on` changes. Birthdays, document
expiries and maintenance due appear in Today at 14 days.

## 10.13 `meta.db` additions

```
modules(name PK, enabled, experimental, position, config_json, updated_at)
  seed: plan, time, money, body, mind, life, study; medical(disabled)

vocabularies(id PK, namespace, value, label, position, active, meta_json)
  namespaces: commitment_kind|commitment_status|measurement_kind|reading_kind|
              account_kind|contact_relation|document_kind|workout_kind

sources(id PK, kind, name UNIQUE, enabled, config_json, secret_ref,
        status, last_sync_at, last_error, created_at, updated_at)

notifications(id PK, kind, title, body, entity_type, entity_id,
              scheduled_for, sent_at, read_at, channel, status, created_at)
  channel: inapp|email|ntfy|telegram
  status:  pending|sent|failed|read

search_docs(id PK, entity_type, entity_id, title, body, updated_at,
            UNIQUE(entity_type, entity_id))

search_fts USING fts5(title, body, content='search_docs', content_rowid='id',
                      tokenize='unicode61 remove_diacritics 2')
```

Search is metadata-only (titles + short summaries), rebuilt incrementally, served
from `meta.db`.

## 10.14 API surface

All under `/api/v1`; existing academic endpoints untouched. Lists support
`limit`/`cursor`; writes validate with pydantic.

**Plan** — `app/api/plan.py`

```
GET|POST /plan/areas        PATCH|DELETE /plan/areas/:id
GET|POST /plan/goals        PATCH|DELETE /plan/goals/:id
GET|POST /plan/projects     PATCH|DELETE /plan/projects/:id
GET|POST /plan/commitments  PATCH|DELETE /plan/commitments/:id
POST     /plan/commitments/:id/complete | /reopen | /log | /reschedule
GET|POST /plan/commitments/:id/dependencies
GET      /plan/inbox        POST /plan/inbox/:id/triage
GET|POST /plan/tags
GET      /plan/habits/adherence?from=&to=
GET      /plan/views/today|board|calendar?from=&to=
GET      /plan/study-items          (union from grades.db)
POST     /plan/study-items/:id/complete   (delegates to study service)
```

**Time** — `app/api/time.py`

```
GET|POST /time/calendars    PATCH|DELETE /time/calendars/:id
GET      /time/events?from=&to=&calendar=&q=
POST|PATCH|DELETE /time/events    (local calendars only)
POST     /time/calendars/:id/sync
GET      /time/agenda?date=&days=
GET      /time/free-slots?from=&to=&minutes=
GET|POST /time/entries      PATCH|DELETE /time/entries/:id
POST     /time/entries/:id/stop
GET      /time/summary?from=&to=&group_by=day|project|area
```

**Money** — `app/api/money.py`

```
GET|POST /money/accounts    PATCH|DELETE /money/accounts/:id
GET|POST /money/balances    PATCH|DELETE /money/balances/:id
GET|POST /money/categories  PATCH|DELETE /money/categories/:id
GET|POST /money/transactions PATCH|DELETE /money/transactions/:id
POST     /money/imports     GET /money/imports/:id
GET|POST /money/import-profiles
GET|POST|PATCH /money/rules
GET|PUT  /money/budgets
GET      /money/overview?month=
GET      /money/net-worth
GET      /money/recurring
GET      /money/insights
GET      /money/uncategorized
```

**Body** — `app/api/body.py`

```
GET|POST /body/measurements?kind=&from=&to=
POST     /body/measurements/bulk
GET      /body/summary?period=
GET|POST /body/workouts     PATCH|DELETE /body/workouts/:id
GET|POST /body/nutrition    PATCH|DELETE /body/nutrition/:id
GET      /body/foods/search?q=
GET|POST /body/medical      (404 unless enabled)
```

**Mind** — `app/api/mind.py`

```
GET      /mind/journal?from=&to=
GET      /mind/journal/:date
POST     /mind/journal/reindex
GET|POST /mind/reading      PATCH|DELETE /mind/reading/:id
GET|POST /mind/learning     PATCH|DELETE /mind/learning/:id
```

**Life** — `app/api/life.py`

```
GET|POST /life/contacts     PATCH|DELETE /life/contacts/:id
GET|POST /life/contacts/:id/interactions
GET      /life/birthdays?days=
GET|POST /life/documents    PATCH|DELETE /life/documents/:id
GET      /life/documents/expiring?days=
GET|POST /life/inventory    PATCH|DELETE /life/inventory/:id
GET|POST /life/maintenance  PATCH|DELETE /life/maintenance/:id
GET      /life/maintenance/due?days=
```

**System** — `app/api/system.py`, `app/api/today.py`

```
GET      /today?date=
GET      /review/weekly?week=
GET      /system/modules    PATCH /system/modules/:name
GET      /system/vocabularies   PATCH /system/vocabularies/:id
GET      /system/sources    POST /system/sources/:id/sync
GET      /system/notifications  POST /system/notifications/:id/read
GET      /system/search?q=
GET      /system/vault/status
```

## 10.15 Today and weekly review

`GET /today` returns: `date`, `overdue[]`, `today[]`, `habits[]`, `events[]`,
`deadlines[]` (14 days), `body{}`, `money{}`, `study{}`, `inbox_count`,
`journal{}`, `notifications[]`. Study entries are unioned from `grades.db`.

`GET /review/weekly` returns: goals + progress, habit adherence, spend vs budget by
category, net-worth delta, sleep/mood averages, workouts, study reviews/retention,
upcoming admin deadlines (30 days), journal days written, stale projects (21 days),
and **"what got done" + satisfaction** (the two things you asked for).

All modules are failure-isolated: a broken source returns `{"error": ...}` for its key.

## 10.16 Journal ↔ Obsidian

```
~/Vault/Journal/2026/2026-11-17.md        user-owned
~/Vault/Journal/_system/2026-11-17.md     app-owned (embed: ![[_system/2026-11-17]])
```

Frontmatter: `date`, `mood` (1–5), `energy` (1–5), `sleep_hours`, `weight_kg`,
`wins`, `gratitude`, `highlight`, `tags`.

Rules:

- Missing/invalid frontmatter never blocks indexing; warning in the job log.
- Numeric fields upsert `measurements` with `source='journal'` (idempotent per day).
- `- [ ]` lines mirrored read-only; never rewritten by the app.
- `wins`/`gratitude`/`highlight` feed the weekly review.
- App writes only under `OS_JOURNAL_WRITE_DIR`; path guard rejects anything else.
- Indexer uses `(mtime_ns, content_hash)`; mid-write files retried once then skipped.
- Deletions produce tombstones.

## 10.17 Frontend

```
#/                    → /today
#/today
#/plan  #/plan/goals  #/plan/habits  #/plan/projects  #/plan/board
#/calendar  #/calendar/week  #/calendar/day
#/money  #/money/transactions  #/money/budgets  #/money/subscriptions  #/money/insights
#/body  #/body/workouts  #/body/nutrition  #/body/medical
#/time  (timer + summary)
#/mind  #/mind/reading  #/mind/learning
#/life  #/life/contacts  #/life/documents  #/life/inventory  #/life/maintenance
#/study  #/review  #/decks  #/cards  #/skills  #/analytics  #/mff
#/import  #/export  #/admin  #/settings
```

Nav groups: Today · Plan · Time · Money · Body · Mind · Life · Study · System.
Look and density stay as today. Light theme first; dark mode later behind a toggle.
Mixed Czech/English labels (Czech domain terms where natural).
PWA manifest + shell cache; no offline mutations in v1.
Global quick-add (`/` shortcut) writes to `status='inbox'`; module quick-add where useful.

## 10.18 Jobs

| Job | Schedule | Purpose |
|---|---|---|
| `journal_index` | 15 min + on demand | index changed markdown |
| `journal_summary` | daily 23:30 | write `_system` summary |
| `calendar_sync` | 15 min per source | refresh materialized events |
| `calendar_push` | 15 min | one-way push local → dedicated Google calendar |
| `study_union_cache` | on demand | no-op; study union is read-time (kept for future) |
| `finance_watch` | 5 min | import CSVs dropped in a folder |
| `finance_email` | 15 min | parse George notices from Gmail/IMAP |
| `finance_recurring` | daily 04:00 | promote recurring series |
| `money_insights` | daily 04:15 | compute/cache insight snapshot (optional) |
| `notifications_dispatch` | 1 min | deliver pending in-app/email notifications |
| `weekly_review` | Sun 18:00 | generate digest + notification |
| `reminders` | hourly | overdue/due-soon/document expiry |
| `source_health` | hourly | update `sources.status` |
| `purge_tombstones` | daily 04:30 | purge > 90 days |

All use the existing `run_key` idempotency and `job_runs`/`job_logs`.
Channels: in-app + email (`OS_SMTP_*`, `OS_NOTIFY_EMAIL`), ntfy/Telegram later.

## 10.19 Integrations

Adapter contract (one module per source under `app/integrations/`):

```python
class SourceAdapter(Protocol):
    kind: str
    def pull(self, cursor: dict | None) -> PullResult: ...
    def health(self) -> SourceHealth: ...
    def push(self, records: list[Record]) -> PushResult: ...  # optional, one-way only
```

| Source | Owner | Direction | Fallback |
|---|---|---|---|
| Google Calendar (ICS) | Google | pull | exported `.ics` |
| Google Calendar (API) | Google | pull; one-way push to "Personal OS" calendar | ICS |
| Gmail (IMAP) | Google | pull, narrow queries | forwarded mail / CSV |
| George (email notices) | Bank | pull | statement CSV |
| George (CSV) | Bank | pull | manual upload |
| PSD2 aggregator | Bank | pull | CSV |
| Fitbit (Air) | Fitbit | pull (steps, HR, HRV, sleep) | manual entry / Takeout export |
| Strava | Strava | pull (runs/rides) | manual workout |
| Moodle | University | pull (deadlines, if token) | manual |
| SIS / OWL | University | existing paths | manual import |
| Professor websites | University | per-course scraper behind a flag | manual/PDF |
| ownCloud CalDAV | ownCloud | spike | ICS |

Rules: no credential sharing, no scraping behind 2FA, no writing into a source that
owns the entity, `reauth_required` surfaced in `/admin`.

## 10.20 Storage, backup, export

- Backups: `DB_NAMES` extends to six; all DB backups encrypted with `age` before leaving.
- Export scopes: `plan`, `time`, `money`, `body`, `mind`, `life`, `medical` (encrypted
  only), plus existing and `vault:journal`.
- Vault writes: only `~/Vault/AcademicOS/` and `~/Vault/Journal/_system/`.
- Permissions: `finance.db` and `data/medical/` at 600/700.
- Raw import files hashed then discarded.

## 10.21 Security and privacy

- Auth unchanged: Tailscale + session + optional PIN/TOTP.
- Optional re-auth within 15 min for `money`/`medical` (flag, off by default).
- No secrets in git; LiveSync credentials moved to `secrets/obsidian-sync.env` (600) in Phase A. The CouchDB container still receives them via environment variables — recreate the container from a secret file before exposing it beyond localhost/Tailscale.
- Email parsing uses IMAP read-only; no full-mailbox storage.
- Logs never contain amounts, IBANs, medical values or journal content.
- Privacy posture: keep as little as possible on the server/cloud; integrations read-only.

## 10.22 Non-goals

Multi-user/shared expenses, public hosting, native apps, offline mutations, full email
client, RSS/chat/bookmarks, trading/portfolio performance analytics, tax filing, medical
interpretation, automated bank credential scraping, AI agents, per-domain microservices,
EAV/custom-fields engine.

## 10.23 Phases and acceptance criteria

~16 weeks part-time. Every phase includes a friction-budget item.

### Phase A — Foundation + Plan (3 w)

Build: `life.db`/`finance.db`; `modules`, `vocabularies`, `sources`, `notifications`,
`search_*`; Plan schema + API + UI (inbox, list, board, calendar, dependencies,
importance/urgency); Today v1; module toggles; global search; `age` backups; exports.

Acceptance:
- Capture a task from the phone in ≤ 10 s; triage it; complete it; see it in Today.
- Standalone task with only an Area and no project is allowed; the Area is its meaning.
- Eisenhower quadrant derived from importance/urgency scales; sorting matches product.
- Habit with quantity + streak; one skip reason recorded; adherence correct.
- Dependency cycle is rejected with 400.
- Study deadlines appear in Today without being copied; completing one from Plan
  updates the study domain (single authority).
- Search finds `zkouška` from `zkouska`; journal body is not searched.
- Encrypted restore works; archive fails without the age identity.
- Disabling `plan` hides nav and 404s its endpoints; data remains.
- In-app notification is created for a due task and delivered to email.

### Phase B — Time + Journal (3 w)

Build: calendars/events, ICS import, all views, local events + one-way push, timer +
derived summary, journal indexer, `_system` summary, weekly review v1, vault status.

Acceptance:
- Agenda matches ICS within one sync cycle for 7 days.
- Local event pushed to the dedicated Google calendar exactly once (idempotent).
- Timer start/stop yields correct `time_entries`; summary reconciles with derived totals.
- Journal mood/sleep/weight reach Body the same day; wins/gratitude reach the review.
- Only `_system/` files are written; user files unchanged.
- Weekly review survives a broken source (partial payload, not 500) and includes
  "what got done" + satisfaction.

### Phase C — Money (3 w)

Build: accounts (checking/cash/investment), balance snapshots, transactions, categories,
rules, budgets, CSV + George email parsing, recurring, net worth, insights.

Acceptance:
- Re-importing the same statement yields 0 duplicates.
- Budget vs actual within 1 CZK of a manual check for one month.
- Net worth uses the latest snapshot for Portu and computed balances elsewhere.
- Email parser creates the same rows as CSV for the same transactions.
- Recurring list has no false positives after tuning; pre-charge alert fires.
- Insights (burn rate, projected month-end, category drift) match manual calculation.

### Phase D — Body (3 w)

Build: measurements (vocab-driven kinds), workouts (RPE/load/plan/PRs), nutrition +
macros, OFF lookup, trends, medical (disabled).

Acceptance:
- 14 days of sleep/mood + 3 workouts produce correct 7/30-day averages.
- All requested metrics can be entered with one form and remembered defaults.
- Barcode lookup caches; second lookup is offline.
- Training load and PR records render correctly.
- Medical 404s while off; enabling without an age recipient fails config load.

### Phase E — Mind (2 w)

Build: reading items (books/papers/courses/podcasts), learning tracks linked to decks,
journal views.

Acceptance: reading lifecycle + progress works; a language track appears under Learning
using the existing deck; no schema change to `cards.db`.

### Phase F — Life (1.5 w)

Build: contacts + interactions + cadence + gifts, documents + expiries, inventory,
maintenance (home/vehicle).

Acceptance: birthday and document expiry appear 14 days ahead; interaction updates
`last_contact_on`; vehicle maintenance advances `next_due_on`.

### Phase G — Integrations (ongoing)

Order: Google Calendar ICS → API/push → Gmail → George email → Fitbit → Strava →
Moodle/SIS/professor sites → ownCloud CalDAV spike.

Acceptance per integration: `sources` row; manual sync; failure marks `error` and
degrades Today gracefully; kill switch; manual fallback documented.

### Phase H — Hardening (1 w)

Indexes/query plans, restore drill, host performance, docs, module pruning.

## 10.24 Definition of Done

**Core (must ship):** schema + migration · CRUD API · one UI view · Today or review
integration · export scope · backup coverage · API tests · one page of docs ·
manual-entry path · declared review cadence.

**Full (may lag):** web tests, board/calendar variants, bulk actions, insights,
integrations, dark mode, widget layout.

**Declared review cadence:** Plan — daily capture + Sunday weekly review; Time —
daily agenda + weekly block audit; Money — monthly budget check + quarterly net
worth; Body — weekly trend glance + monthly load check; Mind — weekly journal
review + monthly reading queue; Life — weekly contacts/document scan + quarterly
inventory; System — monthly backup/export drill. No domain demands daily upkeep
beyond what it captures automatically.

## 10.25 Testing

- pytest per module: happy path, validation, auth, module-disabled 404, pagination.
- Migrations: idempotent on empty and existing DBs; v1→v2 fixture.
- Importers: golden files, duplicate re-import, malformed rows.
- Journal: invalid frontmatter, mid-write, CRLF, unicode, missing file.
- Study union: completion from Plan updates grades.db exactly once.
- Web: Vitest for parsing/formatting/state; Playwright smoke for capture → complete → search.
- Ops: encrypted restore drill; bisync filter tests unchanged.

## 10.26 Risks

| Risk | Mitigation |
|---|---|
| Module sprawl | 8 nav groups, module switches, one-domain gate, prune rule |
| Two-way calendar conflicts | one-way push to a dedicated calendar; remote stays read-only |
| LiveSync vs bisync dual write | D1; vault-status overlap detection |
| Email parsing fragility | adapter + fixtures + manual fallback + kill switch |
| Fitbit/Google API deprecation | pull adapters isolated; manual entry always works |
| Professor-site scraping | per-course flag, breakage is expected, manual fallback |
| Unencrypted disk | age backups; medical disabled; optional SQLCipher later |
| Friction > gain | friction budget + per-phase friction item + abandon criteria |
| Over-generalized commitments | kinds are variants; split the table if one diverges |
| Study duplication | union + delegated actions (D12), no projection table |

## 10.27 Open questions — defaults chosen, veto if wrong

- **O1. Google Calendar — resolved:** read-only pull + one-way push to a dedicated
  "Personal OS" calendar. Two-way sync is deliberately out of scope (merge conflicts).
- **O2. Standalone task meaning — resolved:** the Area is the meaning; no `why` field.
- **O3. Priority scales — resolved:** importance 1–4 × urgency 1–4, quadrant derived.
- **O4. Timer — resolved:** simple start/stop with pause, one active timer at a time.
- **O5. Study completion — resolved:** completing a study item from Plan writes to
  `grades.db` through the study service; Plan does not own a copy.
- **O6. Email notifications — resolved:** Gmail SMTP with App Password on
  `forgomichal@gmail.com` (port 587 + STARTTLS); live dispatch verified.
- **O7. Fitbit — resolved:** device is Fitbit Air, providing steps, HR and HRV (plus
  sleep). Weight/BP remain manual. Path: Fitbit Web API, manual fallback.
- **O8. "Other" measurements:** add via vocabulary when they come up; no schema change.

## 10.28 Status log

- 2026-11-17: v1 design authored (6 modules, 30 tables, 9 jobs).
- 2026-11-17: v2 — worksheet answers folded in; added `time_entries`,
  `account_balances`, `commitment_dependencies`, `contact_interactions`,
  `learning_tracks`, `documents`, `notifications`, `vocabularies`; importance/urgency
  priority; study union; email-first finance; one-way calendar push; Core/Full DoD.
  O2 and O7 resolved (Area is the why; Fitbit Air supplies steps/HR/HRV). Awaiting O1, O3–O6.
- 2026-11-17: Phase A shipped — foundation + Plan/Today; O6 resolved with Gmail
  App Password on the `forgomichal@gmail.com` account (email dispatch verified live).
- 2026-11-17: Phase B shipped — Time (calendars, ICS sync, events, timer, derived
  summaries, one-way push outbox) and Journal (Obsidian indexer, `_system` summary,
  Today/weekly-review integration). Calendar push sink is currently the exactly-once
  outbox; the Google Calendar API adapter remains a Phase G integration task.
- 2026-11-17: Phase C shipped — Money (integer minor units, accounts, transactions,
  dedupe hash, rules, budgets, net worth, insights), Czech CSV + George notice parsers,
  finance watch/email/recurring jobs and the Peníze UI. Live Gmail/IMAP fetching is
  represented by a `.eml` drop-folder adapter until credentials are configured.
- 2026-11-17: Phase D shipped — Body (vocabulary-driven measurements with
  device/form/journal sources, workouts with derived duration + checksum,
  nutrition entries, food-cache search, derived summary). Today/weekly review
  now show weight, sleep, mood/energy, workouts and macros. Medical records
  remain gated behind `OS_MEDICAL_ENABLED` until encrypted export delivery (D8).
- 2026-11-17: Phase E shipped — Mind (journal vault views with path guard and
  reindex, reading lifecycle with progress/rating, learning tracks with soft
  `deck_id` into `cards.db`). Weekly review now includes reading progress.
- 2026-11-17: Phase F shipped — Life (contacts with interaction log, cadence and
  gifts, documents with expiries, inventory, maintenance rules with derived
  `next_due_on`). Birthdays, document expiries and maintenance due appear in
  Today and the weekly review through a 14-day derived window.
- 2026-11-17: Phase G shipped — Integrations registry over the seeded `sources`
  rows: one manual-sync adapter per source (Google Calendar ICS, Gmail→George
  `.eml`, George parser, Fitbit, Strava, SIS, OWL, ownCloud; PSD2/Moodle declared
  placeholders). `ok`/`skipped`/`error` are recorded honestly — missing
  credentials are `skipped`, never fake success — with a kill switch (PATCH),
  secret-free config/manual-fallback hints and a System → Integrace · Sources UI.
  Every source has a documented manual fallback; Today degrades gracefully.
- 2026-11-17: Phase H hardening — fixed stale `%h/mffuk/os` paths in all sync-ops
  systemd units to `%h/os`; added `idx_commitments_deleted_due` (life migration v7)
  so the Today/weekly deadline window no longer full-scans `commitments`; added a
  read-only Týdenní review · Weekly view over `/review/weekly` (D14 cadence). Full
  backup→restore→integrity drill passed in isolation (all six DBs); every DB
  passes `PRAGMA integrity_check`. CouchDB stays localhost-bound: recreating it
  from `secrets/obsidian-sync.env` remains an operator action before any exposure
  beyond localhost/Tailscale (credentials are never handled in chat). The
  Playwright smoke passed in a real Chromium across all 30 primary views; exact
  link matching resolves the `Review` / `Týdenní review · Weekly` ambiguity.
  Added a System → Hledání · Search view over the existing diacritic-folding
  `/system/search` endpoint and a second E2E spec for the §10.25
  capture → complete → search flow (captured task deleted in `finally`).
- 2026-11-18: §10.21 optional re-auth implemented as `OS_REAUTH_MINUTES`
  (default `0` = off; `1..1440` minutes, `15` suggested). In gate mode only,
  `/api/v1/money/*` and `/api/v1/body/medical*` require a login within N minutes
  or return `401 reauth_required` — already surfaced by the Sources view and
  routed to the web client's normal login prompt. Presence mode ignores the
  flag. Every successful login records the timestamp; the non-secret flag is
  exposed in `/admin/config` and the OpenAPI posture schema. Off by default,
  so live behavior is unchanged.
- 2026-11-18: Closed the last declared UI view gaps — Time now has all four
  T3 views (agenda / week / month / day) and Plan has all three P7 views
  (list / board / calendar). A shared, tested `monthGrid()` helper and
  `MonthGrid.svelte` render committed due/scheduled dates and calendar events
  in a Monday-anchored 6×7 grid; month navigation clamps the day key across
  month lengths and leap years. Playwright now runs three specs (30-view
  smoke, capture → complete → search, month views).
- 2026-11-18: Closed T7 (daily plan). `GET /time/plan/suggest?date=` is a
  read-only suggestion: it ranks due/overdue commitments by priority and fits
  their estimates into free work slots without mutating anything. Čas · Time
  gained a "Naplánovat den · Plan my day" panel — the user accepts a suggestion
  with one click, which writes `scheduled_date`/`scheduled_time` (manual edit).
  Four Playwright specs now run; the daily-plan spec creates and deletes its
  own test commitment through the API.
- 2026-11-18: Capability audit against the §10.4 module map — no further Core
  gaps. T6's extra event fields (attendees, conference link, reminders,
  attachments) are already accepted and persisted by the events CRUD API and
  colour comes from the calendar; a dedicated editor is a Full-tier refinement
  (§10.24) that would add taps to the quick-add flow, so it is intentionally
  deferred. M8 receipt/PDF attach is explicitly optional (M8=a) and is served
  at the data layer by the generic `/attachments` vault (Import view) plus
  transaction `meta_json`; a transaction-specific picker is likewise Full-tier.
  Every module still meets the Core DoD: schema/migration, CRUD API, one UI
  view, Today/review integration, export scope, backup coverage, API tests,
  docs, manual-entry path and declared review cadence.

- 2026-11-17: v2.1 — `why` dropped from commitments (O2); Fitbit Air replaces Aria Air
  in Body and integrations (O7).
- 2026-11-17: v3 — **contract frozen.** O1, O3, O4, O5 confirmed; O6 awaits SMTP
  credentials at Phase A exit. Phase A implementation started.
- 2026-11-17: v4 — O6 resolved (Gmail App Password on `forgomichal@gmail.com`);
  Phases A–F shipped; Integrations and Hardening remain.

## 10.29 Worksheet answers (raw)

Platform: C1=a (fixed + meta_json) · C2=c · C3=a→b · C4=in-app + email, more later ·
C5=a · C6=all (via vocab/config) · C7=friction > gain = failure · C8=laptop/tablet/phone,
mixed UI, light then dark.

Plan: P1=all, connected, tasks need meaning · P2=a · P3=Eisenhower with scales ·
P4=c · P5=RRULE · P6=c · P7=d · P8=c · P9=a · P10=flexible data, not structure.

Time: T1=a · T2=a · T3=all · T4=a+b · T5=b+a · T6=all · T7=a+b · T8=Monday,
Europe/Prague.

Money: M1=George + Portu + cash · M2=CZK, some EUR · M3=automate (email/PSD2), avoid
CSV · M4=a · M5=b · M6=a · M7=a+b · M8=a · M9=a · M10=direction + focus insights.

Body: B1=all + others · B2=Fitbit Air (steps/HR/HRV) · B3=b · B4=all · B5=all · B6=a (off) ·
B7=device → form → journal.

Mind: N1=body + wins/gratitude/highlight · N2=a · N3=a · N4=books/papers/courses/
podcasts · N5=EN/DE/CZ, certs, math comps, quantum · N6=cooking, learning-to-learn,
self/other care · N7=a · N8=what was done + satisfaction.

Life: L1=a+b+c+d · L2=all · L3=b · L4=chores/bills/maintenance · L5=car ·
L6=many forgotten admin items.

Study: S1=c · S2=a · S3=a · S4=yes, upgrade later.

Integrations: I1=calendar, SIS, ownCloud, Gmail, Strava, Fitbit · I2=c (see O1) ·
I3=bank/receipts/deadlines · I4=CSV available, email preferred · I5=Fitbit Air + Google
Health/Fitbit apps · I6=Moodle, SIS, OWL, professor sites · I7=minimize server/cloud.

Flexibility: F1=almost nothing without code · F2=yes · F3=a · F4=b (two tiers) ·
F5=unknown.
