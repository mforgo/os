# mffkit

**Purpose:** MFF UK integration: ReCodEx API client (sanctioned), SIS automation (experimental, feature-flagged), grade/credit extraction, scholarship calculator.

**Current status:** Phase 3 — implemented and tested.

**Design docs:** See [../design/03-data-pipeline.md](../design/03-data-pipeline.md) for MFF/SIS integration details.

**Tech stack:** Python 3.11+, httpx, pydantic v2, pytest (+ pytest-httpx). Optional `openpyxl` extra for XLSX SIS import.

## What works

- **`mffkit.recodex`** — sanctioned, read-only ReCodEx REST client.
  - Token auth via `RECODEX_ACCESS_TOKEN` (never hardcoded; optional
    `RECODEX_BASE_URL`, `RECODEX_TIMEOUT`).
  - GET-only: users, groups, course instances, assignments, solutions,
    submissions, submission results. Endpoint paths follow the official
    API spec (<https://recodex.github.io/api>) under `/v1/...`.
  - Tolerant pydantic models (unknown fields ignored, all optional,
    camelCase wire names mapped to snake_case).
  - Rate-aware: client-side `min_interval` spacing between requests plus
    429 backoff honouring `Retry-After`.
  - Error mapping: 401/403 → `ReCodexAuthError`, 404 →
    `ReCodexNotFoundError`, 429 → `ReCodexRateLimitError`, other → `ReCodexApiError`.
  - No CAS/credential automation.
- **`mffkit.owl`** — read-only Postal Owl (`owl.mff.cuni.cz`) web client.
  - OWL exposes no student API (its `/api/v2` is teacher-only), so the client
    logs into the web UI with `OWL_ACCESS_KEY` or an `OWL_SESSION_COOKIE`
    copied from a CAS browser session, then parses the HTML pages.
  - GET-only and rate-spaced (`OWL_MIN_INTERVAL`, optional `OWL_BASE_URL`,
    `OWL_TIMEOUT`); 429 responses are retried with backoff.
  - Parses the home page (courses by semester), the course index (topics,
    deadlines, points/max, binary and auto-evaluated rows) and topic threads
    (posts, authors, comments, awarded points). Dates are normalised to
    `YYYY-MM-DDTHH:MM` local time, with the raw text preserved.
  - Error mapping mirrors ReCodEx: `OwlAuthError`, `OwlNotFoundError`,
    `OwlRateLimitError`, `OwlApiError`, plus `OwlConfigError`/`OwlParseError`.
- **`mffkit.sis`** — experimental automation gated off by default; manual
  import is the first-class path.
  - Feature flags (`SIS_ENABLED`, `SIS_AUTOMATION`,
    `SIS_RATE_LIMIT_PER_MIN`, `SIS_USER_AGENT`, `SIS_FALLBACK_TO_MANUAL`)
    all default safe; `automation_allowed` raises `SisConfigError` if
    automation is requested while disabled. Automation itself is a
    no-op stub — no network calls.
  - Manual import parsers: CSV, JSON (list or `{"grades": [...]}`
    wrapper), and XLSX (lazy `openpyxl`). Tolerant column aliases
    (EN/CZ), corrupt rows rejected with row index + reason.
  - `SisGrade` carries provenance (`source`, SHA-256 `checksum`, `parsed_at`)
    targeting the `sis_grades` table.
- **`mffkit.selfscore`** — own-data-only self-scored row importer for the math
  skill tree (design/09 §8 v3). Pure offline parsers for pasted CSV/TSV/semicolon
  tables (wide or long layout) covering Řešitel items, Sovička DÚ items and LA
  midterm/zápočet scores. Only the caller's identity row is read; the checksum
  ignores every other row, no network is used, and unknown columns never become
  credit. Stars remain authoritative in the skill-tree dataset.
- **`mffkit.calc`** — deterministic scholarship calculator per SZŘ UK
  čl. 32 + Dean's measure 17/2026: weighted average including failures,
  excluding recognized + plain zápočty, groups Ia/Ib/II/III with versioned
  thresholds and base eligibility rules.

## Safety caveats (SIS automation)

Per design/03 §3.3.2, automated SIS access is **not guaranteed** and is
off by default:

- `/studium/rozvrhng/` is disallowed by `is.cuni.cz/robots.txt`; automated
  access may violate ToS — personal, low-rate use only.
- CAS credential automation is fragile and can trigger lockout
  (5 failed attempts → 20 min). Prefer session-based or manual import.
- IS UK HTML structure changes frequently → schema validation + alerting
  on parse failures (parse errors are surfaced, never silently dropped).
- Manual import (CSV/JSON/XLSX from "Moje studium") is the primary,
  supported path.

## Usage

Install the package once from the repo root:

```bash
pip install ./mffkit            # add [dev] for tests, [xlsx] for XLSX import
```

```python
from mffkit.recodex import ReCodexClient, ReCodexConfig

with ReCodexClient(ReCodexConfig.from_env()) as client:
    me = client.get_user("<uuid>")
    assignments = client.list_assignments("<instance-uuid>")
```

```python
from mffkit.sis import parse_csv, SisConfig

grades, provenance = parse_csv("moje_studium.csv")
assert SisConfig.from_env().automation_allowed is False  # default-off
```

```python
from mffkit.owl import OwlClient, OwlConfig

with OwlClient(OwlConfig.from_env()) as client:
    snapshot = client.fetch_snapshot()  # courses → topics → posts
```

```python
from mffkit.selfscore import parse_selfscore_table

# text is a table the user pasted/exported — no fetch, no other rows retained
result = parse_selfscore_table(text, identity="mforgo")
for row in result.rows:
    print(row.problem_id or row.node_id, row.points, row.evidence)
```

```python
from mffkit.calc import calculate, ScholarshipRequest  # see tests for schema
```

## Development

- Test: `python -m pytest -q` (from this directory). Currently **115 tests**
  green (24 calc + 10 sis + 12 course sources + 8 selfscore + 25 recodex + 36 owl).
- Dev extra: `pip install -e ".[dev]"` (pytest, pytest-httpx).
- XLSX import extra: `pip install -e ".[xlsx]"` (openpyxl).
- No real network calls in tests — ReCodEx HTTP is mocked with
  `pytest-httpx`; SIS parsers run on in-memory fixtures and OWL parser/client
  tests use captured HTML fixtures with `httpx.MockTransport`.

## Ethics & Terms of Service (SIS)

- SIS automation is **disabled by default** and behind feature flags.
- No CAS credential automation is implemented.
- Manual import (CSV/JSON/XLSX) is the supported and recommended path.
- If you enable automation, verify compliance with your institution's Terms of Service and applicable policies.
- Use read-only/sanctioned APIs where available (e.g., ReCodEx).
