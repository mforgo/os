"""finance.db schema — the Money domain (design/10 §10.9).

Money is stored as integer minor units plus an ISO-4217 currency (D7).
Balances are never summed from an authoritative ledger except for transaction
accounts; investment accounts (Portu) use explicit balance snapshots. Every
table carries ``meta_json`` where the design calls for extensibility (D11).

External-data tables follow the shared provenance contract (design/03 §3.4):
``source`` / ``external_id`` / ``checksum`` / ``fetched_at`` / ``deleted_at``.
Ingestion (email → PSD2 → CSV) all funnels through the same dedupe key.

The ``migrations`` bookkeeping table is bootstrapped by the runner, not here.
Only ``--`` line comments and no semicolons inside string literals.
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

_FINANCE_SCHEMA = f"""\
CREATE TABLE accounts (
    id                   INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL,
    kind                 TEXT NOT NULL DEFAULT 'checking',
    institution          TEXT,
    currency             TEXT NOT NULL DEFAULT 'CZK',
    iban_last4           TEXT,
    opening_balance_minor INTEGER NOT NULL DEFAULT 0,
    source               TEXT NOT NULL DEFAULT 'local',
    external_id          TEXT,
    meta_json            TEXT NOT NULL DEFAULT '{{}}',
    archived_at          TEXT,
    created_at           TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at           TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE account_balances (
    id            INTEGER PRIMARY KEY,
    account_id    INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    as_of_date    TEXT NOT NULL,
    balance_minor INTEGER NOT NULL,
    currency      TEXT NOT NULL DEFAULT 'CZK',
    note          TEXT,
    source        TEXT NOT NULL DEFAULT 'manual',
    external_id   TEXT,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at    TEXT
);

CREATE UNIQUE INDEX ux_account_balances_date ON account_balances(account_id, as_of_date)
    WHERE external_id IS NULL;
CREATE INDEX idx_balances_account ON account_balances(account_id, as_of_date);

CREATE TABLE categories (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    parent_id   INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    kind        TEXT NOT NULL DEFAULT 'expense',
    color       TEXT,
    archived_at TEXT
);

CREATE TABLE transactions (
    id               INTEGER PRIMARY KEY,
    account_id       INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    posted_at        TEXT NOT NULL,
    amount_minor     INTEGER NOT NULL,
    currency         TEXT NOT NULL DEFAULT 'CZK',
    description      TEXT NOT NULL DEFAULT '',
    counterparty     TEXT,
    category_id      INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    transfer_group_id TEXT,
    dedupe_hash      TEXT NOT NULL,
    meta_json        TEXT NOT NULL DEFAULT '{{}}',
    source           TEXT NOT NULL DEFAULT 'manual',
    external_id      TEXT,
    checksum         TEXT,
    imported_at      TEXT,
    created_at       TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at       TEXT NOT NULL DEFAULT ({_NOW}),
    deleted_at       TEXT,
    UNIQUE (account_id, dedupe_hash)
);

CREATE UNIQUE INDEX ux_transactions_external
    ON transactions(account_id, external_id) WHERE external_id IS NOT NULL;
CREATE INDEX idx_tx_account_posted ON transactions(account_id, posted_at);
CREATE INDEX idx_tx_category ON transactions(category_id, posted_at);

CREATE TABLE import_profiles (
    id               INTEGER PRIMARY KEY,
    account_id       INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    name             TEXT NOT NULL,
    delimiter        TEXT NOT NULL DEFAULT ',',
    encoding         TEXT NOT NULL DEFAULT 'utf-8',
    date_format      TEXT,
    decimal_sep      TEXT NOT NULL DEFAULT '.',
    invert_amount    INTEGER NOT NULL DEFAULT 0,
    skip_rows        INTEGER NOT NULL DEFAULT 0,
    column_map_json  TEXT NOT NULL DEFAULT '{{}}',
    enabled          INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at       TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE import_batches (
    id                INTEGER PRIMARY KEY,
    account_id        INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    profile_id        INTEGER REFERENCES import_profiles(id) ON DELETE SET NULL,
    filename          TEXT,
    file_hash         TEXT NOT NULL,
    row_count         INTEGER NOT NULL DEFAULT 0,
    inserted          INTEGER NOT NULL DEFAULT 0,
    skipped_duplicate INTEGER NOT NULL DEFAULT 0,
    skipped_invalid   INTEGER NOT NULL DEFAULT 0,
    error_json        TEXT NOT NULL DEFAULT '[]',
    created_at        TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE transaction_rules (
    id               INTEGER PRIMARY KEY,
    priority         INTEGER NOT NULL DEFAULT 100,
    match_field      TEXT NOT NULL,
    match_op         TEXT NOT NULL DEFAULT 'contains',
    match_value      TEXT NOT NULL,
    set_category_id  INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    set_tags_json    TEXT NOT NULL DEFAULT '[]',
    enabled          INTEGER NOT NULL DEFAULT 1,
    created_at       TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at       TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE INDEX idx_rules_priority ON transaction_rules(priority, id);

CREATE TABLE budgets (
    id            INTEGER PRIMARY KEY,
    category_id   INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    period        TEXT NOT NULL DEFAULT 'monthly',
    amount_minor  INTEGER NOT NULL,
    currency      TEXT NOT NULL DEFAULT 'CZK',
    start_date    TEXT,
    end_date      TEXT,
    rollover      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at    TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE recurring_series (
    id                INTEGER PRIMARY KEY,
    account_id        INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    merchant_key      TEXT NOT NULL,
    cadence           TEXT,
    amount_minor_avg  INTEGER,
    next_expected_at  TEXT,
    last_seen_at      TEXT,
    category_id       INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    status            TEXT NOT NULL DEFAULT 'active',
    confidence        REAL,
    created_at        TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at        TEXT NOT NULL DEFAULT ({_NOW}),
    UNIQUE (account_id, merchant_key)
);
"""

MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="finance_schema", up=lambda conn: run_script(conn, _FINANCE_SCHEMA)),
)
