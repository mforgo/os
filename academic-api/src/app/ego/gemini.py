"""Gemini API client for Ego Jinpachi (design/11 §11.10).

A deliberately small, dependency-free HTTPS client: the repo already talks to
Flask/SQLite directly, and the Gemini REST surface only needs ``urllib``. The
client is injectable (``request=...``) so tests never leave the machine.

Security: the API key is placed in the query string only (Google's documented
REST form) and is never logged by this module. Errors carry the HTTP status and
a truncated response body, not the URL.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

__all__ = ["GeminiClient", "GeminiError"]

_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

#: ``(url, payload, timeout) -> decoded JSON``. Injected by tests.
Transport = Callable[[str, dict[str, Any], float], dict[str, Any]]


class GeminiError(Exception):
    """Gemini request/parse failure. ``status`` is the HTTP status if known."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _http_post_json(url: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise GeminiError(
            f"Gemini HTTP {exc.code}: {detail or exc.reason}", status=exc.code
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GeminiError(f"Gemini request failed: {exc}") from None
    try:
        decoded = json.loads(body)
    except ValueError:
        raise GeminiError("Gemini returned invalid JSON") from None
    if not isinstance(decoded, dict):
        raise GeminiError("Gemini returned a non-object response")
    return decoded


@dataclass
class GeminiClient:
    """One configured Gemini model. An empty key means ``configured == False``."""

    api_key: str
    model: str = "gemini-2.5-flash"
    timeout: float = 20.0
    request: Transport = _http_post_json

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip())

    def generate(
        self,
        *,
        system: str,
        contents: list[dict[str, str]],
        temperature: float = 0.7,
        max_output_tokens: int = 512,
    ) -> str:
        """Return the concatenated text of the first candidate.

        ``contents`` is ``[{"role": "user" | "model", "text": ...}]``. Gemini's
        own role names are used for the assistant so stored history maps
        directly. An empty candidate is an error: the caller then runs the
        deterministic fallback instead of silently sending nothing.
        """
        if not self.configured:
            raise GeminiError("Gemini API key is not configured")
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {
                    "role": "model" if item.get("role") == "assistant" else item.get("role", "user"),
                    "parts": [{"text": str(item.get("text", ""))}],
                }
                for item in contents
                if str(item.get("text", "")).strip()
            ],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_output_tokens,
            },
        }
        url = (
            _ENDPOINT.format(model=self.model.strip() or "gemini-2.5-flash")
            + "?key="
            + urllib.parse.quote(self.api_key, safe="")
        )
        decoded = self.request(url, payload, self.timeout)

        blocked = (decoded.get("promptFeedback") or {}).get("blockReason")
        if blocked:
            raise GeminiError(f"Gemini blocked the prompt: {blocked}")
        candidates = decoded.get("candidates") or []
        if not candidates:
            raise GeminiError("Gemini returned no candidates")
        parts = ((candidates[0].get("content") or {}).get("parts") or [])
        text = "".join(
            str(part.get("text", ""))
            for part in parts
            if isinstance(part, dict) and part.get("text")
        ).strip()
        if not text:
            raise GeminiError("Gemini returned an empty candidate")
        return text
