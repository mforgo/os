"""Journal indexing and system summaries (design/10 §10.16, §10.18).

Flask-free, filesystem-only helpers operating on an open ``life.db``
connection. The user-owned vault notes are read-only inputs: this module only
writes to the strictly guarded ``write_dir``. Row access is positional so it
works with both ``sqlite3.Row`` and plain tuple connections.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

from ..migrations.base import utcnow

__all__ = ["index_journal", "journal_status", "write_system_summary"]

_LOGGER = logging.getLogger("academic.journal")

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")

#: Numeric frontmatter fields mirrored into ``measurements`` (value -> unit).
_MEASUREMENT_UNITS: dict[str, str | None] = {
    "mood": None,
    "energy": None,
    "sleep_hours": "h",
    "weight_kg": "kg",
}


def _warn(logger: logging.Logger | None, message: str, *args: Any) -> None:
    (logger or _LOGGER).warning(message, *args)


def _is_entry_date(value: str) -> bool:
    if not _DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _journal_files(journal_dir: Path) -> list[tuple[str, Path, str]]:
    """Return ``(entry_date, path, relative_path)`` for dated markdown notes.

    Both the canonical ``YYYY/YYYY-MM-DD.md`` layout and a flat
    ``YYYY-MM-DD.md`` layout are accepted; the nested layout wins when the
    same date exists in both. Everything else (notably ``_system/``) is
    ignored so app-owned files are never mistaken for user notes.
    """
    found: dict[str, tuple[Path, str]] = {}
    for path in journal_dir.glob("????/????-??-??.md"):
        entry_date = path.stem
        if _is_entry_date(entry_date) and path.parent.name == entry_date[:4]:
            found[entry_date] = (path, path.relative_to(journal_dir).as_posix())
    for path in journal_dir.glob("????-??-??.md"):
        entry_date = path.stem
        if _is_entry_date(entry_date) and entry_date not in found:
            found[entry_date] = (path, path.name)
    return [(entry_date, path, rel) for entry_date, (path, rel) in sorted(found.items())]


def _extract_frontmatter(text: str) -> tuple[str | None, str]:
    """Split a leading ``---`` YAML block from the note body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, text
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[1:index]), "\n".join(lines[index + 1 :])
    return None, text


def _coerce_scalar(raw: str) -> Any:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    lowered = value.lower()
    if lowered in ("true", "yes"):
        return True
    if lowered in ("false", "no"):
        return False
    if lowered in ("null", "~", ""):
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def _simple_yaml(text: str) -> dict[str, Any]:
    """Minimal ``key: value`` fallback used when PyYAML is unavailable."""
    data: dict[str, Any] = {}
    list_key: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("- ") and list_key is not None:
            data[list_key].append(_coerce_scalar(line[2:]))
            continue
        list_key = None
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if not value:
            data[key] = []
            list_key = key
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            data[key] = (
                [_coerce_scalar(item) for item in inner.split(",") if item.strip()]
                if inner
                else []
            )
        else:
            data[key] = _coerce_scalar(value)
    return data


def _load_frontmatter(
    fm_text: str | None, label: str, logger: logging.Logger | None
) -> tuple[dict[str, Any], bool]:
    """Parse frontmatter; return ``(data, warning)``.

    Missing or malformed frontmatter yields ``{}`` and a warning flag instead
    of an exception, so a bad note never blocks the indexing run.
    """
    if fm_text is None:
        _warn(logger, "journal: missing YAML frontmatter in %s; indexing anyway", label)
        return {}, True
    try:
        import yaml  # optional at runtime — the fallback below is sufficient
    except ImportError:
        return _simple_yaml(fm_text), False
    try:
        data = yaml.safe_load(fm_text)
    except Exception as exc:  # malformed YAML must never block indexing
        _warn(logger, "journal: invalid frontmatter in %s: %s", label, exc)
        return {}, True
    if data is None:
        return {}, False
    if not isinstance(data, dict):
        _warn(logger, "journal: frontmatter in %s is not a mapping; ignoring", label)
        return {}, True
    return data, False


def _read_stable(path: Path) -> tuple[bytes, int] | None:
    """Read a note once, retrying a file observed mid-write once (§10.16)."""
    before = path.stat().st_mtime_ns
    raw = path.read_bytes()
    after = path.stat().st_mtime_ns
    if after != before:
        raw = path.read_bytes()
        after = path.stat().st_mtime_ns
        if after != before:
            return None
    return raw, after


def _title(frontmatter: dict[str, Any], body: str, entry_date: str) -> str:
    title = frontmatter.get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    for line in body.splitlines():
        match = _HEADING_RE.match(line)
        if match and match.group(1).strip():
            return match.group(1).strip()
    return entry_date


def _display(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


def _default_summary_lines(conn: sqlite3.Connection, entry_date: str) -> list[str]:
    """Compose summary bullets from the journal index and journal measurements."""
    lines: list[str] = []
    row = conn.execute(
        "SELECT title, word_count, frontmatter_json FROM journal_index "
        "WHERE entry_date = ? AND deleted_at IS NULL",
        (entry_date,),
    ).fetchone()
    if row is None:
        lines.append("- Journal: no entry indexed for this date")
    else:
        lines.append(f"- Journal: {row[0]} ({row[1]} words)")
        try:
            frontmatter = json.loads(row[2] or "{}")
        except (TypeError, ValueError):
            frontmatter = {}
        if isinstance(frontmatter, dict):
            for key in ("wins", "gratitude", "highlight"):
                if key in frontmatter:
                    lines.append(f"- {key.capitalize()}: {_display(frontmatter[key])}")

    measurements = conn.execute(
        "SELECT kind, value_num, unit FROM measurements "
        "WHERE recorded_date = ? AND source = 'journal' AND deleted_at IS NULL "
        "ORDER BY kind",
        (entry_date,),
    ).fetchall()
    if not measurements:
        lines.append("- Measurements: none")
    for kind, value, unit in measurements:
        suffix = f" {unit}" if unit else ""
        lines.append(f"- {kind}: {value}{suffix}")
    return lines


def index_journal(
    conn: sqlite3.Connection, journal_dir: Path, *, logger: logging.Logger | None = None
) -> dict[str, int]:
    """Index changed journal notes and tombstone files that disappeared.

    The returned counters are ``scanned``, ``indexed`` (new or resurrected),
    ``updated``, ``skipped`` (unchanged/unreadable), ``tombstoned``,
    ``measurements_upserted`` and ``warnings``. Paths are stored relative to
    ``journal_dir`` so a vault can be moved without invalidating the index.
    """
    vault = Path(journal_dir)
    stats = {
        "scanned": 0,
        "indexed": 0,
        "updated": 0,
        "skipped": 0,
        "tombstoned": 0,
        "measurements_upserted": 0,
        "warnings": 0,
    }
    if not vault.is_dir():
        _warn(logger, "journal: directory %s does not exist; nothing to index", vault)
        return stats

    notes = _journal_files(vault)
    stats["scanned"] = len(notes)
    seen_paths: set[str] = set()
    now = utcnow()

    with conn:
        for entry_date, path, rel in notes:
            seen_paths.add(rel)
            try:
                content = _read_stable(path)
            except OSError as exc:
                _warn(logger, "journal: cannot read %s: %s", rel, exc)
                stats["warnings"] += 1
                stats["skipped"] += 1
                continue
            if content is None:
                stats["skipped"] += 1
                continue
            raw, mtime_ns = content
            content_hash = hashlib.sha256(raw).hexdigest()

            row = conn.execute(
                "SELECT id, mtime_ns, content_hash, deleted_at FROM journal_index "
                "WHERE entry_date = ? OR path = ? LIMIT 1",
                (entry_date, rel),
            ).fetchone()
            if (
                row is not None
                and row[1] == mtime_ns
                and row[2] == content_hash
                and row[3] is None
            ):
                stats["skipped"] += 1
                continue

            text = raw.decode("utf-8", errors="replace")
            fm_text, body = _extract_frontmatter(text)
            frontmatter, fm_warning = _load_frontmatter(fm_text, rel, logger)
            if fm_warning:
                stats["warnings"] += 1
            title = _title(frontmatter, body, entry_date)
            word_count = len(body.split())
            frontmatter_json = json.dumps(
                frontmatter, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
            )

            if row is None:
                conn.execute(
                    "INSERT INTO journal_index "
                    "(path, entry_date, title, content_hash, word_count, frontmatter_json, "
                    " mtime_ns, indexed_at, deleted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL)",
                    (rel, entry_date, title, content_hash, word_count, frontmatter_json,
                     mtime_ns, now),
                )
                stats["indexed"] += 1
            else:
                conn.execute(
                    "UPDATE journal_index SET path = ?, title = ?, content_hash = ?, "
                    "word_count = ?, frontmatter_json = ?, mtime_ns = ?, indexed_at = ?, "
                    "deleted_at = NULL WHERE id = ?",
                    (rel, title, content_hash, word_count, frontmatter_json,
                     mtime_ns, now, row[0]),
                )
                if row[3] is None:
                    stats["updated"] += 1
                else:
                    stats["indexed"] += 1

            for kind, unit in _MEASUREMENT_UNITS.items():
                if kind not in frontmatter:
                    continue
                value = frontmatter[kind]
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    _warn(logger, "journal: ignoring non-numeric %s in %s", kind, rel)
                    stats["warnings"] += 1
                    continue
                if not math.isfinite(value):
                    _warn(logger, "journal: ignoring non-finite %s in %s", kind, rel)
                    stats["warnings"] += 1
                    continue
                external_id = f"journal:{entry_date}:{kind}"
                existing = conn.execute(
                    "SELECT id FROM measurements WHERE external_id = ? OR "
                    "(kind = ? AND recorded_date = ? AND source = 'journal') LIMIT 1",
                    (external_id, kind, entry_date),
                ).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT INTO measurements "
                        "(kind, value_num, unit, recorded_date, source, external_id, "
                        " meta_json, deleted_at) VALUES (?, ?, ?, ?, 'journal', ?, '{}', NULL)",
                        (kind, float(value), unit, entry_date, external_id),
                    )
                else:
                    conn.execute(
                        "UPDATE measurements SET value_num = ?, unit = ?, recorded_date = ?, "
                        "source = 'journal', external_id = ?, deleted_at = NULL WHERE id = ?",
                        (float(value), unit, entry_date, external_id, existing[0]),
                    )
                stats["measurements_upserted"] += 1

        stale = conn.execute(
            "SELECT id, path FROM journal_index WHERE deleted_at IS NULL"
        ).fetchall()
        for row_id, path in stale:
            if path not in seen_paths:
                conn.execute(
                    "UPDATE journal_index SET deleted_at = ? WHERE id = ?", (now, row_id)
                )
                stats["tombstoned"] += 1
    return stats


def write_system_summary(
    conn: sqlite3.Connection,
    write_dir: Path,
    entry_date: str,
    *,
    lines: list[str] | None = None,
) -> Path:
    """Write an app-owned ``{entry_date}.md`` summary under ``write_dir`` only.

    A strict resolved-path guard plus ISO-date validation rejects ``..`` and
    absolute-path escapes. User-owned journal files are never touched.
    """
    if not _is_entry_date(entry_date):
        raise ValueError(f"entry_date must be YYYY-MM-DD, got {entry_date!r}")
    base = Path(write_dir).resolve()
    target = (base / f"{entry_date}.md").resolve()
    if target.parent != base or target.name != f"{entry_date}.md":
        raise ValueError(f"summary path escapes write_dir: {write_dir!r}")

    summary_lines = list(lines) if lines is not None else _default_summary_lines(conn, entry_date)
    content = "\n".join(
        [
            "---",
            f"generated_at: {utcnow()}",
            f"date: {entry_date}",
            "kind: system_summary",
            "---",
            "",
            f"# System summary — {entry_date}",
            "",
            f"[[{entry_date}]]",
            "",
            *summary_lines,
            "",
        ]
    )
    if target.exists() and "kind: system_summary" not in target.read_text(
        encoding="utf-8", errors="replace"
    )[:256]:
        raise ValueError(f"refusing to overwrite a non-system file: {target}")

    base.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def journal_status(conn: sqlite3.Connection, journal_dir: Path, write_dir: Path) -> dict[str, Any]:
    """Status for ``GET /system/vault/status`` (design/10 §10.18)."""
    counts = conn.execute(
        "SELECT COUNT(*) FROM journal_index WHERE deleted_at IS NULL"
    ).fetchone()
    last = conn.execute("SELECT MAX(indexed_at) FROM journal_index").fetchone()
    indexed = {
        row[0]: (row[1], row[2])
        for row in conn.execute(
            "SELECT path, mtime_ns, content_hash FROM journal_index WHERE deleted_at IS NULL"
        )
    }

    pending = 0
    vault = Path(journal_dir)
    if vault.is_dir():
        for _, path, rel in _journal_files(vault):
            try:
                content = _read_stable(path)
            except OSError:
                pending += 1
                continue
            if content is None:
                pending += 1
                continue
            raw, mtime_ns = content
            known = indexed.get(rel)
            if (
                known is None
                or known[0] != mtime_ns
                or known[1] != hashlib.sha256(raw).hexdigest()
            ):
                pending += 1

    return {
        "indexed_entries": int(counts[0]) if counts else 0,
        "last_indexed_at": last[0] if last else None,
        "pending_changes": pending,
        "write_dir_exists": bool(write_dir and Path(write_dir).is_dir()),
    }
