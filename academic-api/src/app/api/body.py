"""Body HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``body`` module
switch: disabling the module 404s every endpoint while leaving data intact.
Medical records are additionally gated by ``OS_MEDICAL_ENABLED`` (D8): they
stay hidden until encrypted export delivery is implemented.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, request

from app.body import service
from app.errors import ApiError, NotFoundError, error_response
from app.modules import require_module

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

body_bp = Blueprint("body", __name__)


@body_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "life") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _int_arg(name: str, default: int) -> int:
    value = request.args.get(name, type=int)
    return default if value is None else value


def _vocab(namespace: str) -> frozenset[str]:
    """Active vocabulary values, falling back to service defaults on failure."""
    try:
        rows = _db("meta").execute(
            "SELECT value FROM vocabularies WHERE namespace = ? AND active = 1",
            (namespace,),
        ).fetchall()
        return frozenset(str(row["value"]) for row in rows)
    except Exception:  # noqa: BLE001 - vocabulary is a guard, not storage
        return frozenset()


def _require_medical() -> None:
    require_module("body")
    cfg = current_app.config.get("ACADEMIC_API")
    if cfg is None or not getattr(cfg, "medical_enabled", False):
        raise NotFoundError("medical records are disabled (OS_MEDICAL_ENABLED)")


# --- Measurements -----------------------------------------------------------


@body_bp.get("/body/measurements")
def list_measurements():
    require_module("body")
    args = request.args
    return {"measurements": service.measurements(
        _db(), kind=args.get("kind"), from_=args.get("from"),
        to=args.get("to"), limit=_int_arg("limit", 500),
    )}


@body_bp.post("/body/measurements")
def create_measurement():
    require_module("body")
    row = service.create_measurement(
        _db(), _json(), allowed_kinds=_vocab("measurement_kind") or None
    )
    return row, 201


@body_bp.post("/body/measurements/bulk")
def bulk_measurements():
    require_module("body")
    return service.bulk_measurements(
        _db(), _json(), allowed_kinds=_vocab("measurement_kind") or None
    )


@body_bp.delete("/body/measurements/<int:measurement_id>")
def delete_measurement(measurement_id: int):
    require_module("body")
    service.delete_measurement(_db(), measurement_id)
    return "", 204


@body_bp.get("/body/summary")
def get_summary():
    require_module("body")
    args = request.args
    return service.summary(
        _db(), args.get("period") or "week", args.get("date")
    )


# --- Workouts ---------------------------------------------------------------


@body_bp.get("/body/workouts")
def list_workouts():
    require_module("body")
    args = request.args
    return {"workouts": service.workouts(
        _db(), from_=args.get("from"), to=args.get("to"),
        kind=args.get("kind"), limit=_int_arg("limit", 200),
    )}


@body_bp.post("/body/workouts")
def create_workout():
    require_module("body")
    row = service.create_workout(
        _db(), _json(), allowed_kinds=_vocab("workout_kind") or None
    )
    return row, 201


@body_bp.patch("/body/workouts/<int:workout_id>")
def update_workout(workout_id: int):
    require_module("body")
    return service.update_workout(
        _db(), workout_id, _json(), allowed_kinds=_vocab("workout_kind") or None
    )


@body_bp.delete("/body/workouts/<int:workout_id>")
def delete_workout(workout_id: int):
    require_module("body")
    service.delete_workout(_db(), workout_id)
    return "", 204


# --- Nutrition --------------------------------------------------------------


@body_bp.get("/body/nutrition")
def list_nutrition():
    require_module("body")
    args = request.args
    return {"entries": service.nutrition_entries(
        _db(), from_=args.get("from"), to=args.get("to"),
        meal=args.get("meal"), limit=_int_arg("limit", 500),
    )}


@body_bp.post("/body/nutrition")
def create_nutrition():
    require_module("body")
    return service.create_nutrition(_db(), _json()), 201


@body_bp.patch("/body/nutrition/<int:entry_id>")
def update_nutrition(entry_id: int):
    require_module("body")
    return service.update_nutrition(_db(), entry_id, _json())


@body_bp.delete("/body/nutrition/<int:entry_id>")
def delete_nutrition(entry_id: int):
    require_module("body")
    service.delete_nutrition(_db(), entry_id)
    return "", 204


@body_bp.get("/body/foods/search")
def search_foods():
    require_module("body")
    return {"foods": service.foods_search(
        _db(), request.args.get("q") or "", limit=_int_arg("limit", 20)
    )}


# --- Medical (D8: gated) ----------------------------------------------------


@body_bp.get("/body/medical")
def list_medical():
    _require_medical()
    return {"records": service.medical_records(_db())}


@body_bp.post("/body/medical")
def create_medical():
    _require_medical()
    return service.create_medical(_db(), _json()), 201
