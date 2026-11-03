"""Postal Owl (``owl.mff.cuni.cz``) read-only integration.

OWL is MFF UK's homework submission and grading system.  Its official API is
teacher-only, so personal student data (points, deadlines, comment threads)
is read from the web UI with a personal access key or an authenticated CAS
session cookie.

The client is deliberately read-only and rate-limited.  Credentials come from
``OWL_ACCESS_KEY`` / ``OWL_SESSION_COOKIE`` — see :class:`OwlConfig`.
"""

from __future__ import annotations

from .client import OwlClient
from .config import (
    ACCESS_KEY_ENV_VAR,
    BASE_URL_ENV_VAR,
    DEFAULT_BASE_URL,
    MIN_INTERVAL_ENV_VAR,
    SESSION_COOKIE_ENV_VAR,
    TIMEOUT_ENV_VAR,
    OwlConfig,
)
from .errors import (
    OwlApiError,
    OwlAuthError,
    OwlConfigError,
    OwlError,
    OwlNotFoundError,
    OwlParseError,
    OwlRateLimitError,
)
from .models import (
    OwlCoursePage,
    OwlCourseRef,
    OwlCourseSnapshot,
    OwlModel,
    OwlPost,
    OwlSnapshot,
    OwlTopicEntry,
    OwlTopicPage,
)

__all__ = [
    "ACCESS_KEY_ENV_VAR",
    "BASE_URL_ENV_VAR",
    "DEFAULT_BASE_URL",
    "MIN_INTERVAL_ENV_VAR",
    "OwlApiError",
    "OwlAuthError",
    "OwlClient",
    "OwlConfig",
    "OwlConfigError",
    "OwlCoursePage",
    "OwlCourseRef",
    "OwlCourseSnapshot",
    "OwlError",
    "OwlModel",
    "OwlNotFoundError",
    "OwlParseError",
    "OwlPost",
    "OwlRateLimitError",
    "OwlSnapshot",
    "OwlTopicEntry",
    "OwlTopicPage",
    "SESSION_COOKIE_ENV_VAR",
    "TIMEOUT_ENV_VAR",
]
