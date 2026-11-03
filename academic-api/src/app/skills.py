"""Math skill tree domain — YAML datasets, meta.db sync, progress, statuses.

Design: design/09 §4 (node schema), §5 (mastery rule), §8 (v1a/v1b).

The authoritative datasets live in ``design/skill-tree/*.yaml`` (validated by
``design/skill-tree/validate.py``). This module:

1. reads the branch files (everything except ``sources.yaml`` and
   ``progress.yaml``),
2. keeps a synced snapshot in ``meta.db`` (``skill_branches``,
   ``skill_nodes``, ``skill_edges``, ``skill_problems``) — a branch is
   rewritten only when its file hash changes,
3. owns the ledger (``skill_progress``, ``skill_checkpoints``) which has no
   foreign key to the definition tables, so resyncs never wipe history, and
4. computes the derived ``mastered`` / ``available`` / ``locked`` status with
   the same fixed-point rule as ``design/skill-tree/render.py``:

   * ``mastered`` — a skill's gate is met, or a checkpoint is recorded as
     passed;
   * ``available`` — every ``prereq`` node is mastered and the gate is not met;
   * ``locked`` — some prerequisite is not mastered.

If the datasets are missing the API answers 503 (the image ships them at
``/app/skill-tree``, the dev checkout resolves ``design/skill-tree``).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml
from flask import current_app, has_app_context

from .errors import ApiError, NotFoundError, ValidationProblem
from .migrations.base import utcnow

__all__ = [
    "CHECKPOINT_STATUSES",
    "build_tree",
    "ensure_synced",
    "get_node",
    "mark_problem_solved",
    "record_checkpoint",
    "resolve_tree_dir",
    "sync_tree",
    "unmark_problem_solved",
]

#: Branch files that are not node datasets.
_SKIP_FILES = frozenset(
    {
        "sources.yaml",
        "progress.yaml",
        "statements.yaml",
        "solutions.yaml",
        "authored-solutions.yaml",
    }
)
_NODE_KINDS = frozenset({"concept", "skill", "checkpoint"})
CHECKPOINT_STATUSES = frozenset({"not-attempted", "passed", "failed"})

#: Process-local caches: ``{(database, dataset_path): sha256}``. The DB rows
#: are rewritten only when the generated dataset file actually changed.
_STATEMENT_HASHES: dict[tuple[str, str], str] = {}
_SOLUTION_HASHES: dict[tuple[str, str], str] = {}


# ---------------------------------------------------------------------------
# Dataset resolution / loading
# ---------------------------------------------------------------------------


def _config_tree_dir() -> Path | None:
    """Explicit override from the Flask app config (tests / operators)."""
    if not has_app_context():
        return None
    config = current_app.config
    direct = config.get("SKILL_TREE_DIR")
    if direct:
        return Path(direct)
    app_config = config.get("ACADEMIC_API")
    attr = getattr(app_config, "skill_tree_dir", None)
    return Path(attr) if attr else None


def resolve_tree_dir() -> Path:
    """Directory holding the branch YAML files.

    Precedence: app-config override → ``ACADEMIC_API_SKILL_TREE_DIR`` →
    the dev checkout (``<repo>/design/skill-tree``) → the image copy
    (``/app/skill-tree``).
    """
    override = _config_tree_dir()
    if override is not None:
        return override
    env = os.environ.get("ACADEMIC_API_SKILL_TREE_DIR")
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[3] / "design" / "skill-tree"
    if repo.is_dir():
        return repo
    image = Path("/app/skill-tree")
    if image.is_dir():
        return image
    return repo


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ApiError(
            f"Skill tree data is unreadable ({path.name}): {exc}",
            code="unavailable",
            status_code=503,
        ) from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ApiError(
            f"Skill tree data is invalid ({path.name}): expected a mapping",
            code="invalid_skill_tree",
            status_code=500,
        )
    return data


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value]


def _normalise_node(node_id: str, raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ApiError(
            f"Skill tree node {node_id!r} is not a mapping",
            code="invalid_skill_tree",
            status_code=500,
        )
    kind = str(raw.get("kind") or "skill")
    if kind not in _NODE_KINDS:
        raise ApiError(
            f"Skill tree node {node_id!r} has unknown kind {kind!r}",
            code="invalid_skill_tree",
            status_code=500,
        )
    gate_raw = raw.get("gate")
    gate: dict[str, Any] = gate_raw if isinstance(gate_raw, dict) else {}
    problems: list[dict[str, Any]] = []
    for problem in raw.get("problems") or []:
        if isinstance(problem, dict) and problem.get("id"):
            solution = str(
                problem.get("solution") or problem.get("answer") or ""
            ).strip()
            problems.append(
                {
                    "id": str(problem["id"]),
                    "stars": int(problem.get("stars") or 0),
                    "statement": str(
                        problem.get("statement") or problem.get("text") or ""
                    ).strip(),
                    "solution": solution,
                    "solution_provenance": str(
                        problem.get("solution-provenance")
                        or problem.get("provenance")
                        or ("authored" if solution else "")
                    ).strip(),
                    "solution_source": str(
                        problem.get("solution-source")
                        or problem.get("source")
                        or ""
                    ).strip(),
                }
            )
    return {
        "id": node_id,
        "name": str(raw.get("name") or node_id),
        "tags": _as_str_list(raw.get("tags")),
        "kind": kind,
        "prereq": _as_str_list(raw.get("prereq")),
        "unlock": _as_str_list(raw.get("unlock")),
        "sources": raw.get("sources") if isinstance(raw.get("sources"), list) else [],
        "gate": {
            "min_solved": int(gate["min-solved"]) if gate.get("min-solved") is not None else None,
            "min_stars": int(gate["min-stars"]) if gate.get("min-stars") is not None else None,
            "checkpoint": str(gate["checkpoint"]) if gate.get("checkpoint") else None,
        },
        "problems": problems,
    }


def load_branch_files(tree_dir: Path) -> list[dict[str, Any]]:
    """Read every branch dataset (stable order by filename)."""
    if not tree_dir.is_dir():
        raise ApiError(
            f"Skill tree directory not found: {tree_dir}",
            code="unavailable",
            status_code=503,
        )
    branches: dict[str, dict[str, Any]] = {}
    for path in sorted(tree_dir.glob("*.yaml")):
        if path.name in _SKIP_FILES:
            continue
        data = _read_yaml(path)
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, dict) or not raw_nodes:
            continue
        branch = str(data.get("branch") or path.stem)
        nodes = {
            str(node_id): _normalise_node(str(node_id), raw)
            for node_id, raw in raw_nodes.items()
        }
        # Same branch split over two files would merge; last file wins otherwise.
        previous = branches.get(branch)
        if previous is not None:
            previous["nodes"].update(nodes)
            previous["hash"] = hashlib.sha256(
                (previous["hash"] + _file_hash(path)).encode()
            ).hexdigest()
        else:
            branches[branch] = {
                "branch": branch,
                "title": str(data.get("title") or branch),
                "description": str(data.get("description") or ""),
                "version": int(data.get("version") or 1),
                "nodes": nodes,
                "hash": _file_hash(path),
            }
    if not branches:
        raise ApiError(
            f"No skill tree branch files found in {tree_dir}",
            code="unavailable",
            status_code=503,
        )
    return list(branches.values())


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:  # pragma: no cover - unreadable file already failed
        raise ApiError(
            f"Skill tree data is unreadable ({path.name}): {exc}",
            code="unavailable",
            status_code=503,
        ) from exc


# ---------------------------------------------------------------------------
# Sync YAML -> meta.db
# ---------------------------------------------------------------------------


def _delete_branch(conn: sqlite3.Connection, branch: str) -> None:
    node_ids = [
        row["id"] for row in conn.execute("SELECT id FROM skill_nodes WHERE branch = ?", (branch,))
    ]
    if node_ids:
        placeholders = ",".join("?" for _ in node_ids)
        conn.execute(
            f"DELETE FROM skill_edges WHERE source IN ({placeholders}) "
            f"OR target IN ({placeholders})",
            (*node_ids, *node_ids),
        )
        conn.execute(
            f"DELETE FROM skill_problems WHERE node_id IN ({placeholders})", node_ids
        )
        conn.execute("DELETE FROM skill_nodes WHERE branch = ?", (branch,))
    conn.execute("DELETE FROM skill_branches WHERE branch = ?", (branch,))


def _replace_branch(conn: sqlite3.Connection, data: dict[str, Any], ordinal: int) -> None:
    branch = data["branch"]
    _delete_branch(conn, branch)
    conn.execute(
        "INSERT INTO skill_branches "
        "(branch, title, description, data_version, source_hash, ordinal, synced_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            branch,
            data["title"],
            data["description"],
            data["version"],
            data["hash"],
            ordinal,
            utcnow(),
        ),
    )
    for node_ordinal, node in enumerate(data["nodes"].values()):
        conn.execute(
            "INSERT INTO skill_nodes "
            "(id, branch, name, tags, kind, prereq, unlock, gate_min_solved, "
            " gate_min_stars, gate_checkpoint, sources, ordinal) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                node["id"],
                branch,
                node["name"],
                json.dumps(node["tags"], ensure_ascii=False),
                node["kind"],
                json.dumps(node["prereq"], ensure_ascii=False),
                json.dumps(node["unlock"], ensure_ascii=False),
                node["gate"]["min_solved"],
                node["gate"]["min_stars"],
                node["gate"]["checkpoint"],
                json.dumps(node["sources"], ensure_ascii=False),
                node_ordinal,
            ),
        )
        for problem_ordinal, problem in enumerate(node["problems"]):
            conn.execute(
                "INSERT INTO skill_problems "
                "(id, node_id, stars, ordinal, statement, solution, "
                " solution_provenance, solution_source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    problem["id"],
                    node["id"],
                    problem["stars"],
                    problem_ordinal,
                    problem["statement"],
                    problem["solution"],
                    problem["solution_provenance"],
                    problem["solution_source"],
                ),
            )


def _rebuild_edges(conn: sqlite3.Connection) -> None:
    """Re-derive ``skill_edges`` from the stored ``prereq`` lists."""
    node_ids = {row["id"] for row in conn.execute("SELECT id FROM skill_nodes")}
    conn.execute("DELETE FROM skill_edges")
    for row in conn.execute("SELECT id, prereq FROM skill_nodes"):
        for prereq in json.loads(row["prereq"]):
            if prereq in node_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO skill_edges (source, target) VALUES (?, ?)",
                    (prereq, row["id"]),
                )


def _seed_progress(conn: sqlite3.Connection, tree_dir: Path) -> None:
    """Import ``progress.yaml`` once, when the ledger is still empty."""
    has_progress = conn.execute("SELECT 1 FROM skill_progress LIMIT 1").fetchone()
    has_checkpoints = conn.execute("SELECT 1 FROM skill_checkpoints LIMIT 1").fetchone()
    if has_progress is not None or has_checkpoints is not None:
        return
    path = tree_dir / "progress.yaml"
    if not path.is_file():
        return
    data = _read_yaml(path)
    solved = data.get("solved")
    if isinstance(solved, dict):
        for problem_id, record in solved.items():
            if not isinstance(record, dict):
                continue
            conn.execute(
                "INSERT OR IGNORE INTO skill_progress "
                "(problem_id, solved_at, stars, evidence) VALUES (?, ?, ?, ?)",
                (
                    str(problem_id),
                    str(record.get("date") or utcnow()),
                    int(record.get("stars") or 0),
                    str(record.get("evidence") or ""),
                ),
            )
    checkpoints = data.get("checkpoints")
    if isinstance(checkpoints, dict):
        for node_id, record in checkpoints.items():
            if not isinstance(record, dict):
                continue
            conn.execute(
                "INSERT OR IGNORE INTO skill_checkpoints "
                "(node_id, status, score, max_score, attempted_at, note) "
                "VALUES (?, 'passed', ?, ?, ?, ?)",
                (
                    str(node_id),
                    record.get("score"),
                    record.get("max_score"),
                    str(record.get("date") or utcnow()),
                    str(record.get("note") or ""),
                ),
            )


def load_statements(tree_dir: Path) -> dict[str, str]:
    """Read the generated ``statements.yaml`` (``problem_id -> text``)."""
    path = tree_dir / "statements.yaml"
    if not path.is_file():
        return {}
    data = _read_yaml(path)
    raw = data.get("statements")
    if not isinstance(raw, dict):
        return {}
    statements: dict[str, str] = {}
    for problem_id, record in raw.items():
        if isinstance(record, str):
            text = record
        elif isinstance(record, dict):
            text = str(record.get("text") or "")
        else:
            continue
        text = text.strip()
        if text:
            statements[str(problem_id)] = text
    return statements


def load_solutions(tree_dir: Path) -> dict[str, dict[str, str]]:
    """Read the generated ``solutions.yaml`` with provenance metadata.

    Entries may be a bare string (treated as an official solution) or a mapping
    with ``text``/``solution``, ``provenance`` and ``source``.
    """
    path = tree_dir / "solutions.yaml"
    if not path.is_file():
        return {}
    data = _read_yaml(path)
    raw = data.get("solutions")
    if not isinstance(raw, dict):
        return {}
    solutions: dict[str, dict[str, str]] = {}
    for problem_id, record in raw.items():
        if isinstance(record, str):
            text = record
            provenance = "official"
            source = ""
        elif isinstance(record, dict):
            text = str(
                record.get("text")
                or record.get("solution")
                or record.get("answer")
                or ""
            )
            provenance = str(record.get("provenance") or "official")
            source = str(record.get("source") or "")
        else:
            continue
        text = text.strip()
        if text:
            solutions[str(problem_id)] = {
                "text": text,
                "provenance": provenance.strip(),
                "source": source.strip(),
            }
    return solutions


def _database_key(conn: sqlite3.Connection) -> str:
    """Identify the open database so the statement cache is per-snapshot.

    A fresh database (tests, restored backup) must receive the statements even
    when the generated file has not changed in this process.
    """
    try:
        row = conn.execute("PRAGMA database_list").fetchone()
    except sqlite3.Error:  # pragma: no cover - defensive
        return ""
    return str(row[2]) if row and row[2] else ":memory:"


def _sync_statements(
    conn: sqlite3.Connection,
    tree_dir: Path,
    branches: list[dict[str, Any]] | None = None,
    *,
    force: bool = False,
) -> None:
    """Apply statements to the snapshot; cheap when the file is unchanged.

    Generated statements take precedence over an inline ``statement``/``text``
    on the problem, which in turn is the fallback when an id is missing from
    the generated file. Problems with neither keep ``statement = ''`` and the
    UI shows the source reference instead.
    """
    path = tree_dir / "statements.yaml"
    key = (_database_key(conn), str(path.resolve()))
    if not path.is_file():
        # Keep whatever the branch sync wrote (inline statements). Dropping the
        # cache entry makes a re-added file re-apply on the next request.
        _STATEMENT_HASHES.pop(key, None)
        return
    digest = _file_hash(path)
    if not force and _STATEMENT_HASHES.get(key) == digest:
        return
    statements = load_statements(tree_dir)
    inline: dict[str, str] = {}
    for branch in branches if branches is not None else load_branch_files(tree_dir):
        for node in branch["nodes"].values():
            for problem in node["problems"]:
                if problem["statement"]:
                    inline[problem["id"]] = problem["statement"]
    effective = {**inline, **statements}
    with conn:
        conn.execute("UPDATE skill_problems SET statement = ''")
        for problem_id, text in effective.items():
            conn.execute(
                "UPDATE skill_problems SET statement = ? WHERE id = ?",
                (text, problem_id),
            )
    _STATEMENT_HASHES[key] = digest


def _sync_solutions(
    conn: sqlite3.Connection,
    tree_dir: Path,
    branches: list[dict[str, Any]] | None = None,
    *,
    force: bool = False,
) -> None:
    """Apply generated solutions to the snapshot; cheap when unchanged.

    Generated solutions take precedence over an inline ``solution``/``answer``
    on the problem, which is the fallback when an id is missing from the
    generated file. Problems with neither keep empty solution fields and the
    UI shows a "not published" note.
    """
    path = tree_dir / "solutions.yaml"
    key = (_database_key(conn), str(path.resolve()))
    if not path.is_file():
        _SOLUTION_HASHES.pop(key, None)
        return
    digest = _file_hash(path)
    if not force and _SOLUTION_HASHES.get(key) == digest:
        return
    solutions = load_solutions(tree_dir)
    inline: dict[str, dict[str, str]] = {}
    for branch in branches if branches is not None else load_branch_files(tree_dir):
        for node in branch["nodes"].values():
            for problem in node["problems"]:
                if problem["solution"]:
                    inline[problem["id"]] = {
                        "text": problem["solution"],
                        "provenance": problem["solution_provenance"],
                        "source": problem["solution_source"],
                    }
    effective = {**inline, **solutions}
    with conn:
        conn.execute(
            "UPDATE skill_problems SET solution = '', "
            "solution_provenance = '', solution_source = ''"
        )
        for problem_id, record in effective.items():
            conn.execute(
                "UPDATE skill_problems SET solution = ?, solution_provenance = ?, "
                "solution_source = ? WHERE id = ?",
                (
                    record["text"],
                    record["provenance"],
                    record["source"],
                    problem_id,
                ),
            )
    _SOLUTION_HASHES[key] = digest


def sync_tree(conn: sqlite3.Connection, tree_dir: Path | None = None) -> list[str]:
    """Sync branch datasets into ``meta.db``; return the branches rewritten.

    Idempotent and cheap when nothing changed (one hash per branch file).
    """
    directory = tree_dir or resolve_tree_dir()
    branches = load_branch_files(directory)
    # Foundations is the entry ring, so present it before the course branches
    # (files sort alphabetically otherwise: analysis, foundations, lingebra).
    branches.sort(key=lambda data: (0 if data["branch"] == "foundations" else 1, data["branch"]))
    existing = {
        row["branch"]: row["source_hash"]
        for row in conn.execute("SELECT branch, source_hash FROM skill_branches")
    }
    wanted = {branch["branch"] for branch in branches}
    changed: list[str] = []
    with conn:
        for stale in sorted(set(existing) - wanted):
            _delete_branch(conn, stale)
        for ordinal, data in enumerate(branches):
            if existing.get(data["branch"]) == data["hash"]:
                # Content is current; just keep display order in step.
                conn.execute(
                    "UPDATE skill_branches SET ordinal = ? WHERE branch = ?",
                    (ordinal, data["branch"]),
                )
                continue
            _replace_branch(conn, data, ordinal)
            changed.append(data["branch"])
        if changed or set(existing) != wanted:
            _rebuild_edges(conn)
        _seed_progress(conn, directory)
    _sync_statements(conn, directory, branches, force=bool(changed))
    _sync_solutions(conn, directory, branches, force=bool(changed))
    return changed


def ensure_synced(conn: sqlite3.Connection) -> None:
    """Sync the datasets before serving a request."""
    sync_tree(conn)


# ---------------------------------------------------------------------------
# Status computation
# ---------------------------------------------------------------------------


def _gate_met(
    node: dict[str, Any],
    solved: dict[str, dict[str, Any]],
    checkpoints: dict[str, dict[str, Any]],
) -> bool:
    if node["kind"] == "checkpoint":
        record = checkpoints.get(node["id"])
        return bool(record and record.get("status") == "passed")
    gate = node["gate"]
    done = [problem for problem in node["problems"] if problem["id"] in solved]
    if len(done) < int(gate["min_solved"] or 0):
        return False
    return sum(int(problem["stars"]) for problem in done) >= int(gate["min_stars"] or 0)


def compute_statuses(
    nodes: dict[str, dict[str, Any]],
    solved: dict[str, dict[str, Any]],
    checkpoints: dict[str, dict[str, Any]],
) -> dict[str, str]:
    """Fixed-point status assignment, identical to ``render.py``."""
    status: dict[str, str] = {}
    changed = True
    while changed:
        changed = False
        for node_id, node in nodes.items():
            if node_id in status:
                continue
            if _gate_met(node, solved, checkpoints):
                status[node_id] = "mastered"
                changed = True
            elif all(status.get(prereq) == "mastered" for prereq in node["prereq"]):
                status[node_id] = "available"
                changed = True
        for node_id, node in nodes.items():
            if status.get(node_id) == "available" and _gate_met(node, solved, checkpoints):
                status[node_id] = "mastered"
                changed = True
    for node_id in nodes:
        status.setdefault(node_id, "locked")
    return status


def _node_progress(
    node: dict[str, Any],
    solved: dict[str, dict[str, Any]],
    checkpoints: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if node["kind"] == "checkpoint":
        record = checkpoints.get(node["id"]) or {}
        return {
            "solved": 0,
            "stars": 0,
            "required_solved": None,
            "required_stars": None,
            "met": record.get("status") == "passed",
            "checkpoint_status": record.get("status") or "not-attempted",
            "score": record.get("score"),
            "max_score": record.get("max_score"),
            "attempted_at": record.get("attempted_at"),
            "note": record.get("note") or "",
        }
    done = [problem for problem in node["problems"] if problem["id"] in solved]
    gate = node["gate"]
    return {
        "solved": len(done),
        "stars": sum(int(problem["stars"]) for problem in done),
        "required_solved": gate["min_solved"],
        "required_stars": gate["min_stars"],
        "met": _gate_met(node, solved, checkpoints),
        "checkpoint_status": None,
        "score": None,
        "max_score": None,
        "attempted_at": None,
        "note": "",
    }


# ---------------------------------------------------------------------------
# Tree queries
# ---------------------------------------------------------------------------


def _load_ledger(
    conn: sqlite3.Connection,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    solved = {
        row["problem_id"]: {
            "solved_at": row["solved_at"],
            "stars": row["stars"],
            "evidence": row["evidence"],
        }
        for row in conn.execute(
            "SELECT problem_id, solved_at, stars, evidence FROM skill_progress"
        )
    }
    checkpoints = {
        row["node_id"]: {
            "status": row["status"],
            "score": row["score"],
            "max_score": row["max_score"],
            "attempted_at": row["attempted_at"],
            "note": row["note"],
        }
        for row in conn.execute(
            "SELECT node_id, status, score, max_score, attempted_at, note "
            "FROM skill_checkpoints"
        )
    }
    return solved, checkpoints


def build_tree(conn: sqlite3.Connection) -> dict[str, Any]:
    """Full tree with derived statuses and per-node gate progress."""
    ensure_synced(conn)
    solved, checkpoints = _load_ledger(conn)

    problems_by_node: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in conn.execute(
        "SELECT id, node_id, stars, statement, solution, solution_provenance, "
        "solution_source FROM skill_problems ORDER BY node_id, ordinal"
    ):
        problems_by_node[row["node_id"]].append(
            {
                "id": row["id"],
                "stars": row["stars"],
                "solved": row["id"] in solved,
                "solved_at": (solved.get(row["id"]) or {}).get("solved_at"),
                "statement": row["statement"] or "",
                "solution": row["solution"] or "",
                "solution_provenance": row["solution_provenance"] or "",
                "solution_source": row["solution_source"] or "",
            }
        )

    branch_rows = list(
        conn.execute(
            "SELECT branch, title, description, data_version, ordinal, synced_at "
            "FROM skill_branches ORDER BY ordinal, branch"
        )
    )
    nodes: dict[str, dict[str, Any]] = {}
    for row in conn.execute("SELECT * FROM skill_nodes ORDER BY branch, ordinal"):
        gate = {
            "min_solved": row["gate_min_solved"],
            "min_stars": row["gate_min_stars"],
            "checkpoint": row["gate_checkpoint"],
        }
        nodes[row["id"]] = {
            "id": row["id"],
            "branch": row["branch"],
            "name": row["name"],
            "tags": json.loads(row["tags"]),
            "kind": row["kind"],
            "prereq": json.loads(row["prereq"]),
            "unlock": json.loads(row["unlock"]),
            "gate": gate,
            "sources": json.loads(row["sources"]),
            "problems": problems_by_node.get(row["id"], []),
        }

    statuses = compute_statuses(nodes, solved, checkpoints)
    for node_id, node in nodes.items():
        node["status"] = statuses[node_id]
        node["progress"] = _node_progress(node, solved, checkpoints)

    edges = [
        {"source": row["source"], "target": row["target"]}
        for row in conn.execute("SELECT source, target FROM skill_edges ORDER BY source, target")
    ]

    branches: list[dict[str, Any]] = []
    for row in branch_rows:
        branch_id = row["branch"]
        branch_nodes = [node for node in nodes.values() if node["branch"] == branch_id]
        counts = Counter(node["status"] for node in branch_nodes)
        branches.append(
            {
                "id": branch_id,
                "title": row["title"],
                "description": row["description"],
                "data_version": row["data_version"],
                "synced_at": row["synced_at"],
                "node_count": len(branch_nodes),
                "counts": {
                    "mastered": counts.get("mastered", 0),
                    "available": counts.get("available", 0),
                    "locked": counts.get("locked", 0),
                },
            }
        )

    total = Counter(statuses.values())
    summary = {
        "nodes": len(nodes),
        "mastered": total.get("mastered", 0),
        "available": total.get("available", 0),
        "locked": total.get("locked", 0),
        "solved_problems": len(solved),
        "checkpoints_passed": sum(
            1 for record in checkpoints.values() if record.get("status") == "passed"
        ),
        "branches": len(branches),
        "edges": len(edges),
    }
    return {
        "branches": branches,
        "nodes": list(nodes.values()),
        "edges": edges,
        "summary": summary,
    }


def get_node(conn: sqlite3.Connection, node_id: str) -> dict[str, Any]:
    tree = build_tree(conn)
    for node in tree["nodes"]:
        if node["id"] == node_id:
            return node
    raise NotFoundError(f"Skill node {node_id!r} not found")


# ---------------------------------------------------------------------------
# Ledger mutations
# ---------------------------------------------------------------------------


def _problem_row(conn: sqlite3.Connection, problem_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT id, node_id, stars FROM skill_problems WHERE id = ?", (problem_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Problem {problem_id!r} not found")
    return row


def mark_problem_solved(
    conn: sqlite3.Connection,
    problem_id: str,
    *,
    evidence: str = "",
    solved_at: str | None = None,
) -> str:
    """Record a solved problem; return its node id."""
    ensure_synced(conn)
    row = _problem_row(conn, problem_id)
    with conn:
        conn.execute(
            "INSERT INTO skill_progress (problem_id, solved_at, stars, evidence) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(problem_id) DO UPDATE SET "
            "solved_at = excluded.solved_at, stars = excluded.stars, "
            "evidence = excluded.evidence",
            (problem_id, solved_at or utcnow(), row["stars"], evidence),
        )
    return row["node_id"]


def unmark_problem_solved(conn: sqlite3.Connection, problem_id: str) -> str:
    """Remove a solved mark; return its node id."""
    ensure_synced(conn)
    row = _problem_row(conn, problem_id)
    with conn:
        conn.execute("DELETE FROM skill_progress WHERE problem_id = ?", (problem_id,))
    return row["node_id"]


def record_checkpoint(
    conn: sqlite3.Connection,
    node_id: str,
    *,
    status: str,
    score: float | None = None,
    max_score: float | None = None,
    note: str = "",
) -> str:
    """Record (or clear) a checkpoint attempt; return the node id."""
    ensure_synced(conn)
    row = conn.execute(
        "SELECT id, kind FROM skill_nodes WHERE id = ?", (node_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Skill node {node_id!r} not found")
    if row["kind"] != "checkpoint":
        raise ValidationProblem(f"Skill node {node_id!r} is not a checkpoint")
    if status not in CHECKPOINT_STATUSES:
        raise ValidationProblem(
            f"status must be one of {sorted(CHECKPOINT_STATUSES)}"
        )
    if score is not None and (isinstance(score, bool) or not isinstance(score, (int, float))):
        raise ValidationProblem("score must be a number or null")
    if max_score is not None and (
        isinstance(max_score, bool) or not isinstance(max_score, (int, float))
    ):
        raise ValidationProblem("max_score must be a number or null")
    with conn:
        if status == "not-attempted":
            conn.execute("DELETE FROM skill_checkpoints WHERE node_id = ?", (node_id,))
        else:
            conn.execute(
                "INSERT INTO skill_checkpoints "
                "(node_id, status, score, max_score, attempted_at, note) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(node_id) DO UPDATE SET "
                "status = excluded.status, score = excluded.score, "
                "max_score = excluded.max_score, "
                "attempted_at = excluded.attempted_at, note = excluded.note",
                (node_id, status, score, max_score, utcnow(), note),
            )
    return node_id
