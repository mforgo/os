"""ReCodEx REST client (sanctioned, read-only).

Public API per design/03-data-pipeline.md §3.3.1: token auth via
``RECODEX_ACCESS_TOKEN``, GET-only, rate-limited through
``ReCodexConfig.min_interval``.  See https://recodex.github.io/api for the
underlying API documentation.
"""

from __future__ import annotations

from .client import ReCodexClient
from .config import BASE_URL_ENV_VAR, DEFAULT_BASE_URL, TIMEOUT_ENV_VAR, TOKEN_ENV_VAR, ReCodexConfig
from .errors import (
    ReCodexApiError,
    ReCodexAuthError,
    ReCodexConfigError,
    ReCodexError,
    ReCodexNotFoundError,
    ReCodexRateLimitError,
)
from .models import (
    Assignment,
    AssignmentSolution,
    CourseInstance,
    Group,
    ReCodexModel,
    Submission,
    SubmissionResult,
    User,
)

__all__ = [
    "Assignment",
    "AssignmentSolution",
    "BASE_URL_ENV_VAR",
    "CourseInstance",
    "DEFAULT_BASE_URL",
    "Group",
    "ReCodexApiError",
    "ReCodexAuthError",
    "ReCodexClient",
    "ReCodexConfig",
    "ReCodexConfigError",
    "ReCodexError",
    "ReCodexModel",
    "ReCodexNotFoundError",
    "ReCodexRateLimitError",
    "Submission",
    "SubmissionResult",
    "TIMEOUT_ENV_VAR",
    "TOKEN_ENV_VAR",
    "User",
]
