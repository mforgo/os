"""Plan HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``plan`` module
switch: disabling the module 404s every endpoint while leaving data intact.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, error_response
from app.modules import require_module
from app.plan import service
from app.search import delete_document, upsert_document

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

plan_bp = Blueprint("plan", __name__)


@plan_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "life") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _index_commitment(result: dict[str, Any]) -> None:
    try:
        upsert_document(
            _db("meta"), "commitment", result["id"], result["title"], result.get("notes") or ""
        )
    except Exception:  # noqa: BLE001 - search is a best-effort index
        current_app.logger.warning("Failed to index commitment %s", result.get("id"))


# --- Areas ------------------------------------------------------------------


@plan_bp.get("/plan/areas")
def list_areas():
    require_module("plan")
    return {"areas": service.areas(_db())}


@plan_bp.post("/plan/areas")
def create_area():
    require_module("plan")
    return service.create_area(_db(), _json()), 201


@plan_bp.patch("/plan/areas/<int:area_id>")
def update_area(area_id: int):
    require_module("plan")
    return service.update_area(_db(), area_id, _json())


@plan_bp.delete("/plan/areas/<int:area_id>")
def delete_area(area_id: int):
    require_module("plan")
    service.archive(_db(), "areas", area_id)
    return "", 204


# --- Goals ------------------------------------------------------------------


@plan_bp.get("/plan/goals")
def list_goals():
    require_module("plan")
    area_id = request.args.get("area_id", type=int)
    return {"goals": service.goals(_db(), area_id)}


@plan_bp.post("/plan/goals")
def create_goal():
    require_module("plan")
    return service.create_goal(_db(), _json()), 201


@plan_bp.patch("/plan/goals/<int:goal_id>")
def update_goal(goal_id: int):
    require_module("plan")
    return service.update_goal(_db(), goal_id, _json())


@plan_bp.delete("/plan/goals/<int:goal_id>")
def delete_goal(goal_id: int):
    require_module("plan")
    service.archive(_db(), "goals", goal_id)
    return "", 204


# --- Projects ---------------------------------------------------------------


@plan_bp.get("/plan/projects")
def list_projects():
    require_module("plan")
    return {
        "projects": service.projects(
            _db(),
            request.args.get("area_id", type=int),
            request.args.get("goal_id", type=int),
        )
    }


@plan_bp.post("/plan/projects")
def create_project():
    require_module("plan")
    return service.create_project(_db(), _json()), 201


@plan_bp.patch("/plan/projects/<int:project_id>")
def update_project(project_id: int):
    require_module("plan")
    return service.update_project(_db(), project_id, _json())


@plan_bp.delete("/plan/projects/<int:project_id>")
def delete_project(project_id: int):
    require_module("plan")
    service.archive(_db(), "projects", project_id)
    return "", 204


# --- Commitments ------------------------------------------------------------


@plan_bp.get("/plan/commitments")
def list_commitments():
    require_module("plan")
    args = request.args
    return service.commitments(
        _db(),
        status=args.get("status"),
        kind=args.get("kind"),
        area_id=args.get("area_id", type=int),
        project_id=args.get("project_id", type=int),
        goal_id=args.get("goal_id", type=int),
        from_date=args.get("from"),
        to_date=args.get("to"),
        limit=args.get("limit", default=50, type=int),
        cursor=args.get("cursor"),
    )


@plan_bp.post("/plan/commitments")
def create_commitment():
    require_module("plan")
    result = service.create_commitment(_db(), _json(), meta_conn=_db("meta"))
    _index_commitment(result)
    return result, 201


@plan_bp.patch("/plan/commitments/<int:commitment_id>")
def update_commitment(commitment_id: int):
    require_module("plan")
    result = service.update_commitment(_db(), commitment_id, _json())
    _index_commitment(result)
    return result


@plan_bp.delete("/plan/commitments/<int:commitment_id>")
def delete_commitment(commitment_id: int):
    require_module("plan")
    service.delete_commitment(_db(), commitment_id)
    delete_document(_db("meta"), "commitment", commitment_id)
    return "", 204


@plan_bp.post("/plan/commitments/<int:commitment_id>/complete")
def complete_commitment(commitment_id: int):
    require_module("plan")
    return service.complete(_db(), commitment_id, _json())


@plan_bp.post("/plan/commitments/<int:commitment_id>/reopen")
def reopen_commitment(commitment_id: int):
    require_module("plan")
    return service.reopen(_db(), commitment_id)


@plan_bp.post("/plan/commitments/<int:commitment_id>/log")
def log_commitment(commitment_id: int):
    require_module("plan")
    return service.log_occurrence(_db(), commitment_id, _json()), 201


@plan_bp.post("/plan/commitments/<int:commitment_id>/reschedule")
def reschedule_commitment(commitment_id: int):
    require_module("plan")
    return service.reschedule(_db(), commitment_id, _json())


@plan_bp.get("/plan/commitments/<int:commitment_id>/dependencies")
def get_dependencies(commitment_id: int):
    require_module("plan")
    return service.dependencies(_db(), commitment_id)


@plan_bp.post("/plan/commitments/<int:commitment_id>/dependencies")
def add_dependency(commitment_id: int):
    require_module("plan")
    return service.add_dependency(_db(), commitment_id, _json()), 201


@plan_bp.delete("/plan/commitments/<int:commitment_id>/dependencies/<int:dep_id>")
def remove_dependency(commitment_id: int, dep_id: int):
    require_module("plan")
    service.remove_dependency(_db(), commitment_id, dep_id)
    return "", 204


@plan_bp.put("/plan/commitments/<int:commitment_id>/tags")
def set_commitment_tags(commitment_id: int):
    require_module("plan")
    return {"tags": service.set_tags(_db(), commitment_id, _json())}


# --- Inbox / tags / habits / views -----------------------------------------


@plan_bp.get("/plan/inbox")
def get_inbox():
    require_module("plan")
    return service.inbox(_db(), request.args.get("limit", default=50, type=int))


@plan_bp.post("/plan/inbox/<int:commitment_id>/triage")
def triage_inbox(commitment_id: int):
    require_module("plan")
    result = service.triage(_db(), commitment_id, _json())
    _index_commitment(result)
    return result


@plan_bp.get("/plan/tags")
def list_tags():
    require_module("plan")
    return {"tags": service.tags(_db())}


@plan_bp.post("/plan/tags")
def create_tag():
    require_module("plan")
    return service.create_tag(_db(), _json()), 201


@plan_bp.get("/plan/habits/adherence")
def habits_adherence():
    require_module("plan")
    return service.habits_adherence(
        _db(), request.args.get("from"), request.args.get("to")
    )


@plan_bp.get("/plan/views/<view>")
def plan_view(view: str):
    require_module("plan")
    if view == "today":
        return service.view_today(_db(), request.args.get("date"))
    if view == "board":
        return service.view_board(_db())
    if view == "calendar":
        return service.view_calendar(
            _db(), request.args.get("from"), request.args.get("to")
        )
    raise ApiError(f"unknown plan view: {view}", code="not_found", status_code=404)


# --- Study union (D12 / O5) -------------------------------------------------


@plan_bp.get("/plan/study-items")
def study_items():
    require_module("plan")
    from app.study import service as study_service

    return {
        "items": study_service.study_items(
            _db("grades"), request.args.get("from"), request.args.get("to")
        )
    }


@plan_bp.post("/plan/study-items/<path:ref>/complete")
def complete_study_item(ref: str):
    require_module("plan")
    from app.study import service as study_service

    return study_service.complete_item(_db("grades"), ref, _json().get("note"))
