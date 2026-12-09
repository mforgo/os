"""Notification creation and delivery (design/10 §10.13, §10.18, O6).

Notifications are persisted in ``meta.db.notifications``. In-app rows are
read directly by ``GET /system/notifications``; email rows are delivered by
:func:`dispatch_pending`, which is idempotent (a row is marked ``sent`` only
after a successful send) and failure-isolated (one bad address never blocks
the batch).

SMTP settings come from :class:`app.config.AppConfig` (``OS_SMTP_*`` and
``OS_NOTIFY_EMAIL``); no secrets are stored in the database or logs. Delivery
is a no-op with a clear ``skipped`` result when email is not configured, so a
fresh install boots without SMTP credentials (O6 is an exit criterion, not a
prerequisite).
"""

from __future__ import annotations

import smtplib
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any

from .errors import NotFoundError, ValidationProblem

__all__ = [
    "create_notification",
    "create_due_notification",
    "dispatch_pending",
    "mark_read",
    "list_notifications",
]

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

Mailer = Callable[[str, str, str, str, str, int], None]
"""Signature: (host, user, password, recipient, subject, body, port)."""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _config(app: Any) -> Any:
    cfg = getattr(app, "config", {}).get("ACADEMIC_API")
    return cfg


def create_notification(
    conn: sqlite3.Connection,
    *,
    kind: str,
    title: str,
    body: str = "",
    entity_type: str | None = None,
    entity_id: int | None = None,
    scheduled_for: str | None = None,
    channel: str = "inapp",
) -> dict[str, Any]:
    """Insert one pending notification row and return it as a dict."""
    if channel not in ("inapp", "email", "ntfy", "telegram"):
        raise ValidationProblem(f"unsupported notification channel: {channel}")
    with conn:
        cur = conn.execute(
            "INSERT INTO notifications "
            "(kind, title, body, entity_type, entity_id, scheduled_for, channel, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')",
            (kind, title, body, entity_type, entity_id, scheduled_for, channel),
        )
    row = conn.execute(
        "SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    return _notification_dict(row)


def create_due_notification(
    conn: sqlite3.Connection,
    *,
    title: str,
    body: str,
    due_at: str | None,
    commitment_id: int,
    channels: tuple[str, ...] = ("inapp", "email"),
) -> list[dict[str, Any]]:
    """Create the in-app + email notices for a due commitment (Phase A gate).

    Both channels are created as pending rows; actual delivery happens in
    :func:`dispatch_pending`. Keeping creation and delivery separate means a
    task appears in the UI immediately even when SMTP is down.
    """
    created: list[dict[str, Any]] = []
    for channel in channels:
        created.append(
            create_notification(
                conn,
                kind="task_due",
                title=title,
                body=body,
                entity_type="commitment",
                entity_id=commitment_id,
                scheduled_for=due_at,
                channel=channel,
            )
        )
    return created


def list_notifications(
    conn: sqlite3.Connection, *, include_read: bool = True, limit: int = 50
) -> list[dict[str, Any]]:
    where = "" if include_read else "WHERE read_at IS NULL AND status != 'read'"
    rows = conn.execute(
        f"SELECT * FROM notifications {where} "
        "ORDER BY (scheduled_for IS NULL), scheduled_for, id DESC LIMIT ?",
        (min(max(limit, 1), 200),),
    ).fetchall()
    return [_notification_dict(row) for row in rows]


def mark_read(conn: sqlite3.Connection, notification_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM notifications WHERE id = ?", (notification_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"notification {notification_id} not found")
    with conn:
        conn.execute(
            "UPDATE notifications SET read_at = ?, status = 'read' WHERE id = ?",
            (utc_now(), notification_id),
        )
    return _notification_dict(
        conn.execute(
            "SELECT * FROM notifications WHERE id = ?", (notification_id,)
        ).fetchone()
    )


def _notification_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "kind": row["kind"],
        "title": row["title"],
        "body": row["body"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "scheduled_for": row["scheduled_for"],
        "sent_at": row["sent_at"],
        "read_at": row["read_at"],
        "channel": row["channel"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def smtp_send(
    host: str,
    user: str,
    password: str,
    recipient: str,
    subject: str,
    body: str,
    port: int,
) -> None:
    """Default mailer: SMTP + STARTTLS when available, plain otherwise.

    Kept as a module-level function so tests can monkeypatch it (or pass a
    replacement to :func:`dispatch_pending`) without touching SMTP.
    """
    message = EmailMessage()
    message["From"] = user or "academic-os@localhost"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(host, port, timeout=10) as client:
        if port == 587:
            client.starttls()
        if user and password:
            client.login(user, password)
        client.send_message(message)


def dispatch_pending(
    conn: sqlite3.Connection,
    app: Any,
    *,
    mailer: Mailer | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Deliver pending email notifications; return a status summary.

    ``mailer`` defaults to :func:`smtp_send`. When SMTP is not configured the
    rows are left pending and the summary reports ``skipped`` (never a 500).
    In-app rows need no delivery: they are already visible through the API.
    """
    send = mailer or smtp_send
    cfg = _config(app)
    host = getattr(cfg, "smtp_host", "") or ""
    port = int(getattr(cfg, "smtp_port", 587) or 587)
    user = getattr(cfg, "smtp_user", "") or ""
    password = getattr(cfg, "smtp_password", "") or ""
    recipient = getattr(cfg, "notify_email", "") or ""

    pending = conn.execute(
        "SELECT * FROM notifications WHERE channel = 'email' AND status = 'pending' "
        "ORDER BY (scheduled_for IS NULL), scheduled_for, id LIMIT ?",
        (min(max(limit, 1), 500),),
    ).fetchall()

    if not pending:
        return {"status": "ok", "sent": 0, "failed": 0, "skipped": 0}
    if not host or not recipient:
        return {
            "status": "skipped",
            "sent": 0,
            "failed": 0,
            "skipped": len(pending),
            "reason": "SMTP host or recipient not configured",
        }

    sent = 0
    failed = 0
    for row in pending:
        try:
            send(host, user, password, recipient, row["title"], row["body"], port)
        except Exception:  # noqa: BLE001 - per-notification isolation
            failed += 1
            with conn:
                conn.execute(
                    "UPDATE notifications SET status = 'failed' WHERE id = ?",
                    (row["id"],),
                )
        else:
            sent += 1
            with conn:
                conn.execute(
                    "UPDATE notifications SET status = 'sent', sent_at = ? WHERE id = ?",
                    (utc_now(), row["id"]),
                )
    return {
        "status": "ok" if failed == 0 else "partial",
        "sent": sent,
        "failed": failed,
        "skipped": 0,
    }
