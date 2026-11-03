"""Configuration for the read-only Postal Owl client.

OWL (``https://owl.mff.cuni.cz``) does not expose a student-facing API: its
official ``/api/v2`` is teacher-only and course-scoped.  A personal read-only
integration therefore logs into the web UI and parses the HTML pages.

Two authentication modes are supported, both supplied through the
environment (never committed):

``OWL_ACCESS_KEY``
    The personal access key accepted by the login form.  OWL only lets
    administrators create or reveal these keys (``owl-create-user --token``),
    so most students will use the session cookie instead.
``OWL_SESSION_COOKIE``
    The value of the Flask ``session`` cookie after a successful CAS login in
    a browser.  Log in at ``https://owl.mff.cuni.cz``, then copy the cookie
    from DevTools → Application → Cookies.

Optional variables:

``OWL_BASE_URL``
    Override the OWL root (useful for a test instance).
``OWL_TIMEOUT``
    Per-request timeout in seconds (float).
``OWL_MIN_INTERVAL``
    Minimum wall-clock seconds between two consecutive requests.  OWL is a
    small, centrally-run service — stay polite.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from .errors import OwlConfigError

__all__ = [
    "ACCESS_KEY_ENV_VAR",
    "BASE_URL_ENV_VAR",
    "DEFAULT_BASE_URL",
    "MIN_INTERVAL_ENV_VAR",
    "SESSION_COOKIE_ENV_VAR",
    "TIMEOUT_ENV_VAR",
    "OwlConfig",
]

ACCESS_KEY_ENV_VAR = "OWL_ACCESS_KEY"
SESSION_COOKIE_ENV_VAR = "OWL_SESSION_COOKIE"
BASE_URL_ENV_VAR = "OWL_BASE_URL"
TIMEOUT_ENV_VAR = "OWL_TIMEOUT"
MIN_INTERVAL_ENV_VAR = "OWL_MIN_INTERVAL"

#: Production OWL instance (the "Postal Owl").
DEFAULT_BASE_URL = "https://owl.mff.cuni.cz"


def _env_float(name: str) -> float | None:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise OwlConfigError(f"{name} must be a number, got {raw!r}") from exc


@dataclass(frozen=True, slots=True)
class OwlConfig:
    """Immutable OWL client configuration.

    Secrets are excluded from :func:`repr` so a logged config object cannot
    leak a key or cookie.
    """

    access_key: str = field(default="", repr=False)
    session_cookie: str = field(default="", repr=False)
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 30.0
    min_interval: float = 0.5
    max_retries: int = 3
    backoff_base: float = 2.0
    cookie_name: str = "session"

    def __post_init__(self) -> None:
        if not self.base_url:
            raise OwlConfigError("OWL base_url must not be empty.")
        if self.timeout <= 0:
            raise OwlConfigError("OWL timeout must be > 0.")
        if self.min_interval < 0:
            raise OwlConfigError("OWL min_interval must be >= 0.")
        if self.max_retries < 0:
            raise OwlConfigError("OWL max_retries must be >= 0.")

    @property
    def auth_mode(self) -> str | None:
        """Configured credential mode, or ``None`` when unauthenticated."""
        if self.access_key:
            return "access_key"
        if self.session_cookie:
            return "session_cookie"
        return None

    @property
    def has_credentials(self) -> bool:
        return bool(self.access_key or self.session_cookie)

    @classmethod
    def from_env(
        cls,
        *,
        access_key: str | None = None,
        session_cookie: str | None = None,
        base_url: str | None = None,
        **overrides: object,
    ) -> OwlConfig:
        """Build a config from environment variables.

        Explicit keyword arguments win over the environment.
        """
        resolved_key = (
            access_key
            if access_key is not None
            else os.environ.get(ACCESS_KEY_ENV_VAR, "")
        )
        resolved_cookie = (
            session_cookie
            if session_cookie is not None
            else os.environ.get(SESSION_COOKIE_ENV_VAR, "")
        )
        resolved_base = (
            base_url
            if base_url is not None
            else os.environ.get(BASE_URL_ENV_VAR) or DEFAULT_BASE_URL
        )
        kwargs: dict[str, object] = {}
        timeout = _env_float(TIMEOUT_ENV_VAR)
        if timeout is not None:
            kwargs["timeout"] = timeout
        min_interval = _env_float(MIN_INTERVAL_ENV_VAR)
        if min_interval is not None:
            kwargs["min_interval"] = min_interval
        kwargs.update(overrides)
        return cls(  # type: ignore[arg-type]
            access_key=resolved_key.strip(),
            session_cookie=_normalise_cookie(resolved_cookie),
            base_url=resolved_base,
            **kwargs,
        )


def _normalise_cookie(raw: str) -> str:
    """Accept either a bare cookie value or ``session=<value>``."""
    value = raw.strip()
    prefix = "session="
    if value.lower().startswith(prefix):
        value = value[len(prefix) :].strip()
    # A pasted ``Cookie:`` header may carry more pairs; keep the session one.
    if ";" in value:
        for part in value.split(";"):
            part = part.strip()
            if part.lower().startswith(prefix):
                return part[len(prefix) :].strip()
    return value
