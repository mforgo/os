"""Mind domain tests (design/10 Phase E, §10.11)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from flask import Flask

from app.db import get_db
from app.errors import ValidationProblem
from app.mind import service


@pytest.fixture(autouse=True)
def _app_context(app: Flask):
    with app.app_context():
        yield


def _life() -> Any:
    return get_db("life")


def _seed_journal(day: str = "2026-11-17", *, mood: int = 4) -> None:
    conn = _life()
    front = {"mood": mood, "energy": 3, "wins": ["shipped"], "gratitude": ["sun"], "tags": ["work"]}
    conn.execute(
        "INSERT OR REPLACE INTO journal_index "
        "(path, entry_date, title, word_count, frontmatter_json, mtime_ns) "
        "VALUES (?, ?, ?, ?, ?, 1)",
        (f"Journal/2026/{day}.md", day, "A good day", 120,
         json.dumps(front, ensure_ascii=False)),
    )
    conn.commit()


# --- Journal ----------------------------------------------------------------

def test_journal_entries_parse_frontmatter(app: Flask) -> None:
    _seed_journal()
    _seed_journal("2026-11-16", mood=2)
    entries = service.journal_entries(_life(), from_="2026-11-16", to="2026-11-17")
    assert [row["date"] for row in entries] == ["2026-11-17", "2026-11-16"]
    assert entries[0]["mood"] == 4
    assert entries[0]["wins"] == ["shipped"]
    assert entries[0]["word_count"] == 120


def test_journal_day_reads_vault_content_with_path_guard(app: Flask, tmp_path: Path) -> None:
    _seed_journal()
    note = tmp_path / "Journal" / "2026" / "2026-11-17.md"
    note.parent.mkdir(parents=True)
    note.write_text("---\nmood: 4\n---\nHello vault.\n", encoding="utf-8")

    day = service.journal_day(_life(), "2026-11-17", journal_dir=tmp_path)
    assert day["written"] is True
    assert "Hello vault." in (day["content"] or "")
    assert day["frontmatter"]["mood"] == 4

    # A path that escapes the journal root must never leak file content.
    conn = _life()
    conn.execute(
        "UPDATE journal_index SET path = ? WHERE entry_date = ?",
        ("../../etc/passwd", "2026-11-17"),
    )
    conn.commit()
    escaped = service.journal_day(_life(), "2026-11-17", journal_dir=tmp_path)
    assert escaped["content"] is None
    assert escaped["written"] is True  # metadata still visible


def test_journal_day_missing(app: Flask) -> None:
    view = service.journal_day(_life(), "2026-11-01")
    assert view["written"] is False and view["content"] is None


def test_reindex_uses_existing_indexer(app: Flask, tmp_path: Path) -> None:
    result = service.reindex_journal(_life(), journal_dir=tmp_path)
    assert result["scanned"] == 0
    assert "indexed" in result
    assert isinstance(result["removed"], int) and isinstance(result["warnings"], list)
    with pytest.raises(ValidationProblem):
        service.reindex_journal(_life(), journal_dir=None)


# --- Reading ----------------------------------------------------------------

def test_reading_lifecycle_and_filters(app: Flask) -> None:
    conn = _life()
    planned = service.create_reading(conn, {
        "kind": "book", "title": "Deep Work", "creator": "Cal Newport",
    })
    assert planned["status"] == "planned" and planned["progress_pct"] is None
    reading = service.update_reading(conn, planned["id"], {
        "status": "reading", "progress_pct": 40,
    })
    assert reading["progress_pct"] == 40
    finished = service.update_reading(conn, planned["id"], {"status": "finished", "rating": 5})
    assert finished["progress_pct"] == 100 and finished["rating"] == 5
    assert finished["finished_on"] is not None  # defaults to today for the weekly review
    service.create_reading(conn, {"kind": "paper", "title": "Attention", "status": "reading"})

    assert len(service.reading_items(conn, status="finished")) == 1
    assert len(service.reading_items(conn, kind="paper")) == 1
    assert len(service.reading_items(conn, q="deep")) == 1
    with pytest.raises(ValidationProblem):
        service.create_reading(conn, {"title": "Bad", "kind": "novel"})


def test_reading_crud(app: Flask) -> None:
    conn = _life()
    row = service.create_reading(conn, {"title": "Notes", "meta": {"shelf": 2}})
    assert row["meta"]["shelf"] == 2
    assert service.delete_reading(conn, row["id"]) is None
    assert service.reading_items(conn) == []


# --- Learning ---------------------------------------------------------------

def test_learning_track_with_soft_deck_reference(app: Flask) -> None:
    conn = _life()
    cards = get_db("cards")
    cards.execute("INSERT INTO decks (id, name) VALUES (7, 'Angličtina')")
    cards.commit()
    names = {7: "Angličtina"}

    track = service.create_learning(conn, {
        "name": "English B2", "domain": "language", "deck_id": 7,
        "status": "active", "target_date": "2026-12-31",
    }, deck_names=names)
    assert track["deck_name"] == "Angličtina"
    assert track["deck_id"] == 7

    listed = service.learning_tracks(conn, domain="language", deck_names=names)
    assert listed[0]["name"] == "English B2"
    updated = service.update_learning(conn, track["id"], {"status": "paused"}, deck_names=names)
    assert updated["status"] == "paused" and updated["deck_name"] == "Angličtina"

    service.delete_learning(conn, track["id"])
    assert service.learning_tracks(conn) == []


def test_learning_validation(app: Flask) -> None:
    with pytest.raises(ValidationProblem):
        service.create_learning(_life(), {"name": "X", "domain": "cooking"})


# --- HTTP gating ------------------------------------------------------------

def test_mind_endpoints_and_disabled_module(app: Flask, tmp_path: Path) -> None:
    client = app.test_client()
    created = client.post("/api/v1/mind/reading", json={"title": "HTTP book"})
    assert created.status_code == 201
    item_id = created.get_json()["id"]
    assert client.get("/api/v1/mind/reading").get_json()["items"][0]["title"] == "HTTP book"
    assert client.patch(f"/api/v1/mind/reading/{item_id}", json={"progress_pct": 20}).status_code == 200
    assert client.get("/api/v1/mind/journal/2026-11-17").get_json()["written"] is False

    app.config["ACADEMIC_API"] = replace(app.config["ACADEMIC_API"], journal_dir=tmp_path)
    assert client.post("/api/v1/mind/journal/reindex").status_code == 200

    meta = get_db("meta")
    meta.execute("UPDATE modules SET enabled = 0 WHERE name = 'mind'")
    meta.commit()
    assert client.get("/api/v1/mind/reading").status_code == 404
    meta.execute("UPDATE modules SET enabled = 1 WHERE name = 'mind'")
    meta.commit()
