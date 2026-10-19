//! fsrsState shortcut extraction (Anki FSRS ≥ 23.10).
//!
//! Anki stores per-card FSRS memory state as JSON inside the `cards.data`
//! column. The exact shape varies across Anki releases (nested under a
//! `fsrs` key vs. flattened, snake_case vs. camelCase), so parsing is
//! defensive: we probe several shapes, preserve numbers verbatim, and
//! report anything present-but-unrecognized as a warning instead of failing.

use serde_json::Value;

use crate::types::FsrsState;

/// Result of probing `cards.data` for the FSRS shortcut.
#[derive(Debug, Clone, PartialEq)]
pub enum FsrsShortcut {
    /// No fsrs-ish JSON on this card (the normal SM-2-era case).
    Absent,
    /// Shortcut present and at least one recognized field extracted.
    Used(FsrsState),
    /// fsrs-ish JSON detected but no known field could be extracted.
    Unrecognized { reason: String },
}

const FSRS_KEYS: [&str; 3] = ["fsrs", "fsrsState", "memory_state"];

/// Probe `cards.data` for FSRS memory state.
pub fn parse_card_fsrs_state(data: Option<&str>) -> FsrsShortcut {
    let Some(raw) = data.map(str::trim) else {
        return FsrsShortcut::Absent;
    };
    if raw.is_empty() || raw == "null" {
        return FsrsShortcut::Absent;
    }
    let Ok(value) = serde_json::from_str::<Value>(raw) else {
        return FsrsShortcut::Absent;
    };
    probe(&value)
}

fn probe(value: &Value) -> FsrsShortcut {
    let Some(obj) = value.as_object() else {
        return FsrsShortcut::Absent;
    };

    // Preferred: a nested object under a known fsrs-ish key.
    for key in FSRS_KEYS {
        match obj.get(key) {
            None => continue,
            Some(Value::Null) => return FsrsShortcut::Absent,
            Some(nested) => {
                return match extract_from(nested) {
                    Some(state) if state.is_meaningful() => FsrsShortcut::Used(state),
                    _ => FsrsShortcut::Unrecognized {
                        reason: format!("`{key}` object present but no recognized fields"),
                    },
                };
            }
        }
    }

    // Fallback: flat shape — fsrs fields directly on the data object.
    if looks_like_fsrs_flat(obj) {
        return match extract_from(value) {
            Some(state) if state.is_meaningful() => FsrsShortcut::Used(state),
            _ => FsrsShortcut::Unrecognized {
                reason: "flat fsrs-like keys present but no recognized fields".to_string(),
            },
        };
    }

    FsrsShortcut::Absent
}

fn looks_like_fsrs_flat(obj: &serde_json::Map<String, Value>) -> bool {
    const FLAT_MARKERS: [&str; 4] = ["stability", "difficulty", "last_review", "lastReview"];
    FLAT_MARKERS.iter().any(|m| obj.contains_key(*m))
}

fn extract_from(value: &Value) -> Option<FsrsState> {
    let obj = value.as_object()?;
    Some(FsrsState {
        difficulty: first_f64(obj, &["difficulty", "d"]),
        stability: first_f64(obj, &["stability", "s"]),
        state: first_state(obj, &["state"]),
        lapses: first_u32(obj, &["lapses"]),
        reps: first_u32(obj, &["reps"]),
        last_review: first_i64(obj, &["last_review", "lastReview", "last_review_days"]),
    })
}

fn first_f64(obj: &serde_json::Map<String, Value>, keys: &[&str]) -> Option<f64> {
    keys.iter().find_map(|k| match obj.get(*k) {
        Some(Value::Number(n)) => n.as_f64(),
        Some(Value::String(s)) => s.trim().parse::<f64>().ok(),
        _ => None,
    })
}

fn first_u32(obj: &serde_json::Map<String, Value>, keys: &[&str]) -> Option<u32> {
    keys.iter().find_map(|k| match obj.get(*k) {
        Some(Value::Number(n)) => n.as_u64().and_then(|v| u32::try_from(v).ok()),
        Some(Value::String(s)) => s.trim().parse::<u32>().ok(),
        _ => None,
    })
}

fn first_i64(obj: &serde_json::Map<String, Value>, keys: &[&str]) -> Option<i64> {
    keys.iter().find_map(|k| match obj.get(*k) {
        Some(Value::Number(n)) => n.as_i64().or_else(|| n.as_f64().map(|f| f as i64)),
        Some(Value::String(s)) => s.trim().parse::<i64>().ok(),
        _ => None,
    })
}

/// `state` may be a number (preserved verbatim) or an enum name. String
/// names map to the fsrs-rs `State` order (New=0, Learning=1, Review=2,
/// Relearning=3) — note this differs from `NormalizedReview.review_state`
/// encoding (0 New, 1 Review, 2 Relearning, 3 Learning).
fn first_state(obj: &serde_json::Map<String, Value>, keys: &[&str]) -> Option<u8> {
    for k in keys {
        match obj.get(*k) {
            Some(Value::Number(n)) => {
                let v = n.as_u64()?;
                if v <= u8::MAX as u64 {
                    return Some(v as u8);
                }
            }
            Some(Value::String(s)) => {
                return match s.trim().to_ascii_lowercase().as_str() {
                    "new" => Some(0),
                    "learning" => Some(1),
                    "review" => Some(2),
                    "relearning" => Some(3),
                    _ => None,
                };
            }
            _ => {}
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn absent_for_empty_and_non_json() {
        assert_eq!(parse_card_fsrs_state(None), FsrsShortcut::Absent);
        assert_eq!(parse_card_fsrs_state(Some("")), FsrsShortcut::Absent);
        assert_eq!(parse_card_fsrs_state(Some("null")), FsrsShortcut::Absent);
        assert_eq!(parse_card_fsrs_state(Some("pos=3")), FsrsShortcut::Absent);
    }

    #[test]
    fn null_fsrs_key_is_absent() {
        assert_eq!(parse_card_fsrs_state(Some(r#"{"fsrs": null}"#)), FsrsShortcut::Absent);
    }

    #[test]
    fn nested_fsrs_object_extracted() {
        let data = r#"{"timer":0,"fsrs":{"stability":12.5,"difficulty":6.25,"state":2,"last_review":19800,"lapses":1,"reps":7}}"#;
        match parse_card_fsrs_state(Some(data)) {
            FsrsShortcut::Used(s) => {
                assert_eq!(s.stability, Some(12.5));
                assert_eq!(s.difficulty, Some(6.25));
                assert_eq!(s.state, Some(2));
                assert_eq!(s.last_review, Some(19800));
                assert_eq!(s.lapses, Some(1));
                assert_eq!(s.reps, Some(7));
            }
            other => panic!("expected Used, got {other:?}"),
        }
    }

    #[test]
    fn camel_case_and_state_names_extracted() {
        let data = r#"{"fsrsState":{"stability":"3.0","difficulty":4,"state":"Review"}}"#;
        match parse_card_fsrs_state(Some(data)) {
            FsrsShortcut::Used(s) => {
                assert_eq!(s.stability, Some(3.0));
                assert_eq!(s.state, Some(2));
            }
            other => panic!("expected Used, got {other:?}"),
        }
    }

    #[test]
    fn unrecognized_shape_warns() {
        match parse_card_fsrs_state(Some(r#"{"fsrs":{"foo":1}}"#)) {
            FsrsShortcut::Unrecognized { reason } => assert!(reason.contains("fsrs")),
            other => panic!("expected Unrecognized, got {other:?}"),
        }
    }

    #[test]
    fn flat_shape_extracted() {
        match parse_card_fsrs_state(Some(r#"{"stability":9.0,"difficulty":3.5,"state":1}"#)) {
            FsrsShortcut::Used(s) => {
                assert_eq!(s.stability, Some(9.0));
                assert_eq!(s.state, Some(1));
            }
            other => panic!("expected Used, got {other:?}"),
        }
    }
}
