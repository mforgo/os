"""Scheduler/session blueprint."""

from __future__ import annotations

import re
import uuid
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import (
    ApiError,
    NotFoundError,
    UnavailableError,
    ValidationProblem,
    error_response,
)
from app import fsrs

try:
    from app import skills
    from app import skills_plan
    from app.db import get_db
except ImportError:
    skills = None  # type: ignore[assignment]
    skills_plan = None  # type: ignore[assignment]
    get_db = None  # type: ignore[assignment]

scheduler_bp = Blueprint("scheduler", __name__)

# In-process store as fallback
_SESSIONS: dict[str, dict[str, Any]] = {}

_STREAK_CORRECT_TAG = "streak-correct-3"
_STREAK_WRONG_TAG = "streak-wrong-3"
_STREAK_WRONG_PRIORITY = 100.0


def _has_tag(raw_tags: Any, tag: str) -> bool:
    if not isinstance(raw_tags, str):
        return False
    return tag in {token for token in raw_tags.split() if token}


# A card belongs to ONE large deck; tags are the topic slices inside it. Tags
# are normalised so `tachi-waza`, `tachi_waza` and `tachi waza` all mean the
# same thing. Commas separate tag *names* (a name may contain spaces); without
# commas, whitespace separates individual tags. `tag_match=all` (default) means
# every requested tag must be present, `any` means at least one.
def _tag_words(raw: Any) -> tuple[str, ...]:
    text = str(raw or "").strip().lower().replace("_", " ").replace("-", " ")
    return tuple(token for token in re.split(r"\s+", text) if token)


def _parse_tags(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        # A list is an explicit list of tag *names*, so one item may contain
        # spaces ("tachi waza"). Commas inside an item still separate names.
        parts: list[str] = []
        for item in value:
            text = str(item)
            parts.extend(text.split(",") if "," in text else [text])
    elif isinstance(value, str):
        parts = value.split(",") if "," in value else value.split()
    else:
        raise ValidationProblem("tags must be a string or a list of strings")
    normalized: list[str] = []
    for part in parts:
        words = _tag_words(part)
        if words:
            phrase = " ".join(words)
            if phrase not in normalized:
                normalized.append(phrase)
    return tuple(normalized)


def _parse_tag_match(value: Any) -> str:
    mode = "all" if value is None else str(value).strip().lower()
    if mode not in {"all", "any"}:
        raise ValidationProblem("tag_match must be 'all' or 'any'")
    return mode


def _contains_phrase(words: tuple[str, ...], phrase: str) -> bool:
    needle = tuple(phrase.split())
    if not needle:
        return True
    size = len(needle)
    return any(words[index : index + size] == needle for index in range(len(words) - size + 1))


def _matches_tags(raw_tags: Any, wanted: tuple[str, ...], mode: str) -> bool:
    if not wanted:
        return True
    words = _tag_words(raw_tags)
    hits = (_contains_phrase(words, tag) for tag in wanted)
    return all(hits) if mode == "all" else any(hits)


@scheduler_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _load_session_cards(
    deck_id: Any,
    *,
    tags: tuple[str, ...] = (),
    tag_match: str = "all",
) -> list[dict[str, Any]]:
    """Load review candidates from cards.db (shared by session + plan)."""
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    cards: list[dict[str, Any]] = []
    try:
        db = get_db("cards")
        sql = """
            SELECT c.id, c.note_id, c.deck_id, c.ord, c.due, n.tags AS note_tags,
                   cs.stability, cs.difficulty, cs.last_review,
                   cs.lapses, cs.reps, cs.state
            FROM cards c
            JOIN notes n ON n.id = c.note_id
            LEFT JOIN card_states cs ON cs.card_id = c.id
            WHERE 1=1
        """
        params: list[Any] = []
        if deck_id is not None:
            sql += " AND c.deck_id = ?"
            params.append(deck_id)
        sql += " ORDER BY c.id ASC"
        for row in db.execute(sql, params):
            card = dict(row)
            if _has_tag(card.get("note_tags"), _STREAK_CORRECT_TAG):
                continue
            if not _matches_tags(card.get("note_tags"), tags, tag_match):
                continue
            if _has_tag(card.get("note_tags"), _STREAK_WRONG_TAG):
                card["priority"] = _STREAK_WRONG_PRIORITY
            cards.append(card)
    except ApiError:
        raise
    except Exception as e:
        # An empty queue must mean "nothing due", never "the read failed".
        current_app.logger.exception("Failed to load cards for session")
        raise ApiError(
            f"Failed to load cards for session: {e}",
            code="internal_error",
            status_code=500,
        ) from e
    return cards


@scheduler_bp.route("/scheduler/session", methods=["POST"])
def create_session():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    data = request.get_json(silent=True) or {}
    max_cards = data.get("max_cards", 20)
    easy_day_factor = data.get("easy_day_factor", 1.0)
    cooldown_seconds = data.get("cooldown_seconds", 0)
    sibling_key = data.get("sibling_key")
    tags = _parse_tags(data.get("tags"))
    tag_match = _parse_tag_match(data.get("tag_match"))

    cards = data.get("cards", [])
    if cards and tags:
        cards = [
            card
            for card in cards
            if _matches_tags(
                card.get("note_tags", card.get("tags")) if isinstance(card, dict) else None,
                tags,
                tag_match,
            )
        ]
    if not cards:
        cards = _load_session_cards(data.get("deck_id"), tags=tags, tag_match=tag_match)

    queue = fsrs.build_session(
        cards,
        max_cards=int(max_cards),
        easy_day_factor=float(easy_day_factor),
        cooldown_seconds=int(cooldown_seconds),
        sibling_key=sibling_key,
    )

    session_id = str(uuid.uuid4())
    session_data = {
        "session_id": session_id,
        "queue": queue,
        "max_cards": max_cards,
        "easy_day_factor": easy_day_factor,
        "cooldown_seconds": cooldown_seconds,
        "sibling_key": sibling_key,
        "tags": list(tags),
        "tag_match": tag_match,
    }
    _SESSIONS[session_id] = session_data

    return session_data, 201


@scheduler_bp.route("/scheduler/plan", methods=["GET"])
def session_plan():
    """Today's slots: review backlog vs. next gate-critical problem.

    Read-only: this never creates a session and never reorders existing review
    queues. Solve slots are proposed first so a large backlog cannot force
    solving out of the day (design/09 §8 v2).
    """
    if get_db is None or skills is None or skills_plan is None:
        raise UnavailableError("Session planner is unavailable")

    try:
        max_cards = int(request.args.get("max_cards", 20))
        max_solve = int(request.args.get("max_solve", 3))
    except (TypeError, ValueError) as exc:
        raise ValidationProblem("max_cards and max_solve must be integers") from exc
    deck_id = request.args.get("deck_id")
    if deck_id is not None:
        try:
            deck_id = int(deck_id)
        except ValueError as exc:
            raise ValidationProblem("deck_id must be an integer") from exc

    tags = _parse_tags(request.args.getlist("tags") or None)
    tag_match = _parse_tag_match(request.args.get("tag_match"))

    review_queue = fsrs.build_session(
        _load_session_cards(deck_id, tags=tags, tag_match=tag_match),
        max_cards=max_cards,
    )
    tree = skills.build_tree(get_db("meta"))
    plan = skills_plan.propose_session(tree, review_queue, max_solve=max_solve)
    plan["max_cards"] = max_cards
    plan["deck_id"] = deck_id
    plan["tags"] = list(tags)
    plan["tag_match"] = tag_match
    return plan


@scheduler_bp.route("/scheduler/session/<session_id>", methods=["GET"])
def get_session(session_id: str):
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    if session_id in _SESSIONS:
        return _SESSIONS[session_id]
    raise NotFoundError("Session not found")
