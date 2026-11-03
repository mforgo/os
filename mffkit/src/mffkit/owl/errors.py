"""Exception hierarchy for the read-only Postal Owl client."""

from __future__ import annotations

__all__ = [
    "OwlApiError",
    "OwlAuthError",
    "OwlConfigError",
    "OwlError",
    "OwlNotFoundError",
    "OwlParseError",
    "OwlRateLimitError",
]


class OwlError(Exception):
    """Base class for all Postal Owl client errors."""


class OwlConfigError(OwlError):
    """Raised when the client is misconfigured (e.g. no credentials)."""


class OwlParseError(OwlError):
    """Raised when an OWL page no longer matches the expected structure."""


class OwlApiError(OwlError):
    """Raised for an unexpected HTTP response from OWL."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        body: object | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class OwlAuthError(OwlApiError):
    """Raised when OWL rejects the access key / session cookie."""


class OwlNotFoundError(OwlApiError):
    """Raised on 404 — the requested course or topic does not exist."""


class OwlRateLimitError(OwlApiError):
    """Raised when OWL keeps answering 429 after all retries.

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
