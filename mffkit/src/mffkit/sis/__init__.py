"""SIS module (experimental, feature-flagged).

Manual import (CSV/JSON/XLSX) is the first-class data path.
Automation is only behind opt-in flags with documented caveats.
"""

from __future__ import annotations

__all__ = [
    "SisError",
    "SisParseError",
    "SisConfigError",
    "SisConfig",
    "SisGrade",
    "parse_csv",
    "parse_json",
    "parse_xlsx",
    "fetch_automation",
]


class SisError(Exception):
    """Base exception for SIS module."""


class SisParseError(SisError):
    """Error parsing SIS data."""


class SisConfigError(SisError):
    """Error related to SIS configuration."""


from .config import SisConfig, fetch_automation
from .models import SisGrade
from .parser import parse_csv, parse_json, parse_xlsx
