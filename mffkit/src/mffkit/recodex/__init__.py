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
    Evaluation,
    Group,
    LocalizedText,
    ReCodexModel,
    Submission,
    SubmissionResult,
    TestResult,
    User,
    evaluation_points,
    evaluation_test_counts,
    localized_text,
)

__all__ = [
    "Assignment",
    "AssignmentSolution",
    "BASE_URL_ENV_VAR",
    "CourseInstance",
    "DEFAULT_BASE_URL",
    "Evaluation",
    "Group",
    "LocalizedText",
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
    "TestResult",
    "User",
    "evaluation_points",
    "evaluation_test_counts",
    "localized_text",
]
