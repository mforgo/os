use apkg2fsrs::fsrs_state::FsrsShortcut;
use apkg2fsrs::{inspect_bytes, parse_card_fsrs_state, Extraction};
use apkg2fsrs_parser::fixtures as fx;
use apkg2fsrs_parser::fixtures::{FixtureOpts, TempFixture};

fn inspect_named(name: &str, opts: &FixtureOpts) -> Extraction {
    let bytes = fx::build_apkg(name, opts);
    inspect_bytes(&bytes, "fixture.apkg").expect("inspect fixture")
}

fn inspect_default() -> Extraction {
    inspect_named("collection.anki2", &FixtureOpts::default())
}

#[test]
fn format_anki2_detected_with_full_counts() {
    let ext = inspect_default();
    let r = &ext.report;
    assert_eq!(r.source.collection_format, "collection.anki2");
    assert_eq!(r.schema_version, apkg2fsrs::SCHEMA_VERSION);
    assert_eq!(r.counts.cards, 3);
    assert_eq!(r.counts.notes, 2);
    assert_eq!(r.counts.reviews, 4);
    assert_eq!(r.counts.skipped_cards, 0);
    assert_eq!(r.counts.skipped_reviews, 0);
    assert_eq!(r.counts.cards_with_fsrs_state, 1);
    assert!((r.shortcut_used_percent - 100.0 / 3.0).abs() < 1e-9);
    assert_eq!(r.source.col_ver, Some(11));
    assert!(r.skipped.is_empty());
}

#[test]
fn format_anki21_detected() {
    let ext = inspect_named("collection.anki21", &FixtureOpts::default());
    assert_eq!(ext.report.source.collection_format, "collection.anki21");
    assert_eq!(ext.report.counts.reviews, 4);
}

#[test]
fn format_anki21b_zstd_detected() {
    let opts = FixtureOpts {
        col_ver: 18,
        ..Default::default()
    };
    let ext = inspect_named("collection.anki21b", &opts);
    assert_eq!(ext.report.source.collection_format, "collection.anki21b");
    assert_eq!(ext.report.source.col_ver, Some(18));
    assert_eq!(ext.report.counts.cards, 3);
    assert_eq!(ext.report.counts.reviews, 4);
}

#[test]
fn detection_priority_21b_beats_21_and_2() {
    let bytes = fx::build_apkg_multi(
        &["collection.anki2", "collection.anki21", "collection.anki21b"],
        &FixtureOpts::default(),
    );
    let ext = inspect_bytes(&bytes, "multi.apkg").expect("inspect");
    assert_eq!(ext.report.source.collection_format, "collection.anki21b");
}

#[test]
fn detection_priority_21_beats_2() {
    let bytes = fx::build_apkg_multi(
        &["collection.anki2", "collection.anki21"],
        &FixtureOpts::default(),
    );
    let ext = inspect_bytes(&bytes, "multi.apkg").expect("inspect");
    assert_eq!(ext.report.source.collection_format, "collection.anki21");
}

#[test]
fn revlog_mapping_covers_all_types_and_negative_ivl() {
    let ext = inspect_default();
    let by_time = |t: i64| ext.reviews.iter().find(|r| r.review_time == t).unwrap();

    let learning = by_time(fx::REV_LEARNING);
    assert_eq!(learning.card_id, fx::CARD_1);
    assert_eq!(learning.rating, 3);
    assert_eq!(learning.review_state, 3, "Anki type 0 → Learning(3)");
    let expected_days = fx::NEGATIVE_IVL_MS.unsigned_abs() as f64 / 86_400_000.0;
    assert!(
        (learning.delta_t_days - expected_days).abs() < 1e-12,
        "negative ivl {} ms → fractional days, got {}",
        fx::NEGATIVE_IVL_MS,
        learning.delta_t_days
    );
    assert_eq!(learning.duration_ms, 1_500);

    let review = by_time(fx::REV_REVIEW);
    assert_eq!(review.review_state, 1, "Anki type 1 → Review(1)");
    assert_eq!(review.delta_t_days, 1.0);
    assert_eq!(review.rating, 4);
    assert_eq!(review.duration_ms, 2_300);

    let relearn = by_time(fx::REV_RELEARN);
    assert_eq!(relearn.review_state, 2, "Anki type 2 → Relearning(2)");
    let relearn_days = 600_000.0 / 86_400_000.0;
    assert!((relearn.delta_t_days - relearn_days).abs() < 1e-12);

    let cram = by_time(fx::REV_CRAM);
    assert_eq!(cram.review_state, 1, "Anki type 3 → Review(1)");
    assert_eq!(cram.delta_t_days, 3.0);
    assert!(
        ext.report
            .warnings
            .iter()
            .any(|w| w.contains("filtered/cram")),
        "cram mapping must be warned: {:?}",
        ext.report.warnings
    );

    let sorted_ok = ext
        .reviews
        .windows(2)
        .all(|w| (w[0].card_id, w[0].review_time) <= (w[1].card_id, w[1].review_time));
    assert!(sorted_ok, "reviews must be sorted by (card_id, review_time)");
}

#[test]
fn sibling_key_derived_from_note_id() {
    let ext = inspect_default();
    let card = |id: i64| ext.cards.iter().find(|c| c.card_id == id).unwrap();

    let c1 = card(fx::CARD_1);
    let c2 = card(fx::CARD_2);
    let c3 = card(fx::CARD_3);
    assert_eq!(c1.sibling_key, format!("nid:{}", fx::NOTE_1));
    assert_eq!(c1.sibling_key, c2.sibling_key, "same note → same key");
    assert_eq!(c3.sibling_key, format!("nid:{}", fx::NOTE_2));
    assert_ne!(c1.sibling_key, c3.sibling_key);

    for r in &ext.reviews {
        let src = card(r.card_id);
        assert_eq!(r.sibling_key.as_deref(), Some(src.sibling_key.as_str()));
    }
}

#[test]
fn fsrs_state_shortcut_present_and_absent() {
    let present = inspect_named(
        "collection.anki2",
        &FixtureOpts {
            fsrs_state: true,
            ..Default::default()
        },
    );
    let c1 = present
        .cards
        .iter()
        .find(|c| c.card_id == fx::CARD_1)
        .unwrap();
    let s = c1.fsrs_state.as_ref().expect("shortcut extracted");
    assert_eq!(s.stability, Some(12.5));
    assert_eq!(s.difficulty, Some(6.25));
    assert_eq!(s.state, Some(2));
    assert_eq!(s.lapses, Some(1));
    assert_eq!(s.reps, Some(7));
    assert_eq!(s.last_review, Some(19_800));
    assert_eq!(present.report.counts.cards_with_fsrs_state, 1);
    assert!(present.report.shortcut_used_percent > 0.0);

    let absent = inspect_named(
        "collection.anki2",
        &FixtureOpts {
            fsrs_state: false,
            ..Default::default()
        },
    );
    assert_eq!(absent.report.counts.cards_with_fsrs_state, 0);
    assert_eq!(absent.report.shortcut_used_percent, 0.0);
    assert!(absent.cards.iter().all(|c| c.fsrs_state.is_none()));
}

#[test]
fn unrecognized_fsrs_shape_warns_but_imports() {
    let bytes = fx::build_apkg(
        "collection.anki2",
        &FixtureOpts {
            card1_data: Some(r#"{"fsrs":{"unexpected":true}}"#.to_string()),
            ..Default::default()
        },
    );
    let ext = inspect_bytes(&bytes, "junk.apkg").expect("inspect still succeeds");
    assert_eq!(ext.report.counts.cards, 3);
    assert_eq!(ext.report.counts.cards_with_fsrs_state, 0);
    assert_eq!(ext.report.shortcut_used_percent, 0.0);
    assert!(ext
        .report
        .warnings
        .iter()
        .any(|w| w.contains("fsrsState") && w.contains("cards")));
}

#[test]
fn orphan_card_and_review_skipped_with_reasons() {
    let bytes = fx::build_apkg(
        "collection.anki2",
        &FixtureOpts {
            orphan_card: true,
            ..Default::default()
        },
    );
    let ext = inspect_bytes(&bytes, "orphan.apkg").expect("inspect");
    let r = &ext.report;
    assert_eq!(r.counts.cards, 3, "orphan card is skipped, not counted");
    assert_eq!(r.counts.reviews, 4, "orphan review is skipped");
    assert_eq!(r.counts.skipped_cards, 1);
    assert_eq!(r.counts.skipped_reviews, 1);

    let card_skip = r
        .skipped
        .iter()
        .find(|s| s.kind == "card")
        .expect("card skip recorded");
    assert_eq!(card_skip.id, Some(fx::ORPHAN_CARD));
    assert!(card_skip.reason.contains("note 999 not found"));

    let review_skip = r
        .skipped
        .iter()
        .find(|s| s.kind == "review")
        .expect("review skip recorded");
    assert_eq!(review_skip.id, Some(fx::REV_ORPHAN));
    assert!(review_skip.reason.contains("was skipped"));
}

#[test]
fn deck_and_model_resolution_from_col_json() {
    let ext = inspect_default();
    assert!(ext.cards.iter().all(|c| c.deck.as_deref() == Some("Default")));
    let nt = ext
        .report
        .note_types
        .iter()
        .find(|n| n.id == fx::MODEL_ID)
        .expect("model reported");
    assert_eq!(nt.name.as_deref(), Some("Basic"));
    assert_eq!(nt.fields, vec!["Front".to_string(), "Back".to_string()]);
}

#[test]
fn legacy_tables_override_col_json() {
    let bytes = fx::build_apkg(
        "collection.anki2",
        &FixtureOpts {
            legacy_tables: true,
            ..Default::default()
        },
    );
    let ext = inspect_bytes(&bytes, "legacy.apkg").expect("inspect");
    assert!(ext.cards.iter().all(|c| c.deck.as_deref() == Some("Default (table)")));
    assert_eq!(ext.report.note_types[0].name.as_deref(), Some("Basic (table)"));
}

#[test]
fn checksum_is_sha256_of_input_bytes() {
    use sha2::Digest;
    let bytes = fx::build_apkg("collection.anki21b", &FixtureOpts::default());
    let expected = {
        let d = sha2::Sha256::digest(&bytes);
        d.iter().map(|b| format!("{b:02x}")).collect::<String>()
    };
    let ext = inspect_bytes(&bytes, "checksum.apkg").expect("inspect");
    assert_eq!(ext.report.source.checksum_sha256, expected);
    assert_eq!(expected.len(), 64);
}

#[test]
fn corrupt_zip_rejected() {
    let err = inspect_bytes(b"not a zip at all", "junk.apkg").unwrap_err();
    assert_eq!(err.code(), "not_zip");
}

#[test]
fn zip_without_collection_rejected() {
    let bytes = fx::build_zip_without_collection();
    let err = inspect_bytes(&bytes, "noc.apkg").unwrap_err();
    assert_eq!(err.code(), "no_collection_file");
}

#[test]
fn garbage_collection_bytes_rejected() {
    let bytes = fx::build_apkg_with_garbage_collection();
    let err = inspect_bytes(&bytes, "garbage.apkg").unwrap_err();
    assert_eq!(err.code(), "sqlite_open");
}

#[test]
fn empty_database_rejected_as_validation_failure() {
    let bytes = fx::build_apkg_with_empty_database();
    let err = inspect_bytes(&bytes, "empty.apkg").unwrap_err();
    assert_eq!(err.code(), "missing_table");
}

#[test]
fn report_is_json_serializable_with_schema_version() {
    let ext = inspect_default();
    let json = serde_json::to_value(&ext.report).expect("report serializes");
    assert_eq!(json["schema_version"], 1);
    assert!(json["counts"]["reviews"].is_number());
    assert!(json["source"]["checksum_sha256"].is_string());
    assert!(json["shortcut_used_percent"].is_number());
    let round: apkg2fsrs::MigrationReport =
        serde_json::from_value(json).expect("report deserializes");
    assert_eq!(round, ext.report);
}

#[test]
fn temp_fixture_files_are_cleaned_up() {
    let path;
    {
        let tmp = TempFixture::write(b"zip-bytes", ".apkg");
        path = tmp.path().to_path_buf();
        assert!(path.exists());
    }
    assert!(!path.exists());
}

#[test]
fn parse_card_fsrs_state_smoke() {
    assert!(matches!(
        parse_card_fsrs_state(Some(fx::FSRS_DATA_JSON)),
        FsrsShortcut::Used(_)
    ));
}
