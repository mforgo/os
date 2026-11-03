"""Tests for the read-only Postal Owl web client (``httpx.MockTransport``).

No network and no ``pytest_httpx`` dependency: every test installs a small
handler on :class:`httpx.MockTransport`.  Covered: access-key login (CSRF
and form target), session-cookie auth, rejected credentials, missing
credentials, an expired session mid-sync, 404 mapping, 429 retry/exhaustion,
rate limiting, and end-to-end snapshot assembly from the HTML fixtures.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

import mffkit.owl.client as client_module
from mffkit.owl import (
    OwlApiError,
    OwlAuthError,
    OwlClient,
    OwlConfig,
    OwlConfigError,
    OwlNotFoundError,
    OwlRateLimitError,
)

FIXTURES = Path(__file__).parent / "fixtures" / "owl"
BASE = "https://owl.test"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def config(**overrides: object) -> OwlConfig:
    values: dict[str, object] = {
        "access_key": "secret",
        "session_cookie": "",
        "base_url": BASE,
        "min_interval": 0.0,
        "backoff_base": 0.0,
        "max_retries": 2,
    }
    values.update(overrides)
    return OwlConfig(**values)  # type: ignore[arg-type]


def site(authenticated: bool = True) -> httpx.MockTransport:
    """Serve the HTML fixtures by URL shape."""
    home = fixture("home.html") if authenticated else fixture("login.html")
    login = fixture("login.html")
    course = fixture("course.html")
    topic = fixture("topic.html")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            body = request.content.decode()
            if "key=secret" not in body or "csrf_token=key-csrf-token" not in body:
                return httpx.Response(200, text=login)
            return httpx.Response(200, text=home)
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text=home)
        if path == "/ls2425/dm-mk/index.htm":
            # Archived courses are static trees, but still parse as a course page.
            return httpx.Response(200, text=course)
        if path.startswith("/c/"):
            parts = [part for part in path.strip("/").split("/") if part]
            if len(parts) == 3:
                return httpx.Response(200, text=course)
            if len(parts) == 4:
                return httpx.Response(200, text=topic)
        return httpx.Response(404, text="not found")

    return httpx.MockTransport(handler)


# -- authentication -------------------------------------------------------


def test_login_with_access_key_submits_csrf_form() -> None:
    posted: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posted.append(request.content)
            return httpx.Response(200, text=fixture("home.html"))
        return httpx.Response(200, text=fixture("login.html"))

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        assert client.login() == "Jan Novák"
        assert client.authenticated_user == "Jan Novák"
        assert client.request_count == 2
        # A second login is a no-op (no extra HTTP traffic).
        assert client.login() == "Jan Novák"
        assert client.request_count == 2

    assert posted
    body = posted[0].decode()
    assert "csrf_token=key-csrf-token" in body
    assert "key=secret" in body


def test_login_with_session_cookie_skips_form() -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("cookie"))
        return httpx.Response(200, text=fixture("home.html"))

    cfg = config(access_key="", session_cookie="cookie-value")
    with OwlClient(cfg, transport=httpx.MockTransport(handler)) as client:
        assert client.login() == "Jan Novák"
        assert client.request_count == 1
    assert seen and "session=cookie-value" in (seen[0] or "")


def test_login_rejects_bad_access_key() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text=fixture("login.html"))
    )
    with OwlClient(config(), transport=transport) as client:
        with pytest.raises(OwlAuthError, match="rejected the access key"):
            client.login()


def test_expired_session_cookie_reports_clearly() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text=fixture("login.html"))
    )
    cfg = config(access_key="", session_cookie="stale")
    with OwlClient(cfg, transport=transport) as client:
        with pytest.raises(OwlAuthError, match="session cookie is not valid"):
            client.login()


def test_missing_credentials_raise_config_error() -> None:
    cfg = config(access_key="", session_cookie="")
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, text=fixture("login.html"))
    )
    with OwlClient(cfg, transport=transport) as client:
        with pytest.raises(OwlConfigError, match="OWL_ACCESS_KEY"):
            client.login()


def test_session_expiring_mid_sync_is_an_auth_error() -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] <= 2:  # home + first course page
            return httpx.Response(200, text=fixture("home.html"))
        return httpx.Response(200, text=fixture("login.html"))

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(OwlAuthError, match="login page mid-sync"):
            client.fetch_snapshot()


# -- snapshot -------------------------------------------------------------


def test_fetch_snapshot_assembles_courses_topics_and_posts() -> None:
    with OwlClient(config(), transport=site()) as client:
        snapshot = client.fetch_snapshot()

    assert snapshot.fetched_at.endswith("Z")
    assert len(snapshot.courses) == 3
    course = snapshot.courses[0].course
    assert (course.sident, course.cident) == ("zs2526", "ads2-td")
    assert course.total_points == 9.5
    assert [topic.tident for topic in course.topics] == ["hw1", "hw2", "hw3"]

    threads = snapshot.courses[0].topics
    assert [thread.tident for thread in threads] == ["hw1", "hw2", "hw3"]
    assert threads[0].posts[0].points == 9.5
    # One home page + one page per course + one page per topic.
    assert client.request_count == 1 + 3 + 9


def test_fetch_snapshot_skips_a_missing_course() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text=fixture("home.html"))
        if path == "/c/zs2526/ads2-td/":
            return httpx.Response(404)
        if path.endswith("index.htm") or path.startswith("/c/"):
            return httpx.Response(200, text=fixture("course.html"))
        return httpx.Response(404)

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        snapshot = client.fetch_snapshot(include_posts=False)
    assert [(c.course.sident, c.course.cident) for c in snapshot.courses] == [
        ("zs2526", "nprg062"),
        ("ls2425", "dm-mk"),
    ]


def test_fetch_snapshot_raises_when_every_course_is_missing() -> None:
    home = (
        "<span id=headuser><a href='/'>Jan Novák</a></span>"
        '<h2>ZS</h2><ul><li><a href="/c/zs/missing/">Missing</a></li></ul>'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text=home)
        return httpx.Response(404)

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(OwlNotFoundError):
            client.fetch_snapshot()


def test_fetch_snapshot_can_skip_threads() -> None:
    with OwlClient(config(), transport=site()) as client:
        snapshot = client.fetch_snapshot(include_posts=False)
    assert all(course.topics == () for course in snapshot.courses)
    assert client.request_count == 1 + 3


def test_get_course_and_topic_parse_pages() -> None:
    with OwlClient(config(), transport=site()) as client:
        course = client.get_course("zs2526", "ads2-td")
        topic = client.get_topic("zs2526", "ads2-td", "hw1")
    assert course.name == "Algoritmy a datové struktury 2"
    assert topic.max_points == 10.0
    assert topic.posts[1].author == "Martin Mareš"


# -- HTTP error mapping ---------------------------------------------------


def test_missing_course_maps_to_not_found() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text=fixture("home.html"))
        return httpx.Response(404)

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(OwlNotFoundError):
            client.get_course("zs2526", "missing")


def test_server_error_maps_to_api_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text=fixture("home.html"))
        return httpx.Response(500, text="boom")

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(OwlApiError) as excinfo:
            client.get_course("zs2526", "ads2-td")
    assert excinfo.value.status_code == 500


def test_http_401_maps_to_auth_error() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(401))
    with OwlClient(config(), transport=transport) as client:
        with pytest.raises(OwlAuthError):
            client.login()


def test_429_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(client_module, "_SLEEP", sleeps.append)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        return httpx.Response(200, text=fixture("home.html"))

    with OwlClient(config(), transport=httpx.MockTransport(handler)) as client:
        assert client.login() == "Jan Novák"
    assert calls["count"] == 2
    assert sleeps == [1.5]


def test_429_exhaustion_raises_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client_module, "_SLEEP", lambda _delay: None)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, headers={"Retry-After": "0"})
    )
    with OwlClient(config(max_retries=1), transport=transport) as client:
        with pytest.raises(OwlRateLimitError) as excinfo:
            client.login()
    assert excinfo.value.retry_after == 0.0


def test_min_interval_spaces_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(client_module, "_SLEEP", sleeps.append)
    clock = {"now": 100.0}
    monkeypatch.setattr(client_module, "_MONOTONIC", lambda: clock["now"])

    def handler(request: httpx.Request) -> httpx.Response:
        clock["now"] += 0.1
        return httpx.Response(200, text=fixture("home.html"))

    with OwlClient(config(min_interval=0.5), transport=httpx.MockTransport(handler)) as client:
        client.login()
        client.get_course("zs2526", "ads2-td")

    assert sleeps and sleeps[0] == pytest.approx(0.4)


# -- config ---------------------------------------------------------------


def test_config_from_env_normalises_cookie_and_reports_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OWL_SESSION_COOKIE", "Cookie: theme=dark; session=abc123")
    monkeypatch.delenv("OWL_ACCESS_KEY", raising=False)
    cfg = OwlConfig.from_env()
    assert cfg.session_cookie == "abc123"
    assert cfg.auth_mode == "session_cookie"
    assert cfg.has_credentials is True


def test_config_from_env_prefers_access_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OWL_ACCESS_KEY", " aaa-bbb-ccc ")
    monkeypatch.setenv("OWL_SESSION_COOKIE", "session=stale")
    cfg = OwlConfig.from_env()
    assert cfg.access_key == "aaa-bbb-ccc"
    assert cfg.auth_mode == "access_key"


def test_config_does_not_leak_secrets_in_repr() -> None:
    cfg = config(session_cookie="top-secret-cookie")
    assert "top-secret-cookie" not in repr(cfg)
    assert "secret" not in repr(config())
