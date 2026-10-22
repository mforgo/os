import tempfile

from app import create_app
from app.db import init_db, get_db


def test_mff_sis_paginates_and_filters():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("grades")
            db.execute(
                """INSERT INTO sis_grades (course_code, course_name, semester, control_type, grade_value, credits, recognized, attempt, passed, imported_at, source, checksum, parsed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                ("NPRG001", "Prog", "2025/26 ZS", "exam", 1.0, 6.0, 0, 1, 1, "2025-01-01T00:00:00Z", "manual", "abc123", "2025-01-01T00:00:00Z"),
            )
            db.commit()

        r = client.get("/api/v1/mff/sis")
        assert r.status_code == 200
        data = r.get_json()
        assert data is not None
        assert "grades" in data
        assert len(data["grades"]) >= 1


def test_mff_recodex_last_synced():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        r = client.get("/api/v1/mff/recodex")
        assert r.status_code == 200
        data = r.get_json()
        assert data is not None
        assert data.get("status") == "ok"
        assert data.get("last_synced") is None

        with app.app_context():
            db = get_db("grades")
            db.execute(
                """INSERT INTO submissions_recodex (assignment_id, recodex_id, submitted_at, points_awarded, points_total, graded_at, raw, source, checksum, imported_at, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (None, "r1", None, None, None, None, None, "recodex", None, "2025-01-01T00:00:00Z", "2025-01-01T00:00:00Z"),
            )
            db.commit()

        r = client.get("/api/v1/mff/recodex")
        assert r.status_code == 200
        data = r.get_json()
        assert data is not None
        assert data.get("status") == "ok"
        assert data.get("last_synced") is not None


def test_mff_recodex_status_surfaces_database_failure():
    with tempfile.TemporaryDirectory() as td:
        app = create_app({"TESTING": True, "DATA_DIR": td})
        init_db(app)
        client = app.test_client()

        with app.app_context():
            db = get_db("grades")
            db.execute("ALTER TABLE submissions_recodex RENAME TO broken")
            db.commit()

        r = client.get("/api/v1/mff/recodex")
        assert r.status_code == 500
        body = r.get_json()
        assert body["error"]["code"] == "internal_error"
