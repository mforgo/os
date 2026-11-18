"""Skills blueprint — the math skill tree (design/09 §8, v1a).

Contract (all routes under ``/api/v1``, JSON):

- ``GET /skills`` → the full tree: ``branches``, ``nodes`` (with derived
  ``status`` and gate ``progress``), ``edges`` and a ``summary``. The tree is
  small (tens of nodes) and the UI needs every edge to draw the DAG, so there
  is no pagination.
- ``GET /skills/<node_id>`` → one node, same shape as in the tree (404 when
  unknown).
- ``POST /skills/progress`` ``{problem_id, evidence?, solved_at?}`` → the
  updated node. Marks a source-qualified problem (e.g.
  ``stovicek@w03:3.9``) solved; stars come from the dataset, never the
  client. Unknown problem → 404.
- ``DELETE /skills/progress/<problem_id>`` → 204. Removes the mark (idempotent
  when it was not set); unknown problem → 404.
- ``POST /skills/checkpoints/<node_id>``
  ``{status: passed|failed|not-attempted, score?, max_score?, note?}`` → the
  updated checkpoint node. ``not-attempted`` clears the attempt. Non-checkpoint
  nodes → 400.
- ``POST /skills/progress/<problem_id>/mint``
  ``{deck_id?, deck_name?, front?, back?, tags?}`` → mint a concept problem
  into ``cards.db`` as a fresh flashcard (one-way tree→deck, idempotent via a
  ``skill-problem:<id>`` tag). 200 on an existing mint, 201 on a new card.
- ``POST /skills/selfscore/import``
  ``{text, identity, source?, dry_run?, min_points?, default_year?, ...}`` →
  parse ONLY the caller's own pasted rows via ``mffkit.selfscore`` and credit
  matching problems / checkpoint scores. No network, no other students' data.
  Set ``dry_run: true`` for a preview; manual entry routes remain available.

Statuses are computed, never stored: ``mastered`` (gate met / checkpoint
passed), ``available`` (all prerequisites mastered), ``locked``.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.errors import ApiError, UnavailableError, ValidationProblem, error_response

try:
    from app import selfscore, skills, skills_plan
    from app.db import get_db
except ImportError:  # pragma: no cover - defensive, mirrors sibling modules
    selfscore = None  # type: ignore[assignment]
    skills = None  # type: ignore[assignment]
    skills_plan = None  # type: ignore[assignment]
    get_db = None  # type: ignore[assignment]

skills_bp = Blueprint("skills", __name__)


@skills_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _require_db() -> Any:
    if get_db is None or skills is None:
        raise UnavailableError("Skill tree is unavailable")
    return get_db("meta")


def _require_tree() -> Any:
    if skills is None:
        raise UnavailableError("Skill tree is unavailable")
    return skills


def _json_object() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationProblem("A JSON object body is required")
    return data


@skills_bp.route("/skills", methods=["GET"])
def get_tree():
    service = _require_tree()
    return service.build_tree(_require_db())


@skills_bp.route("/skills/<node_id>", methods=["GET"])
def get_skill(node_id: str):
    service = _require_tree()
    return service.get_node(_require_db(), node_id)


@skills_bp.route("/skills/progress", methods=["POST"])
def mark_problem():
    service = _require_tree()
    data = _json_object()
    problem_id = data.get("problem_id")
    if not isinstance(problem_id, str) or not problem_id.strip():
        raise ValidationProblem("problem_id is required")
    evidence = data.get("evidence", "")
    if not isinstance(evidence, str):
        raise ValidationProblem("evidence must be a string")
    solved_at = data.get("solved_at")
    if solved_at is not None and not isinstance(solved_at, str):
        raise ValidationProblem("solved_at must be an ISO-8601 string or null")
    db = _require_db()
    node_id = service.mark_problem_solved(
        db, problem_id.strip(), evidence=evidence, solved_at=solved_at
    )
    return service.get_node(db, node_id)


@skills_bp.route("/skills/progress/<problem_id>", methods=["DELETE"])
def unmark_problem(problem_id: str):
    service = _require_tree()
    service.unmark_problem_solved(_require_db(), problem_id)
    return "", 204


@skills_bp.route("/skills/checkpoints/<node_id>", methods=["POST"])
def record_checkpoint(node_id: str):
    service = _require_tree()
    data = _json_object()
    status = data.get("status")
    if not isinstance(status, str) or not status.strip():
        raise ValidationProblem("status is required")
    note = data.get("note", "")
    if not isinstance(note, str):
        raise ValidationProblem("note must be a string")
    db = _require_db()
    service.record_checkpoint(
        db,
        node_id,
        status=status.strip(),
        score=data.get("score"),
        max_score=data.get("max_score"),
        note=note,
    )
    return service.get_node(db, node_id)


@skills_bp.route("/skills/progress/<problem_id>/mint", methods=["POST"])
def mint_problem_card(problem_id: str):
    """Mint a solved concept problem into cards.db (design/09 §8 v2)."""
    if skills is None or skills_plan is None or get_db is None:
        raise UnavailableError("Skill tree or cards database is unavailable")
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        raise ValidationProblem("A JSON object body is required")
    card, created = skills_plan.mint_concept_card(
        _require_db(),
        get_db("cards"),
        problem_id,
        deck_id=data.get("deck_id"),
        deck_name=str(data.get("deck_name") or ""),
        front=data.get("front"),
        back=data.get("back"),
        tags=str(data.get("tags") or ""),
    )
    return {**card, "created": created}, 201 if created else 200


@skills_bp.route("/skills/selfscore/import", methods=["POST"])
def import_selfscore_rows():
    """Import the caller's own self-scored rows (design/09 §8 v3)."""
    if selfscore is None or skills is None or get_db is None:
        raise UnavailableError("Self-scored import is unavailable")
    data = _json_object()
    text = data.get("text")
    identity = data.get("identity")
    if not isinstance(text, str):
        raise ValidationProblem("text must be a string")
    if not isinstance(identity, str) or not identity.strip():
        raise ValidationProblem("identity is required")

    dry_run = data.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise ValidationProblem("dry_run must be a boolean")
    min_points = data.get("min_points")
    if min_points is not None and (
        isinstance(min_points, bool) or not isinstance(min_points, (int, float))
    ):
        raise ValidationProblem("min_points must be a number or null")
    default_year = data.get("default_year", 2026)
    if isinstance(default_year, bool) or not isinstance(default_year, int):
        raise ValidationProblem("default_year must be an integer")
    default_du = data.get("default_du")
    if default_du is not None and (
        isinstance(default_du, bool) or not isinstance(default_du, int)
    ):
        raise ValidationProblem("default_du must be an integer or null")

    return selfscore.import_selfscore(
        _require_db(),
        text=text,
        identity=identity.strip(),
        source=str(data.get("source") or "auto"),
        dry_run=dry_run,
        min_points=float(min_points) if min_points is not None else None,
        default_year=default_year,
        default_set=data.get("default_set"),
        default_du=default_du,
    )
