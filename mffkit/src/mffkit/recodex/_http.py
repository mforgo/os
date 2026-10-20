"""Thin HTTP layer: token injection, error mapping, 429 backoff.

Kept separate from :mod:`mffkit.recodex.client` so the retry policy is
unit-testable without a full client.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from .errors import (
    ReCodexApiError,
    ReCodexAuthError,
    ReCodexNotFoundError,
    ReCodexRateLimitError,
)

__all__ = ["auth_headers", "parse_retry_after", "request_with_backoff"]

_SLEEP = time.sleep

#: Status codes that mean "rate limited" per RFC 9110 / common practice.
_RETRYABLE_STATUSES = frozenset({429})


def auth_headers(access_token: str) -> dict[str, str]:
    """Headers used for every authenticated ReCodEx request."""
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "User-Agent": "mffkit-recodex/0.1",
    }


def parse_retry_after(value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse a ``Retry-After`` header: delay-seconds or HTTP-date.

    Returns seconds (>= 0), or ``None`` when the header is absent/invalid.
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    return max(0.0, (when - current).total_seconds())


def _raise_for_status(response: httpx.Response) -> None:
    """Map an error response to the matching :mod:`mffkit.recodex.errors` type."""
    status = response.status_code
    if status < 400:
        return
    try:
        body: object | None = response.json()
    except ValueError:
        body = response.text or None
    detail = f"HTTP {status} for {response.request.method} {response.request.url}"
    if status in (401, 403):
        raise ReCodexAuthError(detail, status_code=status, body=body)
    if status == 404:
        raise ReCodexNotFoundError(detail, status_code=status, body=body)
    if status == 429:
        raise ReCodexRateLimitError(
            detail,
            status_code=status,
            body=body,
            retry_after=parse_retry_after(response.headers.get("Retry-After")),
        )
    raise ReCodexApiError(detail, status_code=status, body=body)


def request_with_backoff(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_retries: int,
    backoff_base: float,
    sleep: Callable[[float], None] = _SLEEP,
    **kwargs: Any,
) -> httpx.Response:
    """Perform a request, retrying 429 responses with backoff.

    The delay honours ``Retry-After`` when the server sends one, otherwise
    falls back to ``backoff_base * 2**attempt``.  After ``max_retries``
    retries the last 429 raises :class:`ReCodexRateLimitError`.  All other
    error statuses are raised immediately via :func:`_raise_for_status`.
    """
    attempt = 0
    while True:
        response = client.request(method, url, **kwargs)
        if response.status_code not in _RETRYABLE_STATUSES:
            _raise_for_status(response)
            return response
        server_delay = parse_retry_after(response.headers.get("Retry-After"))
        if attempt >= max_retries:
            raise ReCodexRateLimitError(
                f"Rate limited on {method} {url} after {attempt} retries",
                body=_safe_body(response),
                retry_after=server_delay,
            )
        delay = server_delay if server_delay is not None else backoff_base * (2**attempt)
        if delay > 0:
            sleep(delay)
        attempt += 1


def _safe_body(response: httpx.Response) -> object | None:
    try:
        return response.json()
    except ValueError:
        return response.text or None
