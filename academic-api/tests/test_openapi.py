"""Tests for the OpenAPI 3.1.0 specification endpoint.

Design: design/05 §5.3 (API surface under ``/api/v1``), design/05 §5.8
(structured error envelope), design/08-roadmap.md Phase 4 task 1 (OpenAPI).

The anti-drift test (:func:`test_every_live_route_is_documented`) is the point
of this file: the document is generated from the live ``app.url_map``, so a
route that is added without being documented — no hand-written metadata and no
entry in the published document — must make the suite fail.

These tests never touch a database: the document is built from the URL map
and a static metadata table only.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.api.openapi_metadata import ROUTE_DOCS
from app.config import AppConfig

# Flask rule → OpenAPI path template (``<int:card_id>`` → ``{card_id}``).
# Intentionally re-implemented here instead of importing the production
# helper: the anti-drift check must not share its code with the code it
# verifies.
_RULE_PARAM_RE = re.compile(
    r"<(?:(?P<converter>[A-Za-z_][A-Za-z0-9_]*)(?:\([^)]*\))?:)?(?P<name>[A-Za-z_][A-Za-z0-9_]*)>"
)


def _openapi_path(rule: str) -> str:
    return _RULE_PARAM_RE.sub(lambda m: "{" + m.group("name") + "}", rule)


def _live_operations(app: Flask) -> list[tuple[str, str]]:
    """``(openapi_path, method)`` for every live route except ``static``."""
    operations: list[tuple[str, str]] = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        for method in rule.methods or ():
            if method in ("HEAD", "OPTIONS"):
                continue
            operations.append((_openapi_path(str(rule.rule)), method.lower()))
    return operations


def _collect_refs(node: Any) -> list[str]:
    """Every ``$ref`` value found anywhere in the document."""
    refs: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                refs.append(value)
            else:
                refs.extend(_collect_refs(value))
    elif isinstance(node, list):
        for item in node:
            refs.extend(_collect_refs(item))
    return refs


def _resolve(document: Any, pointer: str) -> Any:
    """Resolve a local JSON pointer (``#/components/schemas/Error``)."""
    if not pointer.startswith("#/"):
        raise AssertionError(f"only local references are supported, got {pointer!r}")
    node = document
    for part in pointer[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[part]
    return node


@pytest.fixture()
def spec(client: FlaskClient) -> dict[str, Any]:
    """The OpenAPI document served by ``GET /api/v1/openapi.json``."""
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    return response.get_json()


def test_openapi_endpoint_returns_200_and_valid_json(client: FlaskClient) -> None:
    """The endpoint answers 200 with a JSON body."""
    response = client.get("/api/v1/openapi.json")
    assert response.status_code == 200
    assert response.content_type.startswith("application/json")
    assert isinstance(response.get_json(), dict)


def test_openapi_version_is_3_1_0(spec: dict[str, Any]) -> None:
    """The document declares OpenAPI 3.1.0."""
    assert spec["openapi"] == "3.1.0"


def test_every_live_route_is_documented(app: Flask, spec: dict[str, Any]) -> None:
    """Anti-drift: every live route is published AND hand-written.

    A route added without a metadata entry (or without appearing in the
    published document) fails here.
    """
    paths: dict[str, Any] = spec["paths"]
    for openapi_path, method in _live_operations(app):
        assert openapi_path in paths, f"{method.upper()} {openapi_path} is missing from the spec"
        assert method in paths[openapi_path], (
            f"{method.upper()} {openapi_path} is missing from the spec"
        )

    for rule in app.url_map.iter_rules():
        if rule.endpoint == "static":
            continue
        rule_path = str(rule.rule)
        for method in rule.methods or ():
            if method in ("HEAD", "OPTIONS"):
                continue
            assert (rule_path, method) in ROUTE_DOCS, (
                f"{method} {rule_path} has no entry in the OpenAPI metadata table"
            )


def test_all_paths_are_versioned(spec: dict[str, Any]) -> None:
    """Every documented path lives under the ``/api/v1`` base path."""
    for path in spec["paths"]:
        assert path.startswith("/api/v1"), f"{path} is not versioned"


def test_all_refs_resolve(spec: dict[str, Any]) -> None:
    """Every ``$ref`` in the document points at an existing component."""
    refs = _collect_refs(spec)
    assert refs, "the document must reference component schemas"
    for ref in refs:
        assert ref.startswith("#/components/"), f"{ref} must live under components"
        _resolve(spec, ref)


def test_health_and_login_are_public(spec: dict[str, Any]) -> None:
    """The liveness probe and the login endpoint carry no security requirement."""
    for path in ("/api/v1/admin/health", "/api/v1/auth/login"):
        operation = spec["paths"][path]["get" if path.endswith("health") else "post"]
        assert not operation.get("security"), f"{path} must not require authentication"


def test_protected_routes_require_the_session_cookie(spec: dict[str, Any]) -> None:
    """Protected routes reference the session-cookie security scheme."""
    schemes = spec["components"]["securitySchemes"]
    assert schemes["sessionCookie"]["type"] == "apiKey"
    assert schemes["sessionCookie"]["in"] == "cookie"
    assert schemes["sessionCookie"]["name"] == "session"

    operation = spec["paths"]["/api/v1/decks"]["get"]
    assert operation["security"] == [{"sessionCookie": []}]


def test_document_structure_is_valid(spec: dict[str, Any]) -> None:
    """The document has the required top-level fields and usable operations."""
    for field in ("openapi", "info", "paths"):
        assert field in spec, f"missing top-level field {field!r}"
    assert spec["info"]["title"]
    assert spec["info"]["version"]
    assert spec["servers"] == [{"url": "/"}]

    methods = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
    for path, path_item in spec["paths"].items():
        assert path_item, f"{path} has no operations"
        for method, operation in path_item.items():
            assert method in methods, f"{method} is not an HTTP method ({path})"
            assert operation.get("summary"), f"{method.upper()} {path} has no summary"
            assert operation.get("description"), f"{method.upper()} {path} has no description"
            assert operation.get("tags"), f"{method.upper()} {path} has no tags"
            assert operation.get("responses"), f"{method.upper()} {path} has no responses"


def test_path_parameters_are_typed(spec: dict[str, Any]) -> None:
    """Path parameters are derived from the rule converters."""
    operation = spec["paths"]["/api/v1/cards/{card_id}"]["get"]
    params = [p for p in operation["parameters"] if p["in"] == "path"]
    assert len(params) == 1
    assert params[0]["name"] == "card_id"
    assert params[0]["required"] is True
    assert params[0]["schema"]["type"] == "integer"


def test_error_envelope_is_documented(spec: dict[str, Any]) -> None:
    """The structured error envelope is part of the component schemas."""
    error = spec["components"]["schemas"]["Error"]
    assert error["properties"]["error"]["properties"]["code"]["type"] == "string"
    assert error["properties"]["error"]["properties"]["message"]["type"] == "string"


def test_spec_is_served_without_any_database(tmp_path: Any) -> None:
    """The document is built from the URL map — the database is not involved.

    Guards against a future change that starts reading rows while building
    the spec (and against a broken DB turning the docs endpoint red).
    """
    from app import create_app

    app = create_app(AppConfig.test_config(tmp_path))
    app.config["TESTING"] = True
    response = app.test_client().get("/api/v1/openapi.json")
    assert response.status_code == 200
    assert response.get_json()["openapi"] == "3.1.0"
