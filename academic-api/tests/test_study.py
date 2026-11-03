"""Study-overview API tests (design/03 §3.3.4, design/05 §5.3)."""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.db import get_db
from app.study import service
from app.study.seed import seed_default_courses
from mffkit.courses import config as course_config


@pytest.fixture(autouse=True)
def _seed_default_courses(app: Flask) -> None:
    """Study tests assume the personal course set; the app boots empty."""
    with app.app_context():
        seed_default_courses(get_db("grades"))


def _course_id(app: Flask, code: str) -> int:
    with app.app_context():
        row = get_db("grades").execute(
            "SELECT id FROM courses WHERE code = ?", (code,)
        ).fetchone()
    assert row is not None
    return int(row["id"])


def _course(payload: dict[str, Any], code: str) -> dict[str, Any]:
    return next(course for course in payload["courses"] if course["code"] == code)


def _component(course: dict[str, Any], name: str) -> dict[str, Any]:
    return next(comp for comp in course["components"] if comp["component"] == name)


def _add_assignment(
    app: Flask,
    course_id: int,
    title: str,
    due_at: str | None,
    max_points: float,
    *,
    is_demo: int = 0,
    is_bonus: int = 0,
) -> int:
    with app.app_context():
        db = get_db("grades")
        cur = db.execute(
            "INSERT INTO assignments "
            "(course_id, recodex_id, title, due_at, max_points, is_bonus, is_demo, source) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'recodex')",
            (course_id, title, title, due_at, max_points, is_bonus, is_demo),
        )
        db.commit()
        assignment_id = cur.lastrowid
    assert assignment_id is not None
    return int(assignment_id)


def _add_submission(
    app: Flask,
    assignment_id: int,
    recodex_id: str,
    points: float,
    tests_passed: int,
    tests_total: int,
    *,
    bonus_points: float | None = None,
    verdict: str = "OK",
) -> None:
    with app.app_context():
        db = get_db("grades")
        db.execute(
            "INSERT INTO submissions_recodex "
            "(assignment_id, recodex_id, submitted_at, points_awarded, points_total, "
            "bonus_points, tests_total, tests_passed, verdict, source) "
            "VALUES (?, ?, '2026-10-20T10:00:00Z', ?, ?, ?, ?, ?, ?, 'recodex')",
            (
                assignment_id,
                recodex_id,
                points,
                tests_total,
                bonus_points,
                tests_total,
                tests_passed,
                verdict,
            ),
        )
        db.commit()


def _add_entry(app: Flask, course_id: int, kind: str, **fields: Any) -> int:
    with app.app_context():
        db = get_db("grades")
        cur = db.execute(
            "INSERT INTO study_entries "
            "(course_id, kind, name, score, max_score, passed, occurred_at, note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                course_id,
                kind,
                fields.get("name"),
                fields.get("score"),
                fields.get("max_score"),
                fields.get("passed"),
                fields.get("occurred_at"),
                fields.get("note"),
            ),
        )
        db.commit()
        entry_id = cur.lastrowid
    assert entry_id is not None
    return int(entry_id)


def _add_grade(
    app: Flask,
    course_code: str,
    *,
    semester: str | None = None,
    control_type: str = "exam",
    grade_value: Any = None,
    credits: float = 0.0,
    recognized: int = 0,
    attempt: int | None = None,
    passed: int | None = None,
    course_name: str | None = None,
    source: str = "manual",
    checksum: str = "checksum",
    imported_at: str = "2026-10-01T00:00:00Z",
    parsed_at: str = "2026-10-01T00:00:00Z",
) -> int:
    with app.app_context():
        db = get_db("grades")
        cur = db.execute(
            "INSERT INTO sis_grades "
            "(course_code, course_name, semester, control_type, grade_value, "
            "credits, recognized, attempt, passed, imported_at, source, checksum, "
            "parsed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                course_code,
                course_name,
                semester,
                control_type,
                grade_value,
                credits,
                recognized,
                attempt,
                passed,
                imported_at,
                source,
                checksum,
                parsed_at,
            ),
        )
        db.commit()
        grade_id = cur.lastrowid
    assert grade_id is not None
    return int(grade_id)


class _FakePointsResult:
    def __init__(
        self,
        points: float,
        max_points: float,
        detail: dict[str, Any],
        checksum: str,
        source: str,
    ) -> None:
        self.points = points
        self.max_points = max_points
        self.detail = detail
        self.checksum = checksum
        self.source = source


def _install_fake_courses(
    monkeypatch: pytest.MonkeyPatch,
    *,
    gsheet: Any,
    pdf: Any,
) -> list[tuple[Any, ...]]:
    calls: list[tuple[Any, ...]] = []
    package = types.ModuleType("mffkit.courses")
    setattr(package, "__path__", [])
    config = types.ModuleType("mffkit.courses.config")
    config.LINEAR_ALGEBRA_SHEET_URL = "https://example.test/la.csv"
    config.DISCRETE_MATHS_PDF_URL = "https://example.test/dm.pdf"
    config.STUDY_IDENTITY = "mforgo"
    sources = types.ModuleType("mffkit.courses.sources")

    def fetch_gsheet_points(
        url: str,
        identity: str,
        *,
        drop_worst: int = 2,
        series_max: int = 10,
    ) -> Any:
        calls.append(("gsheet", url, identity, drop_worst, series_max))
        return gsheet()

    def fetch_pdf_points(url: str, identity: str, *, timeout: float = 20.0) -> Any:
        calls.append(("pdf", url, identity, timeout))
        return pdf()

    sources.fetch_gsheet_points = fetch_gsheet_points
    sources.fetch_pdf_points = fetch_pdf_points
    package.config = config
    package.sources = sources

    monkeypatch.setitem(sys.modules, "mffkit.courses", package)
    monkeypatch.setitem(sys.modules, "mffkit.courses.config", config)
    monkeypatch.setitem(sys.modules, "mffkit.courses.sources", sources)
    return calls


def test_seed_is_idempotent_and_preserves_edits(app: Flask) -> None:
    """Re-running the seed never duplicates courses or clobbers thresholds."""
    with app.app_context():
        conn = get_db("grades")
        before = conn.execute("SELECT COUNT(*) AS n FROM courses").fetchone()["n"]
        conn.execute(
            "UPDATE course_requirements SET target = 99 "
            "WHERE course_id = (SELECT id FROM courses WHERE code = 'LA') "
            "AND component = 'points' AND rule_version = '2026-27'"
        )
        conn.commit()

        seed_default_courses(conn)

        after = conn.execute("SELECT COUNT(*) AS n FROM courses").fetchone()["n"]
        target = conn.execute(
            "SELECT target FROM course_requirements "
            "WHERE course_id = (SELECT id FROM courses WHERE code = 'LA') "
            "AND component = 'points' AND rule_version = '2026-27'"
        ).fetchone()["target"]
    assert before == after == 6
    assert target == 99


def test_overview_returns_seeded_courses(api_client: FlaskClient) -> None:
    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None
    assert payload["generated_at"].endswith("Z")
    codes = {course["code"] for course in payload["courses"]}
    assert codes == {"NMIN111", "LA", "DM", "MA1", "ENG", "JUDO"}

    programming = _course(payload, "NMIN111")
    assert programming["source"] == "recodex"
    assert programming["exam_required"] is True
    assert programming["status"] == "at_risk"
    points = _component(programming, "points")
    assert points["required"] == 70
    assert points["current"] == 0
    assert points["status"] == "at_risk"
    assert _component(programming, "assignments_passed")["required"] == 3
    assert programming["assignments"] == []
    assert programming["refreshed_at"] is None
    assert programming["detail"] == {}

    linear_algebra = _course(payload, "LA")
    la_points = _component(linear_algebra, "points")
    assert la_points["status"] == "unknown"
    assert la_points["detail"] == {"message": "refresh required"}
    assert linear_algebra["status"] == "unknown"


def test_recodex_points_use_best_submission_and_exclude_demo(
    app: Flask, api_client: FlaskClient
) -> None:
    course_id = _course_id(app, "NMIN111")
    real_ids = [
        _add_assignment(app, course_id, f"Real {index}", f"2026-10-0{index}", 10)
        for index in range(1, 5)
    ]
    demo_id = _add_assignment(
        app, course_id, "Demo", "2026-09-30", 1, is_demo=1
    )

    _add_submission(app, real_ids[0], "s-1a", 8, 2, 5)
    _add_submission(app, real_ids[0], "s-1b", 10, 5, 5)
    for index, assignment_id in enumerate(real_ids[1:], start=2):
        _add_submission(app, assignment_id, f"s-{index}", 10, 5, 5)
    _add_submission(app, demo_id, "s-demo", 1, 1, 1)

    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None
    course = _course(payload, "NMIN111")

    points = _component(course, "points")
    assert points["current"] == 40
    assert points["maximum"] == 40
    assert points["status"] == "at_risk"

    passed = _component(course, "assignments_passed")
    assert passed["current"] == 4
    assert passed["required"] == 3
    assert passed["status"] == "ok"

    assert len(course["assignments"]) == 5
    assert [item["title"] for item in course["assignments"]] == [
        "Demo",
        "Real 1",
        "Real 2",
        "Real 3",
        "Real 4",
    ]
    best = course["assignments"][1]
    assert best["points"] == 10
    assert best["tests_passed"] == 5
    assert best["status"] == "ok"
    assert course["assignments"][0]["status"] == "ok"
    assert course["status"] == "at_risk"


def test_recodex_bonus_points_raise_current_but_not_maximum(
    app: Flask, api_client: FlaskClient
) -> None:
    """10+1 on four of five 10-point tasks totals 54/50, not 50/50."""
    course_id = _course_id(app, "NMIN111")
    assignment_ids = [
        _add_assignment(app, course_id, f"Real {index}", f"2026-10-0{index}", 10)
        for index in range(1, 6)
    ]
    for index, assignment_id in enumerate(assignment_ids, start=1):
        _add_submission(
            app,
            assignment_id,
            f"s-{index}",
            10,
            5,
            5,
            bonus_points=1 if index <= 4 else None,
        )

    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None
    course = _course(payload, "NMIN111")

    points = _component(course, "points")
    assert points["current"] == 54
    assert points["maximum"] == 50

    first = course["assignments"][0]
    assert first["points"] == 10
    assert first["bonus_points"] == 1
    assert first["total_points"] == 11
    assert first["status"] == "ok"


def test_external_course_reads_cached_progress(
    app: Flask, api_client: FlaskClient
) -> None:
    course_id = _course_id(app, "DM")
    with app.app_context():
        db = get_db("grades")
        db.execute(
            "INSERT INTO course_progress "
            "(course_id, component, current, required, maximum, status, detail_json, "
            "source, checksum, fetched_at) "
            "VALUES (?, 'points', 24, 70, 160, 'unknown', ?, 'pdf', 'abc', ?)",
            (course_id, '{"series": 24}', "2026-10-20T10:00:00Z"),
        )
        db.commit()

    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None
    course = _course(payload, "DM")
    points = _component(course, "points")
    assert points["current"] == 24
    assert points["required"] == 70
    assert points["maximum"] == 160
    assert points["status"] == "at_risk"
    assert points["detail"] == {"series": 24}
    assert course["refreshed_at"] == "2026-10-20T10:00:00Z"


def test_manual_assessment_exam_and_attendance_statuses(
    app: Flask, api_client: FlaskClient
) -> None:
    ma1 = _course_id(app, "MA1")
    _add_entry(app, ma1, "assessment", name="Test 1", passed=1)
    _add_entry(app, ma1, "assessment", name="Test 2", passed=1)
    _add_entry(app, ma1, "exam", name="Oral", passed=1)

    judo = _course_id(app, "JUDO")
    for index in range(4):
        _add_entry(app, judo, "absence", name=f"Absence {index}")

    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None

    analysis = _course(payload, "MA1")
    assert _component(analysis, "assessment")["current"] == 2
    assert _component(analysis, "assessment")["status"] == "ok"
    assert _component(analysis, "exam")["status"] == "ok"
    assert analysis["status"] == "ok"

    judo_course = _course(payload, "JUDO")
    attendance = _component(judo_course, "attendance")
    assert attendance["current"] == 4
    assert attendance["required"] == 3
    assert attendance["maximum"] == 6
    assert attendance["status"] == "at_risk"

    _add_entry(app, judo, "absence", name="Absence 5")
    _add_entry(app, judo, "absence", name="Absence 6")
    _add_entry(app, judo, "absence", name="Absence 7")

    failed_payload = api_client.get("/study").get_json()
    assert failed_payload is not None
    failed_attendance = _component(_course(failed_payload, "JUDO"), "attendance")
    assert failed_attendance["current"] == 7
    assert failed_attendance["status"] == "failed"
    assert _course(failed_payload, "JUDO")["status"] == "failed"


def test_entry_create_and_delete(
    app: Flask, api_client: FlaskClient
) -> None:
    course_id = _course_id(app, "MA1")
    response = api_client.post(
        f"/study/courses/{course_id}/entries",
        json={
            "kind": "assessment",
            "name": "Midterm",
            "score": 8,
            "max_score": 10,
            "passed": True,
            "occurred_at": "2026-10-21T12:00:00Z",
            "note": "good",
        },
    )
    assert response.status_code == 201
    entry = response.get_json()
    assert entry is not None
    assert entry["course_id"] == course_id
    assert entry["kind"] == "assessment"
    assert entry["passed"] is True
    assert entry["score"] == 8

    overview = api_client.get("/study").get_json()
    assert overview is not None
    assert _component(_course(overview, "MA1"), "assessment")["current"] == 1

    invalid_kind = api_client.post(
        f"/study/courses/{course_id}/entries", json={"kind": "nonsense"}
    )
    assert invalid_kind.status_code == 400
    assert invalid_kind.get_json()["error"]["code"] == "validation_error"

    missing_course = api_client.post(
        "/study/courses/99999/entries", json={"kind": "assessment"}
    )
    assert missing_course.status_code == 404

    deleted = api_client.delete(f"/study/entries/{entry['id']}")
    assert deleted.status_code == 204
    assert api_client.delete(f"/study/entries/{entry['id']}").status_code == 404


def test_requirements_upsert_and_validation(
    app: Flask, api_client: FlaskClient
) -> None:
    course_id = _course_id(app, "LA")
    response = api_client.put(
        f"/study/courses/{course_id}/requirements",
        json={
            "requirements": [
                {
                    "component": "points",
                    "target": 80,
                    "config": {"drop_worst": 1, "series_max": 10},
                }
            ]
        },
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body is not None
    assert body["requirements"][0]["component"] == "points"
    assert body["requirements"][0]["target"] == 80
    assert body["requirements"][0]["rule_version"] == "2026-27"

    overview = api_client.get("/study").get_json()
    assert overview is not None
    assert _component(_course(overview, "LA"), "points")["required"] == 80

    bad_component = api_client.put(
        f"/study/courses/{course_id}/requirements",
        json={"requirements": [{"component": "nope", "target": 1, "config": {}}]},
    )
    assert bad_component.status_code == 400

    missing_course = api_client.put(
        "/study/courses/99999/requirements",
        json={"requirements": []},
    )
    assert missing_course.status_code == 404

    with app.app_context():
        db = get_db("grades")
        cur = db.execute(
            "INSERT INTO courses (code, name, semester, source) "
            "VALUES ('TEST', 'Test', NULL, 'manual')"
        )
        db.commit()
        new_course_id = cur.lastrowid
    assert new_course_id is not None
    created = api_client.put(
        f"/study/courses/{new_course_id}/requirements",
        json={
            "requirements": [
                {"component": "assessment", "target": 2, "config": {}}
            ]
        },
    )
    assert created.status_code == 200
    assert created.get_json()["requirements"][0]["rule_version"] == "2026-27"


def test_refresh_pulls_both_external_sources(
    app: Flask, api_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _install_fake_courses(
        monkeypatch,
        gsheet=lambda: _FakePointsResult(
            55, 100, {"row": 7}, "checksum-la", "gsheet"
        ),
        pdf=lambda: _FakePointsResult(
            24, 160, {"series": 3}, "checksum-dm", "pdf"
        ),
    )

    response = api_client.post("/study/refresh")
    assert response.status_code == 200
    body = response.get_json()
    assert body is not None
    assert body["status"] == "ok"
    assert body["errors"] == []
    assert len(body["courses"]) == 6
    assert all(item["status"] == "ok" for item in body["courses"])

    assert ("gsheet", "https://example.test/la.csv", "mforgo", 2, 10) in calls
    assert ("pdf", "https://example.test/dm.pdf", "mforgo", 20.0) in calls

    with app.app_context():
        db = get_db("grades")
        la = db.execute(
            "SELECT p.* FROM course_progress p JOIN courses c ON c.id = p.course_id "
            "WHERE c.code = 'LA' AND p.component = 'points'"
        ).fetchone()
        dm = db.execute(
            "SELECT p.* FROM course_progress p JOIN courses c ON c.id = p.course_id "
            "WHERE c.code = 'DM' AND p.component = 'points'"
        ).fetchone()
    assert la is not None and dm is not None
    assert la["current"] == 55
    assert la["required"] == 70
    assert la["maximum"] == 100
    assert la["checksum"] == "checksum-la"
    assert la["fetched_at"].endswith("Z")
    assert dm["current"] == 24
    assert dm["maximum"] == 160

    overview = api_client.get("/study").get_json()
    assert overview is not None
    la_points = _component(_course(overview, "LA"), "points")
    assert la_points["current"] == 55
    assert la_points["status"] == "at_risk"


def test_refresh_reports_partial_failure_without_500(
    app: Flask, api_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_gsheet() -> Any:
        raise RuntimeError("sheet unavailable")

    _install_fake_courses(
        monkeypatch,
        gsheet=failing_gsheet,
        pdf=lambda: _FakePointsResult(24, 160, {}, "checksum-dm", "pdf"),
    )

    response = api_client.post("/study/refresh")
    assert response.status_code == 200
    body = response.get_json()
    assert body is not None
    assert body["status"] == "partial"
    assert len(body["errors"]) == 1
    assert "LA" in body["errors"][0]
    la = next(item for item in body["courses"] if item["source"] == "gsheet")
    assert la["status"] == "error"
    assert la["message"] == "sheet unavailable"

    with app.app_context():
        db = get_db("grades")
        row = db.execute(
            "SELECT p.* FROM course_progress p JOIN courses c ON c.id = p.course_id "
            "WHERE c.code = 'LA' AND p.component = 'points'"
        ).fetchone()
    assert row is None


def test_refresh_reports_error_when_every_source_fails(
    app: Flask, api_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> Any:
        raise RuntimeError("offline")

    _install_fake_courses(monkeypatch, gsheet=fail, pdf=fail)
    response = api_client.post("/study/refresh")
    assert response.status_code == 200
    body = response.get_json()
    assert body is not None
    assert body["status"] == "error"
    assert len(body["errors"]) == 2


def test_overview_summary_and_grades_empty(api_client: FlaskClient) -> None:
    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None
    assert payload["summary"] == {
        "credits_earned": 0,
        "credits_attempted": 0,
        "weighted_average": None,
        "graded_courses": 0,
        "failed_courses": 0,
        "recognized_courses": 0,
    }
    assert payload["grades"] == []
    assert len(payload["courses"]) == 6


def test_overview_summary_and_grades_mixed(
    app: Flask, api_client: FlaskClient
) -> None:
    _add_grade(
        app,
        "PROG1",
        semester="2024-25 ZS",
        grade_value=2,
        credits=6,
        attempt=2,
        passed=1,
    )
    _add_grade(
        app,
        "MATH1",
        semester="2025-26 LS",
        course_name="Mathematics",
        grade_value=1,
        credits=6,
        attempt=1,
        passed=1,
    )
    _add_grade(
        app,
        "FAIL1",
        semester=None,
        grade_value=4,
        credits=2,
        attempt=1,
        passed=0,
    )
    _add_grade(
        app,
        "NONNUM",
        semester="2025-26 ZS",
        grade_value="B",
        credits=2,
        attempt=1,
        passed=1,
    )
    _add_grade(
        app,
        "PROG1",
        semester="2024-25 ZS",
        control_type="",
        grade_value=None,
        credits=6,
        attempt=1,
        passed=0,
    )
    _add_grade(
        app,
        "RECOG",
        semester="2025-26 LS",
        grade_value="A",
        credits=3,
        recognized=1,
        attempt=1,
        passed=1,
    )
    _add_grade(
        app,
        "NUMSTR",
        semester="2025-26 ZS",
        grade_value="3",
        credits=2,
        attempt=1,
        passed=1,
    )
    _add_grade(
        app,
        "",
        semester="2025-26 ZS",
        grade_value="N/A",
        credits=10,
        attempt=1,
        passed=1,
    )

    response = api_client.get("/study")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload is not None

    assert payload["summary"] == {
        "credits_earned": 19,
        "credits_attempted": 21,
        "weighted_average": 2,
        "graded_courses": 4,
        "failed_courses": 1,
        "recognized_courses": 1,
    }

    grades = payload["grades"]
    assert [(grade["course_code"], grade["id"]) for grade in grades] == [
        ("", 8),
        ("NONNUM", 4),
        ("NUMSTR", 7),
        ("MATH1", 2),
        ("RECOG", 6),
        ("PROG1", 1),
        ("PROG1", 5),
        ("FAIL1", 3),
    ]

    by_id = {grade["id"]: grade for grade in grades}
    math = by_id[2]
    assert math["course_name"] == "Mathematics"
    assert math["semester"] == "2025-26 LS"
    assert math["control_type"] == "exam"
    assert math["grade_value"] == 1
    assert math["credits"] == 6
    assert math["recognized"] is False
    assert math["passed"] is True
    assert math["attempt"] == 1
    assert math["source"] == "manual"
    assert math["checksum"] == "checksum"
    assert math["imported_at"] == "2026-10-01T00:00:00Z"
    assert math["parsed_at"] == "2026-10-01T00:00:00Z"
    assert isinstance(math["id"], int)

    assert by_id[7]["grade_value"] == 3
    assert by_id[4]["grade_value"] == "B"
    assert by_id[6]["recognized"] is True
    assert by_id[6]["grade_value"] == "A"
    assert by_id[3]["semester"] is None
    assert by_id[3]["passed"] is False

    assert len(payload["courses"]) == 6


def test_source_config_uses_package_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "LINEAR_ALGEBRA_SHEET_URL",
        "DISCRETE_MATHS_PDF_URL",
        "STUDY_IDENTITY",
    ):
        monkeypatch.delenv(name, raising=False)

    resolved = service._resolve_courses_config(course_config)
    assert service._source_url(resolved, "gsheet") == (
        course_config.DEFAULT_LINEAR_ALGEBRA_SHEET_URL
    )
    assert service._source_url(resolved, "pdf") == (
        course_config.DEFAULT_DISCRETE_MATHS_PDF_URL
    )
    assert service._study_identity(course_config, resolved, "fallback") == (
        course_config.DEFAULT_STUDY_IDENTITY
    )


def test_source_config_honours_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINEAR_ALGEBRA_SHEET_URL", "https://env.test/la.csv")
    monkeypatch.setenv("DISCRETE_MATHS_PDF_URL", "https://env.test/dm.pdf")
    monkeypatch.setenv("STUDY_IDENTITY", "env-user")

    resolved = service._resolve_courses_config(course_config)
    assert service._source_url(resolved, "gsheet") == "https://env.test/la.csv"
    assert service._source_url(resolved, "pdf") == "https://env.test/dm.pdf"
    assert service._study_identity(course_config, resolved, "fallback") == "env-user"
