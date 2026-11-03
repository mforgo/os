"""Tests for the read-only ReCodEx client (pytest-httpx; no network).

Covers auth/User-Agent headers on every request, error mapping
(401 -> ReCodexAuthError, 404 -> ReCodexNotFoundError, 500 ->
ReCodexApiError), 429 retry-then-success and retry exhaustion with
Retry-After, client-side min_interval spacing via a monkeypatched clock
(no real sleeping), config env resolution, model parsing with
extra-field tolerance, and context-manager closeability with GET-only
traffic.
"""

import pytest
from pytest_httpx import HTTPXMock

import mffkit.recodex.client as client_module
from mffkit.recodex import (
    Assignment,
    AssignmentSolution,
    CourseInstance,
    Group,
    ReCodexApiError,
    ReCodexAuthError,
    ReCodexClient,
    ReCodexConfig,
    ReCodexConfigError,
    ReCodexNotFoundError,
    ReCodexRateLimitError,
    Submission,
    SubmissionResult,
    User,
)

BASE_URL = "https://recodex.fit.cuni.cz/api"


def _config(
    access_token: str = "test-token",
    base_url: str = BASE_URL,
    min_interval: float = 0.0,
    backoff_base: float = 0.0,
    max_retries: int = 3,
) -> ReCodexConfig:
    return ReCodexConfig(
        access_token=access_token,
        base_url=base_url,
        min_interval=min_interval,
        backoff_base=backoff_base,
        max_retries=max_retries,
    )


def _url(path: str) -> str:
    return BASE_URL + path


def _envelope(payload: object) -> dict[str, object]:
    # ReCodEx success body: {success, code, payload} (BasePresenter).
    return {"success": True, "code": 200, "payload": payload}


class _FakeClock:
    """Monotonic clock + sleep stand-in: advances instantly, never waits."""

    def __init__(self) -> None:
        self.now: float = 1000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_auth_and_user_agent_on_every_request(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"), json=_envelope({"id": "u-1"})
    )
    httpx_mock.add_response(url=_url("/v1/instances"), json=_envelope([]))
    with ReCodexClient(_config()) as client:
        user = client.get_user("u-1")
        instances = client.list_instances()
    assert user.id == "u-1"
    assert instances == []
    requests = httpx_mock.get_requests()
    assert len(requests) == 2
    for request in requests:
        assert request.method == "GET"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert request.headers["User-Agent"] == "mffkit-recodex/0.1"
        assert request.headers["Accept"] == "application/json"


def test_401_raises_auth_error(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"),
        status_code=401,
        json={"error": "unauthorized"},
    )
    with ReCodexClient(_config()) as client, pytest.raises(ReCodexAuthError) as exc_info:
        _ = client.get_user("u-1")
    assert exc_info.value.status_code == 401
    assert isinstance(exc_info.value, ReCodexApiError)


def test_404_raises_not_found_error(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-404"),
        status_code=404,
        json={"detail": "missing"},
    )
    with ReCodexClient(_config()) as client, pytest.raises(ReCodexNotFoundError) as exc_info:
        _ = client.get_user("u-404")
    assert exc_info.value.status_code == 404
    assert exc_info.value.body == {"detail": "missing"}


def test_500_raises_api_error_with_status_and_body(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"),
        status_code=500,
        json={"error": "boom"},
    )
    with ReCodexClient(_config()) as client, pytest.raises(ReCodexApiError) as exc_info:
        _ = client.get_user("u-1")
    assert type(exc_info.value) is ReCodexApiError
    assert exc_info.value.status_code == 500
    assert exc_info.value.body == {"error": "boom"}


def test_429_with_retry_after_retried_then_succeeds(httpx_mock: HTTPXMock):
    url = _url("/v1/users/u-1")
    httpx_mock.add_response(
        url=url,
        status_code=429,
        headers={"Retry-After": "0"},
        json={"error": "rate limited"},
    )
    httpx_mock.add_response(
        url=url, json=_envelope({"id": "u-1", "username": "alice"})
    )
    with ReCodexClient(_config()) as client:
        user = client.get_user("u-1")
    assert isinstance(user, User)
    assert user.username == "alice"
    assert len(httpx_mock.get_requests()) == 2


def test_429_exhausting_max_retries_raises_rate_limit_error(httpx_mock: HTTPXMock):
    url = _url("/v1/users/u-1")
    for _ in range(2):
        httpx_mock.add_response(
            url=url,
            status_code=429,
            headers={"Retry-After": "0"},
            json={"error": "rate limited"},
        )
    httpx_mock.add_response(
        url=url,
        status_code=429,
        headers={"Retry-After": "7"},
        json={"error": "rate limited"},
    )
    with ReCodexClient(_config(max_retries=2)) as client, pytest.raises(
        ReCodexRateLimitError
    ) as exc_info:
        _ = client.get_user("u-1")
    assert exc_info.value.status_code == 429
    assert exc_info.value.retry_after == 7.0
    assert exc_info.value.body == {"error": "rate limited"}
    assert len(httpx_mock.get_requests()) == 3


def test_min_interval_spacing_enforced_with_monotonic_clock(httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch):
    clock = _FakeClock()
    monkeypatch.setattr(client_module, "_MONOTONIC", clock.monotonic)
    monkeypatch.setattr(client_module, "_SLEEP", clock.sleep)
    url = _url("/v1/users/u-1")
    httpx_mock.add_response(url=url, json=_envelope({"id": "u-1"}))
    httpx_mock.add_response(url=url, json=_envelope({"id": "u-1"}))
    with ReCodexClient(_config(min_interval=5.0)) as client:
        _ = client.get_user("u-1")
        first_done = clock.now
        _ = client.get_user("u-1")
    assert clock.sleeps == [5.0]
    assert clock.now - first_done == 5.0


def test_config_from_env_resolves_token_base_url_timeout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "env-token")
    monkeypatch.setenv("RECODEX_BASE_URL", "https://example.test/api")
    monkeypatch.setenv("RECODEX_TIMEOUT", "12.5")
    config = ReCodexConfig.from_env()
    assert config.access_token == "env-token"
    assert config.base_url == "https://example.test/api"
    assert config.timeout == 12.5


def test_config_from_env_empty_token_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("RECODEX_ACCESS_TOKEN", raising=False)
    with pytest.raises(ReCodexConfigError):
        _ = ReCodexConfig.from_env()


def test_config_from_env_invalid_timeout_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "env-token")
    monkeypatch.setenv("RECODEX_TIMEOUT", "soon")
    with pytest.raises(ReCodexConfigError):
        _ = ReCodexConfig.from_env()


def test_client_builds_config_from_env(httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("RECODEX_ACCESS_TOKEN", "env-token")
    with ReCodexClient() as client:
        assert client.config.access_token == "env-token"
    assert httpx_mock.get_requests() == []


def test_get_user_parses_model_and_ignores_extra_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"),
        json=_envelope(
            {
                "id": "u-1",
                "username": "alice",
                "firstName": "Alice",
                "lastName": "Example",
                "email": "alice@example.test",
                "instanceId": "inst-1",
                "roles": ["student"],
                "unexpectedField": {"nested": [1, 2]},
            }
        ),
    )
    with ReCodexClient(_config()) as client:
        user = client.get_user("u-1")
    assert isinstance(user, User)
    assert user.id == "u-1"
    assert user.first_name == "Alice"
    assert user.last_name == "Example"
    assert user.email == "alice@example.test"
    assert user.roles == ["student"]
    assert not hasattr(user, "unexpectedField")


def test_list_groups_parses_models_and_forwards_query(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/groups?instanceId=inst-1"),
        json=_envelope(
            [
                {"id": "g-1", "name": "Group One", "parentId": None, "unexpected": 1},
                {
                    "id": "g-2",
                    "name": "Group Two",
                    "teacherIds": ["t-1"],
                    "studentCount": 30,
                },
            ]
        ),
    )
    with ReCodexClient(_config()) as client:
        groups = client.list_groups(instance_id="inst-1")
    assert all(isinstance(g, Group) for g in groups)
    assert [g.id for g in groups] == ["g-1", "g-2"]
    assert groups[0].name == "Group One"
    assert not hasattr(groups[0], "unexpected")
    assert groups[1].teacher_ids == ["t-1"]
    assert groups[1].student_count == 30


def test_get_instance_parses_model_and_ignores_extra_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/instances/inst-1"),
        json=_envelope(
            {
                "id": "inst-1",
                "semester": "2026/2027",
                "courseCode": "NI-WEB",
                "rootGroup": {"id": "g-root", "name": "Root", "junk": True},
                "unexpectedField": "ignored",
            }
        ),
    )
    with ReCodexClient(_config()) as client:
        instance = client.get_instance("inst-1")
    assert isinstance(instance, CourseInstance)
    assert instance.id == "inst-1"
    assert instance.semester == "2026/2027"
    assert instance.root_group is not None
    assert instance.root_group.id == "g-root"
    assert not hasattr(instance, "unexpectedField")


def test_list_instances_parses_models_and_ignores_extra_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/instances"),
        json=_envelope(
            [
                {"id": "inst-1", "name": "BI-OPT", "unexpected": 1},
                {"id": "inst-2", "semester": "2025/2026"},
            ]
        ),
    )
    with ReCodexClient(_config()) as client:
        instances = client.list_instances()
    assert all(isinstance(i, CourseInstance) for i in instances)
    assert [i.id for i in instances] == ["inst-1", "inst-2"]
    assert instances[1].semester == "2025/2026"


def test_list_assignments_parses_models_dedupes_and_ignores_extras(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/groups?instanceId=inst-1"),
        json=_envelope(
            [
                {"id": "g-1", "name": "Group One"},
                {"id": "g-2", "name": "Group Two", "unexpected": [1]},
            ]
        ),
    )
    httpx_mock.add_response(
        url=_url("/v1/groups/g-1/assignments"),
        json=_envelope(
            [
                {
                    "id": "as-1",
                    "name": "HW 1",
                    "maxPoints": 10,
                    "firstDeadline": "2026-11-01T00:00:00Z",
                    "unexpectedField": True,
                }
            ]
        ),
    )
    httpx_mock.add_response(
        url=_url("/v1/groups/g-2/assignments"),
        json=_envelope(
            [
                {"id": "as-1", "name": "HW 1 (duplicate)"},
                {"id": "as-2", "name": "HW 2", "isBonus": True, "maxPoints": 5},
            ]
        ),
    )
    with ReCodexClient(_config()) as client:
        assignments = client.list_assignments("inst-1")
    assert all(isinstance(a, Assignment) for a in assignments)
    assert [a.id for a in assignments] == ["as-1", "as-2"]
    assert assignments[0].name == "HW 1"
    assert assignments[0].max_points == 10
    assert not hasattr(assignments[0], "unexpectedField")
    assert assignments[1].is_bonus is True


def test_one_point_bonus_assignment_is_not_a_demo():
    assignment = Assignment.model_validate(
        {
            "id": "as-bonus",
            "name": "Bonus task",
            "isBonus": True,
            "maxPointsBeforeFirstDeadline": 1,
        }
    )
    assert assignment.is_bonus is True
    assert assignment.is_demo is False


def test_assignment_solution_parses_bonus_points():
    solution = AssignmentSolution.model_validate(
        {
            "id": "sol-1",
            "actualPoints": 10,
            "bonusPoints": 1,
            "overriddenPoints": None,
        }
    )
    assert solution.actual_points == 10
    assert solution.bonus_points == 1
    assert solution.total_points == 11


def test_list_assignments_falls_back_to_root_group(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=_url("/v1/groups?instanceId=inst-1"), json=_envelope([]))
    httpx_mock.add_response(
        url=_url("/v1/instances/inst-1"),
        json=_envelope({"id": "inst-1", "rootGroup": {"id": "g-root"}}),
    )
    httpx_mock.add_response(
        url=_url("/v1/groups/g-root/assignments"),
        json=_envelope([{"id": "as-9", "name": "Exam"}]),
    )
    with ReCodexClient(_config()) as client:
        assignments = client.list_assignments("inst-1")
    assert [a.id for a in assignments] == ["as-9"]


def test_get_assignment_parses_model_and_ignores_extra_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/exercise-assignments/as-1"),
        json=_envelope(
            {
                "id": "as-1",
                "name": "HW 1",
                "maxPoints": 20,
                "secondDeadline": "2026-11-08T23:59:59Z",
                "isVisible": True,
                "unexpectedField": "ignored",
            }
        ),
    )
    with ReCodexClient(_config()) as client:
        assignment = client.get_assignment("as-1")
    assert isinstance(assignment, Assignment)
    assert assignment.id == "as-1"
    assert assignment.max_points == 20
    assert assignment.is_visible is True
    assert not hasattr(assignment, "unexpectedField")


def test_list_submissions_for_user_parses_models(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/exercise-assignments/as-1/users/u-1/solutions"),
        json=_envelope(
            [
                {
                    "id": "sol-1",
                    "authorId": "u-1",
                    "assignmentId": "as-1",
                    "actualPoints": 8,
                    "unexpected": 1,
                }
            ]
        ),
    )
    httpx_mock.add_response(
        url=_url("/v1/assignment-solutions/sol-1/submissions"),
        json=_envelope(
            [
                {"id": "sub-1", "submittedBy": "u-1", "points": 4.0, "junk": {"a": 1}},
                {"id": "sub-2", "submittedBy": "u-1", "submittedAt": "2026-10-01T10:00:00Z"},
            ]
        ),
    )
    with ReCodexClient(_config()) as client:
        submissions = client.list_submissions("as-1", user_id="u-1")
    assert all(isinstance(s, Submission) for s in submissions)
    assert [s.id for s in submissions] == ["sub-1", "sub-2"]
    assert submissions[0].points == 4.0
    assert submissions[1].submitted_at == "2026-10-01T10:00:00Z"
    assert not hasattr(submissions[0], "junk")


def test_list_submissions_without_user_covers_all_solutions(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/exercise-assignments/as-1/solutions"),
        json=_envelope(
            [
                {"id": "sol-1", "authorId": "u-1"},
                {"id": "sol-2", "authorId": "u-2", "unexpected": True},
            ]
        ),
    )
    httpx_mock.add_response(
        url=_url("/v1/assignment-solutions/sol-1/submissions"),
        json=_envelope([{"id": "sub-1"}]),
    )
    httpx_mock.add_response(
        url=_url("/v1/assignment-solutions/sol-2/submissions"),
        json=_envelope([{"id": "sub-2"}, {"id": "sub-3"}]),
    )
    with ReCodexClient(_config()) as client:
        submissions = client.list_submissions("as-1")
    assert [s.id for s in submissions] == ["sub-1", "sub-2", "sub-3"]


def test_get_submission_result_parses_model_and_ignores_extra_fields(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/assignment-solutions/submission/sub-1"),
        json=_envelope(
            {
                "id": "sub-1",
                "assignmentSolutionId": "sol-1",
                "evaluation": 42.5,
                "submittedAt": "2026-10-01T10:00:00Z",
                "submittedBy": "u-1",
                "isDebug": False,
                "failure": None,
                "unexpectedField": "ignored",
            }
        ),
    )
    with ReCodexClient(_config()) as client:
        result = client.get_submission_result("sub-1")
    assert isinstance(result, SubmissionResult)
    assert result.id == "sub-1"
    assert result.assignment_solution_id == "sol-1"
    assert result.evaluation == 42.5
    assert result.is_debug is False
    assert not hasattr(result, "unexpectedField")


def test_context_manager_closes_underlying_client(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"), json=_envelope({"id": "u-1"})
    )
    with ReCodexClient(_config()) as client:
        _ = client.get_user("u-1")
        assert not client._http.is_closed
    assert client._http.is_closed


def test_client_issues_only_get_and_exposes_no_write_methods(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=_url("/v1/instances"), json=_envelope([]))
    httpx_mock.add_response(
        url=_url("/v1/users/u-1"), json=_envelope({"id": "u-1"})
    )
    with ReCodexClient(_config()) as client:
        _ = client.list_instances()
        _ = client.get_user("u-1")
        for verb in ("post", "put", "patch", "delete", "request", "send"):
            assert not hasattr(client, verb)
    assert {request.method for request in httpx_mock.get_requests()} == {"GET"}
