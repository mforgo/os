"""Offline parsers for the student's own self-scored table rows.

Contract (design/09 §8 v3, §10):

* INPUT IS TEXT THE USER PASTES/EXPORTS. There is deliberately no HTTP client
  here — nothing is fetched, and no other student's row is retained, logged or
  returned. Only rows whose identity cell equals ``identity`` are read.
* Accepted shapes: a *wide* table (one column per problem/checkpoint) or a
  *long* table (columns ``set``/``item``/``points``). CSV, TSV and semicolon
  delimiters are detected from the first line.
* Ids follow the skill tree: ``resitel@D1-2026:A1``, ``stovicek@du2:2.1`` and
  checkpoint node ids such as ``la-x001``. Stars are NOT assigned here — the
  skill tree dataset is authoritative for difficulty.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata

from .models import SelfScoreResult, SelfScoreRow

__all__ = [
    "SelfScoreParseError",
    "parse_la_checkpoint_table",
    "parse_resitel_table",
    "parse_selfscore_table",
    "parse_stovicek_du_table",
]


class SelfScoreParseError(ValueError):
    """Raised when the pasted table is malformed or the identity is missing."""


_EMPTY = frozenset({"", "-", "--", "—", "–", "−", "n/a"})
_IDENTITY_HINTS = (
    "nick",
    "login",
    "user",
    "student",
    "jmeno",
    "jméno",
    "osoba",
    "ucastnik",
    "účastník",
)
_SET_KEYS = ("set", "serie", "série", "series", "round", "kolo", "saz")
_ITEM_KEYS = ("item", "uloha", "úloha", "problem", "ukol", "úkol", "label", "cislo", "číslo")
_POINTS_KEYS = ("points", "body", "score", "skore", "hodnoceni", "hodnocení")
_MAX_KEYS = ("max", "maximum", "maxpoints", "max_points")
_NODE_KEYS = ("node", "node_id", "checkpoint", "uzel", "test", "zkouska", "zkouška")
_RE_RESITEL_FULL = re.compile(r"^(?:resitel@)?([DS])(\d+)(?:-(\d{4}))?:([AMCGN]\d+)$", re.I)
_RE_RESITEL_SET = re.compile(r"([DS])\s*(\d+)(?:-(\d{4}))?", re.I)
_RE_ITEM = re.compile(r"^[AMCGN]\d+$", re.I)
_RE_DU_LABEL = re.compile(r"^(?:stovicek@)?du\s*(\d+)\s*:\s*(\d+)\.(\d+)$", re.I)
_RE_DU_NUMBER = re.compile(r"(?:du|dú|domac|domác)[^\d]*(\d+)", re.I)
_RE_DU_ITEM = re.compile(r"^(\d+)\s*\.\s*(\d+)$")
_RE_POINTS_IN_HEADER = re.compile(r"[/ (](\d+(?:[.,]\d+)?)\s*\)?$")

_CHECKPOINTS = {
    "la-x001": "la-x001",
    "midterm1": "la-x001",
    "midterm-1": "la-x001",
    "1.midterm": "la-x001",
    "1midterm": "la-x001",
    "la-x002": "la-x002",
    "midterm2": "la-x002",
    "midterm-2": "la-x002",
    "2.midterm": "la-x002",
    "2midterm": "la-x002",
    "la-x003": "la-x003",
    "zapocet": "la-x003",
    "zápočet": "la-x003",
    "exam": "la-x003",
    "zkouska": "la-x003",
    "zkouška": "la-x003",
}


def _fold(value: str) -> str:
    text = str(value or "").replace("\ufeff", "").strip()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _cell(row: list[str], index: int | None) -> str:
    if index is None or index < 0 or index >= len(row):
        return ""
    return row[index]


def _number(raw: str, *, context: str) -> float | None:
    value = raw.strip().replace(",", ".")
    if value in _EMPTY:
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise SelfScoreParseError(f"{context}: non-numeric score {raw!r}") from exc


def _rows(text: str) -> tuple[list[list[str]], str]:
    if not isinstance(text, str) or not text.strip():
        raise SelfScoreParseError("Self-scored table is empty")
    first = next((line for line in text.splitlines() if line.strip()), "")
    if "\t" in first:
        delimiter = "\t"
    elif first.count(";") >= first.count(","):
        delimiter = ";"
    else:
        delimiter = ","
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise SelfScoreParseError("Self-scored table needs a header and at least one data row")
    return rows, delimiter


def _identity_column(rows: list[list[str]], identity: str) -> int:
    target = _fold(identity)
    if not target:
        raise ValueError("identity must not be empty")
    header = rows[0]
    for index, label in enumerate(header):
        folded = _fold(label)
        if any(hint in folded for hint in _IDENTITY_HINTS):
            if any(_fold(_cell(row, index)) == target for row in rows[1:]):
                return index
    width = max(len(row) for row in rows)
    for index in range(width):
        if any(_fold(_cell(row, index)) == target for row in rows[1:]):
            return index
    raise SelfScoreParseError(f"Identity {identity!r} not found in self-scored table")


def _header_index(header: list[str], keys: tuple[str, ...]) -> int | None:
    for index, label in enumerate(header):
        folded = _fold(label)
        if any(key == folded or key in folded for key in keys):
            return index
    return None


def _resitel_id(set_label: str, item: str, default_year: int) -> str | None:
    label = item.strip().upper()
    combined = f"{set_label.strip()}:{label}".strip(":")
    match = _RE_RESITEL_FULL.match(combined)
    if match:
        serie, number, year, matched_item = match.groups()
        return f"resitel@{serie}{number}-{year or default_year}:{matched_item.upper()}"
    if not _RE_ITEM.match(label):
        return None
    set_match = _RE_RESITEL_SET.search(set_label)
    if set_match is None:
        return None
    serie, number, year = set_match.groups()
    return f"resitel@{serie}{number}-{year or default_year}:{label}"


def _du_number(set_label: str) -> int | None:
    match = _RE_DU_NUMBER.search(set_label)
    return int(match.group(1)) if match else None


def _du_id(set_label: str, item: str, default_du: int | None) -> str | None:
    raw = item.strip().replace(",", ".")
    match = _RE_DU_LABEL.match(raw)
    if match:
        number, major, minor = match.groups()
        return f"stovicek@du{number}:{major}.{minor}"
    match = _RE_DU_ITEM.match(raw)
    number = _du_number(set_label) or default_du
    if number is None:
        return None
    if match:
        major, minor = match.groups()
    else:
        major, minor = str(number), raw.strip(". ")
        if not minor:
            return None
    return f"stovicek@du{number}:{major}.{minor}"


def _checkpoint_id(raw: str) -> str | None:
    folded = _fold(raw).replace(" ", "").replace("_", "-")
    return _CHECKPOINTS.get(folded)


def _source_for(problem_id: str | None, node_id: str | None) -> str | None:
    if node_id and node_id.startswith("la-x"):
        return "la-x"
    if problem_id and problem_id.startswith("resitel@"):
        return "resitel"
    if problem_id and problem_id.startswith("stovicek@du"):
        return "stovicek-du"
    return None


def _id_from_header(
    header: str,
    *,
    source: str,
    default_year: int,
    default_set: str | None,
    default_du: int | None,
) -> tuple[str | None, str | None, str | None]:
    """Return (problem_id, node_id, source) encoded in a wide-table header."""
    clean = re.sub(_RE_POINTS_IN_HEADER, "", str(header or "")).strip()
    if not clean:
        return None, None, None
    compact = clean.replace(" ", "")
    match = _RE_RESITEL_FULL.match(compact)
    if match:
        serie, number, year, item = match.groups()
        return (
            f"resitel@{serie}{number}-{year or default_year}:{item.upper()}",
            None,
            "resitel",
        )
    if _RE_DU_LABEL.match(clean):
        return _du_id("", clean, default_du), None, "stovicek-du"
    checkpoint = _checkpoint_id(clean)
    if checkpoint:
        return None, checkpoint, "la-x"
    folded = _fold(clean).replace(" ", "")
    if folded.startswith("du") and _du_number(clean):
        return _du_id(clean, clean, default_du), None, "stovicek-du"
    if _RE_ITEM.match(clean) and default_set:
        return _resitel_id(default_set, clean, default_year), None, "resitel"
    if re.match(r"^(\d+)\.(\d+)$", clean) and default_du is not None:
        return _du_id(f"du{default_du}", clean, default_du), None, "stovicek-du"
    # Bare item labels need an explicit set (wide tables usually provide one
    # in a group header, which the caller passes as ``default_set``).
    if source == "resitel" and _RE_ITEM.match(clean):
        return _resitel_id(default_set or "", clean, default_year), None, "resitel"
    return None, None, None


def _wanted(source: str, row_source: str) -> bool:
    if source == "auto":
        return True
    if source == "stovicek":
        return row_source == "stovicek-du" or row_source == "la-x"
    return row_source == source


def parse_selfscore_table(
    text: str,
    identity: str,
    *,
    source: str = "auto",
    default_year: int = 2026,
    default_set: str | None = None,
    default_du: int | None = None,
) -> SelfScoreResult:
    """Parse pasted self-scored rows for ``identity`` into credited items.

    ``source`` narrows what is accepted (``auto``, ``resitel``,
    ``stovicek-du``, ``la-x``). Unknown or ambiguous columns produce warnings;
    they are never guessed into a credit.
    """
    if source not in {"auto", "resitel", "stovicek-du", "la-x", "stovicek"}:
        raise ValueError(f"unknown source {source!r}")
    rows, delimiter = _rows(text)
    identity_index = _identity_column(rows, identity)
    header = rows[0]
    own = [row for row in rows[1:] if _fold(_cell(row, identity_index)) == _fold(identity)]
    checksum = hashlib.sha256(
        "\x1f".join(delimiter.join(row) for row in own).encode("utf-8")
    ).hexdigest()
    warnings: list[str] = []
    credited: list[SelfScoreRow] = []

    long_set = _header_index(header, _SET_KEYS)
    long_item = _header_index(header, _ITEM_KEYS)
    long_points = _header_index(header, _POINTS_KEYS)
    long_max = _header_index(header, _MAX_KEYS)
    long_node = _header_index(header, _NODE_KEYS)
    is_long = long_item is not None and long_points is not None

    for row in own:
        if is_long:
            set_label = _cell(row, long_set) or default_set or ""
            item = _cell(row, long_item)
            points = _number(_cell(row, long_points), context="points")
            max_points = _number(_cell(row, long_max), context="max") if long_max is not None else None
            if points is None:
                continue
            node_id = _checkpoint_id(_cell(row, long_node) or set_label)
            problem_id, row_source = None, None
            if node_id is None:
                if _RE_ITEM.match(item.strip()) or "resitel" in _fold(set_label):
                    problem_id = _resitel_id(set_label, item, default_year)
                    row_source = "resitel"
                else:
                    problem_id = _du_id(set_label, item, default_du)
                    row_source = "stovicek-du"
            else:
                row_source = "la-x"
            if row_source and not _wanted(source, row_source):
                continue
            if problem_id is None and node_id is None:
                warnings.append(f"Unmapped item {item.strip()!r} in own row")
                continue
            credited.append(
                SelfScoreRow(
                    source=row_source or "auto",
                    points=points,
                    max_points=max_points,
                    problem_id=problem_id,
                    node_id=node_id,
                    evidence=f"{item.strip()} = {points:g}" + (f"/{max_points:g}" if max_points else ""),
                )
            )
            continue

        for index, label in enumerate(header):
            if index == identity_index:
                continue
            problem_id, node_id, row_source = _id_from_header(
                label,
                source=source,
                default_year=default_year,
                default_set=default_set,
                default_du=default_du,
            )
            if row_source is None or not _wanted(source, row_source):
                continue
            points = _number(_cell(row, index), context=f"score for {label!r}")
            if points is None:
                continue
            max_match = _RE_POINTS_IN_HEADER.search(str(label or "").strip())
            max_points = float(max_match.group(1).replace(",", ".")) if max_match else None
            credited.append(
                SelfScoreRow(
                    source=row_source,
                    points=points,
                    max_points=max_points,
                    problem_id=problem_id,
                    node_id=node_id,
                    evidence=f"{label.strip()} = {points:g}" + (f"/{max_points:g}" if max_points else ""),
                )
            )

    if not credited and not warnings:
        warnings.append("No score cells were recognised in the matched row")
    return SelfScoreResult(
        identity=identity,
        source=source,
        rows=tuple(credited),
        checksum=checksum,
        warnings=tuple(warnings),
        own_rows=tuple(delimiter.join(row) for row in own),
    )


def parse_resitel_table(text: str, identity: str, **kwargs: object) -> SelfScoreResult:
    """Parse only the student's own Řešitel score columns."""
    return parse_selfscore_table(text, identity, source="resitel", **kwargs)


def parse_stovicek_du_table(text: str, identity: str, **kwargs: object) -> SelfScoreResult:
    """Parse only the student's own Sovička DÚ score columns."""
    return parse_selfscore_table(text, identity, source="stovicek-du", **kwargs)


def parse_la_checkpoint_table(text: str, identity: str, **kwargs: object) -> SelfScoreResult:
    """Parse only the student's own LA midterm/exam score columns."""
    return parse_selfscore_table(text, identity, source="la-x", **kwargs)
