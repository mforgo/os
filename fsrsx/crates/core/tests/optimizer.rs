//! Optimizer tests (design §2.7).

use fsrsx_core::{Optimizer, OptimizerConfig, Review, CardStateKind};

fn review(
    card_id: i64,
    review_time: i64,
    delta_t_days: f64,
    rating: u8,
    review_state: CardStateKind,
    duration_ms: i32,
) -> Review {
    Review {
        card_id,
        review_time,
        delta_t_days,
        rating,
        review_state: review_state.as_u8(),
        duration_ms,
        sibling_key: None,
    }
}

#[test]
fn optimizer_insufficient_data() {
    let config = OptimizerConfig {
        min_reviews: 400,
        ..Default::default()
    };
    let optimizer = Optimizer::new(config);
    let mut reviews = Vec::new();
    // Create 100 reviews in Review state
    let mut t = 0i64;
    for i in 0..100 {
        reviews.push(review(i, t, 1.0, 3, CardStateKind::Review, 1000));
        t += 86_400_000;
    }
    let incumbent = fsrsx_core::Fsrs6Scheduler::default_params();
    let res = optimizer.fit(incumbent, &reviews);
    assert!(res.insufficient_data);
    assert_eq!(res.params, incumbent);
}

#[test]
fn optimizer_guardrail_rejects_worse() {
    let config = OptimizerConfig {
        min_reviews: 10,
        max_iterations: 1,
        learning_rate: 1000.0, // large step to potentially make worse
        eps: 0.01,
        weight_lapses: 1000.0,
        ..Default::default()
    };
    let optimizer = Optimizer::new(config);
    let mut reviews = Vec::new();
    let mut t = 0i64;
    for i in 0..50 {
        reviews.push(review(i % 5, t, 1.0, 3, CardStateKind::Review, 100));
        t += 86_400_000;
    }
    let incumbent = fsrsx_core::Fsrs6Scheduler::default_params();
    let res = optimizer.fit(incumbent, &reviews);
    // With guardrails, if worse, should reject
    assert!(res.rejected || res.cost_after <= res.cost_before * (1.0 + 0.01));
}

#[test]
fn optimizer_deterministic() {
    let config = OptimizerConfig {
        min_reviews: 20,
        max_iterations: 2,
        learning_rate: 1e-4,
        ..Default::default()
    };
    let optimizer = Optimizer::new(config);
    let mut reviews = Vec::new();
    let mut t = 0i64;
    for i in 0..30 {
        reviews.push(review(i % 3, t, 0.5, if i % 4 == 0 { 1 } else { 3 }, CardStateKind::Review, 500));
        t += 43_200_000;
    }
    let incumbent = fsrsx_core::Fsrs6Scheduler::default_params();
    let res1 = optimizer.fit(incumbent, &reviews);
    let res2 = optimizer.fit(incumbent, &reviews);
    assert_eq!(res1.params, res2.params);
    assert_eq!(res1.cost_before, res2.cost_before);
    assert_eq!(res1.cost_after, res2.cost_after);
}

#[test]
fn optimizer_small_fixture_converges_cleanly() {
    let config = OptimizerConfig {
        min_reviews: 50,
        max_iterations: 5,
        learning_rate: 1e-5,
        eps: 0.01,
        ..Default::default()
    };
    let optimizer = Optimizer::new(config);
    let mut reviews = Vec::new();
    let mut t = 0i64;
    for i in 0..60 {
        let rating = match i % 5 {
            0 => 1,
            1 => 2,
            2 | 3 => 3,
            _ => 4,
        };
        reviews.push(review(i % 10, t, (i % 3) as f64 + 0.1, rating, CardStateKind::Review, 800));
        t += 86_400_000 * ((i % 2) as i64 + 1);
    }
    let incumbent = fsrsx_core::Fsrs6Scheduler::default_params();
    let res = optimizer.fit(incumbent, &reviews);
    assert!(!res.insufficient_data);
    assert!(res.cost_after <= res.cost_before + 1e-10 || res.rejected);
}
