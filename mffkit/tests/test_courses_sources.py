"""Fixture-based tests for public course point sources (no network)."""

from __future__ import annotations

import hashlib

import pytest

from mffkit.courses import (
    DEFAULT_DISCRETE_MATHS_PDF_URL,
    DEFAULT_LINEAR_ALGEBRA_SHEET_URL,
    DEFAULT_STUDY_IDENTITY,
    CoursesConfig,
    SourceParseError,
    parse_dm_pdf_text,
    parse_gsheet_csv,
)


def _la_csv(*, other_series_score: int = 1) -> str:
    """Build a 12-series Linear Algebra CSV fixture with mforgo scoring 22."""
    series_header = [""]
    component_header = ["nickname"]
    for series in range(1, 13):
        series_header.extend([str(series), "", ""])
        component_header.extend(["Q", "D1", "D2"])
    series_header.extend(["Opravný zápočtový", "Suma bez 2", "Midterm"])
    component_header.extend(["test", "nejhorších", "M"])

    mforgo = ["mforgo"]
    mforgo.extend(["10", "", ""])  # series 1: blank cells count as 0
    mforgo.extend(["10", "-", ""])  # series 2: dash counts as 0
    mforgo.extend(["2", "", "-"])  # series 3
    mforgo.extend(["0"] * 27)  # series 4..12
    mforgo.extend(["0", "22", "5"])  # extra columns must be ignored

    other = ["other", str(other_series_score)]
    other.extend(["0"] * 35)
    other.extend(["0", "33", "1"])

    rows = [series_header, component_header, mforgo, other]
    return "\n".join(",".join(row) for row in rows) + "\n"


_DM_TEXT = """Výsledky cvičení z Diskrétní matematiky
plán 160
zápočet 70

1 mforgo 24 4 3 4 2 2 4 5
2 other 18 3 2 4 1 2 3 3
"""


def test_parse_gsheet_csv_returns_dropped_series_total() -> None:
    result = parse_gsheet_csv(_la_csv(), "mforgo")

    assert result.points == 22.0
    assert result.max_points == 100.0
    assert result.source == "gsheet"
    assert result.detail["series_scores"] == [10.0, 10.0, 2.0, *([0.0] * 9)]
    assert result.detail["dropped_indices"] == [3, 4]
    assert result.detail["series_count"] == 12
    assert result.detail["drop_worst"] == 2
    assert result.detail["series_max"] == 10.0
    assert result.detail["reported_sum"] == 22.0
    assert len(result.checksum) == 64


def test_parse_gsheet_csv_checksum_covers_only_matched_row() -> None:
    first = parse_gsheet_csv(_la_csv(other_series_score=1), "mforgo")
    second = parse_gsheet_csv(_la_csv(other_series_score=9), "mforgo")

    assert first.points == second.points == 22.0
    assert first.checksum == second.checksum


def test_parse_gsheet_csv_honours_custom_drop_and_series_max() -> None:
    result = parse_gsheet_csv(_la_csv(), "mforgo", drop_worst=0, series_max=20)

    assert result.points == 22.0
    assert result.max_points == 240.0
    assert result.detail["dropped_indices"] == []
    assert result.detail["reported_sum"] == 22.0


def test_parse_gsheet_csv_missing_identity_raises() -> None:
    with pytest.raises(SourceParseError, match="not found"):
        _ = parse_gsheet_csv(_la_csv(), "nobody")


def test_parse_gsheet_csv_rejects_malformed_header() -> None:
    with pytest.raises(SourceParseError, match="no Q/D1/D2"):
        _ = parse_gsheet_csv("nickname,foo\nmforgo,1\n", "mforgo")


def test_parse_dm_pdf_text_returns_total_and_plan_max() -> None:
    result = parse_dm_pdf_text(_DM_TEXT, "mforgo")
    line = "1 mforgo 24 4 3 4 2 2 4 5"

    assert result.points == 24.0
    assert result.max_points == 160.0
    assert result.source == "pdf"
    assert result.detail["line"] == line
    assert result.checksum == hashlib.sha256(line.encode("utf-8")).hexdigest()


def test_parse_dm_pdf_checksum_covers_only_matched_line() -> None:
    changed_other_student = _DM_TEXT.replace(
        "2 other 18 3 2 4 1 2 3 3",
        "2 other 99 9 9 9 9 9 9 9",
    )
    first = parse_dm_pdf_text(_DM_TEXT, "mforgo")
    second = parse_dm_pdf_text(changed_other_student, "mforgo")

    assert first.points == second.points == 24.0
    assert first.checksum == second.checksum


def test_parse_dm_pdf_text_without_plan_has_no_max() -> None:
    result = parse_dm_pdf_text("1 mforgo 24 4 3\n", "mforgo")

    assert result.points == 24.0
    assert result.max_points is None


def test_parse_dm_pdf_text_accepts_decimal_comma() -> None:
    result = parse_dm_pdf_text("plán 100\n1 mforgo 24,5 4 3\n", "mforgo")

    assert result.points == 24.5
    assert result.max_points == 100.0


def test_parse_dm_pdf_text_missing_identity_raises() -> None:
    with pytest.raises(SourceParseError, match="not found"):
        _ = parse_dm_pdf_text(_DM_TEXT, "nobody")


def test_courses_config_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LINEAR_ALGEBRA_SHEET_URL", raising=False)
    monkeypatch.delenv("DISCRETE_MATHS_PDF_URL", raising=False)
    monkeypatch.delenv("STUDY_IDENTITY", raising=False)

    config = CoursesConfig.from_env()

    assert config.linear_algebra_sheet_url == DEFAULT_LINEAR_ALGEBRA_SHEET_URL
    assert config.discrete_maths_pdf_url == DEFAULT_DISCRETE_MATHS_PDF_URL
    assert config.study_identity == DEFAULT_STUDY_IDENTITY == "mforgo"


def test_courses_config_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINEAR_ALGEBRA_SHEET_URL", "https://example.test/la.csv")
    monkeypatch.setenv("DISCRETE_MATHS_PDF_URL", "https://example.test/dm.pdf")
    monkeypatch.setenv("STUDY_IDENTITY", "student")

    config = CoursesConfig.from_env()

    assert config.linear_algebra_sheet_url == "https://example.test/la.csv"
    assert config.discrete_maths_pdf_url == "https://example.test/dm.pdf"
    assert config.study_identity == "student"

    explicit = CoursesConfig.from_env(study_identity="explicit")
    assert explicit.study_identity == "explicit"
