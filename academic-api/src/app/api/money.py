"""Money HTTP endpoints (design/10 §10.14).

All routes are relative to ``/api/v1`` and gated by the ``money`` module
switch: disabling the module 404s every endpoint while leaving data intact.
Money values are integer minor units + ISO-4217 currency (D7).
"""

from __future__ import annotations

from typing import Any

from flask import Blueprint, request

from app.errors import ApiError, error_response
from app.modules import require_module
from app.money import service

try:
    from app.db import get_db
except ImportError:  # pragma: no cover - db is a parallel workstream
    get_db = None  # type: ignore[assignment]

money_bp = Blueprint("money", __name__)


@money_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _db() -> Any:
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return get_db("finance")


def _json() -> dict[str, Any]:
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def _int_arg(name: str) -> int | None:
    return request.args.get(name, type=int)


# --- Accounts ---------------------------------------------------------------


@money_bp.get("/money/accounts")
def list_accounts():
    require_module("money")
    return {"accounts": service.accounts(_db(), include_archived=_int_arg("include_archived") == 1)}


@money_bp.post("/money/accounts")
def create_account():
    require_module("money")
    return service.create_account(_db(), _json()), 201


@money_bp.patch("/money/accounts/<int:account_id>")
def update_account(account_id: int):
    require_module("money")
    return service.update_account(_db(), account_id, _json())


@money_bp.delete("/money/accounts/<int:account_id>")
def delete_account(account_id: int):
    require_module("money")
    service.archive(_db(), "accounts", account_id)
    return "", 204


# --- Balances ---------------------------------------------------------------


@money_bp.get("/money/balances")
def list_balances():
    require_module("money")
    return {"balances": service.balances(_db(), _int_arg("account"))}


@money_bp.post("/money/balances")
def create_balance():
    require_module("money")
    return service.create_balance(_db(), _json()), 201


@money_bp.patch("/money/balances/<int:balance_id>")
def update_balance(balance_id: int):
    require_module("money")
    return service.update_balance(_db(), balance_id, _json())


@money_bp.delete("/money/balances/<int:balance_id>")
def delete_balance(balance_id: int):
    require_module("money")
    service.archive(_db(), "balances", balance_id)
    return "", 204


# --- Categories -------------------------------------------------------------


@money_bp.get("/money/categories")
def list_categories():
    require_module("money")
    return {"categories": service.categories(_db())}


@money_bp.post("/money/categories")
def create_category():
    require_module("money")
    return service.create_category(_db(), _json()), 201


@money_bp.patch("/money/categories/<int:category_id>")
def update_category(category_id: int):
    require_module("money")
    return service.update_category(_db(), category_id, _json())


@money_bp.delete("/money/categories/<int:category_id>")
def delete_category(category_id: int):
    require_module("money")
    service.archive(_db(), "categories", category_id)
    return "", 204


# --- Transactions -----------------------------------------------------------


@money_bp.get("/money/transactions")
def list_transactions():
    require_module("money")
    args = request.args
    return {
        "transactions": service.transactions(
            _db(),
            from_=args.get("from"),
            to=args.get("to"),
            account_id=_int_arg("account"),
            category_id=_int_arg("category"),
            q=args.get("q"),
            limit=args.get("limit", default=500, type=int) or 500,
        )
    }


@money_bp.post("/money/transactions")
def create_transaction():
    require_module("money")
    return service.create_transaction(_db(), _json()), 201


@money_bp.patch("/money/transactions/<int:tx_id>")
def update_transaction(tx_id: int):
    require_module("money")
    return service.update_transaction(_db(), tx_id, _json())


@money_bp.delete("/money/transactions/<int:tx_id>")
def delete_transaction(tx_id: int):
    require_module("money")
    service.archive(_db(), "transactions", tx_id)
    return "", 204


@money_bp.get("/money/uncategorized")
def uncategorized():
    require_module("money")
    return {"transactions": service.uncategorized(_db())}


# --- Imports ----------------------------------------------------------------


@money_bp.post("/money/imports")
def import_csv():
    require_module("money")
    conn = _db()
    data = _json()
    filename = data.get("filename") or "statement.csv"
    csv_text = data.get("csv")
    if not isinstance(csv_text, str):
        raise ApiError("csv must be a string", code="validation_error", status_code=400)
    profile_id = data.get("profile_id")
    account_id = data.get("account_id")
    if account_id is None and profile_id is not None:
        profile = next(
            (p for p in service.import_profiles(conn) if p["id"] == profile_id), None
        )
        account_id = profile.get("account_id") if profile else None
    if not isinstance(account_id, int):
        raise ApiError("account_id is required", code="validation_error", status_code=400)
    return service.import_csv(
        conn, filename=str(filename), csv_text=csv_text,
        account_id=account_id, profile_id=profile_id,
    ), 201


@money_bp.get("/money/imports/<int:batch_id>")
def get_import(batch_id: int):
    require_module("money")
    return service.import_batch(_db(), batch_id)


@money_bp.get("/money/import-profiles")
def list_import_profiles():
    require_module("money")
    return {"profiles": service.import_profiles(_db())}


@money_bp.post("/money/import-profiles")
def create_import_profile():
    require_module("money")
    return service.create_import_profile(_db(), _json()), 201


@money_bp.patch("/money/import-profiles/<int:profile_id>")
def update_import_profile(profile_id: int):
    require_module("money")
    return service.update_import_profile(_db(), profile_id, _json())


@money_bp.delete("/money/import-profiles/<int:profile_id>")
def delete_import_profile(profile_id: int):
    require_module("money")
    service.archive(_db(), "import_profiles", profile_id)
    return "", 204


# --- Rules ------------------------------------------------------------------


@money_bp.get("/money/rules")
def list_rules():
    require_module("money")
    return {"rules": service.rules(_db())}


@money_bp.post("/money/rules")
def create_rule():
    require_module("money")
    return service.create_rule(_db(), _json()), 201


@money_bp.patch("/money/rules/<int:rule_id>")
def update_rule(rule_id: int):
    require_module("money")
    return service.update_rule(_db(), rule_id, _json())


@money_bp.delete("/money/rules/<int:rule_id>")
def delete_rule(rule_id: int):
    require_module("money")
    service.delete_rule(_db(), rule_id)
    return "", 204


# --- Budgets ----------------------------------------------------------------


@money_bp.get("/money/budgets")
def list_budgets():
    require_module("money")
    return {"budgets": service.budgets(_db(), request.args.get("month"))}


def _put_budget():
    conn = _db()
    data = _json()
    if data.get("id"):
        return service.update_budget(conn, int(data["id"]), data)
    existing = [
        item for item in service.budgets(conn)
        if item["category_id"] == data.get("category_id")
        and item.get("start_date") == data.get("start_date")
    ]
    if existing:
        return service.update_budget(conn, int(existing[0]["id"]), data)
    return service.create_budget(conn, data), 201


@money_bp.put("/money/budgets")
def put_budget():
    require_module("money")
    return _put_budget()


@money_bp.post("/money/budgets")
def post_budget():
    require_module("money")
    return service.create_budget(_db(), _json()), 201


@money_bp.patch("/money/budgets/<int:budget_id>")
def patch_budget(budget_id: int):
    require_module("money")
    return service.update_budget(_db(), budget_id, _json())


# --- Derived views ----------------------------------------------------------


@money_bp.get("/money/overview")
def get_overview():
    require_module("money")
    month = request.args.get("month") or ""
    return service.overview(_db(), month)


@money_bp.get("/money/net-worth")
def get_net_worth():
    require_module("money")
    return service.net_worth(_db())


@money_bp.get("/money/net-worth/delta")
def get_net_worth_delta():
    require_module("money")
    args = request.args
    return service.net_worth_delta(
        _db(), args.get("from") or "", args.get("to") or args.get("from") or ""
    )


@money_bp.get("/money/recurring")
def get_recurring():
    require_module("money")
    return {"series": service.recurring(_db())}


@money_bp.post("/money/recurring/promote")
def promote_recurring():
    require_module("money")
    return service.promote_recurring(_db())


@money_bp.get("/money/insights")
def get_insights():
    require_module("money")
    return service.insights(_db(), request.args.get("month"))
