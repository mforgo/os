"""Unit tests for the FSRS adapter (src/app/fsrs.py).

Covers the three defect classes this adapter must not regress on:

* DEFECT A — the Rust path must actually execute when ``fsrsx`` is
  importable (conversion helpers, direct comparison against a raw
  ``fsrsx.Scheduler().review(...)``, ``LAST_BINDING_ERROR`` observability).
* DEFECT B — the pure-Python fallback must keep the review timestamp
  (``last_review`` advances by ``delta_t_days`` in epoch ms).
* No silent swallowing — narrow excepts only; unexpected exceptions
  propagate.
"""

from __future__ import annotations

import inspect
import re
from types import ModuleType
from typing import Any

import pytest

from app import fsrs

needs_bindings = pytest.mark.skipif(
    not fsrs.USING_RUST_BINDINGS, reason="fsrsx extension not importable"
)


@pytest.fixture(autouse=True)
def _reset_binding_error():
    fsrs.LAST_BINDING_ERROR = None
    yield
    fsrs.LAST_BINDING_ERROR = None


def _card(**overrides) -> fsrs.CardState:
    fields: dict[str, Any] = dict(
        stability=1.0,
        difficulty=0.3,
        retrievability=0.0,
        last_review=0,
        lapses=0,
        reps=0,
        state="New",
    )
    fields.update(overrides)
    return fsrs.CardState(**fields)


# ---------------------------------------------------------------------------
# DEFECT A: the Rust path is really exercised
# ---------------------------------------------------------------------------


@needs_bindings
def test_review_matches_direct_fsrsx_scheduler_review():
    """fsrs.review() output == raw fsrsx conversion, not the fallback."""
    card = _card()
    out = fsrs.review(card, 3, 5.0, duration_ms=1200)

    binding_card = fsrs.fsrsx.CardState(
        stability=1.0,
        difficulty=0.3,
        retrievability=None,
        last_review=0,
        lapses=0,
        reps=0,
        state="new",
    )
    direct = fsrs.fsrsx.Scheduler().review(
        binding_card, rating=3, delta_t_days=5.0, duration_ms=1200, same_day=None
    )

    assert fsrs.LAST_BINDING_ERROR is None
    assert out.stability == pytest.approx(direct.stability)
    assert out.difficulty == pytest.approx(direct.difficulty)
    assert out.retrievability == pytest.approx(direct.retrievability)
    assert out.last_review == direct.last_review
    assert out.lapses == direct.lapses
    assert out.reps == direct.reps
    assert out.state == direct.state.capitalize()

    # ...and provably NOT the non-authoritative fallback (DEFECT A guard).
    fallback = fsrs._fallback_review(card, 3, 5.0, duration_ms=1200)
    assert out != fallback
    assert out.stability != pytest.approx(fallback.stability)


@needs_bindings
def test_review_does_not_invoke_fallback_when_bindings_available(monkeypatch):
    """If the fallback runs while bindings are importable, DEFECT A is back."""
    def boom(*args, **kwargs):
        raise AssertionError("fallback must not run when fsrsx is importable")

    monkeypatch.setattr(fsrs, "_fallback_review", boom)
    out = fsrs.review(_card(), 4, 2.0, duration_ms=500)
    assert isinstance(out, fsrs.UpdatedState)
    assert fsrs.LAST_BINDING_ERROR is None


@needs_bindings
def test_dataclass_to_fsrsx_conversion_is_called(monkeypatch):
    """The module dataclass is converted through the explicit helper."""
    calls = []
    original = fsrs._to_fsrsx_card

    def spy(card):
        calls.append(card)
        return original(card)

    monkeypatch.setattr(fsrs, "_to_fsrsx_card", spy)
    fsrs.review(_card(), 3, 1.0, duration_ms=10)
    assert len(calls) == 1
    assert isinstance(calls[0], fsrs.CardState)
    assert fsrs.LAST_BINDING_ERROR is None


@needs_bindings
def test_narrow_except_records_binding_contract_violation(monkeypatch):
    """TypeError from the binding path is recorded, not silently dropped."""
    def bad(card):
        raise TypeError("conversion exploded")

    monkeypatch.setattr(fsrs, "_to_fsrsx_card", bad)
    card = _card()
    out = fsrs.review(card, 3, 5.0, duration_ms=100)
    assert isinstance(fsrs.LAST_BINDING_ERROR, TypeError)
    assert out == fsrs._fallback_review(card, 3, 5.0, duration_ms=100)


@needs_bindings
def test_invalid_state_records_value_error_and_falls_back():
    """Contract violations (ValueError) stay observable on LAST_BINDING_ERROR."""
    out = fsrs.review(_card(state="Suspended"), 3, 5.0, duration_ms=100)
    assert isinstance(fsrs.LAST_BINDING_ERROR, ValueError)
    assert out == fsrs._fallback_review(_card(state="Suspended"), 3, 5.0, duration_ms=100)


@needs_bindings
def test_unexpected_exception_propagates(monkeypatch):
    """Anything outside (TypeError, ValueError, AttributeError) must surface."""
    def boom(card):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(fsrs, "_to_fsrsx_card", boom)
    with pytest.raises(RuntimeError, match="kaboom"):
        fsrs.review(_card(), 3, 1.0, duration_ms=10)


def test_fallback_used_when_bindings_absent():
    """Without the extension review() is the deterministic fallback."""
    if fsrs.USING_RUST_BINDINGS:
        pytest.skip("fsrsx importable in this environment")
    card = _card()
    out = fsrs.review(card, 3, 5.0, duration_ms=100)
    assert out == fsrs._fallback_review(card, 3, 5.0, duration_ms=100)
    assert fsrs.LAST_BINDING_ERROR is None


def test_incomplete_module_is_not_mistaken_for_the_extension():
    """A module exposing none of the binding API is not the extension.

    From the repo root, ``fsrsx/`` (the Rust workspace) is an implicit
    namespace package: ``import fsrsx`` succeeds, so a naive availability
    check would advertise the Rust path and fail later with ``AttributeError``.
    """
    namespace_like = ModuleType("fsrsx")
    assert not fsrs._bindings_available(namespace_like)

    partial = ModuleType("fsrsx")
    partial.CardState = object  # type: ignore[attr-defined]
    assert not fsrs._bindings_available(partial)


def test_availability_tracks_the_actual_extension():
    """``USING_RUST_BINDINGS`` is only true for a module with the real API."""
    if fsrs.USING_RUST_BINDINGS:
        assert fsrs.fsrsx is not None
        assert fsrs._bindings_available(fsrs.fsrsx)
    else:
        assert fsrs.fsrsx is None


# ---------------------------------------------------------------------------
# Round-trip conversion in both directions
# ---------------------------------------------------------------------------


@needs_bindings
def test_roundtrip_module_to_binding_to_module():
    original = fsrs.CardState(
        stability=2.5,
        difficulty=4.0,
        retrievability=0.85,
        last_review=1_700_000_000_000,
        lapses=2,
        reps=7,
        state="Learning",
    )
    binding = fsrs._to_fsrsx_card(original)
    assert isinstance(binding, fsrs.fsrsx.CardState)
    assert binding.state == "learning"  # binding wants lowercase
    assert fsrs._from_fsrsx_card(binding) == original


@needs_bindings
def test_roundtrip_binding_to_module_to_binding():
    binding = fsrs.fsrsx.CardState(
        stability=3.25,
        difficulty=6.5,
        retrievability=0.42,
        last_review=1_700_000_000_000,
        lapses=1,
        reps=9,
        state="relearning",
    )
    card = fsrs._from_fsrsx_card(binding)
    assert isinstance(card, fsrs.CardState)
    assert card.state == "Relearning"  # module canonical spelling is capitalized
    assert fsrs._to_fsrsx_card(card).to_dict() == binding.to_dict()


@needs_bindings
def test_roundtrip_through_to_dict_from_dict():
    """Full dict round trip using the binding's .from_dict()."""
    binding = fsrs.fsrsx.CardState(
        stability=7.5,
        difficulty=2.25,
        retrievability=0.9,
        last_review=42,
        lapses=0,
        reps=3,
        state="review",
    )
    rebuilt = fsrs.fsrsx.CardState.from_dict(binding.to_dict())
    assert rebuilt.to_dict() == binding.to_dict()
    assert fsrs._from_fsrsx_card(rebuilt) == fsrs._from_fsrsx_card(binding)


@needs_bindings
def test_retrievability_sentinel_maps_to_option_none():
    """Module 0.0 means 'unknown' -> binding None; values pass through."""
    assert fsrs._to_fsrsx_card(_card(retrievability=0.0)).retrievability is None
    assert fsrs._to_fsrsx_card(_card(retrievability=0.85)).retrievability == pytest.approx(0.85)

    binding = fsrs.fsrsx.CardState(stability=1.0, difficulty=1.0)  # default None
    assert fsrs._from_fsrsx_card(binding).retrievability == 0.0


@needs_bindings
def test_state_spellings_roundtrip():
    for state in fsrs._CARD_STATES:
        card = _card(state=state)
        binding = fsrs._to_fsrsx_card(card)
        assert binding.state == state.lower()
        assert fsrs._from_fsrsx_card(binding).state == state


# ---------------------------------------------------------------------------
# build_scheduler
# ---------------------------------------------------------------------------


@needs_bindings
def test_build_scheduler_prefers_rust_and_reviews():
    sched = fsrs.build_scheduler()
    assert isinstance(sched, fsrs._RustScheduler)
    out = sched.review(_card(), 3, 5.0, duration_ms=100)
    assert isinstance(out, fsrs.UpdatedState)
    assert fsrs.LAST_BINDING_ERROR is None

    direct = fsrs.review(_card(), 3, 5.0, duration_ms=100)
    assert out == direct


@needs_bindings
def test_build_scheduler_accepts_config_forms():
    assert isinstance(fsrs.build_scheduler(0.85), fsrs._RustScheduler)
    assert isinstance(
        fsrs.build_scheduler({"desired_retention": 0.8, "enable_short_term": True}),
        fsrs._RustScheduler,
    )
    assert fsrs.LAST_BINDING_ERROR is None


@needs_bindings
def test_build_scheduler_bad_config_is_recorded_and_degrades():
    sched = fsrs.build_scheduler({"bogus_key": 1})
    assert isinstance(sched, fsrs._FallbackScheduler)
    assert isinstance(fsrs.LAST_BINDING_ERROR, TypeError)
    # nonsense type likewise
    sched2 = fsrs.build_scheduler(object())
    assert isinstance(sched2, fsrs._FallbackScheduler)
    assert isinstance(fsrs.LAST_BINDING_ERROR, TypeError)


def test_build_scheduler_falls_back_without_bindings():
    if fsrs.USING_RUST_BINDINGS:
        pytest.skip("fsrsx importable in this environment")
    assert isinstance(fsrs.build_scheduler(), fsrs._FallbackScheduler)
    assert fsrs.LAST_BINDING_ERROR is None


# ---------------------------------------------------------------------------
# DEFECT B: fallback keeps the timestamp
# ---------------------------------------------------------------------------


def test_fallback_advances_last_review_timestamp():
    base = fsrs.CardState(
        stability=2.0, difficulty=5.0, last_review=1_700_000_000_000, state="Review"
    )
    out = fsrs._fallback_review(base, 3, 1.5, duration_ms=100)
    assert out.last_review == 1_700_000_000_000 + int(1.5 * 86_400_000)


def test_fallback_last_review_unchanged_for_zero_delta():
    base = fsrs.CardState(stability=2.0, difficulty=5.0, last_review=1_234, state="Review")
    out = fsrs._fallback_review(base, 3, 0.0, duration_ms=100)
    assert out.last_review == 1_234


def test_fallback_is_deterministic():
    card = fsrs.CardState(stability=3.0, difficulty=4.0, last_review=99, state="Review")
    runs = [fsrs._fallback_review(card, 1, 7.25, duration_ms=5) for _ in range(5)]
    assert all(run == runs[0] for run in runs)


# ---------------------------------------------------------------------------
# Source hygiene: no silent swallow, no dead branches
# ---------------------------------------------------------------------------


def test_source_has_no_silent_error_swallow():
    source = inspect.getsource(fsrs)
    assert not re.search(r"except\s+Exception\s*:", source), (
        "fsrs.py must not catch bare Exception (binding errors must be "
        "narrow and recorded on LAST_BINDING_ERROR)"
    )
    assert "if False" not in source, "fsrs.py must not contain if False dead code"
