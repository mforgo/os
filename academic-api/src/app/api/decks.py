"""Decks blueprint — DB-backed CRUD over the cards.db ``decks`` table.

Contract (design/05 §5.3 ``/decks`` CRUD):

- ``GET /decks`` → 200 ``{"decks": [{id, name}, ...], "next_cursor": str|None}``.
  Keyset pagination on ``id`` (ascending); the cursor is opaque and encodes
  the last seen ``id``. ``limit`` defaults to 50 and is clamped to 1..1000.
- ``POST /decks`` → 201 ``{"id", "name"}`` with the real inserted row id.
  ``name`` must be a non-empty string. The schema declares no UNIQUE
  constraint on ``decks.name`` (migrations/cards_schema.py), so duplicate
  names are allowed.
- ``GET /decks/<id>`` → 200 ``{"id", "name"}``, 404 when absent.
- ``PATCH /decks/<id>`` → 200 with the updated ``{"id", "name"}``; 404 when
  absent; unknown body fields are ignored, ``name`` (when present) must be a
  non-empty string.
- ``DELETE /decks/<id>`` → 204, 404 when absent. Deleting a deck detaches its
  cards (``cards.deck_id`` → NULL), mirroring the schema's
  ``ON DELETE SET NULL``; the cards, notes, FSRS state and review history are
  preserved. The detach is executed explicitly in the same transaction so the
  behavior holds regardless of the connection's FK pragma state.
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

decks_bp = Blueprint("decks", __name__)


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


def _require_name(value: Any, message: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationProblem(message)
    return value


@decks_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@decks_bp.route("/decks", methods=["GET"])
def list_decks():
    db = _require_db()
    after_id = _cursor_after_id()
    limit = _parse_limit()
    rows = db.execute(
        "SELECT id, name FROM decks "
        "WHERE (? IS NULL OR id > ?) "
        "ORDER BY id LIMIT ?",
        (after_id, after_id, limit + 1),
    ).fetchall()
    page = rows[:limit]
    next_cursor = (
        _encode_cursor(page[-1]["id"], page[-1]["id"]) if len(rows) > limit else None
    )
    return {"decks": [{"id": r["id"], "name": r["name"]} for r in page], "next_cursor": next_cursor}


@decks_bp.route("/decks", methods=["POST"])
def create_deck():
    db = _require_db()
    data = request.get_json(silent=True) or {}
    name = _require_name(data.get("name"), "name is required")
    try:
        cur = db.execute("INSERT INTO decks (name) VALUES (?)", (name,))
        deck_id = cur.lastrowid
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    return {"id": deck_id, "name": name}, 201


@decks_bp.route("/decks/<int:deck_id>", methods=["GET"])
def get_deck(deck_id: int):
    db = _require_db()
    row = db.execute("SELECT id, name FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if row is None:
        raise NotFoundError("Deck not found")
    return {"id": row["id"], "name": row["name"]}


@decks_bp.route("/decks/<int:deck_id>", methods=["PATCH"])
def update_deck(deck_id: int):
    db = _require_db()
    row = db.execute("SELECT id, name FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if row is None:
        raise NotFoundError("Deck not found")
    data = request.get_json(silent=True) or {}
    if "name" in data:
        name = _require_name(data["name"], "name must be a non-empty string")
        try:
            _ = db.execute("UPDATE decks SET name = ? WHERE id = ?", (name, deck_id))
            db.commit()
        except sqlite3.Error:
            db.rollback()
            raise
        row = db.execute("SELECT id, name FROM decks WHERE id = ?", (deck_id,)).fetchone()
    return {"id": row["id"], "name": row["name"]}


@decks_bp.route("/decks/<int:deck_id>", methods=["DELETE"])
def delete_deck(deck_id: int):
    db = _require_db()
    exists = db.execute("SELECT 1 FROM decks WHERE id = ?", (deck_id,)).fetchone()
    if exists is None:
        raise NotFoundError("Deck not found")
    try:
        # Explicit detach first, then delete — behavior matches the schema's
        # ON DELETE SET NULL for cards.deck_id without relying on the pragma.
        _ = db.execute("UPDATE cards SET deck_id = NULL WHERE deck_id = ?", (deck_id,))
        _ = db.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    return "", 204
