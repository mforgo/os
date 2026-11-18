#!/usr/bin/env python3
"""Build ``design/skill-tree/statements.yaml`` from the public source PDFs.

The skill-tree datasets cite problems as ``<source>@<session>:<item>`` but do
not store the text.  This script downloads (and caches) the public course
material, extracts the cited items, and writes a ``problem_id -> statement``
mapping which the API snapshots into ``meta.db``.

Run from anywhere::

    python3 design/skill-tree/build_statements.py

The script is best-effort: PDF text extraction cannot recover every formula
perfectly, and some sources are not public (notably Stovíček's DÚ sets).  The
summary printed at the end lists cited ids that could not be extracted; the
UI falls back to the source reference for those.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pymupdf
import yaml

TREE = Path(__file__).resolve().parent
CACHE = Path('/tmp/opencode/skill-statements-cache')
CACHE.mkdir(parents=True, exist_ok=True)
OUT = TREE / 'statements.yaml'

USER_AGENT = 'academic-os/statement-extractor (+https://github.com/)'

# ---------------------------------------------------------------------------
# Text cleanup
# ---------------------------------------------------------------------------


def normalise(text: str) -> str:
    """Repair the legacy Czech glyph encoding used by the Hencl PDF."""
    text = text.replace('\u00a0', ' ')
    caron = {
        'c': 'č', 'C': 'Č', 's': 'š', 'S': 'Š', 'z': 'ž', 'Z': 'Ž',
        'r': 'ř', 'R': 'Ř', 'e': 'ě', 'E': 'Ě', 'n': 'ň', 'N': 'Ň',
        'd': 'ď', 'D': 'Ď', 't': 'ť', 'T': 'Ť', 'l': 'ľ', 'L': 'Ľ',
    }
    acute = {
        'a': 'á', 'A': 'Á', 'e': 'é', 'E': 'É', 'i': 'í', 'I': 'Í',
        'ı': 'í', 'o': 'ó', 'O': 'Ó', 'u': 'ú', 'U': 'Ú', 'y': 'ý',
        'Y': 'Ý', 'c': 'ć', 'C': 'Ć', 'n': 'ń', 'N': 'Ń', 's': 'ś',
        'S': 'Ś', 'z': 'ź', 'Z': 'Ź', 'r': 'ŕ', 'R': 'Ŕ', 'l': 'ĺ',
        'L': 'Ĺ',
    }
    ring = {'u': 'ů', 'U': 'Ů'}
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in 'ˇ´˚' and i + 1 < len(text) and text[i + 1].isalpha():
            table = {'ˇ': caron, '´': acute, '˚': ring}[ch]
            out.append(table.get(text[i + 1], text[i + 1]))
            i += 2
        else:
            out.append(ch)
            i += 1
    text = ''.join(out)
    text = text.replace('ı', 'i')
    text = text.replace('ˇ', '').replace('´', "'").replace('˚', '°')
    text = text.replace('Přiklad', 'Příklad').replace('přiklad', 'příklad')
    text = text.replace('Necht’', 'Nechť').replace('necht’', 'nechť')
    text = re.sub(r'[ \t]+', ' ', text)
    return text


def tidy(text: str) -> str:
    """Collapse PDF line breaks into readable prose."""
    text = re.sub(r'\s*\n\s*', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


# ---------------------------------------------------------------------------
# Dataset ids
# ---------------------------------------------------------------------------


def load_problem_ids() -> list[str]:
    ids: list[str] = []
    for path in sorted(TREE.glob('*.yaml')):
        if path.name in {'sources.yaml', 'progress.yaml', 'statements.yaml'}:
            continue
        data = yaml.safe_load(path.open(encoding='utf-8')) or {}
        for node in (data.get('nodes') or {}).values():
            for problem in node.get('problems') or []:
                if isinstance(problem, dict) and problem.get('id'):
                    ids.append(str(problem['id']))
    return ids


# ---------------------------------------------------------------------------
# Downloading
# ---------------------------------------------------------------------------


def download(url: str, name: str | None = None) -> Path:
    if name is None:
        name = hashlib.sha1(url.encode()).hexdigest()[:16] + '.pdf'
    path = CACHE / name
    if path.exists() and path.stat().st_size > 1000:
        return path
    subprocess.run(
        ['curl', '-sL', '--max-time', '60', '-A', USER_AGENT, '-o', str(path), url],
        check=False,
    )
    return path


def pdf_text(path: Path) -> str:
    doc = pymupdf.open(str(path))
    return normalise('\n'.join(page.get_text() for page in doc))


# ---------------------------------------------------------------------------
# Generic numbered problem splitter
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r'(?m)^[ \t]*(\d+)[ \t]*\*{0,3}\.[ \t]*')


def split_numbered(text: str) -> dict[str, str]:
    """Split ``1. ...`` blocks into ``{label: body}`` (first occurrence wins)."""
    matches = list(_NUMBER.finditer(text))
    problems: dict[str, str] = {}
    for index, match in enumerate(matches):
        label = match.group(1)
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = tidy(text[start:end])
        body = re.sub(r'^(lim|limita)\s*', r'\1 ', body)
        if body and label not in problems:
            problems[label] = body
    return problems


def cut_at(text: str, markers: tuple[str, ...]) -> str:
    positions = [text.find(marker) for marker in markers if marker in text]
    if not positions:
        return text
    return text[: min(positions)]


# ---------------------------------------------------------------------------
# Hencl — Cvičení z matematické analýzy
# ---------------------------------------------------------------------------

HENCL_SPECIAL = {
    # The four inequalities in session 1 are not numbered in the PDF.
    'hencl@01:1': r'Vyřešte: √(x² + 2x − 3) ≥ √(x² + 3x − 4)',
    'hencl@01:2': r'Vyřešte: √(x − 2) − √(x − 5) = 1',
    'hencl@01:3': r'Vyřešte: ||x − 3| − 2| = 1',
    'hencl@01:4': r'Vyřešte: log_{1/3}(x² − 3x + 2) ≥ 0',
    # Session 5 has two independently numbered blocks plus a ninth problem.
    'hencl@05:d1': 'Spočtěte podle definice: lim_{n→∞} 1/√n',
    'hencl@05:d2': 'Spočtěte podle definice: lim_{n→∞} √n',
    'hencl@05:d3': 'Spočtěte podle definice: lim_{n→∞} 1/log n',
    'hencl@05:a1': r'Spočtěte: lim_{n→∞} (n² + n) / (2n² − 7)',
    'hencl@05:a2': r'Spočtěte: lim_{n→∞} (2n⁵ + 3n − 2) / (n⁵ − 3n³ + 1)',
    'hencl@05:a3': r'Spočtěte: lim_{n→∞} (2n² + n − 3) / (n³ − 1)',
    'hencl@05:a4': r'Spočtěte: lim_{n→∞} n / 2ⁿ',
    'hencl@05:a5': r'Spočtěte: lim_{n→∞} [(1 + 2 + ⋯ + n) / (n + 2) − n/2]',
    'hencl@05:a6': r'Spočtěte: lim_{n→∞} (1² + 2² + ⋯ + n²) / n³',
    'hencl@05:a7': r'Spočtěte: lim_{n→∞} (1 + a + ⋯ + aⁿ) / (1 + b + ⋯ + bⁿ) pro |a| < 1 a |b| < 1',
    'hencl@05:a8': r'Spočtěte: lim_{n→∞} [(n + 4)¹⁰⁰ − (n + 3)¹⁰⁰] / [(n + 2)¹⁰⁰ − n¹⁰⁰]',
    'hencl@05:e9': (
        'Nechť aₙ je zadaná posloupnost a a ∈ R. Dokažte ekvivalenci: '
        'A) ∀ε > 0 ∃n₀ ∈ N ∀n ≥ n₀: |aₙ − a| < ε; '
        'B) ∀ε > 0 ∃n₀ ∈ N ∀n ≥ n₀: |aₙ − a| < 2ε.'
    ),
}


def extract_hencl() -> dict[str, str]:
    path = download('https://www.karlin.mff.cuni.cz/~hencl/cviceni.pdf', 'hencl.pdf')
    full = pdf_text(path)
    header = re.compile(r'(?m)^[ \t]*(\d+)[ \t]*\.[ \t]*cvi[^\n]*\n')
    matches = list(header.finditer(full))
    sessions: dict[int, str] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(full)
        sessions[int(match.group(1))] = full[match.end():end]

    statements: dict[str, str] = dict(HENCL_SPECIAL)

    # Session 1: algebra, logic, inverse, induction.
    s1 = sessions.get(1, '')
    inv = re.search(r'(Nalezeni inverze.*?|Nalezení inverze.*?)(?=Příklady na matematickou indukci|\Z)', s1, re.S)
    if inv:
        statements['hencl@01:inv'] = tidy(cut_at(inv.group(1), ('Výsledky',)))
    for n in (1, 2, 3):
        neg = re.search(
            r'(?s)Negace.*?' + str(n) + r'\.\s*(.+?)(?=\n\d+\.|\nU všech|\Z)',
            s1,
        )
        if neg:
            statements[f'hencl@01:n{n}'] = 'Negujte výrok a rozhodněte, zda platí výrok nebo jeho negace: ' + tidy(neg.group(1))
    for n in (1, 2, 3, 4):
        ind = re.search(
            r'(?s)Příklady na matematickou indukci.*?' + str(n) + r'\.\s*(.+?)(?=\n\d+\.|\nNávody|\Z)',
            s1,
        )
        if ind:
            statements[f'hencl@01:k{n}'] = 'Dokažte indukcí: ' + tidy(ind.group(1))

    # Session 3: supremum / infimum.
    s3 = sessions.get(3, '')
    for label in ('M1', 'M2', 'M3', 'M4', 'M5'):
        match = re.search(
            r'(?s)' + label + r'\s*=\s*(.+?)(?=[A-Z][1-9]\s*=|Výsledky|P.iklad na zamy.len.|\Z)',
            s3,
        )
        if match:
            statements[f'hencl@03:{label}'] = (
                f'Nalezněte supremum a infimum množiny {label} = ' + tidy(match.group(1))
            )
    thought = re.search(r'(?s)(Příklad na zamy[^:]*:.*?)(?=Další teoretický příklad|\Z)', s3)
    if thought:
        statements['hencl@03:T1'] = tidy(cut_at(thought.group(1), ('Výsledky',)))
    theory = re.search(r'(?s)(Další teoretický příklad.*)', s3)
    if theory:
        statements['hencl@03:T2'] = tidy(theory.group(1))

    # Sessions with ordinary numbered problems.  Extra problems are often
    # printed *after* the answer section (e.g. 6.7, 7.8–10); collect those by
    # taking labels larger than the last problem before "Výsledky".
    ordinary = (2, 4, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 22, 23, 24, 25, 26)
    for number in ordinary:
        text = sessions.get(number, '')
        if not text:
            continue
        marker = text.find('Výsledky')
        before = text if marker < 0 else text[:marker]
        after = '' if marker < 0 else text[marker:]
        problems = split_numbered(before)
        if after:
            highest = max((int(label) for label in problems), default=0)
            for label, statement in split_numbered(after).items():
                if int(label) > highest:
                    problems.setdefault(label, statement)
        for label, statement in problems.items():
            statement = cut_at(statement, ('Řešení příkladů', 'Návod:', 'Výsledky'))
            statement = tidy(statement)
            if statement:
                statements[f'hencl@{number:02d}:{label}'] = statement

    # Session 12 lost the "3." marker in the PDF's text layer.
    statements.setdefault(
        'hencl@12:3',
        'Spočtěte limitu: lim_{x→2} (x² − x − 2)²⁰ / (x³ − 12x + 16)¹⁰',
    )
    statements['hencl@04:3'] = (
        'Sestrojte nespočetně mnoho podmnožin N takových, že každé dvě mají '
        'jen konečný průnik.'
    )
    statements['hencl@25:7'] = (
        'Dokažte, že liché členy Taylorových polynomů v 0 od sudých funkcí jsou '
        'nulové a sudé členy Taylorových polynomů v 0 od lichých funkcí jsou nulové.'
    )
    return statements


# ---------------------------------------------------------------------------
# Fiala — Diskrétní matematika 1
# ---------------------------------------------------------------------------


FIALA_SPECIAL = {
    # The card labels A/K/4/7 are stacked vertically in the PDF.  The text
    # layer therefore contains a line "7 ." which the generic numbered
    # splitter mistakes for problem 7, truncating problem 2 and stealing the
    # body of problem 7.  Restore both statements verbatim.
    'fiala-dm1@01:2': (
        'Každá karta má na jedné straně písmeno a na druhé číslo. Na stole leží '
        'karty A, K, 4, 7. Pravidlo zní: „Má-li karta na jedné straně samohlásku, '
        'pak má na druhé straně sudé číslo.“ Které karty musíte otočit, abyste '
        'ověřili, zda pravidlo platí? Otočte co nejméně karet.'
    ),
    'fiala-dm1@01:7': (
        'Máme pokrýt šachovnici rozměrů n × n dominovými dílky 2 × 1 (dílky se '
        'nepřekrývají a nepřečnívají). Pro jaká n je možné takové pokrytí najít, '
        'jestliže (a) chybí dva protilehlé rohy šachovnice, (b) chybí jen jeden '
        'roh šachovnice?'
    ),
}


def extract_fiala() -> dict[str, str]:
    statements: dict[str, str] = dict(FIALA_SPECIAL)
    # Cvičení 07 is the graph-theory sheet that unblocks dm-g100/dm-g200.
    for number in range(1, 8):
        path = download(
            f'https://kam.mff.cuni.cz/~fiala/DM.CV/{number:02d}-zadani.pdf',
            f'fiala{number:02d}.pdf',
        )
        try:
            sheet = pdf_text(path)
        except Exception:  # an unpublished week should not abort the build
            continue
        for label, body in split_numbered(sheet).items():
            statements.setdefault(f'fiala-dm1@{number:02d}:{label}', body)
    for number in range(1, 5):
        du = download(
            f'https://kam.mff.cuni.cz/~fiala/DM.CV/{number:02d}-du.pdf',
            f'fialadu{number}.pdf',
        )
        for label, body in split_numbered(pdf_text(du)).items():
            # The homework PDFs append a long generic instruction block after
            # the last problem; it is not part of the problem statement.
            body = cut_at(body, ('Instrukce k řešení domácích úloh',))
            statements.setdefault(f'fiala-dm1@du{number}:{label}', body)
    return statements


# ---------------------------------------------------------------------------
# Řešitelský seminář
# ---------------------------------------------------------------------------


def extract_resitel() -> dict[str, str]:
    statements: dict[str, str] = {}
    cache: dict[tuple[str, str], str] = {}
    for problem_id in load_problem_ids():
        if not problem_id.startswith('resitel@'):
            continue
        series, label = problem_id.split('@', 1)[1].split(':')
        kind = 'domaci' if series[0] == 'D' else 'soutezni'
        number = series[1:].split('-')[0]
        filename = f'{number}-{kind}-serie.pdf'
        key = (filename, label[-1])
        if key not in cache:
            path = download(f'https://karlin.mff.cuni.cz/resitel/{filename}', filename)
            text = pdf_text(path)
            match = re.search(
                r'(?is)Úloha\s+' + label[-1] + r'\.\s*(.+?)(?=Úloha\s+\d+\.|\nweb:|\Z)',
                text,
            )
            cache[key] = tidy(match.group(1)) if match else ''
        if cache[key]:
            statements[problem_id] = cache[key]
    return statements


# ---------------------------------------------------------------------------
# Stovíček — Lineární algebra 1
# ---------------------------------------------------------------------------


def _drive_id(url: str) -> str | None:
    match = re.search(r'/d/([^/]+)', url)
    return match.group(1) if match else None


def _stovicek_material() -> str:
    path = CACHE / 'stovicek.html'
    if not path.exists():
        download(
            'https://www.karlin.mff.cuni.cz/~stovicek/index.php/cs/2627zs-nmag111',
            'stovicek.html',
        )
    return path.read_text(encoding='utf-8', errors='ignore')


def stovicek_week_links() -> dict[int, list[tuple[str, str]]]:
    """Map each Stovíček course row (week 1–13) to its Drive links.

    Returns ``{week: [(label, href), ...]}``.  Both the weekly sheets and the
    five homework sets (``1. DÚ`` … ``5. DÚ``) live in those rows; the old
    extractors only ever looked at links labelled ``zadání``.  Used by
    :mod:`build_solutions` too, so the page is parsed the same way twice.
    """
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover - optional dependency
        return {}
    soup = BeautifulSoup(_stovicek_material(), 'html.parser')
    weeks: dict[int, list[tuple[str, str]]] = {}
    week = 0
    for row in soup.find_all('tr'):
        cells = row.find_all(['td', 'th'])
        if not cells or len(cells) < 4:
            continue
        text = row.get_text(' ', strip=True)
        if 'Týden od' in text:
            continue
        if not re.match(r'^\d{1,2}\.\s*\d{1,2}\.', text):
            continue
        week += 1
        if week > 13:
            break
        weeks[week] = [
            (a.get_text(' ', strip=True), a.get('href', ''))
            for a in row.find_all('a')
            if _drive_id(a.get('href', ''))
        ]
    return weeks


def extract_stovicek_du() -> dict[str, str]:
    """Recover ``stovicek@duN:X.Y`` statements from the five DÚ PDFs.

    Stovíček publishes each homework set as ``N. DÚ`` in the weekly table.
    The files print their tasks as ``(N.1)`` / ``(N.2)`` (homework number plus
    task number) and carry no answer key, so only the statement is extracted.
    """
    out: dict[str, str] = {}
    for links in stovicek_week_links().values():
        for label, href in links:
            match = re.fullmatch(r'(\d+)\.\s*DÚ', label.strip(), re.I)
            if not match:
                continue
            number = int(match.group(1))
            drive = _drive_id(href)
            if not drive:
                continue
            url = f'https://drive.google.com/uc?export=download&id={drive}'
            path = download(url, f'stovicek-du{number}.pdf')
            try:
                text = pdf_text(path)
            except Exception:
                continue
            # Skip the "Upozornění" preamble; only numbered tasks are wanted.
            first = re.search(r'\(\d+\.\d+\)', text)
            if not first:
                continue
            body_text = text[first.start():]
            matches = list(re.finditer(r'\((\d+\.\d+)\)\s*', body_text))
            for index, task in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(body_text)
                body = tidy(body_text[task.end():end])
                body = cut_at(body, ('Poznámka',)).replace('ÿ', '"').strip()
                if body:
                    out[f'stovicek@du{number}:{task.group(1)}'] = body
    return out


def extract_stovicek() -> dict[str, str]:
    statements: dict[str, str] = {}
    try:
        from bs4 import BeautifulSoup
    except Exception:  # pragma: no cover - optional dependency
        return statements

    soup = BeautifulSoup(_stovicek_material(), 'html.parser')
    rows = soup.find_all('tr')
    week = 0
    for row in rows:
        cells = row.find_all(['td', 'th'])
        if not cells or len(cells) < 4:
            continue
        text = row.get_text(' ', strip=True)
        if 'Týden od' in text:
            continue
        # Exercise rows start with a date like 28. 9. / 5. 10.
        if not re.match(r'^\d{1,2}\.\s*\d{1,2}\.', text):
            continue
        week += 1
        if week > 13:
            break
        links = [
            a.get('href', '')
            for a in row.find_all('a')
            if 'zadán' in a.get_text(' ', strip=True).lower()
        ]
        candidates: list[str] = []
        for index, link in enumerate(links):
            drive = _drive_id(link)
            if not drive:
                continue
            url = f'https://drive.google.com/uc?export=download&id={drive}'
            path = download(url, f'stovicek-w{week:02d}-{index}.pdf')
            try:
                text = pdf_text(path)
            except Exception:
                continue
            if re.search(r'Úloha\s+' + str(week) + r'\.1\.', text):
                candidates.append(text)
        if not candidates:
            continue
        text = candidates[0]
        for match in re.finditer(
            r'(?s)Úloha\s+(\d+\.\d+)\.\s*(.+?)(?=Úloha\s+\d+\.\d+\.|Výsledky|\Z)',
            text,
        ):
            label = match.group(1)
            body = tidy(match.group(2))
            body = cut_at(body, ('Výsledky',))
            if body:
                statements[f'stovicek@w{week:02d}:{label}'] = body
    return statements


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    all_statements: dict[str, str] = {}
    for extractor in (
        extract_hencl,
        extract_fiala,
        extract_resitel,
        extract_stovicek,
        extract_stovicek_du,
    ):
        try:
            all_statements.update(extractor())
        except Exception as exc:  # keep going; report the failure
            print(f'{extractor.__name__} failed: {exc}', file=sys.stderr)

    cited = set(load_problem_ids())
    missing = sorted(cited - set(all_statements))
    data = {
        'version': 1,
        'generated_by': 'design/skill-tree/build_statements.py',
        'statements': {key: all_statements[key] for key in sorted(all_statements)},
    }
    OUT.write_text(
        '# Generated by build_statements.py — do not edit by hand.\n'
        + yaml.dump(data, allow_unicode=True, sort_keys=False, width=1000),
        encoding='utf-8',
    )
    print(f'Extracted {len(all_statements)} statements for {len(cited)} cited ids.')
    if missing:
        print(f'Missing {len(missing)}:')
        for problem_id in missing:
            print('  ', problem_id)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
