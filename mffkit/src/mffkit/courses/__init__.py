"""Read-only public course point adapters (Linear Algebra + Discrete Maths).

The fetchers make low-rate, read-only HTTP requests to public sources.  Pure
parsers are exposed separately so tests never need network access.  Only the
configured student's row/line is parsed; other students' data is never stored
or logged.
"""

from __future__ import annotations

__all__ = [
    "CoursesConfig",
    "DEFAULT_DISCRETE_MATHS_PDF_URL",
    "DEFAULT_LINEAR_ALGEBRA_SHEET_URL",
    "DEFAULT_STUDY_IDENTITY",
    "PointsResult",
    "SourceError",
    "SourceParseError",
    "fetch_gsheet_points",
    "fetch_pdf_points",
    "parse_gsheet_csv",
    "parse_dm_pdf_text",
]


from .config import (
    DEFAULT_DISCRETE_MATHS_PDF_URL,
    DEFAULT_LINEAR_ALGEBRA_SHEET_URL,
    DEFAULT_STUDY_IDENTITY,
    CoursesConfig,
)
from .models import PointsResult
from .sources import (
    SourceError,
    SourceParseError,
    fetch_gsheet_points,
    fetch_pdf_points,
    parse_dm_pdf_text,
    parse_gsheet_csv,
)
