"""Tests for the data export blueprint (design/07 §7.3).

Covers: real archive contents for the ``fsrs`` scope, non-empty archive with a
real ``created_at``, manifest ``files[]`` sha256/size consistency (including the
self-referential ``manifest.json`` entry), secret exclusion, and handling of an
unsupported scope (``vault:academic`` recorded as unsupported, not exported).
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import AppConfig
from app.db import get_db, init_db

# A distinctive value that must never leak into any export member.
_SECRET_PIN = "PIN-SECRET-9f3a1c-DO-NOT-EXPORT"
_SECRET_SESSION = "SESSION-SECRET-7b2e4d-DO-NOT-EXPORT"


@pytest.fixture
def export_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Flask:
    """App rooted in tmp_path with exports dir also under tmp_path."""
    monkeypatch.setenv("ACADEMIC_API_EXPORTS_DIR", str(tmp_path / "exports"))
    application = create_app(AppConfig.test_config(tmp_path))
    application.config["TESTING"] = True
    init_db(application)
    return application


@pytest.fixture
def export_client(export_app: Flask) -> FlaskClient:
    return export_app.test_client()


def _seed_fsrs(app: Flask) -> None:
    """Insert a known deck/note/card/review into cards.db."""
    with app.app_context():
        conn = get_db("cards")
        with conn:
            _ = conn.execute("INSERT INTO decks (id, name) VALUES (1, 'Export Deck')")
            _ = conn.execute(
                "INSERT INTO notes (id, model_id, flds, sfld, tags) "
                "VALUES (1, 1, 'front\\x1fback', 'front', 'tag1')"
            )
            _ = conn.execute(
                "INSERT INTO cards (id, note_id, deck_id, ord, due) VALUES (1, 1, 1, 0, 100)"
            )
            _ = conn.execute(
                "INSERT INTO card_states "
                "(card_id, difficulty, stability, state, lapses, reps, last_review) "
                "VALUES (1, 5.0, 10.0, 2, 0, 3, 1700000000)"
            )
            _ = conn.execute(
                "INSERT INTO reviews_fsrs "
                "(id, card_id, review_time, delta_t, rating, review_state, duration_ms) "
                "VALUES (1, 1, 1700000000000, 1.5, 3, 2, 4200)"
            )


def _seed_secret_config(app: Flask) -> None:
    """Insert a distinctive secret into meta.db config (must be filtered)."""
    with app.app_context():
        conn = get_db("meta")
        with conn:
            _ = conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES ('pin', ?)",
                (_SECRET_PIN,),
            )
            _ = conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES ('session_secret', ?)",
                (_SECRET_SESSION,),
            )
            _ = conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES ('feature_x', 'on')"
            )


def _extract_members(archive_bytes: bytes) -> dict[str, bytes]:
    members: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            extracted = tar.extractfile(member)
            assert extracted is not None
            members[member.name] = extracted.read()
    return members


def _create_export(client: FlaskClient, scopes: list[str]) -> Any:
    resp = client.post("/api/v1/export", json={"scopes": scopes})
    assert resp.status_code == 201, resp.get_data(as_text=True)
    body = resp.get_json()
    assert body is not None
    return body


def _download(client: FlaskClient, export_id: str) -> bytes:
    resp = client.get(f"/api/v1/export/{export_id}")
    assert resp.status_code == 200
    return resp.data


def test_fsrs_export_contains_data(export_app: Flask, export_client: FlaskClient) -> None:
    """(i) fsrs export contains expected members and the known review row."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    members = _extract_members(_download(export_client, body["export_id"]))

    assert "fsrs/cards.json" in members
    assert "fsrs/cards.db.backup" in members
    assert "manifest.json" in members

    cards_json = json.loads(members["fsrs/cards.json"])
    assert cards_json["decks"][0]["name"] == "Export Deck"
    assert cards_json["reviews_fsrs"][0]["rating"] == 3
    assert cards_json["reviews_fsrs"][0]["duration_ms"] == 4200

    # The raw .backup is a real SQLite database containing the review row.
    import sqlite3
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        _ = Path(tmp.name).write_bytes(members["fsrs/cards.db.backup"])
        backup = sqlite3.connect(tmp.name)
        try:
            row = backup.execute("SELECT rating FROM reviews_fsrs WHERE id = 1").fetchone()
            assert row is not None and row[0] == 3
        finally:
            backup.close()


def test_archive_non_empty_and_real_timestamp(
    export_app: Flask, export_client: FlaskClient
) -> None:
    """(ii) archive is non-empty and created_at is a real current timestamp."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    archive = _download(export_client, body["export_id"])

    # More than a bare tar header (empty gz tar is ~100 bytes).
    assert len(archive) > 200

    created_at = body["manifest"]["created_at"]
    assert created_at != "2026-10-20T00:00:00Z"
    assert created_at.endswith("Z")
    parsed = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    assert abs((now - parsed).total_seconds()) < 300


def test_manifest_hashes_match_members(export_app: Flask, export_client: FlaskClient) -> None:
    """(iii) every manifest files[] sha256/size matches extracted member bytes.

    For every non-self member the entry is the real digest of the member bytes.
    For ``manifest.json`` itself a file cannot contain its own digest, so the
    self entry stores the digest of the manifest with its own ``sha256`` field
    zeroed (documented in ``_write_archive``); that is verified here.
    """
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    members = _extract_members(_download(export_client, body["export_id"]))
    manifest = body["manifest"]

    listed_paths = {entry["path"] for entry in manifest["files"]}
    assert listed_paths == set(members)
    assert "manifest.json" in listed_paths

    for entry in manifest["files"]:
        data = members[entry["path"]]
        assert entry["size"] == len(data), entry["path"]
        if entry["path"] == "manifest.json":
            continue
        assert entry["sha256"] == hashlib.sha256(data).hexdigest(), entry["path"]

    inner = json.loads(members["manifest.json"])
    assert inner["files"] == manifest["files"]

    self_entry = next(e for e in inner["files"] if e["path"] == "manifest.json")
    assert self_entry["size"] == len(members["manifest.json"])
    zeroed = dict(inner)
    zeroed["files"] = [
        {**e, "sha256": "0" * 64} if e["path"] == "manifest.json" else e
        for e in inner["files"]
    ]
    zeroed_bytes = json.dumps(
        zeroed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert self_entry["sha256"] == hashlib.sha256(zeroed_bytes).hexdigest()


def test_no_secrets_in_export(export_app: Flask, export_client: FlaskClient) -> None:
    """(iv) includes_secrets false and no secret value appears in any member."""
    _seed_secret_config(export_app)
    body = _create_export(export_client, ["meta", "config"])
    assert body["manifest"]["includes_secrets"] is False

    members = _extract_members(_download(export_client, body["export_id"]))
    for name, data in members.items():
        assert _SECRET_PIN.encode() not in data, name
        assert _SECRET_SESSION.encode() not in data, name

    # Non-secret config is still present.
    meta_config = json.loads(members["meta/config.json"])
    assert meta_config.get("feature_x") == "on"
    assert "pin" not in meta_config
    assert "session_secret" not in meta_config


def test_unsupported_scope_recorded(export_app: Flask, export_client: FlaskClient) -> None:
    """(v) vault:academic is recorded as unsupported, not silently exported."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs", "vault:academic"])
    manifest = body["manifest"]

    assert manifest["scopes"] == ["fsrs"]
    assert manifest["unsupported_scopes"] == ["vault:academic"]

    members = _extract_members(_download(export_client, body["export_id"]))
    assert not any(name.startswith("vault") for name in members)


def test_list_and_get_export(export_app: Flask, export_client: FlaskClient) -> None:
    """Route shapes: POST returns 201, GET lists, GET/<id> downloads."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])

    listing = export_client.get("/api/v1/export")
    assert listing.status_code == 200
    ids = {e["export_id"] for e in listing.get_json()["exports"]}
    assert body["export_id"] in ids

    download = export_client.get(f"/api/v1/export/{body['export_id']}")
    assert download.status_code == 200
    assert download.data[:2] == b"\x1f\x8b"  # gzip magic

    missing = export_client.get("/api/v1/export/does-not-exist")
    assert missing.status_code == 404
