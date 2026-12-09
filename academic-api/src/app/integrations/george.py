"""Pure parser for George (Czech bank) transaction-notice emails.

Standard library only: no Flask, no database, no network.  This complements
the CSV fallback (design/10 §10.9, M3: email notices are the primary path).

:func:`parse_george_email` returns the same canonical row shape as the CSV
parser plus ``source='george'``.  The importing layer still owns
``account_id``; ``account_hint`` is accepted for account disambiguation of the
fallback ``external_id`` and is deliberately not emitted as a field.

Non-transaction mail (marketing, newsletters, incomplete notices) returns
``None`` and never raises.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import date
from html.parser import HTMLParser
from typing import Any

from .csv_import import ascii_fold, normalize_currency, normalize_description, to_minor_units

__all__ = ["parse_george_email"]


class _TextCollector(HTMLParser):
    """Collect visible text from a simple HTML email, preserving line breaks."""

    _BLOCK_TAGS = {
        "br",
        "p",
        "div",
        "tr",
        "li",
        "table",
        "section",
        "blockquote",
        "h1",
        "h2",
        "h3",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _strip_html(value: object) -> str:
    raw = "" if value is None else str(value)
    if "<" not in raw and ">" not in raw:
        return html.unescape(raw)

    # Protect ``<id@host>`` message ids: HTMLParser would swallow them as tags.
    protected: list[str] = []

    def _protect(match: re.Match[str]) -> str:
        protected.append(match.group(0))
        return f"\x00{len(protected) - 1}\x00"

    raw = re.sub(r"<[^\s<>@]+@[^\s<>]+>", _protect, raw)
    collector = _TextCollector()
    try:
        collector.feed(raw)
        collector.close()
    except Exception:  # malformed markup must not turn into a parsed transaction
        result = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    else:
        result = "".join(collector.parts)
    for index, token in enumerate(protected):
        result = result.replace(f"\x00{index}\x00", token)
    return result


def _clean_text(value: object) -> str:
    stripped = _strip_html(value).replace("\u00a0", " ").replace("\u202f", " ")
    return re.sub(r"[ \t]+", " ", stripped).strip()


_CZ_DATE_RE = re.compile(r"\b(\d{1,2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b")

_TRANSACTION_WORDS = tuple(
    ascii_fold(word)
    for word in (
        "platba",
        "platby",
        "platbu",
        "úhrada",
        "převod",
        "transakce",
        "inkaso",
        "výběr",
        "vklad",
        "provedena",
        "proveden",
        "zaplaceno",
        "zaúčtováno",
        "ve výši",
        "payment",
        "transfer",
        "transaction",
        "amount",
        "paid",
        "debit",
        "credit",
    )
)

# [0-9] plus the separators/thousands marks seen in Czech bank notices.
_NUMBER_CHARS = r"0-9\u00a0\u202f ,.'+\-"
_AMOUNT_PATTERNS = (
    re.compile(rf"(?:Částka|Castka|Amount|Suma)\s*[:=\-–]?\s*([+\-]?[{_NUMBER_CHARS}]+)", re.I),
    re.compile(rf"ve výši\s+([+\-]?[{_NUMBER_CHARS}]+)", re.I),
    re.compile(rf"ve vysi\s+([+\-]?[{_NUMBER_CHARS}]+)", re.I),
    re.compile(
        rf"([+\-]?[0-9][{_NUMBER_CHARS}]*)\s*(?:Kč\.?|Kc\.?|CZK|EUR|€)",
        re.I,
    ),
)

_CURRENCY_TOKEN_RE = re.compile(r"Kč\.?|Kc\.?|CZK|EUR|GBP|USD|€|\$", re.I)

_COUNTERPARTY_LABELS = (
    "Protistrana",
    "Příjemce",
    "Prijemce",
    "Odesílatel",
    "Obchodník",
    "Beneficiary",
    "Merchant",
)
_DESCRIPTION_LABELS = (
    "Popis",
    "Poznámka",
    "Poznámka k transakci",
    "Účel",
    "Zpráva",
    "Description",
    "Purpose",
    "Note",
    "Reference",
)
_PHRASE_COUNTERPARTY_RE = re.compile(
    r"(?:platba|úhrada|převod)\s+(?:pro|od|ve prospěch)\s+([^\n,;]+)", re.I
)
_MESSAGE_ID_RE = re.compile(
    r"(?:Message-?ID|ID zprávy|Číslo zprávy|Cislo zpravy)\s*[:：]\s*<?([^\s<>]+)>?",
    re.I,
)


def _extract_date(text: str) -> str | None:
    for pattern, day_first in ((_CZ_DATE_RE, True), (_ISO_DATE_RE, False)):
        for match in pattern.finditer(text):
            numbers = [int(part) for part in match.groups()]
            year, month, day = (
                (numbers[2], numbers[1], numbers[0])
                if day_first
                else (numbers[0], numbers[1], numbers[2])
            )
            try:
                return date(year, month, day).isoformat()
            except ValueError:
                continue
    return None


def _extract_amount(text: str) -> int | None:
    for pattern in _AMOUNT_PATTERNS:
        for match in pattern.finditer(text):
            try:
                return to_minor_units(match.group(1), decimal_sep=".")
            except ValueError:
                continue
    return None


def _extract_currency(text: str) -> str:
    match = _CURRENCY_TOKEN_RE.search(text)
    return normalize_currency(match.group(0)) if match else "CZK"


def _labelled_value(text: str, labels: tuple[str, ...]) -> str | None:
    alternatives = "|".join(re.escape(label) for label in labels)
    pattern = re.compile(rf"(?:{alternatives})\s*[:：]\s*([^\n\r]+)", re.I)
    match = pattern.search(text)
    if not match:
        return None
    return normalize_description(match.group(1)) or None


def _external_id(
    subject: str, amount_minor: int, posted_at: str, message_id: str | None, account_hint: str | None
) -> str:
    if message_id:
        return message_id
    parts = [subject.strip(), str(amount_minor), posted_at]
    if account_hint and account_hint.strip():
        parts.append(account_hint.strip())
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return f"george:{digest}"


def parse_george_email(
    subject: str, body: str, *, account_hint: str | None = None
) -> dict[str, Any] | None:
    """Parse one transaction notice, or return ``None`` for unrelated mail.

    Recognises Czech patterns such as ``Dne 17.11.2026 provedena platba ve výši
    1 234,56 Kč`` and ``Částka: -250,00 CZK``, as well as plain-text or simple
    HTML bodies.  A transaction is only accepted when a transaction keyword,
    a valid date and a parseable amount are all present.
    """
    subject_text = _clean_text(subject)
    body_text = _clean_text(body)
    content = f"{subject_text}\n{body_text}"
    folded = ascii_fold(content)
    if not any(word in folded for word in _TRANSACTION_WORDS):
        return None

    posted_at = _extract_date(content)
    amount_minor = _extract_amount(content)
    if posted_at is None or amount_minor is None:
        return None

    message_match = _MESSAGE_ID_RE.search(content)
    message_id = message_match.group(1).strip() if message_match else None

    counterparty = _labelled_value(content, _COUNTERPARTY_LABELS)
    if counterparty is None and subject_text:
        phrase = _PHRASE_COUNTERPARTY_RE.search(body_text)
        if phrase:
            counterparty = normalize_description(phrase.group(1)) or None

    description = _labelled_value(content, _DESCRIPTION_LABELS)
    if not description:
        description = subject_text
    if not description:
        first_line = next((line for line in body_text.splitlines() if line.strip()), "")
        description = normalize_description(first_line) or "George notification"

    return {
        "posted_at": posted_at,
        "amount_minor": amount_minor,
        "currency": _extract_currency(content),
        "description": description,
        "counterparty": counterparty,
        "external_id": _external_id(
            subject_text, amount_minor, posted_at, message_id, account_hint
        ),
        "source": "george",
    }
