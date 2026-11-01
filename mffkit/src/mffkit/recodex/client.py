"""Read-only ReCodEx REST API client.

Endpoint path templates follow the official ReCodEx API documentation
(https://recodex.github.io/api — raw spec at
https://recodex.github.io/api/swagger.yaml, generated from the
``ReCodEx/api`` source tree, ``app/V1Module/router/RouterFactory.php``).
Paths are relative to :attr:`ReCodexConfig.base_url`
(``https://recodex.mff.cuni.cz/api`` + ``/v1/...``); every constant below
carries the authoritative source for its path so paths stay trivially
adjustable if the spec changes.

Contract (design/03-data-pipeline.md §3.3.1): strictly read-only — only
GET requests are issued; every request carries the token auth headers
(:func:`~mffkit.recodex._http.auth_headers`) and goes through
:func:`~mffkit.recodex._http.request_with_backoff` (429 retry); consecutive
requests are spaced by ``config.min_interval`` on a monotonic clock.
"""

from __future__ import annotations

import base64
import json
import time
from types import TracebackType
from typing import TypeVar, cast

import httpx
from pydantic import BaseModel, ValidationError

from ._http import auth_headers, request_with_backoff
from .config import ReCodexConfig
from .errors import ReCodexApiError, ReCodexConfigError
from .models import (
    Assignment,
    AssignmentSolution,
    CourseInstance,
    Group,
    Submission,
    SubmissionResult,
    User,
)

__all__ = [
    "PATH_ASSIGNMENT",
    "PATH_ASSIGNMENT_SOLUTIONS",
    "PATH_GROUP_ASSIGNMENTS",
    "PATH_GROUPS",
    "PATH_INSTANCE",
    "PATH_INSTANCES",
    "PATH_SOLUTION_SUBMISSIONS",
    "PATH_SUBMISSION_RESULT",
    "PATH_USER",
    "PATH_USER_SOLUTIONS",
    "ReCodexClient",
]

#: Path templates, relative to ``ReCodexConfig.base_url``; sourced from the
#: official spec (https://recodex.github.io/api/swagger.yaml) — see each
#: method docstring for the originating presenter action.
PATH_USER = "/v1/users/{user_id}"
PATH_GROUPS = "/v1/groups"
PATH_GROUP_ASSIGNMENTS = "/v1/groups/{group_id}/assignments"
PATH_INSTANCES = "/v1/instances"
PATH_INSTANCE = "/v1/instances/{instance_id}"
PATH_ASSIGNMENT = "/v1/exercise-assignments/{assignment_id}"
PATH_ASSIGNMENT_SOLUTIONS = "/v1/exercise-assignments/{assignment_id}/solutions"
PATH_USER_SOLUTIONS = (
    "/v1/exercise-assignments/{assignment_id}/users/{user_id}/solutions"
)
PATH_SOLUTION_SUBMISSIONS = "/v1/assignment-solutions/{solution_id}/submissions"
PATH_SUBMISSION_RESULT = "/v1/assignment-solutions/submission/{submission_id}"

_MONOTONIC = time.monotonic
_SLEEP = time.sleep

_ModelT = TypeVar("_ModelT", bound=BaseModel)


def _unwrap_payload(response: httpx.Response) -> object:
    """Return response JSON, unwrapping the ReCodEx success envelope.

    ReCodEx wraps every success body as ``{success, code, payload}``
    (``BasePresenter::sendSuccessResponse`` in ReCodEx/api); bodies
    without that envelope are passed through untouched.
    """
    try:
        body: object = response.json()
    except ValueError as exc:
        raise ReCodexApiError(
            f"Non-JSON response for GET {response.request.url}",
            status_code=response.status_code,
            body=response.text or None,
        ) from exc
    fallback: object = body
    if isinstance(body, dict):
        envelope = cast("dict[str, object]", body)
        if "payload" in envelope and ("success" in envelope or "code" in envelope):
            return envelope["payload"]
    return fallback


def _list_items(payload: object) -> list[object] | None:
    if isinstance(payload, list):
        return cast("list[object]", payload)
    if isinstance(payload, dict):
        envelope = cast("dict[str, object]", payload)
        for key in ("items", "data", "results"):
            items = envelope.get(key)
            if isinstance(items, list):
                return cast("list[object]", items)
    return None


def _jwt_subject(access_token: str) -> str | None:
    """Extract the ``sub`` claim from a ReCodEx JWT (no signature check).

    The token is already trusted and sent verbatim to ReCodEx; decoding the
    subject locally only selects the user-scoped read endpoint. Returns
    ``None`` for opaque or malformed tokens.
    """
    parts = access_token.split(".")
    if len(parts) != 3 or not parts[0] or not parts[1] or not parts[2]:
        return None
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = cast("object", json.loads(base64.urlsafe_b64decode(payload)))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(claims, dict):
        return None
    sub = cast("dict[str, object]", claims).get("sub")
    return sub if isinstance(sub, str) and sub else None


class ReCodexClient:
    """Read-only client for the ReCodEx REST API.

    Usage::

        config = ReCodexConfig.from_env()
        with ReCodexClient(config) as client:
            user = client.get_user(user_id)

    The client is a context manager closing its underlying
    :class:`httpx.Client`.  It exposes no mutating (POST/PUT/DELETE)
    methods; all traffic is GET, rate-spaced by ``config.min_interval``
    (monotonic clock) and executed single-threaded.
    """

    def __init__(self, config: ReCodexConfig | None = None) -> None:
        self.config: ReCodexConfig = (
            config if config is not None else ReCodexConfig.from_env()
        )
        self._http: httpx.Client = httpx.Client(
            base_url=self.config.base_url,
            timeout=self.config.timeout,
            headers=auth_headers(self.config.access_token),
        )
        self._last_request_at: float | None = None

    @property
    def authenticated_user_id(self) -> str:
        """User UUID from the JWT ``sub`` claim.

        ReCodEx refuses the all-solutions listing to student tokens (403), so
        user-scoped reads must target this id explicitly. Raises
        :class:`ReCodexConfigError` for opaque/malformed tokens.
        """
        sub = _jwt_subject(self.config.access_token)
        if sub is None:
            raise ReCodexConfigError(
                "ReCodEx access token is not a JWT with a usable 'sub' claim; "
                "pass user_id explicitly to list_submissions()."
            )
        return sub

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._http.close()

    def __enter__(self) -> ReCodexClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def get_user(self, user_id: str) -> User:
        """``GET /v1/users/{id}`` — spec path ``/v1/users/{id}``,
        ``UsersPresenter::actionDetail`` (ReCodEx/api)."""
        return self._get(PATH_USER, User, path_params={"user_id": user_id})

    def list_groups(
        self,
        *,
        instance_id: str | None = None,
        search: str | None = None,
        archived: bool | None = None,
    ) -> list[Group]:
        """``GET /v1/groups`` — ``GroupsPresenter::actionDefault``.

        Query parameters (spec): ``instanceId``, ``ancestors``, ``search``,
        ``archived``, ``onlyArchived``.  The endpoint is unpaginated and
        returns the group array directly in ``payload``.
        """
        params: dict[str, str] = {}
        if instance_id is not None:
            params["instanceId"] = instance_id
        if search is not None:
            params["search"] = search
        if archived is not None:
            params["archived"] = "true" if archived else "false"
        return self._get_many(PATH_GROUPS, Group, params=params or None)

    def get_instance(self, instance_id: str) -> CourseInstance:
        """``GET /v1/instances/{id}`` — "course instance" is ``instance``
        in the spec (``InstancesPresenter::actionDetail``)."""
        return self._get(
            PATH_INSTANCE, CourseInstance, path_params={"instance_id": instance_id}
        )

    def list_instances(self) -> list[CourseInstance]:
        """``GET /v1/instances`` — returns all instances, unpaginated
        (``InstancesPresenter::actionDefault``; no query parameters)."""
        return self._get_many(PATH_INSTANCES, CourseInstance)

    def list_assignments(self, instance_id: str) -> list[Assignment]:
        """List assignments of a course instance.

        The spec exposes no ``GET /v1/exercise-assignments`` collection and
        no ``/instances/{id}/assignments`` path (only ``POST`` on the
        collection — create, out of scope for this read-only client).
        The read path is: instance groups via ``GET /v1/groups?instanceId=``
        (``GroupsPresenter::actionDefault``), then full assignment objects
        per group via :meth:`list_group_assignments`
        (``GroupsPresenter::actionAssignments``), de-duplicated by id.
        Falls back to the instance's ``rootGroup`` when the group listing
        comes back empty.
        """
        groups = self.list_groups(instance_id=instance_id)
        group_ids = [g.id for g in groups if g.id is not None]
        if not group_ids:
            instance = self.get_instance(instance_id)
            root = instance.root_group
            if root is not None and root.id is not None:
                group_ids = [root.id]
        collected: dict[str, Assignment] = {}
        orphans: list[Assignment] = []
        for group_id in group_ids:
            for assignment in self.list_group_assignments(group_id):
                if assignment.id is None:
                    orphans.append(assignment)
                elif assignment.id not in collected:
                    collected[assignment.id] = assignment
        return list(collected.values()) + orphans

    def list_group_assignments(self, group_id: str) -> list[Assignment]:
        """``GET /v1/groups/{id}/assignments`` — assignments of one group
        (``GroupsPresenter::actionAssignments``)."""
        return self._get_many(
            PATH_GROUP_ASSIGNMENTS,
            Assignment,
            path_params={"group_id": group_id},
        )

    def list_user_solutions(
        self, assignment_id: str, user_id: str
    ) -> list[AssignmentSolution]:
        """One user's solutions for an assignment.

        ``GET /v1/exercise-assignments/{id}/users/{userId}/solutions``
        (``AssignmentsPresenter::actionUserSolutions``) — the student-safe
        read path that carries ``actualPoints``.
        """
        return self._get_many(
            PATH_USER_SOLUTIONS,
            AssignmentSolution,
            path_params={"assignment_id": assignment_id, "user_id": user_id},
        )

    def get_assignment(self, assignment_id: str) -> Assignment:
        """``GET /v1/exercise-assignments/{id}`` — assignments are called
        *exercises* historically (``AssignmentsPresenter::actionDetail``)."""
        return self._get(
            PATH_ASSIGNMENT, Assignment, path_params={"assignment_id": assignment_id}
        )

    def list_submissions(
        self, assignment_id: str, user_id: str | None = None
    ) -> list[Submission]:
        """List submissions for an assignment, optionally one user's.

        The spec has no direct "submissions of an assignment" listing —
        submissions are reached through *solutions* (one per user x
        assignment):

        * ``user_id`` given:
          ``GET /v1/exercise-assignments/{id}/users/{userId}/solutions``
          (``AssignmentsPresenter::actionUserSolutions``),
        * otherwise:
          ``GET /v1/exercise-assignments/{id}/solutions``
          (``AssignmentsPresenter::actionSolutions``),

        then each solution's submissions via
        ``GET /v1/assignment-solutions/{solutionId}/submissions``
        (``AssignmentSolutionsPresenter::actionSubmissions``).
        """
        if user_id is not None:
            solutions = self.list_user_solutions(assignment_id, user_id)
        else:
            solutions = self._get_many(
                PATH_ASSIGNMENT_SOLUTIONS,
                AssignmentSolution,
                path_params={"assignment_id": assignment_id},
            )
        submissions: list[Submission] = []
        for solution in solutions:
            if solution.id is None:
                continue
            submissions.extend(
                self._get_many(
                    PATH_SOLUTION_SUBMISSIONS,
                    Submission,
                    path_params={"solution_id": solution.id},
                )
            )
        return submissions

    def get_submission_result(self, submission_id: str) -> SubmissionResult:
        """``GET /v1/assignment-solutions/submission/{submissionId}`` —
        "information about the evaluation of a submission"
        (``AssignmentSolutionsPresenter::actionSubmission``)."""
        return self._get(
            PATH_SUBMISSION_RESULT,
            SubmissionResult,
            path_params={"submission_id": submission_id},
        )

    def _throttle(self) -> None:
        """Sleep out the remainder of ``config.min_interval`` (monotonic)."""
        if self._last_request_at is None:
            return
        remaining = (
            self.config.min_interval - (_MONOTONIC() - self._last_request_at)
        )
        if remaining > 0:
            _SLEEP(remaining)

    def _request_json(
        self,
        path_template: str,
        *,
        path_params: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> tuple[int, object]:
        path = path_template.format(**(path_params or {}))
        self._throttle()
        self._last_request_at = _MONOTONIC()
        response = request_with_backoff(
            self._http,
            "GET",
            path,
            max_retries=self.config.max_retries,
            backoff_base=self.config.backoff_base,
            params=params,
        )
        return response.status_code, _unwrap_payload(response)

    def _get(
        self,
        path_template: str,
        model: type[_ModelT],
        *,
        path_params: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> _ModelT:
        status, payload = self._request_json(
            path_template, path_params=path_params, params=params
        )
        try:
            return model.model_validate(payload)
        except ValidationError as exc:
            raise ReCodexApiError(
                f"Malformed {model.__name__} payload for GET {path_template}",
                status_code=status,
                body=payload,
            ) from exc

    def _get_many(
        self,
        path_template: str,
        model: type[_ModelT],
        *,
        path_params: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
    ) -> list[_ModelT]:
        status, payload = self._request_json(
            path_template, path_params=path_params, params=params
        )
        items = _list_items(payload)
        if items is None:
            raise ReCodexApiError(
                f"Expected a list payload for GET {path_template}",
                status_code=status,
                body=payload,
            )
        try:
            return [model.model_validate(item) for item in items]
        except ValidationError as exc:
            raise ReCodexApiError(
                f"Malformed {model.__name__} item in payload for GET {path_template}",
                status_code=status,
                body=payload,
            ) from exc
