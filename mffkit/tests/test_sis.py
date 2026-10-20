"""Tests for the SIS module (manual import first-class, automation feature-flagged)."""

from __future__ import annotations

import builtins
import hashlib
import io
import json
import os
from datetime import datetime

import pytest

from mffkit.sis import (
    SisConfig,
    SisConfigError,
    SisError,
    SisGrade,
    SisParseError,
    fetch_automation,
    parse_csv,
    parse_json,
    parse_xlsx,
)


def test_env_parsing_defaults_all_flags_off():
    # Clear env vars if present
    for k in ["SIS_ENABLED", "SIS_AUTOMATION", "SIS_RATE_LIMIT_PER_MIN", "SIS_USER_AGENT", "SIS_FALLBACK_TO_MANUAL"]:
        os.environ.pop(k, None)
    cfg = SisConfig.from_env()
    assert cfg.SIS_ENABLED is False
    assert cfg.SIS_AUTOMATION is False
    assert cfg.SIS_RATE_LIMIT_PER_MIN == 1
    assert cfg.SIS_USER_AGENT == "AcademicOS/0.1 (+personal)"
    assert cfg.SIS_FALLBACK_TO_MANUAL is True


def test_bool_coercion():
    for k in ["SIS_ENABLED", "SIS_AUTOMATION", "SIS_FALLBACK_TO_MANUAL"]:
        os.environ.pop(k, None)
    os.environ["SIS_ENABLED"] = "1"
    os.environ["SIS_AUTOMATION"] = "true"
    os.environ["SIS_FALLBACK_TO_MANUAL"] = "yes"
    cfg = SisConfig.from_env()
    assert cfg.SIS_ENABLED is True
    assert cfg.SIS_AUTOMATION is True
    assert cfg.SIS_FALLBACK_TO_MANUAL is True
    os.environ.pop("SIS_ENABLED")
    os.environ.pop("SIS_AUTOMATION")
    os.environ.pop("SIS_FALLBACK_TO_MANUAL")

    os.environ["SIS_ENABLED"] = "on"
    os.environ["SIS_AUTOMATION"] = "0"
    os.environ["SIS_FALLBACK_TO_MANUAL"] = "off"
    cfg = SisConfig.from_env()
    assert cfg.SIS_ENABLED is True
    assert cfg.SIS_AUTOMATION is False
    assert cfg.SIS_FALLBACK_TO_MANUAL is False
    os.environ.pop("SIS_ENABLED")
    os.environ.pop("SIS_AUTOMATION")
    os.environ.pop("SIS_FALLBACK_TO_MANUAL")


def test_automation_blocked_while_disabled():
    for k in ["SIS_ENABLED", "SIS_AUTOMATION", "SIS_FALLBACK_TO_MANUAL"]:
        os.environ.pop(k, None)
    cfg = SisConfig(SIS_ENABLED=False, SIS_AUTOMATION=True, SIS_FALLBACK_TO_MANUAL=True)
    with pytest.raises(SisConfigError) as exc:
        _ = cfg.automation_allowed
    assert "disabled" in str(exc.value).lower() or "enabled" in str(exc.value).lower()

    # fetch_automation should raise
    with pytest.raises(SisConfigError):
        fetch_automation()


def test_csv_parse_happy_path_and_corrupt_row_rejection():
    csv_text = """course_code,course_name,semester,control_type,grade_value,credits,recognized,attempt,passed
NMAG101,Matematická analýza I,ZS 2025/26,exam,1,6,false,1,true
"""
    grades, provenance = parse_csv(csv_text)
    assert len(grades) == 1
    g = grades[0]
    assert isinstance(g, SisGrade)
    assert g.course_code == "NMAG101"
    assert g.source == "manual"
    assert g.checksum == hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    assert isinstance(g.parsed_at, datetime)
    assert provenance["source"] == "manual"
    assert provenance["row_count"] == 1

    # corrupt row
    bad_csv = """course_code,course_name,semester,control_type,grade_value,credits,recognized,attempt,passed
,MissingCode,ZS 2025/26,exam,1,6,false,1,true
"""
    with pytest.raises(SisParseError) as exc:
        parse_csv(bad_csv)
    assert "row" in str(exc.value).lower()


def test_json_list_and_wrapper_forms():
    data_list = [
        {
            "course_code": "NMAI059",
            "course_name": "Pravděpodobnost a statistika",
            "semester": "LS 2025/26",
            "control_type": "exam",
            "grade_value": 2,
            "credits": 6,
            "recognized": False,
            "attempt": 1,
            "passed": True,
        }
    ]
    grades, provenance = parse_json(json.dumps(data_list))
    assert len(grades) == 1
    assert grades[0].course_code == "NMAI059"
    assert provenance["format"] == "json"

    data_wrap = {"grades": data_list}
    grades2, provenance2 = parse_json(json.dumps(data_wrap))
    assert len(grades2) == 1
    assert grades2[0].course_code == "NMAI059"


def test_column_alias_case_normalization():
    csv_text = """KOD,NÁZEV,SEMESTR,TYP,HODNOCENÍ,KREDIT,UZNANO,POKUS,PROSPEL
NMAG102,Lineární algebra,ZS 2025/26,zápočet,1,5,0,1,ano
"""
    grades, _ = parse_csv(csv_text)
    assert len(grades) == 1
    g = grades[0]
    assert g.course_code == "NMAG102"
    assert g.credits == 5.0
    assert g.recognized is False
    assert g.attempt == 1
    assert g.passed is True


def test_checksum_determinism():
    csv_text = """course_code,credits,grade_value
A,3,1
"""
    g1, p1 = parse_csv(csv_text)
    g2, p2 = parse_csv(csv_text)
    assert g1[0].checksum == g2[0].checksum
    assert p1["checksum"] == p2["checksum"]
    csv_text2 = """course_code,credits,grade_value
A,3,2
"""
    g3, _ = parse_csv(csv_text2)
    assert g1[0].checksum != g3[0].checksum


def test_provenance_fields_set():
    csv_text = """course_code,credits
X,1
"""
    grades, provenance = parse_csv(csv_text)
    assert grades[0].source == "manual"
    assert "checksum" in provenance
    assert provenance["row_count"] == 1


def test_recognized_attempt_passed_coercion():
    csv_text = """course_code,credits,recognized,attempt,passed
Y,2,true,2,yes
"""
    grades, _ = parse_csv(csv_text)
    g = grades[0]
    assert g.recognized is True
    assert g.attempt == 2
    assert g.passed is True


def test_xlsx_parser_raises_helpful_importerror_when_openpyxl_missing(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "openpyxl" or name.startswith("openpyxl."):
            raise ImportError("No module named 'openpyxl'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError) as exc:
        parse_xlsx("/tmp/nonexistent.xlsx")
    msg = str(exc.value)
    assert "openpyxl" in msg
    assert "mffkit[xlsx]" in msg
