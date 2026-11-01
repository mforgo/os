"""Configuration for the ReCodEx client.

The access token is **never** hardcoded here.  It is supplied either
explicitly by the caller or through the ``RECODEX_ACCESS_TOKEN``
environment variable (recommended for deployments).

Environment variables:

``RECODEX_ACCESS_TOKEN``
    UI-generated ReCodEx access token (JWT) — required unless a token is
    passed to :meth:`ReCodexConfig.from_env` / the client directly.
``RECODEX_BASE_URL``
    Optional override of the API base URL.
``RECODEX_TIMEOUT``
    Optional request timeout in seconds (float).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from .errors import ReCodexConfigError

__all__ = ["DEFAULT_BASE_URL", "TOKEN_ENV_VAR", "ReCodexConfig"]

TOKEN_ENV_VAR = "RECODEX_ACCESS_TOKEN"
BASE_URL_ENV_VAR = "RECODEX_BASE_URL"
TIMEOUT_ENV_VAR = "RECODEX_TIMEOUT"

#: Official MFF UK ReCodEx REST API root (see https://recodex.github.io/api).
DEFAULT_BASE_URL = "https://recodex.mff.cuni.cz/api"


@dataclass(frozen=True, slots=True)
class ReCodexConfig:
    """Immutable client configuration.

    Attributes:
        access_token: UI-generated ReCodEx JWT.  Never commit this value.
        base_url: API root; all endpoints are resolved relative to it.
        timeout: Per-request timeout in seconds.
        min_interval: Minimum wall-clock seconds between two consecutive
            requests (client-side backpressure; the design mandates low
            frequency, polling at most every 15–60 minutes).
        max_retries: How many times a request is retried after a 429.
        backoff_base: Initial sleep (seconds) for 429 backoff when the
            server does not send a ``Retry-After`` header; doubles per
            attempt.
    """

    access_token: str
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 30.0
    min_interval: float = 1.0
    max_retries: int = 3
    backoff_base: float = 2.0

    def __post_init__(self) -> None:
        if not self.access_token or not self.access_token.strip():
            raise ReCodexConfigError(
                "ReCodEx access token is empty. Provide it via the "
                f"{TOKEN_ENV_VAR} environment variable or pass "
                "access_token explicitly."
            )
        if not self.base_url:
            raise ReCodexConfigError("ReCodEx base_url must not be empty.")
        if self.max_retries < 0:
            raise ReCodexConfigError("max_retries must be >= 0.")
        if self.min_interval < 0:
            raise ReCodexConfigError("min_interval must be >= 0.")

    @classmethod
    def from_env(
        cls,
        *,
        access_token: str | None = None,
        base_url: str | None = None,
        **overrides: object,
    ) -> ReCodexConfig:
        """Build a config from environment variables.

        Explicit keyword arguments win over the environment.  The token
        falls back to ``RECODEX_ACCESS_TOKEN`` and is never defaulted to
        a literal value.
        """
        token = access_token if access_token is not None else os.environ.get(TOKEN_ENV_VAR, "")
        resolved_base = (
            base_url
            if base_url is not None
            else os.environ.get(BASE_URL_ENV_VAR) or DEFAULT_BASE_URL
        )
        timeout_raw = os.environ.get(TIMEOUT_ENV_VAR)
        timeout: float | None = None
        if timeout_raw is not None:
            try:
                timeout = float(timeout_raw)
            except ValueError as exc:
                raise ReCodexConfigError(
                    f"{TIMEOUT_ENV_VAR} must be a number, got {timeout_raw!r}"
                ) from exc
        kwargs: dict[str, object] = {}
        if timeout is not None:
            kwargs["timeout"] = timeout
        kwargs.update(overrides)
        return cls(access_token=token, base_url=resolved_base, **kwargs)  # type: ignore[arg-type]
