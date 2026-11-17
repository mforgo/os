# fsrsx

**Purpose:** Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. Core algorithm + bindings.

**Current status:** Phase 2 implemented — `fsrsx-core` (FSRS-6 scheduler, interleaving, reaction-time model, session planner, cost-based optimizer), PyO3 Python bindings, and the migration/benchmark guides are in place (69 tests green). WASM/TS bindings are not built yet.

**Design docs:** See [../design/02-fsrs-engine.md](../design/02-fsrs-engine.md) for detailed specification.

**Tech stack:** Rust (core), PyO3 (Python bindings); WASM/TS bindings planned

## Development

- Build/test: `cargo test --manifest-path fsrsx/Cargo.toml` (from repo root) or `cargo test` here.
- Core crate lives in `crates/core` (`fsrsx-core`); zero runtime dependencies.
- Reference parity against open-spaced-repetition/fsrs-rs is documented in [docs/reference-parity.md](docs/reference-parity.md).
- Feature flags (`enable_short_term`, `interleave_with_siblings`, `rt_weight`) are declared in `SchedulerConfig`; short-term scheduling, interleaving and reaction-time weighting are implemented in `crates/core`.