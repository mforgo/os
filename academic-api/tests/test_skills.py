"""Skills API — YAML sync, derived statuses, progress and checkpoints.

The tests use the real ``design/skill-tree`` datasets (the dev checkout is
resolved automatically) so they pin behaviour to the same data the renderer
validates. A second group uses a tiny tmp dataset to exercise the
``SKILL_TREE_DIR`` override and the one-time ``progress.yaml`` seed.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.config import AppConfig
from app.db import get_db
from app import create_app

# ``api_client`` already prefixes ``/api/v1``.
BASE = "/skills"


def _node(tree: dict[str, Any], node_id: str) -> dict[str, Any]:
    for node in tree["nodes"]:
        if node["id"] == node_id:
            return node
    raise AssertionError(f"node {node_id!r} missing from tree")


def _solve(api: FlaskClient, problem_id: str) -> dict[str, Any]:
    response = api.post(f"{BASE}/progress", json={"problem_id": problem_id})
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def test_tree_loads_real_datasets_and_derives_statuses(api_client: FlaskClient):
    response = api_client.get("/skills")
    assert response.status_code == 200
    tree = response.get_json()

    assert [branch["id"] for branch in tree["branches"]] == [
        "foundations",
        "analysis",
        "competition",
        "discrete",
        "lingebra",
    ]
    assert tree["summary"]["nodes"] == 57
    assert tree["summary"]["branches"] == 5
    assert tree["summary"]["edges"] == 88
    assert tree["summary"]["solved_problems"] == 0

    # Exactly one root is available; everything else starts locked.
    assert tree["summary"]["available"] == 1
    assert tree["summary"]["mastered"] == 0
    assert _node(tree, "t000-school-algebra")["status"] == "available"
    assert _node(tree, "la-g000")["status"] == "locked"

    la = _node(tree, "la-g000")
    assert len(la["problems"]) == 12
    assert la["problems"][0]["id"] == "stovicek@w01:1.1"
    assert la["gate"] == {"min_solved": 5, "min_stars": 1, "checkpoint": None}

    # Every derived status is one of the three, and availability is honest.
    nodes = {node["id"]: node for node in tree["nodes"]}
    for node in tree["nodes"]:
        assert node["status"] in {"mastered", "available", "locked"}
        if node["status"] == "available":
            assert all(nodes[p]["status"] == "mastered" for p in node["prereq"])
        if node["status"] == "locked":
            assert not all(nodes[p]["status"] == "mastered" for p in node["prereq"])

    # Checkpoints carry the gate text and the ledger shape.
    checkpoint = _node(tree, "la-x001")
    assert checkpoint["kind"] == "checkpoint"
    assert checkpoint["problems"] == []
    assert checkpoint["progress"]["checkpoint_status"] == "not-attempted"
    assert "midterm" in checkpoint["gate"]["checkpoint"].lower()


def test_stars_are_required_before_a_node_is_mastered(api_client: FlaskClient):
    # Master the Tier-0 root, which unlocks linear algebra's first node.
    for item in ("hencl@01:1", "hencl@01:2", "hencl@01:3"):
        _solve(api_client, item)

    node = _solve(api_client, "stovicek@w01:1.1")
    assert node["status"] == "available"

    # Four basic items: the 5-solved/1-star gate is still open.
    for item in ("stovicek@w01:1.2", "stovicek@w01:1.3", "stovicek@w01:1.4"):
        node = _solve(api_client, item)
    assert node["progress"] == {
        "solved": 4,
        "stars": 0,
        "required_solved": 5,
        "required_stars": 1,
        "met": False,
        "checkpoint_status": None,
        "score": None,
        "max_score": None,
        "attempted_at": None,
        "note": "",
    }
    assert node["status"] == "available"

    tree = api_client.get("/skills").get_json()
    assert _node(tree, "la-g000")["status"] == "available"
    assert _node(tree, "la-z000")["status"] == "locked"

    # One 1-star item flips the gate and unlocks the next node.
    node = _solve(api_client, "stovicek@w01:1.9")
    assert node["status"] == "mastered"
    assert node["progress"]["stars"] == 1

    tree = api_client.get("/skills").get_json()
    assert _node(tree, "la-g000")["status"] == "mastered"
    assert _node(tree, "la-z000")["status"] == "available"
    assert tree["summary"]["solved_problems"] == 8

    # Unmarking the starred item takes the node back to available and
    # re-locks the child.
    response = api_client.delete(f"{BASE}/progress/stovicek@w01:1.9")
    assert response.status_code == 204
    tree = api_client.get("/skills").get_json()
    assert _node(tree, "la-g000")["status"] == "available"
    assert _node(tree, "la-z000")["status"] == "locked"


def test_progress_is_idempotent_and_persists_in_meta_db(app: Flask, api_client: FlaskClient):
    first = _solve(api_client, "stovicek@w02:2.1")
    second = _solve(api_client, "stovicek@w02:2.1")
    assert first["progress"]["solved"] == 1
    assert second["progress"]["solved"] == 1

    # A second request context sees the same ledger (it lives in meta.db, not
    # in a process-local cache).
    with app.app_context():
        rows = get_db("meta").execute(
            "SELECT problem_id, stars FROM skill_progress"
        ).fetchall()
    assert [dict(row) for row in rows] == [
        {"problem_id": "stovicek@w02:2.1", "stars": 0}
    ]

    # Client-supplied stars are ignored: the dataset is authoritative.
    response = api_client.post(
        f"{BASE}/progress",
        json={"problem_id": "stovicek@w02:2.7", "stars": 99},
    )
    assert response.status_code == 200
    assert response.get_json()["progress"]["stars"] == 1


def test_checkpoint_attempts_drive_checkpoint_status(app: Flask, api_client: FlaskClient):
    response = api_client.post(
        f"{BASE}/checkpoints/la-x001",
        json={"status": "passed", "score": 40, "max_score": 70, "note": "sample 1"},
    )
    assert response.status_code == 200
    checkpoint = response.get_json()
    assert checkpoint["status"] == "mastered"
    assert checkpoint["progress"]["met"] is True
    assert checkpoint["progress"]["checkpoint_status"] == "passed"
    assert checkpoint["progress"]["score"] == 40
    assert checkpoint["progress"]["note"] == "sample 1"

    # The exam checkpoint also needs la-d000 and the second midterm.
    tree = api_client.get("/skills").get_json()
    assert _node(tree, "la-x003")["status"] == "locked"

    response = api_client.post(
        f"{BASE}/checkpoints/la-x001", json={"status": "failed"}
    )
    assert response.status_code == 200
    assert response.get_json()["progress"]["met"] is False
    assert response.get_json()["status"] == "locked"

    response = api_client.post(
        f"{BASE}/checkpoints/la-x001", json={"status": "not-attempted"}
    )
    assert response.status_code == 200
    assert response.get_json()["progress"]["checkpoint_status"] == "not-attempted"
    with app.app_context():
        assert (
            get_db("meta")
            .execute("SELECT 1 FROM skill_checkpoints WHERE node_id = 'la-x001'")
            .fetchone()
            is None
        )


def test_node_detail_and_error_contract(api_client: FlaskClient):
    response = api_client.get("/skills/la-g000")
    assert response.status_code == 200
    assert response.get_json()["id"] == "la-g000"

    assert api_client.get("/skills/does-not-exist").status_code == 404
    unknown = api_client.post(f"{BASE}/progress", json={"problem_id": "nope@00:1"})
    assert unknown.status_code == 404
    assert unknown.get_json()["error"]["code"] == "not_found"
    assert api_client.delete(f"{BASE}/progress/nope@00:1").status_code == 404

    assert api_client.post(f"{BASE}/progress", json={}).status_code == 400
    assert api_client.post(f"{BASE}/progress", data="x").status_code == 400

    not_checkpoint = api_client.post(
        f"{BASE}/checkpoints/la-g000", json={"status": "passed"}
    )
    assert not_checkpoint.status_code == 400
    assert api_client.post(f"{BASE}/checkpoints/nope", json={"status": "passed"}).status_code == 404
    assert api_client.post(f"{BASE}/checkpoints/la-x001", json={}).status_code == 400
    assert (
        api_client.post(
            f"{BASE}/checkpoints/la-x001", json={"status": "maybe"}
        ).status_code
        == 400
    )
    assert (
        api_client.post(
            f"{BASE}/checkpoints/la-x001", json={"status": "passed", "score": "high"}
        ).status_code
        == 400
    )


@pytest.fixture
def tiny_tree(tmp_path: Path) -> Path:
    directory = tmp_path / "skill-tree"
    directory.mkdir()
    (directory / "tiny.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            branch: tiny
            title: "Tiny branch"
            description: "Fixture"
            nodes:
              tiny-root:
                name: "Root"
                tags: [tiny]
                kind: skill
                prereq: []
                sources: []
                problems:
                  - { id: "src@01:1", stars: 1 }
                  - { id: "src@01:2", stars: 0 }
                gate: { min-solved: 1, min-stars: 1 }
                unlock: [tiny-child]
                evidence: []
              tiny-child:
                name: "Child"
                tags: [tiny]
                kind: skill
                prereq: [tiny-root]
                sources: []
                problems:
                  - { id: "src@01:3", stars: 0 }
                gate: { min-solved: 1, min-stars: 0 }
                unlock: []
                evidence: []
            """
        ),
        encoding="utf-8",
    )
    (directory / "progress.yaml").write_text(
        textwrap.dedent(
            """\
            solved:
              src@01:1:
                date: 2026-10-30
                stars: 1
                evidence: ""
            checkpoints: {}
            """
        ),
        encoding="utf-8",
    )
    return directory


def test_tree_dir_override_and_progress_seed(tmp_path: Path, tiny_tree: Path):
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    app.config["SKILL_TREE_DIR"] = str(tiny_tree)
    api = app.test_client()

    tree = api.get("/api/v1/skills").get_json()
    assert [branch["id"] for branch in tree["branches"]] == ["tiny"]
    assert tree["summary"]["nodes"] == 2
    root = _node(tree, "tiny-root")
    assert root["problems"][0]["solved"] is True
    assert root["status"] == "mastered"
    assert _node(tree, "tiny-child")["status"] == "available"

    # Saving the child's problem reaches the child through the same ledger.
    response = api.post(
        "/api/v1/skills/progress", json={"problem_id": "src@01:3"}
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "mastered"


def _problem(node: dict[str, Any], problem_id: str) -> dict[str, Any]:
    for problem in node["problems"]:
        if problem["id"] == problem_id:
            return problem
    raise AssertionError(f"problem {problem_id!r} missing from node {node['id']!r}")


def test_generated_statements_are_imported(api_client: FlaskClient):
    tree = api_client.get("/skills").get_json()

    # Each source prefix is represented: Hencl (analysis), Fiala (discrete),
    # Řešitel (competition), Stovíček weekly sheets (linear algebra).
    assert "přímku" in _problem(_node(tree, "la-g000"), "stovicek@w01:1.1")["statement"]
    assert (
        _problem(_node(tree, "t000-school-algebra"), "hencl@01:1")["statement"]
        == "Vyřešte: √(x² + 2x − 3) ≥ √(x² + 3x − 4)"
    )

    # Problems without a public source keep the fallback: an empty string, so
    # the UI shows the source reference instead of inventing text.
    for node in tree["nodes"]:
        for problem in node["problems"]:
            assert isinstance(problem["statement"], str)
    # The published Stovíček DÚ PDFs now provide homework statements too, using
    # their printed labels (du2:2.1, du3:3.1, ...). Only Hencl 17:8 is missing.
    problems = {
        problem["id"]: problem
        for node in tree["nodes"]
        for problem in node["problems"]
    }
    assert "Pro která a" in problems["stovicek@du1:1.1"]["statement"]
    assert "matice" in problems["stovicek@du3:3.2"]["statement"].lower()
    assert problems["hencl@17:8"]["statement"] == ""


def test_statements_are_available_on_node_detail(api_client: FlaskClient):
    node = api_client.get("/skills/la-g000").get_json()
    assert "přímku" in _problem(node, "stovicek@w01:1.1")["statement"]


def test_generated_solutions_are_imported(api_client: FlaskClient):
    tree = api_client.get("/skills").get_json()
    problems = {
        problem["id"]: problem
        for node in tree["nodes"]
        for problem in node["problems"]
    }

    # Fiala publishes no key, so the shipped solutions are authored and must be
    # labelled as such rather than presented as official.
    fiala = problems["fiala-dm1@01:1"]
    assert fiala["solution_provenance"] == "authored"
    assert "Sókratés" in fiala["solution"]
    assert fiala["solution_source"].endswith("01-zadani.pdf")

    assert problems["hencl@01:1"]["solution_provenance"] == "official-hint"
    assert problems["hencl@01:1"]["solution"]
    # Stovíček weekly results were upgraded to full worked solutions from the
    # separate řešení PDFs; only text after the Řešení marker is stored.
    assert problems["stovicek@w01:1.1"]["solution_provenance"] == "official"
    assert problems["stovicek@w01:1.1"]["solution"]
    assert "Úloha" not in problems["stovicek@w01:1.1"]["solution"]
    assert problems["resitel@S1-2026:C1"]["solution_provenance"] == "official"
    assert problems["resitel@S1-2026:C1"]["solution"]

    # Every problem exposes the three solution keys; ids with no published
    # material keep them empty so the UI can show a "not published" fallback.
    for problem in problems.values():
        assert isinstance(problem["solution"], str)
        assert isinstance(problem["solution_provenance"], str)
        assert isinstance(problem["solution_source"], str)
    du = [problem for problem_id, problem in problems.items() if problem_id.startswith("stovicek@du")]
    assert du and all(problem["solution"] == "" for problem in du)


@pytest.fixture
def statement_tree(tmp_path: Path) -> Path:
    directory = tmp_path / "skill-tree"
    directory.mkdir()
    (directory / "tiny.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            branch: stmt
            title: "Statement branch"
            description: "Fixture"
            nodes:
              stmt-root:
                name: "Root"
                tags: [stmt]
                kind: skill
                prereq: []
                sources: []
                problems:
                  - { id: "src@01:1", stars: 1, statement: "Inline fallback for one.", solution: "Inline solution for one.", solution-provenance: authored, solution-source: "https://example.test/one" }
                  - { id: "src@01:2", stars: 0, statement: "Inline statement for two.", solution: "Inline solution for two.", solution-provenance: official-hint }
                  - { id: "src@01:3", stars: 0 }
                gate: { min-solved: 1, min-stars: 0 }
                unlock: []
                evidence: []
            """
        ),
        encoding="utf-8",
    )
    (directory / "statements.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            statements:
              src@01:1: "Generated statement for one."
              src@01:9: "Orphan statement for an uncited id."
            """
        ),
        encoding="utf-8",
    )
    (directory / "solutions.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            solutions:
              src@01:1:
                text: "Generated solution for one."
                provenance: official
                source: "https://example.test/generated"
              src@01:9:
                text: "Orphan solution for an uncited id."
                provenance: official
            """
        ),
        encoding="utf-8",
    )
    return directory


def _statement_app(tmp_path: Path, tree: Path) -> Flask:
    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    app.config["SKILL_TREE_DIR"] = str(tree)
    return app


def test_generated_and_inline_statements_precedence(
    tmp_path: Path, statement_tree: Path
):
    application = _statement_app(tmp_path, statement_tree)
    api = application.test_client()

    tree = api.get("/api/v1/skills").get_json()
    root = _node(tree, "stmt-root")
    # Generated text wins over an inline statement…
    assert _problem(root, "src@01:1")["statement"] == "Generated statement for one."
    # …an inline statement is used when the id is absent from the file…
    assert _problem(root, "src@01:2")["statement"] == "Inline statement for two."
    # …and a problem with neither falls back to an empty string.
    assert _problem(root, "src@01:3")["statement"] == ""

    with application.app_context():
        rows = get_db("meta").execute(
            "SELECT id, statement FROM skill_problems ORDER BY id"
        ).fetchall()
    assert [dict(row) for row in rows] == [
        {"id": "src@01:1", "statement": "Generated statement for one."},
        {"id": "src@01:2", "statement": "Inline statement for two."},
        {"id": "src@01:3", "statement": ""},
    ]


def test_generated_and_inline_solutions_precedence(
    tmp_path: Path, statement_tree: Path
):
    application = _statement_app(tmp_path, statement_tree)
    api = application.test_client()

    tree = api.get("/api/v1/skills").get_json()
    root = _node(tree, "stmt-root")
    # Generated solution wins over an inline solution…
    generated = _problem(root, "src@01:1")
    assert generated["solution"] == "Generated solution for one."
    assert generated["solution_provenance"] == "official"
    assert generated["solution_source"] == "https://example.test/generated"
    # …an inline solution is used when the id is absent from the file…
    inline = _problem(root, "src@01:2")
    assert inline["solution"] == "Inline solution for two."
    assert inline["solution_provenance"] == "official-hint"
    # …and a problem with neither falls back to empty solution fields.
    missing = _problem(root, "src@01:3")
    assert missing["solution"] == ""
    assert missing["solution_provenance"] == ""
    assert missing["solution_source"] == ""

    with application.app_context():
        rows = get_db("meta").execute(
            "SELECT id, solution, solution_provenance, solution_source "
            "FROM skill_problems ORDER BY id"
        ).fetchall()
    assert [dict(row) for row in rows] == [
        {
            "id": "src@01:1",
            "solution": "Generated solution for one.",
            "solution_provenance": "official",
            "solution_source": "https://example.test/generated",
        },
        {
            "id": "src@01:2",
            "solution": "Inline solution for two.",
            "solution_provenance": "official-hint",
            "solution_source": "",
        },
        {
            "id": "src@01:3",
            "solution": "",
            "solution_provenance": "",
            "solution_source": "",
        },
    ]


def test_solution_edits_and_branch_resyncs_keep_the_effective_text(
    tmp_path: Path, statement_tree: Path
):
    application = _statement_app(tmp_path, statement_tree)
    api = application.test_client()

    # Solving a problem must not disturb the statement snapshot.
    response = api.post(
        "/api/v1/skills/progress", json={"problem_id": "src@01:2"}
    )
    assert response.status_code == 200
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:2")["statement"] == "Inline statement for two."

    # Editing the generated file re-applies it on the next request.
    (statement_tree / "statements.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            statements:
              src@01:1: "Revised generated statement for one."
            """
        ),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:1")["statement"] == "Revised generated statement for one."

    # A branch resync re-inserts inline statements first; generated text must
    # still win afterwards.
    branch = statement_tree / "tiny.yaml"
    branch.write_text(
        branch.read_text(encoding="utf-8").replace('"Fixture"', '"Fixture v2"'),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:1")["statement"] == "Revised generated statement for one."
    assert _problem(root, "src@01:2")["statement"] == "Inline statement for two."

    # Without the generated file the inline statements are the fallback.
    (statement_tree / "statements.yaml").unlink()
    branch.write_text(
        branch.read_text(encoding="utf-8").replace('"Fixture v2"', '"Fixture v3"'),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:1")["statement"] == "Inline fallback for one."
    assert _problem(root, "src@01:2")["statement"] == "Inline statement for two."
    assert _problem(root, "src@01:3")["statement"] == ""


def test_solution_edits_and_branch_resyncs_keep_the_effective_text(
    tmp_path: Path, statement_tree: Path
):
    application = _statement_app(tmp_path, statement_tree)
    api = application.test_client()

    # Solving a problem must not disturb the solution snapshot.
    response = api.post(
        "/api/v1/skills/progress", json={"problem_id": "src@01:2"}
    )
    assert response.status_code == 200
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:2")["solution"] == "Inline solution for two."

    # Editing the generated file re-applies it on the next request.
    (statement_tree / "solutions.yaml").write_text(
        textwrap.dedent(
            """\
            version: 1
            solutions:
              src@01:1:
                text: "Revised generated solution for one."
                provenance: official-answer
            """
        ),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    revised = _problem(root, "src@01:1")
    assert revised["solution"] == "Revised generated solution for one."
    assert revised["solution_provenance"] == "official-answer"
    assert revised["solution_source"] == ""

    # A branch resync re-inserts inline solutions first; generated text must
    # still win afterwards.
    branch = statement_tree / "tiny.yaml"
    branch.write_text(
        branch.read_text(encoding="utf-8").replace('"Fixture"', '"Fixture v2"'),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    assert _problem(root, "src@01:1")["solution"] == "Revised generated solution for one."
    assert _problem(root, "src@01:2")["solution"] == "Inline solution for two."

    # Without the generated file the inline solutions are the fallback.
    (statement_tree / "solutions.yaml").unlink()
    branch.write_text(
        branch.read_text(encoding="utf-8").replace('"Fixture v2"', '"Fixture v3"'),
        encoding="utf-8",
    )
    root = _node(api.get("/api/v1/skills").get_json(), "stmt-root")
    fallback = _problem(root, "src@01:1")
    assert fallback["solution"] == "Inline solution for one."
    assert fallback["solution_provenance"] == "authored"
    assert fallback["solution_source"] == "https://example.test/one"
    assert _problem(root, "src@01:2")["solution"] == "Inline solution for two."
    assert _problem(root, "src@01:3")["solution"] == ""
