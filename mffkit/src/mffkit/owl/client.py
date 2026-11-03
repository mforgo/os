"""Read-only Postal Owl web client.

The official OWL API (``/api/v2``) is teacher-only and course-scoped, so a
student's own points are only available in the web UI.  This client logs in
with a personal access key or an existing session cookie, then performs
GET-only requests against the same HTML pages a browser sees.

Contract: strictly read-only.  Requests are spaced by
``OwlConfig.min_interval`` and 429 responses are retried with backoff.
"""

from __future__ import annotations

import re
import time
from types import TracebackType
from urllib.parse import quote, urljoin, urlparse

import httpx

from .config import OwlConfig
from .errors import (
    OwlApiError,
    OwlAuthError,
    OwlConfigError,
    OwlNotFoundError,
    OwlRateLimitError,
)
from .models import OwlCoursePage, OwlCourseRef, OwlCourseSnapshot, OwlSnapshot, OwlTopicPage
from .parser import (
    logged_in_user,
    parse_course_page,
    parse_home,
    parse_login_form,
    parse_topic_page,
)

__all__ = ["OwlClient"]

_MONOTONIC = time.monotonic
_SLEEP = time.sleep

#: 429 is the only status OWL is known to ask clients to retry.
_RETRY_AFTER_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*$")


def _retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    match = _RETRY_AFTER_RE.match(value)
    if match is None:
        return None
    return max(0.0, float(match.group(1)))


def _safe_body(response: httpx.Response) -> object | None:
    text = response.text
    if not text:
        return None
    return text[:2000]


class OwlClient:
    """Read-only client for the Postal Owl web UI.

    Usage::

        config = OwlConfig.from_env()
        with OwlClient(config) as client:
            snapshot = client.fetch_snapshot()
    """

    def __init__(
        self,
        config: OwlConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config if config is not None else OwlConfig.from_env()
        self._http = httpx.Client(
            timeout=self.config.timeout,
            follow_redirects=True,
            transport=transport,
            headers={
                "User-Agent": "mffkit-owl/0.1 (+personal Academic OS)",
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en",
            },
        )
        if self.config.session_cookie:
            host = urlparse(self.config.base_url).hostname
            if host:
                self._http.cookies.set(
                    self.config.cookie_name,
                    self.config.session_cookie,
                    domain=host,
                )
        self._user: str | None = None
        self._home_html: str | None = None
        self._last_request_at: float | None = None
        self.request_count = 0

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> OwlClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def authenticated_user(self) -> str | None:
        return self._user

    # -- public read API ---------------------------------------------------

    def login(self) -> str:
        """Authenticate and return the OWL display name.

        A valid session cookie is used first; when that fails and an access
        key is configured, the key login form is submitted (CSRF included).
        """
        if self._user is not None:
            return self._user

        response = self._request("GET", self._home_url())
        user = logged_in_user(response.text)
        if user is not None:
            self._user = user
            self._home_html = response.text
            return user

        if self.config.access_key:
            form = parse_login_form(response.text)
            if form is None:
                raise OwlAuthError("OWL login page did not contain an access-key form")
            action = urljoin(str(response.url), form.action)
            data = {"csrf_token": form.csrf_token, "key": self.config.access_key}
            if form.next is not None:
                data["next"] = form.next
            submitted = self._request("POST", action, data=data)
            user = logged_in_user(submitted.text)
            if user is None:
                raise OwlAuthError("OWL rejected the access key")
            self._user = user
            self._home_html = submitted.text
            return user

        if self.config.session_cookie:
            raise OwlAuthError(
                "OWL session cookie is not valid (expired?); log in again and "
                "copy a fresh `session` cookie"
            )
        raise OwlConfigError(
            "OWL credentials are not configured. Set OWL_ACCESS_KEY or "
            "OWL_SESSION_COOKIE in the API environment."
        )

    def list_courses(self) -> tuple[OwlCourseRef, ...]:
        """Courses visible to the authenticated user, grouped by semester."""
        self.login()
        if self._home_html is None:
            self._home_html = self._get_page("/")
        return parse_home(self._home_html, base_url=self.config.base_url)

    def get_course(self, sident: str, cident: str) -> OwlCoursePage:
        """Fetch and parse ``/c/<sident>/<cident>/``."""
        self.login()
        html = self._get_page(f"/c/{quote(sident, safe='')}/{quote(cident, safe='')}/")
        return parse_course_page(
            html, sident=sident, cident=cident, base_url=self.config.base_url
        )

    def get_topic(self, sident: str, cident: str, tident: str) -> OwlTopicPage:
        """Fetch and parse ``/c/<sident>/<cident>/<tident>/``."""
        self.login()
        html = self._get_page(
            f"/c/{quote(sident, safe='')}/{quote(cident, safe='')}/"
            f"{quote(tident, safe='')}/"
        )
        return parse_topic_page(
            html,
            sident=sident,
            cident=cident,
            tident=tident,
            base_url=self.config.base_url,
        )

    def fetch_snapshot(self, *, include_posts: bool = True) -> OwlSnapshot:
        """Fetch every visible course, its topics and (optionally) threads.

        Links are followed from the home page rather than rebuilt, so archived
        courses served as static trees still work.  A single deleted course or
        topic (404) is skipped; if *every* course is missing, the 404 is raised
        so a broken layout/credential cannot masquerade as an empty account.
        Requests are sequential and rate-spaced — OWL is a small service.
        """
        courses: list[OwlCourseSnapshot] = []
        missing = 0
        last_missing: OwlNotFoundError | None = None
        for ref in self.list_courses():
            self.login()
            try:
                html = self._get_page_url(ref.url)
            except OwlNotFoundError as exc:
                missing += 1
                last_missing = exc
                continue
            page = parse_course_page(
                html,
                sident=ref.sident,
                cident=ref.cident,
                base_url=self.config.base_url,
            )
            # The course index page does not repeat the semester/teacher link
            # metadata; carry it over from the home page entry.
            page = page.model_copy(
                update={"semester": ref.semester, "is_teacher": ref.is_teacher}
            )
            topics: list[OwlTopicPage] = []
            if include_posts:
                for entry in page.topics:
                    try:
                        thread_html = self._get_page_url(entry.url)
                    except OwlNotFoundError:
                        continue
                    topics.append(
                        parse_topic_page(
                            thread_html,
                            sident=ref.sident,
                            cident=ref.cident,
                            tident=entry.tident,
                            base_url=self.config.base_url,
                        )
                    )
            courses.append(OwlCourseSnapshot(course=page, topics=tuple(topics)))

        if not courses and missing:
            assert last_missing is not None
            raise last_missing
        return OwlSnapshot(
            courses=tuple(courses),
            fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )

    # -- transport ---------------------------------------------------------

    def _home_url(self) -> str:
        return self.config.base_url.rstrip("/") + "/"

    def _url(self, path: str) -> str:
        return urljoin(self.config.base_url.rstrip("/") + "/", path.lstrip("/"))

    def _get_page(self, path: str) -> str:
        return self._get_page_url(self._url(path))

    def _get_page_url(self, url: str) -> str:
        response = self._request("GET", url)
        if logged_in_user(response.text) is None:
            raise OwlAuthError(
                "OWL redirected to the login page mid-sync; re-authenticate"
            )
        return response.text

    def _throttle(self) -> None:
        if self._last_request_at is None:
            return
        remaining = self.config.min_interval - (_MONOTONIC() - self._last_request_at)
        if remaining > 0:
            _SLEEP(remaining)

    def _request(self, method: str, url: str, **kwargs: object) -> httpx.Response:
        attempt = 0
        while True:
            self._throttle()
            self._last_request_at = _MONOTONIC()
            self.request_count += 1
            response = self._http.request(method, url, **kwargs)  # type: ignore[arg-type]
            if response.status_code != 429:
                break
            server_delay = _retry_after(response.headers.get("Retry-After"))
            if attempt >= self.config.max_retries:
                raise OwlRateLimitError(
                    f"Rate limited on {method} {url} after {attempt} retries",
                    body=_safe_body(response),
                    retry_after=server_delay,
                )
            delay = (
                server_delay
                if server_delay is not None
                else self.config.backoff_base * (2**attempt)
            )
            if delay > 0:
                _SLEEP(delay)
            attempt += 1

        status = response.status_code
        if status in (401, 403):
            raise OwlAuthError(
                f"HTTP {status} for {method} {url}",
                status_code=status,
                body=_safe_body(response),
            )
        if status == 404:
            raise OwlNotFoundError(
                f"HTTP 404 for {method} {url}",
                status_code=status,
                body=_safe_body(response),
            )
        if status >= 400:
            raise OwlApiError(
                f"HTTP {status} for {method} {url}",
                status_code=status,
                body=_safe_body(response),
            )
        return response
