"""Offline tests for own-row self-scored imports (no network, no other rows)."""

from __future__ import annotations

import pytest

from mffkit.selfscore import (
    SelfScoreParseError,
    parse_la_checkpoint_table,
    parse_resitel_table,
    parse_selfscore_table,
    parse_stovicek_du_table,
)


_WIDE = """nickname,D1-2026:A1,D1-2026:A5,S1-2026:C1,midterm-1 (70),du2:2.1/10
mforgo,10,5,,36,8
other,1,1,1,10,1
"""

_LONG = """nick,set,item,points,max
mforgo,D1-2026,A1,10,10
mforgo,DÚ 2,2.1,8,10
other,D1-2026,A1,1,10
"""


def test_wide_table_credits_only_own_row_and_maps_all_three_sources() -> None:
    result = parse_selfscore_table(_WIDE, "mforgo")

    assert result.own_rows == ("mforgo,10,5,,36,8",)
    assert [row.problem_id for row in result.rows] == [
        "resitel@D1-2026:A1",
        "resitel@D1-2026:A5",
        None,
        "stovicek@du2:2.1",
    ]
    assert [row.node_id for row in result.rows] == [None, None, "la-x001", None]
    assert [row.source for row in result.rows] == [
        "resitel",
        "resitel",
        "la-x",
        "stovicek-du",
    ]
    assert [row.points for row in result.rows] == [10.0, 5.0, 36.0, 8.0]
    assert result.rows[2].max_points == 70.0
    assert result.rows[3].max_points == 10.0


def test_checksum_ignores_other_students_rows() -> None:
    changed = _WIDE.replace("other,1,1,1,10,1", "other,9,9,9,70,10")
    first = parse_selfscore_table(_WIDE, "mforgo")
    second = parse_selfscore_table(changed, "mforgo")

    assert first.checksum == second.checksum
    assert first.rows == second.rows


def test_identity_is_case_and_diacritic_insensitive() -> None:
    result = parse_selfscore_table("Nick\nMforgo\nother\n", "mförgo")
    assert result.checksum


def test_missing_identity_raises() -> None:
    with pytest.raises(SelfScoreParseError, match="not found"):
        parse_selfscore_table(_WIDE, "nobody")


def test_source_filters_narrow_the_credits() -> None:
    assert [row.problem_id for row in parse_resitel_table(_WIDE, "mforgo").rows] == [
        "resitel@D1-2026:A1",
        "resitel@D1-2026:A5",
    ]
    assert [row.problem_id for row in parse_stovicek_du_table(_WIDE, "mforgo").rows] == [
        "stovicek@du2:2.1"
    ]
    assert [row.node_id for row in parse_la_checkpoint_table(_WIDE, "mforgo").rows] == [
        "la-x001"
    ]


def test_long_table_maps_set_and_item_columns() -> None:
    result = parse_selfscore_table(_LONG, "mforgo")

    assert [row.problem_id for row in result.rows] == [
        "resitel@D1-2026:A1",
        "stovicek@du2:2.1",
    ]
    assert [row.max_points for row in result.rows] == [10.0, 10.0]
    assert result.checksum == parse_selfscore_table(
        _LONG.replace("other,D1-2026,A1,1,10", "other,D1-2026,A1,10,10"), "mforgo"
    ).checksum


def test_tsv_table_with_bare_labels_uses_default_set() -> None:
    text = "nick\tA1\tA5\nmforgo\t10\t7\nother\t1\t1\n"
    result = parse_resitel_table(text, "mforgo", default_set="D1-2026")

    assert [row.problem_id for row in result.rows] == [
        "resitel@D1-2026:A1",
        "resitel@D1-2026:A5",
    ]


def test_decimal_comma_and_unmapped_columns_warn() -> None:
    text = "nick;resitel@S2-2026:C3;unknown\nmforgo;10,5;x\n"
    result = parse_resitel_table(text, "mforgo")

    assert result.rows[0].points == 10.5
    assert result.rows[0].problem_id == "resitel@S2-2026:C3"
    assert result.warnings == ()
