# 11 — Ego Jinpachi: whole-life mentor and accountability agent

## 11.1 Purpose

The Life OS (design/10) gives the user a place to plan and record; it does not
make the user *do* anything. This document specifies **Ego Jinpachi**, an agent
that turns the recorded plan into pressure:

- reads the real state of the OS (overdue commitments, habits, goals,
  deadlines, money, body, study),
- talks to the user in a deliberately harsh, demanding mentor voice,
- reaches the user where they actually look — **Telegram** — instead of
  waiting for them to open the app,
- keeps a two-way conversation, so the user can argue back, renegotiate or
  report completion,
- never fabricates progress and never pretends a message was delivered when
  it was not.

The agent is named after the antagonist-coach of *Blue Lock*: the point is not
comfort, it is the shortest honest path between "I want to change" and "I did
something today". Full persona is the default, and the tone is configurable
(§11.4).

This document is the authoritative spec. `design/10-life-os.md` remains the
authoritative spec for the domains Ego reads from; where the two disagree about
an OS domain, design/10 wins.

## 11.2 Locked decisions

| # | Decision | Rationale |
|---|---|---|
| E1 | General whole-life mentor, not a study bot | The system already covers Plan/Time/Money/Body/Mind/Life + study; Ego must use all of it. |
| E2 | Brain = Google Gemini API, called over plain HTTPS | Free tier is enough for one user; no new Python dependency (`urllib.request`). |
| E3 | Transport = Telegram bot (long polling) | Two-way, phone-native, no app-store surface, works behind Tailscale. |
| E4 | Full Ego Jinpachi tone by default, `OS_EGO_TONE` configurable | The user explicitly asked for harsh accountability; tone is a knob, not a rewrite. |
| E5 | The deterministic accountability engine decides *when*; Gemini decides *how it sounds* | An LLM outage must not silence accountability, and an LLM must not invent overdue items. |
| E6 | One conversation per channel (`web`, `telegram`), shared tools | The web view and the phone talk to the same brain/state. |
| E7 | All state in `meta.db` (v7) | System state belongs next to notifications/config (design/10 §10.13). |
| E8 | No secrets in git, logs or API responses | Same posture as design/06 §6.6. |
| E9 | Sending is idempotent and clearly reported | Dedupe keys + delivery status; "skipped" is a first-class result. |

## 11.3 Architecture

```
        ┌──────────────────────── academic-web ────────────────────────┐
        │  Ego view: chat, status, recent nudges, "make him yell"      │
        └───────────────▲──────────────────────────────────────────────┘
                        │ /api/v1/ego/*
        ┌───────────────┴──────────── academic-api ────────────────────┐
        │  app/api/ego.py  ── app/ego/service.py                       │
        │                         │            │           │           │
        │              app/ego/context.py  persona.py  gemini.py       │
        │                         │                        │           │
        │              life.db / finance.db / grades.db    │           │
        │                         │                        ▼           │
        │              app/ego/store.py (meta.db v7)   Gemini API      │
        │                         │                                    │
        │              app/ego/telegram.py ── Telegram Bot API         │
        └───────────────▲──────────────────────────────────────────────┘
                        │ jobs worker (APScheduler)
        ego_nudge (20 min, 07–22) · ego_daily_brief (07:30) · ego_telegram_poll (30 s)
```

Layering rules:

- `context.py` is **read-only**: it never mutates any database. It returns a
  JSON-serialisable snapshot plus a compact plain-text rendering for prompts.
- `persona.py` owns the voice and the safety boundaries. No other module
  hard-codes persona text.
- `gemini.py` and `telegram.py` are thin, injectable clients. They raise typed
  errors and never log secrets.
- `service.py` composes: context → persona → Gemini (or fallback) → store →
  Telegram / in-app notification / response.
- `api/ego.py` is a thin HTTP shell gated by the `ego` module switch.

## 11.4 Persona and tone

`OS_EGO_TONE`:

| Value | Voice |
|---|---|
| `full` (default) | Ego Jinpachi: blunt, demanding, zero consolation, calls out excuses, short sentences. |
| `firm` | Direct coach: honest and demanding, but no theatrical contempt. |
| `supportive` | Same accountability, encouraging framing. |

Hard boundaries (enforced in the system prompt, independent of tone):

- attack the *behaviour*, never the person's worth, body, family or identity;
- no slurs, threats, self-harm encouragement, or medical/financial advice;
- no invented facts: only items present in the supplied context may be called
  overdue/missed;
- no more than one concrete demand per message;
- keep messages phone-sized (≤ ~700 characters unless the user asks for more);
- when the user reports completion, acknowledge it in one line and move on.

The persona prompt also receives the user's **own commitments** and the
current date/time so relative language ("three days ago") is correct.

## 11.5 Data model (`meta.db` migration v7)

```sql
CREATE TABLE IF NOT EXISTS ego_conversations (
    id          INTEGER PRIMARY KEY,
    channel     TEXT NOT NULL,              -- 'web' | 'telegram'
    external_id TEXT,                       -- telegram chat id
    title       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    UNIQUE (channel, external_id)
);

CREATE TABLE IF NOT EXISTS ego_messages (
    id              INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES ego_conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,          -- 'user' | 'assistant' | 'system'
    content         TEXT NOT NULL,
    meta_json       TEXT NOT NULL DEFAULT '{}',
    created_at      TEXT NOT NULL
);
CREATE INDEX idx_ego_messages_conversation ON ego_messages(conversation_id, id);

CREATE TABLE IF NOT EXISTS ego_nudges (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,            -- 'accountability' | 'daily_brief' | 'manual'
    severity      INTEGER NOT NULL DEFAULT 1,
    dedupe_key    TEXT NOT NULL UNIQUE,
    message       TEXT NOT NULL,
    context_json  TEXT NOT NULL DEFAULT '{}',
    channel       TEXT NOT NULL DEFAULT 'telegram',
    status        TEXT NOT NULL DEFAULT 'pending', -- pending|sent|failed|skipped
    error         TEXT,
    sent_at       TEXT,
    created_at    TEXT NOT NULL
);
CREATE INDEX idx_ego_nudges_created ON ego_nudges(created_at);

CREATE TABLE IF NOT EXISTS ego_state (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
```

`ego_state` holds the Telegram `update_id` offset and the last successful
nudge timestamp. It is intentionally a generic key/value table: adding a
cursor must not require a migration.

The migration also seeds the `ego` module row (`INSERT OR IGNORE`), enabled by
default. Disabling it 404s the API and the jobs treat it as "off" (data is
never deleted).

## 11.6 Context snapshot

`build_context(get_db, *, now=None)` returns:

```json
{
  "now": "2026-12-09T18:20:00Z",
  "local_date": "2026-12-09",
  "user": {"tone": "full", "channel": "web"},
  "overdue": [{"id": 4, "title": "...", "due_date": "2026-12-06", "days_overdue": 3,
               "kind": "task", "importance": 3, "urgency": 2}],
  "today":   [{"id": 9, "title": "...", "scheduled_time": "19:00"}],
  "habits":  [{"id": 2, "title": "Judo", "target": 3, "logged_today": false,
               "streak": 1}],
  "goals":   [{"id": 1, "title": "...", "horizon": "quarter", "progress": 0.3,
               "target_date": "2026-12-31"}],
  "study":   [{"title": "...", "due_date": "2026-12-11", "course": "MA1"}],
  "money":   {"budget_overruns": [{"category": "Food", "spent": 5200, "budget": 4000}]},
  "body":    {"workouts_7d": 1, "last_measurement": "2026-12-08"},
  "inbox_count": 7,
  "notification_count": 3
}
```

All queries are defensive: a missing table or module contributes an empty
list, never a 500. Context is limited to a bounded horizon (14 days) and a
bounded number of rows (top 12 per section) so prompts stay cheap.

The plain-text rendering used for prompts is deterministic, which makes the
fallback message and the Gemini message describe exactly the same facts.

## 11.7 Accountability scan and escalation

`scan_accountability(context)` produces *findings*, each with a severity:

| Finding | Severity |
|---|---|
| commitment overdue ≥ 1 day | `1 + min(days_overdue // 2, 3)` (cap 4) |
| commitment due today, not done | 1 |
| habit not logged today after 18:00 | 2 |
| goal target date within 7 days and progress < 100 % | 2 |
| study deadline within 3 days | 2 |
| inbox > 5 items | 1 |

A scan is not a message. `nudges.py`/service decides whether to send:

- **Quiet hours** (`OS_EGO_QUIET_START`–`OS_EGO_QUIET_END`, default
  23:00–07:00) suppress everything except a manual trigger.
- **Cooldown**: at least `OS_EGO_MIN_GAP_MINUTES` (default 120) between
  non-manual nudges, reduced to 60 for severity 4.
- **Dedupe**: `dedupe_key = "auto:{local_date}:{severity}:{hash(items)}"`;
  the unique index makes a retry after a job crash a no-op.
- **Escalation**: the prompt receives the number of consecutive overdue days
  and the count of nudges already sent about the item, so the voice hardens
  without inventing new facts.
- **No findings** → no message (`status = "skipped"`, no row spam).

Sending is attempted only when Telegram is configured. Regardless of delivery,
an **in-app notification** (`kind = "ego_nudge"`) is created in the existing
`notifications` table so the web UI shows the same pressure.

## 11.8 API surface (under `/api/v1`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/ego/status` | enabled/configured flags, tone, quiet hours, last nudge, counts. |
| GET | `/ego/messages?channel=web&limit=50` | conversation history. |
| POST | `/ego/chat` | `{message, channel?}` → `{reply, message, context_summary, delivered}`. |
| POST | `/ego/scan` | run the accountability scan, return findings without sending. |
| POST | `/ego/nudge` | force one nudge now (manual severity 3), bypassing quiet hours/cooldown. |
| GET | `/ego/nudges?limit=20` | recent nudges with delivery status. |
| GET | `/ego/context` | the snapshot Ego would use (read-only). |
| POST | `/ego/telegram/test` | send a test message; honest skipped/failed result. |

All routes call `require_module("ego")`. Errors use the shared `ApiError`
envelope (design/05 §5.8). Secrets are never returned; `status` exposes only
booleans (`gemini_configured`, `telegram_configured`).

## 11.9 Jobs (design/10 §10.18 conventions)

| Job | Schedule | Behaviour |
|---|---|---|
| `ego_nudge` | cron `*/20 7-22 * * *` | scan → decide → generate → deliver; no-op when unconfigured/quiet/cooldown/deduped. |
| `ego_daily_brief` | cron `30 7 * * *` | morning brief: today's plan, top 3 priorities, one demand. |
| `ego_telegram_poll` | interval 30 s | `getUpdates` from the persisted offset, answer each message through `service.chat`, persist the new offset. |

Jobs are idempotent by scheduled run key (existing registry) **and** by nudge
dedupe key. A Telegram/API failure marks the nudge `failed` and never crashes
the scheduler; the next scan retries with a new key only when the cooldown has
elapsed.

## 11.10 Gemini client

Endpoint:

```
POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}
```

Body: `systemInstruction`, `contents` (role `user`/`model`), `generationConfig`
with low temperature for accountability messages and higher for chat. The
client:

- uses `urllib.request` with a 20 s timeout;
- accepts an injectable `request` callable for tests (no network in CI);
- maps non-2xx responses to `GeminiError(status, message)` with the response
  body truncated;
- extracts and concatenates all `candidates[0].content.parts[*].text`;
- treats an empty candidate as an error so the deterministic fallback runs.

Model default: `gemini-2.5-flash`, overridable via `OS_GEMINI_MODEL`.

## 11.11 Telegram client

- `send_message(token, chat_id, text)` → `sendMessage`; splits text on
  paragraph boundaries to respect the 4096-character limit.
- `get_updates(token, offset, timeout=0)` → `getUpdates` with
  `allowed_updates=["message"]`; returns updates and the next offset.
- Only text messages are processed; other update types advance the offset so
  they do not wedge the poller.
- The bot token is never logged; failures report the HTTP status and a
  truncated Telegram description.

## 11.12 Configuration

| Variable | Meaning | Default |
|---|---|---|
| `OS_EGO_ENABLED` | master switch | `1` |
| `OS_GEMINI_API_KEY` | Gemini API key (secret) | empty |
| `OS_GEMINI_MODEL` | model id | `gemini-2.5-flash` |
| `OS_TELEGRAM_BOT_TOKEN` | bot token (secret) | empty |
| `OS_TELEGRAM_CHAT_ID` | default chat id | empty |
| `OS_EGO_TONE` | `full`/`firm`/`supportive` | `full` |
| `OS_EGO_MIN_GAP_MINUTES` | cooldown between auto nudges | `120` |
| `OS_EGO_QUIET_START` | quiet-hours start (HH:MM) | `23:00` |
| `OS_EGO_QUIET_END` | quiet-hours end (HH:MM) | `07:00` |
| `OS_EGO_DAILY_BRIEF` | enable morning brief | `1` |

`AppConfig.public_flags` exposes only non-secret values and
`gemini_configured` / `telegram_configured` booleans.

## 11.13 Privacy and safety

- Outbound prompts contain the user's own planning data; nothing is sent when
  Gemini is not configured.
- Telegram is a third party: the design assumes the bot chat is private. The
  README states this explicitly.
- Journal **content** is never included in prompts; only counts/metadata.
  Medical records are never included (design/10 D8).
- The agent cannot write to domain tables. It can only create notifications,
  conversation rows and nudges. Completion still requires the user (or the
  existing Plan API) to mark the commitment done.
- A failed delivery is surfaced as `failed` in the UI — never silently
  reported as sent.

## 11.14 Acceptance criteria

1. `meta.db` migrates to v7 on a fresh DB and on the live v4→v6 ledger;
   `ego_*` tables and the `ego` module row exist.
2. `GET /ego/context` returns overdue items, today items, habits, goals,
   study deadlines within their bounds and never raises on an empty DB.
3. `POST /ego/chat` without a Gemini key returns a deterministic persona
   fallback and still stores both messages.
4. `POST /ego/chat` with a fake Gemini client returns the model text and
   records the conversation.
5. `POST /ego/scan` classifies an overdue commitment at severity ≥ 2 and a
   habit missed after 18:00 at severity 2.
6. `POST /ego/nudge` with a fake Telegram sender records `status = "sent"`,
   stores the Telegram `message_id`, and creates an in-app notification;
   without a token it records `skipped` and still returns 200.
7. `ego_nudge` obeys quiet hours, cooldown and dedupe; a second run the same
   minute creates no second row.
8. `ego_telegram_poll` answers a text update, persists the offset, and does
   not re-answer the same update.
9. Disabling the `ego` module 404s the API and turns the jobs into no-ops.
10. `academic-api` tests, `academic-web` check/tests/build stay green.

## 11.15 Status log

- 2026-12-09: design authored; backend, jobs, Telegram/Gemini clients, API,
  web view and tests implemented on `feat/life-os-ego`. Verification:
  `academic-api` 448 passed / 19 skipped; `academic-web` `svelte-check` 0
  errors / 0 warnings, 128 Vitest tests, production build. Gemini and Telegram
  default to empty, so the agent ships in deterministic-fallback mode until
  keys are set in the local `.env`.
