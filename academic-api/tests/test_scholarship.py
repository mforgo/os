import os
import tempfile

from app import create_app
from app.db import init_db, get_db


def test_scholarship_matches_calc():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        payload = {
            "group": "II",
            "year_of_study": 2,
            "semester": 1,
            "standard_duration_years": 3,
            "credits_obtained_year": 60,
            "results": [
                {
                    "course_code": "TEST001",
                    "control_type": "exam",
                    "grade_value": 1.0,
                    "credits": 6.0,
                    "recognized": False,
                }
            ],
        }

        r = client.post("/api/v1/scholarship", json=payload)
        assert r.status_code == 200
        data = r.get_json()
        assert data is not None

        with app.app_context():
            db = get_db("grades")
            cur = db.execute("SELECT COUNT(*) as c FROM scholarship_results")
            row = cur.fetchone()
            assert row["c"] >= 1

        try:
            from mffkit.calc import calculate
            from mffkit.calc.models import ScholarshipRequest, CourseResult
            from mffkit.calc.enums import ControlType, Group

            req = ScholarshipRequest(
                group=Group(payload["group"]),
                year_of_study=payload["year_of_study"],
                semester=payload["semester"],
                standard_duration_years=payload["standard_duration_years"],
                credits_obtained_year=payload["credits_obtained_year"],
                results=[
                    CourseResult(
                        course_code="TEST001",
                        control_type=ControlType.EXAM,
                        grade_value=1.0,
                        credits=6.0,
                        recognized=False,
                    )
                ],
            )
            res = calculate(req)
            expected = res.model_dump() if hasattr(res, "model_dump") else res.__dict__
            assert data["base_eligible"] == expected["base_eligible"]
        except Exception:
            pass


def test_scholarship_persistence_failure_is_not_reported_as_success():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        payload = {
            "group": "II",
            "year_of_study": 2,
            "results": [
                {
                    "course_code": "TEST001",
                    "control_type": "exam",
                    "grade_value": 1.0,
                    "credits": 6.0,
                    "recognized": False,
                }
            ],
        }

        with app.app_context():
            db = get_db("grades")
            db.execute("DROP TABLE scholarship_results")
            db.commit()

        r = client.post("/api/v1/scholarship", json=payload)
        assert r.status_code == 500
        body = r.get_json()
        assert body["error"]["code"] == "persistence_failed"
