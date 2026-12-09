"""Manual source adapters for the Life OS (design/10 §10.13, Phase G).

One registry keyed by the ``sources.kind`` values seeded in ``meta.db``. Every
adapter is Flask-free, uses only environment-sourced secrets, and returns a
:class:`SourceResult`. Missing credentials are an honest ``skipped`` state —
never a fake success — and every source has a documented manual fallback.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable

__all__ = ["SOURCE_INFO", "SourceContext", "SourceResult", "run_source"]

LogFn = Callable[[str], None]


@dataclass(frozen=True)
class SourceContext:
    """Everything an adapter needs; no Flask request or app object."""

    get_db: Callable[[str], sqlite3.Connection]
    config: Any = None
    logger: LogFn | None = None

    def warn(self, message: str) -> None:
        if self.logger:
            self.logger(message)


@dataclass(frozen=True)
class SourceResult:
    """Outcome of one manual sync attempt."""

    status: str  # ok | skipped | error
    message: str
    counters: dict[str, Any] = field(default_factory=dict)


#: Static, secret-free metadata surfaced by GET /system/sources.
SOURCE_INFO: dict[str, dict[str, str]] = {
    "google_calendar": {
        "description": "Read-only ICS pull from remote calendars into Time.",
        "config_hint": "Calendar sync_cursor with ics_url or ics_path (Time → Kalendář)",
        "manual_fallback": "Create events manually in Time; local events push one-way to the dedicated Personal OS calendar.",
    },
    "gmail": {
        "description": "Fetch George bank notices from Gmail into the finance drop folder.",
        "config_hint": "OS_GMAIL_IMAP_USER, OS_GMAIL_IMAP_PASSWORD (host defaults to imap.gmail.com)",
        "manual_fallback": "Save the notice as .eml into OS_FINANCE_EMAIL_DIR, then use Peníze → Import.",
    },
    "george_email": {
        "description": "Parse George .eml notices from the finance drop folder.",
        "config_hint": "OS_FINANCE_EMAIL_DIR, OS_FINANCE_DEFAULT_ACCOUNT_ID",
        "manual_fallback": "Import the CSV statement in Peníze → Import, or add the transaction manually.",
    },
    "psd2": {
        "description": "Bank aggregation (not implemented; bank exports remain canonical).",
        "config_hint": "none — this source is a placeholder for a future aggregator",
        "manual_fallback": "Export CSV from your bank and use Peníze → Import.",
    },
    "fitbit": {
        "description": "Daily steps, sleep, resting HR and weight from Fitbit Air.",
        "config_hint": "OS_FITBIT_TOKEN, OS_FITBIT_USER_ID",
        "manual_fallback": "Record measurements in Tělo → Měření; device rows are idempotent by external_id.",
    },
    "strava": {
        "description": "Recent activities as workouts.",
        "config_hint": "OS_STRAVA_TOKEN",
        "manual_fallback": "Log the workout manually in Tělo → Tréninky.",
    },
    "sis": {
        "description": "Shared mff refresh hook (SIS automation flag).",
        "config_hint": "SIS_ENABLED, SIS_AUTOMATION",
        "manual_fallback": "Use the existing MFF / Import screens; study items stay read-only.",
    },
    "moodle": {
        "description": "Moodle course feed (not implemented).",
        "config_hint": "none — plugin/API credentials would be required",
        "manual_fallback": "Add courses/assignments through the existing MFF / Import screens.",
    },
    "owl": {
        "description": "Read-only Postal Owl snapshot into owl_* tables.",
        "config_hint": "OWL_ACCESS_KEY or OWL_SESSION_COOKIE",
        "manual_fallback": "Read OWL directly; the existing /mff/owl endpoint performs the same sync.",
    },
    "owncloud": {
        "description": "ownCloud calendar spike — read-only ICS, no CalDAV write-back.",
        "config_hint": "OS_OWNCLOUD_ICS_URL (or an owncloud calendar sync_cursor)",
        "manual_fallback": "Point a Time calendar at an ICS file/URL, or create events manually.",
    },
}


def _env(*names: str) -> str:
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value and value != "<empty>":
            return value
    return ""


def _skipped(message: str, **counters: Any) -> SourceResult:
    return SourceResult("skipped", message, dict(counters))


def _ok(message: str, **counters: Any) -> SourceResult:
    return SourceResult("ok", message, dict(counters))


def _error(message: str, **counters: Any) -> SourceResult:
    return SourceResult("error", message, dict(counters))


def _http_json(url: str, token: str, *, timeout: int = 20) -> Any:
    from urllib.request import Request, urlopen

    request = Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - operator-configured URL
        import json

        return json.loads(response.read().decode("utf-8", errors="replace"))


# ---------------------------------------------------------------------------
# Adapters
# ---------------------------------------------------------------------------


def google_calendar(ctx: SourceContext) -> SourceResult:
    conn = ctx.get_db("life")
    rows = conn.execute(
        "SELECT id, name FROM calendars WHERE enabled = 1 AND source != 'local' "
        "AND sync_cursor IS NOT NULL"
    ).fetchall()
    if not rows:
        return _skipped("google_calendar: no ICS calendars configured", calendars=0)
    from app.time import service as time_service

    totals = {"calendars": len(rows), "added": 0, "updated": 0, "removed": 0}
    errors: list[str] = []
    for row in rows:
        try:
            result = time_service.sync_calendar(conn, int(row["id"]))
        except Exception as exc:  # noqa: BLE001 - isolate per calendar
            errors.append(f"{row['name']}: {exc}")
            continue
        for key in ("added", "updated", "removed"):
            totals[key] += int(result.get(key, 0) or 0)
    if errors:
        return _error("google_calendar: " + "; ".join(errors), **totals)
    return _ok("google_calendar synced", **totals)


def gmail(ctx: SourceContext) -> SourceResult:
    user = _env("OS_GMAIL_IMAP_USER")
    password = _env("OS_GMAIL_IMAP_PASSWORD")
    if not user or not password:
        return _skipped(
            "gmail: IMAP credentials not configured (OS_GMAIL_IMAP_USER / OS_GMAIL_IMAP_PASSWORD)"
        )
    host = _env("OS_GMAIL_IMAP_HOST") or "imap.gmail.com"
    drop = _finance_drop_dir(ctx, "email")
    drop.mkdir(parents=True, exist_ok=True)
    import imaplib

    try:
        with imaplib.IMAP4_SSL(host, timeout=30) as mailbox:
            mailbox.login(user, password)
            mailbox.select("INBOX")
            _, data = mailbox.search(None, "UNSEEN")
            ids = (data[0] or b"").split()
            fetched = 0
            for message_id in ids[:50]:
                _, raw = mailbox.fetch(message_id, "(RFC822)")
                for item in raw:
                    if isinstance(item, tuple) and len(item) == 2:
                        (drop / f"gmail-{message_id.decode(errors='replace')}.eml").write_bytes(item[1])
                        fetched += 1
    except Exception as exc:  # noqa: BLE001 - upstream failure is an error, not a fake ok
        ctx.warn(f"gmail fetch failed: {exc}")
        return _error(f"gmail: {exc}", fetched=0)
    result = george_email(ctx)
    counters = {"fetched": fetched, **result.counters}
    if result.status == "error":
        return _error(f"gmail fetched {fetched} message(s); {result.message}", **counters)
    return _ok(f"gmail fetched {fetched} message(s); {result.message}", **counters)


def george_email(ctx: SourceContext) -> SourceResult:
    from app.jobs.registry import JobContext
    from app.jobs.tasks import finance_email_task

    job = finance_email_task(JobContext(config=ctx.config, get_db=ctx.get_db))
    counters = dict(job.counters)
    if not job.ok:
        return _error(job.summary, **counters)
    if not counters.get("files"):
        return _skipped("george_email: no .eml notices in the drop folder", **counters)
    return _ok(job.summary, **counters)


def fitbit(ctx: SourceContext) -> SourceResult:
    token = _env("OS_FITBIT_TOKEN", "FITBIT_ACCESS_TOKEN")
    if not token:
        return _skipped("fitbit: OS_FITBIT_TOKEN not configured")
    user_id = _env("OS_FITBIT_USER_ID") or "-"
    day = date.today().isoformat()
    base = f"https://api.fitbit.com/1/user/{user_id}"
    from app.body import service as body_service

    conn = ctx.get_db("life")
    counters = {"measurements": 0}
    try:
        activity = _http_json(f"{base}/activities/date/{day}.json", token)
        summary = activity.get("summary", {})
        values = {
            "steps": summary.get("steps"),
            "resting_hr": summary.get("restingHeartRate"),
        }
        try:
            sleep = _http_json(f"{base}/sleep/date/{day}.json", token)
            minutes = sleep.get("summary", {}).get("totalSleepMinutes")
            if minutes:
                values["sleep"] = round(float(minutes) / 60, 2)
        except Exception as exc:  # noqa: BLE001 - sleep is optional
            ctx.warn(f"fitbit sleep fetch skipped: {exc}")
        for kind, value in values.items():
            if value is None:
                continue
            body_service.create_measurement(conn, {
                "kind": kind, "value_num": value, "recorded_date": day,
                "source": "fitbit", "external_id": f"fitbit:{kind}:{day}",
            })
            counters["measurements"] += 1
    except Exception as exc:  # noqa: BLE001
        ctx.warn(f"fitbit sync failed: {exc}")
        return _error(f"fitbit: {exc}", **counters)
    return _ok("fitbit synced", **counters)


def strava(ctx: SourceContext) -> SourceResult:
    token = _env("OS_STRAVA_TOKEN", "STRAVA_ACCESS_TOKEN")
    if not token:
        return _skipped("strava: OS_STRAVA_TOKEN not configured")
    from app.body import service as body_service

    conn = ctx.get_db("life")
    counters = {"workouts": 0}
    try:
        activities = _http_json(
            "https://www.strava.com/api/v3/athlete/activities?per_page=30", token
        )
        if not isinstance(activities, list):
            raise ValueError("Strava returned a non-list response")
        for activity in activities:
            kind = str(activity.get("type") or "other").casefold()
            if kind not in body_service.DEFAULT_WORKOUT_KINDS:
                kind = "other"
            body_service.create_workout(conn, {
                "kind": kind,
                "title": activity.get("name") or "Strava activity",
                "started_at": activity.get("start_date_local"),
                "distance_m": activity.get("distance"),
                "source": "strava",
                "external_id": f"strava:{activity.get('id')}",
            })
            counters["workouts"] += 1
    except Exception as exc:  # noqa: BLE001
        ctx.warn(f"strava sync failed: {exc}")
        return _error(f"strava: {exc}", **counters)
    return _ok("strava synced", **counters)


def sis(ctx: SourceContext) -> SourceResult:
    enabled = _env("SIS_ENABLED").lower() in {"1", "true", "yes", "on"}
    automation = _env("SIS_AUTOMATION").lower() in {"1", "true", "yes", "on"}
    if not (enabled and automation):
        return _skipped("sis: SIS_ENABLED / SIS_AUTOMATION not enabled")
    try:
        from mffkit import sis as sis_module  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        return _error(f"sis: mffkit.sis unavailable ({exc})")
    sync = getattr(sis_module, "sync", None)
    if not callable(sync):
        return _skipped("sis: mffkit.sis has no callable sync hook")
    try:
        result = sync()
    except Exception as exc:  # noqa: BLE001
        return _error(f"sis: {exc}")
    return _ok("sis synced", result=result if isinstance(result, (int, dict)) else str(result))


def owl(ctx: SourceContext) -> SourceResult:
    if not (_env("OWL_ACCESS_KEY", "OWL_SESSION_COOKIE")):
        return _skipped("owl: OWL_ACCESS_KEY / OWL_SESSION_COOKIE not configured")
    from app.api.imports import sync_owl

    try:
        result = sync_owl()
    except Exception as exc:  # noqa: BLE001 - ApiError included
        message = getattr(exc, "message", str(exc))
        return _error(f"owl: {message}")
    # Flask views may return (body, status); unwrap to the JSON body.
    body = result[0] if isinstance(result, tuple) else result
    counters = dict(body.get("synced", {})) if isinstance(body, dict) else {}
    return _ok("owl snapshot synced", **counters)


def moodle(_ctx: SourceContext) -> SourceResult:
    return _skipped("moodle: adapter not implemented; use the MFF / Import screens")


def owncloud(ctx: SourceContext) -> SourceResult:
    if not _env("OS_OWNCLOUD_ICS_URL"):
        return _skipped("owncloud: OS_OWNCLOUD_ICS_URL not configured (CalDAV spike)")
    return google_calendar(ctx)


def psd2(_ctx: SourceContext) -> SourceResult:
    return _skipped("psd2: aggregator not implemented; import a bank CSV instead")


ADAPTERS: dict[str, Callable[[SourceContext], SourceResult]] = {
    "google_calendar": google_calendar,
    "gmail": gmail,
    "george_email": george_email,
    "psd2": psd2,
    "fitbit": fitbit,
    "strava": strava,
    "sis": sis,
    "moodle": moodle,
    "owl": owl,
    "owncloud": owncloud,
}


def _finance_drop_dir(ctx: SourceContext, leaf: str) -> Path:
    raw = (
        _env("OS_FINANCE_EMAIL_DIR")
        or getattr(ctx.config, "finance_email_dir", None)
        or _env("ACADEMIC_API_DATA_DIR")
        or getattr(ctx.config, "data_dir", None)
        or "/tmp"
    )
    base = Path(str(raw))
    return base / "finance" / leaf if base.name != leaf else base


def run_source(kind: str, ctx: SourceContext) -> SourceResult:
    """Dispatch one manual sync; unknown sources fail loudly."""
    adapter = ADAPTERS.get(kind)
    if adapter is None:
        return _error(f"no adapter registered for source kind {kind!r}")
    try:
        return adapter(ctx)
    except Exception as exc:  # noqa: BLE001 - never break the whole System page
        ctx.warn(f"source {kind} crashed: {exc}")
        return _error(f"{kind}: {exc}")
