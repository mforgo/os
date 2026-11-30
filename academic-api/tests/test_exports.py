"""Tests for the data export blueprint (design/07 §7.3).

Covers: the tar.zst container and its per-member zstd payloads, real archive
contents for the ``fsrs`` scope, the CSV companions of the ``fsrs``/``grades``
scopes, the ``vault:academic`` scope (including symlink-escape protection),
user-selected ``vault:obsidian`` paths (traversal/missing-path rejection and
secret-file filtering), the combined ``full`` scope, non-empty archive with a
real ``created_at``, manifest ``files[]`` sha256/size consistency (including
the self-referential ``manifest.json`` entry), secret exclusion, and handling
of an unsupported scope.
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
try:
    from compression import zstd
except Exception:
    import subprocess
    import tempfile

    class _ZstdCompat:
        @staticmethod
        def compress(data: bytes, level: int = 3) -> bytes:
            with tempfile.NamedTemporaryFile(delete=False) as src, tempfile.NamedTemporaryFile(delete=False) as dst:
                src.write(data)
                src.flush()
                src_path, dst_path = src.name, dst.name
            try:
                subprocess.run(["zstd", f"-{level}", "-f", "-q", src_path, "-o", dst_path], check=True)
                return Path(dst_path).read_bytes()
            finally:
                Path(src_path).unlink(missing_ok=True)
                Path(dst_path).unlink(missing_ok=True)

        @staticmethod
        def decompress(data: bytes) -> bytes:
            with tempfile.NamedTemporaryFile(delete=False) as src, tempfile.NamedTemporaryFile(delete=False) as dst:
                src.write(data)
                src.flush()
                src_path, dst_path = src.name, dst.name
            try:
                subprocess.run(["zstd", "-d", "-f", "-q", src_path, "-o", dst_path], check=True)
                return Path(dst_path).read_bytes()
            finally:
                Path(src_path).unlink(missing_ok=True)
                Path(dst_path).unlink(missing_ok=True)

    zstd = _ZstdCompat()
from flask import Flask
from flask.testing import FlaskClient

from app import create_app
from app.config import AppConfig
from app.db import get_db, init_db

# A distinctive value that must never leak into any export member.
_SECRET_PIN = "PIN-SECRET-9f3a1c-DO-NOT-EXPORT"
_SECRET_SESSION = "SESSION-SECRET-7b2e4d-DO-NOT-EXPORT"
_SECRET_TOTP = "TOTP-SECRET-1a2b3c-DO-NOT-EXPORT"
_SECRET_API_KEY = "API-KEY-4d5e6f-DO-NOT-EXPORT"

#: zstd frame magic (RFC 8878) — the container is a zstd stream.
_ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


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


def _seed_grades(app: Flask) -> None:
    """Insert a known course, grade and submission into grades.db."""
    with app.app_context():
        conn = get_db("grades")
        with conn:
            _ = conn.execute(
                "INSERT INTO courses (id, code, name, semester) "
                "VALUES (1, 'MATH101', 'Mathematics 1', '2026')"
            )
            _ = conn.execute(
                "INSERT INTO assignments (id, course_id, recodex_id, title) "
                "VALUES (1, 1, 'asg-1', 'Midterm')"
            )
            _ = conn.execute(
                "INSERT INTO sis_grades "
                "(id, course_code, course_name, semester, control_type, grade_value, "
                " credits, recognized, attempt, passed, source, checksum, parsed_at) "
                "VALUES (1, 'MATH101', 'Mathematics 1', '2026', 'exam', 1.5, "
                "6, 1, 1, 1, 'manual', 'sum-1', '2026-01-01T00:00:00Z')"
            )
            _ = conn.execute(
                "INSERT INTO submissions_recodex "
                "(id, assignment_id, recodex_id, submitted_at, points_awarded, points_total) "
                "VALUES (1, 1, 'sub-1', '2026-01-02T10:00:00Z', 8.0, 10.0)"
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
                "INSERT OR REPLACE INTO config (key, value) VALUES ('totp_secret', ?)",
                (_SECRET_TOTP,),
            )
            _ = conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES ('api_key', ?)",
                (_SECRET_API_KEY,),
            )
            _ = conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES ('feature_x', 'on')"
            )


def _extract_members(archive_bytes: bytes) -> dict[str, bytes]:
    """Raw member bytes as stored in the archive (.zst members stay compressed)."""
    members: dict[str, bytes] = {}
    plain = io.BytesIO(zstd.decompress(archive_bytes))
    with tarfile.open(fileobj=plain, mode="r:") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            extracted = tar.extractfile(member)
            assert extracted is not None
            members[member.name] = extracted.read()
    return members


def _payload(members: dict[str, bytes], path: str) -> bytes:
    """Decompressed payload of a member (``.zst`` members are decompressed)."""
    data = members[path]
    if path.endswith(".zst"):
        return zstd.decompress(data)
    return data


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


def _set_obsidian_paths(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    """Clear all Obsidian path env vars, then set the primary one if requested."""
    for name in (
        "ACADEMIC_API_OBSIDIAN_PATHS",
        "ACADEMIC_API_EXPORT_OBSIDIAN_PATHS",
        "ACADEMIC_API_OBSIDIAN_ROOT",
        "OBSIDIAN_PATHS",
        "OBSIDIAN_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)
    if value is not None:
        monkeypatch.setenv("ACADEMIC_API_OBSIDIAN_PATHS", value)


def test_archive_is_tar_zst(export_app: Flask, export_client: FlaskClient) -> None:
    """(i) the container is a zstd stream holding a tar (design/07 §7.3.1)."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    archive = _download(export_client, body["export_id"])

    assert archive[:4] == _ZSTD_MAGIC
    with tarfile.open(fileobj=io.BytesIO(zstd.decompress(archive)), mode="r:") as tar:
        names = {member.name for member in tar.getmembers()}
    assert "manifest.json" in names


def test_every_data_member_is_zstd_compressed(
    export_app: Flask, export_client: FlaskClient
) -> None:
    """(ii) data members are zstd payloads under a ``.zst`` path.

    The design manifest example lists ``fsrs/cards.json.zst``, so the suffix
    is the compression marker; ``manifest.json`` is the only plain member.
    """
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    members = _extract_members(_download(export_client, body["export_id"]))

    for path, data in members.items():
        if path == "manifest.json":
            continue
        assert path.endswith(".zst"), path
        assert data[:4] == _ZSTD_MAGIC, path
        assert zstd.decompress(data) is not None, path

    assert "fsrs/cards.json.zst" in members
    assert "fsrs/cards.db.backup.zst" in members
    assert "fsrs/cards.db.zst" in members


def test_fsrs_export_contains_data(export_app: Flask, export_client: FlaskClient) -> None:
    """(iii) fsrs export contains expected members and the known review row."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    members = _extract_members(_download(export_client, body["export_id"]))

    assert "fsrs/cards.json.zst" in members
    assert "fsrs/cards.db.backup.zst" in members
    assert "manifest.json" in members

    cards_json = json.loads(_payload(members, "fsrs/cards.json.zst"))
    assert cards_json["decks"][0]["name"] == "Export Deck"
    assert cards_json["reviews_fsrs"][0]["rating"] == 3
    assert cards_json["reviews_fsrs"][0]["duration_ms"] == 4200

    # The raw .backup is a real SQLite database containing the review row.
    import sqlite3
    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
        _ = Path(tmp.name).write_bytes(_payload(members, "fsrs/cards.db.backup.zst"))
        backup = sqlite3.connect(tmp.name)
        try:
            row = backup.execute("SELECT rating FROM reviews_fsrs WHERE id = 1").fetchone()
            assert row is not None and row[0] == 3
        finally:
            backup.close()


def test_csv_companions_accompany_json(export_app: Flask, export_client: FlaskClient) -> None:
    """(iv) the fsrs and grades scopes ship JSON *and* CSV (design/07 §7.3.1)."""
    _seed_fsrs(export_app)
    _seed_grades(export_app)
    body = _create_export(export_client, ["fsrs", "grades"])
    members = _extract_members(_download(export_client, body["export_id"]))

    cards_csv = _payload(members, "fsrs/cards.csv.zst").decode("utf-8")
    header, card_row = cards_csv.splitlines()[:2]
    assert header.startswith("card_id,note_id,deck_id,deck_name")
    assert "Export Deck" in card_row
    assert "front" in card_row

    reviews_csv = _payload(members, "fsrs/reviews.csv.zst").decode("utf-8")
    assert reviews_csv.splitlines()[0].startswith("id,card_id,review_time")
    assert "4200" in reviews_csv

    grades_csv = _payload(members, "grades/grades.csv.zst").decode("utf-8")
    assert grades_csv.splitlines()[0].startswith("id,course_code,course_name")
    assert "MATH101" in grades_csv

    submissions_csv = _payload(members, "grades/submissions.csv.zst").decode("utf-8")
    assert "sub-1" in submissions_csv


def test_vault_scope_exports_notes(
    export_app: Flask, export_client: FlaskClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(v) vault:academic exports the vault subtree (notes and attachments)."""
    vault = tmp_path / "Vault" / "AcademicOS"
    (vault / "attachments").mkdir(parents=True)
    (vault / "note.md").write_text("# Study plan\n", encoding="utf-8")
    (vault / "attachments" / "chart.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(vault))

    body = _create_export(export_client, ["vault:academic"])
    assert body["manifest"]["scopes"] == ["vault:academic"]
    assert body["manifest"]["unsupported_scopes"] == []

    members = _extract_members(_download(export_client, body["export_id"]))
    assert "vault:academic/note.md.zst" in members
    assert "vault:academic/attachments/chart.png.zst" in members
    assert _payload(members, "vault:academic/note.md.zst") == b"# Study plan\n"
    assert _payload(members, "vault:academic/attachments/chart.png.zst").startswith(b"\x89PNG")


def test_vault_scope_skips_symlink_escape(
    export_app: Flask, export_client: FlaskClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(vi) a symlink pointing out of the vault is skipped, never followed."""
    vault = tmp_path / "Vault" / "AcademicOS"
    vault.mkdir(parents=True)
    (vault / "note.md").write_text("inside\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("must not be exported\n", encoding="utf-8")
    (vault / "escape.md").symlink_to(outside)
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(vault))

    body = _create_export(export_client, ["vault:academic"])
    members = _extract_members(_download(export_client, body["export_id"]))

    assert "vault:academic/note.md.zst" in members
    assert "vault:academic/escape.md.zst" not in members
    notes = body["manifest"]["scope_notes"]["vault:academic"]
    assert any("escapes vault root" in note for note in notes)


def test_vault_scope_missing_root_is_unsupported(
    export_app: Flask, export_client: FlaskClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(vii) a missing vault root makes the scope unsupported, not silently empty."""
    missing = tmp_path / "no-such-vault"
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(missing))

    body = _create_export(export_client, ["vault:academic"])
    manifest = body["manifest"]

    assert manifest["scopes"] == []
    assert manifest["unsupported_scopes"] == ["vault:academic"]
    assert "vault root not found" in manifest["scope_notes"]["vault:academic"][0]

    members = _extract_members(_download(export_client, body["export_id"]))
    assert not any(name.startswith("vault") for name in members)


def test_archive_non_empty_and_real_timestamp(
    export_app: Flask, export_client: FlaskClient
) -> None:
    """(viii) archive is non-empty and created_at is a real current timestamp."""
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    archive = _download(export_client, body["export_id"])

    # More than a bare tar header (an empty zstd tar is ~100 bytes).
    assert len(archive) > 200

    created_at = body["manifest"]["created_at"]
    assert created_at != "2026-10-20T00:00:00Z"
    assert created_at.endswith("Z")
    parsed = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    assert abs((now - parsed).total_seconds()) < 300


def test_manifest_hashes_match_members(export_app: Flask, export_client: FlaskClient) -> None:
    """(ix) every manifest files[] sha256/size matches extracted member bytes.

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
    """(x) includes_secrets false and no secret value appears in any member."""
    _seed_secret_config(export_app)
    body = _create_export(export_client, ["meta", "config"])
    assert body["manifest"]["includes_secrets"] is False

    members = _extract_members(_download(export_client, body["export_id"]))
    for name, data in members.items():
        payload = _payload(members, name)
        assert _SECRET_PIN.encode() not in payload, name
        assert _SECRET_SESSION.encode() not in payload, name
        assert _SECRET_TOTP.encode() not in payload, name
        assert _SECRET_API_KEY.encode() not in payload, name

    # Non-secret config is still present.
    meta_config = json.loads(_payload(members, "meta/config.json.zst"))
    assert meta_config.get("feature_x") == "on"
    for key in ("pin", "session_secret", "totp_secret", "api_key"):
        assert key not in meta_config


def test_unsupported_scope_recorded(
    export_app: Flask, export_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(xi) an unknown scope is recorded as unsupported, not silently exported."""
    _set_obsidian_paths(monkeypatch, None)
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs", "vault:obsidian"])
    manifest = body["manifest"]

    assert manifest["scopes"] == ["fsrs"]
    assert manifest["unsupported_scopes"] == ["vault:obsidian"]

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
    assert download.data[:4] == _ZSTD_MAGIC

    missing = export_client.get("/api/v1/export/does-not-exist")
    assert missing.status_code == 404


def test_obsidian_scope_exports_selected_paths(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """vault:obsidian exports the user-selected directory and file paths."""
    obsidian = tmp_path / "Obsidian"
    (obsidian / "Projects").mkdir(parents=True)
    (obsidian / "daily").mkdir()
    (obsidian / "Projects" / "p1.md").write_text("project\n", encoding="utf-8")
    (obsidian / "daily" / "d2.md").write_text("daily\n", encoding="utf-8")
    standalone = tmp_path / "standalone.md"
    standalone.write_text("standalone\n", encoding="utf-8")
    _set_obsidian_paths(monkeypatch, f"{obsidian}:{standalone}")

    body = _create_export(export_client, ["vault:obsidian"])
    manifest = body["manifest"]
    assert manifest["scopes"] == ["vault:obsidian"]
    assert manifest["unsupported_scopes"] == []

    members = _extract_members(_download(export_client, body["export_id"]))
    assert _payload(members, "vault:obsidian/Projects/p1.md.zst") == b"project\n"
    assert _payload(members, "vault:obsidian/daily/d2.md.zst") == b"daily\n"
    assert _payload(members, "vault:obsidian/standalone.md.zst") == b"standalone\n"
    assert not any(name.startswith("vault:academic/") for name in members)


def test_obsidian_scope_rejects_path_traversal(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured ``..`` path is rejected; nothing from it is exported."""
    obsidian = tmp_path / "Obsidian"
    obsidian.mkdir()
    (obsidian / "ok.md").write_text("ok\n", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("OUTSIDE-DO-NOT-EXPORT", encoding="utf-8")
    traversal = str(obsidian / ".." / "outside")
    _set_obsidian_paths(monkeypatch, f"{obsidian}:{traversal}")

    body = _create_export(export_client, ["vault:obsidian"])
    manifest = body["manifest"]
    assert manifest["scopes"] == []
    assert manifest["unsupported_scopes"] == ["vault:obsidian"]
    notes = manifest["scope_notes"]["vault:obsidian"]
    assert any("path traversal" in note for note in notes)

    members = _extract_members(_download(export_client, body["export_id"]))
    assert not any("vault:obsidian" in name for name in members)
    for name in members:
        assert b"OUTSIDE-DO-NOT-EXPORT" not in _payload(members, name)


def test_obsidian_scope_missing_path_unsupported(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A configured path that does not exist makes the scope unsupported."""
    missing = tmp_path / "no-such-obsidian-path"
    _set_obsidian_paths(monkeypatch, str(missing))

    body = _create_export(export_client, ["vault:obsidian"])
    manifest = body["manifest"]
    assert manifest["scopes"] == []
    assert manifest["unsupported_scopes"] == ["vault:obsidian"]
    assert any("not found" in note for note in manifest["scope_notes"]["vault:obsidian"])

    members = _extract_members(_download(export_client, body["export_id"]))
    assert not any("vault:obsidian" in name for name in members)


def test_obsidian_scope_unconfigured_unsupported(
    export_app: Flask, export_client: FlaskClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No configured paths means unsupported, never an empty silent success."""
    _set_obsidian_paths(monkeypatch, None)

    body = _create_export(export_client, ["vault:obsidian"])
    manifest = body["manifest"]
    assert manifest["scopes"] == []
    assert manifest["unsupported_scopes"] == ["vault:obsidian"]
    notes = manifest["scope_notes"]["vault:obsidian"]
    assert any("no Obsidian paths configured" in note for note in notes)


def test_obsidian_scope_skips_secrets_and_symlink_escape(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keys, credential files and escaping symlinks never enter the archive."""
    obsidian = tmp_path / "Obsidian"
    (obsidian / "secrets").mkdir(parents=True)
    (obsidian / "note.md").write_text("note\n", encoding="utf-8")
    (obsidian / ".env").write_text("ENV-DO-NOT-EXPORT", encoding="utf-8")
    (obsidian / "id_rsa").write_text("KEY-DO-NOT-EXPORT", encoding="utf-8")
    (obsidian / "cert.pem").write_text("PEM-DO-NOT-EXPORT", encoding="utf-8")
    (obsidian / "secrets" / "token.txt").write_text("TOKEN-DO-NOT-EXPORT", encoding="utf-8")
    outside = tmp_path / "outside.md"
    outside.write_text("OUTSIDE-DO-NOT-EXPORT", encoding="utf-8")
    (obsidian / "escape.md").symlink_to(outside)
    _set_obsidian_paths(monkeypatch, str(obsidian))

    body = _create_export(export_client, ["vault:obsidian"])
    manifest = body["manifest"]
    assert manifest["scopes"] == ["vault:obsidian"]
    members = _extract_members(_download(export_client, body["export_id"]))

    assert "vault:obsidian/note.md.zst" in members
    for name in (".env", "id_rsa", "cert.pem", "secrets/token.txt", "escape.md"):
        assert f"vault:obsidian/{name}.zst" not in members
    for name in members:
        assert b"DO-NOT-EXPORT" not in _payload(members, name)
    notes = manifest["scope_notes"]["vault:obsidian"]
    assert any("secret path" in note for note in notes)
    assert any("escapes vault root" in note for note in notes)


def test_full_scope_combines_everything_without_secrets(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """full combines all sources yet contains no secrets or key files."""
    _seed_fsrs(export_app)
    _seed_grades(export_app)
    _seed_secret_config(export_app)

    vault = tmp_path / "Vault" / "AcademicOS"
    vault.mkdir(parents=True)
    (vault / "academic.md").write_text("academic\n", encoding="utf-8")
    (vault / ".env").write_text("ACADEMIC-ENV-DO-NOT-EXPORT", encoding="utf-8")
    obsidian = tmp_path / "Obsidian"
    obsidian.mkdir()
    (obsidian / "obsidian.md").write_text("obsidian\n", encoding="utf-8")
    (obsidian / ".env").write_text("ENV-DO-NOT-EXPORT", encoding="utf-8")
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(vault))
    _set_obsidian_paths(monkeypatch, str(obsidian))

    body = _create_export(export_client, ["full"])
    manifest = body["manifest"]
    assert manifest["scopes"] == ["full"]
    assert manifest["unsupported_scopes"] == []
    assert manifest["includes_secrets"] is False

    members = _extract_members(_download(export_client, body["export_id"]))
    for path in (
        "fsrs/cards.json.zst",
        "fsrs/cards.csv.zst",
        "grades/grades.json.zst",
        "jobs/jobs.json.zst",
        "meta/config.json.zst",
        "meta/meta.db.backup.zst",
        "config/feature_flags.json.zst",
        "vault:academic/academic.md.zst",
        "vault:obsidian/obsidian.md.zst",
    ):
        assert path in members, path
    assert not any(".env" in name for name in members)
    for name in members:
        payload = _payload(members, name)
        for secret in (
            _SECRET_PIN,
            _SECRET_SESSION,
            _SECRET_TOTP,
            _SECRET_API_KEY,
            "ENV-DO-NOT-EXPORT",
            "ACADEMIC-ENV-DO-NOT-EXPORT",
        ):
            assert secret.encode() not in payload, (name, secret)


def test_full_scope_records_unavailable_sources(
    export_app: Flask,
    export_client: FlaskClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """full still exports available sources and reports the unavailable ones."""
    _seed_fsrs(export_app)
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(tmp_path / "no-such-vault"))
    _set_obsidian_paths(monkeypatch, None)

    body = _create_export(export_client, ["full"])
    manifest = body["manifest"]
    assert manifest["scopes"] == ["full"]
    assert manifest["unsupported_scopes"] == []
    notes = manifest["scope_notes"]["full"]
    assert any(
        "unavailable sources" in note
        and "vault:academic" in note
        and "vault:obsidian" in note
        for note in notes
    )

    members = _extract_members(_download(export_client, body["export_id"]))
    assert "fsrs/cards.json.zst" in members
    assert not any(name.startswith("vault:") for name in members)

def test_export_manifest_survives_memory_clear(export_app: Flask, export_client: FlaskClient) -> None:
    _seed_fsrs(export_app)
    body = _create_export(export_client, ["fsrs"])
    export_id = body["export_id"]
    # simulate process restart / memory loss
    from app.api import exports as exports_mod
    exports_mod._EXPORTS.clear()
    listed = export_client.get("/api/v1/export")
    assert listed.status_code == 200
    ids = [e["export_id"] for e in listed.get_json()["exports"]]
    assert export_id in ids
    dl = export_client.get(f"/api/v1/export/{export_id}")
    assert dl.status_code == 200
