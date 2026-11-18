"""Skill-tree session suggestions and one-way tree→deck card minting (design/09 §8 v2).

Two deliberately small helpers live here:

* :func:`propose_session` turns a skill tree plus an FSRS review queue into a
  *proposal* of "review backlog vs. next gate-critical problem". Solving is
  never gated on reviews: solve suggestions come first and the returned policy
  says so explicitly.
* :func:`mint_concept_card` copies one solved concept problem into ``cards.db``
  as a fresh FSRS card. The flow is one-way — nothing is written back into the
  skill tree from the deck — and a ``skill-problem:<id>`` tag makes a second
  mint a no-op.

Both helpers are pure enough for unit tests: the API layer supplies the two
databases and the already-built review queue.
"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from .errors import NotFoundError, ValidationProblem
from .migrations.base import utcnow

__all__ = ["mint_concept_card", "propose_session"]

_CARD_SOURCE = "skill-tree"
_DEFAULT_DECK = "Skill tree — concepts"
_PROBLEM_TAG = "skill-problem:"
_SAFE_TAG = re.compile(r"^[A-Za-z0-9:_./-]+$")


# ---------------------------------------------------------------------------
# Session proposal (review backlog vs. next gate-critical problem)
# ---------------------------------------------------------------------------


def _descendant_counts(nodes: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Number of downstream nodes reachable through ``unlock`` edges."""
    memo: dict[str, int] = {}

    def walk(node_id: str, seen: frozenset[str]) -> int:
        if node_id in memo:
            return memo[node_id]
        node = nodes.get(node_id)
        if node is None:
            return 0
        total = 0
        for child in node["unlock"]:
            if child in seen or child not in nodes:
                continue
            total += 1 + walk(child, seen | {child})
        memo[node_id] = total
        return total

    for node_id in nodes:
        walk(node_id, frozenset({node_id}))
    return memo


def _review_entry(card: Any, index: int) -> dict[str, Any]:
    if isinstance(card, dict):
        card_id = card.get("card_id", card.get("id"))
        due = card.get("due")
        stability = card.get("stability")
    else:
        card_id = getattr(card, "card_id", getattr(card, "id", None))
        due = getattr(card, "due", None)
        stability = getattr(card, "stability", None)
    return {
        "position": index + 1,
        "card_id": card_id,
        "due": due,
        "stability": stability,
    }


def propose_session(
    tree: dict[str, Any],
    reviews: list[Any],
    *,
    max_solve: int = 3,
) -> dict[str, Any]:
    """Propose solve-first slots alongside (never after a gate on) reviews.

    "Gate-critical" is derived from the DAG: an available node that unlocks
    many descendants, especially one whose own gate is nearly met, is a better
    next problem than a leaf. Ties break on node id so the proposal is stable.
    """
    nodes = {node["id"]: node for node in tree.get("nodes", [])}
    descendants = _descendant_counts(nodes)
    reviews = list(reviews or [])
    review_entries = [_review_entry(card, index) for index, card in enumerate(reviews)]

    candidates: list[tuple[tuple[float, ...], dict[str, Any]]] = []
    for node in nodes.values():
        if node.get("status") != "available":
            continue
        unsolved = [problem for problem in node["problems"] if not problem.get("solved")]
        if not unsolved:
            continue
        progress = node.get("progress") or {}
        required = progress.get("required_solved") or len(node["problems"]) or 1
        ratio = min(1.0, (progress.get("solved") or 0) / max(1, int(required)))
        score = 3.0 * descendants.get(node["id"], 0) + 2.0 * len(node["unlock"]) + ratio
        candidates.append(((-score, node["id"]), {"node": node, "unsolved": unsolved}))
    candidates.sort(key=lambda pair: pair[0])

    solve_entries: list[dict[str, Any]] = []
    for _, candidate in candidates[: max(0, int(max_solve))]:
        node = candidate["node"]
        problem = sorted(
            candidate["unsolved"],
            key=lambda item: (-int(item.get("stars") or 0), str(item.get("id") or "")),
        )[0]
        solve_entries.append(
            {
                "kind": "solve",
                "node_id": node["id"],
                "node_name": node["name"],
                "branch": node["branch"],
                "problem_id": problem["id"],
                "statement": problem.get("statement") or "",
                "stars": int(problem.get("stars") or 0),
                "unlocks": list(node["unlock"]),
                "descendants": descendants.get(node["id"], 0),
                "gate_progress": {
                    "solved": (node.get("progress") or {}).get("solved"),
                    "required_solved": (node.get("progress") or {}).get("required_solved"),
                    "stars": (node.get("progress") or {}).get("stars"),
                    "required_stars": (node.get("progress") or {}).get("required_stars"),
                },
            }
        )

    proposal: list[dict[str, Any]] = []
    for index in range(max(len(solve_entries), len(review_entries))):
        # Solve first: a heavy review backlog can never push solving out of
        # the day's plan (design/09 §8 v2: "never forces reviews over solving").
        if index < len(solve_entries):
            proposal.append(solve_entries[index])
        if index < len(review_entries):
            entry = dict(review_entries[index])
            entry["kind"] = "review"
            proposal.append(entry)

    return {
        "generated_at": utcnow(),
        "reviews": {"backlog": len(review_entries), "queue": review_entries},
        "skills": {
            "available_nodes": sum(
                1
                for node in nodes.values()
                if node.get("status") == "available"
                and any(not problem.get("solved") for problem in node["problems"])
            ),
            "next": solve_entries,
        },
        "proposal": proposal,
        "policy": {
            "solve_first": True,
            "reviews_required_before_solving": False,
            "note": (
                "Solve suggestions are alternatives, not rewards for clearing "
                "reviews; review backlog is shown for planning only."
            ),
        },
    }


# ---------------------------------------------------------------------------
# One-way tree → deck minting
# ---------------------------------------------------------------------------


def _existing_card(cards_db: sqlite3.Connection, problem_id: str) -> dict[str, Any] | None:
    rows = cards_db.execute(
        "SELECT c.id, c.note_id, c.deck_id, c.ord, c.due, c.source, "
        "n.flds, n.sfld, n.tags, d.name AS deck_name "
        "FROM cards c JOIN notes n ON n.id = c.note_id "
        "LEFT JOIN decks d ON d.id = c.deck_id "
        "WHERE n.source = ?",
        (_CARD_SOURCE,),
    ).fetchall()
    wanted = f"{_PROBLEM_TAG}{problem_id}"
    for row in rows:
        if wanted in set(str(row["tags"] or "").split()):
            return dict(row)
    return None


def _resolve_deck_id(
    cards_db: sqlite3.Connection,
    deck_id: Any,
    deck_name: str,
) -> int:
    if deck_id is not None:
        if isinstance(deck_id, bool) or not isinstance(deck_id, int):
            raise ValidationProblem("deck_id must be an integer")
        row = cards_db.execute("SELECT id FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if row is None:
            raise NotFoundError("Deck not found")
        return deck_id

    name = str(deck_name or _DEFAULT_DECK).strip()
    if not name:
        raise ValidationProblem("deck_name must not be empty")
    row = cards_db.execute(
        "SELECT id FROM decks WHERE name = ? ORDER BY id LIMIT 1", (name,)
    ).fetchone()
    if row is not None:
        return int(row["id"])
    with cards_db:
        return int(
            cards_db.execute("INSERT INTO decks (name) VALUES (?)", (name,)).lastrowid
        )


def mint_concept_card(
    meta_db: sqlite3.Connection,
    cards_db: sqlite3.Connection,
    problem_id: str,
    *,
    deck_id: Any = None,
    deck_name: str = _DEFAULT_DECK,
    front: str | None = None,
    back: str | None = None,
    tags: str = "",
) -> tuple[dict[str, Any], bool]:
    """Copy one skill-tree concept problem into ``cards.db``; return (card, created)."""
    if not isinstance(problem_id, str) or not problem_id.strip():
        raise ValidationProblem("problem_id is required")
    problem_id = problem_id.strip()

    # Import lazily to keep this helper usable before the skill module imports.
    from . import skills  # noqa: PLC0415

    skills.ensure_synced(meta_db)
    problem_row = skills._problem_row(meta_db, problem_id)
    node = skills.get_node(meta_db, problem_row["node_id"])
    if node["kind"] != "concept":
        raise ValidationProblem(
            f"Problem {problem_id!r} belongs to a {node['kind']} node; "
            "only concept problems can be minted"
        )
    problem = next(
        (item for item in node["problems"] if item["id"] == problem_id), None
    )
    if problem is None:  # pragma: no cover - _problem_row and get_node agree
        raise NotFoundError(f"Problem {problem_id!r} not found")

    existing = _existing_card(cards_db, problem_id)
    if existing is not None:
        return existing, False

    resolved_deck_id = _resolve_deck_id(cards_db, deck_id, deck_name)
    front_text = str(front).strip() if front is not None else str(node["name"]).strip()
    back_text = (
        str(back).strip()
        if back is not None
        else (str(problem.get("statement") or "").strip() or f"Solve {problem_id}")
    )
    if not front_text:
        raise ValidationProblem("front must not be empty")

    extra = [token for token in str(tags or "").split() if token]
    for token in extra:
        if not _SAFE_TAG.match(token):
            raise ValidationProblem(f"Invalid tag {token!r}")
    tag_tokens = [
        "skill-tree",
        "concept",
        f"skill-node:{node['id']}",
        f"{_PROBLEM_TAG}{problem_id}",
        *extra,
    ]
    tag_text = " ".join(dict.fromkeys(tag_tokens))

    with cards_db:
        note_id = cards_db.execute(
            "INSERT INTO notes (model_id, flds, sfld, tags, source) "
            "VALUES (NULL, ?, ?, ?, ?)",
            (f"{front_text}\x1f{back_text}", front_text, tag_text, _CARD_SOURCE),
        ).lastrowid
        card_id = cards_db.execute(
            "INSERT INTO cards (note_id, deck_id, ord, due, source) "
            "VALUES (?, ?, 0, NULL, ?)",
            (note_id, resolved_deck_id, _CARD_SOURCE),
        ).lastrowid
        cards_db.execute(
            "INSERT INTO card_states "
            "(card_id, difficulty, stability, state, lapses, reps, last_review, migration_path) "
            "VALUES (?, 0.0, 0.0, 0, 0, 0, 0, 'new')",
            (card_id,),
        )

    deck_name_row = cards_db.execute(
        "SELECT name FROM decks WHERE id = ?", (resolved_deck_id,)
    ).fetchone()
    return (
        {
            "id": card_id,
            "note_id": note_id,
            "deck_id": resolved_deck_id,
            "ord": 0,
            "due": None,
            "source": _CARD_SOURCE,
            "flds": f"{front_text}\x1f{back_text}",
            "sfld": front_text,
            "tags": tag_text,
            "deck_name": deck_name_row["name"] if deck_name_row else "",
            "created_at": utcnow(),
        },
        True,
    )
