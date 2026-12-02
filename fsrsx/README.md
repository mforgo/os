# fsrsx

**Purpose:** Improved FSRS engine for AcademicOS: FSRS-6 scheduling core,
interleaving/session planner, reaction-time metrics, parameter optimizer, and
Python bindings (design [02-fsrs-engine.md](../design/02-fsrs-engine.md)).

**Current status:** `fsrsx-core` (FSRS-6 scheduler, interleaver, session
planner, RT metrics, optimizer) and `fsrsx-py` (PyO3 module `fsrsx`) are
implemented. WASM/TypeScript bindings remain planned. Extensions are
experimental and opt-in; the scheduler defaults reproduce fsrs-rs reference
behaviour exactly.

**Design docs:** See [../design/02-fsrs-engine.md](../design/02-fsrs-engine.md)
for the specification and
[docs/reference-parity.md](docs/reference-parity.md) for the vendored
reference commit and parity tolerances.

## Layout

- `crates/core` — `fsrsx-core`: zero-dependency Rust scheduler core
  (`Fsrs6Scheduler`, `SchedulerConfig`), `SessionPlanner`, `SiblingInterleaver`,
  `RtMetrics`, `Optimizer`, plus property/parity/planner/interleave/RT tests.
- `crates/py` — `fsrsx-py`: PyO3 bindings (imported as `fsrsx`) and
  `smoke_test.py`. See [crates/py/README.md](crates/py/README.md).

## Python quickstart

Build and install the bindings from the repo root (Rust ≥ 1.88; maturin build
isolation is handled by pip):

```bash
pip install ./fsrsx/crates/py
cargo test --manifest-path fsrsx/Cargo.toml   # optional: core test suite
```

```python
from fsrsx import CardState, Scheduler

scheduler = Scheduler()  # desired_retention=0.9, enable_short_term=True
card = CardState(state="new")
outcomes = scheduler.schedule(card, now_ms=1_700_000_000_000)
reviewed = scheduler.review(card, rating=3, delta_t_days=0.0, duration_ms=2500)
```

The original constructor remains valid:
`Scheduler(desired_retention=0.9, enable_short_term=True, params=None)`.
Optional **keyword-only** extension flags are additive (design §2.2/§2.6):

```python
scheduler = Scheduler(
    enable_rt=True,                 # RT metrics enabled (default rt_weight 0.15)
    rt_weight=0.2,                  # explicit value overrides that default
    interleave_with_siblings=True,  # spread sibling cards in a session
)
print(scheduler.fsrsx_flags())
# {'enable_rt': True, 'interleave_with_siblings': True, 'rt_weight': 0.2,
#  'enable_short_term': True}
```

`Scheduler.enable_rt`, `.interleave_with_siblings` and `.rt_weight` expose the
sanitized values as read-only properties. Core defaults keep every extension
OFF, so existing callers and the API's pure-Python fallback are unaffected.
`interleave_with_siblings` is acted on by the core session planner; RT data is
logging/metrics only and does not alter interval math.

The API's `AppConfig` reads `FSRSX_ENABLE_RT` and
`FSRSX_INTERLEAVE_WITH_SIBLINGS` and reports them through `GET /admin/config`;
`optimizer_task` uses those flags when building study plans.

## Development

- Build/test: `cargo test --manifest-path fsrsx/Cargo.toml` (from repo root) or
  `cargo test` here. A Rust toolchain is required; it is not part of the
  Python test suite.
- Python smoke test (after building/installing the extension):
  `python3 fsrsx/crates/py/smoke_test.py`.
- Feature flags (`enable_short_term`, `interleave_with_siblings`, `rt_weight`)
  live in `SchedulerConfig`; the core scheduler uses `enable_short_term`, the
  session planner uses `interleave_with_siblings`, and `rt_weight` feeds the
  experimental RT metrics layer.
