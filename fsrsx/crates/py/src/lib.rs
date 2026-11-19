//! # fsrsx-py
//!
//! Thin PyO3 bindings for the fsrsx FSRS-6 engine (module `fsrsx`), per
//! design `02-fsrs-engine.md` §2.9 and `01-architecture.md` §1.8.
//!
//! Everything here is pure marshalling between Python objects and
//! [`fsrsx_core`]; no scheduling math lives in this layer. All fallible core
//! paths follow core semantics: `Option` returns become `None`, argument
//! contract violations become `ValueError`.

use fsrsx_core::{
    CardState as CoreCardState, CardStateKind, Fsrs6Scheduler, ReviewInput, Scheduler as _,
    SchedulerConfig, DEFAULT_PARAMS, PARAM_COUNT,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyType};

/// Effective `rt_weight` when `Scheduler(enable_rt=True)` is used without an
/// explicit `rt_weight`. RT metrics are logging/experimental (design §2.6).
const DEFAULT_RT_WEIGHT: f64 = 0.15;

// ---------------------------------------------------------------------------
// Shared helpers (pure, unit-testable)
// ---------------------------------------------------------------------------

/// Canonical Python spelling of a lifecycle state (round-trips with
/// [`str_to_kind`]).
fn kind_to_str(kind: CardStateKind) -> &'static str {
    match kind {
        CardStateKind::New => "new",
        CardStateKind::Learning => "learning",
        CardStateKind::Review => "review",
        CardStateKind::Relearning => "relearning",
    }
}

/// Parse the Python spelling of a lifecycle state; `None` for unknown names.
fn str_to_kind(s: &str) -> Option<CardStateKind> {
    match s {
        "new" => Some(CardStateKind::New),
        "learning" => Some(CardStateKind::Learning),
        "review" => Some(CardStateKind::Review),
        "relearning" => Some(CardStateKind::Relearning),
        _ => None,
    }
}

/// Serialize a core state into a JSON-able dict of its fields.
fn state_to_dict<'py>(py: Python<'py>, state: &CoreCardState) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    d.set_item("stability", state.stability)?;
    d.set_item("difficulty", state.difficulty)?;
    // Option<f64> maps to float | None automatically.
    d.set_item("retrievability", state.retrievability)?;
    d.set_item("last_review", state.last_review)?;
    d.set_item("lapses", state.lapses)?;
    d.set_item("reps", state.reps)?;
    d.set_item("state", kind_to_str(state.state))?;
    Ok(d)
}

/// Fetch a key from a dict, treating a missing key and `None` alike.
fn opt_item<'py>(
    d: &Bound<'py, PyDict>,
    key: &str,
) -> PyResult<Option<Bound<'py, PyAny>>> {
    match d.get_item(key)? {
        Some(v) if v.is_none() => Ok(None),
        other => Ok(other),
    }
}

/// Optional `f64` field of a dict; wrong types map to `ValueError`.
fn dict_f64(d: &Bound<'_, PyDict>, key: &str) -> PyResult<Option<f64>> {
    match opt_item(d, key)? {
        None => Ok(None),
        Some(v) => v
            .extract::<f64>()
            .map(Some)
            .map_err(|_| PyValueError::new_err(format!("`{key}` must be a number"))),
    }
}

/// Optional `i64` field of a dict; wrong types map to `ValueError`.
fn dict_i64(d: &Bound<'_, PyDict>, key: &str) -> PyResult<Option<i64>> {
    match opt_item(d, key)? {
        None => Ok(None),
        Some(v) => v
            .extract::<i64>()
            .map(Some)
            .map_err(|_| PyValueError::new_err(format!("`{key}` must be an integer"))),
    }
}

/// Optional `u32` field of a dict; negative or non-integer values map to
/// `ValueError` (no silent truncation).
fn dict_u32(d: &Bound<'_, PyDict>, key: &str) -> PyResult<Option<u32>> {
    match dict_i64(d, key)? {
        None => Ok(None),
        Some(v) => u32::try_from(v)
            .map(Some)
            .map_err(|_| PyValueError::new_err(format!("`{key}` must be a non-negative integer"))),
    }
}

// ---------------------------------------------------------------------------
// CardState
// ---------------------------------------------------------------------------

/// Memory state of a card: stability (days), difficulty (1–10), optional
/// retrievability, last review timestamp (epoch ms), lapse/repetition counts
/// and the lifecycle `state`.
///
/// Fields are readable and writable; `state` is the string `"new"`,
/// `"learning"`, `"review"` or `"relearning"`. Use [`CardState.to_dict`] /
/// [`CardState.from_dict`] for JSON-able interchange.
#[pyclass(name = "CardState", module = "fsrsx")]
#[derive(Clone)]
pub struct PyCardState {
    inner: CoreCardState,
}

#[pymethods]
impl PyCardState {
    /// Create a card state. All arguments are optional (new-card defaults).
    #[new]
    #[pyo3(signature = (stability = 0.0, difficulty = 0.0, retrievability = None, last_review = 0, lapses = 0, reps = 0, state = "new"))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        stability: f64,
        difficulty: f64,
        retrievability: Option<f64>,
        last_review: i64,
        lapses: u32,
        reps: u32,
        state: &str,
    ) -> PyResult<Self> {
        let state = str_to_kind(state)
            .ok_or_else(|| PyValueError::new_err(format!("unknown state {state:?}")))?;
        Ok(Self {
            inner: CoreCardState {
                stability,
                difficulty,
                retrievability,
                last_review,
                lapses,
                reps,
                state,
            },
        })
    }

    /// Memory stability in days (FSRS stability). Writable.
    #[getter]
    fn stability(&self) -> f64 {
        self.inner.stability
    }

    #[setter]
    fn set_stability(&mut self, value: f64) {
        self.inner.stability = value;
    }

    /// Memory difficulty on the FSRS 1–10 scale. Writable.
    #[getter]
    fn difficulty(&self) -> f64 {
        self.inner.difficulty
    }

    #[setter]
    fn set_difficulty(&mut self, value: f64) {
        self.inner.difficulty = value;
    }

    /// Estimated recall probability at the last review, or `None` when
    /// unknown. Writable (`float | None`).
    #[getter]
    fn retrievability(&self) -> Option<f64> {
        self.inner.retrievability
    }

    #[setter]
    fn set_retrievability(&mut self, value: Option<f64>) {
        self.inner.retrievability = value;
    }

    /// Timestamp of the last review in epoch milliseconds (`0` for new
    /// cards). Writable.
    #[getter]
    fn last_review(&self) -> i64 {
        self.inner.last_review
    }

    #[setter]
    fn set_last_review(&mut self, value: i64) {
        self.inner.last_review = value;
    }

    /// Number of lapses (Again answers in `Review` state). Writable.
    #[getter]
    fn lapses(&self) -> u32 {
        self.inner.lapses
    }

    #[setter]
    fn set_lapses(&mut self, value: u32) {
        self.inner.lapses = value;
    }

    /// Total number of reviews applied. Writable.
    #[getter]
    fn reps(&self) -> u32 {
        self.inner.reps
    }

    #[setter]
    fn set_reps(&mut self, value: u32) {
        self.inner.reps = value;
    }

    /// Lifecycle phase as a string: `"new"`, `"learning"`, `"review"` or
    /// `"relearning"`. Writable; unknown names raise `ValueError`.
    #[getter]
    fn state(&self) -> &'static str {
        kind_to_str(self.inner.state)
    }

    #[setter]
    fn set_state(&mut self, value: &str) -> PyResult<()> {
        self.inner.state = str_to_kind(value)
            .ok_or_else(|| PyValueError::new_err(format!("unknown state {value:?}")))?;
        Ok(())
    }

    /// Serialize to a JSON-able dict with keys `stability`, `difficulty`,
    /// `retrievability`, `last_review`, `lapses`, `reps`, `state`.
    fn to_dict<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        state_to_dict(py, &self.inner)
    }

    /// Rebuild a card from a dict produced by [`CardState.to_dict`] (or a
    /// `schedule()` outcome dict; unknown keys such as `interval_days` are
    /// ignored). Missing keys fall back to new-card defaults; `ValueError`
    /// on malformed values.
    #[staticmethod]
    fn from_dict(d: &Bound<'_, PyDict>) -> PyResult<Self> {
        let mut inner = CoreCardState::default();
        if let Some(v) = dict_f64(d, "stability")? {
            inner.stability = v;
        }
        if let Some(v) = dict_f64(d, "difficulty")? {
            inner.difficulty = v;
        }
        if let Some(v) = dict_f64(d, "retrievability")? {
            inner.retrievability = Some(v);
        }
        if let Some(v) = dict_i64(d, "last_review")? {
            inner.last_review = v;
        }
        if let Some(v) = dict_u32(d, "lapses")? {
            inner.lapses = v;
        }
        if let Some(v) = dict_u32(d, "reps")? {
            inner.reps = v;
        }
        if let Some(v) = opt_item(d, "state")? {
            let name = v.extract::<String>().map_err(|_| {
                PyValueError::new_err("`state` must be a string")
            })?;
            inner.state = str_to_kind(&name)
                .ok_or_else(|| PyValueError::new_err(format!("unknown state {name:?}")))?;
        }
        Ok(Self { inner })
    }

    fn __repr__(&self) -> String {
        format!(
            "CardState(stability={:?}, difficulty={:?}, retrievability={:?}, \
             last_review={}, lapses={}, reps={}, state={:?})",
            self.inner.stability,
            self.inner.difficulty,
            self.inner.retrievability,
            self.inner.last_review,
            self.inner.lapses,
            self.inner.reps,
            kind_to_str(self.inner.state),
        )
    }
}

// ---------------------------------------------------------------------------
// Scheduler
// ---------------------------------------------------------------------------

/// FSRS-6 scheduler.
///
/// ``Scheduler(desired_retention=0.9, enable_short_term=True, params=None,
/// *, enable_rt=False, interleave_with_siblings=False, rt_weight=None)``
///
/// `params` must be the 21 FSRS-6 weights (see ``Scheduler.default_params()``);
/// non-conforming lengths raise `ValueError`. All scheduling work is
/// delegated to `fsrsx-core`.
///
/// The last three arguments are keyword-only fsrsx extension flags
/// (design §2.2/§2.6). They are additive: existing positional callers keep
/// working unchanged. ``enable_rt=True`` selects a small default
/// ``rt_weight`` unless one is given explicitly; both are stored in the
/// sanitized core ``SchedulerConfig`` and readable via the matching
/// properties / ``fsrsx_flags()``. Sibling interleaving is applied by the
/// core session planner (which takes its own config), so the flag is
/// carried here for introspection and forward compatibility.
#[pyclass(name = "Scheduler", module = "fsrsx")]
#[derive(Clone)]
pub struct PyScheduler {
    inner: Fsrs6Scheduler,
}

#[pymethods]
impl PyScheduler {
    /// Create a scheduler. `params` is an optional list of exactly
    /// ``len(Scheduler.default_params())`` (21) floats; out-of-range or
    /// non-finite values are clamped by core, a wrong length raises
    /// `ValueError`. The keyword-only extension flags default to OFF so the
    /// reference behaviour is unchanged.
    #[new]
    #[pyo3(signature = (desired_retention = 0.9, enable_short_term = true, params = None, *, enable_rt = false, interleave_with_siblings = false, rt_weight = None))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        desired_retention: f64,
        enable_short_term: bool,
        params: Option<Vec<f64>>,
        enable_rt: bool,
        interleave_with_siblings: bool,
        rt_weight: Option<f64>,
    ) -> PyResult<Self> {
        let weights: [f64; PARAM_COUNT] = match params {
            None => DEFAULT_PARAMS,
            Some(v) => v.try_into().map_err(|v: Vec<f64>| {
                PyValueError::new_err(format!(
                    "params must contain exactly {PARAM_COUNT} values, got {}",
                    v.len()
                ))
            })?,
        };
        let rt_weight = match rt_weight {
            Some(value) => value,
            None if enable_rt => DEFAULT_RT_WEIGHT,
            None => 0.0,
        };
        let config = SchedulerConfig {
            desired_retention,
            enable_short_term,
            interleave_with_siblings,
            rt_weight,
            ..SchedulerConfig::default()
        };
        Ok(Self {
            inner: Fsrs6Scheduler::new(weights, config),
        })
    }

    /// True when a positive reaction-time weight is in effect (design §2.6).
    #[getter]
    fn enable_rt(&self) -> bool {
        self.inner.config().rt_weight > 0.0
    }

    /// Whether sibling interleaving was requested for derived session plans.
    #[getter]
    fn interleave_with_siblings(&self) -> bool {
        self.inner.config().interleave_with_siblings
    }

    /// Effective (sanitized) reaction-time weight; `0.0` means disabled.
    #[getter]
    fn rt_weight(&self) -> f64 {
        self.inner.config().rt_weight
    }

    /// All fsrsx extension flags as a JSON-able dict (design §2.2).
    fn fsrsx_flags(&self, py: Python<'_>) -> PyResult<Py<PyDict>> {
        let out = PyDict::new(py);
        out.set_item("enable_rt", self.enable_rt())?;
        out.set_item("interleave_with_siblings", self.interleave_with_siblings())?;
        out.set_item("rt_weight", self.rt_weight())?;
        out.set_item("enable_short_term", self.inner.config().enable_short_term)?;
        Ok(out.unbind())
    }

    /// The 21 default FSRS-6 parameters (classmethod).
    #[classmethod]
    fn default_params(_cls: &Bound<'_, PyType>) -> Vec<f64> {
        Fsrs6Scheduler::default_params().to_vec()
    }

    /// Compute the hypothetical post-review outcome for every rating without
    /// mutating the card.
    ///
    /// Returns a dict with keys ``again``/``hard``/``good``/``easy`` (ratings
    /// 1–4), each mapping to the resulting state fields (``stability``,
    /// ``difficulty``, ``retrievability``, ``last_review``, ``lapses``,
    /// ``reps``, ``state``) plus ``interval_days`` (float, may be
    /// fractional). `now_ms` is the current time in epoch milliseconds.
    #[pyo3(signature = (card, now_ms))]
    fn schedule(
        &self,
        card: PyRef<'_, PyCardState>,
        now_ms: i64,
        py: Python<'_>,
    ) -> PyResult<Py<PyDict>> {
        let result = self.inner.schedule(&card.inner, now_ms);
        let out = PyDict::new(py);
        for (name, outcome) in [
            ("again", &result.again),
            ("hard", &result.hard),
            ("good", &result.good),
            ("easy", &result.easy),
        ] {
            let entry = state_to_dict(py, &outcome.state)?;
            entry.set_item("interval_days", outcome.interval_days)?;
            out.set_item(name, entry)?;
        }
        Ok(out.unbind())
    }

    /// Apply one answer and return the new :class:`CardState`.
    ///
    /// * `rating`: 1 Again, 2 Hard, 3 Good, 4 Easy (values outside are
    ///   clamped, same as core).
    /// * `delta_t_days`: days since the previous review (negative is treated
    ///   as 0 by core).
    /// * `duration_ms`: answer duration in milliseconds (default -1; must fit
    ///   a 32-bit integer, else `ValueError`).
    /// * `same_day`: force the same-day (short-term) branch; `None` (default)
    ///   means "same day" exactly when `delta_t_days <= 0`.
    #[pyo3(signature = (card, rating, delta_t_days, duration_ms = -1, same_day = None))]
    fn review(
        &self,
        card: PyRef<'_, PyCardState>,
        rating: i64,
        delta_t_days: f64,
        duration_ms: i64,
        same_day: Option<bool>,
    ) -> PyResult<PyCardState> {
        let duration_ms = i32::try_from(duration_ms).map_err(|_| {
            PyValueError::new_err("duration_ms out of range for a 32-bit integer")
        })?;
        let input = ReviewInput {
            rating: rating.clamp(1, 4) as u8,
            delta_t_days,
            duration_ms,
            same_day: same_day.unwrap_or(delta_t_days <= 0.0),
        };
        Ok(PyCardState {
            inner: self.inner.review(&card.inner, input),
        })
    }

    /// Approximate a memory state from legacy SM-2 values: `ease` is Anki's
    /// ease factor (e.g. 2.5), `interval_days` the whole-day interval,
    /// `lapses` is copied into the result. Returns `None` when the
    /// conversion is undefined (non-finite ease / non-finite result, matching
    /// core); raises `ValueError` when `interval_days`/`lapses` do not fit
    /// their core integer types.
    #[pyo3(signature = (ease, interval_days, lapses = 0))]
    fn memory_state_from_sm2(
        &self,
        ease: f64,
        interval_days: i64,
        lapses: u32,
    ) -> PyResult<Option<PyCardState>> {
        // Core returns None for non-finite ease; mirror that before narrowing
        // the f64 → f32 conversion (huge finite values would saturate to inf
        // and core would also return None).
        if !ease.is_finite() {
            return Ok(None);
        }
        let interval_days = i32::try_from(interval_days).map_err(|_| {
            PyValueError::new_err("interval_days out of range for a 32-bit integer")
        })?;
        Ok(self
            .inner
            .memory_state_from_sm2(ease as f32, interval_days, lapses)
            .map(|inner| PyCardState { inner }))
    }
}

// ---------------------------------------------------------------------------
// Module
// ---------------------------------------------------------------------------

/// `fsrsx` — Python bindings for the research-grade FSRS-6 scheduler
/// (fsrsx-core). Thin marshalling only; see the fsrsx design docs.
#[pymodule]
fn fsrsx(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add("PARAM_COUNT", PARAM_COUNT)?;
    m.add("DEFAULT_PARAMS", DEFAULT_PARAMS.to_vec())?;
    m.add_class::<PyScheduler>()?;
    m.add_class::<PyCardState>()?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Rust-side unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn state_kind_strings_round_trip() {
        for kind in [
            CardStateKind::New,
            CardStateKind::Learning,
            CardStateKind::Review,
            CardStateKind::Relearning,
        ] {
            let s = kind_to_str(kind);
            assert_eq!(str_to_kind(s), Some(kind));
        }
        assert_eq!(str_to_kind("archived"), None);
    }

    #[test]
    fn default_params_length() {
        assert_eq!(PyScheduler::default_params_value().len(), PARAM_COUNT);
        assert_eq!(PARAM_COUNT, 21);
    }

    #[test]
    fn rejects_wrong_param_count() {
        assert!(PyScheduler::new(0.9, true, Some(vec![0.1; 5]), false, false, None).is_err());
        assert!(PyScheduler::new(0.9, true, Some(vec![0.1; 21]), false, false, None).is_ok());
        assert!(PyScheduler::new(0.9, true, None, false, false, None).is_ok());
    }

    #[test]
    fn extension_flags_are_stored_and_sanitized() {
        let plain = PyScheduler::new(0.9, true, None, false, false, None).unwrap();
        assert!(!plain.enable_rt());
        assert!(!plain.interleave_with_siblings());
        assert_eq!(plain.rt_weight(), 0.0);

        let enabled = PyScheduler::new(0.9, true, None, true, true, None).unwrap();
        assert!(enabled.enable_rt());
        assert!(enabled.interleave_with_siblings());
        assert_eq!(enabled.rt_weight(), DEFAULT_RT_WEIGHT);

        let custom = PyScheduler::new(0.9, true, None, false, true, Some(-4.0)).unwrap();
        assert!(!custom.enable_rt());
        assert!(custom.interleave_with_siblings());
        assert_eq!(custom.rt_weight(), 0.0); // negative weights clamp to off
    }

    #[test]
    fn schedule_new_card_has_positive_intervals() {
        let sched = PyScheduler::new(0.9, true, None, false, false, None).unwrap();
        let card = PyCardState::new(
            0.0,
            0.0,
            None,
            0,
            0,
            0,
            "new",
        )
        .unwrap();
        let result = sched.inner.schedule(&card.inner, 1_700_000_000_000);
        for outcome in [&result.again, &result.hard, &result.good, &result.easy] {
            assert!(outcome.interval_days > 0.0);
            assert!(outcome.state.stability.is_finite());
        }
        assert!(result.good.interval_days >= result.again.interval_days);
    }

    #[test]
    fn review_chain_new_good_then_lapse() {
        let sched = PyScheduler::new(0.9, true, None, false, false, None).unwrap();
        let new = PyCardState::new(0.0, 0.0, None, 0, 0, 0, "new").unwrap();
        let good = sched.review_ref(&new, 3, 0.0);
        assert_eq!(good.inner.state, CardStateKind::Review);
        assert_eq!(good.inner.reps, 1);
        assert_eq!(good.inner.lapses, 0);
        let again = sched.review_ref(&good, 1, 5.0);
        assert_eq!(again.inner.state, CardStateKind::Relearning);
        assert_eq!(again.inner.lapses, 1);
        assert_eq!(again.inner.reps, 2);
    }

    #[test]
    fn sm2_non_finite_ease_is_none() {
        let sched = PyScheduler::new(0.9, true, None, false, false, None).unwrap();
        assert!(sched.memory_state_from_sm2(f64::NAN, 10, 0).unwrap().is_none());
        assert!(sched.memory_state_from_sm2(f64::INFINITY, 10, 0).unwrap().is_none());
        let state = sched
            .memory_state_from_sm2(2.5, 10, 0)
            .unwrap()
            .expect("finite sm2 conversion must produce a state");
        assert!(state.inner.stability.is_finite() && state.inner.stability > 0.0);
    }

    impl PyScheduler {
        /// Test helper: classmethod body without a Python class argument.
        fn default_params_value() -> Vec<f64> {
            Fsrs6Scheduler::default_params().to_vec()
        }

        /// Test helper: `review` without a `PyRef` argument.
        fn review_ref(&self, card: &PyCardState, rating: i64, delta_t_days: f64) -> PyCardState {
            let input = ReviewInput {
                rating: rating.clamp(1, 4) as u8,
                delta_t_days,
                duration_ms: -1,
                same_day: delta_t_days <= 0.0,
            };
            PyCardState {
                inner: self.inner.review(&card.inner, input),
            }
        }
    }
}
