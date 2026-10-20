"""Shared enumerations for the scholarship calculator.

All values are ``str``-based so they serialize cleanly and compare with plain
strings in tests and API payloads.
"""

from __future__ import annotations

from enum import Enum

__all__ = ["Group", "Tier", "Program", "ControlType"]


class Group(str, Enum):
    """Scholarship groups per Opatření děkana č. 17/2026 (design/03 §3.3.3).

    Parenthetical labels in the design table are *years of study*:

    * ``IA``  — Ia: 1st year Bc (qualifying period: 1st semester)
    * ``IB``  — Ib: 2nd year Bc (qualifying period: 2nd semester of year 1)
    * ``II``  — II: 3rd year Bc / 1st year NMgr (qualifying period: previous year)
    * ``III`` — III: 2nd year NMgr (qualifying period: previous year)
    """

    IA = "Ia"
    IB = "Ib"
    II = "II"
    III = "III"


class Tier(str, Enum):
    """Two-tier scholarship amount: ``HIGHER`` (strict average) or ``LOWER``."""

    HIGHER = "higher"
    LOWER = "lower"


class Program(str, Enum):
    """Study programme level."""

    BC = "bc"
    MGR = "mgr"


class ControlType(str, Enum):
    """Course assessment (control) type.

    Only ``EXAM`` and ``CLASSIFIED_CREDIT`` participate in the weighted
    average; plain (unclassified) ``CREDIT`` courses are excluded from the
    average but still earn credits.
    """

    EXAM = "exam"
    CLASSIFIED_CREDIT = "classified_credit"
    CREDIT = "credit"
