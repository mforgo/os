"""Tests for the deterministic scholarship calculator.

Covers all groups, both threshold tiers, boundary values, failure inclusion,
recognized exclusion, plain zápočet exclusion, ≥10% floor rule, credit/duration
base rules, versioning, and determinism.
"""

from datetime import date

from mffkit.calc import (
    Calculator,
    Check,
    ControlType,
    CourseResult,
    Group,
    GroupOutcome,
    RULE_2026_27,
    ScholarshipRequest,
    ScholarshipResult,
    Tier,
    calculate,
    rule_for,
)


def _exam(code: str, grade: object, credits: float = 3.0, recognized: bool = False) -> CourseResult:
    return CourseResult(
        course_code=code,
        course_name=code,
        control_type=ControlType.EXAM,
        grade_value=grade,
        credits=credits,
        recognized=recognized,
    )


def _class_credit(code: str, grade: object, credits: float = 2.0, recognized: bool = False) -> CourseResult:
    return CourseResult(
        course_code=code,
        control_type=ControlType.CLASSIFIED_CREDIT,
        grade_value=grade,
        credits=credits,
        recognized=recognized,
    )


def _plain_credit(code: str, credits: float = 1.0, recognized: bool = False) -> CourseResult:
    return CourseResult(
        course_code=code,
        control_type=ControlType.CREDIT,
        grade_value="E",  # irrelevant for plain credit
        credits=credits,
        recognized=recognized,
    )


def test_versioning_defaults():
    res = calculate(ScholarshipRequest(results=[]))
    assert res.rule_version == "2026/27"
    assert res.effective_from == date(2026, 10, 1)
    assert RULE_2026_27.rule_version == "2026/27"
    assert rule_for() is RULE_2026_27
    assert rule_for(as_of=date(2026, 10, 1)) is RULE_2026_27
    assert rule_for(as_of=date(2027, 1, 1)) is RULE_2026_27


def test_determinism():
    req = ScholarshipRequest(
        results=[
            _exam("A", 1.0, credits=3),
            _exam("B", 2.0, credits=3),
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    r1 = calculate(req)
    r2 = calculate(req)
    assert r1 == r2
    assert r1.weighted_average == r2.weighted_average


def test_failure_included_in_average():
    # Failures (4/F) are included in weighted average
    req = ScholarshipRequest(
        results=[
            _exam("A", 1.0, credits=3),  # 3.0
            _exam("F", "F", credits=3),   # 12.0 total weight sum 15, avg 2.5
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 2.5
    assert res.gradeable_results_count == 2


def test_recognized_excluded():
    req = ScholarshipRequest(
        results=[
            _exam("A", 1.0, credits=3, recognized=True),  # excluded
            _exam("B", 2.0, credits=3),                   # included
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 2.0
    assert res.total_credits_included == 3.0


def test_plain_credit_excluded_from_average():
    req = ScholarshipRequest(
        results=[
            _plain_credit("Z", credits=5),  # excluded from avg
            _exam("A", 1.0, credits=3),     # included
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 1.0
    assert res.total_credits_included == 3.0
    assert res.gradeable_results_count == 1


def test_classified_credit_included():
    req = ScholarshipRequest(
        results=[
            _class_credit("C", 2.0, credits=2),
            _exam("A", 1.0, credits=4),
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == (2*2 + 1*4) / (6)  # 8/6~1.333...
    assert abs(res.weighted_average - 8/6) < 1e-9

def test_group_ib_higher_tier():
    # Ib: 2nd sem year1, avg <= 1.2 -> 15000
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=6), _exam("A", 1.0, credits=6)],
        year_of_study=1,
        semester=2,
        standard_duration_years=3,
        credits_obtained_year=30,
    )
    res = calculate(req)
    ib = next(g for g in res.groups if g.group == Group.IB)
    assert ib.eligible
    assert ib.tier == Tier.HIGHER
    assert ib.amount_kc == 15000


def test_group_ib_lower_tier():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=3), _exam("C", 2.0, credits=3)],  # avg 1.5
        year_of_study=1,
        semester=2,
        standard_duration_years=3,
        credits_obtained_year=30,
    )
    res = calculate(req)
    ib = next(g for g in res.groups if g.group == Group.IB)
    assert ib.eligible
    assert ib.tier == Tier.LOWER
    assert ib.amount_kc == 10000


def test_group_ii_higher_tier():
    # II: previous year, avg <= 1.1 -> 20000
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=9), _exam("A", 1.0, credits=3)],  # avg 1.0
        year_of_study=3,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    ii = next(g for g in res.groups if g.group == Group.II)
    assert ii.eligible
    assert ii.tier == Tier.HIGHER
    assert ii.amount_kc == 20000


def test_group_ii_lower_tier():
    # II: avg <= 1.3 and > 1.1 -> 12000
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=3), _exam("C", 2.0, credits=3)],  # avg 1.5? 1.5>1.3 so not eligible for II
        # better: (1*7 + 2*3)/10 = 1.3 exactly
        results_alt=[_exam("A", 1.0, credits=7), _exam("C", 2.0, credits=3)],
    )
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=7), _exam("C", 2.0, credits=3)],
        year_of_study=3,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 1.3
    ii = next(g for g in res.groups if g.group == Group.II)
    assert ii.eligible
    assert ii.tier == Tier.LOWER
    assert ii.amount_kc == 12000


def test_group_ii_boundary_11_higher():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=9), _exam("C", 2.0, credits=1)],  # (9+2)/10=1.1
        year_of_study=3,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 1.1
    ii = next(g for g in res.groups if g.group == Group.II)
    assert ii.eligible
    assert ii.tier == Tier.HIGHER


def test_group_ii_above_13_not_eligible():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=3), _exam("C", 2.0, credits=7)],  # (3+14)/10=1.7
        year_of_study=3,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    ii = next(g for g in res.groups if g.group == Group.II)
    assert not ii.eligible

def test_group_iii_higher_tier():
    # III: 2nd NMgr, avg <= 1.1 -> 20000
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=6), _exam("A", 1.0, credits=6)],
        year_of_study=2,
        semester=2,
        standard_duration_years=2,
        credits_obtained_year=60,
    )
    res = calculate(req)
    iii = next(g for g in res.groups if g.group == Group.III)
    assert iii.eligible
    assert iii.tier == Tier.HIGHER
    assert iii.amount_kc == 20000


def test_group_iii_lower_tier():
    # III: avg <= 1.2 and > 1.1 -> 12000
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=8), _exam("C", 2.0, credits=2)],  # (8+4)/10=1.2
        year_of_study=2,
        semester=2,
        standard_duration_years=2,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == 1.2
    iii = next(g for g in res.groups if g.group == Group.III)
    assert iii.eligible
    assert iii.tier == Tier.LOWER
    assert iii.amount_kc == 12000


def test_group_iii_boundary_11_higher():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=9), _exam("C", 2.0, credits=1)],  # 1.1
        year_of_study=2,
        semester=2,
        standard_duration_years=2,
        credits_obtained_year=60,
    )
    res = calculate(req)
    iii = next(g for g in res.groups if g.group == Group.III)
    assert iii.eligible
    assert iii.tier == Tier.HIGHER


def test_group_iii_above_12_not_eligible():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=7), _exam("C", 2.0, credits=3)],  # 1.3
        year_of_study=2,
        semester=2,
        standard_duration_years=2,
        credits_obtained_year=60,
    )
    res = calculate(req)
    iii = next(g for g in res.groups if g.group == Group.III)
    assert not iii.eligible

def test_floor_rule_10_percent():
    # included credits < 10% of relevant total -> base ineligible
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=1)],  # included 1.0
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,  # 1.0 < 6.0 (10%)
    )
    res = calculate(req)
    floor = next(c for c in res.base_checks if c.name == "floor_rule_10_percent")
    assert not floor.passed
    assert not res.base_eligible


def test_floor_rule_10_percent_passes():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=6)],  # exactly 10% of 60
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    floor = next(c for c in res.base_checks if c.name == "floor_rule_10_percent")
    assert floor.passed
    assert res.base_eligible


def test_credits_min_per_year():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=30)],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=59,  # < 60
    )
    res = calculate(req)
    cred = next(c for c in res.base_checks if c.name == "credits_min_per_year")
    assert not cred.passed
    assert not res.base_eligible


def test_credits_min_semester_ia():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=30)],
        year_of_study=1,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=29,  # < 30 for Ia/Ib
    )
    res = calculate(req)
    cred = next(c for c in res.base_checks if c.name == "credits_min_semester_ia_ib")
    assert not cred.passed
    assert not res.base_eligible


def test_credits_min_semester_ib():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=30)],
        year_of_study=1,
        semester=2,
        standard_duration_years=3,
        credits_obtained_year=29,
    )
    res = calculate(req)
    cred = next(c for c in res.base_checks if c.name == "credits_min_semester_ia_ib")
    assert not cred.passed
    assert not res.base_eligible


def test_min_gradeable_results():
    req = ScholarshipRequest(
        results=[_plain_credit("Z", credits=10)],  # no gradeable
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    g = next(c for c in res.base_checks if c.name == "min_gradeable_results")
    assert not g.passed
    assert not res.base_eligible


def test_standard_duration_exceeded():
    req = ScholarshipRequest(
        results=[_exam("A", 1.0, credits=30)],
        year_of_study=4,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    d = next(c for c in res.base_checks if c.name == "standard_duration_not_exceeded")
    assert not d.passed
    assert not res.base_eligible


def test_mixed_includes_failures_and_excludes_recognized_plain():
    req = ScholarshipRequest(
        results=[
            _exam("A", 1.0, credits=3),
            _exam("F", 4, credits=3),  # failure included
            _exam("B", 2.0, credits=3, recognized=True),  # excluded
            _plain_credit("P", credits=5),  # excluded from avg
        ],
        year_of_study=2,
        semester=1,
        standard_duration_years=3,
        credits_obtained_year=60,
    )
    res = calculate(req)
    assert res.weighted_average == (1*3 + 4*3) / 6  # 15/6=2.5
    assert res.gradeable_results_count == 2
    assert res.total_credits_included == 6.0
