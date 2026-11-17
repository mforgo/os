"""Money domain logic (design/10 §10.9).

Money is integer minor units + ISO-4217 (D7). Every ingestion path funnels
through :func:`insert_transaction`, which computes the canonical dedupe hash
so re-importing a statement produces zero duplicates. Categorization is
manual → rules by priority → uncategorized. Insights and balances are
computed, never stored as derived rows.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.errors import ConflictError, NotFoundError, ValidationProblem

__all__ = [
    "account",
    "accounts",
    "archive",
    "balance",
    "balances",
    "budgets",
    "categories",
    "category",
    "create_account",
    "create_balance",
    "create_budget",
    "create_category",
    "create_import_profile",
    "create_rule",
    "create_transaction",
    "delete_rule",
    "import_batch",
    "import_csv",
    "import_profiles",
    "insights",
    "net_worth",
    "net_worth_delta",
    "overview",
    "promote_recurring",
    "recurring",
    "rules",
    "transaction",
    "transactions",
    "uncategorized",
    "update_account",
    "update_balance",
    "update_budget",
    "update_category",
    "update_import_profile",
    "update_rule",
    "update_transaction",
]

ACCOUNT_KINDS = frozenset({"checking", "savings", "cash", "credit", "investment", "other"})
CATEGORY_KINDS = frozenset({"expense", "income", "transfer"})
MATCH_FIELDS = frozenset({"description", "counterparty", "amount_minor", "currency"})
MATCH_OPS = frozenset({"contains", "equals", "starts_with", "regex", "gt", "lt"})
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _require_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValidationProblem("JSON body must be an object")
    return dict(value)


def _req_str(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationProblem(f"{field} is required and must be a non-empty string")
    return value.strip()


def _opt_str(value: object, field: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    raise ValidationProblem(f"{field} must be a string or null")


def _text(value: object, field: str, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value
    raise ValidationProblem(f"{field} must be a string")


def _minor(value: object, field: str, *, allow_negative: bool = True) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationProblem(f"{field} must be an integer amount in minor units")
    if not allow_negative and value < 0:
        raise ValidationProblem(f"{field} must be non-negative")
    return value


def _date(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date") from exc


def _timestamp(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be an ISO-8601 timestamp")
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _meta(value: object) -> str:
    if value is None:
        return "{}"
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    raise ValidationProblem("meta must be an object")


def _meta_dict(raw: object) -> dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return {}
        return dict(parsed) if isinstance(parsed, dict) else {}
    return {}


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _get(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table} row {row_id} not found")
    return row


def _account_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _category_row(row: sqlite3.Row) -> dict[str, Any]:
    return _row(row)


def _tx_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _rule_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["enabled"] = bool(data.get("enabled"))
    data["set_tags"] = _meta_dict(data.pop("set_tags_json", None)).get("tags", [])
    return data


def normalize_description(value: str) -> str:
    """Whitespace/case-stable description used in the dedupe hash."""
    return re.sub(r"\s+", " ", (value or "").strip()).casefold()


def dedupe_hash(account_id: int, posted_at: str, amount_minor: int, description: str) -> str:
    key = f"{account_id}|{posted_at}|{amount_minor}|{normalize_description(description)}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Accounts / balances / categories
# ---------------------------------------------------------------------------


def accounts(conn: sqlite3.Connection, *, include_archived: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM accounts "
    if not include_archived:
        sql += "WHERE archived_at IS NULL "
    sql += "ORDER BY kind, name, id"
    return [_account_row(row) for row in conn.execute(sql).fetchall()]


def account(conn: sqlite3.Connection, account_id: int) -> dict[str, Any]:
    return _account_row(_get(conn, "accounts", account_id))


def create_account(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    name = _req_str(data.get("name"), "name")
    kind = _req_str(data.get("kind", "checking"), "kind")
    if kind not in ACCOUNT_KINDS:
        raise ValidationProblem(f"kind must be one of {sorted(ACCOUNT_KINDS)}")
    currency = _req_str(data.get("currency", "CZK"), "currency").upper()
    cur = conn.execute(
        "INSERT INTO accounts (name, kind, institution, currency, iban_last4, "
        "opening_balance_minor, source, external_id, meta_json, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, " + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            name, kind, _opt_str(data.get("institution"), "institution"), currency,
            _opt_str(data.get("iban_last4"), "iban_last4"),
            _minor(data.get("opening_balance_minor", 0), "opening_balance_minor"),
            _req_str(data.get("source", "local"), "source"),
            _opt_str(data.get("external_id"), "external_id"),
            _meta(data.get("meta")),
        ),
    )
    conn.commit()
    return account(conn, int(cur.lastrowid))


def update_account(conn: sqlite3.Connection, account_id: int, payload: object) -> dict[str, Any]:
    account(conn, account_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    if "name" in data:
        fields["name"] = _req_str(data["name"], "name")
    if "kind" in data:
        kind = _req_str(data["kind"], "kind")
        if kind not in ACCOUNT_KINDS:
            raise ValidationProblem(f"kind must be one of {sorted(ACCOUNT_KINDS)}")
        fields["kind"] = kind
    for key in ("institution", "iban_last4", "external_id"):
        if key in data:
            fields[key] = _opt_str(data[key], key)
    if "currency" in data:
        fields["currency"] = _req_str(data["currency"], "currency").upper()
    if "opening_balance_minor" in data:
        fields["opening_balance_minor"] = _minor(data["opening_balance_minor"], "opening_balance_minor")
    if "meta" in data:
        fields["meta_json"] = _meta(data["meta"])
    if fields:
        fields["updated_at"] = _SQL_NOW
        conn.execute(
            f"UPDATE accounts SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), account_id),
        )
        conn.commit()
    return account(conn, account_id)


def archive(conn: sqlite3.Connection, table: str, row_id: int) -> None:
    """Archive an account or category (soft delete: archived_at / deleted_at)."""
    if table == "accounts":
        account(conn, row_id)
        conn.execute(
            "UPDATE accounts SET archived_at = " + _SQL_NOW + ", updated_at = " +
            _SQL_NOW + " WHERE id = ?", (row_id,)
        )
    elif table == "categories":
        category(conn, row_id)
        conn.execute(
            "UPDATE categories SET archived_at = " + _SQL_NOW + " WHERE id = ?", (row_id,)
        )
    elif table == "transactions":
        transaction(conn, row_id)
        conn.execute(
            "UPDATE transactions SET deleted_at = " + _SQL_NOW + ", updated_at = " +
            _SQL_NOW + " WHERE id = ?", (row_id,)
        )
    elif table == "balances":
        conn.execute(
            "UPDATE account_balances SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (row_id,)
        )
    elif table == "import_profiles":
        conn.execute(
            "UPDATE import_profiles SET enabled = 0, updated_at = " + _SQL_NOW +
            " WHERE id = ?", (row_id,)
        )
    elif table == "rules":
        delete_rule(conn, row_id)
        return
    else:
        raise ValidationProblem(f"cannot archive table {table}")
    conn.commit()


def balances(conn: sqlite3.Connection, account_id: int | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM account_balances WHERE deleted_at IS NULL "
    params: list[Any] = []
    if account_id is not None:
        sql += "AND account_id = ? "
        params.append(account_id)
    sql += "ORDER BY as_of_date DESC, id DESC"
    return [_row(row) for row in conn.execute(sql, params).fetchall()]


def balance(conn: sqlite3.Connection, balance_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM account_balances WHERE id = ? AND deleted_at IS NULL", (balance_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"balance {balance_id} not found")
    return _row(row)


def create_balance(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    account_id = data.get("account_id")
    if not isinstance(account_id, int):
        raise ValidationProblem("account_id is required")
    account(conn, account_id)
    as_of = _date(data.get("as_of_date"), "as_of_date")
    if as_of is None:
        raise ValidationProblem("as_of_date is required")
    cur = conn.execute(
        "INSERT INTO account_balances (account_id, as_of_date, balance_minor, currency, note, "
        "source, external_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, " + _SQL_NOW + ")",
        (
            account_id, as_of,
            _minor(data.get("balance_minor"), "balance_minor"),
            _req_str(data.get("currency", "CZK"), "currency").upper(),
            _opt_str(data.get("note"), "note"),
            _req_str(data.get("source", "manual"), "source"),
            _opt_str(data.get("external_id"), "external_id"),
        ),
    )
    conn.commit()
    return balance(conn, int(cur.lastrowid))


def update_balance(conn: sqlite3.Connection, balance_id: int, payload: object) -> dict[str, Any]:
    balance(conn, balance_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("balance_minor",):
        if key in data:
            fields[key] = _minor(data[key], key)
    for key in ("note", "currency", "source", "external_id"):
        if key in data:
            fields[key] = _opt_str(data[key], key)
    if "as_of_date" in data:
        fields["as_of_date"] = _date(data["as_of_date"], "as_of_date")
    if fields:
        conn.execute(
            f"UPDATE account_balances SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), balance_id),
        )
        conn.commit()
    return balance(conn, balance_id)


def categories(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_category_row(row) for row in conn.execute(
        "SELECT * FROM categories WHERE archived_at IS NULL ORDER BY kind, name, id"
    ).fetchall()]


def category(conn: sqlite3.Connection, category_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM categories WHERE id = ?", (category_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"category {category_id} not found")
    return _category_row(row)


def create_category(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    name = _req_str(data.get("name"), "name")
    kind = _req_str(data.get("kind", "expense"), "kind")
    if kind not in CATEGORY_KINDS:
        raise ValidationProblem(f"kind must be one of {sorted(CATEGORY_KINDS)}")
    cur = conn.execute(
        "INSERT INTO categories (name, parent_id, kind, color) VALUES (?, ?, ?, ?)",
        (name, data.get("parent_id"), kind, _opt_str(data.get("color"), "color")),
    )
    conn.commit()
    return category(conn, int(cur.lastrowid))


def update_category(conn: sqlite3.Connection, category_id: int, payload: object) -> dict[str, Any]:
    category(conn, category_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("name", "color"):
        if key in data:
            fields[key] = _req_str(data[key], key) if key == "name" else _opt_str(data[key], key)
    if "parent_id" in data:
        fields["parent_id"] = data["parent_id"]
    if fields:
        conn.execute(
            f"UPDATE categories SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), category_id),
        )
        conn.commit()
    return category(conn, category_id)


# ---------------------------------------------------------------------------
# Transactions and rules
# ---------------------------------------------------------------------------


def _apply_rules(conn: sqlite3.Connection, description: str, counterparty: str,
                 amount_minor: int, currency: str) -> int | None:
    for rule in conn.execute(
        "SELECT * FROM transaction_rules WHERE enabled = 1 ORDER BY priority, id"
    ):
        field = rule["match_field"]
        value = {"description": description, "counterparty": counterparty or "",
                 "amount_minor": str(amount_minor), "currency": currency}.get(field, "")
        op = rule["match_op"]
        needle = str(rule["match_value"])
        matched = False
        try:
            if op == "contains":
                matched = needle.casefold() in value.casefold()
            elif op == "equals":
                matched = value.casefold() == needle.casefold()
            elif op == "starts_with":
                matched = value.casefold().startswith(needle.casefold())
            elif op == "regex":
                matched = bool(re.search(needle, value, re.IGNORECASE))
            elif op == "gt":
                matched = int(value) > int(needle)
            elif op == "lt":
                matched = int(value) < int(needle)
        except (ValueError, re.error):
            matched = False
        if matched:
            return rule["set_category_id"]
    return None


def insert_transaction(
    conn: sqlite3.Connection,
    *,
    account_id: int,
    posted_at: str,
    amount_minor: int,
    description: str,
    currency: str = "CZK",
    counterparty: str | None = None,
    category_id: int | None = None,
    source: str = "manual",
    external_id: str | None = None,
    meta: dict[str, Any] | None = None,
    checksum: str | None = None,
    imported_at: str | None = None,
    apply_rules: bool = True,
) -> tuple[dict[str, Any], bool]:
    """Insert one transaction. Returns (row, inserted?) — idempotent by dedupe hash."""
    account(conn, account_id)
    posted = _timestamp(posted_at, "posted_at") or ""
    if not posted:
        raise ValidationProblem("posted_at is required")
    desc = normalize_description(_text(description, "description"))
    if category_id is None and apply_rules:
        category_id = _apply_rules(conn, desc, counterparty or "", amount_minor, currency)
    digest = dedupe_hash(account_id, posted, amount_minor, desc)
    existing = conn.execute(
        "SELECT * FROM transactions WHERE account_id = ? AND dedupe_hash = ? AND deleted_at IS NULL",
        (account_id, digest),
    ).fetchone()
    if existing is None and external_id:
        # The partial unique index on (account_id, external_id) must win over
        # a changed description: a bank notice with the same message id is the
        # same transaction even if the displayed text was edited.
        existing = conn.execute(
            "SELECT * FROM transactions WHERE account_id = ? AND external_id = ? "
            "AND deleted_at IS NULL",
            (account_id, external_id),
        ).fetchone()
    if existing is not None:
        return _tx_row(existing), False
    cur = conn.execute(
        "INSERT INTO transactions (account_id, posted_at, amount_minor, currency, description, "
        "counterparty, category_id, dedupe_hash, meta_json, source, external_id, checksum, "
        "imported_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            account_id, posted, amount_minor, currency, desc, counterparty, category_id,
            digest, _meta(meta), source, external_id, checksum,
            imported_at or (_utc_now() if source != "manual" else None),
        ),
    )
    return _tx_row(_get(conn, "transactions", int(cur.lastrowid))), True


def transactions(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    q: str | None = None,
    uncategorized_only: bool = False,
    limit: int = 500,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if from_:
        clauses.append("posted_at >= ?")
        params.append(_timestamp(from_, "from"))
    if to:
        clauses.append("posted_at <= ?")
        params.append(_timestamp(to, "to"))
    if account_id is not None:
        clauses.append("account_id = ?")
        params.append(account_id)
    if category_id is not None:
        clauses.append("category_id = ?")
        params.append(category_id)
    if uncategorized_only:
        clauses.append("category_id IS NULL")
    if q:
        clauses.append("(LOWER(description) LIKE ? OR LOWER(counterparty) LIKE ?)")
        params.extend([f"%{q.lower()}%", f"%{q.lower()}%"])
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM transactions WHERE " + " AND ".join(clauses) +
        " ORDER BY posted_at DESC, id DESC LIMIT ?", params,
    ).fetchall()
    return [_tx_row(row) for row in rows]


def transaction(conn: sqlite3.Connection, tx_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM transactions WHERE id = ? AND deleted_at IS NULL", (tx_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"transaction {tx_id} not found")
    return _tx_row(row)


def create_transaction(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    account_id = data.get("account_id")
    if not isinstance(account_id, int):
        raise ValidationProblem("account_id is required")
    row, inserted = insert_transaction(
        conn,
        account_id=account_id,
        posted_at=_req_str(data.get("posted_at"), "posted_at"),
        amount_minor=_minor(data.get("amount_minor"), "amount_minor"),
        description=_text(data.get("description"), "description"),
        currency=_req_str(data.get("currency", "CZK"), "currency").upper(),
        counterparty=_opt_str(data.get("counterparty"), "counterparty"),
        category_id=data.get("category_id"),
        source=_req_str(data.get("source", "manual"), "source"),
        external_id=_opt_str(data.get("external_id"), "external_id"),
        meta=data.get("meta"),
        apply_rules=data.get("category_id") is None,
    )
    conn.commit()
    if not inserted:
        raise ConflictError("transaction already exists (dedupe hash match)")
    return row


def update_transaction(conn: sqlite3.Connection, tx_id: int, payload: object) -> dict[str, Any]:
    existing = transaction(conn, tx_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    if "category_id" in data:
        fields["category_id"] = data["category_id"]
    if "description" in data:
        fields["description"] = normalize_description(_text(data["description"], "description"))
        fields["dedupe_hash"] = dedupe_hash(
            int(existing["account_id"]), existing["posted_at"],
            int(existing["amount_minor"]), fields["description"],
        )
    for key in ("counterparty", "currency"):
        if key in data:
            fields[key] = _opt_str(data[key], key)
    if "meta" in data:
        fields["meta_json"] = _meta(data["meta"])
    if "posted_at" in data:
        fields["posted_at"] = _timestamp(data["posted_at"], "posted_at")
    if fields:
        fields["updated_at"] = _SQL_NOW
        conn.execute(
            f"UPDATE transactions SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), tx_id),
        )
        conn.commit()
    return transaction(conn, tx_id)


def rules(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_rule_row(row) for row in conn.execute(
        "SELECT * FROM transaction_rules ORDER BY priority, id"
    ).fetchall()]


def create_rule(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    field = _req_str(data.get("match_field"), "match_field")
    if field not in MATCH_FIELDS:
        raise ValidationProblem(f"match_field must be one of {sorted(MATCH_FIELDS)}")
    op = _req_str(data.get("match_op", "contains"), "match_op")
    if op not in MATCH_OPS:
        raise ValidationProblem(f"match_op must be one of {sorted(MATCH_OPS)}")
    cur = conn.execute(
        "INSERT INTO transaction_rules (priority, match_field, match_op, match_value, "
        "set_category_id, set_tags_json, enabled, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, " + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            int(data.get("priority", 100)), field, op,
            _req_str(data.get("match_value"), "match_value"),
            data.get("set_category_id"),
            _meta({"tags": data.get("set_tags") or []}),
            int(bool(data.get("enabled", True))),
        ),
    )
    conn.commit()
    return _rule_row(_get(conn, "transaction_rules", int(cur.lastrowid)))


def update_rule(conn: sqlite3.Connection, rule_id: int, payload: object) -> dict[str, Any]:
    _get(conn, "transaction_rules", rule_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("priority", "match_field", "match_op", "match_value", "set_category_id", "enabled"):
        if key in data:
            value = data[key]
            if key == "enabled":
                value = int(bool(value))
            fields[key] = value
    if "set_tags" in data:
        fields["set_tags_json"] = _meta({"tags": data["set_tags"] or []})
    if fields:
        fields["updated_at"] = _SQL_NOW
        conn.execute(
            f"UPDATE transaction_rules SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), rule_id),
        )
        conn.commit()
    return _rule_row(_get(conn, "transaction_rules", rule_id))


def delete_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    conn.execute("DELETE FROM transaction_rules WHERE id = ?", (rule_id,))
    conn.commit()


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------


def import_profiles(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM import_profiles ORDER BY name, id").fetchall()
    result = []
    for row in rows:
        data = _row(row)
        data["column_map"] = _meta_dict(data.pop("column_map_json", None))
        data["enabled"] = bool(data["enabled"])
        result.append(data)
    return result


def create_import_profile(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    cur = conn.execute(
        "INSERT INTO import_profiles (account_id, name, delimiter, encoding, date_format, "
        "decimal_sep, invert_amount, skip_rows, column_map_json, enabled, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, " + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            data.get("account_id"), _req_str(data.get("name"), "name"),
            _req_str(data.get("delimiter", ","), "delimiter"),
            _req_str(data.get("encoding", "utf-8"), "encoding"),
            _opt_str(data.get("date_format"), "date_format"),
            _req_str(data.get("decimal_sep", "."), "decimal_sep"),
            int(bool(data.get("invert_amount", False))),
            int(data.get("skip_rows", 0)),
            _meta(data.get("column_map") or {}),
            int(bool(data.get("enabled", True))),
        ),
    )
    conn.commit()
    return next(p for p in import_profiles(conn) if p["id"] == int(cur.lastrowid))


def update_import_profile(conn: sqlite3.Connection, profile_id: int, payload: object) -> dict[str, Any]:
    _get(conn, "import_profiles", profile_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("name", "delimiter", "encoding", "date_format", "decimal_sep"):
        if key in data:
            fields[key] = data[key]
    for key in ("invert_amount", "skip_rows", "enabled"):
        if key in data:
            fields[key] = int(bool(data[key])) if key != "skip_rows" else int(data[key])
    if "account_id" in data:
        fields["account_id"] = data["account_id"]
    if "column_map" in data:
        fields["column_map_json"] = _meta(data["column_map"])
    if fields:
        fields["updated_at"] = _SQL_NOW
        conn.execute(
            f"UPDATE import_profiles SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), profile_id),
        )
        conn.commit()
    return next(p for p in import_profiles(conn) if p["id"] == profile_id)


def import_batch(conn: sqlite3.Connection, batch_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM import_batches WHERE id = ?", (batch_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"import batch {batch_id} not found")
    data = _row(row)
    data["errors"] = json.loads(data.pop("error_json") or "[]")
    return data


def import_csv(
    conn: sqlite3.Connection,
    *,
    filename: str,
    csv_text: str,
    account_id: int,
    profile_id: int | None = None,
) -> dict[str, Any]:
    from app.integrations.csv_import import parse_csv_rows

    account(conn, account_id)
    profile: dict[str, Any] = {}
    if profile_id is not None:
        profile = next(
            (p for p in import_profiles(conn) if p["id"] == profile_id), {}
        )
    rows, errors = parse_csv_rows(csv_text, profile=profile)
    file_hash = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    cur = conn.execute(
        "INSERT INTO import_batches (account_id, profile_id, filename, file_hash, row_count, "
        "error_json, created_at) VALUES (?, ?, ?, ?, ?, ?, " + _SQL_NOW + ")",
        (account_id, profile_id, filename, file_hash, len(rows) + len(errors),
         json.dumps(errors, ensure_ascii=False)),
    )
    batch_id = int(cur.lastrowid)
    inserted = duplicates = 0
    for item in rows:
        _, was_inserted = insert_transaction(
            conn,
            account_id=account_id,
            posted_at=item["posted_at"],
            amount_minor=item["amount_minor"],
            description=item.get("description") or "",
            currency=item.get("currency") or "CZK",
            counterparty=item.get("counterparty"),
            source="csv",
            external_id=item.get("external_id"),
            checksum=file_hash,
            imported_at=_utc_now(),
        )
        if was_inserted:
            inserted += 1
        else:
            duplicates += 1
    conn.execute(
        "UPDATE import_batches SET inserted = ?, skipped_duplicate = ?, skipped_invalid = ? "
        "WHERE id = ?",
        (inserted, duplicates, len(errors), batch_id),
    )
    conn.commit()
    return import_batch(conn, batch_id)


# ---------------------------------------------------------------------------
# Budgets / derived views
# ---------------------------------------------------------------------------


def budgets(conn: sqlite3.Connection, month: str | None = None) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT b.*, c.name AS category_name FROM budgets b "
        "LEFT JOIN categories c ON c.id = b.category_id ORDER BY b.start_date, b.id"
    ).fetchall()
    result = []
    for row in rows:
        data = _row(row)
        start = data.get("start_date")
        end = data.get("end_date")
        if month:
            if start and start[:7] > month:
                continue
            if end and end[:7] < month:
                continue
        clauses = ["t.deleted_at IS NULL", "t.category_id = ?", "t.amount_minor < 0"]
        params: list[Any] = [data["category_id"]]
        if start:
            clauses.append("substr(t.posted_at, 1, 10) >= ?")
            params.append(start)
        if end:
            clauses.append("substr(t.posted_at, 1, 10) <= ?")
            params.append(end)
        elif month:
            clauses.append("substr(t.posted_at, 1, 7) = ?")
            params.append(month)
        spent = conn.execute(
            "SELECT COALESCE(SUM(-t.amount_minor), 0) AS n FROM transactions t WHERE " +
            " AND ".join(clauses), params,
        ).fetchone()["n"]
        data["spent_minor"] = int(spent)
        data["remaining_minor"] = int(data["amount_minor"]) - int(spent)
        data["name"] = data.get("category_name")
        data["category"] = data.get("category_name")
        result.append(data)
    return result


def create_budget(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    data = _require_dict(payload)
    cat = data.get("category_id")
    if not isinstance(cat, int):
        raise ValidationProblem("category_id is required")
    category(conn, cat)
    cur = conn.execute(
        "INSERT INTO budgets (category_id, period, amount_minor, currency, start_date, "
        "end_date, rollover, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, "
        + _SQL_NOW + ", " + _SQL_NOW + ")",
        (
            cat, _req_str(data.get("period", "monthly"), "period"),
            _minor(data.get("amount_minor"), "amount_minor", allow_negative=False),
            _req_str(data.get("currency", "CZK"), "currency").upper(),
            _date(data.get("start_date"), "start_date"),
            _date(data.get("end_date"), "end_date"),
            int(bool(data.get("rollover", False))),
        ),
    )
    conn.commit()
    return next(item for item in budgets(conn) if item["id"] == int(cur.lastrowid))


def update_budget(conn: sqlite3.Connection, budget_id: int, payload: object) -> dict[str, Any]:
    _get(conn, "budgets", budget_id)
    data = _require_dict(payload)
    fields: dict[str, Any] = {}
    for key in ("period", "currency"):
        if key in data:
            fields[key] = _req_str(data[key], key)
    if "amount_minor" in data:
        fields["amount_minor"] = _minor(data[key], key, allow_negative=False)
    for key in ("start_date", "end_date"):
        if key in data:
            fields[key] = _date(data[key], key)
    if "rollover" in data:
        fields["rollover"] = int(bool(data["rollover"]))
    if fields:
        fields["updated_at"] = _SQL_NOW
        conn.execute(
            f"UPDATE budgets SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), budget_id),
        )
        conn.commit()
    return next(item for item in budgets(conn) if item["id"] == budget_id)


def overview(conn: sqlite3.Connection, month: str) -> dict[str, Any]:
    if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
        raise ValidationProblem("month must be YYYY-MM")
    rows = conn.execute(
        "SELECT t.amount_minor, t.category_id, c.name AS category_name FROM transactions t "
        "LEFT JOIN categories c ON c.id = t.category_id "
        "WHERE t.deleted_at IS NULL AND substr(t.posted_at, 1, 7) = ?",
        (month,),
    ).fetchall()
    income = sum(int(r["amount_minor"]) for r in rows if int(r["amount_minor"]) > 0)
    expense = sum(-int(r["amount_minor"]) for r in rows if int(r["amount_minor"]) < 0)
    by_category: dict[str, dict[str, Any]] = {}
    for row in rows:
        if int(row["amount_minor"]) >= 0:
            continue
        key = row["category_name"] or "Uncategorized"
        entry = by_category.setdefault(key, {
            "category": key, "name": key, "category_name": key,
            "category_id": row["category_id"], "spent_minor": 0,
        })
        entry["spent_minor"] += -int(row["amount_minor"])
    return {
        "month": month,
        "income_minor": income,
        "expense_minor": expense,
        "net_minor": income - expense,
        "by_category": sorted(by_category.values(), key=lambda item: -item["spent_minor"]),
        "budgets": budgets(conn, month),
    }


def net_worth(conn: sqlite3.Connection) -> dict[str, Any]:
    by_currency: dict[str, int] = defaultdict(int)
    details: list[dict[str, Any]] = []
    today_iso = date.today().isoformat()
    for acc in accounts(conn):
        currency = acc["currency"]
        if acc["kind"] == "investment":
            row = conn.execute(
                "SELECT balance_minor FROM account_balances WHERE account_id = ? "
                "AND deleted_at IS NULL AND as_of_date <= ? ORDER BY as_of_date DESC, id DESC LIMIT 1",
                (acc["id"], today_iso),
            ).fetchone()
            value = int(row["balance_minor"]) if row else 0
            basis = "snapshot"
        else:
            row = conn.execute(
                "SELECT COALESCE(SUM(amount_minor), 0) AS n FROM transactions "
                "WHERE account_id = ? AND deleted_at IS NULL", (acc["id"],),
            ).fetchone()
            value = int(acc["opening_balance_minor"]) + int(row["n"])
            basis = "computed"
        by_currency[currency] += value
        details.append({"id": acc["id"], "account_id": acc["id"], "name": acc["name"],
                        "kind": acc["kind"], "currency": currency,
                        "value_minor": value, "balance_minor": value, "basis": basis})
    primary = "CZK"
    return {
        "total_minor": by_currency.get(primary, 0),
        "currency": primary,
        "by_currency": dict(by_currency),
        "as_of": today_iso,
        "accounts": details,
    }


def _value_at(conn: sqlite3.Connection, acc: sqlite3.Row, as_of: str) -> int:
    """Account value at a date, using snapshots for investments and ledger sum otherwise."""
    if acc["kind"] == "investment":
        row = conn.execute(
            "SELECT balance_minor FROM account_balances WHERE account_id = ? "
            "AND deleted_at IS NULL AND as_of_date <= ? ORDER BY as_of_date DESC, id DESC LIMIT 1",
            (acc["id"], as_of),
        ).fetchone()
        return int(row["balance_minor"]) if row else int(acc["opening_balance_minor"] or 0)
    row = conn.execute(
        "SELECT COALESCE(SUM(amount_minor), 0) AS n FROM transactions "
        "WHERE account_id = ? AND deleted_at IS NULL AND posted_at <= ?",
        (acc["id"], f"{as_of}T23:59:59Z"),
    ).fetchone()
    return int(acc["opening_balance_minor"] or 0) + int(row["n"])


def net_worth_delta(conn: sqlite3.Connection, from_date: str, to_date: str) -> dict[str, Any]:
    """Week/month net-worth movement derived from snapshots and ledger history."""
    start = _date(from_date, "from") or date.today().isoformat()
    end = _date(to_date, "to") or start
    details: list[dict[str, Any]] = []
    total_start = total_end = 0
    for acc in conn.execute("SELECT * FROM accounts WHERE archived_at IS NULL ORDER BY name, id"):
        a = _value_at(conn, acc, start)
        b = _value_at(conn, acc, end)
        total_start += a
        total_end += b
        details.append({
            "id": acc["id"], "name": acc["name"], "currency": acc["currency"],
            "from_minor": a, "to_minor": b, "delta_minor": b - a,
        })
    return {
        "from": start,
        "to": end,
        "currency": "CZK",
        "from_minor": total_start,
        "to_minor": total_end,
        "delta_minor": total_end - total_start,
        "accounts": details,
    }


def recurring(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [_row(row) for row in conn.execute(
        "SELECT s.*, a.name AS account_name, c.name AS category_name FROM recurring_series s "
        "LEFT JOIN accounts a ON a.id = s.account_id "
        "LEFT JOIN categories c ON c.id = s.category_id "
        "ORDER BY s.next_expected_at, s.merchant_key"
    ).fetchall()]


def promote_recurring(conn: sqlite3.Connection) -> dict[str, Any]:
    """Promote a merchant to a recurring series after 3 consistent occurrences."""
    since = (date.today() - timedelta(days=180)).isoformat()
    groups: dict[tuple[int, str], list[sqlite3.Row]] = defaultdict(list)
    for row in conn.execute(
        "SELECT account_id, counterparty, amount_minor, posted_at, category_id "
        "FROM transactions WHERE deleted_at IS NULL AND amount_minor < 0 "
        "AND substr(posted_at, 1, 10) >= ?", (since,),
    ):
        key = (int(row["account_id"]), normalize_description(row["counterparty"] or ""))
        if key[1]:
            groups[key].append(row)
    promoted = 0
    for (account_id, merchant), rows in groups.items():
        months = {r["posted_at"][:7] for r in rows}
        if len(rows) < 3 or len(months) < 3:
            continue
        avg = int(sum(int(r["amount_minor"]) for r in rows) / len(rows))
        last = max(r["posted_at"] for r in rows)
        try:
            last_date = date.fromisoformat(last[:10])
            next_expected = (last_date + timedelta(days=30)).isoformat()
        except ValueError:
            next_expected = None
        existing = conn.execute(
            "SELECT id FROM recurring_series WHERE account_id = ? AND merchant_key = ?",
            (account_id, merchant),
        ).fetchone()
        if existing is None:
            conn.execute(
                "INSERT INTO recurring_series (account_id, merchant_key, cadence, "
                "amount_minor_avg, next_expected_at, last_seen_at, category_id, status, "
                "confidence, created_at, updated_at) VALUES (?, ?, 'monthly', ?, ?, ?, ?, "
                "'active', 0.8, " + _SQL_NOW + ", " + _SQL_NOW + ")",
                (account_id, merchant, avg, next_expected, last,
                 rows[-1]["category_id"]),
            )
            promoted += 1
        else:
            conn.execute(
                "UPDATE recurring_series SET last_seen_at = ?, next_expected_at = ?, "
                "amount_minor_avg = ?, updated_at = " + _SQL_NOW + " WHERE id = ?",
                (last, next_expected, avg, existing["id"]),
            )
    conn.commit()
    return {"promoted": promoted, "candidates": len(groups)}


def uncategorized(conn: sqlite3.Connection, limit: int = 200) -> list[dict[str, Any]]:
    return transactions(conn, uncategorized_only=True, limit=limit)


def insights(conn: sqlite3.Connection, month: str | None = None) -> dict[str, Any]:
    today = date.today()
    month = month or today.strftime("%Y-%m")
    month_start = f"{month}-01"
    if today.month == 12:
        month_end = f"{today.year + 1}-01-01"
    else:
        month_end = f"{today.year}-{today.month + 1:02d}-01"
    days_in_month = (date.fromisoformat(month_end) - date.fromisoformat(month_start)).days
    day = today.isoformat()
    elapsed = max(1, (today - date.fromisoformat(month_start)).days + 1)
    mtd = conn.execute(
        "SELECT COALESCE(SUM(-amount_minor), 0) AS n FROM transactions "
        "WHERE deleted_at IS NULL AND amount_minor < 0 AND posted_at >= ? AND posted_at < ?",
        (month_start, month_end),
    ).fetchone()["n"]
    last30_start = (today - timedelta(days=30)).isoformat()
    last30 = conn.execute(
        "SELECT COALESCE(SUM(-amount_minor), 0) AS n FROM transactions "
        "WHERE deleted_at IS NULL AND amount_minor < 0 AND substr(posted_at, 1, 10) >= ?",
        (last30_start,),
    ).fetchone()["n"]
    prev_month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    drift: dict[str, dict[str, int]] = defaultdict(lambda: {"current": 0, "previous": 0})
    for row in conn.execute(
        "SELECT c.name AS category, substr(t.posted_at, 1, 7) AS m, "
        "SUM(-t.amount_minor) AS n FROM transactions t LEFT JOIN categories c ON c.id = t.category_id "
        "WHERE t.deleted_at IS NULL AND t.amount_minor < 0 "
        "AND substr(t.posted_at, 1, 7) IN (?, ?) GROUP BY category, m",
        (month, prev_month),
    ):
        key = row["category"] or "Uncategorized"
        drift[key]["current" if row["m"] == month else "previous"] = int(row["n"])
    categories_drift = [
        {"category": key, "name": key, "category_name": key, "description": key,
         "current_minor": values["current"],
         "previous_minor": values["previous"],
         "delta_minor": values["current"] - values["previous"]}
        for key, values in sorted(drift.items(), key=lambda item: -item[1]["current"])
    ]
    top_movers = sorted(
        categories_drift, key=lambda item: -abs(item["delta_minor"])
    )[:5]
    return {
        "month": month,
        "as_of": day,
        "burn_rate_minor": round(int(last30) / 30),
        "month_to_date_minor": int(mtd),
        "projected_month_end_minor": round(int(mtd) / elapsed * days_in_month),
        "category_drift": categories_drift,
        "top_movers": top_movers,
        "recurring_burden_minor": sum(
            int(r["amount_minor_avg"] or 0) for r in recurring(conn)
            if r["status"] == "active"
        ),
    }
