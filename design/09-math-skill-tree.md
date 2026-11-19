# Math Skill Tree — Problem-Based Progression Plan (school → competitions → university depth)

**Status:** Implemented (v0 datasets + v1a API; v1b Skills page in progress in a separate workstream — see §8/§9)
**Scope:** A skill tree of mathematical problem-solving. Nodes are *skills*, edges are *prerequisites*, progression is *solve-to-unlock*. Starting tier = MFF UK first-year core courses; structurally expandable downward (high-school gaps) and upward (competition + second-year depth).

**Starting point of the user (2026/27):** first year, MFF UK. Core load: MA 1 (Hencl), LA 1 (Stovíček, NMAG111), Diskrétní matematika (Fiala, NMIN105). Actively participates in Řešitelský seminář (nick `mforgo`, competition series 1–2 submitted).

## 1. Purpose

The existing system (decks + FSRS in `data/cards.db`) trains *retention of definitions and formulas*. It cannot represent "I can solve competition problems of type X" or "I unlocked proof-technique depth because I landed three lim-sup problems." This plan adds a second, orthogonal layer:

- **Nodes = doable things**, not flashcards: "compute the limit of a recursively defined sequence", "prove a matrix-is-a-linear-map statement", "sandwich a hard limit between two policemen (crude bounds)".
- **Progress = problems solved**, at declared difficulty, with a gate per node.
- **Depth = child nodes locked** until gates open — you *can go deeper into this kind of problem* only by solving that kind of problem.

## 2. Core Principles

1. **Solve-to-unlock, mastery not XP.** A node opens its children only when the gate (§5) is met. XP-free — no shallow farming.
2. **Problems come from real sources**, not invented filler (§3). Each node cites concrete problem sets from the user's actual courses and seminar.
3. **Expandable DAG, not a fixed tree.** Any node may be added later with prereq edges; movement from school → competition → university depth is expressed purely as topology, not as a separate feature.
4. **Boring-first; we don't re-wrap what exists.** v0 = versioned YAML/markdown data + a renderer; it reads fine in Obsidian and can be consumed later by `academic-api` (§8).
5. **Course plans are the spine of tier 1** — nodes mirror the weekly plans of the live courses (Hencl cvičení 7–26, Stovíček ch. 1–7, Fiala's NMIN105 topics), so solving Tier-1 problems is literally exam preparation.
6. **Competition training is a cross-over layer.** Řešitel subjects (A, M, C, N, G) map onto tree nodes rather than forming their own silo; credit from a "hard" seminar problem flows back into the corresponding skill node.

## 3. Problem Sources

| Source | What it provides | Tier | Notes |
|---|---|---|---|
| Hencl: cvičení PDF (`karlin.mff.cuni.cz/~hencl/cviceni.pdf`) | ~26 numbered exercise sessions following the MA 1 semester: sequence limits, recursive sequences, lim sup/lim inf, function limits, l'Hospital, `1^∞`, Taylor, derivatives, harder examples; **solutions/hints for most items** | 1 | Primary Tier-1 Analysis bank; difficulty already encoded (`*`, `**` items) |
| Stovíček: LA 1 page (`karlin.mff.cuni.cz/~stovicek/index.php/cs/2627zs-nmag111`) | Weekly course plan for chapters 1–7 (analytic geometry, linear systems, fields & matrices, vector spaces, linear maps, determinants); per-week **exercise sets with model solutions**, quizzes, DÚ via Sovička, 2 midterms, full exam blueprint (incl. proof-task point breakdown) | 1 | Tier-1 Lingebra spine; direct links to weekly `zadání`/`řešení` PDFs, midterm samples, `PrimocareUlohy` computational drill collection |
| Fiala: NMIN105 page (`kam.mff.cuni.cz/~fiala/index.shtml.cs`) | Discrete math 1: combinatorics, graphs, probability (Matoušek–Nešetřil chapters); weekly cvičení zadaní + weekly DÚ (via owl), písemky+DÚ points to zápočet | 1 | Tier-1 Discrete spine; book chapters give reading nodes |
| Řešitelský seminář (`karlin.mff.cuni.cz/resitel/`) | Bi-weekly competition series (4 problems, 90 min, presence or Moodle remote) + bi-weekly homework series (6 problems tagged A/M/C/N/G, 10 pts each); published problem PDFs + official solutions; subjects mirror the university year | 2 | Primary Tier-2 bank, always fresh, credit at 70 pts |

Secondary/optional sources (referenced inside nodes, do not structure the tree):

- Rokyta: Úvodní kurz z matematiky (Tier-0 gap-fill).
- KDM diplomka sites: analytic geometry, complex numbers (Tier 0).
- `matematika.reseneulohy.cz` — solved collections (all tiers).
- Matoušek: Šestnáct miniatur (LA→graphs crossover).
- Motl–Zahradník: Pěstujeme lineární algebru (+ Používáme lineární algebru) — Tier-3 depth track.
- Kuncová / Bouchala / Zelený archived solution and exam pages (linked from Hencl's own PDF).

## 4. Tree Data Spec (v0 format)

The v0 implementation lives in [`skill-tree/`](./skill-tree/README.md): plain YAML data + two stdlib scripts, no running Academic OS required.

| File | Purpose |
|---|---|
| `skill-tree/sources.yaml` | Source registry: Hencl, Stovíček, Fiala, Řešitel + optional depth sources, each with a `star-scale` |
| `skill-tree/statements.yaml` | **Generated** problem text (`problem_id → statement`) imported from the public PDFs; not edited by hand |
| `skill-tree/solutions.yaml` | **Generated** published answers/solutions (`problem_id → {text, provenance, source}`) plus the authored Fiala fallback; not edited by hand |
| `skill-tree/authored-solutions.yaml` | Hand-written Czech solutions for Fiala NMIN105 (the source publishes no key); merged into `solutions.yaml` with `provenance: authored` |
| `skill-tree/build_statements.py` | Downloads/caches the public sources and regenerates `statements.yaml` (currently 439 of 440 cited ids) |
| `skill-tree/build_solutions.py` | Downloads/caches the public sources and regenerates `solutions.yaml` (currently 334 of 440 cited ids) |
| `skill-tree/test_extractors.py` | Offline fixture tests for the PDF/HTML parsing rules (no network) |
| `skill-tree/foundations.yaml` | Tier 0 school foundations (Hencl sessions 01–04) |
| `skill-tree/analysis.yaml` | Tier 1 Analysis 1, mirroring Hencl cvičení 05–26 |
| `skill-tree/lingebra.yaml` | Tier 1 Linear algebra 1, mirroring Stovíček's sheets w01–w13, DÚ 1–5, midterms and exam |
| `skill-tree/progress.yaml` | Ledger: solved problems (`id → {date, stars, evidence}`) + `checkpoints` |
| `skill-tree/validate.py` | Schema, source, star-scale, edge-mirror, DAG and gate checks |
| `skill-tree/render.py` | Mermaid map per branch + progress table into `skill-tree/render/` |

Example node — the real `ma-m020` from `analysis.yaml`:

```yaml
ma-m020:
  name: "Rekurentně zadané posloupnosti"
  tags: [analyza, posloupnosti, rekurence]
  kind: skill                              # concept | skill | checkpoint
  prereq: [ma-m015]                        # incoming DAG edges
  sources:
    - { ref: hencl, lecture: 9, items: ["1", "2", "3", "8", "9"] }
  problems:                                # gate currency, source-qualified
    - { id: "hencl@09:1", stars: 0 }
    - { id: "hencl@09:8", stars: 1 }
  gate: { min-solved: 4, min-stars: 2 }    # see §5
  unlock: [ma-m025, ma-m035]               # outgoing edges, must mirror children
  evidence: []                             # links into ~/Vault/AcademicOS/
```

Field contract (encoded in `validate.py`, §9):

- `name`, `tags` — human-readable; `tags` double as filter keys and stay consistent with existing deck tags (`analyza`, `posloupnosti`, …).
- `kind` — `concept` (a drillable basic), `skill` (problem-solving competence) or `checkpoint` (in-class paper / exam simulation).
- `prereq` / `unlock` — the same edge set seen from both ends; `validate.py` requires them to mirror and the graph to be a DAG.
- `sources` — pointers into the `sources.yaml` registry (lecture/item numbers, URLs, book chapters). Sources never gate alone — gates count *problems*.
- `problems` — source-qualified ids `<source>@<session>:<item>` (e.g. `hencl@09:1`, `stovicek@w03:3.9`, `stovicek@du2:2.1`, `resitel@D1-2026:M3`), each with `stars` from the source's own marking (Hencl `*`=1 / `**`=2; Stovíček harder exercise=1, DÚ/proof=2; Řešitel ≥8 pts=1, 10 pts=2). `stars` must be inside that source's declared `star-scale`.
- `gate` — `{min-solved, min-stars}` for problem nodes; `{checkpoint: "<text>"}` for checkpoints (which carry no problems).
- `evidence` — optional links to the user's worked solutions (vault paths), refreshed on solve.

Progress is a separate file so node data stays stable: `progress.yaml` maps solved problem ids and checkpoint ids, and `render.py` derives each node's status (`mastered` → `available` → `locked`) from it.

## 5. Mastery Gate

A node opens when **all** of these hold:

1. **Core:** at least `min-solved` (default 3) of the node's problems solved — worked, written, self-checked against official solutions where they exist; the solve is recorded via `evidence` or a one-line ledger note.
2. **Hard:** cumulative `min-stars` (default 2) across solved problems of the node — so gates can only open via harder problems (Hencl `8*`, a seminar problem worth ≥ 8 pts, a midterm proof item), never via easy farming.
3. **Proof-of-type:** for nodes tagged `proof-critical`, one solved item must be a written proof that was either accepted by a real submission (Sovička DÚ, seminar) or self-checked against the official solution.

Rules of engagement:

- Locked children stay visible (name + prereqs) — the tree is a *plan*, not a fog of war.
- No retro-blocking: later gate changes never close an already-open node.
- Every default may be overridden per node via `gate`.
- Midterm/exam nodes use score-shaped gates derived from the published blueprints (Stovíček §Zápočet/Zkouška: e.g. "≥ 55/100 simulated" on NMAG111 sample exam).

## 6. Starter Design (Tier 0–3, the MFF-beginner tree)

### Tier 0 — School foundations (self-reported gateless root nodes)

Root nodes with light self-report gates (solve the cited drill set once): analytic geometry refresher, complex numbers, induction refresher, techniques of proof (direct/contradiction/induction/counterexample), basic inequalities (triangle, AM–GM, Bernoulli, crude bounds "policajti").

Sources: Rokyta's úvodní kurz, KDM diplomka pages, high-school chapter of `reseneulohy.cz`. These nodes never ask for competition difficulty — they exist so the *plan* admits honest starting points.

### Tier 1 — MFF first year (semester spine)

**Analysis (MA 1)** — implemented in [`skill-tree/analysis.yaml`](./skill-tree/analysis.yaml), mirroring Hencl's cvičení sessions 05–26:

| Node | Prereq | Guiding items (Hencl session:item) |
|---|---|---|
| `ma-m000` Limity posloupností podle definice | t000-proof-techniques, t000-supremum | 05: d1–d3, e9 |
| `ma-m005` Aritmetika limit | ma-m000 | 05: a1–a8 |
| `ma-m010` Dva policajti (sendvičová věta) | ma-m005 | 06: 1–8 |
| `ma-m015` Rozdíly odmocnin a vybrané posloupnosti | ma-m010 | 07: 1–10 |
| `ma-m020` Rekurentně zadané posloupnosti | ma-m015 | 09: 1–9 (09:8–9 starred) |
| `ma-m030` Limes superior a limes inferior | ma-m015 | 08: 1–9 |
| `ma-m025` Těžší limity a hromadné body | ma-m020, ma-m030 | 11: 1–8 |
| `ma-m035` **Checkpoint** — 1st zápočtová písemka | ma-m020, ma-m025, ma-m030 | 10 (sit the paper, ≥ 50 %) |
| `ma-f000` Limity funkcí: definice a jednostranné limity | ma-m035 | 12: 8–10 |
| `ma-f005` Limity funkcí: standardní limity a algebra | ma-f000 | 12: 1–7, 13: 1–9, 14: 1–9 |
| `ma-f010` Limity typu 1^∞ a exponenciální trik | ma-f005 | 15: 1–6 |
| `ma-f015` Těžší limity funkcí a substituce | ma-f005, ma-f010 | 16: 1–8, 17: 1–8 |
| `ma-d000` Derivace: pravidla a problémové body | ma-f015 | 18: 1–12, 19: 1–10 |
| `ma-d005` l'Hospitalovo pravidlo | ma-d000 | 20: 1–8 |
| `ma-d010` **Checkpoint** — 2nd zápočtová písemka | ma-d005 | 21 (sit the paper, ≥ 50 %) |
| `ma-g005` Průběh funkce a důkazy nerovností | ma-d000, ma-d005 | 22: 1–6, 23: 1–5 |
| `ma-T010` Taylorův polynom 1 | ma-d000 | 24: 1–9 |
| `ma-T015` Taylorův polynom 2 | ma-g005, ma-T010 | 25: 1–7 |
| `ma-x005` Zkouškové písemky | ma-d005, ma-g005, ma-T015 | 26: 1–8 |

Tier-0 foundations (`foundations.yaml`, 7 nodes, Hencl sessions 01–04) sit above all of the above: `t000-school-algebra` → `logic`/`induction` → `proof-techniques` → `supremum` → `cardinality`, plus `trig-sums`. `t000-proof-techniques` and `t000-supremum` both open `ma-m000`.

**Linear algebra (NMAG111)** — implemented in [`skill-tree/lingebra.yaml`](./skill-tree/lingebra.yaml), following Stovíček's exercise sheets w01–w13 (each sheet's items are listed in full; `Obtížnější`/`Rozšiřující` items = 1★, DÚ = 2★):

| Node | Prereq | Guiding items |
|---|---|---|
| `la-g000` Analytická geometrie: přímky, roviny, soustavy | t000-school-algebra | w01: 1.1–1.12 (1.9–1.12 harder) |
| `la-z000` Zobrazení: vlastnosti a skládání | la-g000 | w02: 2.1–2.16 + DÚ 1 (surjectivity/compositions) |
| `la-s005` Soustavy lineárních rovnic a Gaussova eliminace | la-z000 | w03: 3.1–3.11 + DÚ 2 (parameter discussion, plane through a line) |
| `la-f000` Tělesa a matice | la-s005 | w04: 4.1–4.8 + DÚ 3 (4-element field, matrices over Z₅) |
| `la-m005` Matice soustavy a zobrazení daná maticí | la-f000 | w05: 5.1–5.12 + DÚ 4 (matrices over Z₇, projection matrix) |
| `la-r005` Regulární matice a jednostranné inverze | la-m005 | w06: 6.1–6.15 + DÚ 5 (inverse of an n×n pattern, one-sided invertibility) |
| `la-x001` **Checkpoint** — 1. midterm | la-s005, la-f000, la-m005, la-r005 | 18. 11., 90 min, chapters 2–4; archived verze 1/2 samples; ≥ 50 % |
| `la-v005` Vektorové prostory, podprostory a lineární obal | la-r005 | w07: 7.1–7.12 |
| `la-v007` Lineární (ne)závislost | la-v005 | w08: 8.1–8.13 |
| `la-v010` Báze a dimenze | la-v007 | w09: 9.1–9.14 |
| `la-v015` Souřadnice vzhledem k bázi a matice přechodu | la-v010 | w10: 10.1–10.14 |
| `la-x002` **Checkpoint** — 2. midterm | la-v005, la-v007, la-v010, la-v015 | 16. 12., 90 min, chapters 2–5; sample; ≥ 50 % |
| `la-l000` Lineární zobrazení a jejich matice | la-v015 | w11: 11.1–11.10 |
| `la-l005` Typy lineárních zobrazení, jádro a obraz | la-l000 | w12: 12.1–12.11 |
| `la-d000` Permutace a determinanty | la-l005 | w13: 13.1–13.10 |
| `la-x003` **Checkpoint** — zápočtový test / zkoušková písemka | la-d000, la-x001, la-x002 | zapocet_vzor (8 items, ≥ 60 %) or a full exam paper (NMAG111: 3 h, 100 pts, ≥ 55) |

Note: the midterms are *side* checkpoints (they improve the exam grade, they do not gate the course), so they hang off the weekly chain rather than blocking it — only `la-x003` (zápočet/exam) requires both of them.

**Discrete math (NMIN105)** — implemented in `skill-tree/discrete.yaml` (published cvičení 01–07 + DÚ 1–4). Fiala has now published the graph-theory cvičení 07, so the reserved graph nodes are active:

| Node | Prereq | Guiding problems |
|---|---|---|
| `dm-l000` Logic, sets, proof tricks | T0 (`t000-logic`, `t000-proof-techniques`) | cvičení 01: 1, 2, 3, 13 |
| `dm-n000` Divisibility, congruences, Diophantine | `dm-l000` + T0 induction | cvičení 01: 4, 6, 11, 14; 02: 1–3; DÚ 1:1 |
| `dm-i000` Invariants, induction, recurrences | `dm-l000` + T0 induction | cvičení 01: 5, 7, 8, 12; 02: 4, 6, 7; 03:1 |
| `dm-c005` Counting, binomials, inclusion–exclusion | `dm-l000`, `dm-i000` | cvičení 02: 5, 8–12; 03: 2–6; DÚ 2, DÚ 3:1 |
| `dm-p000` Arrangements, permutations, multinomials | `dm-c005` | cvičení 03:7; 04: 1–3; DÚ 4:1 |
| `dm-e000` Intro probability | `dm-c005`, `dm-n000` | cvičení 04: 5, 6; DÚ 3:2; DÚ 4:2 |
| `dm-g100` Graphs: degrees, regularity, connectivity | `dm-i000`, `dm-c005` | cvičení 07: 1, 2, 3, 4, 6, 9 |
| `dm-g200` Trees, Euler tours, orientation | `dm-g100` | cvičení 07: 5, 7, 8 |
| `dm-x000` Zápočet gate (písemky + DÚ) | all DM above | course rules + `vysledky.pdf` |

All nine graph-theory problems come from the published cvičení 07 zadaní. Fiala publishes no worked
key for them, so they keep the "not published" solution fallback (the tree is problem-based; a
missing solution does not block solving).

### Tier 2 — Competition track (Řešitelský seminář)

Implemented in `skill-tree/competition.yaml` (2026/27 series and homework 1–2). One node per seminar subject; problems of the running year are the gate currency. The 10-point per-problem grading maps to `stars` (5 pts ⇒ 0★, 10–15 pts ⇒ 2★; homework = 2★).

| Node | Prereq | Problems | Gate |
|---|---|---|---|
| `comp-A` Algebra & discrete structures | `la-g000`, `la-z000` | D1:A1, D1:A5, S2:A1, S1:C1 | min-solved 3, min-stars 2 |
| `comp-M` Analysis & inequalities | `ma-m000`, `ma-m005` | S1:M3, S2:M2, D2:M1, D2:G5 | same |
| `comp-C` Combinatorics & probability | `dm-c005` | D1:C4, S1:C4, S2:C3, D2:C3, D2:M6 | same |
| `comp-N` Number theory | `t000-proof-techniques` | D1:N2, S2:N4, D2:A4 | min-solved 2, min-stars 2 |
| `comp-G` Geometry | `t000-induction` | S1:G2, D1:G6, D2:N2 | min-solved 2, min-stars 2 |
| `comp-90` 90-minute format mastery | `comp-A`, `comp-M`, `comp-C` | live series | ≥ 2 problems in one live competition series |

The schema expresses prerequisites as AND, so `comp-90` requires the three core subject nodes rather than the original "any two"; where the seminar's printed A/M/C/N/G label is clearly off, the problem is filed by content and the printed label is kept in its source entry.

Cadence note: homework deadlines (e.g. series 1 → 15.10., series 2 → 29.10.) and competition Fridays are the natural "gate ticks" of this tier; each solved-and-graded problem posts back into the matching `comp-*` gate.

### Tier 3 — Depth (seeded, deliberately open-ended)

- `adv-la2` Linear algebra 2 (canonical forms, applications) — prereq `la-d000` + `la-l005`; materials: Fiala's LA1/LA2 videos, Šmíd's skripta, Motl–Zahradník.
- `adv-ma2` MA 2 / integration track — prereq `ma-g005` + `ma-T010`.
- `adv-par` Parameterized / algorithmic combinatorics — prereq `dm-g200` + `comp-C`; Fiala's NTIN103 book/pages.
- `adv-app` Cross-domain minis (Šestnáct miniatur applications; EssLinalg completions) — prereq `la-v005`.

Expansion contract: any future node only needs (a) a source, (b) problems, (c) prereq edges whose tails exist. The topology is the growth mechanism.

## 7. Rendering / UX plan

- **v0 (implemented):** [`skill-tree/render.py`](./skill-tree/render.py) renders each branch into `design/skill-tree/render/*.md` as a Mermaid flowchart — green = mastered, amber = available (prereqs done, gate not yet met), grey = locked — plus a per-node gate table. Output is Obsidian-readable and needs zero app dependencies.
- **v1b (in progress in a separate workstream):** the **Skills** page planned for the academic-web SPA will draw the same DAG as an interactive HTML/SVG map behind the existing login (`src/views/Skills.svelte`); this checkout has only the client-side API/types plumbing (`src/lib/api.ts`, `src/lib/types.ts`), not the view. Branch tabs will filter the map; node colour uses the same three-state model; the detail panel will show gate progress, a click-to-solve problem checklist and the checkpoint form. Each problem is to open a **dedicated solving window** (wide modal) with the imported problem statement, a Markdown/LaTeX editor with live KaTeX preview, a structural draft check, a "mark solved" action that posts the draft as evidence, and a per-problem draft autosaved in `localStorage` so a solution survives a reload. A collapsible **solution panel** will show the published answer/solution with an explicit provenance badge (`Official solution`, `Official answer/hint`, `Official answer key`, or `Written for this app — not official`); ids without public material show a "not published" note instead. Layout and draft helpers are planned as pure functions (`src/lib/skills.ts`, unit-tested) — layer = longest path over prerequisites, so a node always sits to the right of everything it depends on. Statements are extracted from the public source PDFs by `skill-tree/build_statements.py`; ids whose text cannot be sourced (notably Stovíček's DÚ sets) fall back to the source reference instead of showing invented text.

## 8. Integration into Academic OS

| Phase | Deliverable | Notes |
|---|---|---|
| **v0** (implemented) | `design/skill-tree/*.yaml` datasets, `validate.py`, `render.py` | 57 nodes across foundations + analysis + lingebra + discrete + competition; pure files, no runtime dependency on the OS |
| **v1a** (implemented) | Skill-tree tables in **`meta.db`** + `/api/v1/skills*` endpoints | Not a fifth database: `DB_NAMES` is pinned to `cards/grades/jobs/meta` (design/01 §1.4). Definition snapshot + ledger live in `meta.db`. Progress written manually (checkbox or API) — manual-first, matching the repo's ethics notes |
| **v1b** (in progress in a separate workstream) | Skills page in academic-web (not in this checkout yet) | Planned: branch tabs, scrollable DAG, gate progress, problem checklist, checkpoint form; reuses `PageHeader` / `.panel` / `.btn` / `.badge` / `toasts` |
| **v2** (implemented) | `fsrsx` session-planner hook: `GET /api/v1/scheduler/plan` proposes *"review backlog vs. next gate-critical problem"* using the FSRS session queue plus the skill DAG; sessions/plans can be sliced by note tags inside one large deck | Never forces reviews over solving: solve slots come first and `policy.reviews_required_before_solving` is false; `POST /skills/progress/<id>/mint` mints *concept* flashcards into `cards.db` (one-way tree→deck, idempotent via a `skill-problem:<id>` tag) |
| **v3** (implemented, own-data only) | `mffkit.selfscore` parses **pasted self-scored rows** for Řešitel / Sovička DÚ / LA checkpoints; `POST /api/v1/skills/selfscore/import` credits matching problems and score-shaped checkpoints | No network and no other students' rows: only rows whose identity matches are read; `dry_run: true` previews; manual entry routes remain first-class — consistent with the approved SIS-automation caveats |

### v1a data flow (implemented)

- **Source of truth stays YAML.** `app.skills` reads the branch files (directory precedence: app-config `SKILL_TREE_DIR` → `ACADEMIC_API_SKILL_TREE_DIR` → repo `design/skill-tree` → image `/app/skill-tree`) and snapshots them into `meta.db`. A branch is rewritten only when its file SHA-256 changes; the dev checkout, tests and the image all share the same datasets.
- **Definition tables:** `skill_branches`, `skill_nodes` (with `prereq`/`unlock` JSON), `skill_edges`, `skill_problems`.
- **Problem statements:** `build_statements.py` extracts text from the public PDFs into `statements.yaml`; `app.skills` hashes that file and fills `skill_problems.statement` (migration v3), with an inline `statement:` on a problem as fallback. Missing text stays `''` and the UI shows the source reference.
- **Problem solutions:** `build_solutions.py` extracts published solutions/answers into `solutions.yaml` and merges `authored-solutions.yaml` (Fiala has no public key). `app.skills` hashes the file and fills `skill_problems.solution`, `solution_provenance` and `solution_source` (migration v4); generated text wins over inline `solution:`/`answer:`, and missing material stays `''` so the UI shows a "not published" note. Provenance is always explicit — authored Fiala solutions are never presented as official.
- **Ledger tables:** `skill_progress`, `skill_checkpoints`. They deliberately have **no foreign key** to the definition tables, so a resync (dataset edit, branch removal) never erases a student's history.
- **One-time migration:** `progress.yaml` is imported only into an empty ledger; afterwards the DB is the ledger (YAML edits to progress are no longer read).
- **Derived statuses are never stored.** `mastered` = gate met / checkpoint passed; `available` = every prerequisite mastered and gate unmet; `locked` otherwise — the same fixed point as `render.py`.
- **Mutation routes:** `POST /skills/progress` (`{problem_id, evidence?, solved_at?}`; stars come from the dataset, never the client), `DELETE /skills/progress/<problem_id>`, `POST /skills/checkpoints/<node_id>` (`passed|failed|not-attempted`, score/max/note). `GET /skills` returns the whole tree (tens of nodes — no pagination needed to draw it); `GET /skills/<node_id>` returns one node.

### v2 data flow (implemented)

- `GET /api/v1/scheduler/plan` (`max_cards`, `max_solve`, optional `deck_id`, optional `tags`/`tag_match`) builds the FSRS review queue through `app.fsrs.build_session` and calls `app.skills_plan.propose_session` with the full skill tree. Gate-criticality is derived from `unlock` descendants plus gate progress; the returned `proposal` interleaves solve slots first, so reviews cannot crowd out solving. The endpoint is read-only — no session is stored.
- A single large deck is intentionally enough: note tags are topic slices (`judo`, `Tachi-waza`, `analysis`, `limits`, or the `skill-node:*` / `skill-problem:*` tags added by minting). `GET /cards/tags?deck_id=` lists the distinct available tag names with per-card counts; the Review setup uses it for a searchable tag menu whose options follow the selected deck. Both `/scheduler/session` and `/scheduler/plan` accept `tags` and `tag_match=all|any`: a string may be space-separated tags or comma-separated names containing spaces, while a JSON array is a list of exact tag names (each item may contain spaces). A session can therefore train only `tachi-waza` judo or only `analysis`+`limits` maths without creating more decks. `PATCH /cards/<id>` edits tags.
- `POST /api/v1/skills/progress/<problem_id>/mint` copies a **concept** problem into `cards.db` via `app.skills_plan.mint_concept_card`: a note (`source='skill-tree'`), a fresh-new card and its FSRS state. Tags carry `skill-node:<id>` and `skill-problem:<id>`; a repeated mint returns the existing card. Flow is one-way — no deck write mutates the skill ledger. The web client exposes `getDayPlan()` / `mintSkillCard()`.

### v3 data flow (implemented)

- `mffkit.selfscore` provides pure offline parsers for CSV/TSV/semicolon tables: wide (one column per problem/checkpoint) or long (`set`/`item`/`points`). Identity matching is case/diacritic insensitive; the result checksum covers only the matched row(s), and a changed other student's row cannot change it.
- `POST /api/v1/skills/selfscore/import` accepts the pasted `text` plus `identity`, optional `source` filter, `dry_run`, `min_points`, `default_year`, `default_set` and `default_du`. It maps rows to known `skill_problems` ids or `la-x*` checkpoint nodes, credits problem solves through `skills.mark_problem_solved` (dataset stars win) and records pass/fail through `skills.record_checkpoint` using the checkpoint gate's published percentage/ratio threshold.
- Unknown ids and below-threshold scores are reported in `skipped`; nothing is inferred. Direct manual entry (`POST /skills/progress`, `POST /skills/checkpoints/<id>`) remains available at all times.

## 9. Validation & acceptance criteria (v0 definition of done)

**Implementation status (v0 + v1, content refreshed 2026-11-18):** foundations, analysis,
lingebra, discrete (now including the graph nodes) and competition are written and green —
`python3 skill-tree/validate.py` reports 57 nodes / 88 edges / 1 root, valid DAG, all gates satisfiable;
`render.py` emits `render/tree.md` plus per-branch maps. The v1a API is implemented and tested
(`academic-api/tests/test_skills.py`); the v1b Skills page is being built in a separate workstream and is not part of
this checkout yet. The offline dataset checks are wired into CI as `test:skill-tree` (`.gitlab-ci.yml`).
Offline parser tests live in `skill-tree/test_extractors.py`. The v2 integration is covered by
`academic-api/tests/test_skills_plan.py`; v3 by `mffkit/tests/test_selfscore.py` (privacy/purity)
and `academic-api/tests/test_selfscore.py` (crediting, dry-run and manual fallback).
Criteria 2 and 5 hold for all implemented branches; criterion 1 now covers Hencl, Stovíček, Fiala and Řešitel;
criterion 3 covers Analysis, LA and Discrete including the graph-theory cvičení 07;
criterion 4 is met by the competition branch (offline PDFs cached into the vault).
`python3 design/skill-tree/build_statements.py` imports 439 of the 440 cited problem
statements from the public sources; the only gap is `hencl@17:8` (that PDF prints items 1–7),
which keeps the source-reference fallback. Stovíček DÚ 1–5 now come from the published `N. DÚ`
PDFs, and the nine graph statements from Fiala cvičení 07.
`python3 design/skill-tree/build_solutions.py` imports 334 of the 440 cited solutions/answers:
142 full official solutions (134 Stovíček weekly `řešení` + 8 Řešitel contest), 149 official
Hencl answers/hints, and 43 Fiala solutions written for this app because that source publishes
no key (the authored file has four extra Fiala items not yet cited). The Stovíček weekly result
blocks were upgraded to the full worked solutions; only text after the `Řešení` marker is stored.
The remaining 106 cited ids keep the "not published" fallback: Hencl 52 (sessions 2/19/22/23/25
and result blocks that only repeat the statement), Stovíček 34 (DÚ sets and weekly items with no
worked answer), Řešitel 11 (all D-series homework), and Fiala 9 (graph cvičení 07).

1. All four §3 sources referenced with concrete item-level identifiers inside ≥ 25 nodes.
2. `design/skill-tree/*.yaml` parse under a fixed schema; DAG acyclic; `unlock`/`prereq` edges agree; every gate's `min-solved ≤ len(problems)` and `stars` values resolvable to a source's own grading.
3. Tier-1 nodes cover ≥ 90% of the item list of Hencl sessions 7–26, Stovíček chapters 1–7 week plan, and NMIN105 core topics.
4. A student starting from Tier 0 can reach the Řešitel 70-pt credit through Tier-2 gates without any node requiring problems they cannot access offline (PDFs cached into the vault).
5. Renderer produces one complete diagram per branch with zero app dependencies.

## 10. Non-goals

- No auto-grading, no automated Sovička/Řešitel submissions.
- No scraping of other students' data beyond the user's own rows; manual entry fallback always available.
- No runtime dependency of the tree on academic-os; the OS layer is additive.
- Reading/self-study is recorded as `evidence` links, not as gate credit.
