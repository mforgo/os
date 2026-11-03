#!/usr/bin/env python3
"""Validate the math skill-tree datasets.

Checks (all must pass for CI):
  * every node has the required fields and a valid kind
  * problem ids are well-formed, unique per node, and reference a known source
  * stars are within the source's declared star scale
  * prereq/unlock edges point at existing nodes and mirror each other
  * the prereq graph is a DAG (no cycles)
  * gates are satisfiable: min-solved <= #problems, min-stars <= best achievable
  * checkpoint nodes carry a checkpoint gate instead of problem counts

Usage: python3 design/skill-tree/validate.py [--quiet]
Exit code 0 = valid, 1 = errors (printed), 2 = bad usage/environment.
"""

from __future__ import annotations

import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent
PROBLEM_RE = re.compile(r"^([a-z0-9][a-z0-9-]*)@([A-Za-z0-9-]+):([A-Za-z0-9*._-]+)$")
REQUIRED = ("name", "tags", "kind", "prereq", "sources", "problems", "gate", "unlock")
KINDS = ("concept", "skill", "checkpoint")


def load(path: pathlib.Path):
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def find_cycle(edges: dict[str, list[str]]) -> list[str] | None:
    """Return one cycle as a node list, or None. Iterative DFS with colors."""
    WHITE, GREY, BLACK = 0, 1, 2
    color = {n: WHITE for n in edges}
    stack: list[tuple[str, int]] = []

    for start in edges:
        if color[start] != WHITE:
            continue
        stack.append((start, 0))
        path: list[str] = []
        while stack:
            node, idx = stack[-1]
            if idx == 0:
                color[node] = GREY
                path.append(node)
            if idx < len(edges[node]):
                nxt = edges[node][idx]
                stack[-1] = (node, idx + 1)
                if color[nxt] == GREY:
                    return path[path.index(nxt):] + [nxt]
                if color[nxt] == WHITE:
                    stack.append((nxt, 0))
            else:
                color[node] = BLACK
                stack.pop()
                path.pop()
    return None


def main() -> int:
    quiet = "--quiet" in sys.argv[1:]
    errors: list[str] = []
    warnings: list[str] = []

    sources_cfg = load(ROOT / "sources.yaml")
    sources = sources_cfg.get("sources") or {}

    nodes: dict[str, dict] = {}
    node_file: dict[str, str] = {}
    for path in sorted(ROOT.glob("*.yaml")):
        if path.name == "sources.yaml":
            continue
        data = load(path) or {}
        if "nodes" not in data:
            continue
        for nid, node in (data["nodes"] or {}).items():
            if nid in nodes:
                errors.append(f"duplicate node id '{nid}' in {path.name} and {node_file[nid]}")
                continue
            nodes[nid] = node or {}
            node_file[nid] = path.name

    if not nodes:
        print("error: no nodes found", file=sys.stderr)
        return 2

    # 1. required fields / kinds / tags
    for nid, node in nodes.items():
        where = f"{node_file[nid]}:{nid}"
        for field in REQUIRED:
            if field not in node:
                errors.append(f"{where}: missing field '{field}'")
        if node.get("kind") not in KINDS:
            errors.append(f"{where}: kind must be one of {KINDS}, got {node.get('kind')!r}")
        if not node.get("tags"):
            warnings.append(f"{where}: empty tags")
        if not isinstance(node.get("prereq", []), list):
            errors.append(f"{where}: prereq must be a list")
        if not isinstance(node.get("unlock", []), list):
            errors.append(f"{where}: unlock must be a list")

    # 2. sources / problems / stars
    for nid, node in nodes.items():
        where = f"{node_file[nid]}:{nid}"
        sources_refs = node.get("sources") or []
        if not sources_refs:
            errors.append(f"{where}: needs at least one source")
        for src in sources_refs:
            ref = src.get("ref") if isinstance(src, dict) else None
            if ref not in sources:
                errors.append(f"{where}: unknown source ref {ref!r}")
        seen: set[str] = set()
        for prob in node.get("problems") or []:
            if not isinstance(prob, dict):
                errors.append(f"{where}: problem entries must be mappings")
                continue
            pid = str(prob.get("id", ""))
            m = PROBLEM_RE.match(pid)
            if not m:
                errors.append(f"{where}: malformed problem id {pid!r}")
                continue
            if pid in seen:
                errors.append(f"{where}: duplicate problem id {pid!r}")
            seen.add(pid)
            src_name = m.group(1)
            if src_name not in sources:
                errors.append(f"{where}: problem {pid!r} references unknown source {src_name!r}")
                continue
            scale = sources[src_name].get("star-scale") or [0]
            stars = prob.get("stars", 0)
            if not isinstance(stars, int) or stars not in scale:
                errors.append(f"{where}: problem {pid!r} has stars={stars!r}, allowed {scale}")

    # 3. edges mirror each other and exist
    for nid, node in nodes.items():
        where = f"{node_file[nid]}:{nid}"
        for parent in node.get("prereq") or []:
            if parent not in nodes:
                errors.append(f"{where}: prereq '{parent}' does not exist")
            elif nid not in (nodes[parent].get("unlock") or []):
                errors.append(f"{where}: prereq '{parent}' does not list '{nid}' in unlock")
        for child in node.get("unlock") or []:
            if child not in nodes:
                errors.append(f"{where}: unlock '{child}' does not exist")
            elif nid not in (nodes[child].get("prereq") or []):
                errors.append(f"{where}: unlock '{child}' does not list '{nid}' in prereq")

    # 4. acyclic
    edges = {nid: [p for p in (node.get("prereq") or []) if p in nodes] for nid, node in nodes.items()}
    cycle = find_cycle(edges)
    if cycle:
        errors.append("cycle in prereq graph: " + " -> ".join(cycle))

    # 5. gates
    for nid, node in nodes.items():
        where = f"{node_file[nid]}:{nid}"
        gate = node.get("gate") or {}
        if node.get("kind") == "checkpoint":
            if not any(k in gate for k in ("checkpoint", "min-percent", "min-score")):
                errors.append(f"{where}: checkpoint node needs a 'checkpoint' gate")
            if node.get("problems"):
                warnings.append(f"{where}: checkpoint nodes should not carry problems")
            continue
        problems = node.get("problems") or []
        if not problems:
            errors.append(f"{where}: non-checkpoint node needs problems")
            continue
        min_solved = gate.get("min-solved")
        min_stars = gate.get("min-stars", 0)
        if not isinstance(min_solved, int) or min_solved < 1:
            errors.append(f"{where}: gate.min-solved must be an integer >= 1")
            continue
        if min_solved > len(problems):
            errors.append(f"{where}: min-solved={min_solved} > {len(problems)} problems")
        if not isinstance(min_stars, int) or min_stars < 0:
            errors.append(f"{where}: gate.min-stars must be an integer >= 0")
            continue
        best = sum(sorted((p.get("stars", 0) for p in problems), reverse=True)[:min_solved])
        if min_stars > best:
            errors.append(f"{where}: min-stars={min_stars} unreachable (best {min_solved} sum to {best})")

    # 6. reachability summary
    roots = [n for n, node in nodes.items() if not node.get("prereq")]
    mastered_roots = len(roots)
    if not quiet:
        print(f"nodes: {len(nodes)}  edges: {sum(len(v) for v in edges.values())}  roots: {mastered_roots}")
        print(f"branches: {sorted({(load(ROOT / f).get('branch') or f) for f in [node_file[n] for n in nodes]})}")
        by_kind: dict[str, int] = {}
        for node in nodes.values():
            by_kind[node.get("kind")] = by_kind.get(node.get("kind"), 0) + 1
        print("kinds:", ", ".join(f"{k}={v}" for k, v in sorted(by_kind.items())))
        for w in warnings:
            print(f"warning: {w}")
        print("OK — graph is a valid DAG and all gates are satisfiable" if not errors else "")
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
