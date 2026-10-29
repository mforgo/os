# fsrsx

**Purpose:** Improved FSRS engine: core scheduling, reaction-time model, interleaving, session planner, optimizer. Core algorithm + bindings.

**Current status:** Phase 2 — `fsrsx-core` (FSRS-6 scheduler) implemented; bindings and extensions pending

**Design docs:** See [../design/02-fsrs-engine.md](../design/02-fsrs-engine.md) for detailed specification.

**Planned tech stack:** Rust (core), PyO3 (Python bindings), WASM/TS (TypeScript bindings)

## Development

- Build/test: `cargo test --manifest-path fsrsx/Cargo.toml` (from repo root) or `cargo test` here.
- Core crate lives in `crates/core` (`fsrsx-core`); zero runtime dependencies.
- Reference parity against open-spaced-repetition/fsrs-rs is documented in [docs/reference-parity.md](docs/reference-parity.md).
- Feature flags (`enable_short_term`, `interleave_with_siblings`, `rt_weight`) are declared in `SchedulerConfig`; only `enable_short_term` is active — extensions land in later waves.
git -C /home/mf/mffuk/os add fsrsx/README.md && git commit -m "fsrsx: expand README with quickstart" 2>&1 | tail -2