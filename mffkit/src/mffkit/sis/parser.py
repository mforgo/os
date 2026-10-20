"""SIS manual import parsers (CSV/JSON/XLSX).

Safety caveats (MUST be observed):
- /studium/rozvrhng/ disallowed by is.cuni.cz/robots.txt (intent). Automated
  access may violate ToS/usage policy; use only for personal, low-rate access.
- Credential automation against CAS is fragile and can trigger lockout
  (5 failed → 20 min). Prefer session-based with stored cookie, or manual import.
- HTML structure changes frequently (semester breaks) → schema validation
  required; parse failures must be surfaced.
- Manual import is the first-class path with automation default-off.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import SisParseError
from .models import SisGrade

__all__ = ["parse_csv", "parse_json", "parse_xlsx"]


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _coerce_bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    s = str(v).strip().lower()
    return s in ("true", "1", "yes", "y", "ano", "a", "on")


def _coerce_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        # Try int
        if isinstance(v, int) and not isinstance(v, bool):
            return v
        s = str(v).strip()
        # Remove non-digit chars except leading -
        # but simple case
        return int(float(s)) if "." in s else int(s)
    except Exception:
        return None


def _coerce_float(v: Any) -> float:
    if v is None or v == "":
        return 0.0
    try:
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
        s = str(v).strip().replace(",", ".")
        return float(s)
    except Exception:
        return 0.0


def _coerce_passed(v: Any) -> bool | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "y", "ano", "a", "on", "passed", "splneno", "splněno"):
        return True
    if s in ("false", "0", "no", "n", "ne", "failed", "neprospel", "neprospělo"):
        return False
    return None


def _normalize_key(k: str) -> str:
    return k.strip().lower().replace(" ", "_")


def _find_alias(row: dict[str, Any], aliases: list[str]) -> Any:
    for alias in aliases:
        # try exact normalized match
        for k, v in row.items():
            if _normalize_key(str(k)) == _normalize_key(alias):
                return v
        # also try partial
    return None


def _extract_field(row: dict[str, Any], *aliases: str) -> Any:
    for alias in aliases:
        v = _find_alias(row, [alias])
        if v is not None:
            return v
    return None


def _build_grade_from_row(row: dict[str, Any], raw_bytes: bytes, source: str = "manual") -> SisGrade:
    course_code = _extract_field(
        row,
        "course_code",
        "kod",
        "subject_code",
        "code",
        "predmet_kod",
        "predmetkod",
    )
    course_name = _extract_field(
        row,
        "course_name",
        "nazev",
        "name",
        "subject_name",
        "predmet",
        "predmet_nazev",
    )
    semester = _extract_field(row, "semester", "semestr", "term")
    control_type = _extract_field(row, "control_type", "typ", "type", "kontrola", "form")
    grade_value = _extract_field(
        row,
        "grade_value",
        "grade",
        "hodnoceni",
        "znamka",
        "mark",
    )
    credits = _extract_field(row, "credits", "kredit", "kredity", "ects")
    recognized = _extract_field(row, "recognized", "uznano", "recognized", "uznane")
    attempt = _extract_field(row, "attempt", "pokus", "attempt")
    passed = _extract_field(row, "passed", "passed", "prospel", "splneno")

    if course_code is None or str(course_code).strip() == "":
        raise SisParseError("Missing course_code")

    checksum = _sha256_hex(raw_bytes)
    parsed_at = _now_utc()

    return SisGrade(
        course_code=str(course_code).strip(),
        course_name=str(course_name).strip() if course_name is not None and str(course_name).strip() else None,
        semester=str(semester).strip() if semester is not None and str(semester).strip() else None,
        control_type=str(control_type).strip() if control_type is not None and str(control_type).strip() else None,
        grade_value=grade_value,
        credits=_coerce_float(credits),
        recognized=_coerce_bool(recognized),
        attempt=_coerce_int(attempt),
        passed=_coerce_passed(passed),
        source=source,  # type: ignore
        checksum=checksum,
        parsed_at=parsed_at,
    )


def parse_csv(path_or_text: str | Path | io.TextIOBase) -> tuple[list[SisGrade], dict[str, Any]]:
    """Parse CSV. Accepts path or text."""
    if isinstance(path_or_text, (str, Path)) and not isinstance(path_or_text, io.TextIOBase):
        p = Path(path_or_text)
        if p.exists():
            raw_bytes = p.read_bytes()
            text = raw_bytes.decode("utf-8-sig")
        else:
            # treat as text
            text = str(path_or_text)
            raw_bytes = text.encode("utf-8")
    elif hasattr(path_or_text, "read"):
        content = path_or_text.read()
        if isinstance(content, bytes):
            raw_bytes = content
            text = raw_bytes.decode("utf-8-sig")
        else:
            text = str(content)
            raw_bytes = text.encode("utf-8")
    else:
        text = str(path_or_text)
        raw_bytes = text.encode("utf-8")

    f = io.StringIO(text)
    reader = csv.DictReader(f)
    grades: list[SisGrade] = []
    for idx, row in enumerate(reader):
        try:
            # Use row content for checksum? Tests say "checksum determinism (same input → same sha256; different input → different)"
            # Use the full raw input bytes for checksum as specified
            grade = _build_grade_from_row(dict(row), raw_bytes, source="manual")
            grades.append(grade)
        except SisParseError as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e
        except Exception as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e

    provenance = {
        "source": "manual",
        "format": "csv",
        "row_count": len(grades),
        "checksum": _sha256_hex(raw_bytes),
    }
    return grades, provenance


def parse_json(path_or_text: str | Path | io.TextIOBase) -> tuple[list[SisGrade], dict[str, Any]]:
    """Parse JSON. Accepts list-of-dicts or wrapper object with 'grades' key."""
    if isinstance(path_or_text, (str, Path)) and not isinstance(path_or_text, io.TextIOBase):
        p = Path(path_or_text)
        if p.exists():
            raw_bytes = p.read_bytes()
            text = raw_bytes.decode("utf-8-sig")
        else:
            text = str(path_or_text)
            raw_bytes = text.encode("utf-8")
    elif hasattr(path_or_text, "read"):
        content = path_or_text.read()
        if isinstance(content, bytes):
            raw_bytes = content
            text = raw_bytes.decode("utf-8-sig")
        else:
            text = str(content)
            raw_bytes = text.encode("utf-8")
    else:
        text = str(path_or_text)
        raw_bytes = text.encode("utf-8")

    try:
        data = json.loads(text)
    except Exception as e:
        raise SisParseError(f"Invalid JSON: {e}") from e

    if isinstance(data, dict):
        if "grades" in data:
            rows = data["grades"]
        else:
            # maybe the dict itself is a single row?
            rows = [data]
    elif isinstance(data, list):
        rows = data
    else:
        raise SisParseError("JSON must be a list of dicts or an object with 'grades' key")

    grades: list[SisGrade] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            raise SisParseError(f"Corrupt row at index {idx}: row must be an object")
        try:
            grade = _build_grade_from_row(row, raw_bytes, source="manual")
            grades.append(grade)
        except SisParseError as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e
        except Exception as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e

    provenance = {
        "source": "manual",
        "format": "json",
        "row_count": len(grades),
        "checksum": _sha256_hex(raw_bytes),
    }
    return grades, provenance


def parse_xlsx(path: str | Path) -> tuple[list[SisGrade], dict[str, Any]]:
    """Parse XLSX. openpyxl imported lazily inside parse_xlsx."""
    try:
        import openpyxl  # type: ignore
    except ImportError as e:
        raise ImportError("openpyxl is required for XLSX parsing. Install with: pip install mffkit[xlsx]") from e

    p = Path(path)
    raw_bytes = p.read_bytes()
    try:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
    except Exception as e:
        raise SisParseError(f"Invalid XLSX: {e}") from e

    ws = wb.active
    if ws is None:
        raise SisParseError("XLSX has no active worksheet")

    rows_iter = ws.iter_rows(values_only=True)
    try:
        headers = next(rows_iter)
    except StopIteration:
        raise SisParseError("XLSX is empty")

    # Normalize headers
    header_list = []
    for h in headers:
        if h is None:
            header_list.append("")
        else:
            header_list.append(str(h))

    grades: list[SisGrade] = []
    for idx, row_vals in enumerate(rows_iter):
        row_dict: dict[str, Any] = {}
        for i, h in enumerate(header_list):
            if i < len(row_vals):
                row_dict[h] = row_vals[i]
            else:
                row_dict[h] = None
        try:
            grade = _build_grade_from_row(row_dict, raw_bytes, source="manual")
            grades.append(grade)
        except SisParseError as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e
        except Exception as e:
            raise SisParseError(f"Corrupt row at index {idx}: {e}") from e

    provenance = {
        "source": "manual",
        "format": "xlsx",
        "row_count": len(grades),
        "checksum": _sha256_hex(raw_bytes),
    }
    return grades, provenance
