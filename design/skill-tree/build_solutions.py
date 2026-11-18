#!/usr/bin/env python3
"""Build ``design/skill-tree/solutions.yaml``.

The skill tree cites problems from four public course archives.  Some sources
publish full solutions, some publish only final answers or hints, and Fiala's
Discrete Mathematics pages publish no solution key at all.  This script:

* extracts the published solutions/answers from the PDFs,
* merges them with the hand-written Czech solutions in
  ``authored-solutions.yaml`` (provenance ``authored``), and
* writes one normalised dataset with explicit provenance for every entry.

Provenance values
-----------------
``official``
    A full official solution published by the source.
``official-hint``
    Official final answers and/or hints (Hencl).
``official-answer``
    Official final results only (Stovíček weekly sheets).
``authored``
    Written for this application because the source publishes no key.  These
    are never presented as official.

Run from anywhere::

    python3 design/skill-tree/build_solutions.py

The script is best-effort: extraction of mathematical PDF text is imperfect,
and problems without public material keep an empty solution (the UI shows a
"not published" fallback).
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_statements as statements  # noqa: E402

TREE = Path(__file__).resolve().parent
OUT = TREE / "solutions.yaml"
AUTHORED = TREE / "authored-solutions.yaml"

#: Cited under two ids in the branch datasets; keep one canonical solution.
DUPLICATES = {
    "fiala-dm1@02:1": "fiala-dm1@01:6",
    "fiala-dm1@02:4": "fiala-dm1@01:8",
    "fiala-dm1@03:1": "fiala-dm1@02:6",
    "fiala-dm1@03:2": "fiala-dm1@02:8",
    "fiala-dm1@03:3": "fiala-dm1@02:9",
    "fiala-dm1@04:2": "fiala-dm1@03:7",
}

SESSION_HEADER = re.compile(r"(?m)^[ \t]*(\d+)[ \t]*\.[ \t]*cvi[^\n]*\n")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def entry(text: str, provenance: str, source: str) -> dict[str, str]:
    return {
        "text": statements.tidy(text),
        "provenance": provenance,
        "source": source,
    }


def load_authored() -> dict[str, dict[str, str]]:
    if not AUTHORED.is_file():
        return {}
    data = yaml.safe_load(AUTHORED.read_text(encoding="utf-8")) or {}
    raw = data.get("solutions")
    if not isinstance(raw, dict):
        return {}
    result: dict[str, dict[str, str]] = {}
    for problem_id, record in raw.items():
        if not isinstance(record, dict):
            continue
        text = str(record.get("text") or "").strip()
        if not text:
            continue
        result[str(problem_id)] = {
            "text": text,
            "provenance": str(record.get("provenance") or "authored"),
            "source": str(record.get("source") or ""),
        }
    return result


# ---------------------------------------------------------------------------
# Hencl — Cvičení z matematické analýzy (official answers and hints)
# ---------------------------------------------------------------------------


def _hencl_sessions() -> dict[int, str]:
    path = statements.download(
        "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf", "hencl.pdf"
    )
    full = statements.pdf_text(path)
    matches = list(SESSION_HEADER.finditer(full))
    sessions: dict[int, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(full)
        sessions[int(match.group(1))] = full[match.end():end]
    return sessions


def _after_results(text: str) -> str:
    match = re.search(r"Výsledky(?:\s+a\s+návody)?\s*:\s*", text)
    return text[match.end():] if match else ""


_INLINE_ANSWER = re.compile(r"(?<!\d)(\d{1,2})\.[ \t]+")


def _split_answers(text: str) -> dict[str, str]:
    """Split an answer block on ``1.``/``2.`` markers.

    Some PDFs (notably Hencl session 1 and the limits in session 5) print
    several answers on one line, so a line-start splitter sees only the first
    one.  Fall back to an inline splitter when it finds more labels.
    """
    line_answers = statements.split_numbered(text)
    # Keep only plausible problem labels; PDF formulas occasionally create
    # line-leading numbers such as "10" or "610".
    line_answers = {label: body for label, body in line_answers.items() if label.isdigit()}

    matches = list(_INLINE_ANSWER.finditer(text))
    inline: dict[str, str] = {}
    for index, match in enumerate(matches):
        label = match.group(1)
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = statements.tidy(text[match.end():end])
        if body and label not in inline:
            inline[label] = body

    if not inline:
        return line_answers

    return inline if len(inline) > len(line_answers) else line_answers


def _hencl_session_one(session: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"

    first = session[session.find("Výsledky"):session.find("Výroky")]
    # The PDF puts a line break after the marker of answer 4 ("4.\nh...").
    first = first.replace("4.\nh", "4. h")
    for label, body in _split_answers(_after_results(first)).items():
        if label in {"1", "2", "3", "4"}:
            out[f"hencl@01:{label}"] = entry(body, "official-hint", base)

    inv = re.search(
        r"Výsledky:\s*(Df.*?)(?=Příklady na matematickou indukci)", session, re.S
    )
    if inv:
        out["hencl@01:inv"] = entry(inv.group(1), "official-hint", base)

    neg = re.search(r"(?s)Negace\s*(.*?)(?=U všech tří výroků)", session)
    why = re.search(r"(?s)U všech tří výroků platí negace\.\s*(.*?)$", session)
    if neg:
        for label, body in _split_answers(neg.group(1)).items():
            if label in {"1", "2", "3"}:
                text = f"Negace: {body}"
                if why:
                    reason = _split_answers(why.group(1)).get(label)
                    if reason:
                        text += f" Platí negace: {reason}"
                out[f"hencl@01:n{label}"] = entry(text, "official-hint", base)

    hints = session[session.find("Návody:"):]
    for label, body in _split_answers(hints).items():
        if label in {"2", "3", "4"}:
            out[f"hencl@01:k{label}"] = entry(body, "official-hint", base)
    return out


def _hencl_session_two(session: str) -> dict[str, dict[str, str]]:
    """Session 2 prints hints inline after each exercise, not in a results block."""
    out: dict[str, dict[str, str]] = {}
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"

    def between(start: str, end: str) -> str:
        first = session.find(start)
        if first < 0:
            return ""
        last = session.find(end, first + len(start))
        return session[first:last] if last >= 0 else session[first:]

    pieces = {
        "1": between("Návod: a)", "2. Dokažte, že"),
        "3": between("Návod na 3.b)", "Návod na 4.a)"),
        "4": between("Návod na 4.a)", "5.\na) platí"),
        "5": between("5.\na) platí", "7.Dokažte"),
        "7": between("Matematická indukce, využije se vztahu", "8. Pro libovolné"),
        "8": between("Lze použít Moivreovu větu", "A něco trochu netriviálního"),
    }
    # Problem 9's hint list runs to the end of the session.
    last = session.find("Návody: 1. Dokazujte matematickou indukcí")
    if last >= 0:
        pieces["9"] = session[last:]
    for label, body in pieces.items():
        if body.strip():
            out[f"hencl@02:{label}"] = entry(body, "official-hint", base)
    return out


def _hencl_session_twenty_five(session: str) -> dict[str, dict[str, str]]:
    """Session 25 mixes sub-part answers with a numbered 1–7 results block."""
    out: dict[str, dict[str, str]] = {}
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"
    block = _after_results(session)
    if not block:
        return out
    # The PDF text layer inserts the page number between answers 1 and 2.
    block = re.sub(r"\n\d{1,3}\n(?=\d+\. )", "\n", block)
    answers = _split_answers(block)
    for label in map(str, range(1, 8)):
        if label in answers:
            out[f"hencl@25:{label}"] = entry(answers[label], "official-hint", base)
    return out


def _hencl_session_three(session: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"
    start = session.find("Výsledky")
    end = session.find("Příklad na zamyšlení")
    block = session[start:end] if start >= 0 else ""
    if not block:
        return out
    starts = [
        (match.start(), match.group(1), match.group(2))
        for match in re.finditer(r"(sup|inf)\s+(M[1-5])\s*=", block)
    ]
    for index, (position, _kind, label) in enumerate(starts):
        next_position = starts[index + 1][0] if index + 1 < len(starts) else len(block)
        chunk = block[position:next_position]
        out.setdefault(f"hencl@03:{label}", {"chunks": []})["chunks"].append(chunk)
    result: dict[str, dict[str, str]] = {}
    for problem_id, record in out.items():
        result[problem_id] = entry(" ".join(record["chunks"]), "official-hint", base)

    thought = re.search(
        r"(?s)Výsledky:\s*(1\.\s*S\s*=.*?)(?=Další teoretický příklad|\Z)",
        session,
    )
    if thought:
        result["hencl@03:T1"] = entry(thought.group(1), "official-hint", base)
    return result


def _hencl_session_five(session: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"
    answers = _split_answers(_after_results(session))
    for label in map(str, range(1, 9)):
        if label in answers:
            out[f"hencl@05:a{label}"] = entry(answers[label], "official-hint", base)
    if "9" in answers:
        out["hencl@05:e9"] = entry(answers["9"], "official-hint", base)
    # These three "podle definice" limits are answered directly in the PDF.
    out["hencl@05:d1"] = entry("0", "official-hint", base)
    out["hencl@05:d2"] = entry("∞", "official-hint", base)
    out["hencl@05:d3"] = entry("0", "official-hint", base)
    return out


def extract_hencl_solutions(cited: set[str]) -> dict[str, dict[str, str]]:
    sessions = _hencl_sessions()
    out: dict[str, dict[str, str]] = {}
    if 1 in sessions:
        out.update(_hencl_session_one(sessions[1]))
    if 2 in sessions:
        out.update(_hencl_session_two(sessions[2]))
    if 3 in sessions:
        out.update(_hencl_session_three(sessions[3]))
    if 4 in sessions:
        # The whole result block answers the cardinality comparison (problem 1).
        block = _after_results(sessions[4]).split("2. Dokažte")[0]
        if block:
            out["hencl@04:1"] = entry(
                block, "official-hint", "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"
            )
    if 5 in sessions:
        out.update(_hencl_session_five(sessions[5]))
    if 25 in sessions:
        out.update(_hencl_session_twenty_five(sessions[25]))

    # Sessions whose answer block is numbered like the problems.  Session 2 has
    # only inline hints, 19/22/23 only link to an external solution, and 25's
    # block mixes sub-parts, so those keep the fallback.
    ordinary = (6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 20, 24, 26)
    base = "https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf"
    for number in ordinary:
        session = sessions.get(number, "")
        if not session:
            continue
        answers = _split_answers(_after_results(session))
        for label, body in answers.items():
            problem_id = f"hencl@{number:02d}:{label}"
            if problem_id in cited:
                out[problem_id] = entry(body, "official-hint", base)

    return {key: value for key, value in out.items() if key in cited}


# ---------------------------------------------------------------------------
# Stovíček — Lineární algebra 1 (official final results)
# ---------------------------------------------------------------------------


def _stovicek_week_texts() -> dict[int, str]:
    if not statements._stovicek_material():
        return {}
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover - optional dependency
        return {}

    soup = BeautifulSoup(statements._stovicek_material(), "html.parser")
    weeks: dict[int, str] = {}
    week = 0
    for row in soup.find_all("tr"):
        cells = row.find_all(["td", "th"])
        if not cells or len(cells) < 4:
            continue
        text = row.get_text(" ", strip=True)
        if "Týden od" in text:
            continue
        if not re.match(r"^\d{1,2}\.\s*\d{1,2}\.", text):
            continue
        week += 1
        if week > 13:
            break
        links = [
            a.get("href", "")
            for a in row.find_all("a")
            if "zadán" in a.get_text(" ", strip=True).lower()
        ]
        for index, link in enumerate(links):
            drive = statements._drive_id(link)
            if not drive:
                continue
            url = f"https://drive.google.com/uc?export=download&id={drive}"
            path = statements.download(url, f"stovicek-w{week:02d}-{index}.pdf")
            try:
                candidate = statements.pdf_text(path)
            except Exception:
                continue
            if re.search(r"Úloha\s+" + str(week) + r"\.1\.", candidate):
                weeks[week] = candidate
                break
    return weeks


def _stovicek_solution_texts() -> dict[int, tuple[str, str]]:
    """Fetch the separate ``řešení`` PDFs: ``{week: (text, source_url)}``.

    The weekly ``zadání`` PDFs only print final results.  Stovíček also links a
    full worked-solution PDF per week; both kinds of link live in the same
    table row.  Pick the one that actually contains ``Úloha N.1.``.
    """
    out: dict[int, tuple[str, str]] = {}
    for week, links in statements.stovicek_week_links().items():
        for label, href in links:
            if label.strip().lower() not in {'řešení', 'reseni'}:
                continue
            drive = statements._drive_id(href)
            if not drive:
                continue
            url = f'https://drive.google.com/uc?export=download&id={drive}'
            path = statements.download(url, f'stovicek-reseni-w{week:02d}-{drive[:6]}.pdf')
            try:
                candidate = statements.pdf_text(path)
            except Exception:
                continue
            if re.search(r'Úloha\s+' + str(week) + r'\.1\.', candidate):
                out[week] = (candidate, url)
                break
    return out


def extract_stovicek_full_solutions(cited: set[str]) -> dict[str, dict[str, str]]:
    """Full official solutions from the weekly ``řešení`` PDFs.

    Each task reads ``Úloha X.Y. <statement> Řešení.: <worked answer>``
    (both punctuation forms occur).  Only the text after the marker is kept,
    so a solution can never be confused with its statement.  These overwrite
    the weaker ``official-answer`` entries extracted from result blocks in
    ``zadání``.  Tasks with no published answer are deliberately skipped.
    """
    out: dict[str, dict[str, str]] = {}
    for week, (text, url) in _stovicek_solution_texts().items():
        starts = list(re.finditer(r'(?m)^[ \t]*Úloha\s+(\d+\.\d+)\.\s*', text))
        for index, match in enumerate(starts):
            label = match.group(1)
            problem_id = f'stovicek@w{week:02d}:{label}'
            if problem_id not in cited:
                continue
            end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
            chunk = text[match.end():end]
            # The PDFs alternate between ``Řešení.`` and ``Řešení:``.
            solved = re.search(r'\bŘešení\s*[.:]\s*', chunk)
            if not solved:
                continue
            body = chunk[solved.end():]
            # PDF page numbers sit on their own line between tasks.
            body = re.sub(r'(?m)^\s*\d{1,3}\s*$', ' ', body)
            body = statements.tidy(body)
            if body:
                out[problem_id] = entry(body, 'official', url)
    return out


def extract_stovicek_solutions(cited: set[str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for week, text in _stovicek_week_texts().items():
        marker = text.find("Výsledky:")
        if marker < 0:
            continue
        block = text[marker + len("Výsledky:"):]
        matches = list(re.finditer(r"(?m)^[ \t]*(\d+\.\d+)[ \t]*\.[ \t]*", block))
        for index, match in enumerate(matches):
            label = match.group(1)
            end = matches[index + 1].start() if index + 1 < len(matches) else len(block)
            body = block[match.end():end]
            problem_id = f"stovicek@w{week:02d}:{label}"
            if problem_id not in cited:
                continue
            body = re.split(r"(?m)^\s*(?:Další|Příklady|Obtížnější)\b", body)[0]
            if body.strip():
                out[problem_id] = entry(
                    body,
                    "official-answer",
                    f"https://www.karlin.mff.cuni.cz/~stovicek/index.php/cs/2627zs-nmag111",
                )
    return out


# ---------------------------------------------------------------------------
# Řešitelský seminář (full official solutions for contest S series)
# ---------------------------------------------------------------------------


def extract_resitel_solutions(cited: set[str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    series = sorted(
        {
            problem_id.split("@", 1)[1].split(":", 1)[0]
            for problem_id in cited
            if problem_id.startswith("resitel@S")
        }
    )
    for name in series:
        number = name[1:].split("-", 1)[0]
        filename = f"{number}-soutezni-reseni.pdf"
        url = f"https://karlin.mff.cuni.cz/resitel/{filename}"
        path = statements.download(url, f"resitel-{number}-solution.pdf")
        text = statements.pdf_text(path)
        # The first line is the bilingual header ("1. contest series – solution"),
        # which would otherwise be mistaken for problem 1.
        text = text.split("\n", 1)[1] if "\n" in text else text
        answers = _split_answers(text)
        for problem_id in cited:
            if not problem_id.startswith(f"resitel@{name}:"):
                continue
            label = problem_id.rsplit(":", 1)[1]
            problem_number = label[-1]
            if problem_number in answers:
                out[f"resitel@{name}:{label}"] = entry(answers[problem_number], "official", url)
    return out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    cited = set(statements.load_problem_ids())
    authored = load_authored()
    merged: dict[str, dict[str, str]] = dict(authored)

    # Published material wins over an authored fallback for the same id.
    extractors = (
        extract_hencl_solutions,
        extract_stovicek_solutions,
        extract_stovicek_full_solutions,
        extract_resitel_solutions,
    )
    for extractor in extractors:
        try:
            merged.update(extractor(cited))
        except Exception as exc:  # keep going; report the failure
            print(f"{extractor.__name__} failed: {exc}", file=sys.stderr)

    # Some PDF result blocks simply repeat the next problem statement when no
    # answer is published.  Never ship a "solution" that is just the problem.
    statement_data = yaml.safe_load((TREE / "statements.yaml").read_text(encoding="utf-8"))
    statement_map = statement_data.get("statements") if isinstance(statement_data, dict) else {}
    statement_map = statement_map if isinstance(statement_map, dict) else {}

    def normalise(value: str) -> str:
        return " ".join(value.split())

    for problem_id, record in list(merged.items()):
        if record["provenance"] == "authored":
            continue
        statement = normalise(str(statement_map.get(problem_id) or ""))
        solution = normalise(record["text"])
        if statement and solution.startswith(statement):
            remainder = solution[len(statement):].strip(" ;:.\n")
            if remainder and not remainder.lower().startswith("výsledky"):
                record["text"] = remainder
            else:
                del merged[problem_id]

    # Expand duplicate problems cited under two ids.
    for alias, canonical in DUPLICATES.items():
        if alias not in merged and canonical in merged:
            merged[alias] = dict(merged[canonical])

    data = {
        "version": 1,
        "generated_by": "design/skill-tree/build_solutions.py",
        "solutions": {key: merged[key] for key in sorted(merged)},
    }
    OUT.write_text(
        "# Generated by build_solutions.py — do not edit by hand.\n"
        + yaml.dump(data, allow_unicode=True, sort_keys=False, width=1000),
        encoding="utf-8",
    )

    by_provenance = defaultdict(int)
    for record in merged.values():
        by_provenance[record["provenance"]] += 1
    missing = sorted(cited - set(merged))
    print(
        f"Extracted {len(merged)} solutions for {len(cited)} cited ids "
        f"({dict(sorted(by_provenance.items()))})."
    )
    if missing:
        print(f"Missing {len(missing)}:")
        for problem_id in missing:
            print("  ", problem_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
