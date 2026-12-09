"""SQLite connection management for the academic-api databases.

Design: design/01 §1.4 (cards.db / grades.db / jobs.db / meta.db, WAL,
foreign keys on), design/10 §10.6 (life.db + finance.db added by the Life OS
expansion), design/06 §6.7 (``journal_mode=WAL``,
``synchronous=NORMAL``, ``busy_timeout=5000``), design/05 §5.9 (package
layout).

Public interface (consumed defensively by the Flask skeleton and
blueprints — these names are part of the contract):

- :data:`DB_NAMES` — the six database names.
- :func:`get_db` — connection for one database, cached on Flask ``g``
  for the current app context (fresh connection outside one), always
  pragmas-applied with an ``sqlite3.Row`` row factory.
- :func:`close_db` — Flask ``teardown_appcontext`` handler closing every
  connection opened in the current app context; safe no-op outside one.
- :func:`init_db` — creates the data directory and applies migrations to
  all six databases; registers :func:`close_db` when given an app.
- :func:`db_path` — filesystem path of one database file.

Guarantees:
- Import has **no side effects**: no files, no connections, no Flask
  state. Paths resolve lazily with the precedence: explicit ``config``
  argument → current Flask ``app.config`` → ``ACADEMIC_API_DATA_DIR``
  environment variable → ``app.config.default_data_dir()``.
- Every connection opens through the private :func:`_connect` helper, so
  the design/06 §6.7 pragmas are never skipped.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, cast

from .migrations import apply_migrations

if TYPE_CHECKING:
    from flask import Flask

__all__ = ["DB_NAMES", "close_db", "db_path", "get_db", "init_db"]

#: Names of the databases (design/01 §1.4 + design/10 §10.6), in canonical order.
DB_NAMES: tuple[str, ...] = ("cards", "grades", "jobs", "meta", "life", "finance")

#: Default database for ``get_db()`` (system state — design/01 §1.4).
DEFAULT_DB_NAME = "meta"

# Key under which per-app-context connections are cached on Flask's `g`.
_G_CONNECTIONS_KEY = "_academic_api_db_connections"

# Config keys consulted (in order) for the data directory.
_DATA_DIR_KEYS = (
    "DATA_DIR",
    "ACADEMIC_API_DATA_DIR",
    "DATABASE_DIR",
    "DB_DIR",
    "data_dir",
)
# Config keys expected to hold an AppConfig-like object with `.data_dir`
# (`ACADEMIC_API` is where the app factory parks its `AppConfig`).
_CONFIG_OBJECT_KEYS = (
    "ACADEMIC_API",
    "ACADEMIC_CONFIG",
    "APP_CONFIG",
    "ACADEMIC_API_CONFIG",
)


def _connect(path: Path) -> sqlite3.Connection:
    """Open ``path`` applying every mandated pragma (design/06 §6.7).

    Single choke point for connection creation — ``get_db`` and
    ``init_db`` both go through here so pragmas can never be skipped.
    The parent directory must already exist (``init_db`` creates it);
    opening must never conjure up a data directory on its own, so a
    readiness probe cannot mask a missing mount (design/07 §7.2.1).
    """
    conn = sqlite3.connect(str(path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    _ = conn.execute("PRAGMA journal_mode=WAL")
    _ = conn.execute("PRAGMA synchronous=NORMAL")
    _ = conn.execute("PRAGMA busy_timeout=5000")
    _ = conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _as_dir(value: object) -> Path | None:
    if isinstance(value, str) and value:
        return Path(value)
    if isinstance(value, Path):
        return value
    return None


def _dir_from_object(obj: object) -> Path | None:
    """Extract a data directory from an AppConfig-like object."""
    return _as_dir(getattr(obj, "data_dir", None))


def _dir_from_config(config: object) -> Path | None:
    """Extract a data directory from a config mapping / object / path."""
    raw: object = config
    direct = _as_dir(raw)
    if direct is not None:
        return direct
    if isinstance(raw, Mapping):
        mapping = cast("Mapping[str, object]", raw)
        for key in _DATA_DIR_KEYS:
            found = _as_dir(mapping.get(key))
            if found is not None:
                return found
        for key in _CONFIG_OBJECT_KEYS:
            candidate: object = mapping.get(key)
            if candidate is not None:
                inner = _dir_from_object(candidate)
                if inner is not None:
                    return inner
    fallback = cast("object", raw)
    return _dir_from_object(fallback)


def _current_app_config() -> object:
    """The current Flask app's config, or ``None`` outside an app context."""
    try:
        from flask import current_app, has_app_context
    except ImportError:  # pragma: no cover - flask is a hard dep, but be safe
        return None
    if not has_app_context():
        return None
    return current_app.config


def _data_dir(config: object = None) -> Path:
    """Resolve the data directory (precedence in the module docstring)."""
    resolved = _dir_from_config(config)
    if resolved is not None:
        return resolved
    resolved = _dir_from_config(_current_app_config())
    if resolved is not None:
        return resolved
    env = os.environ.get("ACADEMIC_API_DATA_DIR")
    if env:
        return Path(env)
    try:
        from .config import default_data_dir
    except ImportError:  # pragma: no cover - only if package is broken
        return Path.home() / ".local" / "share" / "academic-os" / "data"
    return default_data_dir()


def db_path(name: str, config: object = None) -> Path:
    """Absolute path of the ``name`` database file (``name`` ∈ DB_NAMES).

    ``config`` may be a mapping (Flask ``app.config``), an object with a
    ``data_dir`` attribute (``AppConfig``), or a directory path. When
    omitted, resolution falls back to the app context / environment /
    package default (see module docstring).
    """
    if name not in DB_NAMES:
        raise ValueError(f"unknown database {name!r}; expected one of {DB_NAMES}")
    return _data_dir(config) / f"{name}.db"


def _g_connections() -> dict[str, sqlite3.Connection] | None:
    """Per-app-context connection cache on Flask ``g``; ``None`` outside."""
    try:
        from flask import g, has_app_context
    except ImportError:  # pragma: no cover - flask is a hard dep, but be safe
        return None
    if not has_app_context():
        return None
    store = cast(
        "dict[str, sqlite3.Connection] | None",
        getattr(g, _G_CONNECTIONS_KEY, None),
    )
    if store is None:
        store = {}
        setattr(g, _G_CONNECTIONS_KEY, store)
    return store


def get_db(name: str = "meta") -> sqlite3.Connection:
    """Return a connection to the ``name`` database (``name`` ∈ DB_NAMES).

    Inside an active Flask app context the connection is cached on ``g``
    and reused for the lifetime of the context (closed by
    :func:`close_db` on teardown); outside one a fresh connection is
    returned and the caller owns it. Every connection is opened via
    :func:`_connect`, so the WAL / ``synchronous`` / ``busy_timeout`` /
    ``foreign_keys`` pragmas and the ``sqlite3.Row`` row factory always
    apply.
    """
    if name not in DB_NAMES:
        raise ValueError(f"unknown database {name!r}; expected one of {DB_NAMES}")
    store = _g_connections()
    if store is None:
        return _connect(db_path(name))
    conn = store.get(name)
    if conn is None:
        conn = _connect(db_path(name))
        store[name] = conn
    return conn


def close_db(exc: BaseException | None = None) -> None:
    """Close all connections opened in the current app context.

    Matches the Flask ``teardown_appcontext`` handler signature (``exc``
    is accepted for compatibility and ignored). Outside an app context —
    or when no connection was ever opened — this is a safe no-op.
    """
    _ = exc  # referenced for the Flask teardown signature
    store = _g_connections()
    if store is None:
        return
    for conn in list(store.values()):
        try:
            conn.close()
        except sqlite3.ProgrammingError:  # already closed
            pass
    store.clear()


def init_db(app: Flask | None = None) -> None:
    """Create the data directory and migrate all six databases.

    Callable from the app factory (``init_db(app)`` — also registers
    :func:`close_db` as an app-context teardown handler, on top of any
    handler the factory registers itself) and directly from tests. With
    ``app=None`` the data directory resolves from the active app context,
    ``ACADEMIC_API_DATA_DIR``, or the package default — tests must always
    pass a tmp-rooted app/config/env so no real data dir is touched.
    """
    if app is None:
        try:
            from flask import current_app, has_app_context
        except ImportError:  # pragma: no cover - flask is a hard dep
            pass
        else:
            if has_app_context():
                app = current_app
    config: object = app.config if app is not None else None
    data_dir = _data_dir(config)
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in DB_NAMES:
        conn = _connect(db_path(name, config))
        try:
            _ = apply_migrations(conn, name)
        finally:
            conn.close()
    if app is not None:
        _ = app.teardown_appcontext(close_db)
