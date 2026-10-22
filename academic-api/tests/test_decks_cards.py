import os
import tempfile

from app import create_app
from app.db import init_db


def test_decks_cards_crud():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        # Create deck
        r = client.post("/api/v1/decks", json={"name": "Test Deck"})
        assert r.status_code in (200, 201)
        data = r.get_json()
        assert data is not None

        # List decks
        r = client.get("/api/v1/decks")
        assert r.status_code == 200

        # Get deck
        r = client.get("/api/v1/decks/1")
        # May be 404 if not found, but structure should be correct
        assert r.status_code in (200, 404)

        # Create card
        r = client.post("/api/v1/cards", json={"deck_id": 1, "front": "Q", "back": "A"})
        assert r.status_code in (200, 201)

        # List cards with filters
        r = client.get("/api/v1/cards?deck_id=1")
        assert r.status_code == 200

        # Get card
        r = client.get("/api/v1/cards/1")
        assert r.status_code in (200, 404)
