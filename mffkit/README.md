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
from mffkit.calc import calculate, ScholarshipRequest  # see tests for schema
```

## Development

- Test: `python -m pytest -q` (from this directory). Currently **57 tests**
  green (24 calc + 10 sis + 23 recodex).
- Dev extra: `pip install -e ".[dev]"` (pytest, pytest-httpx).
- XLSX import extra: `pip install -e ".[xlsx]"` (openpyxl).
- No real network calls in tests — ReCodEx HTTP is mocked with
  `pytest-httpx`; SIS parsers run on in-memory fixtures.


## Ethics & Terms of Service (SIS)

- SIS automation is **disabled by default** and behind feature flags.
- No CAS credential automation is implemented.
- Manual import (CSV/JSON/XLSX) is the supported and recommended path.
- If you enable automation, verify compliance with your institution's Terms of Service and applicable policies.
- Use read-only/sanctioned APIs where available (e.g., ReCodEx).
git -C /home/mf/mffuk/os add mffkit/README.md && git commit -m "mffkit: expand README with quickstart" 2>&1 | tail -2