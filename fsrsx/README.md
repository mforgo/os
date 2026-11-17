# fsrsx

**Purpose:** Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. Core algorithm + bindings.

**Current status:** Phase 2 implemented — `fsrsx-core` (FSRS-6 scheduler, interleaving, reaction-time model, session planner, cost-based optimizer), PyO3 Python bindings, and the migration/benchmark guides are in place (69 tests green). WASM/TS bindings are not built yet.

**Design docs:** See [../design/02-fsrs-engine.md](../design/02-fsrs-engine.md) for detailed specification.

**Tech stack:** Rust (core), PyO3 (Python bindings); WASM/TS bindings planned

## Quick start

Build/install the Python bindings (see [crates/py/README.md](crates/py/README.md)
for maturin and the no-maturin fallback), then schedule and review a card:

```python
import fsrsx

sched = fsrsx.Scheduler(desired_retention=0.9, enable_short_term=True)
card = fsrsx.CardState()                        # a brand-new card
plan = sched.schedule(card, 1_700_000_000_000)  # epoch milliseconds
print(plan["good"]["interval_days"])            # preview: again / hard / good / easy

# Record an actual review (rating 1=again … 4=easy); cards are immutable.
card = sched.review(card, rating=3, delta_t_days=0.0, duration_ms=-1)
print(card.state, card.reps)                    # "review", 1
```

The Rust core (`fsrsx-core`) has zero runtime dependencies; see
[crates/core](crates/core) and the
[Python API sketch](crates/py/README.md#api-sketch) for the full surface
(interleaving, reaction-time model, session planner, optimizer).

## Development

- Build/test: `cargo test --manifest-path fsrsx/Cargo.toml` (from repo root) or `cargo test` here.
- Core crate lives in `crates/core` (`fsrsx-core`); zero runtime dependencies.
- Reference parity against open-spaced-repetition/fsrs-rs is documented in [docs/reference-parity.md](docs/reference-parity.md).
- Feature flags (`enable_short_term`, `interleave_with_siblings`, `rt_weight`) are declared in `SchedulerConfig`; short-term scheduling, interleaving and reaction-time weighting are implemented in `crates/core`.