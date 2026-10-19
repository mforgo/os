//! Property tests: robustness and hard-constraint invariants of the FSRS-6
//! scheduler (design §2.10, roadmap phase 2).

use fsrsx_core::{
    CardState, CardStateKind, Fsrs6Scheduler, ReviewInput, Scheduler, SchedulerConfig, D_MAX,
    D_MIN, PARAM_COUNT, S_MAX, S_MIN, clamp_params, param_bounds,
};
use proptest::prelude::*;

fn finite_f64() -> impl Strategy<Value = f64> {
    prop_oneof![
        -1.0e6f64..1.0e6,
        Just(0.0),
        Just(f64::NAN),
        Just(f64::INFINITY),
        Just(f64::NEG_INFINITY),
    ]
}

fn finite_f32() -> impl Strategy<Value = f32> {
    prop_oneof![
        -1.0e6f32..1.0e6,
        Just(0.0),
        Just(f32::NAN),
        Just(f32::INFINITY),
        Just(f32::NEG_INFINITY),
    ]
}

fn card_state() -> impl Strategy<Value = CardState> {
    (
        0.0f64..1.0e5,
        0.0f64..12.0,
        0i64..8.64e13 as i64,
        0u32..100,
        0u32..500,
        prop_oneof![
            Just(CardStateKind::New),
            Just(CardStateKind::Learning),
            Just(CardStateKind::Review),
            Just(CardStateKind::Relearning),
        ],
    )
        .prop_map(
            |(stability, difficulty, last_review, lapses, reps, state)| CardState {
                stability,
                difficulty,
                retrievability: None,
                last_review,
                lapses,
                reps,
                state,
            },
        )
}

proptest! {
    #[test]
    fn params_clamp_to_fsrs_rs_bounds(params in proptest::collection::vec(finite_f64(), PARAM_COUNT..=PARAM_COUNT)) {
        let params: [f64; PARAM_COUNT] = params.try_into().unwrap();
        for enable_short_term in [true, false] {
            let bounds = param_bounds(enable_short_term);
            let clamped = clamp_params(params, enable_short_term);
            for (i, (v, (low, high))) in clamped.iter().zip(bounds.iter()).enumerate() {
                prop_assert!(v.is_finite(), "param {i} not finite: {v}");
                prop_assert!(v >= low && v <= high, "param {i}={v} outside [{low},{high}]");
            }
        }
    }

    #[test]
    fn scheduler_construction_never_panics(
        params in proptest::collection::vec(finite_f64(), PARAM_COUNT..=PARAM_COUNT),
        desired_retention in finite_f64(),
        sm2_retention in finite_f64(),
        rt_weight in finite_f64(),
        enable_short_term in any::<bool>(),
        interleave in any::<bool>(),
    ) {
        let params: [f64; PARAM_COUNT] = params.try_into().unwrap();
        let scheduler = Fsrs6Scheduler::new(params, SchedulerConfig {
            desired_retention,
            enable_short_term,
            interleave_with_siblings: interleave,
            rt_weight,
            sm2_retention,
            num_relearning_steps: 0,
        });
        prop_assert!(scheduler.params().iter().all(|v| v.is_finite()));
    }

    #[test]
    fn review_invariants_hold(
        card in card_state(),
        rating in 0u8..=255,
        delta_t in -5.0f64..1.0e5,
        duration_ms in -10_000i32..100_000,
        same_day in any::<bool>(),
        enable_short_term in any::<bool>(),
    ) {
        let scheduler = Fsrs6Scheduler::new(
            Fsrs6Scheduler::default_params(),
            SchedulerConfig { enable_short_term, ..SchedulerConfig::default() },
        );
        let input = ReviewInput { rating, delta_t_days: delta_t, duration_ms, same_day };
        let next = scheduler.review(&card, input);

        prop_assert!(next.stability.is_finite() && next.stability > 0.0,
            "stability must be positive and finite, got {}", next.stability);
        prop_assert!(next.stability >= S_MIN - 1e-12 && next.stability <= S_MAX + 1e-12,
            "stability {} out of bounds", next.stability);
        prop_assert!(next.difficulty.is_finite()
            && next.difficulty >= D_MIN - 1e-12 && next.difficulty <= D_MAX + 1e-12,
            "difficulty {} out of [1,10]", next.difficulty);
        prop_assert_eq!(next.reps, card.reps.saturating_add(1), "reps must increase by 1");
        prop_assert!(next.reps >= card.reps, "reps must be non-decreasing");
        if rating.clamp(1, 4) == 1 && card.state == CardStateKind::Review {
            prop_assert_eq!(next.lapses, card.lapses + 1, "Again on Review must count a lapse");
        } else {
            prop_assert_eq!(next.lapses, card.lapses, "lapses unchanged otherwise");
        }
        prop_assert!(next.retrievability.is_none()
            || next.retrievability.unwrap().is_finite());
    }

    #[test]
    fn rating_is_clamped_to_1_4(
        stability in 0.5f64..1000.0,
        difficulty in 1.0f64..10.0,
        rating in 0u8..=255,
    ) {
        let scheduler = Fsrs6Scheduler::default();
        let card = CardState {
            stability,
            difficulty,
            state: CardStateKind::Review,
            ..CardState::default()
        };
        let clamped = rating.clamp(1, 4);
        let out_of_band = scheduler.review(&card, ReviewInput::new(rating, 3.0));
        let in_band = scheduler.review(&card, ReviewInput::new(clamped, 3.0));
        prop_assert_eq!(out_of_band.stability.to_bits(), in_band.stability.to_bits());
        prop_assert_eq!(out_of_band.difficulty.to_bits(), in_band.difficulty.to_bits());
    }

    #[test]
    fn again_on_review_decreases_stability(
        stability in 0.1f64..10000.0,
        difficulty in 1.0f64..10.0,
        delta_t in 1.0f64..5000.0,
    ) {
        let scheduler = Fsrs6Scheduler::default();
        let card = CardState {
            stability,
            difficulty,
            state: CardStateKind::Review,
            ..CardState::default()
        };
        let after = scheduler.review(&card, ReviewInput::new(1, delta_t));
        prop_assert!(
            after.stability <= stability * (1.0 + 1e-6),
            "lapse must not increase stability: {} -> {}",
            stability,
            after.stability
        );
        prop_assert!(after.stability >= S_MIN - 1e-12);
    }

    #[test]
    fn schedule_interval_respects_desired_retention_bounds(
        stability in 0.01f64..10000.0,
        difficulty in 1.0f64..10.0,
        desired_retention in 0.7f64..0.97,
        elapsed_days in 0.0f64..5000.0,
    ) {
        let scheduler = Fsrs6Scheduler::new(
            Fsrs6Scheduler::default_params(),
            SchedulerConfig { desired_retention, ..SchedulerConfig::default() },
        );
        let card = CardState {
            stability,
            difficulty,
            state: CardStateKind::Review,
            last_review: 0,
            ..CardState::default()
        };
        let now = (elapsed_days * 86_400_000.0) as i64;
        let result = scheduler.schedule(&card, now);
        for outcome in [&result.again, &result.hard, &result.good, &result.easy] {
            prop_assert!(outcome.interval_days.is_finite());
            prop_assert!(outcome.interval_days >= 0.0 && outcome.interval_days <= S_MAX,
                "interval {} outside [0, S_MAX]", outcome.interval_days);
            prop_assert!(outcome.state.stability > 0.0 && outcome.state.stability.is_finite());
            prop_assert!(outcome.state.difficulty >= D_MIN - 1e-12
                && outcome.state.difficulty <= D_MAX + 1e-12);
        }
        // Higher desired retention never lengthens the Good interval.
        let higher = Fsrs6Scheduler::new(
            Fsrs6Scheduler::default_params(),
            SchedulerConfig { desired_retention: (desired_retention + 0.01).min(0.97), ..SchedulerConfig::default() },
        );
        let result_higher = higher.schedule(&card, now);
        prop_assert!(result_higher.good.interval_days <= result.good.interval_days + 1e-6);
    }

    #[test]
    fn sm2_conversion_never_panics(ease in finite_f32(), interval in i32::MIN..=i32::MAX, lapses in 0u32..1000) {
        let scheduler = Fsrs6Scheduler::default();
        if let Some(state) = scheduler.memory_state_from_sm2(ease, interval, lapses) {
            prop_assert!(state.stability.is_finite() && state.stability > 0.0);
            prop_assert!(state.difficulty >= D_MIN - 1e-12 && state.difficulty <= D_MAX + 1e-12);
            prop_assert_eq!(state.lapses, lapses);
        }
    }

    #[test]
    fn schedule_never_panics(card in card_state(), now in i64::MIN..=i64::MAX) {
        let scheduler = Fsrs6Scheduler::default();
        let result = scheduler.schedule(&card, now);
        prop_assert_eq!(result.for_rating(1).state.reps, card.reps.saturating_add(1));
        prop_assert_eq!(result.for_rating(4).state.reps, card.reps.saturating_add(1));
    }

    #[test]
    fn short_term_disabled_forces_minimum_one_day_interval(
        stability in 0.5f64..1000.0,
        elapsed_hours in 0.0f64..20.0,
    ) {
        let scheduler = Fsrs6Scheduler::new(
            Fsrs6Scheduler::default_params(),
            SchedulerConfig { enable_short_term: false, ..SchedulerConfig::default() },
        );
        let card = CardState {
            stability,
            difficulty: 5.0,
            state: CardStateKind::Review,
            last_review: 0,
            ..CardState::default()
        };
        let now = (elapsed_hours / 24.0 * 86_400_000.0) as i64;
        let result = scheduler.schedule(&card, now);
        for outcome in [&result.again, &result.hard, &result.good, &result.easy] {
            prop_assert!(outcome.interval_days >= 1.0,
                "short-term disabled must yield >= 1 day, got {}",
                outcome.interval_days);
        }
    }
}
