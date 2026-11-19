"""Cards CRUD — DB-backed behavior (Phase 4 exit criteria: CRUD passes).

Every write test checks the persisted cards.db rows: POST /cards must create
the note + card + card_states rows in one transaction and return the real
inserted ids. Fresh card_states use fsrsx ``CardState::new_card`` defaults
(stability 0, difficulty 0, state 0 = New, lapses 0, reps 0, last_review 0,
migration_path 'new' — design/02 §2.3).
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


def _execute(app: Flask, sql: str, params: tuple[Any, ...] = ()) -> None:
    with app.app_context():
        db = get_db("cards")
        _ = db.execute(sql, params)
        db.commit()


def _create_deck(client: FlaskClient, name: str) -> int:
    r = client.post("/api/v1/decks", json={"name": name})
    assert r.status_code == 201
    deck_id = r.get_json()["id"]
    assert isinstance(deck_id, int)
    return deck_id


def _create_card(client: FlaskClient, deck_id: int, **fields: Any) -> dict[str, Any]:
    r = client.post("/api/v1/cards", json={"deck_id": deck_id, **fields})
    assert r.status_code == 201
    return r.get_json()


def test_create_card_persists_note_card_and_state(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    body = _create_card(
        api,
        deck_id,
        flds="FrontX",
        sfld="SortX",
        tags="t1 t2",
        model_id=7,
        ord=2,
        due=42,
    )
    card_id, note_id = body["id"], body["note_id"]
    assert isinstance(card_id, int) and card_id > 0
    assert isinstance(note_id, int) and note_id > 0
    assert body["deck_id"] == deck_id
    assert body["flds"] == "FrontX"
    assert body["deck_name"] == "D"
    assert body["source"] == "apkg"

    assert _query(app, "SELECT * FROM cards WHERE id = ?", (card_id,)) == [
        {
            "id": card_id,
            "note_id": note_id,
            "deck_id": deck_id,
            "ord": 2,
            "due": 42,
            "source": "apkg",
        }
    ]
    assert _query(app, "SELECT * FROM notes WHERE id = ?", (note_id,)) == [
        {
            "id": note_id,
            "model_id": 7,
            "flds": "FrontX",
            "sfld": "SortX",
            "tags": "t1 t2",
            "source": "apkg",
        }
    ]
    assert _query(app, "SELECT * FROM card_states WHERE card_id = ?", (card_id,)) == [
        {
            "card_id": card_id,
            "difficulty": 0.0,
            "stability": 0.0,
            "state": 0,
            "lapses": 0,
            "reps": 0,
            "last_review": 0,
            "migration_path": "new",
        }
    ]


def test_create_card_defaults(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    body = _create_card(api, deck_id)
    assert body["ord"] == 0
    assert body["due"] is None
    assert body["flds"] == ""
    assert body["sfld"] == ""  # sort field defaults to flds
    assert body["tags"] == ""
    assert body["model_id"] is None
    assert body["source"] == "apkg"


def test_create_card_with_missing_deck_id_is_400(api: FlaskClient):
    r = api.post("/api/v1/cards", json={})
    assert r.status_code == 400
    assert r.get_json()["error"]["code"] == "validation_error"


def test_create_card_with_nonexistent_deck_is_404(api: FlaskClient):
    r = api.post("/api/v1/cards", json={"deck_id": 999})
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"


def test_list_cards_filters_by_deck_and_joins_note(app: Flask, api: FlaskClient):
    deck_a = _create_deck(api, "A")
    deck_b = _create_deck(api, "B")
    card_a = _create_card(api, deck_a, flds="A-front")
    _create_card(api, deck_b, flds="B-front")

    r = api.get(f"/api/v1/cards?deck_id={deck_a}")
    assert r.status_code == 200
    payload = r.get_json()
    assert [c["id"] for c in payload["cards"]] == [card_a["id"]]
    listed = payload["cards"][0]
    assert listed["flds"] == "A-front"
    assert listed["sfld"] == "A-front"
    assert listed["deck_name"] == "A"
    assert listed["note_id"] == card_a["note_id"]


def test_list_cards_rejects_malformed_deck_filter(api: FlaskClient):
    r = api.get("/api/v1/cards?deck_id=abc")
    assert r.status_code == 400


def test_list_card_tags_counts_distinct_tags_and_honours_deck(app: Flask, api: FlaskClient):
    deck_a = _create_deck(api, "A")
    deck_b = _create_deck(api, "B")
    _create_card(api, deck_a, flds="A1", tags="judo Tachi-waza")
    _create_card(api, deck_a, flds="A2", tags="judo Tachi-waza theory")
    _create_card(api, deck_b, flds="B1", tags=" math analysis ")

    all_tags = api.get("/api/v1/cards/tags").get_json()["tags"]
    assert all_tags == [
        {"name": "judo", "card_count": 2},
        {"name": "Tachi-waza", "card_count": 2},
        {"name": "analysis", "card_count": 1},
        {"name": "math", "card_count": 1},
        {"name": "theory", "card_count": 1},
    ]

    scoped = api.get(f"/api/v1/cards/tags?deck_id={deck_b}")
    assert scoped.status_code == 200
    assert scoped.get_json() == {
        "tags": [
            {"name": "analysis", "card_count": 1},
            {"name": "math", "card_count": 1},
        ],
        "deck_id": deck_b,
    }

    assert api.get("/api/v1/cards/tags?deck_id=abc").status_code == 400


def test_get_card_joins_note_or_404(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    card = _create_card(api, deck_id, flds="Q", tags="tagged")

    r = api.get(f"/api/v1/cards/{card['id']}")
    assert r.status_code == 200
    body = r.get_json()
    assert body["flds"] == "Q"
    assert body["tags"] == "tagged"
    assert body["deck_name"] == "D"

    r = api.get("/api/v1/cards/999")
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"


def test_patch_card_updates_card_and_note_fields(app: Flask, api: FlaskClient):
    deck_a = _create_deck(api, "A")
    deck_b = _create_deck(api, "B")
    card = _create_card(api, deck_a, flds="old")

    r = api.patch(
        f"/api/v1/cards/{card['id']}",
        json={"due": 5, "ord": 1, "flds": "new-front", "tags": "x"},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert body["due"] == 5
    assert body["ord"] == 1
    assert body["flds"] == "new-front"
    assert body["tags"] == "x"

    assert _query(app, "SELECT ord, due FROM cards WHERE id = ?", (card["id"],)) == [
        {"ord": 1, "due": 5}
    ]
    assert _query(
        app, "SELECT flds, tags FROM notes WHERE id = ?", (card["note_id"],)
    ) == [{"flds": "new-front", "tags": "x"}]

    # Moving to another existing deck works.
    r = api.patch(f"/api/v1/cards/{card['id']}", json={"deck_id": deck_b})
    assert r.status_code == 200
    assert r.get_json()["deck_name"] == "B"

    # Moving to a nonexistent deck is a 404; unknown fields are ignored.
    r = api.patch(f"/api/v1/cards/{card['id']}", json={"deck_id": 999})
    assert r.status_code == 404
    r = api.patch(f"/api/v1/cards/{card['id']}", json={"nonsense": 1})
    assert r.status_code == 200

    r = api.patch("/api/v1/cards/999", json={"due": 1})
    assert r.status_code == 404


def test_delete_card_removes_card_state_and_orphaned_note(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    card = _create_card(api, deck_id, flds="Q")

    r = api.delete(f"/api/v1/cards/{card['id']}")
    assert r.status_code == 204

    assert _query(app, "SELECT id FROM cards WHERE id = ?", (card["id"],)) == []
    assert _query(
        app, "SELECT card_id FROM card_states WHERE card_id = ?", (card["id"],)
    ) == []
    # This card was the note's only reference, so the orphaned note is gone.
    assert _query(app, "SELECT id FROM notes WHERE id = ?", (card["note_id"],)) == []

    r = api.get(f"/api/v1/cards/{card['id']}")
    assert r.status_code == 404
    r = api.delete(f"/api/v1/cards/{card['id']}")
    assert r.status_code == 404


def test_delete_card_keeps_note_shared_with_sibling(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    card = _create_card(api, deck_id, flds="Q")
    # A second card row sharing the same note (as Anki templates do).
    _execute(
        app,
        "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, 0, NULL, 'test')",
        (card["note_id"], deck_id),
    )
    sibling_ids = [
        r["id"]
        for r in _query(
            app, "SELECT id FROM cards WHERE note_id = ?", (card["note_id"],)
        )
    ]
    assert len(sibling_ids) == 2

    r = api.delete(f"/api/v1/cards/{card['id']}")
    assert r.status_code == 204

    # The shared note survives; only one card remains.
    remaining = _query(app, "SELECT id FROM cards WHERE note_id = ?", (card["note_id"],))
    assert [r["id"] for r in remaining] == [sibling_ids[1]]
    assert _query(app, "SELECT id FROM notes WHERE id = ?", (card["note_id"],)) == [
        {"id": card["note_id"]}
    ]

    # Deleting the last sibling removes the now-orphaned note.
    r = api.delete(f"/api/v1/cards/{sibling_ids[1]}")
    assert r.status_code == 204
    assert _query(app, "SELECT id FROM notes WHERE id = ?", (card["note_id"],)) == []


def test_cards_pagination_no_duplicates_no_gaps(app: Flask, api: FlaskClient):
    deck_id = _create_deck(api, "D")
    created = [_create_card(api, deck_id, flds=f"c{i}")["id"] for i in range(5)]

    page1 = api.get("/api/v1/cards?limit=2").get_json()
    assert len(page1["cards"]) == 2
    assert page1["next_cursor"] is not None

    page2 = api.get(f"/api/v1/cards?limit=2&cursor={page1['next_cursor']}").get_json()
    assert len(page2["cards"]) == 2
    assert page2["next_cursor"] is not None

    page3 = api.get(f"/api/v1/cards?limit=2&cursor={page2['next_cursor']}").get_json()
    assert len(page3["cards"]) == 1
    assert page3["next_cursor"] is None

    seen = [c["id"] for c in page1["cards"] + page2["cards"] + page3["cards"]]
    assert len(seen) == len(set(seen)), "pagination must not duplicate rows"
    assert sorted(seen) == created, "pagination must not skip rows"
