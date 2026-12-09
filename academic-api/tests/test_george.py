"""George email-notice parser tests (design/10 §10.9, §10.18)."""

from __future__ import annotations

import hashlib

from app.integrations.csv_import import CANONICAL_FIELDS, parse_csv
from app.integrations.george import parse_george_email


def test_czech_notice_plain_text() -> None:
    body = (
        "Dne 17.11.2026 provedena platba ve výši 1 234,56 Kč\n"
        "Protistrana: Obchod s.r.o.\n"
        "Popis:   Nákup   kancelářských   potřeb\n"
    )
    row = parse_george_email("Platba provedena", body)
    assert row is not None
    assert set(row) == set(CANONICAL_FIELDS) | {"source"}
    assert row["posted_at"] == "2026-11-17"
    assert row["amount_minor"] == 123456
    assert type(row["amount_minor"]) is int
    assert row["currency"] == "CZK"
    assert row["counterparty"] == "Obchod s.r.o."
    assert row["description"] == "Nákup kancelářských potřeb"
    assert row["source"] == "george"


def test_labeled_negative_amount_and_iso_date() -> None:
    body = (
        "Transakce ze dne 2026-11-20\n"
        "Částka: -250,00 CZK\n"
        "Příjemce: Služby a.s.\n"
        "Poznámka: Měsíční předplatné\n"
    )
    row = parse_george_email("Úhrada", body)
    assert row is not None
    assert row["posted_at"] == "2026-11-20"
    assert row["amount_minor"] == -25000
    assert row["currency"] == "CZK"
    assert row["counterparty"] == "Služby a.s."
    assert row["description"] == "Měsíční předplatné"


def test_html_notice_is_stripped() -> None:
    html_body = (
        "<html><body>"
        "<p>Dne 17.11.2026 provedena platba ve výši 1 234,56 Kč</p>"
        "<p>Protistrana: <strong>Obchod s.r.o.</strong></p>"
        "<p>Popis: Nákup&nbsp; kancelářských  potřeb</p>"
        "</body></html>"
    )
    row = parse_george_email("Platba provedena", html_body)
    assert row is not None
    assert row["posted_at"] == "2026-11-17"
    assert row["amount_minor"] == 123456
    assert row["counterparty"] == "Obchod s.r.o."
    assert row["description"] == "Nákup kancelářských potřeb"


def test_english_notice_and_exact_minor_units() -> None:
    row = parse_george_email("Payment notice", "Amount: 1,234.56 EUR on 2026-11-17")
    assert row is not None
    assert row["amount_minor"] == 123456
    assert row["currency"] == "EUR"
    assert row["posted_at"] == "2026-11-17"


def test_non_transaction_email_returns_none() -> None:
    assert (
        parse_george_email(
            "Víkendová akce", "Milý kliente, víkendová sleva 20 % na vše. Těšíme se!"
        )
        is None
    )
    assert parse_george_email("Platba", "Důležitá informace o platbě.") is None
    assert parse_george_email("", "") is None


def test_external_id_is_stable_message_id_wins_and_changes_with_amount() -> None:
    subject = "Platba provedena"
    body = "Dne 17.11.2026 provedena platba ve výši 100,00 Kč"
    first = parse_george_email(subject, body)
    second = parse_george_email(subject, body)
    assert first is not None and second is not None
    assert first["external_id"] == second["external_id"]
    expected = "george:" + hashlib.sha256(
        "|".join((subject, "10000", "2026-11-17")).encode("utf-8")
    ).hexdigest()
    assert first["external_id"] == expected

    with_id = parse_george_email(subject, body + "\nMessage-ID: <abc123@george.cz>")
    assert with_id is not None
    assert with_id["external_id"] == "abc123@george.cz"

    changed = parse_george_email(subject, body.replace("100,00", "200,00"))
    assert changed is not None
    assert changed["external_id"] != first["external_id"]


def test_account_hint_disambiguates_fallback_external_id() -> None:
    body = "Dne 17.11.2026 provedena platba ve výši 100,00 Kč"
    checking = parse_george_email("Platba", body, account_hint="george-checking")
    savings = parse_george_email("Platba", body, account_hint="george-savings")
    assert checking is not None and savings is not None
    assert checking["external_id"] != savings["external_id"]
    assert checking["source"] == "george"
    assert "account_hint" not in checking


def test_description_matches_csv_normalization() -> None:
    csv_text = (
        "posted_at;amount_minor;description\n"
        "2026-11-17;1234.56;Nákup   kancelářských potřeb\n"
    )
    (csv_row,) = parse_csv(csv_text)
    george_row = parse_george_email(
        "Platba",
        "Dne 17.11.2026 provedena platba ve výši 1 234,56 Kč\n"
        "Popis:  Nákup   kancelářských potřeb\n",
    )
    assert george_row is not None
    assert george_row["description"] == csv_row["description"] == "Nákup kancelářských potřeb"
    assert george_row["posted_at"] == csv_row["posted_at"]
    assert george_row["amount_minor"] == csv_row["amount_minor"]
