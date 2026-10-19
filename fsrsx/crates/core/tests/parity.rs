//! Reference-parity tests: fsrsx outputs must match vectors generated from
//! open-spaced-repetition/fsrs-rs (see `docs/reference-parity.md`).
//!
//! Tolerance: `1e-4 * (1 + |expected|)` absolute — tight enough to catch any
//! algorithmic drift, loose enough for f32 last-bit noise across compilers.

use fsrsx_core::{
    CardState, CardStateKind, Fsrs6Scheduler, ReviewInput, Scheduler, SchedulerConfig,
};
use serde_json::Value;

const VECTORS: &str = include_str!("data/fsrs-vectors.json");
const MS_PER_DAY: f64 = 86_400_000.0;

fn load() -> Value {
    serde_json::from_str(VECTORS).expect("vectors parse")
}

fn tol(expected: f64) -> f64 {
    1e-4 * (1.0 + expected.abs())
}

fn assert_close(actual: f64, expected: f64, what: &str) {
    assert!(
        (actual - expected).abs() <= tol(expected),
        "{what}: actual={actual} expected={expected}"
    );
}

fn card_from_vec(v: &Value) -> CardState {
    match (v["stability"].as_f64(), v["difficulty"].as_f64()) {
        (Some(s), Some(d)) => CardState {
            stability: s,
            difficulty: d,
            state: CardStateKind::Review,
            ..CardState::default()
        },
        _ => CardState::new_card(),
    }
}

fn scheduler_with_retention(dr: f64) -> Fsrs6Scheduler {
    Fsrs6Scheduler::new(
        Fsrs6Scheduler::default_params(),
        SchedulerConfig {
            desired_retention: dr,
            ..SchedulerConfig::default()
        },
    )
}

fn scheduler_with_sm2_retention(retention: f64) -> Fsrs6Scheduler {
    Fsrs6Scheduler::new(
        Fsrs6Scheduler::default_params(),
        SchedulerConfig {
            sm2_retention: retention,
            ..SchedulerConfig::default()
        },
    )
}

/// `next_states` parity: schedule() for existing and new cards across a grid
/// of states, elapsed times, and desired retentions.
#[test]
fn parity_next_states() {
    let doc = load();
    let cases = doc["next_states"].as_array().unwrap();
    assert!(cases.len() > 500, "expected a large grid, got {}", cases.len());
    let mut checked = 0usize;
    for case in cases {
        let card = card_from_vec(case);
        let elapsed = case["elapsed_days"].as_f64().unwrap();
        let dr = case["desired_retention"].as_f64().unwrap();
        let scheduler = scheduler_with_retention(dr);
        let now = card.last_review + (elapsed * MS_PER_DAY) as i64;
        let result = scheduler.schedule(&card, now);
        for (rating, name) in [(1u8, "again"), (2, "hard"), (3, "good"), (4, "easy")] {
            let outcome = result.for_rating(rating);
            let expected = &case["next"][name];
            assert_close(
                outcome.state.stability,
                expected["stability"].as_f64().unwrap(),
                &format!("stability {name} case={case}"),
            );
            assert_close(
                outcome.state.difficulty,
                expected["difficulty"].as_f64().unwrap(),
                &format!("difficulty {name} case={case}"),
            );
            assert_close(
                outcome.interval_days,
                expected["interval"].as_f64().unwrap(),
                &format!("interval {name} case={case}"),
            );
            checked += 1;
        }
    }
    assert!(checked > 2000);
}

/// History replay parity: applying reviews one at a time via review() must
/// reproduce fsrs-rs `historical_memory_states` after every step.
#[test]
fn parity_history_replay() {
    let doc = load();
    let scheduler = Fsrs6Scheduler::default();
    for case in doc["histories"].as_array().unwrap() {
        let mut card = CardState::new_card();
        let history = case["history"].as_array().unwrap();
        let states = case["states"].as_array().unwrap();
        assert_eq!(history.len(), states.len());
        for (i, (review, expected)) in history.iter().zip(states).enumerate() {
            let rating = review[0].as_u64().unwrap() as u8;
            let delta_t = review[1].as_f64().unwrap();
            card = scheduler.review(&card, ReviewInput::new(rating, delta_t));
            assert_close(
                card.stability,
                expected["stability"].as_f64().unwrap(),
                &format!("history stability step {i} case={case}"),
            );
            assert_close(
                card.difficulty,
                expected["difficulty"].as_f64().unwrap(),
                &format!("history difficulty step {i} case={case}"),
            );
        }
        assert_close(
            scheduler.retrievability(card.stability, 5.0),
            case["retrievability_at_5d"].as_f64().unwrap(),
            &format!("final retrievability case={case}"),
        );
    }
}

/// Forgetting-curve parity: R(t) = (t/S * factor + 1)^decay.
#[test]
fn parity_forgetting_curve() {
    let doc = load();
    let scheduler = Fsrs6Scheduler::default();
    for case in doc["forgetting_curve"].as_array().unwrap() {
        let s = case["stability"].as_f64().unwrap();
        let t = case["t"].as_f64().unwrap();
        let expected = case["r"].as_f64().unwrap();
        assert_close(scheduler.retrievability(s, t), expected, &format!("R(t) case={case}"));
    }
}

/// SM-2 conversion parity (fsrs-rs `memory_state_from_sm2`, FSRS-6 path).
#[test]
fn parity_memory_state_from_sm2() {
    let doc = load();
    for case in doc["sm2"].as_array().unwrap() {
        let ease = case["ease"].as_f64().unwrap() as f32;
        let interval = case["interval"].as_f64().unwrap() as i32;
        let retention = case["retention"].as_f64().unwrap();
        let scheduler = scheduler_with_sm2_retention(retention);
        let state = scheduler
            .memory_state_from_sm2(ease, interval, 0)
            .expect("conversion defined");        assert_close(
            state.stability,
            case["stability"].as_f64().unwrap(),
            &format!("sm2 stability case={case}"),
        );
        assert_close(
            state.difficulty,
            case["difficulty"].as_f64().unwrap(),
            &format!("sm2 difficulty case={case}"),
        );
    }
}

/// Parameter-clipping parity: out-of-bounds parameters clamped by fsrs-rs
/// `FSRS::new` must schedule identically to fsrsx's clamped parameters.
#[test]
fn parity_parameter_clipping() {
    let doc = load();
    for case in doc["param_clipping"].as_array().unwrap() {
        let params_in: Vec<f64> = case["params_in"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_f64().unwrap())
            .collect();
        let params: [f64; 21] = params_in.try_into().unwrap();
        let scheduler = Fsrs6Scheduler::new(params, SchedulerConfig::default());
        for (key, card, elapsed) in [
            (
                "s0_d5_elapsed3",
                CardState {
                    stability: 10.0,
                    difficulty: 5.0,
                    state: CardStateKind::Review,
                    ..CardState::default()
                },
                3.0f64,
            ),
            ("new_elapsed0", CardState::new_card(), 0.0),
            (
                "s0_d5_elapsed45",
                CardState {
                    stability: 10.0,
                    difficulty: 5.0,
                    state: CardStateKind::Review,
                    ..CardState::default()
                },
                45.0,
            ),
        ] {
            let result = scheduler.schedule(&card, (elapsed * MS_PER_DAY) as i64);
            for (rating, name) in [(1u8, "again"), (2, "hard"), (3, "good"), (4, "easy")] {
                let outcome = result.for_rating(rating);
                let expected = &case[key][name];
                assert_close(
                    outcome.state.stability,
                    expected["stability"].as_f64().unwrap(),
                    &format!("param clip stability {key}/{name} case={}", case["case"]),
                );
                assert_close(
                    outcome.state.difficulty,
                    expected["difficulty"].as_f64().unwrap(),
                    &format!("param clip difficulty {key}/{name} case={}", case["case"]),
                );
                assert_close(
                    outcome.interval_days,
                    expected["interval"].as_f64().unwrap(),
                    &format!("param clip interval {key}/{name} case={}", case["case"]),
                );
            }
        }
    }
}

/// Sanity: vendored defaults equal the fsrs-rs FSRS6_DEFAULT_PARAMETERS
/// (reference stores them as f32, so compare through f32).
#[test]
fn default_params_match_reference() {
    let doc = load();
    let expected: Vec<f32> = doc["params"].as_array().unwrap().iter().map(|v| v.as_f64().unwrap() as f32).collect();
    assert_eq!(Fsrs6Scheduler::default_params().map(|v| v as f32).to_vec(), expected);
}
