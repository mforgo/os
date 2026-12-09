"""Telegram Bot API client for Ego Jinpachi (design/11 §11.11).

Only two operations are needed: send a message and long-poll for updates. Both
are plain HTTPS + stdlib ``urllib``. The bot token is part of the URL, so error
messages deliberately describe the HTTP status/description and never echo the
URL.

The client is injectable at the transport level for unit tests, and the service
accepts a whole fake client object, so no test needs network access.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

__all__ = ["TelegramClient", "TelegramError", "chunk_message"]

_API = "https://api.telegram.org/bot{token}/{method}"
_MAX_TEXT = 4000  # Telegram hard limit is 4096; leave headroom for entities.

FormTransport = Callable[[str, dict[str, str], float], dict[str, Any]]
GetTransport = Callable[[str, dict[str, str], float], dict[str, Any]]


class TelegramError(Exception):
    """Telegram request failure with an optional HTTP status."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _decode_response(body: str) -> dict[str, Any]:
    try:
        decoded = json.loads(body)
    except ValueError:
        raise TelegramError("Telegram returned invalid JSON") from None
    if not isinstance(decoded, dict):
        raise TelegramError("Telegram returned a non-object response")
    return decoded


def _http_post_form(url: str, fields: dict[str, str], timeout: float) -> dict[str, Any]:
    data = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(body).get("description", "")
        except ValueError:
            detail = body[:300]
        raise TelegramError(
            f"Telegram HTTP {exc.code}: {detail or exc.reason}", status=exc.code
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TelegramError(f"Telegram request failed: {exc}") from None
    decoded = _decode_response(body)
    if not decoded.get("ok"):
        raise TelegramError(f"Telegram rejected the request: {decoded.get('description', '')}")
    return decoded


def _http_get_json(url: str, params: dict[str, str], timeout: float) -> dict[str, Any]:
    query = urllib.parse.urlencode(params)
    request = urllib.request.Request(f"{url}?{query}" if query else url, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(body).get("description", "")
        except ValueError:
            detail = body[:300]
        raise TelegramError(
            f"Telegram HTTP {exc.code}: {detail or exc.reason}", status=exc.code
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TelegramError(f"Telegram request failed: {exc}") from None
    decoded = _decode_response(body)
    if not decoded.get("ok"):
        raise TelegramError(f"Telegram rejected the request: {decoded.get('description', '')}")
    return decoded


def chunk_message(text: str, limit: int = _MAX_TEXT) -> list[str]:
    """Split ``text`` into Telegram-sized chunks on paragraph boundaries."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n\n", 0, limit)
        if split_at < limit // 2:
            split_at = remaining.rfind("\n", 0, limit)
        if split_at < limit // 2:
            split_at = remaining.rfind(" ", 0, limit)
        if split_at < limit // 2:
            split_at = limit
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return [chunk for chunk in chunks if chunk]


@dataclass
class TelegramClient:
    """One configured bot. An empty token means ``configured == False``."""

    token: str
    timeout: float = 15.0
    sent_timeout: float = 20.0
    post: FormTransport = _http_post_form
    get: GetTransport = _http_get_json

    @property
    def configured(self) -> bool:
        return bool(self.token.strip())

    def _url(self, method: str) -> str:
        return _API.format(token=self.token.strip(), method=method)

    def send_message(self, chat_id: str, text: str, *, limit: int = _MAX_TEXT) -> dict[str, Any]:
        """Send ``text`` (chunked if needed); return chunk/message-id counters."""
        if not self.configured:
            raise TelegramError("Telegram bot token is not configured")
        if not str(chat_id).strip():
            raise TelegramError("Telegram chat id is not configured")
        chunks = chunk_message(text, limit=limit)
        if not chunks:
            raise TelegramError("refusing to send an empty message")
        message_ids: list[int] = []
        for chunk in chunks:
            decoded = self.post(
                self._url("sendMessage"),
                {
                    "chat_id": str(chat_id).strip(),
                    "text": chunk,
                    "disable_web_page_preview": "true",
                },
                self.sent_timeout,
            )
            message = decoded.get("result") or {}
            if isinstance(message, dict) and message.get("message_id") is not None:
                message_ids.append(int(message["message_id"]))
        return {"ok": True, "chunks": len(chunks), "message_ids": message_ids}

    def get_updates(
        self, *, offset: int | None = None, timeout: int = 0, limit: int = 50
    ) -> dict[str, Any]:
        """Fetch pending updates; return ``{"updates": [...], "next_offset": n}``."""
        if not self.configured:
            raise TelegramError("Telegram bot token is not configured")
        params: dict[str, str] = {
            "timeout": str(max(int(timeout), 0)),
            "limit": str(min(max(int(limit), 1), 100)),
            "allowed_updates": json.dumps(["message"]),
        }
        if offset is not None:
            params["offset"] = str(int(offset))
        decoded = self.get(self._url("getUpdates"), params, self.timeout)
        updates = decoded.get("result") or []
        if not isinstance(updates, list):
            updates = []
        next_offset: int | None = offset
        for update in updates:
            if isinstance(update, dict) and isinstance(update.get("update_id"), int):
                next_offset = max(next_offset or 0, int(update["update_id"]) + 1)
        return {"updates": updates, "next_offset": next_offset}
