"""Study-overview HTTP endpoints (design/03 §3.3.4, design/05 §5.3).

Routes (all relative to the shared ``/api/v1`` prefix):

- ``GET /study`` — per-course progress overview,
- ``POST /study/refresh`` — re-pull gsheet/pdf sources and recompute,
- ``POST /study/courses/<id>/entries`` — add a manual evidence entry,
- ``DELETE /study/entries/<id>`` — remove a manual entry,
- ``PUT /study/courses/<id>/requirements`` — upsert thresholds.
"""

from __future__ import annotations

from flask import Blueprint, current_app, request

from app.errors import ApiError, error_response

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None

from app.study import service

study_bp = Blueprint("study", __name__)


@study_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db("grades")


@study_bp.route("/study", methods=["GET"])
def get_study():
    """Return the per-course study overview computed from live evidence."""
    try:
        return service.build_overview(_db()), 200
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface as structured 500
        current_app.logger.exception("Failed to build study overview")
        raise ApiError(
            f"Failed to build study overview: {exc}",
            code="internal_error",
            status_code=500,
        ) from exc


@study_bp.route("/study/refresh", methods=["POST"])
def refresh_study():
    """Re-pull external point sources; per-course failures never 500."""
    try:
        return service.refresh_courses(_db()), 200
    except ApiError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface as structured 500
        current_app.logger.exception("Failed to refresh study sources")
        raise ApiError(
            f"Failed to refresh study sources: {exc}",
            code="internal_error",
            status_code=500,
        ) from exc


@study_bp.route("/study/courses/<int:course_id>/entries", methods=["POST"])
def create_study_entry(course_id: int):
    """Add one manual assessment/absence/exam/points entry."""
    return service.add_entry(_db(), course_id, request.get_json(silent=True)), 201


@study_bp.route("/study/entries/<int:entry_id>", methods=["DELETE"])
def delete_study_entry(entry_id: int):
    """Delete one manual entry (404 when it does not exist)."""
    service.delete_entry(_db(), entry_id)
    return "", 204


@study_bp.route("/study/courses/<int:course_id>/requirements", methods=["PUT"])
def put_study_requirements(course_id: int):
    """Upsert course requirement thresholds and return the updated rows."""
    return service.update_requirements(
        _db(), course_id, request.get_json(silent=True)
    ), 200
