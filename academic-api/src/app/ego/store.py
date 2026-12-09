"""Persistence for Ego Jinpachi conversations, nudges and cursor state.

All rows live in ``meta.db`` (migration v7, design/11 §11.5). The module is a
thin, honest CRUD layer: no LLM or network calls, no formatting decisions.
``record_nudge`` returns ``None`` on a duplicate dedupe key, which is how the
job layer makes a retried scheduled run a no-op instead of a second message.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "add_message",
    "count_nudges_since",
    "get_or_create_conversation",
    "history",
    "last_sent_nudge_at",
    "list_messages",
    "nudge_exists",
    "record_nudge",
    "recent_nudges",
    "set_nudge_status",
    "state_get",
    "state_set",
]

_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _conversation_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "channel": row["channel"],
        "external_id": row["external_id"],
        "title": row["title"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_or_create_conversation(
    conn: sqlite3.Connection,
    *,
    channel: str,
    external_id: str = "",
    title: str = "",
) -> dict[str, Any]:
    """Find the channel conversation, creating it on first use."""
    row = conn.execute(
        "SELECT * FROM ego_conversations WHERE channel = ? AND external_id = ?",
        (channel, external_id),
    ).fetchone()
    if row is not None:
        return _conversation_dict(row)
    now = utc_now()
    with conn:
        cur = conn.execute(
            "INSERT INTO ego_conversations (channel, external_id, title, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (channel, external_id, title, now, now),
        )
    row = conn.execute(
        "SELECT * FROM ego_conversations WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return _conversation_dict(row)


def add_message(
    conn: sqlite3.Connection,
    conversation_id: int,
    *,
    role: str,
    content: str,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one message and bump the conversation's ``updated_at``."""
    now = utc_now()
    with conn:
        cur = conn.execute(
            "INSERT INTO ego_messages (conversation_id, role, content, meta_json, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (conversation_id, role, content, json.dumps(meta or {}), now),
        )
        conn.execute(
            "UPDATE ego_conversations SET updated_at = ? WHERE id = ?",
            (now, conversation_id),
        )
    row = conn.execute("SELECT * FROM ego_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _message_dict(row)


def _message_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        meta = json.loads(row["meta_json"] or "{}")
    except ValueError:
        meta = {}
    return {
        "id": int(row["id"]),
        "conversation_id": int(row["conversation_id"]),
        "role": row["role"],
        "content": row["content"],
        "meta": meta,
        "created_at": row["created_at"],
    }


def history(conn: sqlite3.Connection, conversation_id: int, *, limit: int = 20) -> list[dict[str, Any]]:
    """Return the last ``limit`` messages in chronological order."""
    rows = conn.execute(
        "SELECT * FROM ego_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT ?",
        (conversation_id, min(max(int(limit), 1), 200)),
    ).fetchall()
    return [_message_dict(row) for row in reversed(rows)]


def list_messages(
    conn: sqlite3.Connection,
    *,
    channel: str = "web",
    external_id: str = "",
    limit: int = 50,
) -> list[dict[str, Any]]:
    row = conn.execute(
        "SELECT id FROM ego_conversations WHERE channel = ? AND external_id = ?",
        (channel, external_id),
    ).fetchone()
    if row is None:
        return []
    return history(conn, int(row["id"]), limit=limit)


def nudge_exists(conn: sqlite3.Connection, dedupe_key: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM ego_nudges WHERE dedupe_key = ? LIMIT 1", (dedupe_key,)
    ).fetchone()
    return row is not None


def record_nudge(
    conn: sqlite3.Connection,
    *,
    kind: str,
    severity: int,
    dedupe_key: str,
    message: str,
    context: dict[str, Any] | None = None,
    channel: str = "telegram",
) -> dict[str, Any] | None:
    """Insert a pending nudge; return ``None`` when the dedupe key already exists."""
    now = utc_now()
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO ego_nudges "
                "(kind, severity, dedupe_key, message, context_json, channel, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)",
                (
                    kind,
                    int(severity),
                    dedupe_key,
                    message,
                    json.dumps(context or {}, default=str),
                    channel,
                    now,
                ),
            )
    except sqlite3.IntegrityError:
        return None
    row = conn.execute("SELECT * FROM ego_nudges WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _nudge_dict(row)


def set_nudge_status(
    conn: sqlite3.Connection,
    nudge_id: int,
    *,
    status: str,
    error: str | None = None,
    sent_at: str | None = None,
) -> dict[str, Any]:
    with conn:
        conn.execute(
            "UPDATE ego_nudges SET status = ?, error = ?, sent_at = ? WHERE id = ?",
            (status, error, sent_at, nudge_id),
        )
    row = conn.execute("SELECT * FROM ego_nudges WHERE id = ?", (nudge_id,)).fetchone()
    return _nudge_dict(row)


def _nudge_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        context = json.loads(row["context_json"] or "{}")
    except ValueError:
        context = {}
    return {
        "id": int(row["id"]),
        "kind": row["kind"],
        "severity": int(row["severity"]),
        "dedupe_key": row["dedupe_key"],
        "message": row["message"],
        "context": context,
        "channel": row["channel"],
        "status": row["status"],
        "error": row["error"],
        "sent_at": row["sent_at"],
        "created_at": row["created_at"],
    }


def recent_nudges(conn: sqlite3.Connection, *, limit: int = 20) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM ego_nudges ORDER BY id DESC LIMIT ?",
        (min(max(int(limit), 1), 200),),
    ).fetchall()
    return [_nudge_dict(row) for row in rows]


def count_nudges_since(conn: sqlite3.Connection, since: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM ego_nudges WHERE created_at >= ?", (since,)
    ).fetchone()
    return int(row[0]) if row else 0


def last_sent_nudge_at(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT MAX(sent_at) FROM ego_nudges WHERE status = 'sent'"
    ).fetchone()
    return row[0] if row and row[0] else None


def state_get(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM ego_state WHERE key = ?", (key,)).fetchone()
    return str(row[0]) if row is not None else default


def state_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    with conn:
        conn.execute(
            "INSERT INTO ego_state (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, utc_now()),
        )
