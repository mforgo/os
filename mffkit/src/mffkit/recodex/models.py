"""Pydantic models for ReCodEx REST API payloads.

Source: https://recodex.github.io/api (OpenAPI description of the ReCodEx
REST API served from https://recodex.fit.cuni.cz/api).

The API returns camelCase JSON whose exact shape varies between endpoints
and ReCodEx releases, so every model here is deliberately tolerant:

* extra (unknown) fields are ignored (``extra="ignore"``),
* every field is optional — the API may omit any of them,
* wire names (camelCase) map to snake_case attributes via aliases,
* parsed models are frozen: the client is strictly read-only.

Callers should treat a missing attribute as "unknown", not "absent".
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "Assignment",
    "AssignmentSolution",
    "CourseInstance",
    "Group",
    "ReCodexModel",
    "Submission",
    "SubmissionResult",
    "User",
]


class ReCodexModel(BaseModel):
    """Base for all ReCodEx payload models: tolerant, immutable parsing."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)


class User(ReCodexModel):
    """A ReCodEx user (``GET /users/{id}``)."""

    id: str | None = None
    username: str | None = None
    first_name: str | None = Field(None, alias="firstName")
    last_name: str | None = Field(None, alias="lastName")
    full_name: str | None = Field(None, alias="fullName")
    email: str | None = None
    instance_id: str | None = Field(None, alias="instanceId")
    roles: list[str] | None = None
    is_admin: bool | None = Field(None, alias="isAdmin")


class Group(ReCodexModel):
    """A group / course group hierarchy node (``GET /groups``)."""

    id: str | None = None
    name: str | None = None
    description: str | None = None
    parent_id: str | None = Field(None, alias="parentId")
    teacher_ids: list[str] | None = Field(None, alias="teacherIds")
    student_count: int | None = Field(None, alias="studentCount")


class CourseInstance(ReCodexModel):
    """A course instance (``GET /course-instances/{id}``)."""

    id: str | None = None
    course_code: str | None = Field(None, alias="courseCode")
    name: str | None = None
    semester: str | None = None
    teacher_ids: list[str] | None = Field(None, alias="teacherIds")
    group_ids: list[str] | None = Field(None, alias="groupIds")
    root_group: Group | None = Field(None, alias="rootGroup")


class Assignment(ReCodexModel):
    """An exercise/assignment of a course instance (``GET /assignments/{id}``).

    ReCodEx historically called these *exercises*; newer payloads use
    *assignments*.  Both spellings are tolerated via extra-field ignoring.
    """

    id: str | None = None
    name: str | None = None
    description: str | None = None
    first_deadline: str | None = Field(None, alias="firstDeadline")
    second_deadline: str | None = Field(None, alias="secondDeadline")
    max_points: float | None = Field(None, alias="maxPoints")
    is_bonus: bool | None = Field(None, alias="isBonus")
    is_visible: bool | None = Field(None, alias="isVisible")
    group_id: str | None = Field(None, alias="groupId")
    instance_id: str | None = Field(None, alias="instanceId")


class AssignmentSolution(ReCodexModel):
    """One user's solution for an assignment (submission series).

    ReCodEx groups submissions per *solution*: one solution belongs to one
    user and one assignment, and owns the list of that user's submissions
    (``GET /v1/exercise-assignments/{id}/solutions``).
    """

    id: str | None = None
    author_id: str | None = Field(None, alias="authorId")
    assignment_id: str | None = Field(None, alias="assignmentId")
    actual_points: float | None = Field(None, alias="actualPoints")
    submitted_at: str | None = Field(None, alias="submittedAt")
    is_completed: bool | None = Field(None, alias="isCompleted")


class Submission(ReCodexModel):
    """A single submission of a user for an assignment."""

    id: str | None = None
    user_id: str | None = Field(None, alias="userId")
    assignment_id: str | None = Field(None, alias="assignmentId")
    exercise_id: str | None = Field(None, alias="exerciseId")
    assignment_solution_id: str | None = Field(None, alias="assignmentSolutionId")
    submitted_at: str | None = Field(None, alias="submittedAt")
    submitted_by: str | None = Field(None, alias="submittedBy")
    is_valid: bool | None = Field(None, alias="isValid")
    points: float | None = None
    note: str | None = None


class SubmissionResult(ReCodexModel):
    """Evaluation result of a submission (``GET /submissions/{id}/result``)."""

    id: str | None = None
    submission_id: str | None = Field(None, alias="submissionId")
    assignment_solution_id: str | None = Field(None, alias="assignmentSolutionId")
    points: float | None = None
    max_points: float | None = Field(None, alias="maxPoints")
    #: Raw evaluation payload; shape varies (score number or detail object),
    #: so it is kept unvalidated on purpose.
    evaluation: object | None = None
    verdict: str | None = None
    submitted_at: str | None = Field(None, alias="submittedAt")
    submitted_by: str | None = Field(None, alias="submittedBy")
    is_debug: bool | None = Field(None, alias="isDebug")
    created_at: str | None = Field(None, alias="createdAt")
    failure: str | None = None
    tests_total: int | None = Field(None, alias="testsTotal")
    tests_failed: int | None = Field(None, alias="testsFailed")
