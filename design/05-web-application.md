# 5. Web Application (academic-api + academic-web)

## 5.1 Goals

Flask REST API + Svelte SPA, Tailscale-native auth, KaTeX, session analytics, drag-drop for uploads (SVG/PDF from iPad Concepts), data export UI, FSRS dashboard.

## 5.2 Auth Model (Tailscale-native)

- Binding: API on `tailscale0` only (no LAN exposure unless ACLs allow).
- Auth: Tailscale device identity is the network boundary. App-level session: secure HttpOnly cookie (`session`) after “login” gate (simple PIN or just presence behind Tailscale + optional TOTP). No JWT inside mesh.
- Rationale: JWT redundant; cookie-based simpler. If compromised edge device, second factor (PIN/TOTP) mitigates.
- CORS: not needed if same-origin behind reverse proxy; if proxied, restrict to web origin.

## 5.3 API Design (Flask REST)

Base path: `/api/v1`. JSON, cursor pagination for large lists. OpenAPI schema generated (e.g. apispec/flask-smorest).

Key resources:
| Resource | Methods | Purpose |
|---|---|---|
| `/auth` | GET/POST | session status/login/logout |
| `/decks` | CRUD | FSRS decks |
| `/cards` | CRUD, POST/review | card CRUD + review action (records rating/duration) |
| `/reviews` | GET | history (for analytics) |
| `/scheduler/session` | POST/GET | build session queue (interleaving applied) |
| `/import/apkg` | POST (multipart) | upload .apkg → apkg2fsrs import (async job) |
| `/mff/recodex` | GET/POST | ReCodEx sync (token configured, read-only) |
| `/mff/sis` | GET/POST | SIS import (manual upload or automation if enabled; returns warnings) |
| `/scholarship` | GET/POST | compute scholarship (uses normalized grades) |
| `/export` | POST/GET | trigger/create export archives (see 07) |
| `/admin/jobs` | GET | job runs/logs |
| `/admin/health` | GET | liveness/readiness |
| `/admin/config` | GET/PATCH | feature flags (read-only sensitive) |

Jobs: APScheduler for recurring (sync, optimize, backups, mff refresh). Long-running imports via job id + polling.

## 5.4 FSRS Integration (fsrsx-py)

- Load `fsrsx-py` (PyO3) bindings.
- On review: record `rating`, `delta_t_days` (computed from last review), `duration_ms` (from UI timer), `sibling_key` (nid). Call `scheduler.review()` → update card state (D,S). Persist to `reviews_fsrs`. Each row snapshots the pre-rating FSRS state (`undo_snapshot`, `prev_*` columns); `POST /reviews/<id>/undo` restores that snapshot and deletes the row, but only for the newest review of the card. Streak tags are recomputed from the remaining history, keeping manual tags. Review POST responses include `review_id` so a session can undo its own last rating.
- Session planner: `scheduler.build_session(max_cards, easy_day_factor, cooldown)` applies sibling cooldown + load balancing. `max_cards` is a cap, not a target: the queue can be shorter than the slice if few cards are available, but cards with a three-correct streak are only demoted to the end of the queue (never hidden), so they can fill leftover slots.
- Optimizer: `scheduler.optimize(params)` callable via admin job (guardrails enforced).

## 5.5 Frontend (Svelte SPA)

Tech: Vite + Svelte, TypeScript, Tailwind (minimal), Chart.js (lightweight) or native SVG for sparklines.

Routes:
- `/` Dashboard (today’s reviews, retention, reaction time, cognitive load)
- `/review` Active recall session (timer for reaction time, buttons 1-4, KaTeX rendering)
- `/decks` Deck management
- `/cards` Browse/edit
- `/import` Drag-drop zone for .apkg + progress
- `/mff` ReCodEx/SIS integration + scholarship view
- `/analytics` Retention rates, avg reaction time by subject, FSRS state distribution
- `/export` Create/download export archives
- `/admin` Jobs, config, health

**KaTeX:** client-side rendering for math. Use `katex` + `auto-render`. Preload minimal fonts if needed; cache rendered output where practical. Target sub-millisecond feel for short formulas (matches proposal).

**Drag-drop:** global zone on import route + component for SVG/PDF uploads from iPad Concepts app. Accept `.apkg`, `.pdf`, `.svg`, images. Show upload progress, validation errors.

**Session analytics:** retention (by deck/subject), median/p95 reaction time, lapses per card, reviews/day, stability distribution, “easy day” indicator.

## 5.6 Data Export UI

Expose export creation: select scope (cards+reviews, notes, grades, config), format (JSON/CSV + SQLite dump), compression (zstd). Show manifest (SHA256, size, created_at). Downloads served by API (behind auth). See 07.

## 5.7 State Management

Minimal client state (Svelte stores): session, auth, decks, queue. Avoid heavy global state; server is source of truth.

## 5.8 Error Handling & UX

- Validation errors surfaced clearly
- Job progress polling with backoff
- Network errors (Tailscale hiccups) — retry with exponential backoff
- SIS automation warnings shown (experimental/caveats)
- Empty states, loading skeletons

## 5.9 Package Layout

```
academic-api/
  app/ (routes, models, jobs, services, schemas)
  migrations/ (alembic or simple SQL)
  tests/
academic-web/
  src/ (routes/components/stores/lib)
  public/
  tests/e2e (optional)
```