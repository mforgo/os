//! FSRS-6 parameters: defaults, bounds, and clamping (ported from
//! open-spaced-repetition/fsrs-rs `parameter_clipper_v6.rs`).

/// Number of FSRS-6 parameters.
pub const PARAM_COUNT: usize = 21;

/// Minimum stability (days), matching fsrs-rs `S_MIN`.
pub const S_MIN: f64 = 0.0001;
/// Maximum stability (days), matching fsrs-rs `S_MAX`.
pub const S_MAX: f64 = 36500.0;
/// Maximum initial stability (from the first rating), matching fsrs-rs `INIT_S_MAX`.
pub const INIT_S_MAX: f64 = 100.0;
/// Minimum difficulty, matching fsrs-rs `D_MIN`.
pub const D_MIN: f64 = 1.0;
/// Maximum difficulty, matching fsrs-rs `D_MAX`.
pub const D_MAX: f64 = 10.0;
/// Default FSRS-6 power-law decay of the forgetting curve.
pub const FSRS6_DEFAULT_DECAY: f64 = 0.1542;

/// The 21 default FSRS-6 parameters (fsrs-rs `FSRS6_DEFAULT_PARAMETERS`).
pub const DEFAULT_PARAMS: [f64; PARAM_COUNT] = [
    0.212,
    1.2931,
    2.3065,
    8.2956,
    6.4133,
    0.8334,
    3.0194,
    0.001,
    1.8722,
    0.1666,
    0.796,
    1.4835,
    0.0614,
    0.2629,
    1.6483,
    0.6014,
    1.8729,
    0.5425,
    0.0912,
    0.0658,
    FSRS6_DEFAULT_DECAY,
];

/// Bounds for each FSRS-6 parameter, matching fsrs-rs `clip_fsrs6_parameters`
/// with `num_relearning_steps = 1` (the reference scheduling configuration).
///
/// `w[17]`/`w[18]` share a dynamic ceiling of 2.0; `w[19]` has a floor of 0.01
/// when short-term memory is enabled (reference default).
pub fn param_bounds(enable_short_term: bool) -> [(f64, f64); PARAM_COUNT] {
    let w17_w18_ceiling = 2.0;
    let w19_floor = if enable_short_term { 0.01 } else { 0.0 };
    [
        (S_MIN, INIT_S_MAX),
        (S_MIN, INIT_S_MAX),
        (S_MIN, INIT_S_MAX),
        (S_MIN, INIT_S_MAX),
        (D_MIN, D_MAX),
        (0.001, 4.0),
        (0.001, 4.0),
        (0.001, 0.75),
        (0.0, 4.5),
        (0.0, 0.8),
        (0.001, 3.5),
        (0.001, 5.0),
        (0.001, 0.25),
        (0.001, 0.9),
        (0.0, 4.0),
        (0.0, 1.0),
        (1.0, 6.0),
        (0.0, w17_w18_ceiling),
        (0.0, w17_w18_ceiling),
        (w19_floor, 0.8),
        (0.1, 0.8),
    ]
}

/// Clamp parameters into the reference bounds.
///
/// Non-finite values are replaced by the corresponding default before clamping,
/// so the result is always finite and within bounds.
pub fn clamp_params(params: [f64; PARAM_COUNT], enable_short_term: bool) -> [f64; PARAM_COUNT] {
    let bounds = param_bounds(enable_short_term);
    let mut out = [0.0; PARAM_COUNT];
    for (i, ((low, high), value)) in bounds.iter().zip(params.iter()).enumerate() {
        let v = if value.is_finite() { *value } else { DEFAULT_PARAMS[i] };
        out[i] = v.clamp(*low, *high);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_are_within_bounds() {
        assert_eq!(clamp_params(DEFAULT_PARAMS, true), DEFAULT_PARAMS);
    }

    #[test]
    fn clamp_replaces_non_finite_and_honors_bounds() {
        let mut params = DEFAULT_PARAMS;
        params[0] = f64::NAN;
        params[4] = 1e9;
        params[20] = 0.0;
        let clamped = clamp_params(params, true);
        assert_eq!(clamped[0], DEFAULT_PARAMS[0]);
        assert_eq!(clamped[4], D_MAX);
        assert_eq!(clamped[20], 0.1);
        assert!(clamped.iter().all(|v| v.is_finite()));
    }
}
