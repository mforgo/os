"""Shared building blocks for the academic-api migration runner.

The runner itself lives in :mod:`app.migrations` (registry +
``apply_migrations``); this module exists so schema modules can import
:class:`Migration` without a circular import through the package
``__init__``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

__all__ = ["Migration", "MigrationError", "run_script", "utcnow"]


class MigrationError(RuntimeError):
    """Raised when the migration registry and database state diverge."""


@dataclass(frozen=True)
class Migration:
    """A single versioned schema change for one database.

    ``up`` receives the open connection; DDL inside it runs inside the
    caller's transaction (SQLite DDL is transactional), so a failing
    migration rolls back cleanly. ``down`` is optional bookkeeping for
    future rollbacks — the runner never calls it.
    """

    version: int
    name: str
    up: Callable[[sqlite3.Connection], None]
    down: Callable[[sqlite3.Connection], None] | None = None


def utcnow() -> str:
    """UTC timestamp in the manifest format used across the design docs."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def run_script(conn: sqlite3.Connection, script: str) -> None:
    """Execute a multi-statement SQL script inside the caller's transaction.

    ``sqlite3.Connection.executescript`` issues an implicit ``COMMIT``
    first, which would break the batch atomicity of ``apply_migrations``;
    statements are therefore split and executed one by one. Schema scripts
    use only ``--`` line comments (stripped here) and keep semicolons out
    of string literals, so splitting on ``;`` is safe.
    """
    lines = [line for line in script.splitlines() if not line.lstrip().startswith("--")]
    for statement in "\n".join(lines).split(";"):
        statement = statement.strip()
        if statement:
            _ = conn.execute(statement)
