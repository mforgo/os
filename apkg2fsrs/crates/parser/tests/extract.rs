use apkg2fsrs_parser::fixtures::{FixtureOpts, FSRS_DATA_JSON};
use apkg2fsrs_parser::{extract_raw_bytes, fixtures as fx};

#[test]
fn raw_rows_read_from_real_zip_and_sqlite() {
    let bytes = fx::build_apkg("collection.anki21b", &FixtureOpts::default());
    let (format, raw) = extract_raw_bytes(&bytes).expect("extract");
    assert_eq!(format, apkg2fsrs_parser::CollectionFormat::Anki21b);

    let col = raw.col.as_ref().expect("col row");
    assert_eq!(col.ver, Some(11));
    assert_eq!(col.decks.as_deref().map(|d| d.contains("Default")), Some(true));
    assert_eq!(col.models.as_deref().map(|m| m.contains("Basic")), Some(true));

    assert_eq!(raw.notes.len(), 2);
    let note1 = raw.notes.iter().find(|n| n.id == fx::NOTE_1).unwrap();
    assert_eq!(note1.mid, Some(fx::MODEL_ID));
    assert_eq!(
        note1.flds.as_deref(),
        Some("Front of note one\u{1f}Back of note one")
    );

    assert_eq!(raw.cards.len(), 3);
    let card1 = raw.cards.iter().find(|c| c.id == fx::CARD_1).unwrap();
    assert_eq!(card1.nid, fx::NOTE_1);
    assert_eq!(card1.did, fx::DECK_ID);
    assert_eq!(card1.ctype, 2);
    assert_eq!(card1.factor, 2500);
    assert_eq!(card1.data.as_deref(), Some(FSRS_DATA_JSON));

    assert_eq!(raw.revlog.len(), 4);
    let learning = raw
        .revlog
        .iter()
        .find(|r| r.id == fx::REV_LEARNING)
        .unwrap();
    assert_eq!(learning.cid, fx::CARD_1);
    assert_eq!(learning.ease, 3);
    assert_eq!(learning.ivl, fx::NEGATIVE_IVL_MS);
    assert_eq!(learning.last_ivl, -600_000);
    assert_eq!(learning.time, 1_500);
    assert_eq!(learning.rtype, 0);

    assert!(raw.warnings.is_empty(), "no drift expected: {:?}", raw.warnings);
    assert!(raw.skipped.is_empty());
}

#[test]
fn legacy_decks_models_tables_read_when_present() {
    let bytes = fx::build_apkg(
        "collection.anki2",
        &FixtureOpts {
            legacy_tables: true,
            ..Default::default()
        },
    );
    let (_, raw) = extract_raw_bytes(&bytes).expect("extract");
    assert_eq!(
        raw.decks_table.get(&fx::DECK_ID).map(String::as_str),
        Some("Default (table)")
    );
    assert_eq!(
        raw.models_table.get(&fx::MODEL_ID).map(String::as_str),
        Some("Basic (table)")
    );
}

#[test]
fn legacy_tables_absent_by_default() {
    let bytes = fx::build_apkg("collection.anki2", &FixtureOpts::default());
    let (_, raw) = extract_raw_bytes(&bytes).expect("extract");
    assert!(raw.decks_table.is_empty());
    assert!(raw.models_table.is_empty());
}

#[test]
fn detection_priority_direct() {
    let multi = fx::build_apkg_multi(
        &["collection.anki2", "collection.anki21", "collection.anki21b"],
        &FixtureOpts::default(),
    );
    assert_eq!(
        apkg2fsrs_parser::detect_collection(&multi).unwrap(),
        apkg2fsrs_parser::CollectionFormat::Anki21b
    );

    let pair = fx::build_apkg_multi(
        &["collection.anki2", "collection.anki21"],
        &FixtureOpts::default(),
    );
    assert_eq!(
        apkg2fsrs_parser::detect_collection(&pair).unwrap(),
        apkg2fsrs_parser::CollectionFormat::Anki21
    );

    let single = fx::build_apkg("collection.anki2", &FixtureOpts::default());
    assert_eq!(
        apkg2fsrs_parser::detect_collection(&single).unwrap(),
        apkg2fsrs_parser::CollectionFormat::Anki2
    );
}

#[test]
fn orphan_rows_reported_at_read_level() {
    let bytes = fx::build_apkg(
        "collection.anki2",
        &FixtureOpts {
            orphan_card: true,
            ..Default::default()
        },
    );
    let (_, raw) = extract_raw_bytes(&bytes).expect("extract");
    assert_eq!(raw.cards.len(), 4, "read layer keeps orphan card row");
    assert!(raw.skipped.is_empty(), "read layer only drops broken keys");
}
