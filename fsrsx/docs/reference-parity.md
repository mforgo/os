# Reference parity (fsrs-rs)

fsrsx-core's FSRS-6 implementation is validated against vectors generated from
the reference implementation **open-spaced-repetition/fsrs-rs**.

## Source

- Repository: <https://github.com/open-spaced-repetition/fsrs-rs>
- Vendored commit: `0a5737406a0c5c7a5259b144738cbe4a0b649d76` (main, 2026-10-09)
- Reference version in `Cargo.toml` at that commit: `fsrs 6.6.2`
- Vector generator: a throwaway crate calling the reference public API
  (`FSRS::new`, `next_states_with_elapsed_days`, `historical_memory_states`,
  `current_retrievability`, `memory_state_from_sm2`); output vendored at
  `crates/core/tests/data/fsrs-vectors.json`.
- Parameters: `FSRS6_DEFAULT_PARAMETERS` (21 values, FSRS-6), decay `0.1542`.

## Coverage

| Vector set | What it pins down | Reference API |
|---|---|---|
| `next_states` (grid: 14 memory states incl. new × 15 elapsed times × 7 retentions) | stability, difficulty, fractional interval for all 4 ratings | `next_states_with_elapsed_days` |
| `histories` (21 sequences incl. same-day chains, lapses, one 60-review LCG history) | state after every review in a replayed history + final retrievability | `historical_memory_states` |
| `forgetting_curve` (15 stabilities × 16 times) | R(t) power-law curve, rounding and S_MIN clamp | model `current_retrievability` |
| `sm2` (9 eases × 12 intervals × 3 retentions) | SM-2 → memory-state conversion | `memory_state_from_sm2` |
| `param_clipping` (8 adversarial parameter sets, incl. out-of-bounds and negative) | behavioral effect of parameter clamping on scheduling | `FSRS::new` + `next_states` |

## Tolerances

- All assertions: `|actual − expected| ≤ 1e-4 × (1 + |expected|)` for stability,
  difficulty and interval — catches any algorithmic drift; allows f32 last-bit
  noise across compilers (in practice the fsrsx port is bit-identical to the
  reference on the same platform because it mirrors the `f32` operation order
  of `model_v6.rs`).
- Default parameters: compared as `f32` (the reference ships them as `f32`;
  JSON round-trips through `f64`).

## Known intentional differences

- Non-finite parameters: fsrs-rs `FSRS::new` rejects them
  (`FSRSError::InvalidParameters`); fsrsx replaces each non-finite value with
  the corresponding default before clamping (never panics, per fsrsx API
  contract).
- `CardState.reps`/`lapses`/`state` lifecycle tracking and `last_review`
  bookkeeping are fsrsx-level concepts; fsrs-rs models memory state only.
- `enable_short_term = false` (fsrsx config flag, default `true` = reference):
  elapsed time is clamped to ≥ 1 day for state updates and intervals. The
  reference always uses the short-term formulas.
