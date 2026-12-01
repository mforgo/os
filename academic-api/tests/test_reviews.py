"""Tests for the reviews blueprint (design/05 §5.4, design/02 §2.3).

Covers: POST /cards/<id>/review persisting a ``reviews_fsrs`` row +
upserting ``card_states``, repeated reviews advancing state, duplicate
``(card_id, review_time)`` submissions handled idempotently, GET /reviews
filters (card_id, deck_id, dates) + keyset pagination without
dupes/gaps, strict validation (422) / missing card (404), and undoing the
newest rating (state snapshot restore + streak tag recomputation).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import AppConfig
from app.db import get_db, init_db


@pytest.fixture
def review_app(tmp_path: Path) -> Flask:
    """App rooted in tmp_path with the cards schema migrated."""
    application = create_app(AppConfig.test_config(tmp_path))
    application.config["TESTING"] = True
    init_db(application)
    return application


@pytest.fixture
def review_client(review_app: Flask) -> FlaskClient:
    return review_app.test_client()


def _seed_deck_note_card(app: Flask, card_id: int = 1, deck_id: int = 1, note_id: int = 1) -> None:
    """Insert a deck + note + card (no card_states — fresh card)."""
    with app.app_context():
        conn = get_db("cards")
        with conn:
            _ = conn.execute("INSERT INTO decks (id, name) VALUES (?, 'Deck')", (deck_id,))
            _ = conn.execute(
                "INSERT INTO notes (id, model_id, flds, sfld, tags) VALUES (?, 1, 'f', 's', '')",
                (note_id,),
            )
            _ = conn.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord) VALUES (?, ?, ?, 0)",
                (card_id, note_id, deck_id),
            )


def _fetch_one(app: Flask, sql: str, params: tuple[object, ...] = ()):
    with app.app_context():
        return get_db("cards").execute(sql, params).fetchone()


def _fetch_all(app: Flask, sql: str, params: tuple[object, ...] = ()):
    with app.app_context():
        return get_db("cards").execute(sql, params).fetchall()


def test_review_persists_review_row_and_card_state(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    r = review_client.post(
        "/api/v1/cards/1/review", json={"rating": 3, "duration_ms": 1000}
    )
    assert r.status_code == 201
    body = r.get_json()
    assert body["card_id"] == 1
    assert body["rating"] == 3
    assert body["duration_ms"] == 1000
    assert body["updated_state"]["reps"] >= 1

    row = _fetch_one(
        review_app,
        "SELECT card_id, rating, duration_ms, review_time, delta_t, review_state "
        "FROM reviews_fsrs WHERE card_id = 1",
    )
    assert row is not None
    assert row["card_id"] == 1
    assert row["rating"] == 3
    assert row["duration_ms"] == 1000
    assert row["review_time"] > 0

    state = _fetch_one(
        review_app,
        "SELECT stability, reps, state, last_review FROM card_states WHERE card_id = 1",
    )
    assert state is not None
    # Initial fresh-card state was stability 0 / reps 0 — both must advance.
    assert state["stability"] > 0
    assert state["reps"] >= 1
    assert state["last_review"] == row["review_time"]


def test_second_review_adds_distinct_row_and_advances_state(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    r1 = review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 3, "duration_ms": 500, "reviewed_at": 1_700_000_000_000},
    )
    assert r1.status_code == 201
    r2 = review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 4, "duration_ms": 700, "reviewed_at": 1_700_086_400_000},
    )
    assert r2.status_code == 201

    rows = _fetch_all(review_app, "SELECT id, review_time, rating FROM reviews_fsrs ORDER BY id")
    assert len(rows) == 2
    assert rows[0]["id"] != rows[1]["id"]
    assert rows[0]["review_time"] != rows[1]["review_time"]

    state = _fetch_one(review_app, "SELECT reps, stability FROM card_states WHERE card_id = 1")
    assert state is not None
    assert state["reps"] >= 2
    assert state["stability"] > 0


def test_duplicate_review_time_is_idempotent(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    payload = {"rating": 3, "duration_ms": 400, "reviewed_at": 1_700_000_000_000}
    r1 = review_client.post("/api/v1/cards/1/review", json=payload)
    assert r1.status_code == 201
    # Same (card_id, review_time) — must not raise, handled idempotently.
    r2 = review_client.post("/api/v1/cards/1/review", json=payload)
    assert r2.status_code == 200

    count = _fetch_one(review_app, "SELECT COUNT(*) AS n FROM reviews_fsrs")
    assert count["n"] == 1


def test_three_correct_reviews_adds_correct_streak_tag(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 100, "reviewed_at": base + i * 1000},
        )
        assert r.status_code == 201
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note is not None
    assert "streak-correct-3" in note["tags"].split()
    assert "streak-wrong-3" not in note["tags"].split()


def test_three_wrong_reviews_adds_wrong_streak_tag(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 1, "duration_ms": 100, "reviewed_at": base + i * 1000},
        )
        assert r.status_code == 201
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note is not None
    assert "streak-wrong-3" in note["tags"].split()
    assert "streak-correct-3" not in note["tags"].split()


def test_streak_tag_switches_when_last_three_reviews_flip(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 100, "reviewed_at": base + i * 1000},
        )
        assert r.status_code == 201
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 1, "duration_ms": 100, "reviewed_at": base + 10_000 + i * 1000},
        )
        assert r.status_code == 201
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note is not None
    tags = note["tags"].split()
    assert "streak-wrong-3" in tags
    assert "streak-correct-3" not in tags


def test_one_wrong_review_clears_the_correct_streak_tag(
    review_app: Flask, review_client: FlaskClient
) -> None:
    """A single wrong answer breaks a correct streak immediately.

    The tag is a warning about the last three reviews; leaving it in place
    until three more reviews arrive would claim a streak that no longer holds.
    """
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 100, "reviewed_at": base + i * 1000},
        )
        assert r.status_code == 201
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note is not None
    assert "streak-correct-3" in note["tags"].split()

    r = review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 1, "duration_ms": 100, "reviewed_at": base + 4_000},
    )
    assert r.status_code == 201
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note is not None
    tags = note["tags"].split()
    assert "streak-correct-3" not in tags
    assert "streak-wrong-3" not in tags


def test_list_reviews_returns_rows_and_honors_filters(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app, card_id=1, deck_id=1, note_id=1)
    _seed_deck_note_card(review_app, card_id=2, deck_id=2, note_id=2)
    for i in range(3):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 100 + i, "reviewed_at": 1_700_000_000_000 + i * 1000},
        )
        assert r.status_code == 201
    r = review_client.post(
        "/api/v1/cards/2/review",
        json={"rating": 2, "duration_ms": 900, "reviewed_at": 1_700_000_100_000},
    )
    assert r.status_code == 201

    # All rows
    r = review_client.get("/api/v1/reviews")
    assert r.status_code == 200
    data = r.get_json()
    assert len(data["reviews"]) == 4
    assert data["next_cursor"] is None
    assert {"id", "card_id", "review_time", "delta_t", "rating", "review_state",
            "duration_ms", "sibling_key"} <= set(data["reviews"][0].keys())

    # card_id filter
    r = review_client.get("/api/v1/reviews", query_string={"card_id": 2})
    data = r.get_json()
    assert len(data["reviews"]) == 1
    assert data["reviews"][0]["card_id"] == 2

    # deck_id filter (deck 1 → only card 1's 3 rows)
    r = review_client.get("/api/v1/reviews", query_string={"deck_id": 1})
    data = r.get_json()
    assert len(data["reviews"]) == 3
    assert all(row["card_id"] == 1 for row in data["reviews"])

    # limit
    r = review_client.get("/api/v1/reviews", query_string={"limit": 2})
    data = r.get_json()
    assert len(data["reviews"]) == 2

    # date range (inclusive epoch ms): only the middle two card-1 reviews
    r = review_client.get(
        "/api/v1/reviews",
        query_string={
            "start_date": 1_700_000_001_000,
            "end_date": 1_700_000_002_000,
        },
    )
    data = r.get_json()
    assert [row["review_time"] for row in data["reviews"]] == [
        1_700_000_001_000,
        1_700_000_002_000,
    ]


def test_list_reviews_pagination_no_dupes_no_gaps(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    n = 5
    for i in range(n):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 10, "reviewed_at": base + i * 1000},
        )
        assert r.status_code == 201

    collected: list[int] = []
    cursor = None
    pages = 0
    while True:
        qs: dict[str, object] = {"limit": 2}
        if cursor is not None:
            qs["cursor"] = cursor
        r = review_client.get("/api/v1/reviews", query_string=qs)
        assert r.status_code == 200
        data = r.get_json()
        collected.extend(row["review_time"] for row in data["reviews"])
        pages += 1
        cursor = data["next_cursor"]
        if cursor is None:
            break
        assert pages <= 10  # guard against a pagination loop

    assert pages == 3  # 2 + 2 + 1
    assert collected == [base + i * 1000 for i in range(n)]  # ordered, no dupes/gaps


def test_review_persists_confidence_telemetry(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    r = review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 3, "duration_ms": 1000, "confidence": 2, "reveal_ms": 1200, "rate_ms": 300, "session_pos": 0, "session_id": "sess-1"},
    )
    assert r.status_code == 201
    body = r.get_json()
    assert body["confidence"] == 2
    row = _fetch_one(review_app, "SELECT confidence, reveal_ms, rate_ms, session_pos, session_id FROM reviews_fsrs WHERE card_id = 1")
    assert row["confidence"] == 2
    assert row["reveal_ms"] == 1200
    assert row["rate_ms"] == 300
    assert row["session_pos"] == 0
    assert row["session_id"] == "sess-1"

    listed = review_client.get("/api/v1/reviews?card_id=1")
    assert listed.status_code == 200
    assert listed.get_json()["reviews"][0]["confidence"] == 2

    bad = review_client.post("/api/v1/cards/1/review", json={"rating": 3, "confidence": 0})
    assert bad.status_code == 422


def test_review_validation_and_missing_card(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)

    for bad_rating in (0, 5, "x"):
        r = review_client.post(
            "/api/v1/cards/1/review", json={"rating": bad_rating, "duration_ms": 1}
        )
        assert r.status_code == 422, bad_rating
        assert r.get_json()["error"]["code"] == "validation_error"

    r = review_client.post("/api/v1/cards/1/review", json={"duration_ms": 1})
    assert r.status_code == 422

    r = review_client.post(
        "/api/v1/cards/1/review", json={"rating": 3, "duration_ms": -1}
    )
    assert r.status_code == 422

    r = review_client.post("/api/v1/cards/9999/review", json={"rating": 3})
    assert r.status_code == 404
    assert r.get_json()["error"]["code"] == "not_found"

    # Nothing was persisted for the failed requests.
    count = _fetch_one(review_app, "SELECT COUNT(*) AS n FROM reviews_fsrs")
    assert count["n"] == 0


def test_undo_newest_rating_restores_previous_state(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    first = review_client.post(
        "/api/v1/cards/1/review", json={"rating": 3, "duration_ms": 100, "reviewed_at": base}
    )
    assert first.status_code == 201
    before = _fetch_one(
        review_app,
        "SELECT difficulty, stability, state, lapses, reps, last_review FROM card_states WHERE card_id = 1",
    )
    assert before is not None

    second = review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 4, "duration_ms": 200, "reviewed_at": base + 86_400_000},
    )
    assert second.status_code == 201
    review_id = second.get_json()["review_id"]
    advanced = _fetch_one(review_app, "SELECT reps, stability FROM card_states WHERE card_id = 1")
    assert advanced["reps"] > before["reps"]

    undone = review_client.post(f"/api/v1/reviews/{review_id}/undo")
    assert undone.status_code == 200
    body = undone.get_json()
    assert body["ok"] is True
    assert body["review_id"] == review_id
    assert body["card"]["id"] == 1
    assert body["card"]["note_id"] == 1

    rows = _fetch_all(review_app, "SELECT id FROM reviews_fsrs ORDER BY id")
    assert len(rows) == 1
    assert rows[0]["id"] == first.get_json()["review_id"]
    restored = _fetch_one(
        review_app,
        "SELECT difficulty, stability, state, lapses, reps, last_review FROM card_states WHERE card_id = 1",
    )
    assert restored is not None
    for key in ("difficulty", "stability", "state", "lapses", "reps", "last_review"):
        assert restored[key] == before[key]


def test_undo_fresh_card_rating_removes_state_and_tags(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    submitted = review_client.post(
        "/api/v1/cards/1/review", json={"rating": 1, "duration_ms": 100}
    )
    assert submitted.status_code == 201
    assert _fetch_one(review_app, "SELECT card_id FROM card_states WHERE card_id = 1") is not None

    undone = review_client.post(f"/api/v1/reviews/{submitted.get_json()['review_id']}/undo")
    assert undone.status_code == 200
    assert _fetch_one(review_app, "SELECT id FROM reviews_fsrs") is None
    assert _fetch_one(review_app, "SELECT card_id FROM card_states WHERE card_id = 1") is None
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert note["tags"].split() == []


def test_undo_rejects_older_rating(review_app: Flask, review_client: FlaskClient) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    first = review_client.post(
        "/api/v1/cards/1/review", json={"rating": 3, "duration_ms": 100, "reviewed_at": base}
    )
    review_client.post(
        "/api/v1/cards/1/review",
        json={"rating": 3, "duration_ms": 100, "reviewed_at": base + 86_400_000},
    )
    undone = review_client.post(f"/api/v1/reviews/{first.get_json()['review_id']}/undo")
    assert undone.status_code == 409
    assert undone.get_json()["error"]["code"] == "conflict"
    count = _fetch_one(review_app, "SELECT COUNT(*) AS n FROM reviews_fsrs")
    assert count["n"] == 2


def test_undo_recomputes_streak_tags_without_dropping_manual_tags(
    review_app: Flask, review_client: FlaskClient
) -> None:
    _seed_deck_note_card(review_app)
    base = 1_700_000_000_000
    for offset in (0, 86_400_000, 2 * 86_400_000):
        r = review_client.post(
            "/api/v1/cards/1/review",
            json={"rating": 3, "duration_ms": 100, "reviewed_at": base + offset},
        )
        assert r.status_code == 201
        last_id = r.get_json()["review_id"]
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    assert "streak-correct-3" in note["tags"].split()

    patched = review_client.patch(
        "/api/v1/cards/1", json={"tags": " my-tag streak-correct-3 "}
    )
    assert patched.status_code == 200

    undone = review_client.post(f"/api/v1/reviews/{last_id}/undo")
    assert undone.status_code == 200
    note = _fetch_one(review_app, "SELECT tags FROM notes WHERE id = 1")
    tags = note["tags"].split()
    assert "my-tag" in tags
    assert "streak-correct-3" not in tags
    assert "streak-wrong-3" not in tags
