"""Life HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``life`` module
switch: disabling the module 404s every endpoint while leaving data intact.
Alerts (birthdays, document expiries, maintenance due) are derived from a
14-day window at read time.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.errors import ApiError, ValidationProblem, error_response
from app.life import service
from app.modules import require_module

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

life_bp = Blueprint("life", __name__)


@life_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "life") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _int_arg(name: str, default: int, *, minimum: int = 1, maximum: int = 1000) -> int:
    value = request.args.get(name, type=int)
    if value is None:
        return default
    if value < minimum or value > maximum:
        raise ValidationProblem(f"{name} must be between {minimum} and {maximum}")
    return value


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


# --- Contacts ---------------------------------------------------------------


@life_bp.get("/life/contacts")
def list_contacts():
    require_module("life")
    args = request.args
    return {"contacts": service.contacts(
        _db(), relation=args.get("relation"), q=args.get("q"),
        limit=_int_arg("limit", 200),
    )}


@life_bp.post("/life/contacts")
def create_contact():
    require_module("life")
    return service.create_contact(_db(), _json()), 201


@life_bp.patch("/life/contacts/<int:contact_id>")
def update_contact(contact_id: int):
    require_module("life")
    return service.update_contact(_db(), contact_id, _json())


@life_bp.delete("/life/contacts/<int:contact_id>")
def delete_contact(contact_id: int):
    require_module("life")
    service.delete_contact(_db(), contact_id)
    return "", 204


@life_bp.get("/life/contacts/<int:contact_id>/interactions")
def list_interactions(contact_id: int):
    require_module("life")
    return {"interactions": service.contact_interactions(
        _db(), contact_id, limit=_int_arg("limit", 200)
    )}


@life_bp.post("/life/contacts/<int:contact_id>/interactions")
def create_interaction(contact_id: int):
    require_module("life")
    return service.create_interaction(_db(), contact_id, _json()), 201


@life_bp.get("/life/birthdays")
def list_birthdays():
    require_module("life")
    return {"birthdays": service.birthdays(_db(), days=_int_arg("days", 14, maximum=366))}


# --- Documents --------------------------------------------------------------


@life_bp.get("/life/documents")
def list_documents():
    require_module("life")
    return {"documents": service.documents(
        _db(), kind=request.args.get("kind"), limit=_int_arg("limit", 200)
    )}


@life_bp.get("/life/documents/expiring")
def list_expiring_documents():
    require_module("life")
    return {"documents": service.expiring_documents(
        _db(), days=_int_arg("days", 14, maximum=366)
    )}


@life_bp.post("/life/documents")
def create_document():
    require_module("life")
    return service.create_document(
        _db(), _json(), allowed_kinds=_vocab("document_kind") or None
    ), 201


@life_bp.patch("/life/documents/<int:document_id>")
def update_document(document_id: int):
    require_module("life")
    return service.update_document(
        _db(), document_id, _json(), allowed_kinds=_vocab("document_kind") or None
    )


@life_bp.delete("/life/documents/<int:document_id>")
def delete_document(document_id: int):
    require_module("life")
    service.delete_document(_db(), document_id)
    return "", 204


# --- Inventory --------------------------------------------------------------


@life_bp.get("/life/inventory")
def list_inventory():
    require_module("life")
    args = request.args
    return {"items": service.inventory(
        _db(), category=args.get("category"), q=args.get("q"),
        limit=_int_arg("limit", 200),
    )}


@life_bp.post("/life/inventory")
def create_inventory():
    require_module("life")
    return service.create_inventory(_db(), _json()), 201


@life_bp.patch("/life/inventory/<int:item_id>")
def update_inventory(item_id: int):
    require_module("life")
    return service.update_inventory(_db(), item_id, _json())


@life_bp.delete("/life/inventory/<int:item_id>")
def delete_inventory(item_id: int):
    require_module("life")
    service.delete_inventory(_db(), item_id)
    return "", 204


# --- Maintenance ------------------------------------------------------------


@life_bp.get("/life/maintenance")
def list_maintenance():
    require_module("life")
    args = request.args
    return {"rules": service.maintenance(
        _db(), target_type=args.get("target_type"), status=args.get("status"),
        limit=_int_arg("limit", 200),
    )}


@life_bp.get("/life/maintenance/due")
def list_maintenance_due():
    require_module("life")
    return {"rules": service.maintenance_due(
        _db(), days=_int_arg("days", 14, maximum=366)
    )}


@life_bp.post("/life/maintenance")
def create_maintenance():
    require_module("life")
    return service.create_maintenance(_db(), _json()), 201


@life_bp.patch("/life/maintenance/<int:rule_id>")
def update_maintenance(rule_id: int):
    require_module("life")
    return service.update_maintenance(_db(), rule_id, _json())


@life_bp.delete("/life/maintenance/<int:rule_id>")
def delete_maintenance(rule_id: int):
    require_module("life")
    service.delete_maintenance(_db(), rule_id)
    return "", 204
