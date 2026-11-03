"""Pydantic models for ReCodEx REST API payloads.

Source: https://recodex.github.io/api (OpenAPI description of the ReCodEx
REST API served from https://recodex.mff.cuni.cz/api).

The API returns camelCase JSON whose exact shape varies between endpoints
and ReCodEx releases, so every model here is deliberately tolerant:

* extra (unknown) fields are ignored (``extra="ignore"``),
* every field is optional — the API may omit any of them,
* wire names (camelCase) map to snake_case attributes via aliases,
* parsed models are frozen: the client is strictly read-only.

Callers should treat a missing attribute as "unknown", not "absent".
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, cast

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

__all__ = [
    "Assignment",
    "AssignmentSolution",
    "CourseInstance",
    "Evaluation",
    "Group",
    "LocalizedText",
    "ReCodexModel",
    "Submission",
    "SubmissionResult",
    "TestResult",
    "User",
    "evaluation_points",
    "evaluation_test_counts",
    "localized_text",
]


def _coerce_epoch_timestamp(value: object) -> object:
    """Normalize ReCodEx date fields.

    ISO strings pass through unchanged; UNIX seconds (the form the live API
    actually returns for deadlines/submissions) become UTC ISO 8601 strings.
    A non-positive epoch means "not set" and becomes ``None``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()
    return value


Timestamp = Annotated[str | None, BeforeValidator(_coerce_epoch_timestamp)]


class ReCodexModel(BaseModel):
    """Base for all ReCodEx payload models: tolerant, immutable parsing."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)


class LocalizedText(ReCodexModel):
    """One localized variant of a name/description (``localizedTexts[]``)."""

    id: str | None = None
    locale: str | None = None
    name: str | None = None
    description: str | None = None


def _locale_matches(locale: str, tag: str) -> bool:
    return locale == tag or locale.startswith(tag + "-")


def localized_text(
    texts: list[LocalizedText] | None, attribute: str
) -> str | None:
    """Pick a localized field: ``cs``, then ``en``, then first non-empty.

    Unknown locales are tolerated and used only as the final fallback. The
    ``attribute`` argument is ``"name"`` or ``"description"``.
    """
    if not texts:
        return None
    values = [(getattr(text, attribute, None), text.locale or "") for text in texts]
    for tag in ("cs", "en"):
        for value, locale in values:
            if value and _locale_matches(locale.lower(), tag):
                return value
    for value, _ in values:
        if value:
            return value
    return None


def _as_mapping(value: object) -> dict[str, object]:
    if isinstance(value, BaseModel):
        return cast("dict[str, object]", value.model_dump(by_alias=True))
    if isinstance(value, dict):
        return cast("dict[str, object]", value)
    return {}


def _as_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def evaluation_points(evaluation: object) -> float | None:
    """Awarded points carried by a submission result ``evaluation``.

    Live ReCodEx returns an object (``evaluation.points``); some releases
    return a bare number. Both shapes are accepted.
    """
    direct = _as_number(evaluation)
    if direct is not None:
        return direct
    data = _as_mapping(evaluation)
    for key in ("points", "score", "actualPoints"):
        found = _as_number(data.get(key))
        if found is not None:
            return found
    return None


def evaluation_test_counts(
    evaluation: object,
) -> tuple[int | None, int | None]:
    """``(tests_total, tests_passed)`` from ``evaluation.testResults``.

    A test counts as passed when its ``status`` equals ``"OK"`` (case
    insensitive). Returns ``(None, None)`` when the evaluation has no test
    result array.
    """
    data = _as_mapping(evaluation)
    raw = data.get("testResults")
    if not isinstance(raw, list):
        return None, None
    results = cast("list[object]", raw)
    passed = 0
    for item in results:
        status = _as_mapping(item).get("status")
        if isinstance(status, str) and status.upper() == "OK":
            passed += 1
    return len(results), passed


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
    external_id: str | None = Field(None, alias="externalId")
    localized_texts: list[LocalizedText] | None = Field(
        None, alias="localizedTexts"
    )
    parent_id: str | None = Field(None, alias="parentId")
    teacher_ids: list[str] | None = Field(None, alias="teacherIds")
    student_count: int | None = Field(None, alias="studentCount")

    @property
    def display_name(self) -> str | None:
        """Localized group name, falling back to ``name`` then ``id``."""
        return (
            localized_text(self.localized_texts, "name")
            or self.name
            or self.id
        )

    @property
    def display_description(self) -> str | None:
        return (
            localized_text(self.localized_texts, "description")
            or self.description
        )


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

    Live payloads put the human-readable title in ``localizedTexts[].name``
    and the point cap in ``maxPointsBeforeFirstDeadline`` (or the second
    deadline / legacy ``maxPoints``); accessors below normalize both.
    """

    id: str | None = None
    name: str | None = None
    description: str | None = None
    external_id: str | None = Field(None, alias="externalId")
    localized_texts: list[LocalizedText] | None = Field(
        None, alias="localizedTexts"
    )
    first_deadline: Timestamp = Field(None, alias="firstDeadline")
    second_deadline: Timestamp = Field(None, alias="secondDeadline")
    max_points: float | None = Field(None, alias="maxPoints")
    max_points_before_first_deadline: float | None = Field(
        None, alias="maxPointsBeforeFirstDeadline"
    )
    max_points_before_second_deadline: float | None = Field(
        None, alias="maxPointsBeforeSecondDeadline"
    )
    is_bonus: bool | None = Field(None, alias="isBonus")
    is_visible: bool | None = Field(None, alias="isVisible")
    group_id: str | None = Field(None, alias="groupId")
    instance_id: str | None = Field(None, alias="instanceId")

    @property
    def display_name(self) -> str | None:
        """Localized title, falling back to ``name`` then ``id``."""
        return (
            localized_text(self.localized_texts, "name")
            or self.name
            or self.id
        )

    @property
    def display_description(self) -> str | None:
        return (
            localized_text(self.localized_texts, "description")
            or self.description
        )

    @property
    def effective_max_points(self) -> float | None:
        """First-deadline cap, then second-deadline cap, then ``maxPoints``."""
        for value in (
            self.max_points_before_first_deadline,
            self.max_points_before_second_deadline,
            self.max_points,
        ):
            if value is not None:
                return value
        return None

    @property
    def is_demo(self) -> bool:
        """Demo/example task: title says so, or the cap is at most one point.

        Genuine bonus assignments are often worth only one point, so the
        low-cap heuristic must not swallow them; an explicit ``isBonus`` flag
        wins over the cap check.
        """
        title = (self.display_name or "").lower()
        if "ukázková" in title or "ukazkova" in title or "demo" in title:
            return True
        if self.is_bonus:
            return False
        max_points = self.effective_max_points
        return max_points is not None and max_points <= 1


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
    #: Teacher-awarded bonus points are stored separately from ``actualPoints``
    #: by ReCodEx. ``total_points`` combines them; the raw fields are kept so a
    #: caller can still tell base points from bonus.
    bonus_points: float | None = Field(None, alias="bonusPoints")
    overridden_points: float | None = Field(None, alias="overriddenPoints")
    submitted_at: Timestamp = Field(None, alias="submittedAt")
    is_completed: bool | None = Field(None, alias="isCompleted")

    @property
    def total_points(self) -> float | None:
        """Awarded points including teacher-assigned bonus points."""
        if self.actual_points is None and self.bonus_points is None:
            return None
        return (self.actual_points or 0.0) + (self.bonus_points or 0.0)


class Submission(ReCodexModel):
    """A single submission of a user for an assignment."""

    id: str | None = None
    user_id: str | None = Field(None, alias="userId")
    assignment_id: str | None = Field(None, alias="assignmentId")
    exercise_id: str | None = Field(None, alias="exerciseId")
    assignment_solution_id: str | None = Field(None, alias="assignmentSolutionId")
    submitted_at: Timestamp = Field(None, alias="submittedAt")
    submitted_by: str | None = Field(None, alias="submittedBy")
    is_valid: bool | None = Field(None, alias="isValid")
    points: float | None = None
    note: str | None = None


class TestResult(ReCodexModel):
    """One entry of ``evaluation.testResults`` in a submission result."""

    test_name: str | None = Field(None, alias="testName")
    status: str | None = None
    message: str | None = None


class Evaluation(ReCodexModel):
    """Evaluation object of a submission result (tolerant subset)."""

    points: float | None = None
    max_points: float | None = Field(None, alias="maxPoints")
    score: float | None = None
    test_results: list[TestResult] | None = Field(
        None, alias="testResults"
    )


class SubmissionResult(ReCodexModel):
    """Evaluation result of a submission (``GET /submissions/{id}/result``)."""

    id: str | None = None
    submission_id: str | None = Field(None, alias="submissionId")
    assignment_solution_id: str | None = Field(None, alias="assignmentSolutionId")
    points: float | None = None
    max_points: float | None = Field(None, alias="maxPoints")
    #: Raw evaluation payload; shape varies (score number or detail object),
    #: so it is kept unvalidated on purpose. Use :func:`evaluation_points`
    #: and :func:`evaluation_test_counts` to normalize it.
    evaluation: object | None = None
    verdict: str | None = None
    submitted_at: Timestamp = Field(None, alias="submittedAt")
    submitted_by: str | None = Field(None, alias="submittedBy")
    is_debug: bool | None = Field(None, alias="isDebug")
    created_at: Timestamp = Field(None, alias="createdAt")
    failure: str | None = None
    tests_total: int | None = Field(None, alias="testsTotal")
    tests_failed: int | None = Field(None, alias="testsFailed")

    @property
    def evaluation_points(self) -> float | None:
        return evaluation_points(self.evaluation)

    @property
    def test_counts(self) -> tuple[int | None, int | None]:
        return evaluation_test_counts(self.evaluation)
