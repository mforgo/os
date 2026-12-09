"""Life domain tests (design/10 Phase F, §10.12)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from flask import Flask

from app.db import get_db
from app.errors import ValidationProblem
from app.life import service


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    with app.app_context():
        yield


def _life() -> Any:
    return get_db("life")


def _iso(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


# --- Contacts and interactions ----------------------------------------------


def test_contact_crud_and_cadence(app: Flask) -> None:
    conn = _life()
    row = service.create_contact(conn, {
        "name": "Alice", "relation": "family", "birthday": "1990-05-20",
        "contact_cadence_days": 14,
    })
    assert row["name"] == "Alice" and row["meta"] == {}
    assert row["overdue_contact"] is True  # cadence set but never contacted

    old = service.update_contact(conn, row["id"], {"last_contact_on": _iso(-30)})
    assert old["overdue_contact"] is True
    recent = service.update_contact(conn, row["id"], {"last_contact_on": _iso(-2)})
    assert recent["overdue_contact"] is False

    assert len(service.contacts(conn, relation="family", q="ali")) == 1
    service.delete_contact(conn, row["id"])
    assert service.contacts(conn) == []


def test_interaction_updates_last_contact_on(app: Flask) -> None:
    conn = _life()
    contact = service.create_contact(conn, {
        "name": "Bob", "last_contact_on": _iso(-40), "contact_cadence_days": 30,
    })
    assert contact["overdue_contact"] is True
    interaction = service.create_interaction(conn, contact["id"], {
        "kind": "call", "occurred_on": _iso(0), "note": "long chat",
    })
    assert interaction["kind"] == "call"
    assert service.contact_interactions(conn, contact["id"])[0]["id"] == interaction["id"]
    updated = service.contacts(conn)[0]
    assert updated["last_contact_on"] == _iso(0)
    assert updated["overdue_contact"] is False


def test_interaction_validation(app: Flask) -> None:
    conn = _life()
    contact = service.create_contact(conn, {"name": "Carol"})
    with pytest.raises(ValidationProblem):
        service.create_interaction(conn, contact["id"], {"kind": "carrier-pigeon"})


def test_birthdays_within_14_days(app: Flask) -> None:
    conn = _life()
    soon = date.today() + timedelta(days=5)
    later = date.today() + timedelta(days=40)
    service.create_contact(conn, {
        "name": "Dave", "birthday": f"1985-{soon.month:02d}-{soon.day:02d}",
    })
    service.create_contact(conn, {
        "name": "Eve", "birthday": f"1990-{later.month:02d}-{later.day:02d}",
    })
    result = service.birthdays(conn, days=14)
    assert [row["name"] for row in result] == ["Dave"]
    assert result[0]["days_away"] == 5
    assert result[0]["date"] == soon.isoformat()
    assert result[0]["age"] == soon.year - 1985


def test_birthday_leap_day_fallback(app: Flask) -> None:
    conn = _life()
    service.create_contact(conn, {"name": "Leap", "birthday": "2000-02-29"})
    year = 2027  # not a leap year
    result = service.birthdays(conn, days=14, today=date(year, 2, 24))
    assert result and result[0]["date"] == "2027-02-28"


# --- Documents --------------------------------------------------------------


def test_document_crud_and_expiry(app: Flask) -> None:
    conn = _life()
    doc = service.create_document(conn, {
        "kind": "passport", "title": "Passport", "issuer": "MV", "expires_on": _iso(10),
    })
    assert doc["kind"] == "passport" and doc["meta"] == {}
    assert [row["id"] for row in service.documents(conn, kind="passport")] == [doc["id"]]
    expiring = service.expiring_documents(conn, days=14)
    assert expiring[0]["id"] == doc["id"] and expiring[0]["days_away"] == 10

    service.update_document(conn, doc["id"], {"expires_on": _iso(60)})
    assert service.expiring_documents(conn, days=14) == []
    service.delete_document(conn, doc["id"])
    assert service.documents(conn) == []


def test_document_kind_validation(app: Flask) -> None:
    with pytest.raises(ValidationProblem):
        service.create_document(_life(), {"kind": "alien", "title": "X"})


# --- Inventory --------------------------------------------------------------


def test_inventory_crud(app: Flask) -> None:
    conn = _life()
    row = service.create_inventory(conn, {
        "name": "Laptop", "category": "electronics", "serial": "SN-1",
        "price_minor": 1599999, "currency": "CZK", "warranty_until": _iso(200),
    })
    assert row["price_minor"] == 1599999
    assert len(service.inventory(conn, category="electronics", q="sn-1")) == 1
    updated = service.update_inventory(conn, row["id"], {"location": "desk"})
    assert updated["location"] == "desk"
    service.delete_inventory(conn, row["id"])
    assert service.inventory(conn) == []


# --- Maintenance ------------------------------------------------------------


def test_maintenance_advances_next_due_on(app: Flask) -> None:
    conn = _life()
    rule = service.create_maintenance(conn, {
        "target_type": "vehicle", "target_id": 1, "title": "Oil change",
        "interval_days": 30, "last_done_on": _iso(-10),
    })
    assert rule["next_due_on"] == _iso(20)
    assert rule["enabled"] == 1

    done = service.update_maintenance(conn, rule["id"], {"last_done_on": _iso(0)})
    assert done["next_due_on"] == _iso(30)
    assert done["last_done_on"] == _iso(0)

    due = service.maintenance_due(conn, days=14)
    assert due == []  # after marking done, next due is outside the window
    overdue = service.create_maintenance(conn, {
        "target_type": "home", "title": "Filter", "interval_days": 10,
        "last_done_on": _iso(-20),
    })
    due = service.maintenance_due(conn, days=14)
    assert [row["id"] for row in due] == [overdue["id"]]
    assert due[0]["days_away"] == -10
    assert [row["id"] for row in service.maintenance(conn, status="due")] == [overdue["id"]]


def test_maintenance_delete_and_validation(app: Flask) -> None:
    conn = _life()
    rule = service.create_maintenance(conn, {"title": "Watering", "interval_days": 7})
    service.delete_maintenance(conn, rule["id"])
    assert service.maintenance(conn) == []
    with pytest.raises(ValidationProblem):
        service.create_maintenance(conn, {"title": "Bad", "target_type": "spaceship"})


# --- HTTP gating ------------------------------------------------------------


def test_life_endpoints_and_disabled_module(app: Flask) -> None:
    client = app.test_client()
    created = client.post("/api/v1/life/contacts", json={"name": "HTTP contact"})
    assert created.status_code == 201
    contact_id = created.get_json()["id"]
    assert client.post(f"/api/v1/life/contacts/{contact_id}/interactions", json={
        "kind": "message",
    }).status_code == 201
    assert client.get(f"/api/v1/life/contacts/{contact_id}/interactions").get_json()[
        "interactions"
    ][0]["kind"] == "message"
    assert client.get("/api/v1/life/birthdays").status_code == 200
    assert client.get("/api/v1/life/documents/expiring").status_code == 200
    assert client.get("/api/v1/life/maintenance/due").status_code == 200

    today = client.get("/api/v1/today").get_json()
    assert today["life"]["birthdays"] == []
    assert today["life"]["documents"] == []
    assert today["life"]["maintenance"] == []

    meta = get_db("meta")
    meta.execute("UPDATE modules SET enabled = 0 WHERE name = 'life'")
    meta.commit()
    assert client.get("/api/v1/life/contacts").status_code == 404
    meta.execute("UPDATE modules SET enabled = 1 WHERE name = 'life'")
    meta.commit()
