"""Tests for the read-only Postal Owl integration.

Covers the grades.db snapshot store (:mod:`app.owl`), the OWL tables added by
migration v4, ``GET /api/v1/mff/owl`` (stored read model + credential state)
and ``POST /api/v1/mff/owl`` (credential gate, stubbed success, and honest
upstream failure mapping).  No test touches the network: the only OWL client
used is a stub installed with ``monkeypatch``.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import httpx
import pytest
from flask import Flask

from app import create_app
from app.db import get_db, init_db
from app.owl import overview, record_failed_run, upsert_snapshot
from mffkit.owl.errors import OwlAuthError, OwlApiError
from mffkit.owl.models import (
    OwlCoursePage,
    OwlCourseSnapshot,
    OwlPost,
    OwlSnapshot,
    OwlTopicEntry,
    OwlTopicPage,
)


def _snapshot() -> OwlSnapshot:
    entry_one = OwlTopicEntry(
        tident="hw1",
        title="Homework 1",
        url="https://owl.test/c/zs2526/ads2-td/hw1/",
        deadline="2025-10-10T23:59",
        deadline_raw="2025-10-10 23:59 (in 2 days)",
        points=9.5,
        points_raw="9.5",
        max_points=10.0,
    )
    entry_two = OwlTopicEntry(
        tident="hw2",
        title="Homework 2",
        url="https://owl.test/c/zs2526/ads2-td/hw2/",
        points=1.0,
        points_raw="✔",
        max_points=1.0,
        binary=True,
    )
    course = OwlCoursePage(
        sident="zs2526",
        cident="ads2-td",
        name="Algoritmy a datové struktury 2",
        url="https://owl.test/c/zs2526/ads2-td/",
        topics=(entry_one, entry_two),
        total_points=10.5,
        total_max=11.0,
        pass_threshold=15.0,
    )
    thread = OwlTopicPage(
        sident="zs2526",
        cident="ads2-td",
        tident="hw1",
        title="Homework 1",
        url="https://owl.test/c/zs2526/ads2-td/hw1/",
        deadline="2025-10-10T23:59",
        deadline_raw="2025-10-10 23:59 (in 2 days)",
        max_points=10.0,
        posts=(
            OwlPost(
                post_key="101",
                author="Jan Novák",
                kind="student",
                posted_at="2025-10-01T12:00",
                posted_at_raw="2025-10-01 12:00",
                points=9.5,
                points_raw="Points: 9.5",
                comment="My solution",
            ),
            OwlPost(
                post_key="102",
                author="Martin Mareš",
                kind="teacher",
                posted_at="2025-10-02T08:15",
                posted_at_raw="2025-10-02 08:15",
                points=10.0,
                points_raw="Points: 10",
                comment="Nice work, +1 for clarity.",
            ),
        ),
    )
    second = OwlCoursePage(
        sident="ls2425",
        cident="dm-mk",
        name="Diskrétní matematika",
        url="https://owl.test/c/ls2425/dm-mk/",
        semester="Summer semester 2024/2025",
        topics=(),
        total_points=0.0,
        total_max=0.0,
    )
    return OwlSnapshot(
        courses=(
            OwlCourseSnapshot(course=course, topics=(thread,)),
            OwlCourseSnapshot(course=second),
        ),
        fetched_at="2026-01-01T00:00:00Z",
    )


def _app(tmp_path: Any) -> Flask:
    app = create_app({"TESTING": True, "DATA_DIR": str(tmp_path)})
    init_db(app)
    return app


def test_upsert_snapshot_persists_courses_topics_posts(tmp_path: Any) -> None:
    app = _app(tmp_path)
    with app.app_context():
        db = get_db("grades")
        counts = upsert_snapshot(db, _snapshot(), started_at="2026-01-01T00:00:00Z")
        assert counts == {"courses": 2, "topics": 2, "posts": 2}

        data = overview(db)
        assert data["counts"] == {"courses": 2, "topics": 2, "posts": 2}
        assert data["last_synced"] is not None
        assert data["last_run"]["status"] == "ok"

        course = next(item for item in data["courses"] if item["cident"] == "ads2-td")
        assert course["is_teacher"] is False
        assert course["total_points"] == 10.5
        assert [topic["tident"] for topic in course["topics"]] == ["hw1", "hw2"]
        assert course["topics"][1]["binary"] is True
        assert len(course["topics"][0]["posts"]) == 2
        assert course["topics"][0]["posts"][1]["comment"].startswith("Nice work")


def test_upsert_snapshot_is_idempotent_and_updates_scores(tmp_path: Any) -> None:
    app = _app(tmp_path)
    with app.app_context():
        db = get_db("grades")
        upsert_snapshot(db, _snapshot())

        updated = _snapshot()
        course = updated.courses[0].course.model_copy(update={"total_points": 11.0})
        updated = updated.model_copy(
            update={
                "courses": (
                    updated.courses[0].model_copy(update={"course": course}),
                    updated.courses[1],
                )
            }
        )
        counts = upsert_snapshot(db, updated)

        assert counts == {"courses": 2, "topics": 2, "posts": 2}
        rows = db.execute(
            "SELECT sident, cident, total_points FROM owl_courses WHERE cident = 'ads2-td'"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0]["total_points"] == 11.0
        assert db.execute("SELECT COUNT(*) FROM owl_topics").fetchone()[0] == 2
        assert db.execute("SELECT COUNT(*) FROM owl_posts").fetchone()[0] == 2


def test_topic_keeps_course_index_deadline_when_thread_omits_it(tmp_path: Any) -> None:
    """A topic page without a deadline must not erase the index deadline."""
    app = _app(tmp_path)
    snapshot = _snapshot()
    thread = snapshot.courses[0].topics[0].model_copy(
        update={"deadline": None, "deadline_raw": None}
    )
    snapshot = snapshot.model_copy(
        update={
            "courses": (
                snapshot.courses[0].model_copy(update={"topics": (thread,)}),
                snapshot.courses[1],
            )
        }
    )
    with app.app_context():
        db = get_db("grades")
        upsert_snapshot(db, snapshot)
        row = db.execute(
            "SELECT deadline, deadline_raw FROM owl_topics WHERE tident = 'hw1'"
        ).fetchone()
    assert row["deadline"] == "2025-10-10T23:59"
    assert row["deadline_raw"] == "2025-10-10 23:59 (in 2 days)"


def test_failed_run_keeps_last_successful_sync(tmp_path: Any) -> None:
    app = _app(tmp_path)
    with app.app_context():
        db = get_db("grades")
        upsert_snapshot(db, _snapshot())
        good = overview(db)["last_synced"]
        record_failed_run(db, "2026-01-02T00:00:00Z", "OWL rejected the access key")

        data = overview(db)
        assert data["last_synced"] == good
        assert data["last_run"]["status"] == "failed"
        assert "rejected" in data["last_run"]["error"]


# -- GET /mff/owl ---------------------------------------------------------


def test_get_owl_reports_unconfigured_credentials(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OWL_ACCESS_KEY", raising=False)
    monkeypatch.delenv("OWL_SESSION_COOKIE", raising=False)
    app = _app(tmp_path)
    response = app.test_client().get("/api/v1/mff/owl")
    assert response.status_code == 200
    data = response.get_json()
    assert data["configured"] is False
    assert data["auth_mode"] is None
    assert data["courses"] == []


def test_get_owl_returns_stored_snapshot(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWL_SESSION_COOKIE", "session=abc")
    monkeypatch.delenv("OWL_ACCESS_KEY", raising=False)
    app = _app(tmp_path)
    with app.app_context():
        upsert_snapshot(get_db("grades"), _snapshot())

    response = app.test_client().get("/api/v1/mff/owl")
    assert response.status_code == 200
    data = response.get_json()
    assert data["configured"] is True
    assert data["auth_mode"] == "session_cookie"
    assert data["counts"] == {"courses": 2, "topics": 2, "posts": 2}
    assert len(data["courses"]) == 2
    # No secret value is ever echoed back.
    assert "abc" not in str(data)


# -- POST /mff/owl --------------------------------------------------------


def test_post_owl_requires_credentials(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OWL_ACCESS_KEY", raising=False)
    monkeypatch.delenv("OWL_SESSION_COOKIE", raising=False)
    app = _app(tmp_path)
    response = app.test_client().post("/api/v1/mff/owl", json={})
    assert response.status_code == 401
    assert "OWL_ACCESS_KEY" in response.get_json()["error"]["message"]


class _StubClient:
    snapshot = _snapshot()
    error: Exception | None = None

    def __init__(self, config: Any) -> None:
        self.config = config
        self.snapshot_requests = 0

    def __enter__(self) -> "_StubClient":
        return self

    def __exit__(self, *exc: object) -> bool:
        return False

    def fetch_snapshot(self, *, include_posts: bool = True) -> OwlSnapshot:
        self.snapshot_requests += 1
        if self.error is not None:
            raise self.error
        return self.snapshot


def _install_stub(monkeypatch: pytest.MonkeyPatch, error: Exception | None) -> None:
    import mffkit.owl as owl_module

    class Stub(_StubClient):
        def __init__(self, config: Any) -> None:
            super().__init__(config)
            self.error = error

    monkeypatch.setattr(owl_module, "OwlClient", Stub)


def test_post_owl_syncs_with_stubbed_client(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWL_ACCESS_KEY", "uid-cid-key")
    monkeypatch.delenv("OWL_SESSION_COOKIE", raising=False)
    _install_stub(monkeypatch, None)
    app = _app(tmp_path)

    response = app.test_client().post("/api/v1/mff/owl", json={})
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["synced"] == {"courses": 2, "topics": 2, "posts": 2}
    assert data["job_id"]

    stored = app.test_client().get("/api/v1/mff/owl").get_json()
    assert stored["counts"] == {"courses": 2, "topics": 2, "posts": 2}
    assert stored["last_run"]["status"] == "ok"


def test_post_owl_maps_auth_failure_to_401(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWL_ACCESS_KEY", "bad-key")
    _install_stub(monkeypatch, OwlAuthError("OWL rejected the access key"))
    app = _app(tmp_path)

    response = app.test_client().post("/api/v1/mff/owl", json={})
    assert response.status_code == 401
    assert "rejected" in response.get_json()["error"]["message"]

    stored = app.test_client().get("/api/v1/mff/owl").get_json()
    assert stored["last_run"]["status"] == "failed"
    assert stored["courses"] == []


def test_post_owl_maps_upstream_error_to_502(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWL_ACCESS_KEY", "uid-cid-key")
    _install_stub(monkeypatch, OwlApiError("HTTP 500", status_code=500))
    app = _app(tmp_path)

    response = app.test_client().post("/api/v1/mff/owl", json={})
    assert response.status_code == 502
    assert "OWL returned an error" in response.get_json()["error"]["message"]


def test_post_owl_maps_unreachable_host_to_503(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWL_ACCESS_KEY", "uid-cid-key")
    _install_stub(monkeypatch, httpx.ConnectError("connection refused"))
    app = _app(tmp_path)

    response = app.test_client().post("/api/v1/mff/owl", json={})
    assert response.status_code == 503
    assert "unreachable" in response.get_json()["error"]["message"]


def test_owl_sync_tables_have_unique_keys(tmp_path: Any) -> None:
    app = _app(tmp_path)
    with app.app_context():
        db: sqlite3.Connection = get_db("grades")
        indexes = {
            row["name"]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index'"
            ).fetchall()
        }
    assert {"ux_owl_courses", "ux_owl_topics", "ux_owl_posts"} <= indexes
