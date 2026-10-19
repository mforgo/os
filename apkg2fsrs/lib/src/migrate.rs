//! Migration to FSRS memory state (design 03 §3.2 migration paths 1–3).
//!
//! Per-card cascade, first match wins:
//! 1. `fsrsState` shortcut present and usable → use it verbatim (no replay).
//! 2. SM-2-only card (Review state, sane factor/interval) →
//!    [`Scheduler::memory_state_from_sm2`].
//! 3. Any review history → deterministic full replay through
//!    [`Scheduler::review`].
//! 4. Nothing at all → stays a new card.
//!
//! All states are clamped into the scheduler's numeric bounds (design 03
//! §3.4 "reject obviously corrupt states (clamp, bounds checks)").

use std::collections::HashMap;
use std::path::Path;

use fsrsx_core::{
    CardState, CardStateKind, Fsrs6Scheduler, ReviewInput, Scheduler, D_MAX, D_MIN, S_MAX, S_MIN,
};

use crate::error::ApkgError;
use crate::inspect::{inspect, Extraction};
use crate::types::{
    ExtractedCard, FsrsState, MigrationPath, MigrationReport, MigratedCard, MigratedState,
    NormalizedReview, PathCounts, SCHEMA_VERSION,
};

const MS_PER_DAY: f64 = 86_400_000.0;
/// Fallback difficulty when the shortcut carries stability but no difficulty.
const DEFAULT_DIFFICULTY: f64 = 5.0;
/// Anki's own SM-2 ease-factor bounds (`cards.factor`, ×1000).
const ANKI_FACTOR_MIN: i64 = 1300;
const ANKI_FACTOR_MAX: i64 = 5000;
/// Anything above this is treated as corrupt rather than a real interval.
const MAX_SM2_IVL_DAYS: i64 = 36_500;
/// Timestamps at or above this are already epoch milliseconds.
const EPOCH_MS_THRESHOLD: i64 = 1_000_000_000_000;

/// Migration output: per-card FSRS state, the review log, and the report
/// with per-path counts filled in.
#[derive(Debug, Clone, serde::Serialize)]
pub struct MigrationResult {
    pub cards: Vec<MigratedCard>,
    pub reviews: Vec<NormalizedReview>,
    pub report: MigrationReport,
}

/// Versioned JSON envelope written by the `import` subcommand.
#[derive(Debug, Clone, serde::Serialize)]
pub struct ImportDocument<'a> {
    pub schema_version: u32,
    pub cards: &'a [MigratedCard],
    pub reviews: &'a [NormalizedReview],
    pub report: &'a MigrationReport,
}

impl<'a> ImportDocument<'a> {
    pub fn new(result: &'a MigrationResult) -> Self {
        Self {
            schema_version: SCHEMA_VERSION,
            cards: &result.cards,
            reviews: &result.reviews,
            report: &result.report,
        }
    }
}

/// Migrate a normalized extraction to final FSRS memory states.
pub fn migrate(extraction: &Extraction) -> MigrationResult {
    let scheduler = Fsrs6Scheduler::default();
    let mut warnings = extraction.report.warnings.clone();

    let last_reviews = last_review_by_card(&extraction.reviews);
    let by_card = reviews_by_card(&extraction.reviews);

    let mut paths = PathCounts::default();
    let mut cards = Vec::with_capacity(extraction.cards.len());

    for card in &extraction.cards {
        let reviews: &[NormalizedReview] = by_card
            .get(&card.card_id)
            .map(Vec::as_slice)
            .unwrap_or(&[]);
        let (state, path) = migrate_card(
            card,
            &scheduler,
            extraction.col_crt_secs,
            last_reviews.get(&card.card_id).copied(),
            reviews,
            &mut warnings,
        );
        match path {
            MigrationPath::FsrsState => paths.fsrs_state += 1,
            MigrationPath::Sm2 => paths.sm2 += 1,
            MigrationPath::Replay => paths.replay += 1,
            MigrationPath::New => paths.new += 1,
        }
        cards.push(MigratedCard {
            card_id: card.card_id,
            note_id: card.note_id,
            deck_id: card.deck_id,
            deck: card.deck.clone(),
            sibling_key: card.sibling_key.clone(),
            path,
            state,
        });
    }

    let mut report = extraction.report.clone();
    report.migration_paths = Some(paths);
    report.warnings = warnings;

    MigrationResult {
        cards,
        reviews: extraction.reviews.clone(),
        report,
    }
}

/// End-to-end `import`: inspect an `.apkg` on disk and migrate it.
pub fn import(path: &Path) -> Result<(Extraction, MigrationResult), ApkgError> {
    let extraction = inspect(path)?;
    let result = migrate(&extraction);
    Ok((extraction, result))
}

fn migrate_card(
    card: &ExtractedCard,
    scheduler: &Fsrs6Scheduler,
    col_crt_secs: Option<i64>,
    last_review_ms: Option<i64>,
    reviews: &[NormalizedReview],
    warnings: &mut Vec<String>,
) -> (MigratedState, MigrationPath) {
    if let Some(fsrs) = card.fsrs_state.as_ref() {
        if let Some(state) = state_from_fsrs(fsrs, card, col_crt_secs, warnings) {
            return (state, MigrationPath::FsrsState);
        }
    }
    if let Some(state) = state_from_sm2(card, scheduler, last_review_ms, warnings) {
        return (state, MigrationPath::Sm2);
    }
    if !reviews.is_empty() {
        return (replay_reviews(reviews, scheduler), MigrationPath::Replay);
    }
    (new_state(), MigrationPath::New)
}

fn state_from_fsrs(
    fsrs: &FsrsState,
    card: &ExtractedCard,
    col_crt_secs: Option<i64>,
    warnings: &mut Vec<String>,
) -> Option<MigratedState> {
    let stability = fsrs.stability.filter(|s| s.is_finite() && *s > 0.0)?;
    let difficulty = match fsrs.difficulty.filter(|d| d.is_finite()) {
        Some(d) => d,
        None => {
            push_warning(
                warnings,
                format!(
                    "card {}: fsrsState has stability but no difficulty, defaulting to {DEFAULT_DIFFICULTY}",
                    card.card_id
                ),
            );
            DEFAULT_DIFFICULTY
        }
    };
    let kind = fsrs
        .state
        .and_then(anki_kind)
        .unwrap_or(CardStateKind::Review);
    Some(MigratedState {
        difficulty: difficulty.clamp(D_MIN, D_MAX),
        stability: stability.clamp(S_MIN, S_MAX),
        state: kind.as_u8(),
        lapses: fsrs.lapses.unwrap_or(0),
        reps: fsrs.reps.unwrap_or(0),
        last_review: convert_last_review(fsrs.last_review, col_crt_secs),
    })
}

/// Anki's `fsrsState.state` numeric order (New=0, Learning=1, Review=2,
/// Relearning=3) — **not** the design §2.3 order used by [`CardStateKind::as_u8`].
fn anki_kind(state: u8) -> Option<CardStateKind> {
    match state {
        0 => Some(CardStateKind::New),
        1 => Some(CardStateKind::Learning),
        2 => Some(CardStateKind::Review),
        3 => Some(CardStateKind::Relearning),
        _ => None,
    }
}

fn state_from_sm2(
    card: &ExtractedCard,
    scheduler: &Fsrs6Scheduler,
    last_review_ms: Option<i64>,
    warnings: &mut Vec<String>,
) -> Option<MigratedState> {
    if anki_kind(card.state) != Some(CardStateKind::Review) {
        return None;
    }
    if card.ivl < 1 || card.ivl > MAX_SM2_IVL_DAYS {
        return None;
    }
    if !(ANKI_FACTOR_MIN..=ANKI_FACTOR_MAX).contains(&card.ease) {
        push_warning(
            warnings,
            format!(
                "card {}: SM-2 factor {} outside {ANKI_FACTOR_MIN}..={ANKI_FACTOR_MAX}, not used for SM-2 migration",
                card.card_id, card.ease
            ),
        );
        return None;
    }
    let ease = card.ease as f32 / 1000.0;
    let lapses = card.lapses.max(0) as u32;
    let sm2 = scheduler.memory_state_from_sm2(ease, card.ivl as i32, lapses)?;
    Some(MigratedState {
        difficulty: sm2.difficulty.clamp(D_MIN, D_MAX),
        stability: sm2.stability.clamp(S_MIN, S_MAX),
        state: sm2.state.as_u8(),
        lapses: sm2.lapses,
        reps: card.reps.max(0) as u32,
        last_review: last_review_ms.unwrap_or(0),
    })
}

fn replay_reviews(reviews: &[NormalizedReview], scheduler: &Fsrs6Scheduler) -> MigratedState {
    let mut state = CardState::new_card();
    for r in reviews {
        let input = ReviewInput {
            rating: r.rating,
            delta_t_days: r.delta_t_days,
            duration_ms: r.duration_ms,
            same_day: r.delta_t_days <= 0.0,
        };
        state = scheduler.review(&state, input);
    }
    MigratedState {
        difficulty: state.difficulty.clamp(D_MIN, D_MAX),
        stability: state.stability.clamp(S_MIN, S_MAX),
        state: state.state.as_u8(),
        lapses: state.lapses,
        reps: state.reps,
        last_review: reviews.last().map(|r| r.review_time).unwrap_or(0),
    }
}

fn new_state() -> MigratedState {
    let card = CardState::new_card();
    MigratedState {
        difficulty: card.difficulty,
        stability: card.stability,
        state: card.state.as_u8(),
        lapses: 0,
        reps: 0,
        last_review: 0,
    }
}

/// Anki's `fsrsState.last_review` is a day count relative to collection
/// creation in some releases and epoch ms in others; normalize to epoch ms.
fn convert_last_review(last_review: Option<i64>, col_crt_secs: Option<i64>) -> i64 {
    let Some(lr) = last_review else {
        return 0;
    };
    if lr >= EPOCH_MS_THRESHOLD {
        return lr;
    }
    match col_crt_secs {
        Some(crt) => crt
            .saturating_mul(1000)
            .saturating_add(lr.saturating_mul(MS_PER_DAY as i64)),
        None => 0,
    }
}

fn last_review_by_card(reviews: &[NormalizedReview]) -> HashMap<i64, i64> {
    let mut map = HashMap::new();
    for r in reviews {
        let entry = map.entry(r.card_id).or_insert(r.review_time);
        if r.review_time > *entry {
            *entry = r.review_time;
        }
    }
    map
}

fn reviews_by_card(reviews: &[NormalizedReview]) -> HashMap<i64, Vec<NormalizedReview>> {
    let mut map: HashMap<i64, Vec<NormalizedReview>> = HashMap::new();
    for r in reviews {
        map.entry(r.card_id).or_default().push(r.clone());
    }
    for list in map.values_mut() {
        list.sort_by_key(|r| r.review_time);
    }
    map
}

fn push_warning(warnings: &mut Vec<String>, message: String) {
    if !warnings.contains(&message) {
        warnings.push(message);
    }
}

/// Post-migration validation (design 03 §3.4). Returns one message per
/// problem; an empty vector means the migration is clean.
pub fn validate_migration(result: &MigrationResult) -> Vec<String> {
    let mut errors = Vec::new();

    let paths = result.report.migration_paths.unwrap_or_default();
    if paths.total() != result.cards.len() {
        errors.push(format!(
            "path counts total {} != {} migrated cards",
            paths.total(),
            result.cards.len()
        ));
    }
    if result.report.counts.cards > 0 && result.cards.is_empty() {
        errors.push("source has cards but migration produced none".to_string());
    }
    if result.report.source.checksum_sha256.len() != 64 {
        errors.push("source checksum is not a 64-char sha256".to_string());
    }

    for card in &result.cards {
        let state = &card.state;
        if !state.stability.is_finite() || !state.difficulty.is_finite() {
            errors.push(format!("card {}: non-finite memory state", card.card_id));
            continue;
        }
        if CardStateKind::from_u8(state.state).is_none() {
            errors.push(format!("card {}: state {} invalid", card.card_id, state.state));
        }
        if card.path == MigrationPath::New {
            continue;
        }
        if !(S_MIN..=S_MAX).contains(&state.stability) {
            errors.push(format!(
                "card {}: stability {} outside [{S_MIN}, {S_MAX}]",
                card.card_id, state.stability
            ));
        }
        if !(D_MIN..=D_MAX).contains(&state.difficulty) {
            errors.push(format!(
                "card {}: difficulty {} outside [{D_MIN}, {D_MAX}]",
                card.card_id, state.difficulty
            ));
        }
    }

    for r in &result.reviews {
        if !(1..=4).contains(&r.rating) {
            errors.push(format!(
                "review {}: rating {} outside 1..=4",
                r.review_time, r.rating
            ));
        }
        if !r.delta_t_days.is_finite() || r.delta_t_days < 0.0 {
            errors.push(format!(
                "review {}: delta_t_days {} invalid",
                r.review_time, r.delta_t_days
            ));
        }
    }

    errors
}
