"""Self-scored Řešitel / Sovička / LA-checkpoint import (design/09 §8 v3).

The mffkit parser only ever sees text the user supplied and keeps only that
user's rows. This module maps those rows onto the existing skill-tree ledger:
problem rows become ``skill_progress`` rows and score rows become checkpoint
attempts. Manual entry (``POST /skills/progress`` and ``/skills/checkpoints``)
stays first-class — nothing here is required for the tree to work.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from . import skills
from .errors import UnavailableError, ValidationProblem

__all__ = ["import_selfscore"]

_RE_PERCENT = re.compile(r"≥\s*(\d+(?:[.,]\d+)?)\s*%")
_RE_RATIO = re.compile(r"(\d+(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)")


def _checkpoint_threshold(gate_text: str | None) -> tuple[float, float | None, str]:
    """Return (pass ratio, denominator hint, description) from gate text."""
    text = str(gate_text or "")
    percent = _RE_PERCENT.search(text)
    if percent:
        return float(percent.group(1).replace(",", ".")) / 100.0, None, "percent"
    ratio = _RE_RATIO.search(text)
    if ratio:
        numerator = float(ratio.group(1).replace(",", "."))
        denominator = float(ratio.group(2).replace(",", "."))
        if denominator > 0:
            return numerator / denominator, denominator, "score"
    return 0.5, None, "default"


def _min_points(row: Any, override: float | None) -> float:
    if override is not None:
        return override
    # Řešitel's 5-pt items are worth 0★ but still count as a solved problem;
    # DÚ rows are normally graded out of 10 with any positive score counting.
    return 5.0 if row.source == "resitel" else 1.0


def import_selfscore(
    meta_db: sqlite3.Connection,
    *,
    text: str,
    identity: str,
    source: str = "auto",
    dry_run: bool = False,
    min_points: float | None = None,
    default_year: int = 2026,
    default_set: str | None = None,
    default_du: int | None = None,
) -> dict[str, Any]:
    """Parse the caller's own rows and (unless dry-run) credit the skill ledger."""
    try:
        from mffkit.selfscore import (  # noqa: PLC0415
            SelfScoreParseError,
            parse_selfscore_table,
        )
    except ImportError as exc:  # pragma: no cover - mffkit is a runtime dep
        raise UnavailableError(f"mffkit.selfscore unavailable: {exc}") from exc

    try:
        parsed = parse_selfscore_table(
            text,
            identity,
            source=source,
            default_year=default_year,
            default_set=default_set,
            default_du=default_du,
        )
    except (SelfScoreParseError, ValueError) as exc:
        raise ValidationProblem(str(exc)) from exc

    tree = skills.build_tree(meta_db)
    nodes = {node["id"]: node for node in tree["nodes"]}
    known_problems = {
        problem["id"] for node in tree["nodes"] for problem in node["problems"]
    }

    credited: list[dict[str, Any]] = []
    checkpoints: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for row in parsed.rows:
        if row.problem_id is not None:
            if row.problem_id not in known_problems:
                skipped.append(
                    {"reason": "unknown_problem", "problem_id": row.problem_id}
                )
                continue
            threshold = _min_points(row, min_points)
            if row.points < threshold:
                skipped.append(
                    {
                        "reason": "below_threshold",
                        "problem_id": row.problem_id,
                        "points": row.points,
                        "min_points": threshold,
                    }
                )
                continue
            node_id = next(
                node["id"]
                for node in tree["nodes"]
                if any(p["id"] == row.problem_id for p in node["problems"])
            )
            evidence = (
                f"self-score import: identity={parsed.identity} "
                f"checksum={parsed.checksum[:12]} {row.evidence}"
            )
            if not dry_run:
                skills.mark_problem_solved(
                    meta_db, row.problem_id, evidence=evidence
                )
            credited.append(
                {
                    "problem_id": row.problem_id,
                    "node_id": node_id,
                    "points": row.points,
                    "stars": next(
                        p["stars"]
                        for p in nodes[node_id]["problems"]
                        if p["id"] == row.problem_id
                    ),
                    "evidence": evidence,
                }
            )
            continue

        node_id = row.node_id or ""
        node = nodes.get(node_id)
        if node is None or node["kind"] != "checkpoint":
            skipped.append({"reason": "unknown_checkpoint", "node_id": node_id})
            continue
        ratio, denominator, rule = _checkpoint_threshold(
            (node.get("gate") or {}).get("checkpoint")
        )
        max_score = row.max_points or denominator or 100.0
        passed = max_score > 0 and (row.points / max_score) >= ratio
        note = (
            f"self-score import: identity={parsed.identity} "
            f"checksum={parsed.checksum[:12]} {row.evidence}; "
            f"threshold={ratio:.0%} ({rule})"
        )
        if not dry_run:
            skills.record_checkpoint(
                meta_db,
                node_id,
                status="passed" if passed else "failed",
                score=row.points,
                max_score=max_score,
                note=note,
            )
        checkpoints.append(
            {
                "node_id": node_id,
                "status": "passed" if passed else "failed",
                "score": row.points,
                "max_score": max_score,
                "threshold": ratio,
                "note": note,
            }
        )

    summary = tree["summary"] if dry_run else skills.build_tree(meta_db)["summary"]
    return {
        "identity": parsed.identity,
        "source": source,
        "checksum": parsed.checksum,
        "dry_run": bool(dry_run),
        "applied": not dry_run,
        "parsed": len(parsed.rows),
        "credited": credited,
        "checkpoints": checkpoints,
        "skipped": skipped,
        "warnings": list(parsed.warnings),
        "summary": summary,
    }
