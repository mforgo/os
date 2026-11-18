"""Models for self-scored competition / homework imports."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["SelfScoreResult", "SelfScoreRow"]


@dataclass(frozen=True, slots=True)
class SelfScoreRow:
    """One credited item from the authenticated student's own row.

    ``problem_id`` targets ``skill_problems`` and ``node_id`` targets a
    checkpoint ``skill_nodes`` row. Exactly one of the two is set. No field
    ever carries another student's data.
    """

    source: str
    points: float
    max_points: float | None = None
    problem_id: str | None = None
    node_id: str | None = None
    evidence: str = ""


@dataclass(frozen=True, slots=True)
class SelfScoreResult:
    """Parsed rows plus provenance for the matched identity only."""

    identity: str
    source: str
    rows: tuple[SelfScoreRow, ...]
    checksum: str
    warnings: tuple[str, ...] = ()
    own_rows: tuple[str, ...] = ()
