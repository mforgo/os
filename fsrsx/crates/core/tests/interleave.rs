//! Interleaving tests (design §2.5).

use fsrsx_core::{CardState, CardStateKind, InterleavedEntry, Interleaver, SiblingInterleaver};

fn entry(
    card_id: i64,
    sibling_key: Option<&str>,
    priority: i32,
    due_at: i64,
    stability: f64,
    state: CardStateKind,
) -> InterleavedEntry {
    InterleavedEntry {
        card_id,
        sibling_key: sibling_key.map(|s| s.to_string()),
        priority,
        due_at,
        stability,
        state: CardState {
            state,
            stability,
            ..CardState::default()
        },
    }
}

#[test]
fn interleaving_respects_cooldown() {
    // Design §2.5: "when selecting next card, skip if sibling seen < cooldown_count
    // ago" — the interleaver defers a sibling while other cards are available and
    // places it as soon as the cooldown is met. Feasibility requires enough
    // non-sibling fillers: 3 siblings spaced cooldown=3 apart need positions
    // 0, 3, 6 → at least 7 entries total.
    let interleaver = SiblingInterleaver::new(3);
    let entries = vec![
        entry(1, Some("n1"), 1, 1000, 5.0, CardStateKind::Review),
        entry(2, Some("n1"), 1, 1001, 5.0, CardStateKind::Review),
        entry(3, Some("n1"), 1, 1002, 5.0, CardStateKind::Review),
        entry(4, None, 2, 2000, 10.0, CardStateKind::Review),
        entry(5, None, 2, 2001, 10.0, CardStateKind::Review),
        entry(6, None, 2, 2002, 10.0, CardStateKind::Review),
        entry(7, None, 2, 2003, 10.0, CardStateKind::Review),
        entry(8, None, 2, 2004, 10.0, CardStateKind::Review),
    ];
    let result = interleaver.interleave(&entries);
    assert_eq!(result.len(), 8);
    // Find positions of siblings
    let mut pos: Vec<usize> = Vec::new();
    for (i, e) in result.iter().enumerate() {
        if e.sibling_key.as_deref() == Some("n1") {
            pos.push(i);
        }
    }
    assert_eq!(pos.len(), 3);
    // Cooldown: same-sibling entries are never within sibling_cooldown positions
    // of each other (min distance between sibling positions = sibling_cooldown).
    for i in 1..pos.len() {
        assert!(pos[i] - pos[i - 1] >= interleaver.sibling_cooldown);
    }
}

#[test]
fn interleaving_is_deterministic() {
    let interleaver = SiblingInterleaver::new(2);
    let entries = vec![
        entry(5, Some("a"), 1, 5000, 3.0, CardStateKind::Review),
        entry(6, Some("a"), 1, 5001, 3.0, CardStateKind::Review),
        entry(7, Some("b"), 1, 5002, 3.0, CardStateKind::Review),
        entry(8, Some("b"), 1, 5003, 3.0, CardStateKind::Review),
    ];
    let r1 = interleaver.interleave(&entries);
    let r2 = interleaver.interleave(&entries);
    assert_eq!(r1, r2);
}

#[test]
fn interleaving_respects_priority_and_tiebreaks() {
    // Deterministic order (impl + spec §2.5: queue by priority, with deterministic
    // tie-breakers on due_at/stability/card_id): priority asc, due_at asc,
    // stability desc, card_id asc.
    let interleaver = SiblingInterleaver::default();
    let entries = vec![
        entry(10, None, 5, 10000, 1.0, CardStateKind::Review),
        entry(11, None, 1, 20000, 5.0, CardStateKind::Review),
        entry(12, None, 1, 15000, 10.0, CardStateKind::Review),
        entry(13, None, 1, 15000, 10.0, CardStateKind::Review),
    ];
    let result = interleaver.interleave(&entries);
    // All priority 1 come before priority 5
    assert!(result[0].priority == 1);
    assert!(result[1].priority == 1);
    assert!(result[2].priority == 1);
    assert!(result[3].priority == 5);
    // Among priority 1: due_at asc — cards 12 and 13 are due 15000, card 11 is
    // due 20000, so 12 and 13 come first; 12 vs 13 tie on (priority, due_at,
    // stability) → card_id asc. Card 10 (priority 5) is last.
    assert_eq!(result[0].card_id, 12);
    assert_eq!(result[1].card_id, 13);
    assert_eq!(result[2].card_id, 11);
    assert_eq!(result[3].card_id, 10);
}
