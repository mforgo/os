"""ICS parser tests (design/10 §10.8): folding, dates, identity, window."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from app.integrations import parse_ics, window_range


def _calendar(*events: str) -> str:
    return "\n".join(
        ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Life OS//Tests//EN", *events, "END:VCALENDAR"]
    )


def test_folded_lines_are_unfolded() -> None:
    ics = _calendar(
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:folded-1",
                "DTSTART;VALUE=DATE:20261117",
                "SUMMARY:This is a very long",
                "  summary",
                "DESCRIPTION:part one\\npart",
                "\t two",
                "END:VEVENT",
            ]
        )
    )
    (event,) = parse_ics(ics)
    assert event["title"] == "This is a very long summary"
    assert event["description"] == "part one\npart two"


def test_all_day_event_uses_date_fields() -> None:
    ics = _calendar(
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:all-day-1",
                "DTSTART;VALUE=DATE:20261117",
                "DTEND;VALUE=DATE:20261118",
                "SUMMARY:All day thing",
                "DESCRIPTION:First line\\nSecond line",
                "LOCATION:Home",
                "STATUS:CONFIRMED",
                "END:VEVENT",
            ]
        )
    )
    (event,) = parse_ics(ics)
    assert event["all_day"] == 1
    assert event["start_date"] == "2026-11-17"
    assert event["end_date"] == "2026-11-18"
    assert event["start_at"] is None and event["end_at"] is None
    assert event["tz"] is None
    assert event["description"] == "First line\nSecond line"
    assert event["location"] == "Home"
    assert event["status"] == "confirmed"
    assert event["source"] == "ics"
    assert "calendar_id" not in event  # supplied by the importing caller


def test_timed_event_tzid_and_utc() -> None:
    ics = _calendar(
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:timed-tz",
                "DTSTART;TZID=Europe/Prague:20261117T090000",
                "DTEND;TZID=Europe/Prague:20261117T100000",
                "SUMMARY:Morning meeting",
                "END:VEVENT",
            ]
        ),
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:timed-utc",
                "DTSTART:20261118T110000Z",
                "DTEND:20261118T113000Z",
                "SUMMARY:UTC call",
                "STATUS:TENTATIVE",
                "END:VEVENT",
            ]
        ),
    )
    tz_event, utc_event = parse_ics(ics)
    assert tz_event["all_day"] == 0
    assert tz_event["start_at"] == "2026-11-17T09:00:00"
    assert tz_event["end_at"] == "2026-11-17T10:00:00"
    assert tz_event["tz"] == "Europe/Prague"
    assert tz_event["start_date"] is None

    assert utc_event["start_at"] == "2026-11-18T11:00:00+00:00"
    assert utc_event["end_at"] == "2026-11-18T11:30:00+00:00"
    assert utc_event["tz"] == "UTC"
    assert utc_event["status"] == "tentative"


def test_missing_uid_is_a_deterministic_hash() -> None:
    event = "\n".join(
        [
            "BEGIN:VEVENT",
            "DTSTART:20261117T090000Z",
            "SUMMARY:No UID event",
            "END:VEVENT",
        ]
    )
    first = parse_ics(_calendar(event))[0]
    second = parse_ics(_calendar(event))[0]
    assert first["uid"]
    assert first["uid"] == second["uid"]
    assert first["external_id"] == first["uid"]
    assert first["checksum"] == second["checksum"]

    other = parse_ics(_calendar(event.replace("No UID event", "Different event")))[0]
    assert other["uid"] != first["uid"]


def test_recurrence_attendees_conference_and_checksum() -> None:
    ics = _calendar(
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:recurring-1",
                "DTSTART;TZID=Europe/Prague:20261117T090000",
                "RRULE:FREQ=WEEKLY;BYDAY=TU",
                "EXDATE:20261124T090000,20261201T090000",
                "RECURRENCE-ID;TZID=Europe/Prague:20261117T090000",
                "SUMMARY:Weekly sync",
                "CONFERENCE;VALUE=URI:https://meet.example.com/abc",
                "ATTENDEE;CN=Alice:mailto:alice@example.com",
                "ATTENDEE;CN=Bob:mailto:bob@example.com",
                "STATUS:CANCELLED",
                "END:VEVENT",
            ]
        )
    )
    (event,) = parse_ics(ics)
    meta = json.loads(event["meta_json"])
    assert meta == {
        "rrule": "FREQ=WEEKLY;BYDAY=TU",
        "exdate": ["20261124T090000", "20261201T090000"],
        "recurrence_id": "20261117T090000",
    }
    assert json.loads(event["attendees_json"]) == [
        "mailto:alice@example.com",
        "mailto:bob@example.com",
    ]
    assert event["conference_url"] == "https://meet.example.com/abc"
    assert event["status"] == "cancelled"
    assert event["checksum"] == parse_ics(ics)[0]["checksum"]
    assert event["checksum"] != parse_ics(ics.replace("Weekly sync", "Other sync"))[0]["checksum"]


def test_alarm_does_not_override_event_properties() -> None:
    ics = _calendar(
        "\n".join(
            [
                "BEGIN:VEVENT",
                "UID:with-alarm",
                "DTSTART;VALUE=DATE:20261117",
                "SUMMARY:Real title",
                "BEGIN:VALARM",
                "SUMMARY:Alarm title",
                "ACTION:DISPLAY",
                "END:VALARM",
                "END:VEVENT",
            ]
        )
    )
    (event,) = parse_ics(ics)
    assert event["title"] == "Real title"


def test_window_range_defaults_and_overrides() -> None:
    now = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)
    start, end = window_range(now)
    assert start == (now - timedelta(days=30)).isoformat(timespec="seconds").replace("+00:00", "Z")
    assert end == (now + timedelta(days=365)).isoformat(timespec="seconds").replace("+00:00", "Z")
    assert start == "2026-10-18T12:00:00Z"
    assert end == "2027-11-17T12:00:00Z"

    narrow = window_range(date(2026, 11, 17), days_before=1, days_after=2)
    assert narrow == ("2026-11-16T00:00:00Z", "2026-11-19T00:00:00Z")
    assert window_range("2026-11-17T12:00:00+02:00", 0, 0) == (
        "2026-11-17T10:00:00Z",
        "2026-11-17T10:00:00Z",
    )
