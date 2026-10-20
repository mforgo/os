"""Versioned scholarship rules (deterministic).

The source of truth for numbers is design/03 §3.3.3 (SZŘ UK čl. 32 +
Opatření děkana č. 17/2026, effective 1 Oct 2026). The ruleset is versioned
so future changes can be added without breaking the deterministic calculator.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final

from .enums import Group

__all__ = ["ScholarshipRule", "RULE_2026_27", "rule_for"]


@dataclass(frozen=True)
class ScholarshipRule:
    """A versioned set of scholarship thresholds and base eligibility rules."""

    rule_version: str
    effective_from: date
    description: str

    # Group thresholds (avg <= threshold -> eligible for that tier)
    ia_higher_avg_max: float
    ia_higher_amount_kc: int
    ia_lower_avg_max: float
    ia_lower_amount_kc: int

    ib_higher_avg_max: float
    ib_higher_amount_kc: int
    ib_lower_avg_max: float
    ib_lower_amount_kc: int

    ii_higher_avg_max: float
    ii_higher_amount_kc: int
    ii_lower_avg_max: float
    ii_lower_amount_kc: int

    iii_higher_avg_max: float
    iii_higher_amount_kc: int
    iii_lower_avg_max: float
    iii_lower_amount_kc: int

    # Base eligibility
    min_credits_per_year: int
    min_credits_per_semester_ia_ib: int
    min_gradeable_results: int
    floor_rule_percent: float  # >= 10% floor rule (0.10)
    include_failures_in_avg: bool
    exclude_recognized: bool
    exclude_plain_credit_from_avg: bool


RULE_2026_27: Final[ScholarshipRule] = ScholarshipRule(
    rule_version="2026/27",
    effective_from=date(2026, 10, 1),
    description=(
        "Opatření děkana č. 17/2026 (effective 1 Oct 2026) — "
        "design/03 §3.3.3"
    ),
    # Ia (1st Bc): 1st sem | 1.2 -> 15000 | 1.5 -> 10000
    ia_higher_avg_max=1.2,
    ia_higher_amount_kc=15000,
    ia_lower_avg_max=1.5,
    ia_lower_amount_kc=10000,
    # Ib (2nd Bc): 2nd sem year1 | 1.2 -> 15000 | 1.5 -> 10000
    ib_higher_avg_max=1.2,
    ib_higher_amount_kc=15000,
    ib_lower_avg_max=1.5,
    ib_lower_amount_kc=10000,
    # II (3rd Bc/1st NMgr): previous year | 1.1 -> 20000 | 1.3 -> 12000
    ii_higher_avg_max=1.1,
    ii_higher_amount_kc=20000,
    ii_lower_avg_max=1.3,
    ii_lower_amount_kc=12000,
    # III (2nd NMgr): previous year | 1.1 -> 20000 | 1.2 -> 12000
    iii_higher_avg_max=1.1,
    iii_higher_amount_kc=20000,
    iii_lower_avg_max=1.2,
    iii_lower_amount_kc=12000,
    # Base
    min_credits_per_year=60,
    min_credits_per_semester_ia_ib=30,
    min_gradeable_results=1,
    floor_rule_percent=0.10,
    include_failures_in_avg=True,
    exclude_recognized=True,
    exclude_plain_credit_from_avg=True,
)


def rule_for(as_of: date | None = None) -> ScholarshipRule:
    """Return the applicable rule set for a given date.

    The default is the 2026/27 ruleset (effective 2026-10-01). The function
    is deterministic and has no time-dependent behavior unless ``as_of`` is
    explicitly provided (tests inject ``as_of``).
    """
    if as_of is None:
        return RULE_2026_27
    # Future rule changes can be added here by comparing dates. For now only
    # 2026/27 exists; return it if as_of >= effective_from, else fall back.
    if as_of >= RULE_2026_27.effective_from:
        return RULE_2026_27
    return RULE_2026_27
