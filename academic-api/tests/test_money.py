"""Money domain tests (design/10 Phase C, §10.9 / D7)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from flask import Flask

from app.db import get_db
from app.errors import ConflictError, ValidationProblem
from app.money import service


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    with app.app_context():
        yield


def _finance(app: Flask):
    return get_db("finance")


def _account(app: Flask, **kwargs: Any):
    payload = {"name": kwargs.pop("name", "Checking"), "currency": kwargs.pop("currency", "CZK"), **kwargs}
    return service.create_account(_finance(app), payload)


# --- Accounts / minor units -------------------------------------------------


def test_account_uses_integer_minor_units_and_updates(app: Flask) -> None:
    acc = _account(app, opening_balance_minor=123456)
    assert acc["opening_balance_minor"] == 123456
    updated = service.update_account(_finance(app), acc["id"], {"opening_balance_minor": 500})
    assert updated["opening_balance_minor"] == 500
    with pytest.raises(ValidationProblem):
        service.create_account(_finance(app), {"name": "Bad", "opening_balance_minor": 12.34})


def test_archiving_an_account_keeps_data(app: Flask) -> None:
    acc = _account(app)
    service.archive(_finance(app), "accounts", acc["id"])
    assert acc["id"] not in {item["id"] for item in service.accounts(_finance(app))}
    assert service.account(_finance(app), acc["id"])["name"] == acc["name"]


# --- Transactions / dedupe / rules -----------------------------------------


def test_transaction_dedupe_hash_is_stable_and_idempotent(app: Flask) -> None:
    acc = _account(app)
    conn = _finance(app)
    first, inserted = service.insert_transaction(
        conn, account_id=acc["id"], posted_at="2026-11-17T10:00:00Z",
        amount_minor=-1250, description="  Obchod   XYZ  ",
    )
    assert inserted is True
    second, inserted_again = service.insert_transaction(
        conn, account_id=acc["id"], posted_at="2026-11-17T10:00:00Z",
        amount_minor=-1250, description="Obchod XYZ",
    )
    assert inserted_again is False
    assert second["id"] == first["id"]
    assert first["dedupe_hash"] == service.dedupe_hash(
        acc["id"], "2026-11-17T10:00:00Z", -1250, "Obchod XYZ"
    )


def test_external_id_prevents_duplicate_after_description_change(app: Flask) -> None:
    acc = _account(app)
    conn = _finance(app)
    service.insert_transaction(
        conn, account_id=acc["id"], posted_at="2026-11-17T10:00:00Z",
        amount_minor=-100, description="Old text", source="george", external_id="notice-1",
    )
    row, inserted = service.insert_transaction(
        conn, account_id=acc["id"], posted_at="2026-11-17T10:00:00Z",
        amount_minor=-100, description="Edited text", source="george", external_id="notice-1",
    )
    assert inserted is False and row["description"] == "old text"


def test_rules_apply_by_priority(app: Flask) -> None:
    conn = _finance(app)
    acc = _account(app)
    groceries = service.create_category(conn, {"name": "Groceries", "kind": "expense"})
    service.create_rule(conn, {
        "priority": 1, "match_field": "description", "match_op": "contains",
        "match_value": " Albert ", "set_category_id": groceries["id"],
    })
    tx, _ = service.insert_transaction(
        conn, account_id=acc["id"], posted_at="2026-11-17T10:00:00Z",
        amount_minor=-250, description="ALBERT Praha",
    )
    assert tx["category_id"] == groceries["id"]


def test_csv_import_is_idempotent_by_dedupe_hash(app: Flask) -> None:
    conn = _finance(app)
    acc = _account(app)
    profile = service.create_import_profile(conn, {
        "account_id": acc["id"], "name": "Czech CSV", "delimiter": ";",
        "date_format": "%d.%m.%Y", "decimal_sep": ",",
    })
    text = (
        "Datum;Částka;Měna;Popis\n"
        "17.11.2026;1 234,56;Kč;  Nákup   kancelářských   potřeb \n"
    )
    first = service.import_csv(
        conn, filename="statement.csv", csv_text=text,
        account_id=acc["id"], profile_id=profile["id"],
    )
    second = service.import_csv(
        conn, filename="statement.csv", csv_text=text,
        account_id=acc["id"], profile_id=profile["id"],
    )
    assert first["inserted"] == 1 and first["skipped_duplicate"] == 0
    assert second["inserted"] == 0 and second["skipped_duplicate"] == 1
    rows = service.transactions(conn, account_id=acc["id"])
    assert len(rows) == 1
    assert rows[0]["amount_minor"] == 123456
    assert rows[0]["description"] == "nákup kancelářských potřeb"


def test_manual_duplicate_returns_conflict(app: Flask) -> None:
    acc = _account(app)
    payload = {
        "account_id": acc["id"], "posted_at": "2026-11-17T10:00:00Z",
        "amount_minor": -10, "description": "Coffee",
    }
    service.create_transaction(_finance(app), payload)
    with pytest.raises(ConflictError):
        service.create_transaction(_finance(app), payload)


# --- Budgets / derived views ------------------------------------------------


def test_overview_and_budget_spend(app: Flask) -> None:
    conn = _finance(app)
    acc = _account(app)
    food = service.create_category(conn, {"name": "Food", "kind": "expense"})
    salary = service.create_category(conn, {"name": "Salary", "kind": "income"})
    service.create_transaction(conn, {
        "account_id": acc["id"], "posted_at": "2026-11-02T09:00:00Z",
        "amount_minor": 15000000, "description": "Pay", "category_id": salary["id"],
    })
    for day, amount in ((3, -12500), (12, -25000)):
        service.create_transaction(conn, {
            "account_id": acc["id"], "posted_at": f"2026-11-{day:02d}T09:00:00Z",
            "amount_minor": amount, "description": f"Shop {day}", "category_id": food["id"],
        })
    budget = service.create_budget(conn, {
        "category_id": food["id"], "amount_minor": 50000, "start_date": "2026-11-01",
        "end_date": "2026-11-30",
    })
    view = service.overview(conn, "2026-11")
    assert view["income_minor"] == 15000000
    assert view["expense_minor"] == 37500
    assert view["net_minor"] == 14962500
    assert view["by_category"][0]["name"] == "Food"
    item = next(item for item in service.budgets(conn, "2026-11") if item["id"] == budget["id"])
    assert item["spent_minor"] == 37500
    assert item["remaining_minor"] == 12500


def test_net_worth_combines_ledger_and_snapshots(app: Flask) -> None:
    conn = _finance(app)
    cash = _account(app, name="Cash", opening_balance_minor=1000)
    portu = _account(app, name="Portu", kind="investment", opening_balance_minor=0)
    service.create_transaction(conn, {
        "account_id": cash["id"], "posted_at": "2026-11-01T09:00:00Z",
        "amount_minor": 500, "description": "Deposit",
    })
    service.create_balance(conn, {
        "account_id": portu["id"], "as_of_date": "2026-11-15", "balance_minor": 25000,
    })
    result = service.net_worth(conn)
    assert result["total_minor"] == 26500
    by_id = {item["id"]: item for item in result["accounts"]}
    assert by_id[cash["id"]]["basis"] == "computed"
    assert by_id[cash["id"]]["balance_minor"] == 1500
    assert by_id[portu["id"]]["basis"] == "snapshot"


def test_net_worth_delta_uses_history(app: Flask) -> None:
    conn = _finance(app)
    acc = _account(app, opening_balance_minor=1000)
    service.create_transaction(conn, {
        "account_id": acc["id"], "posted_at": "2026-11-10T09:00:00Z",
        "amount_minor": 250, "description": "Deposit",
    })
    result = service.net_worth_delta(conn, "2026-11-01", "2026-11-30")
    assert result["from_minor"] == 1000
    assert result["to_minor"] == 1250
    assert result["delta_minor"] == 250


def test_insights_are_integer_minor_units(app: Flask) -> None:
    conn = _finance(app)
    acc = _account(app)
    service.create_transaction(conn, {
        "account_id": acc["id"], "posted_at": "2026-11-01T09:00:00Z",
        "amount_minor": -3000, "description": "Rent",
    })
    result = service.insights(conn, "2026-11")
    assert isinstance(result["burn_rate_minor"], int)
    assert result["month_to_date_minor"] == 3000


def test_finance_watch_job_imports_drop_folder(app: Flask, tmp_path, monkeypatch) -> None:
    from app.jobs.registry import JobContext
    from app.jobs.tasks import finance_watch_task

    conn = _finance(app)
    acc = _account(app)
    profile = service.create_import_profile(conn, {
        "account_id": acc["id"], "name": "Czech CSV", "delimiter": ";",
        "date_format": "%d.%m.%Y", "decimal_sep": ",",
    })
    drop_dir = tmp_path / "inbox"
    drop_dir.mkdir()
    (drop_dir / "statement.csv").write_text(
        "Datum;Částka;Měna;Popis\n17.11.2026;-250,00;CZK;Test\n", encoding="utf-8"
    )
    monkeypatch.setenv("OS_FINANCE_IMPORT_DIR", str(drop_dir))
    monkeypatch.setenv("OS_FINANCE_DEFAULT_ACCOUNT_ID", str(acc["id"]))
    monkeypatch.setenv("OS_FINANCE_IMPORT_PROFILE_ID", str(profile["id"]))
    ctx = JobContext(config=object(), get_db=get_db)
    result = finance_watch_task(ctx)
    assert result.ok is True
    assert result.counters["inserted"] == 1
    assert (drop_dir / ".processed" / "statement.csv").exists()
    rows = service.transactions(conn, account_id=acc["id"])
    assert rows[0]["source"] == "csv"
    assert rows[0]["amount_minor"] == -25000


# --- Module gate ------------------------------------------------------------


def test_disabling_money_module_404s_but_keeps_data(app: Flask) -> None:
    _account(app)
    meta = get_db("meta")
    meta.execute("UPDATE modules SET enabled = 0 WHERE name = 'money'")
    meta.commit()
    with app.test_client() as client:
        assert client.get("/api/v1/money/accounts").status_code == 404
    meta.execute("UPDATE modules SET enabled = 1 WHERE name = 'money'")
    meta.commit()
    assert service.accounts(_finance(app))
