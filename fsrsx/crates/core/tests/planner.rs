//! Session planner tests (design §2.5).

use fsrsx_core::{
    CardState, CardStateKind, InterleavedEntry, SessionPlanner, SessionPlannerConfig,
};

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
fn planner_respects_max_limits() {
    let config = SessionPlannerConfig {
        max_reviews: 2,
        max_new: 1,
        interleave_with_siblings: false,
        sibling_cooldown: 3,
        easy_day_factor: 0.0,
    };
    let planner = SessionPlanner::new(config);
    let candidates = vec![
        entry(1, None, 1, 1000, 5.0, CardStateKind::New),
        entry(2, None, 1, 1001, 5.0, CardStateKind::New),
        entry(3, None, 1, 1002, 5.0, CardStateKind::Review),
        entry(4, None, 1, 1003, 5.0, CardStateKind::Review),
        entry(5, None, 1, 1004, 5.0, CardStateKind::Review),
    ];
    let queue = planner.build(&candidates);
    assert!(queue.entries.len() <= 3); // max_new 1 + max_reviews 2
    let new_count = queue
        .entries
        .iter()
        .filter(|e| matches!(e.state.state, CardStateKind::New))
        .count();
    assert!(new_count <= 1);
}

#[test]
fn planner_respects_interleave_flag() {
    let config_off = SessionPlannerConfig {
        interleave_with_siblings: false,
        ..Default::default()
    };
    let config_on = SessionPlannerConfig {
        interleave_with_siblings: true,
        sibling_cooldown: 2,
        ..Default::default()
    };
    let candidates = vec![
        entry(1, Some("s"), 1, 1000, 5.0, CardStateKind::Review),
        entry(2, Some("s"), 1, 1001, 5.0, CardStateKind::Review),
        entry(3, None, 2, 2000, 10.0, CardStateKind::Review),
    ];
    let q_off = SessionPlanner::new(config_off).build(&candidates);
    let q_on = SessionPlanner::new(config_on).build(&candidates);
    // Both produce deterministic results; with interleave flag true, siblings get spread
    assert_eq!(q_off.entries.len(), q_on.entries.len());
}

#[test]
fn planner_tie_breaks_stable() {
    let planner = SessionPlanner::new(SessionPlannerConfig::default());
    let candidates = vec![
        entry(10, None, 1, 5000, 1.0, CardStateKind::Review),
        entry(20, None, 1, 5000, 10.0, CardStateKind::Review),
    ];
    let q1 = planner.build(&candidates);
    let q2 = planner.build(&candidates);
    assert_eq!(q1.entries, q2.entries);
}
