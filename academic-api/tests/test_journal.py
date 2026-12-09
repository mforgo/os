"""Journal indexer tests (design/10 §10.16): idempotency, safety, summaries."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pytest

from app.journal import index_journal, journal_status, write_system_summary
from app.migrations import apply_migrations


@pytest.fixture
def life_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    apply_migrations(conn, "life")
    yield conn
    conn.close()


def _note(path: Path, frontmatter: dict[str, str] | None = None, body: str = "") -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["---"]
    if frontmatter:
        lines.extend(f"{key}: {value}" for key, value in frontmatter.items())
    lines.extend(["---", "", body])
    text = "\n".join(lines) + "\n"
    path.write_text(text, encoding="utf-8")
    return text


def _row(conn: sqlite3.Connection, entry_date: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM journal_index WHERE entry_date = ?", (entry_date,)
    ).fetchone()
    assert row is not None
    return row


def test_indexes_nested_and_flat_layouts(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    journal = tmp_path / "Journal"
    nested = journal / "2026" / "2026-11-17.md"
    flat = journal / "2026-11-16.md"
    _note(nested, {"date": "2026-11-17"}, "# Nested note\nSome words here.")
    _note(flat, {"date": "2026-11-16"}, "# Flat note\nMore words.")

    stats = index_journal(life_conn, journal)
    assert stats["scanned"] == 2
    assert stats["indexed"] == 2
    assert _row(life_conn, "2026-11-17")["path"] == "2026/2026-11-17.md"
    assert _row(life_conn, "2026-11-16")["path"] == "2026-11-16.md"
    assert _row(life_conn, "2026-11-17")["title"] == "Nested note"
    assert _row(life_conn, "2026-11-17")["word_count"] == 6

    # Canonical nested layout wins if the same date is also present flat.
    _note(journal / "2026-11-17.md", {"date": "2026-11-17"}, "# Duplicate")
    index_journal(life_conn, journal)
    assert _row(life_conn, "2026-11-17")["path"] == "2026/2026-11-17.md"


def test_upsert_is_idempotent_and_detects_changes(
    life_conn: sqlite3.Connection, tmp_path: Path
) -> None:
    journal = tmp_path / "Journal"
    note = journal / "2026" / "2026-11-17.md"
    _note(note, {"title": "Original"}, "# Original\nBody.")

    assert index_journal(life_conn, journal)["indexed"] == 1
    second = index_journal(life_conn, journal)
    assert second["skipped"] == 1 and second["updated"] == 0
    assert life_conn.execute("SELECT COUNT(*) FROM journal_index").fetchone()[0] == 1

    first_hash = _row(life_conn, "2026-11-17")["content_hash"]
    text = _note(note, {"title": "Edited"}, "# Edited\nBody changed.")
    mtime = note.stat().st_mtime_ns
    os.utime(note, ns=(mtime + 10_000_000, mtime + 10_000_000))
    third = index_journal(life_conn, journal)
    assert third["updated"] == 1 and third["skipped"] == 0
    row = _row(life_conn, "2026-11-17")
    assert row["title"] == "Edited"
    assert row["content_hash"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert row["content_hash"] != first_hash
    assert life_conn.execute("SELECT COUNT(*) FROM journal_index").fetchone()[0] == 1


def test_bad_or_missing_frontmatter_never_blocks_indexing(
    life_conn: sqlite3.Connection, tmp_path: Path
) -> None:
    journal = tmp_path / "Journal"
    bad = journal / "2026" / "2026-11-15.md"
    bad.parent.mkdir(parents=True)
    bad.write_text("---\nmood: [unclosed\n---\n# Bad frontmatter\nbody", encoding="utf-8")
    missing = journal / "2026" / "2026-11-14.md"
    missing.write_text("# No frontmatter\nbody", encoding="utf-8")

    stats = index_journal(life_conn, journal)
    assert stats["indexed"] == 2
    assert stats["warnings"] >= 2
    for entry_date in ("2026-11-15", "2026-11-14"):
        assert _row(life_conn, entry_date)["frontmatter_json"] == "{}"
    assert _row(life_conn, "2026-11-15")["title"] == "Bad frontmatter"


def test_deleted_file_becomes_tombstone(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    journal = tmp_path / "Journal"
    note = journal / "2026" / "2026-11-17.md"
    _note(note, {"date": "2026-11-17"}, "# Gone soon\nbody")
    assert index_journal(life_conn, journal)["indexed"] == 1

    note.unlink()
    stats = index_journal(life_conn, journal)
    assert stats["tombstoned"] == 1
    assert _row(life_conn, "2026-11-17")["deleted_at"] is not None
    assert journal_status(life_conn, journal, tmp_path / "system")["indexed_entries"] == 0

    # A reappearing note clears the tombstone instead of creating a second row.
    _note(note, {"date": "2026-11-17"}, "# Back again\nbody")
    assert index_journal(life_conn, journal)["indexed"] == 1
    assert _row(life_conn, "2026-11-17")["deleted_at"] is None
    assert life_conn.execute("SELECT COUNT(*) FROM journal_index").fetchone()[0] == 1


def test_measurements_upserted_once_per_day(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    journal = tmp_path / "Journal"
    note = journal / "2026" / "2026-11-17.md"
    frontmatter = {
        "mood": "4",
        "energy": "3",
        "sleep_hours": "7.5",
        "weight_kg": "72.2",
        "wins": "[Shipped Phase A, Wrote tests]",
        "gratitude": "[Coffee]",
        "highlight": "A good day",
    }
    _note(note, frontmatter, "# Daily\nbody")

    first = index_journal(life_conn, journal)
    assert first["measurements_upserted"] == 4
    assert index_journal(life_conn, journal)["measurements_upserted"] == 0

    rows = life_conn.execute(
        "SELECT kind, value_num, source, external_id FROM measurements ORDER BY kind"
    ).fetchall()
    assert [row["kind"] for row in rows] == ["energy", "mood", "sleep_hours", "weight_kg"]
    assert all(row["source"] == "journal" for row in rows)
    assert {row["external_id"] for row in rows} == {
        f"journal:2026-11-17:{kind}" for kind in frontmatter if kind in
        {"mood", "energy", "sleep_hours", "weight_kg"}
    }
    assert dict((row["kind"], row["value_num"]) for row in rows) == {
        "mood": 4.0,
        "energy": 3.0,
        "sleep_hours": 7.5,
        "weight_kg": 72.2,
    }

    stored = json.loads(_row(life_conn, "2026-11-17")["frontmatter_json"])
    assert stored["wins"] == ["Shipped Phase A", "Wrote tests"]
    assert stored["highlight"] == "A good day"
    assert "wins" not in {row["kind"] for row in rows}

    # Changing a value updates the same row; it never inserts a duplicate.
    frontmatter["mood"] = "5"
    _note(note, frontmatter, "# Daily\nbody")
    index_journal(life_conn, journal)
    values = life_conn.execute(
        "SELECT value_num FROM measurements WHERE kind = 'mood' AND recorded_date = '2026-11-17'"
    ).fetchall()
    assert [row[0] for row in values] == [5.0]
    assert life_conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 4


def test_path_guard_rejects_escapes(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    write_dir = tmp_path / "system"
    for escape in ("../escape", "../../etc/passwd", "/tmp/evil", "2026/11/17", ".."):
        with pytest.raises(ValueError):
            write_system_summary(life_conn, write_dir, escape)
    assert not write_dir.exists()
    assert not (tmp_path / "escape.md").exists()


def test_system_summary_only_under_write_dir(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    journal = tmp_path / "Journal"
    note = journal / "2026" / "2026-11-17.md"
    original = _note(note, {"mood": "4"}, "# My note\nprivate body")

    write_dir = tmp_path / "System"
    target = write_system_summary(life_conn, write_dir, "2026-11-17")
    assert target == (write_dir / "2026-11-17.md").resolve()
    text = target.read_text(encoding="utf-8")
    assert "generated_at:" in text
    assert "[[2026-11-17]]" in text
    assert "# System summary — 2026-11-17" in text
    assert "- Journal: no entry indexed" in text

    index_journal(life_conn, journal)
    generated = write_system_summary(life_conn, write_dir, "2026-11-17")
    assert "mood" in generated.read_text(encoding="utf-8")
    assert note.read_text(encoding="utf-8") == original  # user file untouched
    assert not (tmp_path / "2026-11-17.md").exists()
    assert not (journal / "2026" / "_system").exists()

    custom = write_system_summary(life_conn, write_dir, "2026-11-18", lines=["- custom bullet"])
    assert "custom bullet" in custom.read_text(encoding="utf-8")
    assert journal_status(life_conn, journal, write_dir)["write_dir_exists"] is True


def test_status_reports_pending_changes(life_conn: sqlite3.Connection, tmp_path: Path) -> None:
    journal = tmp_path / "Journal"
    write_dir = tmp_path / "System"
    note = journal / "2026" / "2026-11-17.md"
    _note(note, {"date": "2026-11-17"}, "# Status\nbody")

    status = journal_status(life_conn, journal, write_dir)
    assert status == {
        "indexed_entries": 0,
        "last_indexed_at": None,
        "pending_changes": 1,
        "write_dir_exists": False,
    }

    index_journal(life_conn, journal)
    status = journal_status(life_conn, journal, write_dir)
    assert status["indexed_entries"] == 1
    assert status["pending_changes"] == 0
    assert status["last_indexed_at"]

    _note(note, {"date": "2026-11-17"}, "# Status\nchanged body")
    assert journal_status(life_conn, journal, write_dir)["pending_changes"] == 1
