"""Cards blueprint — DB-backed CRUD over cards.db (notes + cards + card_states).

Contract (design/05 §5.3 ``/cards`` CRUD):

- ``GET /cards`` → 200 ``{"cards": [...], "next_cursor": str|None}``. Each card
  is joined to its note (``model_id``, ``flds``, ``sfld``, ``tags``) and, via
  LEFT JOIN, to its deck (``deck_name``; ``None`` for a detached card).
  Optional ``?deck_id=`` filter; keyset pagination on ``id`` (ascending);
  ``limit`` defaults to 50 and is clamped to 1..1000.
- ``GET /cards/tags`` → 200 ``{"tags": [{"name", "card_count"}], "deck_id"}``.
  The distinct note tags available for session filtering, optionally limited
  to ``?deck_id=``. This powers the Review page's tag menu; it is read-only.
- ``POST /cards`` → 201 with the real inserted card (same shape as GET).
  ``deck_id`` is required: missing/malformed → 400, a deck id that does not
  exist → 404. Creates the note (``flds``/``sfld``/``tags``/``model_id``,
  ``source`` default ``'apkg'``), the card (``ord`` default 0, ``due``
  optional/NULL, ``source`` default ``'apkg'``) and its ``card_states`` row —
  all in ONE transaction. Fresh-card FSRS defaults match fsrsx
  ``CardState::new_card`` / design/02 §2.3: stability 0, difficulty 0,
  state 0 (New), lapses 0, reps 0, last_review 0, migration_path 'new'.
  ``sfld`` defaults to ``flds`` (Anki semantics: sort field = first field).
- ``GET /cards/<id>`` → 200 (joined) or 404.
- ``PATCH /cards/<id>`` → 200 with the updated card, 404 when absent. Card
  fields: ``deck_id`` (must reference an existing deck, else 404), ``ord``,
  ``due`` (NULL clears). Note fields: ``flds``, ``sfld``, ``tags`` — these
  update the shared note row, so sibling cards of the same note see them.
  Unknown body fields are ignored.
- ``DELETE /cards/<id>`` → 204, 404 when absent. Deletes the card, its
  ``card_states`` and its ``reviews_fsrs`` rows in one transaction; the note
  is deleted only when no other card references it (explicit statements; the
  schema's ON DELETE CASCADE rules remain the backstop).
"""

from __future__ import annotations

import base64
import json
import sqlite3
from typing import Any

from flask import Blueprint, request

from app.errors import ApiError, NotFoundError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

cards_bp = Blueprint("cards", __name__)

# Card rows are always surfaced with their note fields, deck name, and FSRS state.
_CARD_SELECT = (
    "SELECT c.id, c.note_id, c.deck_id, c.ord, c.due, c.source, "
    "       n.model_id, n.flds, n.sfld, n.tags, d.name AS deck_name, "
    "       s.difficulty, s.stability, s.state, s.lapses, s.reps, s.last_review, "
    "       (SELECT r.rating FROM reviews_fsrs r "
    "        WHERE r.card_id = c.id ORDER BY r.review_time DESC, r.id DESC LIMIT 1"
    "       ) AS last_rating "
    "FROM cards c "
    "JOIN notes n ON n.id = c.note_id "
    "LEFT JOIN decks d ON d.id = c.deck_id "
    "LEFT JOIN card_states s ON s.card_id = c.id "
)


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


def _require_db() -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db("cards")


def _parse_limit() -> int:
    limit = request.args.get("limit", type=int) or 50
    if limit < 1:
        limit = 1
    elif limit > 1000:
        limit = 1000
    return limit


def _cursor_after_id() -> int | None:
    """Last-seen ``id`` from the opaque cursor; ``None`` on first page."""
    decoded = _decode_cursor(request.args.get("cursor"))
    if decoded is None:
        return None
    after_id = decoded[1]
    if isinstance(after_id, bool) or not isinstance(after_id, int):
        raise ValidationProblem("Invalid cursor")
    return after_id


def _require_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise ValidationProblem(f"{field} must be an integer")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValidationProblem(f"{field} must be an integer")


def _require_str(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a string")
    return value


def _opt_str(data: dict[str, Any], field: str, default: str | None = None) -> str | None:
    value = data.get(field, default)
    if value is None:
        return default
    return _require_str(value, field)


def _card_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "note_id": row["note_id"],
        "deck_id": row["deck_id"],
        "ord": row["ord"],
        "due": row["due"],
        "source": row["source"],
        "model_id": row["model_id"],
        "flds": row["flds"],
        "sfld": row["sfld"],
        "tags": row["tags"],
        "deck_name": row["deck_name"],
        "difficulty": row["difficulty"],
        "stability": row["stability"],
        "state": row["state"],
        "lapses": row["lapses"],
        "reps": row["reps"],
        "last_review": row["last_review"],
        "last_rating": row["last_rating"],
    }


def _deck_exists(db: Any, deck_id: int) -> bool:
    return db.execute("SELECT 1 FROM decks WHERE id = ?", (deck_id,)).fetchone() is not None


@cards_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@cards_bp.route("/cards", methods=["GET"])
def list_cards():
    db = _require_db()
    after_id = _cursor_after_id()
    limit = _parse_limit()

    deck_filter: int | None = None
    raw_deck_id = request.args.get("deck_id")
    if raw_deck_id is not None:
        try:
            deck_filter = int(raw_deck_id)
        except ValueError:
            raise ValidationProblem("deck_id must be an integer")

    rows = db.execute(
        _CARD_SELECT
        + "WHERE (? IS NULL OR c.deck_id = ?) "
        + "  AND (? IS NULL OR c.id > ?) "
        + "ORDER BY c.id LIMIT ?",
        (deck_filter, deck_filter, after_id, after_id, limit + 1),
    ).fetchall()
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1]["id"], page[-1]["id"]) if len(rows) > limit else None
    )
    return {"cards": [_card_row(r) for r in page], "next_cursor": next_cursor}


@cards_bp.route("/cards/tags", methods=["GET"])
def list_card_tags():
    """Return the distinct note tags usable for session filtering.

    Counts are per card (not per note) and honour the optional ``deck_id``
    filter, so the Review menu can show what a selected deck actually offers.
    Tag text is returned verbatim; the scheduler normalises it when matching.
    """
    db = _require_db()
    raw_deck_id = request.args.get("deck_id")
    deck_filter: int | None = None
    if raw_deck_id is not None:
        try:
            deck_filter = int(raw_deck_id)
        except ValueError as exc:
            raise ValidationProblem("deck_id must be an integer") from exc

    rows = db.execute(
        "SELECT n.tags FROM cards c JOIN notes n ON n.id = c.note_id "
        "WHERE (? IS NULL OR c.deck_id = ?)",
        (deck_filter, deck_filter),
    ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        for token in str(row["tags"] or "").split():
            counts[token] = counts.get(token, 0) + 1

    tags = [
        {"name": name, "card_count": count}
        for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0].lower()))
    ]
    return {"tags": tags, "deck_id": deck_filter}


@cards_bp.route("/cards", methods=["POST"])
def create_card():
    db = _require_db()
    data = request.get_json(silent=True) or {}

    if data.get("deck_id") is None:
        raise ValidationProblem("deck_id is required")
    deck_id = _require_int(data["deck_id"], "deck_id")
    ord_ = _require_int(data.get("ord", 0), "ord")
    due = data.get("due")
    if due is not None:
        due = _require_int(due, "due")
    model_id = data.get("model_id")
    if model_id is not None:
        model_id = _require_int(model_id, "model_id")
    flds = _opt_str(data, "flds")
    if flds is None:
        flds = ""
    sfld = _opt_str(data, "sfld")
    if sfld is None:
        sfld = flds
    tags = _opt_str(data, "tags")
    if tags is None:
        tags = ""
    source = _opt_str(data, "source")
    if source is None:
        source = "apkg"

    if not _deck_exists(db, deck_id):
        raise NotFoundError("Deck not found")

    try:
        note_id = db.execute(
            "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
            (model_id, flds, sfld, tags, source),
        ).lastrowid
        card_id = db.execute(
            "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?)",
            (note_id, deck_id, ord_, due, source),
        ).lastrowid
        # Fresh FSRS state = fsrsx CardState::new_card() (design/02 §2.3:
        # state 0 = New); migration_path 'new' matches the schema default.
        _ = db.execute(
            "INSERT INTO card_states "
            "(card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) "
            "VALUES (?, 0.0, 0.0, 0, 0, 0, 0, 'new')",
            (card_id,),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise

    row = db.execute(_CARD_SELECT + "WHERE c.id = ?", (card_id,)).fetchone()
    return _card_row(row), 201


@cards_bp.route("/cards/<int:card_id>", methods=["GET"])
def get_card(card_id: int):
    db = _require_db()
    row = db.execute(_CARD_SELECT + "WHERE c.id = ?", (card_id,)).fetchone()
    if row is None:
        raise NotFoundError("Card not found")
    return _card_row(row)


@cards_bp.route("/cards/<int:card_id>", methods=["PATCH"])
def update_card(card_id: int):
    db = _require_db()
    row = db.execute(_CARD_SELECT + "WHERE c.id = ?", (card_id,)).fetchone()
    if row is None:
        raise NotFoundError("Card not found")
    note_id = row["note_id"]
    data = request.get_json(silent=True) or {}

    card_sets: list[str] = []
    card_params: list[Any] = []
    note_sets: list[str] = []
    note_params: list[Any] = []

    if "deck_id" in data:
        deck_id = _require_int(data["deck_id"], "deck_id")
        if not _deck_exists(db, deck_id):
            raise NotFoundError("Deck not found")
        card_sets.append("deck_id = ?")
        card_params.append(deck_id)
    if "ord" in data:
        card_sets.append("ord = ?")
        card_params.append(_require_int(data["ord"], "ord"))
    if "due" in data:
        due = data["due"]
        if due is not None:
            due = _require_int(due, "due")
        card_sets.append("due = ?")
        card_params.append(due)
    for field in ("flds", "sfld", "tags"):
        if field in data:
            note_sets.append(f"{field} = ?")
            note_params.append(_require_str(data[field], field))

    if card_sets or note_sets:
        try:
            if card_sets:
                _ = db.execute(
                    f"UPDATE cards SET {', '.join(card_sets)} WHERE id = ?",
                    (*card_params, card_id),
                )
            if note_sets:
                _ = db.execute(
                    f"UPDATE notes SET {', '.join(note_sets)} WHERE id = ?",
                    (*note_params, note_id),
                )
            db.commit()
        except sqlite3.Error:
            db.rollback()
            raise
        row = db.execute(_CARD_SELECT + "WHERE c.id = ?", (card_id,)).fetchone()
    return _card_row(row)


@cards_bp.route("/cards/<int:card_id>", methods=["DELETE"])
def delete_card(card_id: int):
    db = _require_db()
    row = db.execute("SELECT note_id FROM cards WHERE id = ?", (card_id,)).fetchone()
    if row is None:
        raise NotFoundError("Card not found")
    note_id = row["note_id"]
    try:
        # Explicit deletes keep the behavior independent of the FK pragma;
        # the schema's ON DELETE CASCADE rules remain the backstop.
        _ = db.execute("DELETE FROM card_states WHERE card_id = ?", (card_id,))
        _ = db.execute("DELETE FROM reviews_fsrs WHERE card_id = ?", (card_id,))
        _ = db.execute("DELETE FROM cards WHERE id = ?", (card_id,))
        _ = db.execute(
            "DELETE FROM notes WHERE id = ? AND NOT EXISTS "
            "(SELECT 1 FROM cards WHERE note_id = ?)",
            (note_id, note_id),
        )
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    return "", 204
