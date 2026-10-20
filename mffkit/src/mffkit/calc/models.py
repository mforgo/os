"""Pydantic models for the scholarship calculator.

Input/output are validated with Pydantic v2. All fields are explicit and
deterministic.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .enums import ControlType, Group, Tier
from .grades import normalize_grade

__all__ = [
    "CourseResult",
    "ScholarshipRequest",
    "Check",
    "GroupOutcome",
    "ScholarshipResult",
]


class CourseResult(BaseModel):
    """A single course result as it appears in SIS/ReCodEx exports."""

    model_config = ConfigDict(frozen=True)

    course_code: str = Field(..., min_length=1)
    course_name: str | None = None
    semester: str | None = None
    control_type: ControlType = Field(...)
    grade_value: object = Field(
        ...,
        description=(
            "Numeric (1-4, 1.5/2.5) or letter (A-F). "
            "F/4 means failure; failures are included in weighted average."
        ),
    )
    credits: float = Field(..., ge=0)
    recognized: bool = Field(
        default=False,
        description="Uznané (recognized) courses are excluded from average.",
    )
    passed: bool | None = None

    @field_validator("grade_value")
    @classmethod
    def _validate_grade(cls, v: object) -> object:
        # Normalize on input; store normalized value via property if needed,
        # but keep original shape not required — tests may inspect values.
        # Return normalized numeric for internal use by calculator.
        # However we must keep the field type flexible; easier to expose
        # normalized via a computed attribute pattern: store raw? Instead
        # we convert to normalized float here (Pydantic will coerce).
        try:
            # Coerce to normalized float
            norm = normalize_grade(v)
        except Exception as e:
            raise ValueError(str(e)) from e
        return float(norm)

    @property
    def grade_normalized(self) -> float:
        return float(self.grade_value)


class ScholarshipRequest(BaseModel):
    """Input for scholarship calculation."""

    model_config = ConfigDict(frozen=True)

    results: list[CourseResult] = Field(..., min_length=0)
    program: Literal["bc", "mgr"] | None = None
    year_of_study: int | None = Field(None, ge=1)
    semester: int | None = Field(None, ge=1)
    standard_duration_years: int | None = Field(None, ge=1)
    credits_obtained_total: float | None = Field(None, ge=0)
    credits_obtained_year: float | None = Field(None, ge=0)
    as_of: date | None = None
    rule_version: str | None = None


class Check(BaseModel):
    """Base eligibility check result."""

    model_config = ConfigDict(frozen=True)

    name: str
    passed: bool
    reason: str | None = None


class GroupOutcome(BaseModel):
    """Outcome for a specific scholarship group."""

    model_config = ConfigDict(frozen=True)

    group: Group
    eligible: bool
    tier: Tier | None = None
    amount_kc: int | None = None
    avg_max_for_tier: float | None = None
    reason: str | None = None


class ScholarshipResult(BaseModel):
    """Final scholarship calculation result."""

    model_config = ConfigDict(frozen=True)

    weighted_average: float | None = Field(
        None,
        description="Weighted average p over included courses (or None if N/A).",
    )
    total_credits_included: float = 0.0
    total_weighted_sum: float = 0.0
    gradeable_results_count: int = 0
    base_checks: list[Check] = Field(default_factory=list)
    base_eligible: bool = False
    groups: list[GroupOutcome] = Field(default_factory=list)
    best_group: GroupOutcome | None = None
    amount_kc: int | None = None
    rule_version: str
    effective_from: date
    notes: list[str] = Field(default_factory=list)
