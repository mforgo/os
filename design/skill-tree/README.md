# Math Skill Tree — datasets & tooling

Problem-based, solve-to-unlock progression for mathematics. Design rationale:
[../09-math-skill-tree.md](../09-math-skill-tree.md). This folder is the **dataset layer**
(v0): plain YAML data + scripts, usable with no running Academic OS.
The same datasets power the **Skills page** and `/api/v1/skills*` API in v1 (see
[In the app](#in-the-app-v1)).

## Quick start

```bash
cd design/skill-tree
python3 validate.py        # DAG/schema/gate check — must stay green
python3 render.py          # writes render/tree.md + per-branch maps
python3 build_statements.py  # refresh statements.yaml from the public PDFs
python3 build_solutions.py   # refresh solutions.yaml (published answers + authored Fiala)
python3 -m pytest test_extractors.py -q   # offline parsing tests (from repo root: -m pytest design/skill-tree/test_extractors.py)
```

Open `render/tree.md` (or the per-branch maps `render/foundations.md`, `render/analysis.md`,
`render/lingebra.md`, `render/discrete.md`, `render/competition.md`) in an editor with Mermaid
preview — green = mastered, amber = available (prereqs done, gate not yet met), grey = locked.

To record progress, edit `progress.yaml`:

```yaml
solved:
  hencl@09:1: { date: 2026-10-30, stars: 0, evidence: "" }
checkpoints:
  ma-m035: { date: 2026-11-05, score: 0.62, note: "1. zápočtová písemka" }
```

## Files

| File | Purpose |
|---|---|
| `sources.yaml` | Source registry (Hencl, Stovíček, Fiala, Řešitel + optional depth sources) with star scales |
| `statements.yaml` | **Generated** problem text (`problem_id → statement`); refreshed by `build_statements.py`, not edited by hand |
| `solutions.yaml` | **Generated** published answers/solutions (`problem_id → {text, provenance, source}`) plus the authored Fiala fallback; refreshed by `build_solutions.py`, not edited by hand |
| `authored-solutions.yaml` | Hand-written Czech solutions for Fiala NMIN105 (no public key exists); merged into `solutions.yaml` with `provenance: authored` |
| `foundations.yaml` | Tier 0 school foundations (Hencl sessions 01–04) |
| `analysis.yaml` | Tier 1 Analysis 1, mirroring Hencl cvičení 05–26 |
| `lingebra.yaml` | Tier 1 Linear algebra 1, mirroring Stovíček's sheets w01–w13 + DÚ 1–5 + midterms/exam |
| `discrete.yaml` | Tier 1 Discrete mathematics (NMIN105), Fiala cvičení 01–07 + DÚ 1–4 |
| `competition.yaml` | Tier 2 Řešitelský seminář, 2026/27 series/homework → five subject gates + `comp-90` |
| `progress.yaml` | Your ledger: solved problems + checkpoints |
| `validate.py` | Schema + DAG + gate satisfiability checks |
| `render.py` | Mermaid map + progress tables into `render/` |
| `build_statements.py` | Downloads/caches the public PDFs and regenerates `statements.yaml` (`pymupdf` + `beautifulsoup4`) |
| `build_solutions.py` | Downloads/caches the public PDFs, extracts published answers/solutions, merges `authored-solutions.yaml`, and regenerates `solutions.yaml` |
| `render/` | Generated output (commit it; it is the reading surface) |

## Node format

```yaml
ma-m020:
  name: "Rekurentně zadané posloupnosti"   # what you can do after mastering it
  tags: [analyza, posloupnosti, rekurence] # filters; align with deck tags
  kind: skill                              # concept | skill | checkpoint
  prereq: [ma-m015]                        # incoming DAG edges
  sources:
    - { ref: hencl, lecture: 9, items: ["1", "2", "3", "8", "9"] }
  problems:                                # gate currency, source-qualified
    - { id: "hencl@09:1", stars: 0 }
    - { id: "hencl@09:8", stars: 1 }
  gate: { min-solved: 4, min-stars: 2 }    # default gate shape
  unlock: [ma-m025, ma-m035]               # outgoing edges, must mirror children
  evidence: []                             # links into ~/Vault/AcademicOS/
```

Rules enforced by `validate.py`:

- `prereq` and `unlock` are the same edge set, seen from both ends; the graph is a DAG.
- Problem ids are `<source>@<session>:<item>` and reference `sources.yaml`.
- `stars` must be inside the source's declared `star-scale`.
- `min-solved ≤ #problems`, and `min-stars` must be reachable by the best `min-solved` problems.
- `kind: checkpoint` nodes use a `checkpoint:` gate (exam simulation / in-class paper)
  and carry no problems.

## In the app (v1)

The API snapshots these files into `meta.db` (keyed by per-branch file SHA-256, so a branch is
rewritten only when its YAML changes) and the SPA renders them on the **Skills** page behind the
existing login:

- `GET /api/v1/skills` — the whole DAG with derived `mastered` / `available` / `locked` status.
  Each problem carries its imported `statement` and `solution` text plus
  `solution_provenance`/`solution_source` (all empty when unavailable).
- `GET /api/v1/skills/<node_id>` — one node.
- `POST /api/v1/skills/progress` — mark a cited problem solved (stars always come from YAML).
- `DELETE /api/v1/skills/progress/<problem_id>` — remove the mark.
- `POST /api/v1/skills/checkpoints/<node_id>` — record a checkpoint attempt.

Definition tables and the progress ledger both live in `meta.db` (not a fifth database); the ledger
has no foreign key to the definitions, so resyncs never erase history. `progress.yaml` is imported
**once** into an empty ledger and is then superseded by the DB — keep editing it only if you are
working offline with `render.py`. Dataset directory precedence:
app-config `SKILL_TREE_DIR` → `ACADEMIC_API_SKILL_TREE_DIR` → this checkout →
`/app/skill-tree` (the image copy).

## Problem statements

The branch YAMLs cite problems by id but do not store their text. `build_statements.py` downloads
(and caches under `/tmp/opencode/skill-statements-cache`) the public Hencl, Fiala, Řešitel and
Stovíček PDFs, repairs the legacy Czech glyph encoding, and writes `statements.yaml`. The API
snapshots that file into `skill_problems.statement` (migration v3); the solving modal shows the
text, or the source reference when no text could be extracted. Generated text wins over an inline
`statement:`/`text:` on a problem, which in turn is the fallback for ids missing from the file.

Current coverage is **439 of 440 cited ids**. Stovíček DÚ 1–5 were recovered from the `N. DÚ`
PDFs linked in the course table (items keep their printed labels, e.g. `stovicek@du2:2.1`);
Fiala cvičení 07 supplies the nine graph-theory statements. The only gap is `hencl@17:8` — that
PDF prints items 1–7 for session 17 — so it keeps `statement = ''` rather than showing invented
text.

Extraction is best-effort: formulas come out as linearized PDF text (e.g. `lim n→∞`), not LaTeX.
Re-run the script after a source PDF changes, then restart the API (or hit any `/api/v1/skills`
route); the file hash makes the sync cheap.

## Problem solutions

`solutions.yaml` has the same shape as `statements.yaml`, but each entry also records where it
came from. `build_solutions.py` extracts what the sources actually publish:

| Provenance | Meaning | Coverage |
|---|---|---|
| `official` | Full official worked solution | Stovíček weekly `řešení` sheets (134) + Řešitel contest S-series (8) |
| `official-hint` | Official final answers and/or hints | Hencl cvičení (149) |
| `authored` | Written for this app; **not** official | Fiala NMIN105 (43 cited, 47 in the authored file) |

Stovíček's weekly table also links separate `řešení` PDFs. `extract_stovicek_full_solutions`
parses the worked answers (`Úloha X.Y. … Řešení.: …`) and upgrades the old short
`official-answer` result blocks; only the text after the marker is stored, so a solution is
never confused with its statement. Tasks without a published answer (e.g. `Návodná otázka`
items) stay absent.

Fiala's NMIN105 pages publish assignments only (the `vysledky` files are points tables), so all
Fiala solutions live in `authored-solutions.yaml` as Czech worked solutions and are labelled
"written for this app — not official" in the UI. Never treat them as a published key.

The API snapshots `solutions.yaml` into `skill_problems.solution`,
`skill_problems.solution_provenance` and `skill_problems.solution_source` (migration v4).
Generated text wins over inline `solution:`/`answer:` on a problem, which is the fallback for ids
missing from the file. Current coverage is **334 of 440 cited ids**. The remaining 106 have no
located public solution and keep `solution = ''` — the modal shows "not published", never
invented material. Breakdown: Hencl 52 (sessions 2/19/22/23/25 and result blocks that only repeat
the statement), Stovíček 34 (DÚ sets and weekly items with no worked answer), Řešitel 11 (all
D-series homework), Fiala 9 (the new graph cvičení — Fiala publishes assignments only).

## How mastery works

A node is **mastered** when you have solved `min-solved` of its problems and their stars
sum to at least `min-stars`. Stars come from the source's own marking: Hencl `*`/`**`,
Stovíček `Obtížnější`/`Rozšiřující` items (1★) and DÚ (2★), Řešitel point tiers
(≥8 pts = 1★, 10 pts = 2★), midterm proof tasks. No XP, no easy farming:
hard items are the cheapest way through a gate.

See `design/09-math-skill-tree.md` §5 for the full rule set and §6 for the design intent
behind each tier.

## Adding a branch

1. Add the source(s) to `sources.yaml`.
2. Create `<branch>.yaml` with `branch`, `title`, `description`, and `nodes`.
3. Mirror every new edge in both `prereq` and `unlock`.
4. Run `python3 validate.py && python3 render.py`.

Implemented branches: `foundations`, `analysis`, `lingebra`, `discrete`, `competition`.
The reserved graph nodes `dm-g100`/`dm-g200` are now active: Fiala published graph-theory
cvičení 07, so both nodes use its nine problems (see [design/09 §6](../09-math-skill-tree.md)).

## CI hook

Wired in [`.gitlab-ci.yml`](../../.gitlab-ci.yml) as the `test:skill-tree` job:

```bash
python3 design/skill-tree/validate.py
python3 -m pytest design/skill-tree/test_extractors.py -q
```

`render.py` writes files, so run it manually (or in a docs job) rather than on every test.
