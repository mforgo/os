# academic-api

**Purpose:** Flask REST API, auth (Tailscale-native + optional session), jobs (scheduler), business logic, integrates fsrsx+mffkit.

**Current status:** Phase 4 complete, plus the Phase 5 attachment API (app factory with boot-time migrations, config layer, auth, `/api/v1` resource blueprints, jobs/scheduler, OpenAPI 3.1 description, attachment upload/list/download, durable import/session state, review telemetry and last-rating undo; test harness: 284 passed / 18 skipped across 31 modules)

**Design docs:** See [../design/05-web-application.md](../design/05-web-application.md) for the API specification; network/secrets posture in [../design/06-infrastructure.md](../design/06-infrastructure.md) §6.2/§6.6 (Tailscale-only bind, no secrets in git).

**Tech stack:** Flask 3, APScheduler, pydantic v2, httpx, stdlib sqlite3 (WAL), PyO3 bindings to fsrsx

## Usage

```python
from app import create_app
from app.config import AppConfig

app = create_app()                        # config from env (AppConfig.from_env())
app = create_app(AppConfig.from_env())    # explicit
app.run(host=cfg.bind, port=cfg.port)     # default 127.0.0.1:8080 (Tailscale only)
```

All routes live under the single base path `/api/v1`. Error responses use the
structured shape `{"error": {"code": ..., "message": ...}}`; errors and every
response carry `X-Request-ID` (echoed from the request header when supplied).
`GET /api/v1/admin/health` is liveness (auth mode, scheduler, FSRS bindings,
config warnings); `/api/v1/admin/health/ready` readiness (per-DB integrity,
data dir, scheduler); `/api/v1/admin/config` returns non-secret feature flags
only. `GET /api/v1/openapi.json` serves the OpenAPI 3.1 description of the whole
`/api/v1` surface, generated from the live Flask url_map so it never drifts from
the running service. Long-running imports are polled via `GET /api/v1/imports`
and `GET /api/v1/import/{job_id}`; job history is durable across restarts.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `ACADEMIC_API_DATA_DIR` | `<repo>/data` | SQLite/data directory |
| `ACADEMIC_API_BIND` | `127.0.0.1` | Bind address (fronted by Tailscale-only proxy — design/06 §6.2) |
| `ACADEMIC_API_PORT` | `8080` | Port |
| `ACADEMIC_API_DEBUG` | `false` | Flask debug mode |
| `ACADEMIC_API_SESSION_SECRET` | (empty) | Session cookie secret — env/mounted files only, never committed |
| `ACADEMIC_API_PIN` | (empty) | Optional login PIN — env only, never committed |
| `ACADEMIC_API_TOTP_SECRET` | (empty) | TOTP shared secret for 2FA — env only, never committed |
| `ACADEMIC_API_AUTH_MODE_ACK` | (empty) | Set to `presence` when intentionally running without PIN/TOTP (Tailscale-only posture) |
| `ACADEMIC_API_STRICT_CONFIG` | `false` | Refuse to boot when config warnings are present (missing session secret, unacknowledged presence mode) |
| `ACADEMIC_API_ENABLE_SCHEDULER` | `true` | Start the APScheduler background scheduler at boot (`0`/`false`/`no`/`off` disables) |
| `ACADEMIC_API_SEED_STUDY` | `true` | Seed the personal default courses into an empty `grades.db` at boot (`0`/`false`/`no`/`off` disables; tests disable it and seed explicitly) |
| `ACADEMIC_API_EXPORTS_DIR` | `<data_dir>/exports` | Directory for generated export archives |
| `ACADEMIC_API_VAULT_ROOT` | `~/Vault/AcademicOS` | Vault subtree exported by the `vault:academic` scope |
| `ACADEMIC_BACKUPS_DIR` | `<data_dir>/backups` | Directory for job-created backups (`BACKUPS_DIR` also honoured) |
| `APKG2FSRS_BIN` | (auto-detected) | Explicit path to the `apkg2fsrs` binary used by `/api/v1/import/apkg` |
| `RECODEX_ACCESS_TOKEN` | (empty) | ReCodEx API token (`RECODEX_TOKEN` also honoured) — env only |
| `OWL_SESSION_COOKIE` | (empty) | OWL `session` cookie copied after a CAS login — env only |
| `OWL_ACCESS_KEY` | (empty) | Personal OWL access key (admin-issued); takes precedence over the cookie |
| `OWL_BASE_URL` | `https://owl.mff.cuni.cz` | OWL root (override for a test instance) |
| `OWL_TIMEOUT` | `30` | Per-request OWL timeout in seconds |
| `OWL_MIN_INTERVAL` | `0.5` | Minimum seconds between OWL requests |
| `HEALTHCHECKS_URL` | (empty) | Healthchecks.io ping URL for the `health_ping` job (`HEALTHCHECK_URL` also honoured) |
| `TAILSCALE_ONLY` | `true` | Tailscale-only posture flag |
| `SIS_ENABLED` / `SIS_AUTOMATION` | `false` | SIS feature flags (passed through to mffkit) |

## Postal Owl (OWL)

OWL (`https://owl.mff.cuni.cz`) has **no student-facing API**: the official
`/api/v2` is teacher-only and course-scoped. This integration therefore logs
into the web UI with a personal credential and parses the same HTML pages a
browser sees. It is strictly read-only (GET only, plus the login POST) and
rate-spaced by `OWL_MIN_INTERVAL`.

`POST /api/v1/mff/owl` syncs courses, topics, deadlines, points and comment
threads into the dedicated `owl_*` tables in `grades.db`; `GET
/api/v1/mff/owl` returns the stored snapshot plus whether a credential is
configured. OWL data is deliberately **separate from the Study totals** —
nothing here changes credits, grades or scholarship calculations.

### Getting a credential

Either one works; the access key wins when both are set.

1. **Session cookie (works for every CAS account).** Log in at
   <https://owl.mff.cuni.cz> through CAS, open DevTools → Application →
   Cookies → `https://owl.mff.cuni.cz`, and copy the `session` cookie value
   into `OWL_SESSION_COOKIE`. Cookies expire; refresh the value when a sync
   reports 401.
2. **Personal access key (admin-issued).** OWL only lets administrators create
   or reveal these keys (`owl-create-user --token`); there is no self-service
   UI. Ask an OWL administrator (or `keeper@owl.mff.cuni.cz`) for your personal
   key and put it in `OWL_ACCESS_KEY`.

Credentials are read from the environment only — never from a request body,
never returned by the API. After editing `.env`, restart the API and trigger a
sync from the MFF page.

## Development

Requires **Python ≥ 3.14** — the export archive is `tar.zst` (design/07 §7.3.1)
and `tarfile`/`compression.zstd` only gained zstd support in 3.14.

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -e ../mffkit        # sibling path dependency — install FIRST
pip install -e ".[dev]"         # flask, apscheduler, pydantic, httpx, pytest
python -m pytest -q
```

The apkg import path shells out to the `apkg2fsrs` Rust CLI, so the
end-to-end test in `tests/test_apkg_integration.py` (upload → merge → review →
session) is skipped unless the binary is built:

```sh
cargo build --manifest-path ../apkg2fsrs/Cargo.toml
```

The committed fixture `tests/fixtures/sample.apkg` was generated by the
`apkg2fsrs-parser` fixture builder; see `tests/fixtures/README.md`.

## Exports

`POST /api/v1/export` with `{"scopes": [...]}` builds one archive per request
and returns its `export_id`; `GET /api/v1/export/{id}` downloads it. Scopes:
`fsrs`, `grades`, `jobs`, `meta`, `config`, `vault:academic`.

The container is a **tar.zst** archive (zstd level 19) and every data member
inside it is itself zstd-compressed under a `.zst` path, so a single member can
be extracted and decompressed on its own with `zstd -d`. `manifest.json` is
the only uncompressed member. Per scope:

| Scope | Members |
|---|---|
| `fsrs` | `cards.json`, `cards.csv`, `reviews.csv`, `cards.db.backup`, `cards.db` |
| `grades` | `grades.json`, `grades.csv`, `attempts.csv`, `submissions.csv`, `grades.db.backup`, `grades.db` |
| `jobs` | `jobs.json`, `jobs.db.backup`, `jobs.db` |
| `meta` | `config.json`, `meta.db.backup`, `meta.db` |
| `config` | `feature_flags.json` |
| `vault:academic` | the `~/Vault/AcademicOS/` subtree (notes and attachments) |

The `.backup` member is the consistent snapshot (stdlib online backup API, so
WAL state is handled); the raw `.db` member is the on-disk file as it sits and
can lag behind it. The raw `meta.db` is scrubbed of secret config rows before
it is archived — `includes_secrets` is always `false`.

A scope that cannot be exported (unknown scope, or a vault root that does not
exist) is reported in `unsupported_scopes` with the reason in `scope_notes`; it
is never silently reported as exported. Symlinks in the vault that point
outside it are skipped, never followed.

## Attachments

`POST /api/v1/attachments` accepts a `multipart/form-data` upload in the `file`
field and stores it under `$ACADEMIC_API_VAULT_ROOT/attachments/` (default
`~/Vault/AcademicOS/attachments/`). Allowed extensions are `.pdf`, `.svg`,
`.png`, `.jpg`, `.jpeg` and `.webp`; the maximum size is **25 MiB**. A
successful upload returns 201 with `{name, size, sha256, content_type, url,
created_at}`. Filenames are reduced to a safe basename and a collision gets a
`-1`, `-2`, ... suffix instead of overwriting. Traversal components, backslashes
and control characters are neutralized.

`GET /api/v1/attachments` lists stored files sorted by name (`attachments` key,
each with `modified_at`); a missing directory is an empty list. `GET
/api/v1/attachments/<name>` streams a file inline with its real mimetype and
returns 404 when it is absent. Listing and download ignore symlinks that resolve
outside the attachments root.
