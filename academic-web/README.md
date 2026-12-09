# academic-web

The browser client for the Unified Academic OS: a Svelte 5 + Vite + TypeScript
single-page app for decks, card review, imports, MFF records, scholarship
calculation, analytics, exports, and operations.

**Status:** Phase 5 implemented — type-checked, unit-tested, production-built,
and smoke-tested with Playwright.

**Design specs:** [../design/05-web-application.md](../design/05-web-application.md)
and [../design/07-operations.md](../design/07-operations.md) §7.3.

## Stack

- Svelte 5 runes, Vite 7, strict TypeScript
- Tailwind CSS 3 for reset/utilities plus hand-written design tokens in `src/app.css`
- KaTeX for card math; Anki field HTML is sanitized in `src/lib/content.ts`
- Native SVG charts; analytics are derived client-side because the API has no
  analytics endpoint
- Hash routing (`#/...`) with a signed same-origin session cookie

No credentials are compiled into the bundle.

## Views

| Route | Purpose |
|---|---|
| `#/` | Dashboard: queue, retention, activity, lifecycle, deck momentum |
| `#/review` | Scheduler session, reveal flow, ratings 1–4, duration capture |
| `#/decks` | Create, rename, delete decks; unfiled cards |
| `#/cards` | Search/filter, paginate, create/edit/delete cards |
| `#/import` | `.apkg` upload, merge results, attachments |
| `#/mff` | ReCodEx sync, Postal Owl sync + topics, SIS grade import, scholarship calculator |
| `#/analytics` | Date-range retention, ratings, FSRS state mix, deck metrics |
| `#/export` | Create/download archives and inspect manifest file hashes |
| `#/study` | Per-course study overview: component status, assignments, manual entries, thresholds |
| `#/skills` | Math skill tree: branch DAG, gate progress, problem checklist, focused per-problem solving window with imported statement text, published solution panel and checkpoints |
| `#/admin` | Health/readiness, runtime flags, job runs and logs |

## Local development

Requirements: Node.js **>= 20.19** (Node 22 LTS recommended), npm, and a running
`academic-api` on `http://127.0.0.1:8080`.

```bash
cd academic-web
npm ci
npm run dev
```

The dev server listens on `http://127.0.0.1:5173` and proxies `/api` to the
backend, so there is no CORS setup and the session cookie remains same-origin.
Override the target when needed:

```bash
VITE_API_PROXY_TARGET=http://127.0.0.1:18080 npm run dev
```

Start the backend according to [../academic-api/README.md](../academic-api/README.md).
With no PIN/TOTP configured it runs in presence mode; the login screen's
"Enter workspace" button still establishes a session cookie.

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Vite dev server with `/api` proxy |
| `npm run check` | `svelte-check` with the strict TypeScript config |
| `npm test` | Vitest tests for the API client, field parsing, formatting, analytics |
| `npm run build` | Production bundle in `dist/` |
| `npm run preview` | Preview the production bundle on port 4173 |
| `npm run e2e` | Playwright smoke tests (API must be reachable) |

### Running E2E on this server

`npm` is not on PATH here and the checked-in `node_modules` holds Alpine/musl
Rollup binaries, so run Playwright in its own (glibc) image with a clean install
and host networking — `--network host` lets the dev server's `/api` proxy reach
the live API on `127.0.0.1:8080`:

```sh
docker run --rm --network host \
  -v "$PWD:/src:ro" \
  -e E2E_API_URL=http://127.0.0.1:8080 \
  mcr.microsoft.com/playwright:v1.64.1-noble \
  sh -c 'mkdir -p /app && cd /src && tar --exclude=node_modules --exclude=.git -cf - . | (cd /app && tar -xf -) && cd /app && npm ci --no-audit --no-fund && npm run e2e'
```

The smoke navigates every primary view (including the Life OS domains,
Integrace · Sources, Týdenní review and Hledání · Search), uses exact link names
so `Review` is not ambiguous with `Týdenní review · Weekly`, and asserts no page
errors or HTTP 5xx. A second spec covers design/10 §10.25 capture → complete →
search: it captures a task through the Plan UI, completes it, verifies `done`
via the API, finds it through Hledání · Search, and deletes the test task in
`finally`. A third spec covers the T3/P7 month views: it opens Time → Měsíc ·
Month, steps to the next month and drills into a day, then opens Plan →
Kalendar · Calendar and asserts both 42-cell grids render. A fourth spec covers
T7: it creates a due task through the API, opens Čas · Time, clicks Suggest in
the daily-plan panel, schedules the task with one click and verifies
`scheduled_date` before deleting the task.

## Production container

The image is a two-stage build: Node builds `dist/`, then nginx serves it and
reverse-proxies `/api/` to the compose service named `api`.

From the repository root:

```bash
cp .env.example .env        # edit secrets
mkdir -p data
docker compose build web
docker compose up -d api web
```

The web UI is published on **127.0.0.1:8081**; the API remains on
**127.0.0.1:8080**. Both ports are host-loopback only — Tailscale/firewall is
the network boundary. nginx adds CSP, frame, MIME-sniffing and referrer
headers, streams uploads/downloads, and exposes `/healthz` for the container
health check. The API has read-only access to the vault except
`~/Vault/AcademicOS`, which is mounted read-write for attachment uploads.

## Data and failure behavior

- An import job may return `404` after a process restart; the import view treats
  that as an expired job rather than data loss.
- Exports are `tar.zst`; the UI lists manifest member hashes but does not
  unpack archives.
- Analytics are calculated from review/card/scheduler data; no extra backend
  endpoint is required.
- Import history is stored in `localStorage` for convenience only; the API and
  vault remain the source of truth.
