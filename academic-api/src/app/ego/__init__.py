"""Ego Jinpachi — whole-life mentor and accountability agent (design/11).

Public surface used by the HTTP blueprint and the jobs:

- :mod:`app.ego.context` — read-only snapshot of the user's OS state
- :mod:`app.ego.persona` — voice, boundaries and deterministic fallbacks
- :mod:`app.ego.gemini` — Gemini REST client
- :mod:`app.ego.telegram` — Telegram Bot API client
- :mod:`app.ego.store` — meta.db conversation/nudge/cursor persistence
- :mod:`app.ego.service` — orchestration (chat, scan, nudge, poll, status)
"""

from __future__ import annotations

from .context import build_context, render_context
from .gemini import GeminiClient, GeminiError
from .service import (
    EgoDisabled,
    chat,
    config_from_ctx,
    nudge,
    scan,
    status,
    telegram_poll,
)
from .telegram import TelegramClient, TelegramError

__all__ = [
    "EgoDisabled",
    "GeminiClient",
    "GeminiError",
    "TelegramClient",
    "TelegramError",
    "build_context",
    "chat",
    "config_from_ctx",
    "nudge",
    "render_context",
    "scan",
    "status",
    "telegram_poll",
]
