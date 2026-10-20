"""Exception hierarchy for the ReCodEx client."""

from __future__ import annotations

__all__ = [
    "ReCodexApiError",
    "ReCodexAuthError",
    "ReCodexConfigError",
    "ReCodexError",
    "ReCodexNotFoundError",
    "ReCodexRateLimitError",
]


class ReCodexError(Exception):
    """Base class for all ReCodEx client errors."""


class ReCodexConfigError(ReCodexError):
    """Raised when the client is misconfigured (e.g. missing token)."""


class ReCodexApiError(ReCodexError):
    """Raised for any non-success HTTP response that is not handled specially."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        body: object | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class ReCodexAuthError(ReCodexApiError):
    """Raised on 401/403 — the token is missing, expired or insufficient."""


class ReCodexNotFoundError(ReCodexApiError):
    """Raised on 404 — the requested resource does not exist."""


class ReCodexRateLimitError(ReCodexApiError):
    """Raised when the server keeps answering 429 after all retries.

    ``retry_after`` carries the last server-provided delay in seconds, if any.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 429,
        body: object | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, status_code=status_code, body=body)
        self.retry_after = retry_after
