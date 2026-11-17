"""Metadata-only full-text search over meta.db (design/10 §10.13, C5).

``unicode61 remove_diacritics 2`` makes ``zkouska`` match ``zkouška``. Only
titles and short summaries are indexed — journal bodies and finance amounts
are deliberately excluded (privacy + simplicity). The index is maintained
explicitly because the migration runner cannot host trigger bodies (they
contain semicolons, which the script splitter would break).
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .errors import ValidationProblem

__all__ = ["delete_document", "search", "upsert_document"]

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def upsert_document(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: int,
    title: str,
    body: str = "",
) -> None:
    """Insert or refresh one search document and its FTS index row."""
    row = conn.execute(
        "SELECT id, title, body FROM search_docs WHERE entity_type = ? AND entity_id = ?",
        (entity_type, entity_id),
    ).fetchone()
    with conn:
        if row is not None:
            rowid = int(row["id"])
            conn.execute(
                "INSERT INTO search_fts(search_fts, rowid, title, body) "
                "VALUES ('delete', ?, ?, ?)",
                (rowid, row["title"], row["body"]),
            )
            conn.execute(
                "UPDATE search_docs SET title = ?, body = ?, "
                "updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
                (title, body, rowid),
            )
        else:
            cur = conn.execute(
                "INSERT INTO search_docs (entity_type, entity_id, title, body) "
                "VALUES (?, ?, ?, ?)",
                (entity_type, entity_id, title, body),
            )
            rowid = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO search_fts(rowid, title, body) VALUES (?, ?, ?)",
            (rowid, title, body),
        )


def delete_document(conn: sqlite3.Connection, entity_type: str, entity_id: int) -> None:
    """Remove a document and its FTS row (idempotent)."""
    row = conn.execute(
        "SELECT id, title, body FROM search_docs WHERE entity_type = ? AND entity_id = ?",
        (entity_type, entity_id),
    ).fetchone()
    if row is None:
        return
    with conn:
        conn.execute(
            "INSERT INTO search_fts(search_fts, rowid, title, body) "
            "VALUES ('delete', ?, ?, ?)",
            (row["id"], row["title"], row["body"]),
        )
        conn.execute("DELETE FROM search_docs WHERE id = ?", (row["id"],))


def search(conn: sqlite3.Connection, query: str, limit: int = 50) -> dict[str, Any]:
    """Return diacritic-insensitive matches over indexed titles/summaries."""
    if not isinstance(query, str) or not query.strip():
        raise ValidationProblem("q is required")
    terms = _WORD_RE.findall(query)
    if not terms:
        return {"query": query, "results": []}
    # Quote + prefix each term: prevents FTS syntax errors from user input and
    # tolerates partial words. AND keeps results focused (friction budget).
    match = " AND ".join(f'"{term}"*' for term in terms)
    rows = conn.execute(
        "SELECT sd.entity_type, sd.entity_id, sd.title, sd.body "
        "FROM search_fts f JOIN search_docs sd ON sd.id = f.rowid "
        "WHERE search_fts MATCH ? ORDER BY rank LIMIT ?",
        (match, min(max(limit, 1), 200)),
    ).fetchall()
    return {
        "query": query,
        "results": [
            {
                "entity_type": row["entity_type"],
                "entity_id": row["entity_id"],
                "title": row["title"],
                "body": row["body"],
            }
            for row in rows
        ],
    }
