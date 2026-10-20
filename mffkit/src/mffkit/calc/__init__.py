"""Scholarship calculator (deterministic).

Public API for computing scholarship eligibility and amounts per design/03 §3.3.3.
"""

from __future__ import annotations

from .calculator import Calculator, calculate
from .enums import ControlType, Group, Tier
from .grades import (
    ALLOWED_GRADE_VALUES,
    FAILING_GRADE_VALUE,
    GRADE_MAP,
    is_passing_grade,
    normalize_grade,
)
from .models import (
    Check,
    CourseResult,
    GroupOutcome,
    ScholarshipRequest,
    ScholarshipResult,
)
from .rules import RULE_2026_27, ScholarshipRule, rule_for

__all__ = [
    "Calculator",
    "calculate",
    "ControlType",
    "Group",
    "Tier",
    "FAILING_GRADE_VALUE",
    "ALLOWED_GRADE_VALUES",
    "GRADE_MAP",
    "normalize_grade",
    "is_passing_grade",
    "CourseResult",
    "ScholarshipRequest",
    "Check",
    "GroupOutcome",
    "ScholarshipResult",
    "ScholarshipRule",
    "RULE_2026_27",
    "rule_for",
]
