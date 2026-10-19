# 2. Improved FSRS Engine (fsrsx)

## 2.1 Design Goal

Build an **improved** FSRS implementation (not just a wrapper). Focus: measurable gains in learning efficiency while keeping predictions interpretable. Must support migration from Anki FSRS (defaults) and from SM-2.

## 2.2 Core Model (extensions)

Start from FSRS-6/7 family semantics (reference: open-spaced-repetition/fsrs-rs). Planned extensions:

| Extension | Purpose | Status |
|---|---|---|
| Reaction-time model | Incorporate answer duration (revlog.time) into retrievability/confidence signals and optionally into stability updates (with clipping/guards). | Planned |
| Sibling-aware scheduling | Respect "same note" siblings (cards sharing nid) to avoid back-to-back reviews; interleaving window + cooldown. | Planned (inspired by fsrs4anki-helper disperse siblings) |
| Session planner | Build a daily/session queue (by priority: due, learning, relearning, siblings-resolved) with easy-day/load balancing knobs. | New |
| Cost-based optimizer | Extend parameter fitting with cost model (time, lapses) and guardrails (refuse worse fit vs incumbent). | Planned |
| Short-term handling | Keep `enable_short_term` semantics; allow disabling if sub-day not needed. | Planned |

All extensions must be **feature-flagged** (e.g. `FSRSX_ENABLE_RT=true`) and default to safe behavior matching reference on first import.

## 2.3 Data Schema (fsrsx internal)

Core types:

```rust
#[derive(Debug, Clone)]
pub struct CardState {
  pub stability: f64,
  pub difficulty: f64,
  pub retrievability: f64, // optional
  pub last_review: i64,     // epoch ms or days index
  pub lapses: u32,
  pub reps: u32,
  pub state: CardStateKind, // New/Learning/Review/Relearning
}
```

Review log (normalized):
```rust
pub struct Review {
  pub card_id: i64,
  pub review_time: i64,      // epoch ms (from revlog.id)
  pub delta_t_days: f64,     // elapsed days
  pub rating: u8,            // 1-4 (Again/Hard/Good/Easy)
  pub review_state: u8,      // 0 New,1 Review,2 Relearning,3 Learning
  pub duration_ms: i32,      // revlog.time (reaction time)
  pub sibling_key: Option<String>, // nid-based for interleaving
}
```

Parameters: `[f64; 21]` (FSRS-6 style) with bounds checking (clamp to py-fsrs/fsrs-rs bounds). Versioned (`params_version`, `trained_at`, `n_reviews`).

## 2.4 Scheduler API (Rust core)

```rust
pub trait Scheduler {
  fn schedule(&self, card: &CardState, now: i64) -> SchedulingResult;
  fn review(&self, card: &CardState, review: ReviewInput) -> CardState; // returns new state
  fn memory_state_from_sm2(&self, ease: f32, interval: i32, lapses: u32) -> Option<CardState>;
}
```

`ReviewInput` includes `rating`, `delta_t_days`, `duration_ms`, `same_day`. Extensions read flags: `interleave_with_siblings`, `rt_weight`.

## 2.5 Interleaving & Session Planner

- **Sibling key**: derive from note id (`nid`) to group related cards.
- **Cooldown**: minimum gap (e.g. 15–30 min equivalent in queue position, or next occurrence after N other cards) between siblings in the same session.
- **Load balancing**: easy-day adjustment (reduce new cards on high lapse days), spread reviews.
- **Session**: build queue by `(priority, stability, last_seen, sibling_cooldown)`; deterministic tie-breakers; respect max reviews per session.

Implementation: keep per-session sibling last-seen index/timestamp; when selecting next card, skip if sibling seen < cooldown_count ago.

## 2.6 Reaction-Time Model (design intent)

Hypotheses (testable):
- Very short/very long durations correlate with retrieval quality; outliers clipped (p95).
- `rt_weight` modulates stability update conservatively (small effect initially), only applied when `duration_ms >= 0` and sample size sufficient.
- Never override hard constraints (lapses always reduce stability). Feature-flagged.

Metrics to validate: log-loss/retrievability calibration, retention in simulation.

## 2.7 Optimizer (cost-based)

Input: `Vec<Review>` (all reviews for user). Steps:
1. Replay to get training sequences.
2. Fit parameters with analytic gradients (inspired by fsrs-rs) — prefer no PyTorch in shipped optimizer (smaller footprint).
3. Cost model: combine `lapses`, `total_time_ms`, `intervals` (e.g. weighted sum) — configurable.
4. Guardrails: if `cost(new) >= cost(incumbent) * (1 + eps)` (e.g. 1% tolerance), reject and keep incumbent; require minimum review count (e.g. 400 review-state reviews for full fit).
5. Output: params + metadata (`n_reviews`, `cost_before/after`, `trained_at`, `version`).

## 2.8 Migration from Anki

- Detect source: if `fsrsState` present (schema >=18, Anki FSRS) → direct mapping per card (preferred, avoids replay). Preserve per-card state verbatim where possible.
- Else SM-2 era: use `memory_state_from_sm2(ease*1000 or ease, ivl, lapses)` per fsrs-rs approach.
- Validate: checksum card counts + review counts; log migration report.

## 2.9 Package Layout

```
fsrsx/
├── crates/core/      # Rust core (scheduler, optimizer, interleaving)
├── crates/py/        # PyO3 bindings (fsrsx-py)
├── crates/ts/        # wasm bindings (optional)
├── python/           # thin Python facade if needed
└── docs/             # algorithm notes, validation
```

## 2.10 Testing Strategy

- Unit tests vs reference fixtures (fsrs-rs/ts-fsrs cases)
- Property tests (clamping, monotonicity)
- Simulation harness: replay real review history, compare vs Anki FSRS baseline
- Migration tests with synthetic .apkg samples (fsrsState present/absent)
- Interleaving/sibling tests (deterministic)

## 2.11 OSS Considerations

`fsrsx` will be released as OSS (core + bindings) with clear docs, benchmark harness, migration guide, and explicit note that extensions are experimental until validated.