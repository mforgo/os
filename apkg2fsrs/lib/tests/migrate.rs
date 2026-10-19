//! Migration-path tests (design 03 §3.2): all three collection formats,
//! all three migration paths, plus guardrails and validation.

use apkg2fsrs::{
    inspect_bytes, migrate, validate_migration, Extraction, MigrationPath, MigrationResult,
};
use apkg2fsrs_parser::fixtures as fx;
use apkg2fsrs_parser::fixtures::{FixtureOpts, Sm2Card};

const FORMATS: [&str; 3] = ["collection.anki2", "collection.anki21", "collection.anki21b"];

fn migration(fmt: &str, mut opts: FixtureOpts) -> (Extraction, MigrationResult) {
    if fmt.ends_with("21b") {
        opts.col_ver = 18;
    }
    let bytes = fx::build_apkg(fmt, &opts);
    let extraction = inspect_bytes(&bytes, "fixture.apkg").expect("inspect");
    let result = migrate(&extraction);
    (extraction, result)
}

fn card(result: &MigrationResult, id: i64) -> &apkg2fsrs::MigratedCard {
    result
        .cards
        .iter()
        .find(|c| c.card_id == id)
        .expect("migrated card present")
}

#[test]
fn path1_fsrs_state_shortcut_all_formats() {
    for fmt in FORMATS {
        let (_, result) = migration(fmt, FixtureOpts::default());
        let paths = result.report.migration_paths.expect("paths recorded");
        assert_eq!(paths.fsrs_state, 1, "{fmt}: one shortcut card");
        assert_eq!(paths.sm2, 0, "{fmt}");
        assert_eq!(paths.replay, 2, "{fmt}: two replay cards");
        assert_eq!(paths.total(), result.cards.len(), "{fmt}");

        let c1 = card(&result, fx::CARD_1);
        assert_eq!(c1.path, MigrationPath::FsrsState, "{fmt}");
        assert!((c1.state.difficulty - 6.25).abs() < 1e-9, "{fmt}");
        assert!((c1.state.stability - 12.5).abs() < 1e-9, "{fmt}");
        assert_eq!(c1.state.state, 1, "{fmt}: Anki Review(2) -> design Review(1)");
        assert_eq!(c1.state.lapses, 1, "{fmt}");
        assert_eq!(c1.state.reps, 7, "{fmt}");
        let expected_ms = 1_600_000_000_000 + 19_800 * 86_400_000;
        assert_eq!(c1.state.last_review, expected_ms, "{fmt}");

        assert!(validate_migration(&result).is_empty(), "{fmt}");
    }
}

#[test]
fn path2_sm2_conversion_all_formats() {
    let opts = FixtureOpts {
        fsrs_state: false,
        card1_sm2: Some(Sm2Card {
            ctype: 2,
            ivl: 30,
            factor: 2500,
            reps: 10,
            lapses: 2,
        }),
        ..Default::default()
    };
    for fmt in FORMATS {
        let (_, result) = migration(fmt, opts.clone());
        let paths = result.report.migration_paths.expect("paths recorded");
        assert_eq!(paths.sm2, 1, "{fmt}: one SM-2 card");
        assert_eq!(paths.replay, 2, "{fmt}");

        let c1 = card(&result, fx::CARD_1);
        assert_eq!(c1.path, MigrationPath::Sm2, "{fmt}");
        assert!(
            c1.state.stability > 0.0 && c1.state.stability <= 36500.0,
            "{fmt}: stability {}",
            c1.state.stability
        );
        assert!(
            (1.0..=10.0).contains(&c1.state.difficulty),
            "{fmt}: difficulty {}",
            c1.state.difficulty
        );
        assert_eq!(c1.state.lapses, 2, "{fmt}");
        assert_eq!(c1.state.reps, 10, "{fmt}");
        assert_eq!(c1.state.last_review, fx::REV_REVIEW, "{fmt}");

        assert!(validate_migration(&result).is_empty(), "{fmt}");
    }
}

#[test]
fn path2_guardrail_skips_corrupt_factor() {
    let opts = FixtureOpts {
        fsrs_state: false,
        card1_sm2: Some(Sm2Card {
            ctype: 2,
            ivl: 30,
            factor: 0,
            reps: 10,
            lapses: 2,
        }),
        ..Default::default()
    };
    let (_, result) = migration("collection.anki2", opts);
    let paths = result.report.migration_paths.expect("paths recorded");
    assert_eq!(paths.sm2, 0, "corrupt factor must not be SM-2 migrated");
    assert_eq!(paths.replay, 3, "falls back to replay");

    let c1 = card(&result, fx::CARD_1);
    assert_eq!(c1.path, MigrationPath::Replay);
    assert!(
        result
            .report
            .warnings
            .iter()
            .any(|w| w.contains("SM-2 factor")),
        "corrupt factor warned: {:?}",
        result.report.warnings
    );
    assert!(validate_migration(&result).is_empty());
}

#[test]
fn path2_guardrail_skips_corrupt_interval() {
    let opts = FixtureOpts {
        fsrs_state: false,
        card1_sm2: Some(Sm2Card {
            ctype: 2,
            ivl: 99_999,
            factor: 2500,
            reps: 10,
            lapses: 0,
        }),
        ..Default::default()
    };
    let (_, result) = migration("collection.anki2", opts);
    let paths = result.report.migration_paths.expect("paths recorded");
    assert_eq!(paths.sm2, 0);
    assert_eq!(card(&result, fx::CARD_1).path, MigrationPath::Replay);
}

#[test]
fn path3_replay_all_formats_and_deterministic() {
    for fmt in FORMATS {
        let (_, result) = migration(fmt, FixtureOpts { fsrs_state: false, ..Default::default() });
        let paths = result.report.migration_paths.expect("paths recorded");
        assert_eq!(paths.replay, 3, "{fmt}: no shortcut, all replayed");
        assert_eq!(paths.fsrs_state, 0, "{fmt}");

        for c in &result.cards {
            assert_eq!(c.path, MigrationPath::Replay, "{fmt}");
            assert!(c.state.stability > 0.0, "{fmt}: replayed stability");
            assert_eq!(
                result
                    .reviews
                    .iter()
                    .filter(|r| r.card_id == c.card_id)
                    .map(|r| r.review_time)
                    .max(),
                Some(c.state.last_review),
                "{fmt}: last_review is the final replayed review"
            );
        }
        assert!(validate_migration(&result).is_empty(), "{fmt}");

        let (_, again) = migration(fmt, FixtureOpts { fsrs_state: false, ..Default::default() });
        assert_eq!(result.cards, again.cards, "{fmt}: replay is deterministic");
    }
}

#[test]
fn new_path_when_no_state_and_no_reviews() {
    let opts = FixtureOpts {
        fsrs_state: false,
        include_reviews: false,
        ..Default::default()
    };
    let (_, result) = migration("collection.anki2", opts);
    let paths = result.report.migration_paths.expect("paths recorded");
    assert_eq!(paths.new, 3);
    assert_eq!(paths.total(), 3);
    for c in &result.cards {
        assert_eq!(c.path, MigrationPath::New);
        assert_eq!(c.state.stability, 0.0);
        assert_eq!(c.state.state, 0);
    }
    assert!(validate_migration(&result).is_empty());
}

#[test]
fn validation_flags_inconsistent_path_counts() {
    let (_, mut result) = migration("collection.anki2", FixtureOpts::default());
    result.report.migration_paths = Some(Default::default());
    let errors = validate_migration(&result);
    assert!(
        errors.iter().any(|e| e.contains("path counts total")),
        "errors: {errors:?}"
    );
}
