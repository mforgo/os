"""Reviews blueprint — review action (POST) and review history (GET).

Design: design/05 §5.4 (on review record ``rating``/``delta_t_days``/
``duration_ms``/``sibling_key``, update card state, persist to
``reviews_fsrs``), design/02 §2.3 (``review_state`` numeric encoding
0 New / 1 Review / 2 Relearning / 3 Learning; ``delta_t_days`` negative
values treated as 0; a supplied ``delta_t_days`` wins over a derived one).

Conventions:
- ``reviews_fsrs.review_time`` and ``card_states.last_review`` are epoch
  milliseconds UTC (the apkg2fsrs export contract normalizes both to
  epoch ms).
- ``GET /reviews`` date filters (``start_date``/``end_date``) and the
  POST ``reviewed_at`` field accept either an epoch-milliseconds number
  or an ISO 8601 string; comparisons are inclusive against
  ``review_time`` (epoch ms UTC). Naive ISO datetimes are interpreted as
  UTC.
- Keyset pagination sorts by ``(review_time, id)`` ascending; the opaque
  cursor encodes the last returned pair.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, request

from app import fsrs
from app.errors import ApiError, NotFoundError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

reviews_bp = Blueprint("reviews", __name__)

# design/02 §2.3 numeric encoding of the card lifecycle (fsrsx
# CardStateKind::as_u8): 0 New, 1 Review, 2 Relearning, 3 Learning.
_STATE_INT_TO_NAME = {0: "New", 1: "Review", 2: "Relearning", 3: "Learning"}
_STATE_NAME_TO_INT = {name.lower(): value for value, name in _STATE_INT_TO_NAME.items()}

_VALID_RATINGS = frozenset({1, 2, 3, 4})

_MS_PER_DAY = 86_400_000.0
_STREAK_CORRECT_TAG = "streak-correct-3"
_STREAK_WRONG_TAG = "streak-wrong-3"


def _decode_cursor(cursor: str | None) -> tuple[Any, Any] | None:
    if not cursor:
        return None
    try:
        data = base64.urlsafe_b64decode(cursor.encode()).decode()
        obj = json.loads(data)
        if isinstance(obj, list) and len(obj) == 2:
            return obj[0], obj[1]
    except Exception:
        raise ValidationProblem("Invalid cursor")
    return None


def _encode_cursor(sort_key: Any, id_: Any) -> str:
    data = json.dumps([sort_key, id_], separators=(",", ":"))
    return base64.urlsafe_b64encode(data.encode()).decode()


def _state_to_int(value: Any, default: int = 1) -> int:
    """Normalize an FSRS state (name or encoding) to the design/02 int."""
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value if value in _STATE_INT_TO_NAME else default
    if isinstance(value, str):
        return _STATE_NAME_TO_INT.get(value.lower(), default)
    return default


def _parse_epoch_ms(value: Any, field: str) -> int:
    """Parse an epoch-milliseconds number or ISO 8601 string to epoch ms UTC."""
    if isinstance(value, bool):
        raise ValidationProblem(
            f"{field} must be epoch milliseconds or ISO 8601", status_code=422
        )
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(float(text))
        except ValueError:
            pass
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            raise ValidationProblem(
                f"{field} must be epoch milliseconds or ISO 8601", status_code=422
            )
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    raise ValidationProblem(
        f"{field} must be epoch milliseconds or ISO 8601", status_code=422
    )


def _parse_int_arg(name: str) -> int | None:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValidationProblem(f"{name} must be an integer", status_code=422)


def _split_tags(raw_tags: Any) -> list[str]:
    if not isinstance(raw_tags, str):
        return []
    return [token for token in raw_tags.split() if token]


def _join_tags(tags: list[str]) -> str:
    if not tags:
        return ""
    return f" {' '.join(tags)} "


def _streak_kind(db: Any, card_id: int, rating: int, review_id: int) -> str | None:
    """Classify the current review plus the two before it.

    The current rating is passed in explicitly (and its row excluded from the
    history query) so a back-dated ``reviewed_at`` cannot reorder the streak:
    the review just submitted is always the newest step. A single wrong answer
    therefore breaks a correct streak immediately instead of waiting for three
    more reviews.
    """
    rows = db.execute(
        "SELECT rating FROM reviews_fsrs WHERE card_id = ? AND id != ? "
        "ORDER BY review_time DESC, id DESC LIMIT 2",
        (card_id, review_id),
    ).fetchall()
    outcomes = [rating != 1]
    outcomes.extend(row["rating"] != 1 for row in rows)
    if len(outcomes) < 3:
        return None
    if all(outcomes):
        return "correct"
    if not any(outcomes):
        return "wrong"
    return None


def _apply_streak_tag(db: Any, note_id: int, raw_tags: Any, kind: str | None) -> str:
    """Replace the streak tags with the one matching ``kind``.

    ``None`` means the streak is broken (or still too short): both streak tags
    are removed instead of leaving a stale one behind.
    """
    tags = _split_tags(raw_tags)
    filtered = [tag for tag in tags if tag not in {_STREAK_CORRECT_TAG, _STREAK_WRONG_TAG}]
    if kind == "correct":
        filtered.append(_STREAK_CORRECT_TAG)
    elif kind == "wrong":
        filtered.append(_STREAK_WRONG_TAG)
    seen: set[str] = set()
    deduped: list[str] = []
    for tag in filtered:
        if tag not in seen:
            seen.add(tag)
            deduped.append(tag)
    joined = _join_tags(deduped)
    db.execute("UPDATE notes SET tags = ? WHERE id = ?", (joined, note_id))
    return joined


@reviews_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@reviews_bp.route("/reviews", methods=["GET"])
def list_reviews():
    """List review history, oldest first, keyset-paginated.

    Filters: ``card_id``, ``deck_id`` (joined through ``cards``),
    ``start_date``/``end_date`` (inclusive; epoch milliseconds or ISO
    8601, both compared against ``reviews_fsrs.review_time`` which is
    epoch ms UTC). Pagination: opaque ``cursor`` (from ``next_cursor``)
    + ``limit`` (default 50, clamped to 1..1000); sort key is
    ``(review_time, id)`` ascending.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    card_id = _parse_int_arg("card_id")
    deck_id = _parse_int_arg("deck_id")
    start_ms: int | None = None
    end_ms: int | None = None
    if request.args.get("start_date") is not None:
        start_ms = _parse_epoch_ms(request.args.get("start_date"), "start_date")
    if request.args.get("end_date") is not None:
        end_ms = _parse_epoch_ms(request.args.get("end_date"), "end_date")
    cursor = _decode_cursor(request.args.get("cursor"))
    cursor_time: int | None = None
    cursor_id: int | None = None
    if cursor is not None:
        cursor_time, cursor_id = cursor
        if (
            type(cursor_time) is not int
            or type(cursor_id) is not int
        ):
            raise ValidationProblem("Invalid cursor")
    limit = request.args.get("limit", type=int)
    if limit is None:
        limit = 50
    limit = max(1, min(limit, 1000))

    clauses: list[str] = []
    params: list[Any] = []
    if card_id is not None:
        clauses.append("r.card_id = ?")
        params.append(card_id)
    if deck_id is not None:
        clauses.append("c.deck_id = ?")
        params.append(deck_id)
    if start_ms is not None:
        clauses.append("r.review_time >= ?")
        params.append(start_ms)
    if end_ms is not None:
        clauses.append("r.review_time <= ?")
        params.append(end_ms)
    if cursor_time is not None and cursor_id is not None:
        clauses.append("(r.review_time > ? OR (r.review_time = ? AND r.id > ?))")
        params.extend([cursor_time, cursor_time, cursor_id])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    sql = (
        "SELECT r.id, r.card_id, r.review_time, r.delta_t, r.rating, "
        "r.review_state, r.duration_ms, r.sibling_key, r.reveal_ms, r.rate_ms, r.session_pos, r.session_id, r.confidence "
        "FROM reviews_fsrs r "
        "JOIN cards c ON c.id = r.card_id "
        f"{where} "
        "ORDER BY r.review_time ASC, r.id ASC "
        "LIMIT ?"
    )
    params.append(limit + 1)

    db = get_db("cards")
    rows = db.execute(sql, params).fetchall()
    has_more = len(rows) > limit
    page = rows[:limit]
    reviews = [dict(row) for row in page]
    next_cursor = None
    if has_more and page:
        last = page[-1]
        next_cursor = _encode_cursor(last["review_time"], last["id"])
    return {"reviews": reviews, "next_cursor": next_cursor}


@reviews_bp.route("/cards/<int:card_id>/review", methods=["POST"])
def review_card(card_id: int):
    """Record a review of ``card_id`` and return the updated FSRS state.

    Body: ``rating`` (int 1..4, required), ``duration_ms`` (int >= 0,
    default 0), ``reviewed_at`` (optional epoch ms or ISO 8601; default
    now), ``delta_t_days`` (optional number; default derived from the
    card's ``card_states.last_review``). Returns 201 for a new
    ``reviews_fsrs`` row; 200 when the ``(card_id, review_time)`` pair
    already exists (duplicate submission handled idempotently — the
    state persisted by the first request is returned unchanged).
    ``updated_state.state`` uses the design/02 §2.3 integer encoding.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValidationProblem("JSON body must be an object", status_code=422)

    rating = data.get("rating")
    if isinstance(rating, bool) or not isinstance(rating, int) or rating not in _VALID_RATINGS:
        raise ValidationProblem("rating must be an integer in 1..4", status_code=422)

    duration_ms = data.get("duration_ms", 0)
    if duration_ms is None:
        duration_ms = 0
    if isinstance(duration_ms, bool) or not isinstance(duration_ms, int) or duration_ms < 0:
        raise ValidationProblem("duration_ms must be an integer >= 0", status_code=422)

    def _opt_int(name: str) -> int | None:
        v = data.get(name)
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValidationProblem(f"{name} must be an integer >= 0", status_code=422)
        return v

    reveal_ms = _opt_int("reveal_ms")
    rate_ms = _opt_int("rate_ms")
    session_pos = _opt_int("session_pos")
    session_id = data.get("session_id")
    if session_id is not None:
        if not isinstance(session_id, str) or len(session_id) > 128:
            raise ValidationProblem("session_id must be a string <= 128 chars", status_code=422)
    confidence = data.get("confidence")
    if confidence is not None:
        if isinstance(confidence, bool) or not isinstance(confidence, int) or confidence not in (1, 2, 3):
            raise ValidationProblem("confidence must be 1, 2, or 3", status_code=422)

    review_time = int(time.time() * 1000)
    if data.get("reviewed_at") is not None:
        review_time = _parse_epoch_ms(data["reviewed_at"], "reviewed_at")

    db = get_db("cards")
    card = db.execute(
        "SELECT c.id AS card_id, c.note_id AS note_id, n.tags AS note_tags, "
        "s.difficulty, s.stability, s.state, s.lapses, s.reps, s.last_review "
        "FROM cards c "
        "JOIN notes n ON n.id = c.note_id "
        "LEFT JOIN card_states s ON s.card_id = c.id "
        "WHERE c.id = ?",
        (card_id,),
    ).fetchone()
    if card is None:
        raise NotFoundError("Card not found")

    if data.get("delta_t_days") is not None:
        raw_delta = data["delta_t_days"]
        if isinstance(raw_delta, bool) or not isinstance(raw_delta, (int, float)):
            raise ValidationProblem("delta_t_days must be a number", status_code=422)
        # design/02 §2.3: negative delta_t_days are treated as 0.
        delta_t_days = max(0.0, float(raw_delta))
    elif card["stability"] is not None and card["last_review"]:
        delta_t_days = max(0.0, (review_time - card["last_review"]) / _MS_PER_DAY)
    else:
        delta_t_days = 0.0

    if card["stability"] is None:
        # Fresh card: no card_states row yet — FSRS new-card defaults.
        current = fsrs.CardState(
            stability=0.0,
            difficulty=0.0,
            lapses=0,
            reps=0,
            last_review=0,
            state="New",
        )
        state_before = 0
    else:
        state_before = _state_to_int(card["state"], default=0)
        current = fsrs.CardState(
            stability=float(card["stability"]),
            difficulty=float(card["difficulty"]),
            lapses=int(card["lapses"]),
            reps=int(card["reps"]),
            last_review=int(card["last_review"]),
            state=_STATE_INT_TO_NAME.get(state_before, "New"),
        )

    updated = fsrs.review(
        current, rating=rating, delta_t_days=delta_t_days, duration_ms=duration_ms
    )
    state_int = _state_to_int(getattr(updated, "state", None))
    stability = float(updated.stability)
    difficulty = float(updated.difficulty)
    lapses = int(updated.lapses)
    reps = int(updated.reps)
    sibling_key = f"nid:{card['note_id']}"
    # Snapshot the pre-rating state so the newest rating can be undone without
    # trusting values kept in the browser. A fresh card has no snapshot values.
    if card["stability"] is None:
        snapshot: tuple[Any, ...] = (1, None, None, None, None, None, None)
    else:
        snapshot = (
            1,
            float(card["difficulty"]),
            float(card["stability"]),
            state_before,
            int(card["lapses"]),
            int(card["reps"]),
            int(card["last_review"]),
        )

    try:
        with db:
            cur = db.execute(
                "INSERT INTO reviews_fsrs "
                "(card_id, review_time, delta_t, rating, review_state, duration_ms, sibling_key, reveal_ms, rate_ms, session_pos, session_id, confidence, "
                "undo_snapshot, prev_difficulty, prev_stability, prev_state, prev_lapses, prev_reps, prev_last_review) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (card_id, review_time, delta_t_days, rating, state_before, duration_ms, sibling_key, reveal_ms, rate_ms, session_pos, session_id, confidence, *snapshot),
            )
    except sqlite3.IntegrityError:
        # UNIQUE(card_id, review_time): duplicate submission — the first
        # request already persisted the state; return it unchanged.
        row = db.execute(
            "SELECT stability, difficulty, lapses, reps, state "
            "FROM card_states WHERE card_id = ?",
            (card_id,),
        ).fetchone()
        if row is None:
            raise
        existing = db.execute(
            "SELECT id, confidence FROM reviews_fsrs WHERE card_id = ? AND review_time = ?",
            (card_id, review_time),
        ).fetchone()
        return {
            "review_id": existing["id"] if existing is not None else None,
            "card_id": card_id,
            "rating": rating,
            "duration_ms": duration_ms,
            "reveal_ms": reveal_ms,
            "rate_ms": rate_ms,
            "session_pos": session_pos,
            "session_id": session_id,
            "confidence": existing["confidence"] if existing is not None else confidence,
            "delta_t_days": delta_t_days,
            "updated_state": {
                "stability": row["stability"],
                "difficulty": row["difficulty"],
                "lapses": row["lapses"],
                "reps": row["reps"],
                "state": row["state"],
            },
        }, 200

    with db:
        note_tags = _apply_streak_tag(
            db,
            note_id=int(card["note_id"]),
            raw_tags=card["note_tags"],
            kind=_streak_kind(db, card_id, rating, int(cur.lastrowid or 0)),
        )
        _ = db.execute(
            "INSERT INTO card_states "
            "(card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'new') "
            "ON CONFLICT(card_id) DO UPDATE SET "
            "difficulty = excluded.difficulty, stability = excluded.stability, "
            "state = excluded.state, lapses = excluded.lapses, reps = excluded.reps, "
            "last_review = excluded.last_review",
            (card_id, difficulty, stability, state_int, lapses, reps, review_time),
        )

    return {
        "review_id": int(cur.lastrowid or 0),
        "card_id": card_id,
        "rating": rating,
        "duration_ms": duration_ms,
        "reveal_ms": reveal_ms,
        "rate_ms": rate_ms,
        "session_pos": session_pos,
        "session_id": session_id,
        "confidence": confidence,
        "delta_t_days": delta_t_days,
        "tags": note_tags,
        "updated_state": {
            "stability": stability,
            "difficulty": difficulty,
            "lapses": lapses,
            "reps": reps,
            "state": state_int,
        },
    }, 201


@reviews_bp.route("/reviews/<int:review_id>/undo", methods=["POST"])
def undo_review(review_id: int):
    """Undo the newest rating on a card.

    The pre-rating FSRS state is snapshotted on the review row at submission
    time, so undo restores it verbatim instead of replaying or trusting a
    client-supplied state. Only the newest review can be undone; older ones
    would leave their successors' state transitions inconsistent. Streak tags
    are recomputed from the remaining history so tags added since the rating
    are preserved.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    db = get_db("cards")
    row = db.execute(
        "SELECT r.id, r.card_id, r.undo_snapshot, r.prev_difficulty, "
        "r.prev_stability, r.prev_state, r.prev_lapses, r.prev_reps, "
        "r.prev_last_review, c.note_id "
        "FROM reviews_fsrs r JOIN cards c ON c.id = r.card_id WHERE r.id = ?",
        (review_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError("Review not found")

    card_id = int(row["card_id"])
    latest = db.execute(
        "SELECT id FROM reviews_fsrs WHERE card_id = ? ORDER BY review_time DESC, id DESC LIMIT 1",
        (card_id,),
    ).fetchone()
    if latest is None or int(latest["id"]) != review_id:
        raise ApiError(
            "Only the most recent rating can be undone", code="conflict", status_code=409
        )
    if not row["undo_snapshot"]:
        raise ApiError(
            "Rating was recorded before undo support and has no state snapshot",
            code="conflict",
            status_code=409,
        )

    note_id = int(row["note_id"])
    with db:
        db.execute("DELETE FROM reviews_fsrs WHERE id = ?", (review_id,))
        if row["prev_difficulty"] is None:
            # The card had no FSRS state before this rating.
            db.execute("DELETE FROM card_states WHERE card_id = ?", (card_id,))
        else:
            db.execute(
                "INSERT INTO card_states "
                "(card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'new') "
                "ON CONFLICT(card_id) DO UPDATE SET "
                "difficulty = excluded.difficulty, stability = excluded.stability, "
                "state = excluded.state, lapses = excluded.lapses, reps = excluded.reps, "
                "last_review = excluded.last_review",
                (
                    card_id,
                    row["prev_difficulty"],
                    row["prev_stability"],
                    row["prev_state"],
                    row["prev_lapses"],
                    row["prev_reps"],
                    row["prev_last_review"],
                ),
            )
        remaining = db.execute(
            "SELECT rating FROM reviews_fsrs WHERE card_id = ? "
            "ORDER BY review_time DESC, id DESC LIMIT 3",
            (card_id,),
        ).fetchall()
        tag_row = db.execute("SELECT tags FROM notes WHERE id = ?", (note_id,)).fetchone()
        kind: str | None = None
        if len(remaining) >= 3:
            outcomes = [bool(item["rating"] != 1) for item in remaining]
            if all(outcomes):
                kind = "correct"
            elif not any(outcomes):
                kind = "wrong"
        _apply_streak_tag(
            db, note_id, tag_row["tags"] if tag_row is not None else "", kind
        )

    # Return the refreshed card so the SPA can put it back in the queue.
    from app.api.cards import _CARD_SELECT, _card_row  # noqa: PLC0415

    card_row = db.execute(_CARD_SELECT + " WHERE c.id = ?", (card_id,)).fetchone()
    return {
        "ok": True,
        "review_id": review_id,
        "card_id": card_id,
        "card": _card_row(card_row) if card_row is not None else None,
    }
