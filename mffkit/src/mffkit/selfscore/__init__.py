"""Own-data-only self-scored import adapters (design/09 §8 v3).

No network access and no other students' rows: the caller supplies pasted text,
the parser keeps only rows whose identity matches, and the API layer decides
what to credit. Stars are always taken from the skill-tree dataset.
"""

from __future__ import annotations

__all__ = [
    "SelfScoreParseError",
    "SelfScoreResult",
    "SelfScoreRow",
    "parse_la_checkpoint_table",
    "parse_resitel_table",
    "parse_selfscore_table",
    "parse_stovicek_du_table",
]

from .models import SelfScoreResult, SelfScoreRow
from .parser import (
    SelfScoreParseError,
    parse_la_checkpoint_table,
    parse_resitel_table,
    parse_selfscore_table,
    parse_stovicek_du_table,
)
