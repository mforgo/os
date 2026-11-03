"""Read-only adapters for public course point sources.

Two sources are supported:

* Linear Algebra — a public Google Sheet exported as CSV.  Series columns
  (``Q``/``D1``/``D2``) are discovered from the header row instead of being
  hardcoded, the aggregate is the sum after dropping the worst series, and
  the sheet's own reported aggregate is kept only as a cross-check.
* Discrete Maths — a public weekly PDF.  Only the line belonging to the
  configured identity is parsed; ``plán`` supplies the maximum.

Privacy: only the matched student's row/line is used for the checksum and
detail payload.  Other students' data is never retained, logged, or stored.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import unicodedata

import httpx

from .models import PointsResult

__all__ = [
    "SourceError",
    "SourceParseError",
    "fetch_gsheet_points",
    "fetch_pdf_points",
    "parse_gsheet_csv",
    "parse_dm_pdf_text",
]


class SourceError(Exception):
    """Base exception for course source failures."""


class SourceParseError(SourceError, ValueError):
    """Raised when a source payload is malformed or the identity is missing."""


_USER_AGENT = "mffkit-courses/0.1 (read-only study-overview adapter)"
_DEFAULT_TIMEOUT = 20.0
_SERIES_COMPONENTS = frozenset({"q", "d1", "d2"})
_EMPTY_SCORE_MARKERS = frozenset({"", "-", "--", "—", "–", "−"})


def _fold(value: str) -> str:
    """Case/diacritic-insensitive normalisation for header/cell matching."""
    text = value.replace("\ufeff", "").strip()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _cell(row: list[str], index: int) -> str:
    if 0 <= index < len(row):
        return row[index]
    return ""


def _score(raw: str, *, context: str) -> float:
    value = raw.strip()
    if value in _EMPTY_SCORE_MARKERS:
        return 0.0
    try:
        return float(value.replace(",", "."))
    except ValueError as exc:
        raise SourceParseError(f"{context}: non-numeric score {value!r}") from exc


def _optional_number(raw: str) -> float | None:
    value = raw.strip()
    if value in _EMPTY_SCORE_MARKERS:
        return None
    try:
        return float(value.replace(",", "."))
    except ValueError:
        return None


def _series_groups(
    series_row: list[str],
    component_row: list[str],
    component_columns: list[int],
) -> list[list[int]]:
    """Group discovered component columns into series.

    Row 0 carries series numbers and row 1 carries repeated ``Q``/``D1``/``D2``
    labels.  Numbers may be written once per series (blank cells for the
    remaining components) or repeated on every column; both layouts are
    handled.  If the series row is blank entirely, a repeated ``Q`` starts a
    new series.
    """
    groups: list[list[int]] = []
    current_key = ""
    for column in component_columns:
        label = _fold(_cell(component_row, column))
        key = _fold(_cell(series_row, column))

        start_new = False
        if not groups:
            start_new = True
        elif label == "q" and any(
            _fold(_cell(component_row, existing)) == "q" for existing in groups[-1]
        ):
            start_new = True
        elif key and current_key and key != current_key:
            start_new = True
        elif key and not current_key:
            start_new = True

        if start_new:
            groups.append([column])
            current_key = key
        else:
            groups[-1].append(column)
            if key:
                current_key = key
    return groups


def _reported_sum_column(*header_rows: list[str]) -> int | None:
    width = max((len(row) for row in header_rows), default=0)
    for index in range(width):
        # The live sheet wraps this label across the two header rows
        # ("Suma bez 2" / "nejhorších"), so combine labels per column.
        folded = " ".join(_fold(_cell(row, index)) for row in header_rows)
        if "suma bez" in folded and "nejhor" in folded:
            return index
    return None


def parse_gsheet_csv(
    text: str,
    identity: str,
    *,
    drop_worst: int = 2,
    series_max: int = 10,
) -> PointsResult:
    """Parse a Linear Algebra Google Sheet CSV export.

    The returned points are computed from the matched student's series
    scores after dropping ``drop_worst`` lowest series.  ``max_points`` is
    ``(series_count - drop_worst) * series_max``.  A missing identity or a
    malformed layout raises :class:`mffkit.courses.SourceParseError`.
    """
    if not identity.strip():
        raise ValueError("identity must not be empty")
    if drop_worst < 0:
        raise ValueError("drop_worst must be >= 0")
    if series_max < 0:
        raise ValueError("series_max must be >= 0")

    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise SourceParseError("Linear Algebra CSV is malformed: expected two header rows")

    series_header = rows[0]
    component_header = rows[1]
    component_columns = [
        index
        for index, label in enumerate(component_header)
        if _fold(label) in _SERIES_COMPONENTS
    ]
    if not component_columns:
        raise SourceParseError(
            "Linear Algebra CSV is malformed: no Q/D1/D2 series component columns found"
        )

    groups = _series_groups(series_header, component_header, component_columns)
    series_count = len(groups)
    if drop_worst > series_count:
        raise SourceParseError(
            f"drop_worst={drop_worst} exceeds series_count={series_count}"
        )

    target = _fold(identity)
    student_row: list[str] | None = None
    for row in rows[2:]:
        if _fold(_cell(row, 0)) == target:
            student_row = row
            break
    if student_row is None:
        raise SourceParseError(f"Identity {identity!r} not found in Linear Algebra sheet")

    series_scores: list[float] = []
    for series_index, columns in enumerate(groups, start=1):
        series_scores.append(
            math.fsum(
                _score(
                    _cell(student_row, column),
                    context=f"series {series_index}",
                )
                for column in columns
            )
        )

    ranked = sorted(range(series_count), key=lambda index: (series_scores[index], index))
    dropped_indices = sorted(ranked[:drop_worst])
    dropped = set(dropped_indices)
    points = math.fsum(
        score for index, score in enumerate(series_scores) if index not in dropped
    )
    max_points = float((series_count - drop_worst) * series_max)

    detail: dict[str, object] = {
        "series_scores": series_scores,
        "dropped_indices": dropped_indices,
        "series_count": series_count,
        "drop_worst": drop_worst,
        "series_max": float(series_max),
    }
    reported_column = _reported_sum_column(series_header, component_header)
    if reported_column is not None:
        reported_sum = _optional_number(_cell(student_row, reported_column))
        if reported_sum is not None:
            detail["reported_sum"] = reported_sum

    checksum = hashlib.sha256(",".join(student_row).encode("utf-8")).hexdigest()
    return PointsResult(
        points=float(points),
        max_points=max_points,
        detail=detail,
        checksum=checksum,
        source="gsheet",
    )


def parse_dm_pdf_text(text: str, identity: str) -> PointsResult:
    """Parse extracted Discrete Maths PDF text.

    The total is the first number after the identity on the matching line;
    ``plán <n>`` in the document header, when present, supplies the maximum.
    Only the matched line is used for the checksum and detail.
    """
    if not identity.strip():
        raise ValueError("identity must not be empty")
    if not text.strip():
        raise SourceParseError("Discrete Maths PDF text is empty")

    pattern = re.compile(
        rf"^\s*\d+\s+{re.escape(identity.strip())}\s+(\d+(?:[.,]\d+)?)",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(text)
    if match is None:
        raise SourceParseError(f"Identity {identity!r} not found in Discrete Maths PDF")

    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end == -1:
        line_end = len(text)
    matched_line = text[line_start:line_end].strip()

    points = float(match.group(1).replace(",", "."))
    plan_match = re.search(r"pl[aá]n\s+(\d+)", text, re.IGNORECASE)
    max_points = float(plan_match.group(1)) if plan_match is not None else None

    detail: dict[str, object] = {"line": matched_line}
    if plan_match is not None:
        detail["plan"] = plan_match.group(0)

    checksum = hashlib.sha256(matched_line.encode("utf-8")).hexdigest()
    return PointsResult(
        points=points,
        max_points=max_points,
        detail=detail,
        checksum=checksum,
        source="pdf",
    )


def _raise_for_http_error(response: httpx.Response, *, source_name: str) -> None:
    try:
        _ = response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise SourceParseError(
            f"{source_name} request failed with HTTP {exc.response.status_code}"
        ) from exc


def fetch_gsheet_points(
    url: str,
    identity: str,
    *,
    drop_worst: int = 2,
    series_max: int = 10,
) -> PointsResult:
    """Fetch and parse the Linear Algebra public sheet CSV."""
    headers = {"User-Agent": _USER_AGENT, "Accept": "text/csv,*/*"}
    try:
        with httpx.Client(follow_redirects=True, timeout=_DEFAULT_TIMEOUT) as client:
            response = client.get(url, headers=headers)
    except httpx.RequestError as exc:
        raise SourceParseError(f"Linear Algebra sheet request failed: {exc}") from exc
    _raise_for_http_error(response, source_name="Linear Algebra sheet")
    return parse_gsheet_csv(
        response.text,
        identity,
        drop_worst=drop_worst,
        series_max=series_max,
    )


def fetch_pdf_points(
    url: str,
    identity: str,
    *,
    timeout: float = 20.0,
) -> PointsResult:
    """Fetch the Discrete Maths public PDF and parse the matching identity."""
    headers = {"User-Agent": _USER_AGENT, "Accept": "application/pdf,*/*"}
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as client:
            response = client.get(url, headers=headers)
    except httpx.RequestError as exc:
        raise SourceParseError(f"Discrete Maths PDF request failed: {exc}") from exc
    _raise_for_http_error(response, source_name="Discrete Maths PDF")

    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise SourceParseError(
            "pypdf is required to read the Discrete Maths PDF; install mffkit with pypdf>=5"
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(response.content))
        extracted = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 - surface any PDF backend failure clearly
        raise SourceParseError(f"Discrete Maths PDF could not be read: {exc}") from exc

    return parse_dm_pdf_text(extracted, identity)
