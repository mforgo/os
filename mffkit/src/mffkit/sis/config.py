"""SIS feature-flag configuration.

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

import os
from dataclasses import dataclass

from . import SisConfigError

__all__ = ["SisConfig"]


def _parse_bool(value: str | None) -> bool:
    if value is None:
        return False
    v = value.strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off", ""):
        return False
    # Be tolerant but explicit about common forms
    return v in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class SisConfig:
    """SIS configuration sourced from environment variables."""

    SIS_ENABLED: bool = False
    SIS_AUTOMATION: bool = False
    SIS_RATE_LIMIT_PER_MIN: int = 1
    SIS_USER_AGENT: str = "AcademicOS/0.1 (+personal)"
    SIS_FALLBACK_TO_MANUAL: bool = True

    @classmethod
    def from_env(cls) -> "SisConfig":
        return cls(
            SIS_ENABLED=_parse_bool(os.environ.get("SIS_ENABLED")),
            SIS_AUTOMATION=_parse_bool(os.environ.get("SIS_AUTOMATION")),
            SIS_RATE_LIMIT_PER_MIN=int(os.environ.get("SIS_RATE_LIMIT_PER_MIN", "1")),
            SIS_USER_AGENT=os.environ.get("SIS_USER_AGENT", "AcademicOS/0.1 (+personal)"),
            SIS_FALLBACK_TO_MANUAL=_parse_bool(os.environ.get("SIS_FALLBACK_TO_MANUAL"))
            if os.environ.get("SIS_FALLBACK_TO_MANUAL") is not None
            else True,
        )

    @property
    def automation_allowed(self) -> bool:
        """Return True ONLY when enabled AND automation AND fallback flags permit.

        Hard guard: raises SisConfigError if automation is requested while disabled.
        """
        if self.SIS_AUTOMATION and not self.SIS_ENABLED:
            raise SisConfigError(
                "SIS automation requested but SIS_ENABLED is false. "
                "Safety caveats: /studium/rozvrhng/ disallowed by robots.txt; "
                "CAS lockout risk (5 failed → 20 min); HTML structure volatile. "
                "Manual import is the first-class path."
            )
        if self.SIS_ENABLED and self.SIS_AUTOMATION and self.SIS_FALLBACK_TO_MANUAL:
            return True
        return False


def fetch_automation(*args, **kwargs):
    """Automation is a no-op stub - raises SisConfigError when flags are off."""
    raise SisConfigError(
        "SIS automation is disabled by default. "
        "Safety caveats: /studium/rozvrhng/ disallowed by is.cuni.cz/robots.txt; "
        "CAS lockout (5 failed → 20 min); HTML structure volatility. "
        "Manual import (CSV/JSON/XLSX) is the first-class path."
    )
