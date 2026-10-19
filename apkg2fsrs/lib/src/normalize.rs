//! Raw → normalized conversion: revlog mapping, sibling keys, deck/model
//! resolution, report assembly (design 03 §3.2).
//!
//! ## revlog.type → review_state mapping
//!
//! Anki's `revlog.type` semantics (rslib: 0=learning, 1=review,
//! 2=relearning, 3=filtered/cram/early-review) are mapped onto the design
//! 02 §2.3 `review_state` encoding (0=New, 1=Review, 2=Relearning,
//! 3=Learning):
//!
//! | Anki revlog.type | meaning          | review_state        |
//! |------------------|------------------|---------------------|
//! | 0                | learning         | 3 (Learning)        |
//! | 1                | review           | 1 (Review)          |
//! | 2                | relearning       | 2 (Relearning)      |
//! | 3                | filtered/cram    | 1 (Review) + warning |
//! | anything else    | unknown/drift    | 1 (Review) + warning |
//!
//! New (0) never appears in revlog — reviews happen in learned states only.

use std::collections::HashMap;

use crate::fsrs_state::{parse_card_fsrs_state, FsrsShortcut};
use crate::types::{
    ExtractedCard, NoteTypeSummary, NormalizedReview, SkippedItem,
};
use apkg2fsrs_parser::{RawCard, RawCollection, RawNote};

const MS_PER_DAY: f64 = 86_400_000.0;

type IdNameMap = HashMap<i64, String>;
type IdFieldsMap = HashMap<i64, Vec<String>>;

pub struct Normalized {
    pub cards: Vec<ExtractedCard>,
    pub reviews: Vec<NormalizedReview>,
    pub skipped: Vec<SkippedItem>,
    pub warnings: Vec<String>,
    pub cards_with_fsrs_state: usize,
    pub note_types: Vec<NoteTypeSummary>,
}

pub fn normalize(raw: &RawCollection) -> Normalized {
    let mut skipped: Vec<SkippedItem> = raw
        .skipped
        .iter()
        .map(|s| SkippedItem {
            kind: match s.table.as_str() {
                "cards" => "card",
                "revlog" => "review",
                _ => "note",
            }
            .to_string(),
            id: s.id,
            reason: s.reason.clone(),
        })
        .collect();
    let mut warnings: Vec<String> = raw.warnings.clone();

    let (deck_names, deck_warnings) = resolve_decks(raw);
    warnings.extend(deck_warnings);
    let (model_names, model_fields, model_warnings) = resolve_models(raw);
    warnings.extend(model_warnings);

    let mut note_types: Vec<NoteTypeSummary> = model_names
        .iter()
        .map(|(id, name)| NoteTypeSummary {
            id: *id,
            name: Some(name.clone()),
            fields: model_fields.get(id).cloned().unwrap_or_default(),
        })
        .collect();
    note_types.sort_by_key(|nt| nt.id);

    let notes: HashMap<i64, &RawNote> = raw.notes.iter().map(|n| (n.id, n)).collect();

    // --- cards -----------------------------------------------------------
    let mut fsrs_warn_counts: HashMap<String, usize> = HashMap::new();
    let mut cards: Vec<ExtractedCard> = Vec::with_capacity(raw.cards.len());
    let mut skipped_note_of: HashMap<i64, String> = HashMap::new();
    let mut cards_with_fsrs_state = 0usize;

    for c in &raw.cards {
        if !notes.contains_key(&c.nid) {
            let reason = format!("note {} not found", c.nid);
            skipped.push(SkippedItem {
                kind: "card".to_string(),
                id: Some(c.id),
                reason: reason.clone(),
            });
            skipped_note_of.insert(c.id, reason);
            continue;
        }

        if !deck_names.contains_key(&c.did) {
            let msg = format!("card {}: deck id {} not resolvable to a name", c.id, c.did);
            if !warnings.contains(&msg) {
                warnings.push(msg);
            }
        }

        let state = clamp_card_state(c, &mut warnings);
        let shortcut = parse_card_fsrs_state(c.data.as_deref());
        let fsrs_state = match shortcut {
            FsrsShortcut::Absent => None,
            FsrsShortcut::Used(s) => {
                cards_with_fsrs_state += 1;
                Some(s)
            }
            FsrsShortcut::Unrecognized { reason } => {
                *fsrs_warn_counts.entry(reason).or_insert(0) += 1;
                None
            }
        };

        cards.push(ExtractedCard {
            card_id: c.id,
            note_id: c.nid,
            deck_id: c.did,
            deck: deck_names.get(&c.did).cloned(),
            ord: c.ord,
            state,
            due: c.due,
            ease: c.factor,
            ivl: c.ivl,
            lapses: c.lapses,
            reps: c.reps,
            fsrs_state,
            sibling_key: format!("nid:{}", c.nid),
        });
    }
    cards.sort_by_key(|c| c.card_id);

    let mut fsrs_keys: Vec<&String> = fsrs_warn_counts.keys().collect();
    fsrs_keys.sort();
    for reason in fsrs_keys {
        warnings.push(format!(
            "fsrsState: {reason} ({} cards)",
            fsrs_warn_counts[reason]
        ));
    }

    // --- reviews ---------------------------------------------------------
    let card_by_id: HashMap<i64, &ExtractedCard> = cards.iter().map(|c| (c.card_id, c)).collect();
    let mut type_counts: HashMap<i64, usize> = HashMap::new();
    let mut ease_warn_counts: HashMap<i64, usize> = HashMap::new();
    let mut duration_clamped = 0usize;
    let mut reviews: Vec<NormalizedReview> = Vec::with_capacity(raw.revlog.len());

    for r in &raw.revlog {
        let Some(card) = card_by_id.get(&r.cid) else {
            let reason = match skipped_note_of.get(&r.cid) {
                Some(card_reason) => format!("card {} was skipped ({card_reason})", r.cid),
                None => format!("card {} not found", r.cid),
            };
            skipped.push(SkippedItem {
                kind: "review".to_string(),
                id: Some(r.id),
                reason,
            });
            continue;
        };

        if !(1..=4).contains(&r.ease) {
            *ease_warn_counts.entry(r.ease).or_insert(0) += 1;
            skipped.push(SkippedItem {
                kind: "review".to_string(),
                id: Some(r.id),
                reason: format!("ease {} outside 1..=4", r.ease),
            });
            continue;
        }

        *type_counts.entry(r.rtype).or_insert(0) += 1;
        let review_state = map_revlog_type(r.rtype);

        let delta_t_days = if r.ivl >= 0 {
            r.ivl as f64
        } else {
            // Negative ivl: sub-day learning interval stored in **milliseconds**
            // (e.g. -300000 = 5 min) → fractional days.
            (-r.ivl) as f64 / MS_PER_DAY
        };

        let duration_ms = if r.time > i32::MAX as i64 {
            duration_clamped += 1;
            i32::MAX
        } else if r.time < 0 {
            duration_clamped += 1;
            0
        } else {
            r.time as i32
        };

        reviews.push(NormalizedReview {
            card_id: r.cid,
            review_time: r.id,
            delta_t_days,
            rating: r.ease as u8,
            review_state,
            duration_ms,
            sibling_key: Some(format!("nid:{}", card.note_id)),
        });
    }
    reviews.sort_by_key(|a| (a.card_id, a.review_time));

    // --- warnings --------------------------------------------------------
    let mut odd_types: Vec<&i64> = type_counts.keys().filter(|t| **t == 3 || **t < 0 || **t > 3).collect();
    odd_types.sort();
    for t in odd_types {
        let n = type_counts[t];
        if *t == 3 {
            warnings.push(format!(
                "revlog type 3 (filtered/cram) normalized to Review ({n} rows)"
            ));
        } else {
            warnings.push(format!(
                "revlog type {t} unknown — normalized to Review ({n} rows)"
            ));
        }
    }
    let mut ease_keys: Vec<&i64> = ease_warn_counts.keys().collect();
    ease_keys.sort();
    for e in ease_keys {
        warnings.push(format!(
            "revlog: {} rows with ease {e} outside 1..=4 skipped",
            ease_warn_counts[e]
        ));
    }
    if duration_clamped > 0 {
        warnings.push(format!(
            "revlog: {duration_clamped} rows had out-of-range duration_ms, clamped"
        ));
    }
    if raw.cards.is_empty() {
        warnings.push("collection contains no cards".to_string());
    }
    if raw.revlog.is_empty() {
        warnings.push("collection contains no review history".to_string());
    }

    Normalized {
        cards,
        reviews,
        skipped,
        warnings,
        cards_with_fsrs_state,
        note_types,
    }
}

/// Anki `revlog.type` → design 02 §2.3 `review_state`. See module docs.
fn map_revlog_type(rtype: i64) -> u8 {
    match rtype {
        0 => 3, // learning → Learning
        1 => 1, // review → Review
        2 => 2, // relearning → Relearning
        // 3 = filtered/cram and any drifted value → Review (warned above)
        _ => 1,
    }
}

fn clamp_card_state(c: &RawCard, warnings: &mut Vec<String>) -> u8 {
    if (0..=3).contains(&c.ctype) {
        c.ctype as u8
    } else {
        let msg = format!("card {}: type {} outside 0..=3, clamped", c.id, c.ctype);
        if !warnings.contains(&msg) {
            warnings.push(msg);
        }
        (c.ctype.clamp(0, 3)) as u8
    }
}

/// Deck names: `col.decks` JSON blob first, overlaid by a legacy `decks`
/// table when present (table wins).
fn resolve_decks(raw: &RawCollection) -> (HashMap<i64, String>, Vec<String>) {
    let mut out = HashMap::new();
    let mut warnings = Vec::new();

    if let Some(blob) = raw.col.as_ref().and_then(|c| c.decks.as_deref()) {
        match parse_id_name_blob(blob) {
            Ok(map) => out.extend(map),
            Err(e) => warnings.push(format!("col.decks is not parseable: {e}")),
        }
    }
    for (id, name) in &raw.decks_table {
        out.insert(*id, name.clone());
    }
    (out, warnings)
}

/// Model names + field names: `col.models` JSON first, legacy `models`
/// table overlaid for names when present.
fn resolve_models(raw: &RawCollection) -> (IdNameMap, IdFieldsMap, Vec<String>) {
    let mut names = HashMap::new();
    let mut fields: IdFieldsMap = HashMap::new();
    let mut warnings = Vec::new();

    if let Some(blob) = raw.col.as_ref().and_then(|c| c.models.as_deref()) {
        match parse_models_blob(blob) {
            Ok((n, f)) => {
                names.extend(n);
                fields.extend(f);
            }
            Err(e) => warnings.push(format!("col.models is not parseable: {e}")),
        }
    }
    for (id, name) in &raw.models_table {
        names.insert(*id, name.clone());
    }
    (names, fields, warnings)
}

fn parse_id_name_blob(blob: &str) -> Result<IdNameMap, String> {
    let value: serde_json::Value = serde_json::from_str(blob).map_err(|e| e.to_string())?;
    let obj = value.as_object().ok_or_else(|| "not a JSON object".to_string())?;
    let mut out = HashMap::new();
    for (k, v) in obj {
        let Ok(id) = k.parse::<i64>() else { continue };
        if let Some(name) = v.get("name").and_then(|n| n.as_str()) {
            out.insert(id, name.to_string());
        }
    }
    Ok(out)
}

fn parse_models_blob(blob: &str) -> Result<(IdNameMap, IdFieldsMap), String> {
    let value: serde_json::Value = serde_json::from_str(blob).map_err(|e| e.to_string())?;
    let obj = value.as_object().ok_or_else(|| "not a JSON object".to_string())?;
    let mut names = HashMap::new();
    let mut fields = HashMap::new();
    for (k, v) in obj {
        let Ok(id) = k.parse::<i64>() else { continue };
        if let Some(name) = v.get("name").and_then(|n| n.as_str()) {
            names.insert(id, name.to_string());
        }
        let mut flds = Vec::new();
        if let Some(arr) = v.get("flds").and_then(|f| f.as_array()) {
            for f in arr {
                if let Some(fname) = f.get("name").and_then(|n| n.as_str()) {
                    flds.push(fname.to_string());
                }
            }
        }
        fields.insert(id, flds);
    }
    Ok((names, fields))
}
