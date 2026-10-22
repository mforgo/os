"""FSRS adapter over fsrsx with a deterministic pure-Python fallback.

Contract (design/02-fsrs-engine.md §2.3–§2.5):

* ``CardState``/``UpdatedState`` are *this module's* dataclasses; the
  ``fsrsx`` extension carries its own, incompatible ``fsrsx.CardState``.
  Every crossing between the two representations goes through the explicit
  conversion helpers ``_to_fsrsx_card`` / ``_from_fsrsx_card`` /
  ``_updated_state_from_binding`` (constructor one way, ``.to_dict()`` the
  other; ``.from_dict()`` is exercised by the round-trip tests).
* When the extension is importable (``USING_RUST_BINDINGS``), ``review()``
  and ``build_scheduler()`` really delegate to it.  Binding failures are
  NOT silently swallowed: only ``(TypeError, ValueError, AttributeError)``
  are caught, recorded on the module-level ``LAST_BINDING_ERROR`` and then
  answered with the fallback; any other exception propagates so genuine
  programming errors stay visible.
* ``_fallback_review`` is NON-AUTHORITATIVE and deterministic — it exists
  only so hosts without the extension behave predictably (tests, dev).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import ModuleType
from typing import Any, Callable

try:
    import fsrsx  # type: ignore[import-untyped]
except (ImportError, OSError):  # missing or unloadable extension module
    fsrsx = None  # type: ignore[assignment]

#: The API surface this adapter requires from the binding.
_BINDING_API = ("CardState", "Scheduler")


def _bindings_available(module: ModuleType | None) -> bool:
    """True when ``module`` exposes the binding API this adapter needs.

    A successful import is not proof the extension is present: from the repo
    root, ``fsrsx/`` (the Rust workspace) is an implicit namespace package on
    ``sys.path`` and imports as ``fsrsx`` while exposing none of this API.
    Probing the surface lets such a module fall back instead of failing deep
    inside the adapter.
    """
    return module is not None and all(hasattr(module, name) for name in _BINDING_API)


USING_RUST_BINDINGS = _bindings_available(fsrsx)
if fsrsx is not None and not USING_RUST_BINDINGS:
    fsrsx = None  # type: ignore[assignment]

#: Last failure while crossing into the ``fsrsx`` binding (``None`` when the
#: most recent binding call succeeded, or when the binding path was never
#: attempted).  Set by :func:`review`/:func:`build_scheduler` so a degraded
#: fallback is always observable — never a silent degradation.
LAST_BINDING_ERROR: BaseException | None = None

#: Lifecycle spellings used by *this* module (canonical, capitalized).
_CARD_STATES = ("New", "Learning", "Review", "Relearning")

#: Lifecycle spellings accepted by the ``fsrsx`` binding (lowercase only —
#: ``fsrsx.CardState(state="Review")`` raises ``ValueError``).
_BINDING_STATES = ("new", "learning", "review", "relearning")

#: One queue position of a planned session is assumed to represent this many
#: seconds of study time; used to translate ``cooldown_seconds`` into a
#: minimum number of intervening non-sibling cards (design/02 §2.5 expresses
#: the sibling cooldown as "N other cards" / "queue position equivalent").
_NOMINAL_SECONDS_PER_POSITION = 10.0


@dataclass
class CardState:
    stability: float
    difficulty: float
    retrievability: float = 0.0
    last_review: int = 0
    lapses: int = 0
    reps: int = 0
    state: str = "New"  # New/Learning/Review/Relearning


@dataclass
class UpdatedState:
    stability: float
    difficulty: float
    retrievability: float = 0.0
    last_review: int = 0
    lapses: int = 0
    reps: int = 0
    state: str = "Review"


@dataclass
class ReviewInput:
    rating: int
    delta_t_days: float
    duration_ms: int = 0
    same_day: bool = False


# ---------------------------------------------------------------------------
# CardState <-> fsrsx.CardState conversion (explicit, unit-tested both ways)
# ---------------------------------------------------------------------------


def _state_to_binding(state: Any) -> str:
    """Module spelling (``"New"``…) -> binding spelling (``"new"``…).

    Raises ``ValueError`` for unknown states (mirrors the binding's own
    contract violation error).
    """
    normalized = str(state).strip().lower()
    if normalized not in _BINDING_STATES:
        raise ValueError(f"unknown card state {state!r}")
    return normalized


def _state_from_binding(state: Any) -> str:
    """Binding spelling (``"new"``…) -> module spelling (``"New"``…)."""
    normalized = str(state).strip().lower()
    if normalized not in _BINDING_STATES:
        raise ValueError(f"unknown fsrsx card state {state!r}")
    return normalized.capitalize()


def _to_fsrsx_card(card: CardState) -> Any:
    """This module's :class:`CardState` -> ``fsrsx.CardState`` (constructor).

    ``retrievability`` uses the binding's ``Option<f64>`` semantics: the
    module's sentinel ``0.0`` ("unknown / not computed") maps to ``None``.
    """
    if fsrsx is None:  # programming error: caller must check USING_RUST_BINDINGS
        raise RuntimeError("fsrsx extension is not available")
    retrievability = float(card.retrievability)
    return fsrsx.CardState(
        stability=float(card.stability),
        difficulty=float(card.difficulty),
        retrievability=None if retrievability == 0.0 else retrievability,
        last_review=int(card.last_review),
        lapses=int(card.lapses),
        reps=int(card.reps),
        state=_state_to_binding(card.state),
    )


def _from_fsrsx_card(card: Any) -> CardState:
    """``fsrsx.CardState`` -> this module's :class:`CardState` (via ``.to_dict()``)."""
    data = card.to_dict()
    retrievability = data.get("retrievability")
    return CardState(
        stability=float(data["stability"]),
        difficulty=float(data["difficulty"]),
        retrievability=0.0 if retrievability is None else float(retrievability),
        last_review=int(data["last_review"]),
        lapses=int(data["lapses"]),
        reps=int(data["reps"]),
        state=_state_from_binding(data["state"]),
    )


def _updated_state_from_binding(card: Any) -> UpdatedState:
    """``fsrsx.CardState`` -> this module's :class:`UpdatedState` (via ``.to_dict()``)."""
    data = card.to_dict()
    retrievability = data.get("retrievability")
    return UpdatedState(
        stability=float(data["stability"]),
        difficulty=float(data["difficulty"]),
        retrievability=0.0 if retrievability is None else float(retrievability),
        last_review=int(data["last_review"]),
        lapses=int(data["lapses"]),
        reps=int(data["reps"]),
        state=_state_from_binding(data["state"]),
    )


# ---------------------------------------------------------------------------
# Deterministic non-authoritative fallback
# ---------------------------------------------------------------------------


def _clamp(x: float, lo: float, hi: float) -> float:
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def _fallback_review(card_state: CardState, rating: int, delta_t_days: float, duration_ms: int = 0, **_: Any) -> UpdatedState:
    """Deterministic pure-Python fallback FSRS-lite update.

    NON-AUTHORITATIVE: this is a simplified, deterministic update model
    (clamped bounds, next interval derived from stability + requested
    retention) kept only for hosts/tests without the ``fsrsx`` extension.
    The Rust engine (fsrsx) is the source of truth whenever it is
    importable.
    """
    stability = float(card_state.stability) if card_state.stability > 0 else 0.0
    difficulty = float(card_state.difficulty) if card_state.difficulty > 0 else 0.3
    lapses = int(card_state.lapses)
    reps = int(card_state.reps)

    # Simplified update logic (deterministic)
    if rating == 1:  # Again
        lapses = lapses + 1
        reps = reps + 1
        # Drop stability significantly, increase difficulty
        stability = _clamp(stability * 0.2, 0.01, 36500.0)
        difficulty = _clamp(difficulty + 0.15, 0.0, 10.0)
    elif rating == 2:  # Hard
        reps = reps + 1
        stability = _clamp(stability * 0.5, 0.01, 36500.0)
        difficulty = _clamp(difficulty + 0.08, 0.0, 10.0)
    elif rating == 3:  # Good
        reps = reps + 1
        stability = _clamp(stability * 1.3 + max(0.0, delta_t_days) * 0.01, 0.01, 36500.0)
        difficulty = _clamp(difficulty - 0.05, 0.0, 10.0)
    elif rating == 4:  # Easy
        reps = reps + 1
        stability = _clamp(stability * 1.8 + max(0.0, delta_t_days) * 0.02, 0.01, 36500.0)
        difficulty = _clamp(difficulty - 0.1, 0.0, 10.0)
    else:
        reps = reps + 1
        stability = _clamp(stability * 1.0, 0.01, 36500.0)

    retrievability = (
        max(0.0, min(1.0, math.exp(math.log(0.9) * max(0.0, delta_t_days) / max(0.01, stability))))
        if stability > 0
        else 0.0
    )

    # Mirror the fsrsx engine: the review timestamp advances by the elapsed
    # delta (epoch ms), truncating toward zero like Rust's `f64 as i64`.
    last_review = int(card_state.last_review) + int(delta_t_days * 86400000)

    return UpdatedState(
        stability=stability,
        difficulty=difficulty,
        retrievability=retrievability,
        last_review=last_review,
        lapses=lapses,
        reps=reps,
        state="Review",
    )


class _FallbackScheduler:
    """Deterministic non-authoritative fallback scheduler (see module doc)."""

    def review(
        self,
        card_state: CardState,
        rating: int,
        delta_t_days: float,
        duration_ms: int = 0,
        **kwargs: Any,
    ) -> UpdatedState:
        return _fallback_review(card_state, rating, delta_t_days, duration_ms, **kwargs)


# ---------------------------------------------------------------------------
# Rust-backed scheduler
# ---------------------------------------------------------------------------


def _new_binding_scheduler() -> Any:
    """Fresh ``fsrsx.Scheduler`` with engine defaults (0.9, short-term on)."""
    if fsrsx is None:  # programming error: caller must check USING_RUST_BINDINGS
        raise RuntimeError("fsrsx extension is not available")
    return fsrsx.Scheduler()


def _review_with_binding(
    scheduler_factory: Callable[[], Any],
    card_state: CardState,
    rating: int,
    delta_t_days: float,
    duration_ms: int = 0,
    **kwargs: Any,
) -> UpdatedState:
    """Run one review through the ``fsrsx`` binding with proper conversion.

    Contract violations (``TypeError``/``ValueError``/``AttributeError``)
    are recorded on ``LAST_BINDING_ERROR`` and answered with the fallback;
    anything else propagates.  Success clears ``LAST_BINDING_ERROR``.
    """
    global LAST_BINDING_ERROR
    try:
        scheduler = scheduler_factory()
        binding_card = _to_fsrsx_card(card_state)
        # Only `same_day` is part of the binding contract; other extras are
        # ignored (the fallback ignores them too, see `**_` there).
        result = scheduler.review(
            binding_card,
            rating=int(rating),
            delta_t_days=float(delta_t_days),
            duration_ms=int(duration_ms),
            same_day=kwargs.get("same_day"),
        )
        updated = _updated_state_from_binding(result)
    except (TypeError, ValueError, AttributeError) as exc:
        LAST_BINDING_ERROR = exc  # pyright: ignore[reportConstantRedefinition]
        return _fallback_review(card_state, rating, delta_t_days, duration_ms, **kwargs)
    LAST_BINDING_ERROR = None  # pyright: ignore[reportConstantRedefinition]
    return updated


class _RustScheduler:
    """``fsrsx.Scheduler`` behind this module's CardState/UpdatedState contract."""

    def __init__(self, scheduler: Any) -> None:
        self._binding = scheduler

    @property
    def binding(self) -> Any:
        """The underlying raw ``fsrsx.Scheduler`` (fsrsx types only)."""
        return self._binding

    def review(
        self,
        card_state: CardState,
        rating: int,
        delta_t_days: float,
        duration_ms: int = 0,
        **kwargs: Any,
    ) -> UpdatedState:
        return _review_with_binding(
            lambda: self._binding, card_state, rating, delta_t_days, duration_ms, **kwargs
        )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _scheduler_kwargs(config: Any) -> dict[str, Any]:
    """Normalize ``build_scheduler`` config into ``fsrsx.Scheduler`` kwargs.

    ``None`` -> engine defaults; a number -> ``desired_retention``; a mapping
    -> passed through as keyword arguments (``desired_retention``,
    ``enable_short_term``, ``params``).  Anything else raises ``TypeError``.
    """
    if config is None:
        return {}
    if isinstance(config, bool):
        raise TypeError("scheduler config must not be a bool")
    if isinstance(config, (int, float)):
        return {"desired_retention": float(config)}
    if isinstance(config, Mapping):
        return dict(config)
    raise TypeError(f"unsupported scheduler config: {type(config).__name__}")


def build_scheduler(config: Any = None) -> Any:
    """Build a scheduler: fsrsx-backed when the extension is importable.

    Returns :class:`_RustScheduler` (review accepts this module's
    ``CardState`` and returns ``UpdatedState``) or — when the extension is
    absent or the config violates the binding contract (recorded on
    ``LAST_BINDING_ERROR``) — the deterministic non-authoritative
    :class:`_FallbackScheduler`.

    ``config``: ``None`` (engine defaults), a number (``desired_retention``)
    or a mapping with ``desired_retention``/``enable_short_term``/``params``.
    """
    global LAST_BINDING_ERROR
    if USING_RUST_BINDINGS and fsrsx is not None:
        try:
            scheduler = fsrsx.Scheduler(**_scheduler_kwargs(config))
        except (TypeError, ValueError, AttributeError) as exc:
            LAST_BINDING_ERROR = exc  # pyright: ignore[reportConstantRedefinition]
        else:
            LAST_BINDING_ERROR = None  # pyright: ignore[reportConstantRedefinition]
            return _RustScheduler(scheduler)
    return _FallbackScheduler()


def review(card_state: CardState, rating: int, delta_t_days: float, duration_ms: int = 0, **kwargs: Any) -> UpdatedState:
    """Apply one answer (rating 1..4) and return the updated card state.

    Delegates to the ``fsrsx`` engine when importable; binding contract
    violations are recorded on ``LAST_BINDING_ERROR`` and answered with the
    deterministic non-authoritative fallback, everything else propagates.
    """
    if USING_RUST_BINDINGS and fsrsx is not None:
        return _review_with_binding(
            _new_binding_scheduler, card_state, rating, delta_t_days, duration_ms, **kwargs
        )
    return _fallback_review(card_state, rating, delta_t_days, duration_ms, **kwargs)


# ---------------------------------------------------------------------------
# Session planner (design/02-fsrs-engine.md §2.5)
# ---------------------------------------------------------------------------


def _field(card: Any, name: str, default: Any = None) -> Any:
    """Read ``name`` from a dict-like card or an object with attributes."""
    if isinstance(card, Mapping):
        return card.get(name, default)
    return getattr(card, name, default)


def _to_float(value: Any, default: float = 0.0) -> float:
    """Coerce to float; non-numeric or NaN -> ``default`` (never NaN keys)."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if result != result:  # NaN would break the total order of the sort key
        return default
    return result


def _session_priority(card: Any, priority_key: str | None) -> float:
    """Priority score — HIGHER sorts first.

    1. The card's explicit priority field (``priority_key`` if given,
       else ``"priority"``) when present and numeric.
    2. Otherwise derived from lifecycle state (design/02 §2.5 "due/learning
       first"): ``learning``/``relearning`` -> 2, ``review`` (assumed due in
       a session queue) -> 1, ``new`` -> 0; unknown state falls back to
       "reviewed" when the card carries stability > 0, else "new".
    """
    raw = _field(card, priority_key or "priority", None)
    if raw is not None:
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass  # non-numeric priority -> derive from state
    state = str(_field(card, "state", "") or "").strip().lower()
    if state in ("learning", "relearning"):
        return 2.0
    if state == "review":
        return 1.0
    if state == "new":
        return 0.0
    return 1.0 if _to_float(_field(card, "stability", 0.0)) > 0.0 else 0.0


def _session_sort_key(card: Any, index: int, priority_key: str | None) -> tuple[Any, ...]:
    """Total, deterministic order for the session queue.

    ``(priority DESC, stability ASC, last_seen ASC, input index)`` — weaker
    memories first within a priority band, least-recently-seen first, and
    the original input index as the final tie-breaker so ordering never
    depends on dict/set iteration (design/02 §2.5).
    """
    return (
        -_session_priority(card, priority_key),
        _to_float(_field(card, "stability", 0.0)),
        _to_float(_field(card, "last_seen", 0.0)),
        index,
    )


def _is_new(card: Any) -> bool:
    """New-card test: ``state == "new"``; without state, stability <= 0."""
    state = _field(card, "state", None)
    if state is not None:
        return str(state).strip().lower() == "new"
    return _to_float(_field(card, "stability", 0.0)) <= 0.0


def _sibling_group(card: Any, sibling_key: str | None) -> Any:
    """Sibling group value for ``card``, or ``None`` when it has no siblings.

    Cards missing the sibling field are treated as having NO siblings (they
    are never cooldown-blocked).  Unhashable values are grouped by their
    string form so arbitrary JSON never crashes the planner.
    """
    if not sibling_key:
        return None
    value = _field(card, sibling_key, None)
    if value is None:
        return None
    try:
        _ = hash(value)
    except TypeError:
        return str(value)
    return value


def _cooldown_positions(cooldown_seconds: Any) -> int:
    """Translate ``cooldown_seconds`` into a minimum number of intervened cards.

    INTERPRETATION (documented per design/02 §2.5, which expresses the gap
    as "queue position equivalent / N other cards"): one queue position is
    assumed to cost ``_NOMINAL_SECONDS_PER_POSITION`` (10) seconds of study
    time, so the cooldown is ``ceil(cooldown_seconds / 10)`` non-sibling
    cards that must be queued between two selections sharing a sibling key.
    ``cooldown_seconds <= 0`` disables the cooldown.
    """
    seconds = float(cooldown_seconds)
    if seconds <= 0:
        return 0
    return max(1, math.ceil(seconds / _NOMINAL_SECONDS_PER_POSITION))


def build_session(
    cards: list[Any],
    *,
    max_cards: int | None = 20,
    easy_day_factor: float = 1.0,
    cooldown_seconds: int = 0,
    sibling_key: str | None = None,
    priority_key: str | None = None,
) -> list[Any]:
    """Build a deterministic study session queue (design/02-fsrs-engine.md §2.5).

    Ordering: cards are ranked by ``(priority DESC, stability ASC,
    last_seen ASC, input index)`` — see :func:`_session_sort_key`.  Priority
    comes from the ``priority_key`` field (default ``"priority"``) or, when
    absent/non-numeric, is derived from lifecycle state (learning/relearning
    > due review > new).  Ties always fall back to the original input index,
    so two runs over the same input yield the identical ordering (no
    dict/set iteration anywhere).

    Sibling cooldown (``cooldown_seconds``, ``sibling_key``): after a card
    is selected, the next card with the same ``sibling_key`` value may only
    be selected once at least ``ceil(cooldown_seconds / 10)`` OTHER
    non-sibling cards have been queued in between (one queue position is
    assumed to take ~10 s of study time).  Selection is a greedy multi-pass
    over the ranked list: cooldown-blocked siblings are deferred to a later
    pass and picked up as soon enough other cards intervened; if the queue
    fills (or nothing else remains) before the cooldown can be satisfied,
    the later sibling is dropped from the session.  Cards missing the
    sibling field, or ``sibling_key=None``, are never cooldown-blocked.

    Easy-day load balancing (``easy_day_factor``): new cards may occupy at
    most ``floor(easy_day_factor * max_cards)`` queue slots (clamped to
    ``[0, max_cards]``).  ``1.0`` (default) imposes no restriction beyond
    ``max_cards``; ``0.5`` admits at most half the session as new cards;
    ``0`` admits no new cards (reviews still fill the queue).  A card counts
    as new when ``state == "new"``, or — absent state — when its stability
    is <= 0.

    ``max_cards`` caps the total queue length (``None`` = no cap; <= 0
    yields an empty queue).  Returns the original card objects unchanged,
    in queue order.
    """
    items = list(cards)
    limit = len(items) if max_cards is None else max(0, int(max_cards))
    factor = float(easy_day_factor)
    new_quota = max(0, min(limit, math.floor(factor * limit)))
    cooldown_positions = _cooldown_positions(cooldown_seconds)

    ranked = [
        card
        for _, card in sorted(
            enumerate(items),
            key=lambda pair: _session_sort_key(pair[1], pair[0], priority_key),
        )
    ]

    selected: list[Any] = []
    last_pos: dict[Any, int] = {}
    new_count = 0
    pending = ranked

    while len(selected) < limit and pending:
        progressed = False
        deferred: list[Any] = []
        for card in pending:
            group = _sibling_group(card, sibling_key)
            if group is not None and group in last_pos:
                # Non-sibling cards queued since that sibling was selected.
                if len(selected) - last_pos[group] - 1 < cooldown_positions:
                    deferred.append(card)
                    continue
            if _is_new(card) and new_count >= new_quota:
                deferred.append(card)  # quota never shrinks; dropped next pass
                continue
            selected.append(card)
            if group is not None:
                last_pos[group] = len(selected) - 1
            if _is_new(card):
                new_count += 1
            progressed = True
            if len(selected) >= limit:
                break
        if not progressed or len(selected) >= limit:
            break
        pending = deferred

    return selected
