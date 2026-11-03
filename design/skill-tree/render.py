#!/usr/bin/env python3
"""Render the math skill tree as Mermaid maps plus a progress table.

Inputs:
  * nodes from every *.yaml besides sources.yaml (fields per design/09 §4)
  * progress.yaml (solved problems + checkpoints)

Outputs (written to ./render/):
  * tree.md        — full map, mermaid flowchart + per-node status table
  * <branch>.md    — one map per branch file
  * summary.txt    — one-screen status (used by shell one-liners)

Status model:
  mastered   gate is met (skill) or the checkpoint is recorded
  available  all prereqs mastered, gate not yet met
  locked     some prereq is not mastered

Usage: python3 design/skill-tree/render.py
"""

from __future__ import annotations

import pathlib
from collections import defaultdict

import yaml

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT / "render"


def load(path: pathlib.Path):
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def main() -> int:
    sources = (load(ROOT / "sources.yaml").get("sources")) or {}
    progress = load(ROOT / "progress.yaml")
    solved: dict[str, dict] = progress.get("solved") or {}
    checkpoints: dict[str, dict] = progress.get("checkpoints") or {}

    branches: dict[str, dict[str, dict]] = {}
    meta: dict[str, str] = {}
    for path in sorted(ROOT.glob("*.yaml")):
        if path.name in ("sources.yaml", "progress.yaml"):
            continue
        data = load(path)
        if "nodes" not in data:
            continue
        branch = data.get("branch") or path.stem
        branches.setdefault(branch, {}).update(data["nodes"] or {})
        meta[branch] = data.get("title") or branch

    nodes: dict[str, dict] = {}
    for branch_nodes in branches.values():
        nodes.update(branch_nodes)

    def gate_met(nid: str, node: dict) -> bool:
        if node.get("kind") == "checkpoint":
            return nid in checkpoints
        gate = node.get("gate") or {}
        probs = node.get("problems") or []
        done = [p for p in probs if str(p.get("id")) in solved]
        if len(done) < int(gate.get("min-solved", 1)):
            return False
        return sum(int(p.get("stars", 0)) for p in done) >= int(gate.get("min-stars", 0))

    status: dict[str, str] = {}
    changed = True
    while changed:  # fixed point: mastered propagates availability
        changed = False
        for nid, node in nodes.items():
            if nid in status:
                continue
            if gate_met(nid, node):
                status[nid] = "mastered"
                changed = True
            elif all(status.get(p) == "mastered" for p in node.get("prereq") or []):
                status[nid] = "available"
                changed = True
        # second pass promotes newly-available nodes after mastering above
        for nid, node in nodes.items():
            if status.get(nid) == "available" and gate_met(nid, node):
                status[nid] = "mastered"
                changed = True
    for nid in nodes:
        status.setdefault(nid, "locked")

    def counts() -> dict[str, int]:
        c: dict[str, int] = defaultdict(int)
        for s in status.values():
            c[s] += 1
        return dict(c)

    def render(branch: str | None) -> str:
        pairs = (
            list(branches.get(branch, {}).items()) if branch else list(nodes.items())
        )
        ids = [nid for nid, _ in pairs]
        idx = {nid: f"N{i}" for i, nid in enumerate(ids)}
        title = meta.get(branch, "Math skill tree") if branch else "Math skill tree — all branches"
        lines = [f"# {title}", "", "```mermaid", "flowchart TD"]
        lines.append("  classDef mastered fill:#2e7d32,color:#fff,stroke:#1b5e20")
        lines.append("  classDef available fill:#f9a825,color:#000,stroke:#f57f17")
        lines.append("  classDef locked fill:#9e9e9e,color:#fff,stroke:#616161")
        for nid, node in pairs:
            label = f"{nid}<br/>{node.get('name','')}".replace('"', "'")
            lines.append(f'  {idx[nid]}["{label}"]:::{status[nid]}')
        for nid, node in pairs:
            for p in node.get("prereq") or []:
                if p in idx:
                    lines.append(f"  {idx[p]} --> {idx[nid]}")
        lines += ["```", "", "## Progress", "", "| node | name | status | gate |", "|---|---|---|---|"]
        for nid, node in pairs:
            gate = node.get("gate") or {}
            if node.get("kind") == "checkpoint":
                g = gate.get("checkpoint", "checkpoint")
            else:
                probs = node.get("problems") or []
                done = [p for p in probs if str(p.get("id")) in solved]
                stars = sum(int(p.get("stars", 0)) for p in done)
                g = f"{len(done)}/{len(probs)} solved, {stars}★ (need {gate.get('min-solved')}/{gate.get('min-stars', 0)}★)"
            lines.append(f"| `{nid}` | {node.get('name','')} | {status[nid]} | {g} |")
        return "\n".join(lines) + "\n"

    OUT.mkdir(exist_ok=True)
    (OUT / "tree.md").write_text(render(None), encoding="utf-8")
    for branch in branches:
        (OUT / f"{branch}.md").write_text(render(branch), encoding="utf-8")

    c = counts()
    summary = [
        f"nodes={len(nodes)} mastered={c.get('mastered', 0)} available={c.get('available', 0)} locked={c.get('locked', 0)}",
        f"solved problems={len(solved)}  checkpoints={len(checkpoints)}  branches={len(branches)}",
        f"wrote {OUT / 'tree.md'} (+ per-branch maps)",
    ]
    (OUT / "summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
