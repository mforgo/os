"""Domain exception family for academic-api.

All blueprints raise these instead of calling abort(); the skeleton's error
handler (or blueprint-level handler) renders them. Match the structured JSON
shape exactly: {"error": {"code", "message"}}.
"""

from __future__ import annotations

from typing import Any


class ApiError(Exception):
    """Base API error with status_code and code."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str = "", code: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code


class NotFoundError(ApiError):
    status_code = 404
    code = "not_found"


class ValidationProblem(ApiError):
    status_code = 400
    code = "validation_error"


class ConflictError(ApiError):
    status_code = 409
    code = "conflict"


class UnavailableError(ApiError):
    status_code = 503
    code = "unavailable"


def error_response(exc: ApiError) -> tuple[dict[str, Any], int]:
    """Return the structured JSON body {"error": {"code", "message"}}."""
    body: dict[str, Any] = {"error": {"code": exc.code, "message": exc.message}}
    try:
        from flask import g, has_request_context

        if has_request_context():
            rid = getattr(g, "request_id", None)
            if rid:
                body["error"]["request_id"] = str(rid)
    except Exception:
        pass
    return body, exc.status_code
