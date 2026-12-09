"""Ego Jinpachi orchestration: context → persona → brain → delivery.

Design: design/11 §11.3, §11.7, §11.8. The deterministic accountability engine
decides *whether* a message is due; Gemini only decides how it sounds. That
split means an LLM or Telegram outage still produces the right pressure (or an
honest ``skipped``/``failed`` result), and the agent never invents overdue
items.

Every entry point accepts injected ``gemini``/``telegram`` objects so tests run
without network access.
"""

from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from app.notifications import create_notification

from . import store
from .context import build_context, local_now, render_context
from .gemini import GeminiClient, GeminiError
from .persona import (
    chat_system_prompt,
    fallback_chat_reply,
    fallback_nudge,
    nudge_instruction,
    nudge_system_prompt,
)
from .telegram import TelegramClient, TelegramError

__all__ = [
    "EgoDisabled",
    "chat",
    "config_from_ctx",
    "nudge",
    "scan",
    "status",
    "telegram_poll",
]

GetDb = Callable[[str], sqlite3.Connection]


class EgoDisabled(Exception):
    """Raised when the ``ego`` module/master switch is off."""


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------


def config_from_ctx(ctx: Any) -> Any:
    """Resolve ``AppConfig`` from a job context, a Flask app, or the env."""
    cfg = getattr(ctx, "config", None)
    if cfg is not None:
        return cfg
    app = getattr(ctx, "app", None)
    if app is not None:
        try:
            cfg = app.config.get("ACADEMIC_API")
        except Exception:  # noqa: BLE001 - weakref/proxy or no app config
            cfg = None
        if cfg is not None:
            return cfg
    try:
        from app.config import AppConfig  # noqa: PLC0415

        return AppConfig.from_env()
    except Exception:  # noqa: BLE001 - last-resort config for a broken worker
        return None


def _cfg(config: Any, name: str, default: Any) -> Any:
    value = getattr(config, name, None)
    return default if value is None else value


def _enabled(config: Any) -> bool:
    return bool(_cfg(config, "ego_enabled", True))


def _tone(config: Any) -> str:
    tone = str(_cfg(config, "ego_tone", "full")).lower()
    return tone if tone in ("full", "firm", "supportive") else "full"


def _gemini(config: Any) -> GeminiClient:
    return GeminiClient(
        api_key=str(_cfg(config, "gemini_api_key", "") or ""),
        model=str(_cfg(config, "gemini_model", "gemini-2.5-flash") or "gemini-2.5-flash"),
    )


def _telegram(config: Any) -> TelegramClient:
    return TelegramClient(token=str(_cfg(config, "telegram_bot_token", "") or ""))


def _allowed_chat(config: Any) -> str:
    return str(_cfg(config, "telegram_chat_id", "") or "").strip()


# ---------------------------------------------------------------------------
# Accounting scan
# ---------------------------------------------------------------------------


def _local(moment: datetime | None = None) -> datetime:
    return local_now(moment)


def _hm(value: str, default: tuple[int, int]) -> tuple[int, int]:
    try:
        hour, minute = str(value).split(":", 1)
        return int(hour), int(minute)
    except (ValueError, AttributeError):
        return default


def in_quiet_hours(local_moment: datetime, start: str, end: str) -> bool:
    """True inside ``[start, end)``; overnight ranges wrap midnight."""
    sh, sm = _hm(start, (23, 0))
    eh, em = _hm(end, (7, 0))
    start_minutes = sh * 60 + sm
    end_minutes = eh * 60 + em
    if start_minutes == end_minutes:
        return False
    current = local_moment.hour * 60 + local_moment.minute
    if start_minutes < end_minutes:
        return start_minutes <= current < end_minutes
    return current >= start_minutes or current < end_minutes


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            parsed = datetime.strptime(value, fmt)
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc)


def _cooldown_remaining(config: Any, conn: sqlite3.Connection, now_utc: datetime, severity: int) -> int:
    last = _parse_utc(store.last_sent_nudge_at(conn))
    if last is None:
        return 0
    gap = int(_cfg(config, "ego_min_gap_minutes", 120) or 0)
    if severity >= 4:
        gap = min(gap, 60)
    elapsed = int((now_utc - last).total_seconds() // 60)
    return max(gap - elapsed, 0)


def _finding(severity: int, kind: str, title: str, detail: str, **extra: Any) -> dict[str, Any]:
    return {"severity": int(severity), "kind": kind, "title": title, "detail": detail, **extra}


def scan_findings(context: dict[str, Any], *, now: datetime | None = None) -> list[dict[str, Any]]:
    """Turn a context snapshot into ranked, factual findings (design/11 §11.7)."""
    local_moment = _local(now)
    findings: list[dict[str, Any]] = []

    for item in context.get("overdue") or []:
        days = int(item.get("days_overdue") or 0)
        severity = min(1 + days // 2, 4)
        findings.append(
            _finding(
                severity,
                "overdue",
                item["title"],
                f'{days} day(s) overdue (due {item.get("due_date")}).',
                commitment_id=item.get("id"),
            )
        )

    today = context.get("today") or []
    for item in today:
        scheduled = item.get("scheduled_time")
        if scheduled:
            hour, minute = _hm(str(scheduled), (23, 59))
            if (local_moment.hour * 60 + local_moment.minute) < hour * 60 + minute:
                continue  # not due yet
        findings.append(
            _finding(
                1,
                "due_today",
                item["title"],
                "Scheduled for today and not done.",
                commitment_id=item.get("id"),
            )
        )

    if local_moment.hour >= 18:
        for habit in context.get("habits") or []:
            if habit.get("logged_today"):
                continue
            findings.append(
                _finding(
                    2,
                    "habit",
                    habit["title"],
                    f'Habit not logged today; current streak {habit.get("streak", 0)}.',
                    commitment_id=habit.get("id"),
                )
            )

    goal_horizon = (local_moment.date() + timedelta(days=7)).isoformat()
    for goal in context.get("goals") or []:
        target = goal.get("target_date")
        if not target or str(target)[:10] > goal_horizon:
            continue
        if float(goal.get("progress") or 0) >= 1.0:
            continue
        findings.append(
            _finding(
                2,
                "goal",
                goal["title"],
                f'Goal due {target}, only {int(round(float(goal.get("progress") or 0) * 100))}% done.',
                goal_id=goal.get("id"),
            )
        )

    study_horizon = (local_moment.date() + timedelta(days=3)).isoformat()
    for item in context.get("study") or []:
        due = item.get("due_date")
        if not due or str(due)[:10] > study_horizon:
            continue
        findings.append(
            _finding(
                2,
                "study",
                item["title"],
                f'Study deadline {due}'
                + (f' ({item["course"]})' if item.get("course") else "")
                + ".",
                study_id=item.get("id"),
            )
        )

    if int(context.get("inbox_count") or 0) > 5:
        findings.append(
            _finding(
                1,
                "inbox",
                "Unprocessed inbox",
                f'{context["inbox_count"]} items are sitting in the inbox.',
            )
        )

    findings.sort(key=lambda item: (item["severity"], item["kind"]), reverse=True)
    return findings


def _severity(findings: list[dict[str, Any]]) -> int:
    return max((int(item["severity"]) for item in findings), default=0)


def _dedupe_hash(findings: list[dict[str, Any]]) -> str:
    payload = "|".join(sorted(f'{item["kind"]}:{item["title"]}' for item in findings))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def scan(get_db: GetDb, config: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """Return the current findings and whether an automatic nudge is allowed."""
    moment = now or datetime.now(timezone.utc)
    context = build_context(get_db, now=moment)
    findings = scan_findings(context, now=moment)
    severity = _severity(findings)
    local_moment = _local(moment)
    quiet = in_quiet_hours(
        local_moment,
        str(_cfg(config, "ego_quiet_start", "23:00")),
        str(_cfg(config, "ego_quiet_end", "07:00")),
    )
    conn = get_db("meta")
    cooldown = _cooldown_remaining(config, conn, moment.astimezone(timezone.utc), severity)
    return {
        "date": context.get("local_date"),
        "findings": findings,
        "severity": severity,
        "quiet_hours": {
            "start": _cfg(config, "ego_quiet_start", "23:00"),
            "end": _cfg(config, "ego_quiet_end", "07:00"),
            "active": quiet,
        },
        "cooldown_minutes_remaining": cooldown,
        "eligible": bool(findings) and not quiet and cooldown == 0,
        "context": context,
    }


# ---------------------------------------------------------------------------
# Nudges
# ---------------------------------------------------------------------------


def _generate_nudge(
    config: Any,
    *,
    findings: list[dict[str, Any]],
    context: dict[str, Any],
    kind: str,
    severity: int,
    gemini: GeminiClient | None,
) -> tuple[str, bool]:
    context_text = render_context(context)
    client = gemini or _gemini(config)
    if client.configured:
        try:
            message = client.generate(
                system=nudge_system_prompt(_tone(config), context_text),
                contents=[
                    {
                        "role": "user",
                        "text": nudge_instruction(
                            findings, context_text, kind=kind, severity=severity
                        ),
                    }
                ],
                temperature=0.7 if _tone(config) == "full" else 0.4,
                max_output_tokens=260,
            )
            return message, False
        except GeminiError:
            pass
    return fallback_nudge(findings, context, tone=_tone(config), kind=kind), True


def _deliver(
    config: Any,
    *,
    message: str,
    telegram: TelegramClient | None,
) -> tuple[str, str | None, bool]:
    """Return ``(status, error, delivered)`` after attempting Telegram delivery."""
    chat_id = _allowed_chat(config)
    client = telegram or _telegram(config)
    if not client.configured or not chat_id:
        return "skipped", "Telegram bot token or chat id is not configured", False
    try:
        client.send_message(chat_id, message)
    except TelegramError as exc:
        return "failed", str(exc), False
    return "sent", None, True


def nudge(
    get_db: GetDb,
    config: Any,
    *,
    manual: bool = False,
    force: bool = False,
    kind: str = "accountability",
    now: datetime | None = None,
    gemini: GeminiClient | None = None,
    telegram: TelegramClient | None = None,
) -> dict[str, Any]:
    """Run one accountability decision and, if due, send a message.

    ``manual=True`` bypasses quiet hours/cooldown and is always recorded under
    a unique key. ``force=True`` bypasses quiet/cooldown for scheduled kinds
    (the daily brief) while keeping same-day dedupe.
    """
    if not _enabled(config):
        return {"status": "disabled", "reason": "ego disabled", "findings": []}

    moment = now or datetime.now(timezone.utc)
    context = build_context(get_db, now=moment)
    findings = scan_findings(context, now=moment)
    severity = max(_severity(findings), 3 if manual else 0)
    local_moment = _local(moment)
    day = local_moment.date().isoformat()

    if not findings:
        if not manual:
            return {
                "status": "skipped",
                "reason": "nothing to push",
                "findings": [],
                "severity": 0,
                "context": context,
            }
        findings = [
            _finding(
                3,
                "execution",
                "No overdue items",
                "The plan is clear; the bottleneck is execution, not information.",
            )
        ]

    if not manual and not force:
        if in_quiet_hours(
            local_moment,
            str(_cfg(config, "ego_quiet_start", "23:00")),
            str(_cfg(config, "ego_quiet_end", "07:00")),
        ):
            return {
                "status": "skipped",
                "reason": "quiet hours",
                "findings": findings,
                "severity": severity,
                "context": context,
            }
        conn = get_db("meta")
        remaining = _cooldown_remaining(
            config, conn, moment.astimezone(timezone.utc), severity
        )
        if remaining > 0:
            return {
                "status": "skipped",
                "reason": f"cooldown ({remaining} min remaining)",
                "findings": findings,
                "severity": severity,
                "context": context,
            }

    digest = _dedupe_hash(findings)
    if manual:
        dedupe_key = f"manual:{moment.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S')}:{digest}"
    elif kind == "daily_brief":
        dedupe_key = f"brief:{day}:{digest}"
    else:
        dedupe_key = f"auto:{day}:{severity}:{digest}"

    conn = get_db("meta")
    if store.nudge_exists(conn, dedupe_key):
        return {
            "status": "skipped",
            "reason": "duplicate",
            "findings": findings,
            "severity": severity,
            "context": context,
        }

    message, degraded = _generate_nudge(
        config,
        findings=findings,
        context=context,
        kind="manual" if manual else kind,
        severity=severity,
        gemini=gemini,
    )
    record = store.record_nudge(
        conn,
        kind="manual" if manual else kind,
        severity=severity,
        dedupe_key=dedupe_key,
        message=message,
        context={"findings": findings},
    )
    if record is None:
        return {
            "status": "skipped",
            "reason": "duplicate",
            "findings": findings,
            "severity": severity,
            "context": context,
        }

    delivery_status, delivery_error, delivered = _deliver(
        config, message=message, telegram=telegram
    )
    record = store.set_nudge_status(
        conn,
        record["id"],
        status=delivery_status,
        error=delivery_error,
        sent_at=store.utc_now() if delivered else None,
    )

    # The web UI should see the same pressure even when Telegram is offline.
    try:
        create_notification(
            conn,
            kind="ego_nudge",
            title="Ego Jinpachi" if not manual else "Ego Jinpachi (manual)",
            body=message,
            entity_type="ego_nudge",
            entity_id=record["id"],
            channel="inapp",
        )
    except Exception:  # noqa: BLE001 - in-app mirror is best-effort
        pass

    return {
        "status": delivery_status,
        "reason": delivery_error,
        "delivered": delivered,
        "degraded": degraded,
        "findings": findings,
        "severity": severity,
        "nudge": record,
        "context": context,
    }


# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------


def chat(
    get_db: GetDb,
    config: Any,
    *,
    message: str,
    channel: str = "web",
    external_id: str = "",
    now: datetime | None = None,
    gemini: GeminiClient | None = None,
    telegram: TelegramClient | None = None,
    deliver: bool | None = None,
) -> dict[str, Any]:
    """Store the user turn, answer it, and optionally deliver via Telegram."""
    if not _enabled(config):
        raise EgoDisabled("ego is disabled")
    text = str(message or "").strip()
    if not text:
        raise ValueError("message is required")

    moment = now or datetime.now(timezone.utc)
    context = build_context(get_db, now=moment)
    conn = get_db("meta")
    conversation = store.get_or_create_conversation(
        conn, channel=channel, external_id=external_id, title=channel
    )
    store.add_message(conn, conversation["id"], role="user", content=text)
    messages = store.history(conn, conversation["id"], limit=20)
    contents = [
        {"role": item["role"], "text": item["content"]}
        for item in messages
        if item["role"] in ("user", "assistant")
    ]

    client = gemini or _gemini(config)
    degraded = False
    model = str(_cfg(config, "gemini_model", "gemini-2.5-flash"))
    if client.configured:
        try:
            reply = client.generate(
                system=chat_system_prompt(_tone(config), render_context(context)),
                contents=contents,
                temperature=0.8,
                max_output_tokens=500,
            )
        except GeminiError:
            reply = fallback_chat_reply(context, text, tone=_tone(config))
            degraded = True
    else:
        reply = fallback_chat_reply(context, text, tone=_tone(config))
        degraded = True

    store.add_message(
        conn,
        conversation["id"],
        role="assistant",
        content=reply,
        meta={"degraded": degraded, "model": model if not degraded else "fallback"},
    )

    delivered: bool | None = None
    delivery_error: str | None = None
    should_deliver = (channel == "telegram") if deliver is None else deliver
    if should_deliver:
        status, delivery_error, delivered = _deliver(
            config, message=reply, telegram=telegram
        )
        if status != "sent":
            delivered = False

    return {
        "reply": reply,
        "conversation_id": conversation["id"],
        "channel": channel,
        "degraded": degraded,
        "delivered": delivered,
        "delivery_error": delivery_error,
        "context_summary": render_context(context),
    }


# ---------------------------------------------------------------------------
# Telegram polling
# ---------------------------------------------------------------------------


def telegram_poll(
    get_db: GetDb,
    config: Any,
    *,
    telegram: TelegramClient | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Answer pending Telegram messages and persist the update offset."""
    if not _enabled(config):
        return {"status": "disabled", "answered": 0, "ignored": 0}
    client = telegram or _telegram(config)
    if not client.configured:
        return {"status": "skipped", "reason": "telegram not configured", "answered": 0, "ignored": 0}

    conn = get_db("meta")
    raw_offset = store.state_get(conn, "telegram_offset", "0")
    try:
        offset = int(raw_offset or "0")
    except ValueError:
        offset = 0

    result = client.get_updates(offset=offset or None)
    updates = result.get("updates") or []
    allowed = _allowed_chat(config)
    answered = 0
    ignored = 0
    errors: list[str] = []
    for update in updates:
        if not isinstance(update, dict):
            ignored += 1
            continue
        message = update.get("message") or {}
        text = message.get("text")
        chat_id = (message.get("chat") or {}).get("id")
        if not isinstance(text, str) or not text.strip() or chat_id is None:
            ignored += 1
            continue
        if allowed and str(chat_id) != allowed:
            ignored += 1
            continue
        try:
            chat(
                get_db,
                config,
                message=text,
                channel="telegram",
                external_id=str(chat_id),
                now=now,
                telegram=client,
                deliver=True,
            )
            answered += 1
        except Exception as exc:  # noqa: BLE001 - one bad update must not stop the poll
            errors.append(str(exc))

    next_offset = result.get("next_offset")
    if next_offset is not None:
        store.state_set(conn, "telegram_offset", str(next_offset))
    return {
        "status": "ok" if not errors else "partial",
        "answered": answered,
        "ignored": ignored,
        "errors": errors,
        "next_offset": next_offset,
    }


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------


def status(get_db: GetDb, config: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """Non-secret status for the API/UI."""
    moment = now or datetime.now(timezone.utc)
    local_moment = _local(moment)
    conn = get_db("meta")
    start = local_moment.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    nudges_today = store.count_nudges_since(conn, start_utc)
    messages = store.list_messages(conn, channel="web", limit=200)
    return {
        "enabled": _enabled(config),
        "tone": _tone(config),
        "gemini_configured": bool(_cfg(config, "gemini_api_key", "")),
        "gemini_model": _cfg(config, "gemini_model", "gemini-2.5-flash"),
        "telegram_configured": bool(
            _cfg(config, "telegram_bot_token", "") and _allowed_chat(config)
        ),
        "quiet_hours": {
            "start": _cfg(config, "ego_quiet_start", "23:00"),
            "end": _cfg(config, "ego_quiet_end", "07:00"),
            "active": in_quiet_hours(
                local_moment,
                str(_cfg(config, "ego_quiet_start", "23:00")),
                str(_cfg(config, "ego_quiet_end", "07:00")),
            ),
        },
        "min_gap_minutes": int(_cfg(config, "ego_min_gap_minutes", 120) or 0),
        "nudges_today": nudges_today,
        "last_nudge_at": store.last_sent_nudge_at(conn),
        "web_message_count": len(messages),
    }
