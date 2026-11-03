"""Immutable result model for read-only course point sources."""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["PointsResult"]


@dataclass(frozen=True, slots=True)
class PointsResult:
    """Aggregate points fetched from a public course source.

    Only aggregate values and the checksum of the matched row/text are
    exposed.  Source rows belonging to other students are never retained
    in ``detail``.
    """

    points: float
    max_points: float | None
    detail: dict[str, object]
    checksum: str
    source: str
