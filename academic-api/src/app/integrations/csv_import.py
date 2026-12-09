"""Pure CSV bank-statement parser for Life OS Money (design/10 §10.9, D7).

Standard library only: no Flask, no database, no network.  The returned rows
carry the canonical Money fields and are ready for the importing layer, which
owns ``account_id`` (and therefore computes ``dedupe_hash`` itself):

    posted_at, amount_minor, currency, description, counterparty, external_id

Conventions:

- ``amount_minor`` is always an ``int`` in ISO-4217 minor units (2 decimals for
  CZK/EUR).  Parsing goes through :class:`decimal.Decimal`, never ``float``.
- ``posted_at`` is an ISO date string (``YYYY-MM-DD``).
- ``description`` is whitespace-normalised so that the dedupe rule
  ``sha256(account_id | posted_at | amount_minor | normalized_description)``
  is stable across differently spaced exports.
- Delimiters and Czech date/number formats are auto-detected unless a profile
  pins them explicitly.  ``encoding`` is accepted for profile compatibility
  but is informational: this function receives already-decoded ``str`` text.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Mapping

__all__ = [
    "CANONICAL_FIELDS",
    "ascii_fold",
    "normalize_description",
    "normalize_currency",
    "to_minor_units",
    "parse_date_value",
    "parse_csv_rows",
    "parse_csv",
]

CANONICAL_FIELDS = (
    "posted_at",
    "amount_minor",
    "currency",
    "description",
    "counterparty",
    "external_id",
)

_MINOR_DIGITS = 2
_DEFAULT_POSITIONAL_MAP: dict[str, int] = {
    field: index for index, field in enumerate(CANONICAL_FIELDS)
}

_CURRENCY_ALIASES = {
    "KC": "CZK",  # ASCII fold of "Kč" / "KČ"
    "CZK": "CZK",
    "EUR": "EUR",
    "€": "EUR",
    "USD": "USD",
    "$": "USD",
    "GBP": "GBP",
    "£": "GBP",
    "PLN": "PLN",
}
_DEFAULT_CURRENCY = "CZK"  # M2: CZK primary

# Czech/English header aliases, already ASCII-folded.  "datum zautctovani" is
# the fold of "Datum zaúčtování", "poznamka" of "Poznámka", etc.
_HEADER_ALIASES: dict[str, set[str]] = {
    "posted_at": {
        "datum",
        "datum zautctovani",
        "datum zauctovani",
        "datum zuctovani",
        "datum transakce",
        "datum operace",
        "datum platby",
        "den",
        "date",
        "posted at",
        "posted",
    },
    "amount_minor": {
        "castka",
        "objem",
        "amount",
        "suma",
        "hodnota",
        "value",
    },
    "currency": {
        "mena",
        "kod meny",
        "currency",
        "curr",
        "ccy",
    },
    "description": {
        "popis",
        "poznamka",
        "poznamka k transakci",
        "ucel",
        "zprava",
        "text",
        "detail",
        "description",
        "note",
        "purpose",
        "nazev",
    },
    "counterparty": {
        "protistrana",
        "prijemce",
        "prijemce platby",
        "odesilatel",
        "subjekt",
        "obchodnik",
        "ucet",
        "konto",
        "kdo",
        "counterparty",
        "beneficiary",
        "merchant",
    },
    "external_id": {
        "id",
        "id transakce",
        "cislo transakce",
        "transaction id",
        "external id",
        "referencni cislo",
        "reference",
    },
}

_FALLBACK_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d.%m.%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y/%m/%d",
    "%d. %m. %Y",
)

_NUMERIC_CHARS_RE = re.compile(r"[^0-9.,'+\-]")
_SPACE_CHARS = (" ", "\t", "\u00a0", "\u202f", "\u2009", "\u2007")
_DELIMITER_CANDIDATES = (";", ",", "\t", "|")


def ascii_fold(text: object) -> str:
    """Lower-case and strip diacritics (``zaúčtování`` -> ``zautctovani``)."""
    raw = "" if text is None else str(text)
    decomposed = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def normalize_description(value: object) -> str:
    """Collapse all whitespace runs to a single space and strip the ends."""
    if value is None:
        return ""
    raw = str(value).replace("\u00a0", " ").replace("\u202f", " ")
    return re.sub(r"\s+", " ", raw).strip()


def normalize_currency(value: object, default: str = _DEFAULT_CURRENCY) -> str:
    """Map symbols/codes to ISO-4217; blank or unknown text falls back to CZK."""
    if value is None:
        return default
    raw = str(value).strip().rstrip(".")
    if not raw:
        return default
    key = ascii_fold(raw)
    if key in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[key]
    if re.fullmatch(r"[a-z]{3}", key):
        return key.upper()
    return default


def _numeric_text(value: object) -> str:
    raw = "" if value is None else str(value).strip()
    parenthesised = raw.startswith("(") and raw.endswith(")")
    if parenthesised:
        raw = raw[1:-1]
    for char in _SPACE_CHARS:
        raw = raw.replace(char, "")
    raw = raw.replace("\u2019", "'").replace("\u02bc", "'")
    cleaned = _NUMERIC_CHARS_RE.sub("", raw).replace("'", "")
    if parenthesised and not cleaned.startswith("-"):
        cleaned = "-" + cleaned
    return cleaned


def _decimal_separator(cleaned: str, configured: str) -> str:
    """Pick the decimal separator, tolerating Czech exports with the default."""
    has_dot = "." in cleaned
    has_comma = "," in cleaned
    if has_dot and has_comma:
        return "." if cleaned.rfind(".") > cleaned.rfind(",") else ","
    if has_comma:
        tail = cleaned.rsplit(",", 1)[1]
        if configured == "," or (cleaned.count(",") == 1 and len(tail) in (1, 2)):
            return ","
    if has_dot:
        tail = cleaned.rsplit(".", 1)[1]
        if configured == "." or (cleaned.count(".") == 1 and len(tail) in (1, 2)):
            return "."
    return configured


def to_minor_units(value: object, *, decimal_sep: str = ".") -> int:
    """Convert money text to an exact integer number of minor units.

    Handles ``"1 234,56"``, ``"-12.50"``, ``"1,234.56"``, ``"(250,00)"`` and
    optional currency symbols/codes.  More than 2 decimals are rounded
    half-up.  A :class:`ValueError` is raised when no number can be found.
    """
    if decimal_sep not in (".", ","):
        raise ValueError(f"unsupported decimal_sep {decimal_sep!r}; expected '.' or ','")
    cleaned = _numeric_text(value)
    if not cleaned or cleaned in {"+", "-", ".", ",", "+.", "-.", "+,", "-,"}:
        raise ValueError(f"cannot parse amount from {value!r}")
    sep = _decimal_separator(cleaned, decimal_sep)
    other = "," if sep == "." else "."
    normalised = cleaned.replace(other, "")
    if sep == ",":
        normalised = normalised.replace(",", ".")
    try:
        amount = Decimal(normalised)
        minor = (amount * (10**_MINOR_DIGITS)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"cannot parse amount from {value!r}") from exc
    return int(minor)


def parse_date_value(
    value: object, *, date_format: str | None = None, field: str = "posted_at"
) -> str:
    """Parse a date into ISO ``YYYY-MM-DD``, trying the profile format first."""
    raw = "" if value is None else str(value).strip().replace("\u00a0", " ")
    if not raw:
        raise ValueError(f"{field} is empty")
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass
    formats = ([date_format] if date_format else []) + list(_FALLBACK_DATE_FORMATS)
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(
        f"cannot parse {field} from {value!r} using format {date_format or 'ISO'}"
    )


def _fold_header(cell: object) -> str:
    return re.sub(r"\s+", " ", ascii_fold(cell).replace("_", " ")).strip()


# Canonical names (with underscores) are valid header labels too, e.g. the
# commonly exported ``amount_minor`` column.
for _field in CANONICAL_FIELDS:
    _HEADER_ALIASES[_field].add(_fold_header(_field))


def _header_mapping(cells: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, cell in enumerate(cells):
        folded = _fold_header(cell)
        if not folded:
            continue
        for field, aliases in _HEADER_ALIASES.items():
            if folded in aliases and field not in mapping:
                mapping[field] = index
                break
    return mapping


def _is_header_row(cells: list[str]) -> bool:
    return len(_header_mapping(cells)) >= 2


def _resolve_column_map(
    column_map: Mapping[str, Any], header: list[str]
) -> dict[str, int]:
    folded_header = [_fold_header(cell) for cell in header]
    resolved: dict[str, int] = {}
    for field, target in column_map.items():
        if field not in CANONICAL_FIELDS:
            raise ValueError(f"unknown canonical field {field!r} in column_map")
        if isinstance(target, bool):
            raise ValueError(f"column_map[{field!r}] must be a column name or index")
        if isinstance(target, int):
            if target < 0:
                raise ValueError(f"column_map[{field!r}] index must be non-negative")
            resolved[field] = target
            continue
        if isinstance(target, str):
            needle = _fold_header(target)
            if needle in folded_header:
                resolved[field] = folded_header.index(needle)
                continue
            # Also accept a canonical field name when the header uses an alias.
            if _fold_header(target) == _fold_header(field):
                for index, cell in enumerate(header):
                    if _header_mapping([cell]).get(field) is not None:
                        resolved[field] = index
                        break
            if field in resolved:
                continue
            raise ValueError(f"column_map[{field!r}] refers to unknown column {target!r}")
        raise ValueError(f"column_map[{field!r}] must be a column name or index")
    return resolved


def _sniff_delimiter(text: str) -> str:
    """Guess the delimiter from the leading non-empty lines when not configured."""
    lines = [line for line in text.splitlines() if line.strip()][:5]
    counts = {
        candidate: sum(line.count(candidate) for line in lines)
        for candidate in _DELIMITER_CANDIDATES
    }
    best = max(counts, key=lambda candidate: counts[candidate])
    return best if counts[best] else ","


def _cell(cells: list[str], mapping: Mapping[str, int], field: str) -> str:
    index = mapping.get(field)
    if index is None or index >= len(cells):
        return ""
    return cells[index]


def _build_row(
    cells: list[str],
    mapping: Mapping[str, int],
    *,
    date_format: str | None,
    decimal_sep: str,
    invert_amount: bool,
) -> dict[str, Any]:
    try:
        posted_at = parse_date_value(
            _cell(cells, mapping, "posted_at"), date_format=date_format
        )
    except ValueError as exc:
        raise ValueError(f"posted_at: {exc}") from exc
    try:
        amount_minor = to_minor_units(
            _cell(cells, mapping, "amount_minor"), decimal_sep=decimal_sep
        )
    except ValueError as exc:
        raise ValueError(f"amount_minor: {exc}") from exc
    if invert_amount:
        amount_minor = -amount_minor
    external_id = str(_cell(cells, mapping, "external_id")).strip() or None
    return {
        "posted_at": posted_at,
        "amount_minor": amount_minor,
        "currency": normalize_currency(_cell(cells, mapping, "currency")),
        "description": normalize_description(_cell(cells, mapping, "description")),
        "counterparty": normalize_description(_cell(cells, mapping, "counterparty"))
        or None,
        "external_id": external_id,
    }


def parse_csv_rows(
    text: str, *, profile: Mapping[str, Any] | None = None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Parse a statement into ``(rows, errors)`` without raising on bad rows.

    Each error is ``{"row": n, "error": str}`` where ``n`` is the 1-based CSV
    record number (including rows removed by ``skip_rows``).  Empty rows, a
    detected header row and repeated in-file headers are silently skipped.
    """
    config = dict(profile or {})
    raw_delimiter = config.get("delimiter")
    skip_rows = int(config.get("skip_rows") or 0)
    date_format = config.get("date_format")
    decimal_sep = str(config.get("decimal_sep") or ".")
    invert_amount = bool(config.get("invert_amount", False))
    explicit_map = config.get("column_map")
    if explicit_map is not None and not isinstance(explicit_map, Mapping):
        raise ValueError("profile['column_map'] must be a mapping")

    delimiter = str(raw_delimiter) if raw_delimiter else _sniff_delimiter(text)
    try:
        records = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except csv.Error as exc:
        raise ValueError(f"cannot parse CSV: {exc}") from exc

    offset = max(0, min(skip_rows, len(records)))
    remaining = records[offset:]
    header = remaining[0] if remaining else []

    # A name-based column_map implies a header even when labels are custom.
    named_targets = bool(explicit_map) and any(
        isinstance(target, str) for target in explicit_map.values()
    )
    has_header = _is_header_row(header) or named_targets

    if explicit_map:
        mapping = _resolve_column_map(explicit_map, header if has_header else [])
    elif has_header:
        mapping = _header_mapping(header)
    else:
        mapping = dict(_DEFAULT_POSITIONAL_MAP)
    first_data_index = 1 if has_header else 0

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for index, cells in enumerate(remaining):
        if index < first_data_index:
            continue
        if _is_header_row(cells) or not any(str(cell).strip() for cell in cells):
            continue
        record_no = offset + index + 1
        try:
            rows.append(
                _build_row(
                    cells,
                    mapping,
                    date_format=date_format,
                    decimal_sep=decimal_sep,
                    invert_amount=invert_amount,
                )
            )
        except ValueError as exc:
            errors.append({"row": record_no, "error": str(exc)})
    return rows, errors


def parse_csv(
    text: str, *, profile: Mapping[str, Any] | None = None
) -> list[dict[str, Any]]:
    """Parse a statement, raising :class:`ValueError` on the first bad row."""
    rows, errors = parse_csv_rows(text, profile=profile)
    if errors:
        first = errors[0]
        raise ValueError(f"row {first['row']}: {first['error']}")
    return rows
