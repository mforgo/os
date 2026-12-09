"""ICS / RFC 5545 parsing for imported calendars (design/10 §10.8, §10.19).

Pure standard-library module: no Flask, no network, no database access.
:func:`parse_ics` returns dictionaries aligned with the ``events`` table of
``life.db``; the caller supplies ``calendar_id`` (and ``fetched_at``) before
inserting them. Recurrence data is preserved verbatim in ``meta_json`` —
expansion belongs to the sync layer, not to the parser.

Conventions used here:

- DATE values become ``all_day=1`` with ``start_date`` / ``end_date`` (the
  iCalendar DTEND is kept verbatim, i.e. it stays exclusive for all-day rows),
- DATE-TIME values become ISO-8601 ``start_at`` / ``end_at``; a ``TZID`` is
  returned in ``tz`` with the wall-clock time left naive, ``Z`` is normalised
  to ``+00:00`` with ``tz='UTC'``, and a floating value has ``tz=None``,
- ``checksum`` covers the stable, content-derived fields only (never a sync
  timestamp), so repeated imports of the same source produce the same hash.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

__all__ = ["parse_ics", "window_range"]

_DATE_RE = re.compile(r"\d{8}\Z")
_DATETIME_SECONDS_RE = re.compile(r"\d{8}T\d{6}\Z")
_DATETIME_MINUTES_RE = re.compile(r"\d{8}T\d{4}\Z")

_STATUS = {
    "CONFIRMED": "confirmed",
    "TENTATIVE": "tentative",
    "CANCELLED": "cancelled",
}


def _split_unquoted(text: str, sep: str, maxsplit: int = -1) -> list[str]:
    """Split on ``sep`` outside double quotes (parameter values may quote ':')."""
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            quoted = not quoted
            current.append(char)
        elif char == "\\" and quoted and index + 1 < len(text):
            current.append(char)
            current.append(text[index + 1])
            index += 1
        elif char == sep and not quoted and (maxsplit < 0 or len(parts) < maxsplit):
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    parts.append("".join(current))
    return parts


def _parse_property(line: str) -> tuple[str, dict[str, str], str] | None:
    """Return ``(NAME, parameters, raw_value)`` for one content line."""
    pieces = _split_unquoted(line, ":", maxsplit=1)
    if len(pieces) != 2:
        return None
    head, value = pieces
    chunks = _split_unquoted(head, ";")
    name = chunks[0].strip().upper()
    if not name:
        return None
    params: dict[str, str] = {}
    for chunk in chunks[1:]:
        if not chunk.strip():
            continue
        if "=" in chunk:
            key, raw = chunk.split("=", 1)
            raw = raw.strip()
            if len(raw) >= 2 and raw[0] == raw[-1] == '"':
                raw = raw[1:-1]
            params[key.strip().upper()] = raw
        else:
            params[chunk.strip().upper()] = ""
    return name, params, value


def _unescape(value: str) -> str:
    """Decode RFC 5545 TEXT escaping (newline, comma, semicolon, backslash)."""
    escapes = {"n": "\n", "N": "\n", ",": ",", ";": ";", "\\": "\\"}
    result: list[str] = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            result.append(escapes.get(value[index + 1], value[index + 1]))
            index += 2
        else:
            result.append(char)
            index += 1
    return "".join(result)


def _unfold(text: str) -> list[str]:
    """Join folded content lines (a leading space or tab continues the prior)."""
    lines: list[str] = []
    for raw in text.splitlines():
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _vevent_blocks(lines: list[str]) -> list[list[str]]:
    """Collect VEVENT content lines, skipping nested components (e.g. VALARM)."""
    blocks: list[list[str]] = []
    current: list[str] | None = None
    depth = 0
    for line in lines:
        parsed = _parse_property(line)
        if parsed is None:
            continue
        name, _, value = parsed
        keyword = value.strip().upper()
        if name == "BEGIN":
            if current is None:
                if keyword == "VEVENT":
                    current = []
            else:
                depth += 1
            continue
        if name == "END":
            if current is None:
                continue
            if keyword == "VEVENT" and depth == 0:
                blocks.append(current)
                current = None
            else:
                depth = max(0, depth - 1)
            continue
        if current is not None and depth == 0:
            current.append(line)
    return blocks


def _ical_date(value: str) -> str | None:
    raw = value.strip()
    if not _DATE_RE.fullmatch(raw):
        return None
    try:
        return date(int(raw[:4]), int(raw[4:6]), int(raw[6:8])).isoformat()
    except ValueError:
        return None


def _ical_datetime(value: str, tzid: str | None) -> tuple[str, str | None] | None:
    """Return ``(iso, tz)``; ``tzid`` is preserved as an IANA name when given."""
    raw = value.strip()
    utc = raw.endswith("Z")
    core = raw[:-1] if utc else raw
    parsed: datetime | None = None
    for pattern, fmt in (
        (_DATETIME_SECONDS_RE, "%Y%m%dT%H%M%S"),
        (_DATETIME_MINUTES_RE, "%Y%m%dT%H%M"),
    ):
        if pattern.fullmatch(core):
            try:
                parsed = datetime.strptime(core, fmt)
            except ValueError:
                return None
            break
    if parsed is None:
        return None
    if utc:
        return parsed.replace(tzinfo=timezone.utc).isoformat(timespec="seconds"), "UTC"
    return parsed.isoformat(timespec="seconds"), tzid or None


def parse_ics(text: str) -> list[dict[str, Any]]:
    """Parse VEVENT blocks into rows shaped like the ``events`` table.

    ``calendar_id`` is deliberately absent: the importing caller owns the
    calendar and supplies it. Events without a parseable DTSTART are skipped
    (they cannot be placed in the materialisation window).
    """
    events: list[dict[str, Any]] = []
    for block in _vevent_blocks(_unfold(text)):
        props: list[tuple[str, dict[str, str], str]] = []
        for line in block:
            parsed = _parse_property(line)
            if parsed is not None:
                props.append(parsed)

        def one(name: str, default: str = "") -> str:
            for prop_name, _, prop_value in props:
                if prop_name == name:
                    return prop_value
            return default

        def many(name: str) -> list[str]:
            return [value for prop_name, _, value in props if prop_name == name]

        start_prop = next(((params, value) for name, params, value in props if name == "DTSTART"), None)
        if start_prop is None:
            continue
        start_params, start_raw = start_prop
        all_day = (
            start_params.get("VALUE", "").upper() == "DATE"
            or bool(_DATE_RE.fullmatch(start_raw.strip()))
        )
        tzid = start_params.get("TZID") or None

        if all_day:
            start_date = _ical_date(start_raw)
            if start_date is None:
                continue
            end_date = _ical_date(one("DTEND")) or start_date
            start_at = end_at = None
            tz = None
        else:
            parsed_start = _ical_datetime(start_raw, tzid)
            if parsed_start is None:
                continue
            start_at, tz = parsed_start
            end_prop = next(
                ((params, value) for name, params, value in props if name == "DTEND"), None
            )
            parsed_end: tuple[str, str | None] | None = None
            if end_prop is not None:
                end_params, end_raw = end_prop
                if end_params.get("VALUE", "").upper() != "DATE" and not _DATE_RE.fullmatch(
                    end_raw.strip()
                ):
                    parsed_end = _ical_datetime(end_raw, end_params.get("TZID") or tzid)
            end_at = parsed_end[0] if parsed_end is not None else start_at
            start_date = end_date = None

        meta: dict[str, Any] = {}
        rrules = many("RRULE")
        if rrules:
            meta["rrule"] = rrules[0]
        exdates: list[str] = []
        for value in many("EXDATE"):
            exdates.extend(part.strip() for part in value.split(",") if part.strip())
        if exdates:
            meta["exdate"] = exdates
        recurrence_ids = many("RECURRENCE-ID")
        if recurrence_ids:
            meta["recurrence_id"] = recurrence_ids[0]
        meta_json = (
            json.dumps(meta, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            if meta
            else "{}"
        )

        attendees = [_unescape(value.strip()) for value in many("ATTENDEE") if value.strip()]
        attendees_json = json.dumps(attendees, ensure_ascii=False)
        conference_url = one("CONFERENCE").strip() or one("URL").strip() or None
        status = _STATUS.get(one("STATUS", "CONFIRMED").strip().upper(), "confirmed")
        title = _unescape(one("SUMMARY").strip()) or "(untitled event)"
        description = _unescape(one("DESCRIPTION"))
        location = _unescape(one("LOCATION").strip()) or None

        identity = json.dumps(
            [
                title, description, location, start_at, end_at, start_date, end_date,
                int(all_day), tz, attendees_json, conference_url, status, meta_json,
            ],
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        uid = one("UID").strip() or hashlib.sha256(identity.encode("utf-8")).hexdigest()
        checksum = hashlib.sha256(
            json.dumps([uid, identity], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest()

        events.append(
            {
                "uid": uid,
                "title": title,
                "description": description,
                "location": location,
                "start_at": start_at,
                "end_at": end_at,
                "all_day": int(all_day),
                "start_date": start_date,
                "end_date": end_date,
                "tz": tz,
                "attendees_json": attendees_json,
                "conference_url": conference_url,
                "reminders_json": "[]",
                "attachments_json": "[]",
                "status": status,
                "meta_json": meta_json,
                "source": "ics",
                "external_id": uid,
                "checksum": checksum,
            }
        )
    return events


def _utc_iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def window_range(
    now: datetime | date | str, days_before: int = 30, days_after: int = 365
) -> tuple[str, str]:
    """Return the ``(start_iso, end_iso)`` materialisation window around ``now``.

    Naive datetimes and plain dates are interpreted as UTC; ISO strings
    (with or without a trailing ``Z``) are accepted for convenience.
    """
    if isinstance(now, str):
        base = datetime.fromisoformat(now.replace("Z", "+00:00"))
    elif isinstance(now, datetime):
        base = now
    elif isinstance(now, date):
        base = datetime.combine(now, datetime.min.time())
    else:
        raise TypeError("now must be a datetime, date or ISO-8601 string")
    if base.tzinfo is None:
        base = base.replace(tzinfo=timezone.utc)
    return (
        _utc_iso(base - timedelta(days=days_before)),
        _utc_iso(base + timedelta(days=days_after)),
    )
