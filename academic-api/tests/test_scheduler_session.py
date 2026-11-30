from flask import Flask
"""Session planner tests: endpoint + build_session (design/02 §2.5)."""

import tempfile
from typing import Any

from app import create_app
from app import fsrs
from app.db import init_db, get_db


def test_scheduler_session():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        r = client.post("/api/v1/scheduler/session", json={"max_cards": 10})
        assert r.status_code in (200, 201)
        data = r.get_json()
        assert data is not None
        session_id = data.get("session_id")
        assert session_id is not None

        r = client.get(f"/api/v1/scheduler/session/{session_id}")
        assert r.status_code == 200


def test_scheduler_session_from_db_with_deck_id():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            cur = db.execute("INSERT INTO decks (name) VALUES (?)", ("D1",))
            deck_id = cur.lastrowid
            cur = db.execute(
                "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                (1, '{"front":"Q","back":"A"}', '{"front":"Q","back":"A"}', "", "apkg"),
            )
            note_id = cur.lastrowid
            cur = db.execute(
                "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?)",
                (note_id, deck_id, 0, None, "apkg"),
            )
            card_id = cur.lastrowid
            db.execute(
                "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (card_id, 5.0, 1.0, 0, 0, 0, 0, "new"),
            )
            db.commit()

        r = client.post("/api/v1/scheduler/session", json={"deck_id": deck_id})
        assert r.status_code in (200, 201)
        data = r.get_json()
        assert data is not None
        queue = data.get("queue") or []
        assert len(queue) > 0


def test_scheduler_session_with_explicit_cards_still_works():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        r = client.post("/api/v1/scheduler/session", json={"cards": [{"id": 1}, {"id": 2}]})
        assert r.status_code in (200, 201)
        data = r.get_json()
        assert data is not None
        assert "queue" in data


def test_scheduler_session_demotes_three_correct_tagged_cards():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            deck_id = db.execute("INSERT INTO decks (name) VALUES (?)", ("D1",)).lastrowid
            note_a = db.execute(
                "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                (1, "Q1\x1fA1", "Q1", " streak-correct-3 ", "apkg"),
            ).lastrowid
            note_b = db.execute(
                "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                (1, "Q2\x1fA2", "Q2", "", "apkg"),
            ).lastrowid
            db.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?, ?)",
                (1, note_a, deck_id, 0, None, "apkg"),
            )
            db.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?, ?)",
                (2, note_b, deck_id, 0, None, "apkg"),
            )
            db.commit()

        r = client.post("/api/v1/scheduler/session", json={"deck_id": deck_id, "max_cards": 10})
        assert r.status_code in (200, 201)
        queue = r.get_json()["queue"]
        ids = [card["id"] for card in queue]
        # A three-correct streak is no longer a reason to drop a card: it is
        # demoted below fresh material so the session can still fill up.
        assert ids == [2, 1]


def test_scheduler_session_prioritizes_three_wrong_tagged_cards():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            deck_id = db.execute("INSERT INTO decks (name) VALUES (?)", ("D1",)).lastrowid
            note_wrong = db.execute(
                "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                (1, "Q1\x1fA1", "Q1", " streak-wrong-3 ", "apkg"),
            ).lastrowid
            note_learning = db.execute(
                "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                (1, "Q2\x1fA2", "Q2", "", "apkg"),
            ).lastrowid
            db.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?, ?)",
                (1, note_wrong, deck_id, 0, None, "apkg"),
            )
            db.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?, ?)",
                (2, note_learning, deck_id, 0, None, "apkg"),
            )
            db.execute(
                "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (1, 5.0, 10.0, 1, 0, 0, 0, "new"),
            )
            db.execute(
                "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (2, 5.0, 1.0, 3, 0, 0, 0, "new"),
            )
            db.commit()

        r = client.post("/api/v1/scheduler/session", json={"deck_id": deck_id, "max_cards": 10})
        assert r.status_code in (200, 201)
        queue = r.get_json()["queue"]
        ids = [card["id"] for card in queue]
        assert ids[:2] == [1, 2]


def test_scheduler_session_uses_last_review_to_break_stability_ties():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            deck_id = db.execute("INSERT INTO decks (name) VALUES (?)", ("D1",)).lastrowid
            ids: list[int] = []
            for label, last_review in (("older", 100), ("newer", 200)):
                note_id = db.execute(
                    "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                    (1, f"{label}\x1fA", label, "", "manual"),
                ).lastrowid
                card_id = db.execute(
                    "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?)",
                    (note_id, deck_id, 0, None, "manual"),
                ).lastrowid
                db.execute(
                    "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (card_id, 5.0, 4.0, 1, 0, 1, last_review, "sm2"),
                )
                ids.append(card_id)
            db.commit()

        r = client.post("/api/v1/scheduler/session", json={"deck_id": deck_id, "max_cards": 10})
        assert r.status_code in (200, 201)
        assert [card["id"] for card in r.get_json()["queue"]] == ids


def test_scheduler_session_filters_by_tags_inside_one_deck():
    """One large deck can be sliced by topic tags (judo, math, ...)."""
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            deck_id = db.execute("INSERT INTO decks (name) VALUES (?)", ("Everything",)).lastrowid

            def add_card(label: str, tags: str) -> int:
                note_id = db.execute(
                    "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                    (1, f"{label}\x1fA", label, tags, "manual"),
                ).lastrowid
                card_id = db.execute(
                    "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?)",
                    (note_id, deck_id, 0, None, "manual"),
                ).lastrowid
                db.execute(
                    "INSERT INTO card_states (card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (card_id, 5.0, 1.0, 0, 0, 0, 0, "new"),
                )
                return card_id

            judo_tachi = add_card("J1", "judo tachi-waza competition")
            judo_ne = add_card("J2", "judo ne_waza")
            math_limits = add_card("M1", "math analysis limits")
            db.commit()

        def queue_ids(**payload: Any) -> list[int]:
            response = client.post(
                "/api/v1/scheduler/session",
                json={"deck_id": deck_id, "max_cards": 10, **payload},
            )
            assert response.status_code == 201, response.get_json()
            return [card["id"] for card in response.get_json()["queue"]]

        assert sorted(queue_ids()) == sorted([judo_tachi, judo_ne, math_limits])
        assert sorted(queue_ids(tags="judo")) == sorted([judo_tachi, judo_ne])
        assert queue_ids(tags="tachi waza,judo") == [judo_tachi]
        assert queue_ids(tags="tachi-waza") == [judo_tachi]
        assert queue_ids(tags="math analysis limits") == [math_limits]
        assert queue_ids(tags=["tachi waza"]) == [judo_tachi]
        assert sorted(queue_ids(tags=["analysis", "limits"])) == [math_limits]
        assert sorted(queue_ids(tags="judo", tag_match="any")) == sorted([judo_tachi, judo_ne])
        assert queue_ids(tags="nothing-here") == []

        bad = client.post(
            "/api/v1/scheduler/session",
            json={"deck_id": deck_id, "tag_match": "sometimes"},
        )
        assert bad.status_code == 400
        assert bad.get_json()["error"]["code"] == "validation_error"


def test_scheduler_session_matches_tags_as_whole_names():
    """`csju-5` must not pick up `csju-5-4` or `csju-6-5` cards."""
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            deck_id = db.execute("INSERT INTO decks (name) VALUES (?)", ("Judo",)).lastrowid
            card_ids: dict[str, int] = {}
            for label, tag in (
                ("five", "csju-5"),
                ("five-four", "csju-5-4"),
                ("six-five", "csju-6-5"),
            ):
                note_id = db.execute(
                    "INSERT INTO notes (model_id, flds, sfld, tags, source) VALUES (?, ?, ?, ?, ?)",
                    (1, f"{label}\x1fA", label, f" judo {tag} ", "manual"),
                ).lastrowid
                card_ids[label] = db.execute(
                    "INSERT INTO cards (note_id, deck_id, ord, due, source) VALUES (?, ?, ?, ?, ?)",
                    (note_id, deck_id, 0, None, "manual"),
                ).lastrowid
            db.commit()

        def ids(**payload: Any) -> list[int]:
            r = client.post(
                "/api/v1/scheduler/session",
                json={"deck_id": deck_id, "max_cards": 10, **payload},
            )
            assert r.status_code == 201
            return [card["id"] for card in r.get_json()["queue"]]

        assert ids(tags="csju-5") == [card_ids["five"]]
        assert ids(tags="csju-6-5") == [card_ids["six-five"]]
        assert sorted(ids(tags=["csju-5", "csju-5-4"], tag_match="any")) == sorted(
            [card_ids["five"], card_ids["five-four"]]
        )
        assert ids(tags=["csju-5", "csju-5-4"], tag_match="all") == []


def test_scheduler_session_tag_filter_applies_to_explicit_cards():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        response = client.post(
            "/api/v1/scheduler/session",
            json={
                "cards": [
                    {"id": 1, "tags": "judo tachi-waza"},
                    {"id": 2, "tags": "math analysis limits"},
                ],
                "tags": "judo",
            },
        )
        assert response.status_code == 201
        assert [card["id"] for card in response.get_json()["queue"]] == [1]
        assert response.get_json()["tags"] == ["judo"]
        assert response.get_json()["tag_match"] == "all"


def test_scheduler_session_surfaces_database_failure():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("cards")
            db.execute("ALTER TABLE cards RENAME TO broken")
            db.commit()

        r = client.post("/api/v1/scheduler/session", json={})
        assert r.status_code == 500
        body = r.get_json()
        assert body["error"]["code"] == "internal_error"


# ---------------------------------------------------------------------------
# build_session unit tests (pure, deterministic) — design/02 §2.5
# ---------------------------------------------------------------------------


def _card(card_id: str, **overrides):
    card = {"id": card_id, "state": "review", "stability": 5.0, "last_seen": 0}
    card.update(overrides)
    return card


def test_build_session_is_deterministic_across_runs():
    cards = [
        _card(f"c{i}", priority=1, stability=(i % 3) * 1.0, last_seen=(i % 4) * 10)
        for i in range(15)
    ]
    kwargs: dict[str, Any] = dict(max_cards=10, easy_day_factor=1.0, cooldown_seconds=0, sibling_key="note_id")
    first = [c["id"] for c in fsrs.build_session(cards, **kwargs)]
    second = [c["id"] for c in fsrs.build_session(cards, **kwargs)]
    assert first == second
    assert len(first) == 10


def test_build_session_orders_by_explicit_priority_desc():
    cards = [
        _card("low", priority=1),
        _card("high", priority=5),
        _card("mid", priority=3),
    ]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None)]
    assert out == ["high", "mid", "low"]


def test_build_session_orders_by_stability_then_last_seen():
    cards = [
        _card("s9", stability=9.0),
        _card("s1", stability=1.0),
        _card("s5newer", stability=5.0, last_seen=100),
        _card("s5older", stability=5.0, last_seen=10),
    ]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None)]
    assert out == ["s1", "s5older", "s5newer", "s9"]


def test_build_session_total_order_preserves_input_index_on_full_tie():
    cards = [_card("a"), _card("b"), _card("c")]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None)]
    assert out == ["a", "b", "c"]


def test_build_session_derived_priority_due_learning_first():
    cards = [
        _card("n", state="new", stability=0.0),
        _card("r", state="review"),
        _card("l", state="learning"),
    ]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None)]
    assert out == ["l", "r", "n"]

    cards.append(_card("rl", state="relearning"))
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None)]
    assert out == ["l", "rl", "r", "n"]


def test_build_session_respects_max_cards():
    cards = [_card(f"c{i}", priority=i) for i in range(6)]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=3)]
    assert out == ["c5", "c4", "c3"]
    assert fsrs.build_session(cards, max_cards=0) == []
    assert len(fsrs.build_session(cards, max_cards=None)) == 6


def test_build_session_sibling_cooldown_forces_gap():
    cards = [
        _card("A", note_id="n1", priority=4),
        _card("B", note_id="n1", priority=3),
        _card("C", note_id="n2", priority=2),
        _card("D", note_id="n3", priority=1),
    ]
    # ceil(20 / 10) = 2 intervening non-sibling cards between A and B
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None, cooldown_seconds=20, sibling_key="note_id")]
    assert out == ["A", "C", "D", "B"]


def test_build_session_zero_cooldown_keeps_ranked_order():
    cards = [
        _card("A", note_id="n1", priority=4),
        _card("B", note_id="n1", priority=3),
        _card("C", note_id="n2", priority=2),
    ]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None, cooldown_seconds=0, sibling_key="note_id")]
    assert out == ["A", "B", "C"]


def test_build_session_sibling_dropped_when_cooldown_cannot_be_met():
    cards = [
        _card("A", note_id="n1", priority=4),
        _card("B", note_id="n1", priority=3),
        _card("C", note_id="n2", priority=2),
        _card("D", note_id="n3", priority=1),
    ]
    # ceil(10000 / 10) = 1000 intervening cards — never satisfiable here
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=None, cooldown_seconds=10000, sibling_key="note_id")]
    assert out == ["A", "C", "D"]


def test_build_session_easy_day_factor_caps_new_cards():
    cards = [_card(f"n{i}", state="new", stability=0.0) for i in range(6)]
    for factor, expected in ((1.0, 4), (0.5, 2), (0.0, 0)):
        out = fsrs.build_session(cards, max_cards=4, easy_day_factor=factor)
        assert len(out) == expected


def test_build_session_easy_day_keeps_reviews_when_factor_zero():
    cards = [
        _card("r1", state="review"),
        _card("r2", state="review"),
        _card("n1", state="new", stability=0.0),
    ]
    out = [c["id"] for c in fsrs.build_session(cards, max_cards=10, easy_day_factor=0.0)]
    assert out == ["r1", "r2"]

def test_scheduler_session_persists_across_cache_clear(app: Flask, api_client) -> None:
    from app.db import init_db
    init_db(app)
    r = api_client.post("/scheduler/session", json={"mode": "balanced", "blocks": []})
    assert r.status_code == 201
    sid = r.get_json()["session_id"]
    from app.api import scheduler as sched_mod
    sched_mod._SESSIONS.clear()
    r2 = api_client.get(f"/scheduler/session/{sid}")
    assert r2.status_code == 200
    assert r2.get_json()["session_id"] == sid
