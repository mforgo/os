"""Lightweight SQLite migration runner for the six academic-api databases.

Design: design/01 §1.4 (cards.db / grades.db / jobs.db / meta.db, WAL,
foreign keys on), design/10 §10.6 (life.db + finance.db), design/05 §5.9
(simple SQL migrations — no alembic), design/03 §3.4 (idempotent imports and
checksummed provenance).

Contract:
- Every database carries its own ``migrations`` bookkeeping table with
  columns ``(db_name, version, name, applied_at)``.
- Migrations from :data:`MIGRATIONS` are applied in ascending version
  order, all pending ones inside a single transaction, and recorded there.
- Running twice is a no-op (returns ``[]``); an *applied* version that the
  registry no longer knows (downgraded binary / future schema) raises
  :class:`MigrationError` instead of silently diverging.

Public API: :data:`Migration`, :data:`MigrationError`, :data:`MIGRATIONS`,
:func:`apply_migrations`, :func:`applied_versions`.

Schema modules live next to this package (``cards_schema`` etc.) and each
expose a ``MIGRATIONS`` tuple of :class:`Migration` objects.
"""

from __future__ import annotations

import sqlite3

from . import (
    cards_schema,
    finance_schema,
    grades_schema,
    jobs_schema,
    life_schema,
    meta_schema,
)
from .base import Migration, MigrationError, utcnow

__all__ = [
    "MIGRATIONS",
    "Migration",
    "MigrationError",
    "apply_migrations",
    "applied_versions",
]

_MIGRATIONS_TABLE_SQL = """\
CREATE TABLE IF NOT EXISTS migrations (
    db_name    TEXT    NOT NULL,
    version    INTEGER NOT NULL,
    name       TEXT    NOT NULL,
    applied_at TEXT    NOT NULL,
    PRIMARY KEY (db_name, version)
)"""

#: Registry of migrations per database name (design/01 §1.4, design/10 §10.6).
MIGRATIONS: dict[str, tuple[Migration, ...]] = {
    "cards": cards_schema.MIGRATIONS,
    "grades": grades_schema.MIGRATIONS,
    "jobs": jobs_schema.MIGRATIONS,
    "meta": meta_schema.MIGRATIONS,
    "life": life_schema.MIGRATIONS,
    "finance": finance_schema.MIGRATIONS,
}


def _ordered(db_name: str) -> tuple[Migration, ...]:
    """Return migrations sorted ascending, rejecting duplicate versions."""
    try:
        migrations = MIGRATIONS[db_name]
    except KeyError:
        raise MigrationError(
            f"unknown database {db_name!r}; expected one of {tuple(sorted(MIGRATIONS))}"
        ) from None
    versions = [m.version for m in migrations]
    duplicates = sorted({v for v in versions if versions.count(v) > 1})
    if duplicates:
        raise MigrationError(f"{db_name}: duplicate migration version(s) {duplicates}")
    return tuple(sorted(migrations, key=lambda m: m.version))


def applied_versions(conn: sqlite3.Connection, db_name: str) -> dict[int, str]:
    """Return ``{version: name}`` already recorded for ``db_name``."""
    rows: list[tuple[int, str]] = conn.execute(
        "SELECT version, name FROM migrations WHERE db_name = ? ORDER BY version",
        (db_name,),
    ).fetchall()
    # Index access works for both tuple and sqlite3.Row factories.
    return {row[0]: row[1] for row in rows}


def apply_migrations(conn: sqlite3.Connection, db_name: str) -> list[int]:
    """Apply pending migrations for ``db_name``; return applied versions.

    Idempotent: a second call with everything applied returns ``[]``.
    Raises :class:`MigrationError` when the database records a version the
    registry does not know (i.e. the schema is newer than this code).
    """
    migrations = _ordered(db_name)

    # Bootstrap bookkeeping (idempotent). design/01 §1.4 lists `migrations`
    # under meta.db; every database keeps its own copy keyed by db_name.
    with conn:
        _ = conn.execute(_MIGRATIONS_TABLE_SQL)

    applied = applied_versions(conn, db_name)
    known = {m.version: m.name for m in migrations}
    unknown = sorted(v for v in applied if v not in known)
    if unknown:
        detail = ", ".join(f"v{v} ({applied[v]})" for v in unknown)
        raise MigrationError(
            f"{db_name}: database records migration(s) not present in the registry: "
            + f"{detail}. The schema is newer than this application code — "
            + "upgrade the app or restore a matching database."
        )

    pending = [m for m in migrations if m.version not in applied]
    if not pending:
        return []

    # One transaction for the whole batch. BEGIN explicitly so the batch is
    # atomic even for DDL-only migrations (legacy isolation levels do not
    # open transactions for DDL); failures roll everything back.
    if not conn.in_transaction:
        _ = conn.execute("BEGIN")
    applied_now: list[int] = []
    try:
        for migration in pending:
            migration.up(conn)
            _ = conn.execute(
                "INSERT INTO migrations (db_name, version, name, applied_at) VALUES (?, ?, ?, ?)",
                (db_name, migration.version, migration.name, utcnow()),
            )
            applied_now.append(migration.version)
    except BaseException:
        conn.rollback()
        raise
    conn.commit()
    return applied_now
