"""SIS data models.

Normalized table mapping (design/03 §3.3.2):
- sis_grades(course_code, course_name, semester, control_type, grade_value,
  credits, recognized, attempt, passed, imported_at)
- sis_terms

Provenance: source in {"manual", "automation"}, checksum (sha256 hex),
parsed_at (UTC ISO datetime).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["SisGrade"]


class SisGrade(BaseModel):
    """A normalized SIS grade record."""

    model_config = ConfigDict(frozen=True)

    course_code: str = Field(..., min_length=1)
    course_name: str | None = None
    semester: str | None = None
    control_type: str | None = None
    grade_value: object
    credits: float = Field(..., ge=0)
    recognized: bool = False
    attempt: int | None = None
    passed: bool | None = None
    source: Literal["manual", "automation"] = "manual"
    checksum: str = Field(..., min_length=64, max_length=64)
    parsed_at: datetime
