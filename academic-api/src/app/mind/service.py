"""Mind domain logic (design/10 §10.11).

Journal content stays in the filesystem vault (D1); ``journal_index`` holds
metadata only. Reading and learning tracks use fixed tables with a
``meta_json`` escape hatch and vocabulary-driven kinds (D11). ``deck_id`` is a
soft reference into ``cards.db`` — Mind never changes that schema (Phase E
acceptance).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from app.errors import NotFoundError, ValidationProblem

__all__ = [
    "create_learning",
    "create_reading",
    "delete_learning",
    "delete_reading",
    "journal_day",
    "journal_entries",
    "learning_tracks",
    "reading_items",
    "reindex_journal",
    "update_learning",
    "update_reading",
]

_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
READING_KINDS = frozenset({"book", "paper", "course", "podcast", "other"})
READING_STATUSES = frozenset({"planned", "reading", "finished", "abandoned"})
LEARNING_DOMAINS = frozenset({"language", "cert", "math", "quantum", "other"})
LEARNING_STATUSES = frozenset({"active", "paused", "done"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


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


def _date(value: object, field: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date")
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise ValidationProblem(f"{field} must be a YYYY-MM-DD date") from exc


def _int(value: object, field: str, *, minimum: int = 0, maximum: int | None = None) -> int | None:
    if value is None or value == "":
        return None
    # SQLite REAL columns read back as floats (40.0), so accept integral floats.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationProblem(f"{field} must be an integer")
    if float(value) != int(value):
        raise ValidationProblem(f"{field} must be an integer")
    number = int(value)
    if number < minimum or (maximum is not None and number > maximum):
        raise ValidationProblem(f"{field} is out of range")
    return number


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


def _enum(value: object, field: str, allowed: frozenset[str], default: str) -> str:
    raw = default if value is None else _req_str(value, field).casefold()
    if raw not in allowed:
        raise ValidationProblem(f"{field} must be one of {sorted(allowed)}")
    return raw


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def _reading_row(row: sqlite3.Row) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    return data


def _learning_row(row: sqlite3.Row, deck_name: str | None = None) -> dict[str, Any]:
    data = _row(row)
    data["meta"] = _meta_dict(data.pop("meta_json", None))
    data["deck_name"] = deck_name
    return data


def _get(conn: sqlite3.Connection, table: str, row_id: int) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"{table} row {row_id} not found")
    return row


# ---------------------------------------------------------------------------
# Journal (filesystem canonical, metadata indexed — D1)
# ---------------------------------------------------------------------------


def journal_entries(
    conn: sqlite3.Connection,
    *,
    from_: str | None = None,
    to: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if from_:
        clauses.append("entry_date >= ?")
        params.append(_date(from_, "from"))
    if to:
        clauses.append("entry_date <= ?")
        params.append(_date(to, "to"))
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM journal_index WHERE " + " AND ".join(clauses) +
        " ORDER BY entry_date DESC LIMIT ?", params,
    ).fetchall()
    results: list[dict[str, Any]] = []
    for row in rows:
        front = _meta_dict(row["frontmatter_json"])
        results.append({
            "date": row["entry_date"],
            "title": row["title"] or row["entry_date"],
            "path": row["path"],
            "word_count": row["word_count"],
            "mood": front.get("mood"),
            "energy": front.get("energy"),
            "wins": front.get("wins") if isinstance(front.get("wins"), list) else [],
            "gratitude": front.get("gratitude") if isinstance(front.get("gratitude"), list) else [],
            "highlight": front.get("highlight"),
            "tags": front.get("tags") if isinstance(front.get("tags"), list) else [],
            "frontmatter": front,
        })
    return results


def journal_day(
    conn: sqlite3.Connection,
    day: str,
    *,
    journal_dir: Path | None = None,
) -> dict[str, Any]:
    """One journal day: indexed metadata plus markdown content read from the vault.

    The file path from the index is resolved under ``journal_dir``; anything
    that escapes that root is treated as missing rather than read.
    """
    target = _date(day, "date") or day
    row = conn.execute(
        "SELECT * FROM journal_index WHERE entry_date = ? AND deleted_at IS NULL",
        (target,),
    ).fetchone()
    if row is None:
        return {"date": target, "written": False, "title": None, "path": None,
                "word_count": 0, "frontmatter": {}, "content": None}

    front = _meta_dict(row["frontmatter_json"])
    content: str | None = None
    if journal_dir is not None:
        root = journal_dir.resolve()
        candidate = (root / str(row["path"])).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            try:
                content = candidate.read_text(encoding="utf-8")
            except OSError:
                content = None
    return {
        "date": row["entry_date"],
        "written": True,
        "title": row["title"],
        "path": row["path"],
        "word_count": row["word_count"],
        "frontmatter": front,
        "content": content,
    }


def reindex_journal(
    conn: sqlite3.Connection,
    *,
    journal_dir: Path | None,
) -> dict[str, Any]:
    """Run the existing indexer on ``life.db``; returns its counters."""
    from app.journal.indexer import index_journal

    if journal_dir is None:
        raise ValidationProblem("OS_JOURNAL_DIR is not configured")
    stats = dict(index_journal(conn, journal_dir))
    # Keep the indexer's counters but expose the three fields the UI consumes.
    stats["removed"] = stats.get("tombstoned", 0)
    stats["warning_count"] = stats.get("warnings", 0)
    stats["warnings"] = (
        [f"{stats['warning_count']} warning(s) during indexing"]
        if stats["warning_count"] else []
    )
    return stats


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def reading_items(
    conn: sqlite3.Connection,
    *,
    kind: str | None = None,
    status: str | None = None,
    q: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if kind:
        clauses.append("LOWER(kind) = ?")
        params.append(_enum(kind, "kind", READING_KINDS, kind).casefold())
    if status:
        clauses.append("LOWER(status) = ?")
        params.append(_enum(status, "status", READING_STATUSES, status).casefold())
    if q and q.strip():
        clauses.append("(LOWER(title) LIKE ? OR LOWER(creator) LIKE ?)")
        pattern = f"%{q.strip().casefold()}%"
        params.extend([pattern, pattern])
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM reading_items WHERE " + " AND ".join(clauses) +
        " ORDER BY created_at DESC, id DESC LIMIT ?", params,
    ).fetchall()
    return [_reading_row(row) for row in rows]


def _reading_fields(data: dict[str, Any]) -> dict[str, Any]:
    status = _enum(data.get("status"), "status", READING_STATUSES, "planned")
    started = _date(data.get("started_on"), "started_on")
    finished = _date(data.get("finished_on"), "finished_on")
    progress = _int(data.get("progress_pct"), "progress_pct", minimum=0, maximum=100)
    if status == "finished":
        progress = 100
        # Default to today so the item lands in the current weekly review.
        finished = finished or started or date.today().isoformat()
    rating = _int(data.get("rating"), "rating", minimum=1, maximum=5)
    return {
        "kind": _enum(data.get("kind"), "kind", READING_KINDS, "book"),
        "title": _req_str(data.get("title"), "title"),
        "creator": _opt_str(data.get("creator"), "creator"),
        "status": status,
        "started_on": started,
        "finished_on": finished,
        "rating": rating,
        "notes": _opt_str(data.get("notes"), "notes"),
        "quotes": _opt_str(data.get("quotes"), "quotes"),
        "progress_pct": progress,
        "external_ref": _opt_str(data.get("external_ref"), "external_ref"),
        "meta_json": _meta(data.get("meta")),
        "source": _req_str(data.get("source", "local"), "source"),
    }


def create_reading(conn: sqlite3.Connection, payload: object) -> dict[str, Any]:
    fields = _reading_fields(_require_dict(payload))
    keys = list(fields)
    cur = conn.execute(
        "INSERT INTO reading_items (" + ", ".join(keys) + ", created_at, updated_at) VALUES (" +
        ", ".join(["?"] * len(keys)) + ", " + _SQL_NOW + ", " + _SQL_NOW + ")",
        tuple(fields.values()),
    )
    conn.commit()
    return _reading_row(_get(conn, "reading_items", int(cur.lastrowid)))


def update_reading(conn: sqlite3.Connection, item_id: int, payload: object) -> dict[str, Any]:
    existing = _reading_row(_get(conn, "reading_items", item_id))
    fields = _reading_fields({**existing, **_require_dict(payload)})
    fields["updated_at"] = _SQL_NOW
    conn.execute(
        "UPDATE reading_items SET " + ", ".join(f"{key} = ?" for key in fields) + " WHERE id = ?",
        (*fields.values(), item_id),
    )
    conn.commit()
    return _reading_row(_get(conn, "reading_items", item_id))


def delete_reading(conn: sqlite3.Connection, item_id: int) -> None:
    _get(conn, "reading_items", item_id)
    conn.execute(
        "UPDATE reading_items SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (item_id,)
    )
    conn.commit()


# ---------------------------------------------------------------------------
# Learning tracks
# ---------------------------------------------------------------------------


def learning_tracks(
    conn: sqlite3.Connection,
    *,
    domain: str | None = None,
    status: str | None = None,
    deck_names: dict[int, str] | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []
    if domain:
        clauses.append("LOWER(domain) = ?")
        params.append(_enum(domain, "domain", LEARNING_DOMAINS, domain).casefold())
    if status:
        clauses.append("LOWER(status) = ?")
        params.append(_enum(status, "status", LEARNING_STATUSES, status).casefold())
    params.append(limit)
    rows = conn.execute(
        "SELECT * FROM learning_tracks WHERE " + " AND ".join(clauses) +
        " ORDER BY created_at DESC, id DESC LIMIT ?", params,
    ).fetchall()
    names = deck_names or {}
    return [
        _learning_row(row, names.get(row["deck_id"]) if row["deck_id"] is not None else None)
        for row in rows
    ]


def _learning_fields(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": _req_str(data.get("name"), "name"),
        "domain": _enum(data.get("domain"), "domain", LEARNING_DOMAINS, "other"),
        "deck_id": _int(data.get("deck_id"), "deck_id", minimum=1),
        "area_id": _int(data.get("area_id"), "area_id", minimum=1),
        "status": _enum(data.get("status"), "status", LEARNING_STATUSES, "active"),
        "notes": _opt_str(data.get("notes"), "notes"),
        "target_date": _date(data.get("target_date"), "target_date"),
        "meta_json": _meta(data.get("meta")),
    }


def create_learning(
    conn: sqlite3.Connection,
    payload: object,
    *,
    deck_names: dict[int, str] | None = None,
) -> dict[str, Any]:
    fields = _learning_fields(_require_dict(payload))
    keys = list(fields)
    cur = conn.execute(
        "INSERT INTO learning_tracks (" + ", ".join(keys) + ", created_at, updated_at) VALUES (" +
        ", ".join(["?"] * len(keys)) + ", " + _SQL_NOW + ", " + _SQL_NOW + ")",
        tuple(fields.values()),
    )
    conn.commit()
    row = _get(conn, "learning_tracks", int(cur.lastrowid))
    names = deck_names or {}
    return _learning_row(row, names.get(row["deck_id"]) if row["deck_id"] is not None else None)


def update_learning(
    conn: sqlite3.Connection,
    track_id: int,
    payload: object,
    *,
    deck_names: dict[int, str] | None = None,
) -> dict[str, Any]:
    existing = _learning_row(_get(conn, "learning_tracks", track_id))
    fields = _learning_fields({**existing, **_require_dict(payload)})
    fields["updated_at"] = _SQL_NOW
    conn.execute(
        "UPDATE learning_tracks SET " + ", ".join(f"{key} = ?" for key in fields) + " WHERE id = ?",
        (*fields.values(), track_id),
    )
    conn.commit()
    row = _get(conn, "learning_tracks", track_id)
    names = deck_names or {}
    return _learning_row(row, names.get(row["deck_id"]) if row["deck_id"] is not None else None)


def delete_learning(conn: sqlite3.Connection, track_id: int) -> None:
    _get(conn, "learning_tracks", track_id)
    conn.execute(
        "UPDATE learning_tracks SET deleted_at = " + _SQL_NOW + " WHERE id = ?", (track_id,)
    )
    conn.commit()
