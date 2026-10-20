"""Grade normalization for the Czech (CZ-UK) grading scale.

The calculator works internally on a single numeric scale where **4 is always
a failure**. Both representations found in SIS/ReCodEx input are accepted and
normalized to that scale:

=================  =======  ===========================================
Representation     Value    Meaning
=================  =======  ===========================================
CZ numeric ``1``   1.0      výborně
CZ numeric ``2``   2.0      velmi dobře
CZ numeric ``3``   3.0      dobře
CZ numeric ``4``   4.0      nedostatečně (**failure**)
Letter ``A``       1.0      výborně
Letter ``B``       1.5      velmi dobře
Letter ``C``       2.0      dobře
Letter ``D``       2.5      dostatečně
Letter ``E``       3.0      vyhovělo (pass, lowest passing grade)
Letter ``F``       4.0      nedostatečně (**failure**)
=================  =======  ===========================================

Failures (numeric ``4`` / letter ``F``) are **included** in the weighted
average over exams and classified zápočty — per design/03 §3.3.3.
"""

from __future__ import annotations

from typing import Final

__all__ = [
    "FAILING_GRADE_VALUE",
    "ALLOWED_GRADE_VALUES",
    "GRADE_MAP",
    "normalize_grade",
    "is_passing_grade",
]

#: The failing grade on the normalized numeric scale.
FAILING_GRADE_VALUE: Final[float] = 4.0

#: Complete letter → numeric mapping (documented table above).
GRADE_MAP: Final[dict[str, float]] = {
    "A": 1.0,
    "B": 1.5,
    "C": 2.0,
    "D": 2.5,
    "E": 3.0,
    "F": 4.0,
}

#: Every value the normalized scale may take (numeric side of the mapping).
ALLOWED_GRADE_VALUES: Final[frozenset[float]] = frozenset(
    {1.0, 1.5, 2.0, 2.5, 3.0, 4.0}
)


def normalize_grade(raw: object) -> float:
    """Normalize a grade representation to the internal numeric scale.

    Accepts ``int``/``float`` (1, 2, 3, 4 and the half-steps 1.5/2.5 coming
    from letter grades) and ``str`` (digits or letters, case-insensitive).

    Raises:
        ValueError: if the value is not a known grade on the CZ/UK scale.
    """
    if isinstance(raw, bool):
        raise ValueError(f"invalid grade value: {raw!r}")
    if isinstance(raw, (int, float)):
        value = float(raw)
        if value in ALLOWED_GRADE_VALUES:
            return value
        raise ValueError(
            f"invalid numeric grade {raw!r}: allowed values are "
            f"{sorted(ALLOWED_GRADE_VALUES)}"
        )
    if isinstance(raw, str):
        key = raw.strip().upper()
        if key in GRADE_MAP:
            return GRADE_MAP[key]
        try:
            value = float(key)
        except ValueError:
            raise ValueError(
                f"invalid grade {raw!r}: allowed letters are "
                f"{sorted(GRADE_MAP)} or digits 1-4"
            ) from None
        if value in ALLOWED_GRADE_VALUES:
            return value
        raise ValueError(
            f"invalid numeric grade {raw!r}: allowed values are "
            f"{sorted(ALLOWED_GRADE_VALUES)}"
        )
    raise ValueError(f"invalid grade value: {raw!r}")


def is_passing_grade(grade: float) -> bool:
    """Return ``True`` for a normalized grade that is not a failure (``< 4``)."""
    return grade < FAILING_GRADE_VALUE
