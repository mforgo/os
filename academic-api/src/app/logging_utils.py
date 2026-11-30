"""Small structured logging helpers."""

from __future__ import annotations

import logging
from typing import Any


def get_logger(name: str = "academic") -> logging.Logger:
    return logging.getLogger(name)


def _request_id() -> str | None:
    try:
        from flask import g, has_request_context

        if has_request_context():
            rid = getattr(g, "request_id", None)
            return str(rid) if rid else None
    except Exception:
        return None
    return None


def log_exception(logger: logging.Logger, event: str, exc: Exception, **fields: Any) -> None:
    payload = {"event": event, "error_type": type(exc).__name__, **fields}
    rid = _request_id()
    if rid and "request_id" not in payload:
        payload["request_id"] = rid
    logger.exception("%s %s", event, payload)
