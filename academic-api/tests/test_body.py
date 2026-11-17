"""Body domain tests (design/10 Phase D, §10.10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from app.body import service
from app.db import get_db
from app.errors import ValidationProblem


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    with app.app_context():
        yield


def _life() -> Any:
    return get_db("life")


def _measurement(
    app: Flask,
    kind: str = "weight",
    value: float = 72.5,
    day: str = "2026-11-17",
    **kwargs: Any,
) -> dict[str, Any]:
    payload = {
        "kind": kind, "value_num": value, "recorded_date": day,
        "unit": kwargs.pop("unit", "kg"), **kwargs,
    }
    return service.create_measurement(_life(), payload)


# --- Measurements -----------------------------------------------------------

def test_measurement_kinds_and_idempotency(app: Flask) -> None:
    first = _measurement(app, source="garmin", external_id="w-1")
    again = _measurement(app, source="garmin", external_id="w-1", value=99)
    assert again["id"] == first["id"]
    assert again["value_num"] == 72.5
    assert len(service.measurements(_life(), kind="weight")) == 1
    # The journal alias must resolve to the same rows.
    assert len(service.measurements(_life(), kind="weight_kg")) == 1


def test_measurement_filter_range_and_source(app: Flask) -> None:
    _measurement(app, day="2026-11-10")
    _measurement(app, day="2026-11-17")
    _measurement(app, day="2026-11-20", source="journal")
    conn = _life()
    assert len(service.measurements(conn, from_="2026-11-15", to="2026-11-18")) == 1
    assert len(service.measurements(conn, kind="weight")) == 3


def test_bulk_measurements_reports_duplicates(app: Flask) -> None:
    payload = [
        {"kind": "steps", "value_num": 8000, "recorded_date": "2026-11-17",
         "source": "fitbit", "external_id": "steps-1"},
        {"kind": "steps", "value_num": 8000, "recorded_date": "2026-11-17",
         "source": "fitbit", "external_id": "steps-1"},
    ]
    result = service.bulk_measurements(_life(), payload)
    assert result["inserted"] == 1 and result["duplicates"] == 1


def test_measurement_requires_value_and_known_kind(app: Flask) -> None:
    with pytest.raises(ValidationProblem):
        service.create_measurement(_life(), {"kind": "weight"})
    with pytest.raises(ValidationProblem):
        service.create_measurement(_life(), {"kind": "unknown", "value_num": 1})


def test_delete_measurement_is_soft(app: Flask) -> None:
    row = _measurement(app)
    service.delete_measurement(_life(), row["id"])
    assert service.measurements(_life()) == []
    assert _life().execute(
        "SELECT deleted_at FROM measurements WHERE id = ?", (row["id"],)
    ).fetchone()["deleted_at"]


# --- Workouts ---------------------------------------------------------------

def test_workout_derives_duration_and_checksum(app: Flask) -> None:
    row = service.create_workout(_life(), {
        "kind": "run", "title": "Lunch run",
        "started_at": "2026-11-17T12:00:00Z", "ended_at": "2026-11-17T12:45:00Z",
        "distance_m": 8000, "avg_hr": 151,
    })
    assert row["duration_min"] == 45.0
    assert len(row["checksum"]) == 64
    assert row["source"] == "manual"


def test_workout_update_and_delete(app: Flask) -> None:
    row = service.create_workout(_life(), {"kind": "judo", "duration_min": 60})
    updated = service.update_workout(_life(), row["id"], {"training_load": 42})
    assert updated["training_load"] == 42
    assert updated["kind"] == "judo"
    service.delete_workout(_life(), row["id"])
    assert service.workouts(_life()) == []


def test_workout_external_id_is_idempotent(app: Flask) -> None:
    payload = {"kind": "bike", "started_at": "2026-11-17T08:00:00Z",
               "source": "strava", "external_id": "act-9"}
    first = service.create_workout(_life(), payload)
    again = service.create_workout(_life(), payload)
    assert again["id"] == first["id"]
    assert len(service.workouts(_life())) == 1


# --- Nutrition --------------------------------------------------------------

def test_nutrition_crud_and_meal_validation(app: Flask) -> None:
    row = service.create_nutrition(_life(), {
        "eaten_at": "2026-11-17T08:30:00Z", "meal": "breakfast",
        "description": "Oatmeal", "kcal": 350, "protein_g": 12.5,
    })
    assert row["meal"] == "breakfast"
    updated = service.update_nutrition(_life(), row["id"], {"kcal": 400})
    assert updated["kcal"] == 400
    with pytest.raises(ValidationProblem):
        service.create_nutrition(_life(), {"meal": "brunch"})
    service.delete_nutrition(_life(), row["id"])
    assert service.nutrition_entries(_life()) == []


def test_nutrition_meal_filter(app: Flask) -> None:
    service.create_nutrition(_life(), {"meal": "breakfast", "kcal": 300})
    service.create_nutrition(_life(), {"meal": "dinner", "kcal": 700})
    conn = _life()
    assert len(service.nutrition_entries(conn, meal="breakfast")) == 1
    assert service.nutrition_entries(conn, meal="breakfast")[0]["kcal"] == 300
    with pytest.raises(ValidationProblem):
        service.nutrition_entries(conn, meal="brunch")


def test_food_search_uses_offline_cache(app: Flask) -> None:
    conn = _life()
    conn.execute(
        "INSERT INTO food_cache (ref, name, brand, kcal_100g, protein_100g, carbs_100g, fat_100g, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))",
        ("off:123", "Oat flakes", "Vitalvibe", 380, 12, 60, 7),
    )
    results = service.foods_search(conn, "oat")
    assert results[0]["ref"] == "off:123"
    assert service.foods_search(conn, "nonexistent") == []


# --- Summary ----------------------------------------------------------------

def test_summary_aggregates_all_three_streams(app: Flask) -> None:
    _measurement(app, kind="weight", value=72.0, day="2026-11-16")
    _measurement(app, kind="weight_kg", value=71.8, day="2026-11-17")
    _measurement(app, kind="sleep", value=7.5, day="2026-11-17", unit="h")
    service.create_workout(_life(), {
        "kind": "run", "started_at": "2026-11-17T12:00:00Z",
        "duration_min": 45, "distance_m": 9000, "training_load": 30,
    })
    service.create_nutrition(_life(), {
        "eaten_at": "2026-11-17T12:30:00Z", "meal": "lunch",
        "kcal": 600, "protein_g": 30, "carbs_g": 70, "fat_g": 20,
    })
    view = service.summary(_life(), "week", "2026-11-17")
    assert view["period"] == "week"
    assert view["measurements"]["weight_kg"]["latest"] == 71.8
    assert view["measurements"]["weight_kg"]["samples"] == 2
    assert view["measurements"]["sleep_hours"]["latest"] == 7.5
    assert view["workouts"]["count"] == 1
    assert view["workouts"]["duration_min"] == 45
    assert view["nutrition"]["kcal"] == 600


def test_month_summary_over_14_days_of_mood_and_3_workouts(app: Flask) -> None:
    """Phase D acceptance: 14 days of sleep/mood + 3 workouts gives correct 30-day stats."""
    conn = _life()
    for day in range(1, 15):
        iso = f"2026-11-{day:02d}"
        _measurement(app, kind="sleep", value=7.0 + (day % 3) * 0.5, day=iso, unit="h")
        _measurement(app, kind="mood", value=3.0, day=iso)
    for day in (3, 10, 17):
        service.create_workout(conn, {
            "kind": "run", "started_at": f"2026-11-{day:02d}T12:00:00Z",
            "duration_min": 30, "training_load": 20,
        })
    month = service.summary(conn, "month", "2026-11-17")
    assert month["from"] == "2026-11-01" and month["to"] == "2026-11-30"
    assert month["measurements"]["sleep_hours"]["samples"] == 14
    assert month["measurements"]["mood"]["avg"] == 3.0
    assert month["workouts"]["count"] == 3
    assert month["workouts"]["duration_min"] == 90
    assert month["workouts"]["training_load"] == 60


def test_medical_requires_age_recipient_at_config_load() -> None:
    """Phase D acceptance: enabling medical without an age recipient fails config load."""
    from app.config import AppConfig

    with pytest.raises(ValueError, match="OS_AGE_RECIPIENT"):
        AppConfig(data_dir=Path("/tmp"), medical_enabled=True)
    cfg = AppConfig(
        data_dir=Path("/tmp"), medical_enabled=True, age_recipient="age1example"
    )
    assert cfg.medical_enabled is True


# --- HTTP gating ------------------------------------------------------------

def test_body_endpoints_and_disabled_module(app: Flask) -> None:
    client = app.test_client()
    assert client.post("/api/v1/body/measurements", json={
        "kind": "weight", "value_num": 72, "recorded_date": "2026-11-17",
    }).status_code == 201
    response = client.get("/api/v1/body/summary?period=day&date=2026-11-17")
    assert response.status_code == 200
    assert response.get_json()["measurements"]["weight_kg"]["latest"] == 72

    meta = get_db("meta")
    meta.execute("UPDATE modules SET enabled = 0 WHERE name = 'body'")
    meta.commit()
    assert client.get("/api/v1/body/measurements").status_code == 404
    meta.execute("UPDATE modules SET enabled = 1 WHERE name = 'body'")
    meta.commit()


def test_medical_records_404_until_explicitly_enabled(app: Flask) -> None:
    client = app.test_client()
    assert client.get("/api/v1/body/medical").status_code == 404
    from dataclasses import replace

    cfg = app.config["ACADEMIC_API"]
    app.config["ACADEMIC_API"] = replace(
        cfg, medical_enabled=True, age_recipient="age1testrecipient"
    )
    assert client.post("/api/v1/body/medical", json={
        "kind": "checkup", "title": "Annual", "occurred_on": "2026-10-01",
    }).status_code == 201
    records = client.get("/api/v1/body/medical").get_json()["records"]
    assert records[0]["title"] == "Annual"
    app.config["ACADEMIC_API"] = cfg
