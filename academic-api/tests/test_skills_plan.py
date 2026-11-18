"""v2 integration: non-coercive session proposals and tree→deck minting."""

from __future__ import annotations

from flask import Flask
from flask.testing import FlaskClient


def _deck(api: FlaskClient, name: str) -> int:
    response = api.post("/decks", json={"name": name})
    assert response.status_code == 201, response.get_json()
    return response.get_json()["id"]


def test_session_plan_proposes_solving_before_reviews(api_client: FlaskClient):
    plan_response = api_client.get("/scheduler/plan?max_cards=5")
    assert plan_response.status_code == 200, plan_response.get_json()
    plan = plan_response.get_json()

    assert plan["policy"]["reviews_required_before_solving"] is False
    assert plan["policy"]["solve_first"] is True
    assert plan["reviews"]["backlog"] == 0
    assert plan["proposal"][0]["kind"] == "solve"
    assert plan["skills"]["next"][0]["node_id"] == "t000-school-algebra"
    assert plan["skills"]["next"][0]["problem_id"] == "hencl@01:1"
    # The proposal is read-only: it does not create a stored session.
    assert api_client.get("/scheduler/session/does-not-exist").status_code == 404

    deck_id = _deck(api_client, "Plan reviews")
    card_response = api_client.post(
        "/cards",
        json={"deck_id": deck_id, "flds": "Q\x1fA", "source": "manual"},
    )
    assert card_response.status_code == 201, card_response.get_json()
    card_id = card_response.get_json()["id"]

    plan = api_client.get(f"/scheduler/plan?max_cards=5&deck_id={deck_id}").get_json()
    assert plan["reviews"]["backlog"] == 1
    assert [entry["kind"] for entry in plan["proposal"]] == ["solve", "review"]
    assert plan["proposal"][1]["card_id"] == card_id


def test_session_plan_filters_reviews_by_tags(api_client: FlaskClient):
    deck_id = _deck(api_client, "Everything")
    tagged: dict[str, int] = {}
    for label, tags in (
        ("Judo", "judo tachi-waza"),
        ("Math", "math analysis limits"),
    ):
        response = api_client.post(
            "/cards",
            json={"deck_id": deck_id, "flds": f"{label}\x1fA", "tags": tags},
        )
        assert response.status_code == 201, response.get_json()
        tagged[label] = response.get_json()["id"]

    plan = api_client.get(
        f"/scheduler/plan?max_cards=5&deck_id={deck_id}&tags=judo"
    ).get_json()
    assert plan["reviews"]["backlog"] == 1
    assert plan["tags"] == ["judo"]
    assert plan["tag_match"] == "all"
    assert plan["proposal"][1]["card_id"] == tagged["Judo"]

    plan = api_client.get(
        f"/scheduler/plan?max_cards=5&deck_id={deck_id}&tags=math%20analysis%20limits"
    ).get_json()
    assert plan["reviews"]["backlog"] == 1
    assert plan["proposal"][1]["card_id"] == tagged["Math"]

    plan = api_client.get(
        f"/scheduler/plan?max_cards=5&deck_id={deck_id}&tags=nothing-here"
    ).get_json()
    assert plan["reviews"]["backlog"] == 0
    assert [entry["kind"] for entry in plan["proposal"]] == ["solve"]


def test_mint_concept_card_is_idempotent_and_one_way(app: Flask, api_client: FlaskClient):
    body = {"deck_name": "Skill concepts"}
    first = api_client.post("/skills/progress/hencl@01:1/mint", json=body)
    assert first.status_code == 201, first.get_json()
    card = first.get_json()
    assert card["created"] is True
    assert card["source"] == "skill-tree"
    assert "skill-problem:hencl@01:1" in card["tags"].split()
    assert "skill-node:t000-school-algebra" in card["tags"].split()
    assert "Školská algebra" in card["flds"]

    second = api_client.post("/skills/progress/hencl@01:1/mint", json=body)
    assert second.status_code == 200
    assert second.get_json()["id"] == card["id"]
    assert second.get_json()["created"] is False

    with app.app_context():
        from app.db import get_db

        db = get_db("cards")
        assert db.execute(
            "SELECT COUNT(*) AS n FROM notes WHERE source = 'skill-tree'"
        ).fetchone()["n"] == 1
        assert db.execute(
            "SELECT COUNT(*) AS n FROM cards WHERE source = 'skill-tree'"
        ).fetchone()["n"] == 1
        assert db.execute(
            "SELECT migration_path FROM card_states WHERE card_id = ?", (card["id"],)
        ).fetchone()["migration_path"] == "new"
        # Minting is not the same as solving: the skill ledger stays untouched.
        assert (
            get_db("meta")
            .execute("SELECT COUNT(*) AS n FROM skill_progress")
            .fetchone()["n"]
            == 0
        )


def test_mint_rejects_non_concept_and_unknown_problems(api_client: FlaskClient):
    non_concept = api_client.post(
        "/skills/progress/stovicek@w01:1.1/mint", json={}
    )
    assert non_concept.status_code == 400
    assert "only concept problems" in non_concept.get_json()["error"]["message"]

    unknown = api_client.post("/skills/progress/nope@00:1/mint", json={})
    assert unknown.status_code == 404

    bad_tag = api_client.post(
        "/skills/progress/hencl@01:2/mint", json={"tags": "ok bad tag!"}
    )
    assert bad_tag.status_code == 400
