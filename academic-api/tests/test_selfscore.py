"""v3 API: own-data-only self-scored import and gate auto-credit."""

from __future__ import annotations

from flask import Flask
from flask.testing import FlaskClient

BASE = "/skills/selfscore/import"

_RESITEL = """nick,D1-2026:A1,S2-2026:A1
mforgo,10,5
other,1,10
"""

_CHECKPOINT = """nick,midterm-1 (70)
mforgo,36
other,70
"""


def _import(api: FlaskClient, text: str, **extra: object) -> dict[str, object]:
    response = api.post(BASE, json={"text": text, "identity": "mforgo", **extra})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_dry_run_previews_credits_without_touching_ledger(app: Flask, api_client: FlaskClient):
    preview = _import(api_client, _RESITEL, dry_run=True)

    assert preview["applied"] is False
    assert preview["parsed"] == 2
    assert [row["problem_id"] for row in preview["credited"]] == [
        "resitel@D1-2026:A1",
        "resitel@S2-2026:A1",
    ]
    assert preview["summary"]["solved_problems"] == 0
    with app.app_context():
        from app.db import get_db

        assert (
            get_db("meta")
            .execute("SELECT COUNT(*) AS n FROM skill_progress")
            .fetchone()["n"]
            == 0
        )

    result = _import(api_client, _RESITEL)
    assert result["applied"] is True
    assert result["summary"]["solved_problems"] == 2
    assert result["credited"][0]["stars"] == 2  # dataset, not the pasted score
    assert "identity=mforgo" in result["credited"][0]["evidence"]

    with app.app_context():
        from app.db import get_db

        row = get_db("meta").execute(
            "SELECT stars, evidence FROM skill_progress WHERE problem_id = ?",
            ("resitel@D1-2026:A1",),
        ).fetchone()
        assert row["stars"] == 2
        assert result["checksum"][:12] in row["evidence"]


def test_checkpoint_score_maps_to_pass_fail(app: Flask, api_client: FlaskClient):
    result = _import(api_client, _CHECKPOINT)
    assert result["checkpoints"][0]["node_id"] == "la-x001"
    assert result["checkpoints"][0]["status"] == "passed"
    assert result["checkpoints"][0]["score"] == 36
    assert result["checkpoints"][0]["max_score"] == 70
    assert result["checkpoints"][0]["threshold"] == 0.5

    tree = api_client.get("/skills").get_json()
    node = next(node for node in tree["nodes"] if node["id"] == "la-x001")
    assert node["status"] == "mastered"
    assert node["progress"]["checkpoint_status"] == "passed"

    failed = _import(api_client, _CHECKPOINT.replace("mforgo,36", "mforgo,30"))
    assert failed["checkpoints"][0]["status"] == "failed"
    tree = api_client.get("/skills").get_json()
    node = next(node for node in tree["nodes"] if node["id"] == "la-x001")
    assert node["progress"]["checkpoint_status"] == "failed"


def test_only_own_rows_affect_checksum_and_skips_are_honest(api_client: FlaskClient):
    first = _import(api_client, _CHECKPOINT, dry_run=True)
    changed_other = _CHECKPOINT.replace("other,70", "other,1")
    second = _import(api_client, changed_other, dry_run=True)

    assert first["checksum"] == second["checksum"]
    assert all("other" not in str(item) for item in first["credited"])

    unknown = _import(
        api_client,
        "nick,D1-2026:A1,resitel@D1-2026:A9\nmforgo,10,7\n",
        dry_run=True,
    )
    assert unknown["skipped"] == [
        {"reason": "unknown_problem", "problem_id": "resitel@D1-2026:A9"}
    ]


def test_manual_entry_still_works_after_import(api_client: FlaskClient):
    _import(api_client, _RESITEL)
    response = api_client.post(
        "/skills/progress", json={"problem_id": "hencl@01:1", "evidence": "manual"}
    )
    assert response.status_code == 200
    assert response.get_json()["progress"]["solved"] == 1


def test_import_validation(api_client: FlaskClient):
    assert api_client.post(BASE, json={"text": _RESITEL}).status_code == 400
    assert api_client.post(BASE, json={"identity": "mforgo"}).status_code == 400
    assert (
        api_client.post(
            BASE, json={"text": _RESITEL, "identity": "mforgo", "source": "nope"}
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            BASE,
            json={"text": _RESITEL, "identity": "nobody", "dry_run": True},
        ).status_code
        == 400
    )
