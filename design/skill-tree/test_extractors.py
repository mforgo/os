"""Focused tests for the skill-tree dataset builders.

Run from the repo root::

    python3 -m pytest design/skill-tree/test_extractors.py -q

All tests are offline: the PDF/HTML fetches are replaced by small fixtures, so
they pin the parsing rules (labels, solution markers) rather than the network.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_solutions  # noqa: E402
import build_statements  # noqa: E402

WEEK_HTML = """
<table>
  <tr><th>Týden od</th><th>Téma</th><th>Materiál</th><th>Úkoly</th></tr>
  <tr>
    <td>5. 10.</td><td>Soustavy</td>
    <td>
      <a href="https://drive.google.com/file/d/AAA/view?usp=sharing">zadání</a>
      <a href="https://drive.google.com/file/d/BBB/view?usp=sharing">řešení</a>
    </td>
    <td><a href="https://drive.google.com/file/d/CCC/view?usp=sharing">1.&nbsp;DÚ</a></td>
  </tr>
</table>
"""

DU_TEXT = """Domácí úkol č. 2 k přednášce NMAG111/113
Upozornění: odpovědi je potřeba dokázat.
(2.1) Najděte všechna řešení soustavy v závislosti na a, b ∈C.
(2.2) Uvažujme přímku p v R3 zadanou parametricky jako p = {(1, 2, 4) + t(1, 0, 1)}.
Poznámka: Zkuste odhadnout, o jaká zobrazení se jedná.
"""

SOLUTION_TEXT = """Cvičení k přednášce NMAG111 Řešení
Úloha 2.1. První úloha.
Řešení. První odpowěď.
Úloha 2.2. Druhá úloha.
Řešení: Druhá odpowěď.
Úloha 2.3. Třetí úloha bez publikovaného řešení.
Úloha 2.4. Čtvrtá úloha.
Řešení. Čtvrtá odpowěď.
1
"""


def test_stovicek_week_links_parses_du_and_solution(monkeypatch):
    monkeypatch.setattr(build_statements, "_stovicek_material", lambda: WEEK_HTML)
    links = build_statements.stovicek_week_links()
    assert list(links) == [1]
    labels = [label for label, _ in links[1]]
    assert labels == ["zadání", "řešení", "1.\xa0DÚ"]
    assert build_statements._drive_id(links[1][2][1]) == "CCC"


def test_extract_stovicek_du_uses_printed_task_labels(monkeypatch):
    monkeypatch.setattr(
        build_statements,
        "stovicek_week_links",
        lambda: {2: [("2.\xa0DÚ", "https://drive.google.com/file/d/CCC/view")]},
    )
    monkeypatch.setattr(build_statements, "download", lambda url, name: Path("unused.pdf"))
    monkeypatch.setattr(build_statements, "pdf_text", lambda path: DU_TEXT)

    out = build_statements.extract_stovicek_du()
    # The tree cites the printed labels (du2:2.1 / du2:2.2), not du2:1.1.
    assert sorted(out) == ["stovicek@du2:2.1", "stovicek@du2:2.2"]
    assert "Najděte všechna řešení" in out["stovicek@du2:2.1"]
    assert "Poznámka" not in out["stovicek@du2:2.2"]


def test_full_solutions_accept_both_markers_and_skip_unpublished(monkeypatch):
    monkeypatch.setattr(
        build_solutions,
        "_stovicek_solution_texts",
        lambda: {2: (SOLUTION_TEXT, "https://example.test/reseni.pdf")},
    )
    cited = {f"stovicek@w02:2.{n}" for n in range(1, 5)}
    out = build_solutions.extract_stovicek_full_solutions(cited)

    assert sorted(out) == ["stovicek@w02:2.1", "stovicek@w02:2.2", "stovicek@w02:2.4"]
    assert all(rec["provenance"] == "official" for rec in out.values())
    assert out["stovicek@w02:2.2"]["text"].startswith("Druhá odpowěď")
    assert "První úloha" not in out["stovicek@w02:2.1"]["text"]


def test_graph_nodes_use_published_cviceni07():
    import yaml

    data = yaml.safe_load((Path(__file__).resolve().parent / "discrete.yaml").read_text())
    nodes = data["nodes"]
    graph = {n for n in nodes if n.startswith("dm-g")}
    assert graph == {"dm-g100", "dm-g200"}

    ids = [p["id"] for n in graph for p in nodes[n]["problems"]]
    assert sorted(ids) == sorted(
        f"fiala-dm1@07:{i}" for i in range(1, 10)
    ), "graph nodes should cover all nine published graph problems"
