"""Ego Jinpachi HTTP endpoints (design/11 §11.8).

All routes are relative to ``/api/v1`` and gated by the ``ego`` module switch.
The master ``OS_EGO_ENABLED`` switch is checked on the action routes; status
stays readable so the UI can explain why Ego is silent.
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, current_app, request

from app.ego import service
from app.ego.context import build_context
from app.errors import ApiError, ValidationProblem, error_response
from app.modules import require_module

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

ego_bp = Blueprint("ego", __name__)


@ego_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db(name: str = "meta") -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db(name)


def _cfg() -> Any:
    return current_app.config.get("ACADEMIC_API")


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _guard() -> Any:
    require_module("ego")
    cfg = _cfg()
    if cfg is not None and not getattr(cfg, "ego_enabled", True):
        raise ApiError("Ego Jinpachi is disabled", code="ego_disabled", status_code=409)
    return cfg


@ego_bp.get("/ego/status")
def get_status():
    require_module("ego")
    return service.status(_db, _cfg())


@ego_bp.get("/ego/messages")
def get_messages():
    require_module("ego")
    channel = request.args.get("channel", "web")
    if channel not in ("web", "telegram"):
        raise ValidationProblem("channel must be web or telegram")
    external_id = request.args.get("external_id")
    if external_id is None:
        cfg = _cfg()
        external_id = (
            str(getattr(cfg, "telegram_chat_id", "") or "")
            if channel == "telegram"
            else ""
        )
    from app.ego import store

    messages = store.list_messages(
        _db(),
        channel=channel,
        external_id=external_id,
        limit=request.args.get("limit", default=50, type=int),
    )
    return {"channel": channel, "external_id": external_id, "messages": messages}


@ego_bp.post("/ego/chat")
def post_chat():
    cfg = _guard()
    data = _json()
    message = data.get("message")
    if not isinstance(message, str) or not message.strip():
        raise ValidationProblem("message is required")
    channel = data.get("channel", "web")
    if channel not in ("web", "telegram"):
        raise ValidationProblem("channel must be web or telegram")
    external_id = data.get("external_id")
    if not isinstance(external_id, str):
        external_id = (
            str(getattr(cfg, "telegram_chat_id", "") or "")
            if channel == "telegram"
            else ""
        )
    try:
        result = service.chat(
            _db,
            cfg,
            message=message,
            channel=channel,
            external_id=external_id,
        )
    except service.EgoDisabled as exc:
        raise ApiError(str(exc), code="ego_disabled", status_code=409) from None
    except ValueError as exc:
        raise ValidationProblem(str(exc)) from None
    return result


@ego_bp.post("/ego/scan")
def post_scan():
    cfg = _guard()
    result = service.scan(_db, cfg)
    result.pop("context", None)
    return result


@ego_bp.post("/ego/nudge")
def post_nudge():
    cfg = _guard()
    data = _json()
    result = service.nudge(
        _db,
        cfg,
        manual=True,
        force=True,
        now=None,
    )
    result.pop("context", None)
    if data.get("channel"):
        result["channel"] = data["channel"]
    return result


@ego_bp.get("/ego/nudges")
def get_nudges():
    require_module("ego")
    from app.ego import store

    return {
        "nudges": store.recent_nudges(
            _db(), limit=request.args.get("limit", default=20, type=int)
        )
    }


@ego_bp.get("/ego/context")
def get_context():
    require_module("ego")
    return build_context(_db)


@ego_bp.post("/ego/telegram/test")
def telegram_test():
    _guard()
    from app.ego.telegram import TelegramClient, TelegramError

    cfg = _cfg()
    token = str(getattr(cfg, "telegram_bot_token", "") or "")
    chat_id = str(getattr(cfg, "telegram_chat_id", "") or "")
    client = TelegramClient(token=token)
    if not client.configured or not chat_id:
        return {
            "status": "skipped",
            "reason": "Telegram bot token or chat id is not configured",
        }
    try:
        result = client.send_message(chat_id, "Ego Jinpachi is online. Do not waste his time.")
    except TelegramError as exc:
        return {"status": "failed", "error": str(exc)}, 200
    return {"status": "sent", **result}
