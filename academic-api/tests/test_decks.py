"""Decks CRUD — DB-backed behavior (Phase 4 exit criteria: CRUD passes).

Every assertion checks the HTTP contract AND the persisted cards.db rows:
a created deck must exist in the DB with the returned id, a deleted deck
must be gone. ``delete-deck-with-cards`` documents the detach choice: cards
are detached (deck_id → NULL), never deleted, per the schema's
ON DELETE SET NULL.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import AppConfig
from app.db import get_db, init_db


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    application = create_app(AppConfig.test_config(tmp_path))
    application.config["TESTING"] = True
    init_db(application)
    return application


@pytest.fixture
def api(app: Flask) -> FlaskClient:
    return app.test_client()


def _query(app: Flask, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """Run a read-only query against cards.db with a throwaway connection."""
    with app.app_context():
        db = get_db("cards")
        return [dict(r) for r in db.execute(sql, params).fetchall()]


def _create_deck(client: FlaskClient, name: str) -> int:
    r = client.post("/api/v1/decks", json={"name": name})
    assert r.status_code == 201
    deck_id = r.get_json()["id"]
    assert isinstance(deck_id, int)
    return deck_id


def test_create_deck_persists_real_row(app: Flask, api: FlaskClient):
    r = api.post("/api/v1/decks", json={"name": "Alpha"})
    assert r.status_code == 201
    body = r.get_json()
    deck_id = body["id"]
    assert isinstance(deck_id, int) and deck_id > 0
    assert body["name"] == "Alpha"

    # The returned id is real: the row exists in cards.db.
    assert _query(app, "SELECT id, name FROM decks WHERE id = ?", (deck_id,)) == [
        {"id": deck_id, "name": "Alpha"}
    ]

    # List contains it.
    r = api.get("/api/v1/decks")
    assert r.status_code == 200
    payload = r.get_json()
    assert {"id": deck_id, "name": "Alpha"} in payload["decks"]
    assert payload["next_cursor"] is None

    # GET by id returns it.
    r = api.get(f"/api/v1/decks/{deck_id}")
    assert r.status_code == 200
    assert r.get_json() == {"id": deck_id, "name": "Alpha"}


def test_create_deck_requires_non_empty_name(api: FlaskClient):
    for payload in ({}, {"name": ""}, {"name": "   "}, {"name": None}):
        r = api.post("/api/v1/decks", json=payload)
        assert r.status_code == 400
        assert r.get_json()["error"]["code"] == "validation_error"


def test_patch_renames_deck_and_delete_removes_it(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "Old Name")

    r = api.patch(f"/api/v1/decks/{deck_id}", json={"name": "New Name"})
    assert r.status_code == 200
    assert r.get_json() == {"id": deck_id, "name": "New Name"}
    assert _query(app, "SELECT name FROM decks WHERE id = ?", (deck_id,)) == [
        {"name": "New Name"}
    ]

    r = api.delete(f"/api/v1/decks/{deck_id}")
    assert r.status_code == 204
    assert _query(app, "SELECT id FROM decks WHERE id = ?", (deck_id,)) == []

    r = api.get(f"/api/v1/decks/{deck_id}")
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"


def test_deck_endpoints_404_when_missing(api: FlaskClient):
    for r in (
        api.get("/api/v1/decks/999"),
        api.patch("/api/v1/decks/999", json={"name": "X"}),
        api.delete("/api/v1/decks/999"),
    ):
        assert r.status_code == 404
        assert r.get_json()["error"]["code"] == "not_found"


def test_patch_deck_rejects_empty_name(api: FlaskClient):
    deck_id = _create_deck(api, "Valid")
    r = api.patch(f"/api/v1/decks/{deck_id}", json={"name": ""})
    assert r.status_code == 400


def test_decks_pagination_no_duplicates_no_gaps(app: Flask, api: FlaskClient):
    created = [_create_deck(api, f"Deck {i}") for i in range(5)]

    page1 = api.get("/api/v1/decks?limit=2").get_json()
    assert len(page1["decks"]) == 2
    assert page1["next_cursor"] is not None

    page2 = api.get(
        f"/api/v1/decks?limit=2&cursor={page1['next_cursor']}"
    ).get_json()
    assert len(page2["decks"]) == 2
    assert page2["next_cursor"] is not None

    page3 = api.get(
        f"/api/v1/decks?limit=2&cursor={page2['next_cursor']}"
    ).get_json()
    assert len(page3["decks"]) == 1
    assert page3["next_cursor"] is None

    seen = [d["id"] for d in page1["decks"] + page2["decks"] + page3["decks"]]
    assert len(seen) == len(set(seen)), "pagination must not duplicate rows"
    assert sorted(seen) == created, "pagination must not skip rows"


def test_invalid_cursor_rejected(api: FlaskClient):
    r = api.get("/api/v1/decks?cursor=not-a-cursor")
    assert r.status_code == 400


def test_delete_deck_with_cards_detaches_cards(app: Flask, api: FlaskClient):
    """Documented choice: deck deletion detaches its cards (deck_id → NULL).

    Cards, notes and card_states rows survive; only the deck row is removed.
    """
    deck_id = _create_deck(api, "Doomed")
    r = api.post(
        "/api/v1/cards", json={"deck_id": deck_id, "flds": "Q", "sfld": "Q"}
    )
    assert r.status_code == 201
    card = r.get_json()
    card_id, note_id = card["id"], card["note_id"]

    r = api.delete(f"/api/v1/decks/{deck_id}")
    assert r.status_code == 204

    assert _query(app, "SELECT id FROM decks WHERE id = ?", (deck_id,)) == []
    card_rows = _query(app, "SELECT deck_id FROM cards WHERE id = ?", (card_id,))
    assert card_rows == [{"deck_id": None}]
    assert _query(app, "SELECT card_id FROM card_states WHERE card_id = ?", (card_id,)) == [
        {"card_id": card_id}
    ]
    assert _query(app, "SELECT id FROM notes WHERE id = ?", (note_id,)) == [
        {"id": note_id}
    ]

    # The card is still fetchable, now without a deck.
    r = api.get(f"/api/v1/cards/{card_id}")
    assert r.status_code == 200
    assert r.get_json()["deck_id"] is None

    # Filtering by the deleted deck yields nothing.
    r = api.get(f"/api/v1/cards?deck_id={deck_id}")
    assert r.status_code == 200
    assert r.get_json()["cards"] == []
