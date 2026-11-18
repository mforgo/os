"""OpenAPI 3.1.0 specification endpoint.

Design: design/05 §5.3 (base path ``/api/v1``, JSON, cursor pagination),
design/05 §5.8 (structured error envelope), design/08-roadmap.md Phase 4 task 1
("Flask app: resources per 05; OpenAPI").

This module:
- Exposes a Flask ``Blueprint`` named ``openapi`` with NO ``url_prefix`` (it
  nests under ``/api/v1`` via ``app.api``).
- Serves ``GET /openapi.json`` as ``application/json``.
- Builds the document from the LIVE ``current_app.url_map`` at request time so
  it can never drift from the real routes: for each rule the ``static``
  endpoint and every rule outside ``/api/v1`` are skipped, and the remaining
  rules are published under their FULL path (including the ``/api/v1``
  prefix) so the document can be used directly by a client.
- Path parameters are extracted from the rule's converters — ``<int:card_id>``
  becomes a ``path`` parameter with ``type: integer``, ``required: true`` —
  and rendered as an OpenAPI template (``/api/v1/cards/{card_id}``).
- Every operation is enriched with hand-written metadata from
  ``app.api.openapi_metadata`` (summary, description, tags, request/response
  schemas). A route missing metadata falls back to a generated default rather
  than crashing or being omitted.
- Includes ``openapi: "3.1.0"``, ``info`` (title, version from
  ``app.config["VERSION"]``), ``servers`` (``[{"url": "/"}]``), ``tags``,
  ``components.schemas`` (real DTO schemas for the main resources plus the
  standard error envelope), a session-cookie security scheme, and a
  ``security`` requirement on protected routes. The public set is derived
  from the real auth guard (``app.auth``), so ``/admin/health`` and
  ``/auth/login`` carry no security requirement.

Only the standard library is used (``json`` via Flask's ``jsonify``, plus
``re``/``typing``). No third-party OpenAPI dependencies.
"""

from __future__ import annotations

import importlib
import re
from typing import TYPE_CHECKING, Any

from flask import Blueprint, Response, current_app, jsonify

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.api.openapi_metadata import RouteDoc

__all__ = ["bp", "build_spec"]

bp = Blueprint("openapi", __name__)

#: Imported DYNAMICALLY: ``app.api.__init__`` imports this module, so a static
#: sibling import would close the cycle ``app.api`` -> ``app.api.openapi`` ->
#: ``app.api.openapi_metadata`` -> ``app.api``. Same pattern as ``app.db`` in
#: ``app/api/health.py``.
_metadata = importlib.import_module("app.api.openapi_metadata")

#: Route documentation keyed by ``(flask_rule, HTTP_METHOD)``.
ROUTE_DOCS: dict[tuple[str, str], Any] = _metadata.ROUTE_DOCS
#: Reusable JSON Schemas published under ``components.schemas``.
COMPONENT_SCHEMAS: dict[str, Any] = _metadata.COMPONENT_SCHEMAS
#: Tag descriptions published at the document root.
TAGS: list[dict[str, Any]] = _metadata.TAGS


# ---------------------------------------------------------------------------
# Security
# ---------------------------------------------------------------------------

_SECURITY_SCHEME: dict[str, Any] = {
    "type": "apiKey",
    "in": "cookie",
    "name": "session",
    "description": (
        "Flask-signed session cookie issued by POST /api/v1/auth/login. "
        "Secure, HttpOnly, SameSite=Lax (design/05 §5.2)."
    ),
}

#: Fallback exempt set — mirrors ``app.auth.EXEMPT_PATHS`` for the case where
#: the auth module cannot be imported.
_FALLBACK_EXEMPT_PATHS: frozenset[str] = frozenset(
    {
        "/api/v1/admin/health",
        "/api/v1/admin/health/ready",
        "/api/v1/admin/config",
    }
)
_FALLBACK_AUTH_PREFIX = "/api/v1/auth"


# ---------------------------------------------------------------------------
# Rule parsing
# ---------------------------------------------------------------------------

#: ``<converter(args):name>`` / ``<name>`` — the converter type drives the
#: JSON Schema of the path parameter.
_RULE_PARAM_RE = re.compile(
    r"<(?:(?P<converter>[A-Za-z_][A-Za-z0-9_]*)(?:\([^)]*\))?:)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)>"
)

_CONVERTER_SCHEMAS: dict[str, dict[str, Any]] = {
    "int": {"type": "integer"},
    "float": {"type": "number"},
    "string": {"type": "string"},
    "path": {"type": "string"},
    "uuid": {"type": "string", "format": "uuid"},
}


def _converter_schema(converter: str | None) -> dict[str, Any]:
    """JSON Schema fragment for a Flask URL converter type."""
    if converter is None:
        return {"type": "string"}
    return dict(_CONVERTER_SCHEMAS.get(converter, {"type": "string"}))


def _path_parameters(rule_path: str) -> list[dict[str, Any]]:
    """Path parameters of a Flask rule, typed from its converters."""
    params: list[dict[str, Any]] = []
    for match in _RULE_PARAM_RE.finditer(rule_path):
        name = match.group("name")
        params.append(
            {
                "name": name,
                "in": "path",
                "required": True,
                "description": f"Path parameter `{name}`.",
                "schema": _converter_schema(match.group("converter")),
            }
        )
    return params


def _openapi_path(rule_path: str) -> str:
    """Render a Flask rule as an OpenAPI path template.

    ``/api/v1/cards/<int:card_id>`` → ``/api/v1/cards/{card_id}``.
    """
    return _RULE_PARAM_RE.sub(lambda m: "{" + m.group("name") + "}", rule_path)


# ---------------------------------------------------------------------------
# Auth posture
# ---------------------------------------------------------------------------


def _exempt_paths() -> tuple[frozenset[str], str]:
    """The auth guard's exempt paths and its auth prefix.

    Read from ``app.auth`` so the document mirrors the REAL gate instead of
    a hand-maintained copy; the fallback keeps the endpoint working when the
    auth module is absent.
    """
    try:
        from app.auth import AUTH_PATH_PREFIX, EXEMPT_PATHS  # noqa: PLC0415
    except ImportError:  # pragma: no cover - defensive
        return _FALLBACK_EXEMPT_PATHS, _FALLBACK_AUTH_PREFIX
    return frozenset(EXEMPT_PATHS), AUTH_PATH_PREFIX


def _is_public(rule_path: str) -> bool:
    """True when the auth guard lets this path through unauthenticated."""
    exempt, prefix = _exempt_paths()
    if rule_path in exempt:
        return True
    return rule_path == prefix or rule_path.startswith(prefix + "/")


# ---------------------------------------------------------------------------
# Operation assembly
# ---------------------------------------------------------------------------


def _default_doc(rule_path: str, method: str) -> RouteDoc:
    """Fallback documentation for a route missing from the metadata table.

    The document must never crash or drop a live route — the anti-drift test
    in ``tests/test_openapi.py`` is what keeps the hand-written table
    complete.
    """
    segments = [part for part in rule_path.split("/") if part and part not in ("api", "v1")]
    tag = segments[0] if segments else "default"
    return _metadata.RouteDoc(
        summary=f"{method} {rule_path}",
        description=(
            f"Auto-generated documentation for {method} {rule_path}: this route has no "
            "hand-written entry in the OpenAPI metadata table yet."
        ),
        tags=(tag,),
        responses={
            "200": {"description": "Successful response."},
            "default": {
                "description": "Error response.",
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/Error"}
                    }
                },
            },
        },
    )


def _build_operation(rule_path: str, method: str) -> dict[str, Any]:
    """Build one OpenAPI operation object for a ``(rule, method)`` pair."""
    doc = ROUTE_DOCS.get((rule_path, method))
    if doc is None:
        doc = _default_doc(rule_path, method)

    operation: dict[str, Any] = {
        "tags": list(doc.tags),
        "summary": doc.summary,
        "description": doc.description,
        "responses": doc.responses,
    }

    parameters = _path_parameters(rule_path) + list(doc.parameters)
    if parameters:
        operation["parameters"] = parameters

    if doc.request_body is not None:
        operation["requestBody"] = doc.request_body

    # Protected by default: the session cookie is required unless the auth
    # guard exempts the path (health probes, auth endpoints).
    if not _is_public(rule_path):
        operation["security"] = [{"sessionCookie": []}]

    return operation


def build_spec() -> dict[str, Any]:
    """Assemble the OpenAPI 3.1.0 document from the live ``url_map``."""
    app = current_app
    version = app.config.get("VERSION", "0.1.0")

    paths: dict[str, dict[str, Any]] = {}
    for rule in app.url_map.iter_rules():
        rule_path = str(rule.rule)
        # Skip the static file endpoint — it is not part of the API surface.
        if rule.endpoint == "static":
            continue
        # Only the versioned API surface is documented.
        if not rule_path.startswith("/api/v1"):
            continue
        # Werkzeug adds HEAD (for GET) and OPTIONS automatically — only the
        # explicitly declared methods belong in the document.
        methods = sorted(m for m in (rule.methods or ()) if m not in ("HEAD", "OPTIONS"))
        if not methods:
            continue

        path_item = paths.setdefault(_openapi_path(rule_path), {})
        for method in methods:
            path_item[method.lower()] = _build_operation(rule_path, method)

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "academic-api",
            "description": (
                "Flask REST API of the Unified Academic OS. Every route lives under "
                "`/api/v1`; errors use the structured envelope "
                "`{\"error\": {\"code\": ..., \"message\": ...}}` (design/05 §5.3, §5.8). "
                "When `OS_REAUTH_MINUTES` is enabled in gate mode, `/api/v1/money/*` and "
                "`/api/v1/body/medical*` additionally return `401 reauth_required` if the "
                "session login is older than that many minutes (design/10 §10.21)."
            ),
            "version": str(version),
        },
        "servers": [{"url": "/"}],
        "tags": TAGS,
        "paths": dict(sorted(paths.items())),
        "components": {
            "securitySchemes": {"sessionCookie": _SECURITY_SCHEME},
            "schemas": COMPONENT_SCHEMAS,
        },
    }


@bp.get("/openapi.json")
def openapi_json() -> Response:
    """Serve the OpenAPI 3.1.0 document as ``application/json``."""
    return jsonify(build_spec())
