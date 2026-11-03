"""Scheduler/session blueprint."""

from __future__ import annotations

import uuid
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, ValidationProblem, error_response
from app import fsrs

try:
    from app.db import get_db
except ImportError:
    get_db = None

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


@scheduler_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@scheduler_bp.route("/scheduler/session", methods=["POST"])
def create_session():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    data = request.get_json(silent=True) or {}
    max_cards = data.get("max_cards", 20)
    easy_day_factor = data.get("easy_day_factor", 1.0)
    cooldown_seconds = data.get("cooldown_seconds", 0)
    sibling_key = data.get("sibling_key")

    cards = data.get("cards", [])

    if not cards:
        deck_id = data.get("deck_id")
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
            cur = db.execute(sql, params)
            rows = cur.fetchall()
            for row in rows:
                card = dict(row)
                if _has_tag(card.get("note_tags"), _STREAK_CORRECT_TAG):
                    continue
                if _has_tag(card.get("note_tags"), _STREAK_WRONG_TAG):
                    card["priority"] = _STREAK_WRONG_PRIORITY
                cards.append(card)
        except Exception as e:
            # An empty queue must mean "nothing due", never "the read failed".
            current_app.logger.exception("Failed to load cards for session")
            raise ApiError(
                f"Failed to load cards for session: {e}",
                code="internal_error",
                status_code=500,
            ) from e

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
    }
    _SESSIONS[session_id] = session_data

    return session_data, 201


@scheduler_bp.route("/scheduler/session/<session_id>", methods=["GET"])
def get_session(session_id: str):
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    if session_id in _SESSIONS:
        return _SESSIONS[session_id]
    raise NotFoundError("Session not found")
