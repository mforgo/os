"""Exports blueprint — data export per design/07 §7.3.

``POST /api/v1/export`` builds a real archive containing the requested
scopes' data plus a ``manifest.json`` (design/07 §7.3.2). Supported scopes:

- ``fsrs``   — canonical JSON of cards.db (decks, notes, cards, card_states,
  reviews_fsrs, siblings, fsrs_params) + a raw SQLite ``.backup`` of cards.db.
- ``grades`` — canonical JSON of grades.db + a raw ``.backup`` of grades.db.
- ``jobs``   — canonical JSON of jobs.db (jobs, job_runs, job_logs) + a raw
  ``.backup`` of jobs.db.
- ``meta``   — canonical JSON of the non-secret ``config`` table + a raw
  ``.backup`` of meta.db.
- ``config`` — non-secret feature flags JSON (never secrets).

Unsupported scopes (e.g. ``vault:academic``) are **recorded as unsupported**
in the manifest under ``unsupported_scopes`` rather than failing the whole
request; they are never silently reported as exported. The manifest's
``scopes`` field lists the effective (supported) scopes.

Archive format deviation: design/07 §7.3.1 specifies ``tar.zst``; the API is
stdlib-only, so this module writes ``tar.gz`` via :mod:`tarfile` (no
``zstandard`` dependency). The manifest records the real bytes of every
member, including itself.

SQLite safety: ``.backup`` copies are produced with the stdlib online backup
API (:meth:`sqlite3.Connection.backup`), never by copying the live file, so
WAL state is handled consistently (design/07 §7.1.2).

Secrets: ``pin`` and ``session_secret`` are never read from config and never
written to any member; ``includes_secrets`` is always ``false``.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import tarfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from flask import Blueprint, request, send_file

from app.errors import ApiError, NotFoundError, error_response

try:
    from app.db import get_db as _get_db
except ImportError:
    _get_db = None

exports_bp = Blueprint("exports", __name__)


def _require_db():
    """Return ``app.db.get_db`` or raise 503 when the db module is absent."""
    if _get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return _get_db

_EXPORTS: dict[str, dict[str, Any]] = {}

#: Scopes this API can export (design/07 §7.3.1). ``vault:*`` is out of scope.
SUPPORTED_SCOPES: tuple[str, ...] = ("fsrs", "grades", "jobs", "meta", "config")

#: Schema versions actually used by the migrations (cards_schema v1,
#: grades_schema v1). The design example shows ``{"fsrs": 2, "grades": 1}``;
#: the real cards.db schema is version 1, so the manifest reports the truth.
SCHEMA_VERSIONS: dict[str, int] = {"fsrs": 1, "grades": 1}

#: Canonical table order per database for the JSON export.
_DB_TABLES: dict[str, tuple[str, ...]] = {
    "cards": (
        "decks",
        "notes",
        "cards",
        "card_states",
        "reviews_fsrs",
        "siblings",
        "fsrs_params",
    ),
    "grades": (
        "courses",
        "assignments",
        "submissions_recodex",
        "sis_grades",
        "sis_attempts",
        "scholarship_periods",
        "scholarship_results",
    ),
    "jobs": ("jobs", "job_runs", "job_logs"),
}

#: Config keys that must never appear in an export (design/06 §6.6).
_SECRET_KEYS = frozenset({"pin", "session_secret", "secret", "password", "token"})


@exports_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


def _utcnow() -> str:
    """Real current UTC timestamp in the manifest format (``...Z``)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical_json_bytes(obj: Any) -> bytes:
    """Deterministic JSON encoding (sorted keys, compact separators)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _table_rows(conn: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    """All rows of ``table`` as dicts; empty list when the table is absent."""
    try:
        cursor = conn.execute(f'SELECT * FROM "{table}"')  # noqa: S608 - fixed table names
    except sqlite3.OperationalError:
        return []
    columns = [desc[0] for desc in cursor.description or []]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _db_json(conn: sqlite3.Connection, tables: tuple[str, ...]) -> bytes:
    """Canonical JSON document of the given tables (design/07 §7.3.1)."""
    document = {table: _table_rows(conn, table) for table in tables}
    return _canonical_json_bytes(document)


def _sqlite_backup_bytes(conn: sqlite3.Connection) -> bytes:
    """Raw SQLite ``.backup`` of ``conn`` via the stdlib online backup API.

    Uses :meth:`sqlite3.Connection.backup` into an in-memory database, then
    serializes it — never copies the live file, so WAL is handled safely
    (design/07 §7.1.2).
    """
    dest = sqlite3.connect(":memory:")
    try:
        conn.backup(dest)
        return dest.serialize()
    finally:
        dest.close()


def _meta_backup_bytes(conn: sqlite3.Connection) -> bytes:
    """Raw ``.backup`` of meta.db with secret config rows removed.

    The raw backup would otherwise carry the ``pin``/``session_secret`` rows
    verbatim; those are deleted from the in-memory copy before serializing so
    no secret value can appear in any archive member.
    """
    dest = sqlite3.connect(":memory:")
    try:
        conn.backup(dest)
        with dest:
            for key in _SECRET_KEYS:
                _ = dest.execute("DELETE FROM config WHERE lower(key) = ?", (key,))
        return dest.serialize()
    finally:
        dest.close()


def _non_secret_config(conn: sqlite3.Connection) -> dict[str, Any]:
    """Non-secret ``config`` rows from meta.db, secrets filtered out."""
    rows = _table_rows(conn, "config")
    result: dict[str, Any] = {}
    for row in rows:
        key = str(row.get("key", ""))
        if key.lower() in _SECRET_KEYS:
            continue
        result[key] = row.get("value")
    return result


def _feature_flags() -> dict[str, Any]:
    """Non-secret feature flags from the app config (never secrets)."""
    try:
        from flask import current_app

        cfg = current_app.config.get("ACADEMIC_API")
    except Exception:  # pragma: no cover - defensive
        cfg = None
    flags: dict[str, Any] = {}
    public = getattr(cfg, "public_flags", None)
    if isinstance(public, dict):
        flags.update(public)
    return flags


def _build_members(scopes: list[str]) -> dict[str, bytes]:
    """Build ``{archive_path: bytes}`` for every supported scope's data."""
    get_db = _require_db()
    members: dict[str, bytes] = {}

    if "fsrs" in scopes:
        cards = get_db("cards")
        members["fsrs/cards.json"] = _db_json(cards, _DB_TABLES["cards"])
        members["fsrs/cards.db.backup"] = _sqlite_backup_bytes(cards)

    if "grades" in scopes:
        grades = get_db("grades")
        members["grades/grades.json"] = _db_json(grades, _DB_TABLES["grades"])
        members["grades/grades.db.backup"] = _sqlite_backup_bytes(grades)

    if "jobs" in scopes:
        jobs = get_db("jobs")
        members["jobs/jobs.json"] = _db_json(jobs, _DB_TABLES["jobs"])
        members["jobs/jobs.db.backup"] = _sqlite_backup_bytes(jobs)

    if "meta" in scopes:
        meta = get_db("meta")
        members["meta/config.json"] = _canonical_json_bytes(_non_secret_config(meta))
        members["meta/meta.db.backup"] = _meta_backup_bytes(meta)

    if "config" in scopes:
        members["config/feature_flags.json"] = _canonical_json_bytes(_feature_flags())

    return members


def _write_archive(
    archive_path: Path,
    members: dict[str, bytes],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    """Write the tar.gz with all members plus a self-consistent manifest.

    Every ``files[]`` entry carries the real ``sha256``/``size`` of the member
    bytes placed in the archive. The one exception is the ``manifest.json``
    self entry: a file cannot contain its own SHA-256 (the digest would have to
    depend on itself), so the self entry stores the digest of the manifest with
    its own ``sha256`` field zeroed — a deterministic, reproducible value that
    is verifiable by re-zeroing the field and re-hashing. The ``size`` of the
    self entry is the real byte length of the archived ``manifest.json``.

    The manifest is serialized with a fixed-width placeholder for the self
    ``sha256`` (64 hex chars) and a digit-count-matched placeholder for the
    self ``size``, so the byte length is invariant; the placeholders are then
    substituted in place. The final ``manifest.json`` member in the archive is
    the patched version.
    """
    file_entries: list[dict[str, Any]] = [
        {"path": path, "size": len(data), "sha256": _sha256_bytes(data)}
        for path, data in sorted(members.items())
    ]

    placeholder_sha = "0" * 64
    file_entries.append({"path": "manifest.json", "size": 0, "sha256": placeholder_sha})
    file_entries.sort(key=lambda e: e["path"])

    manifest_bytes = b""
    for digits in range(1, 12):
        placeholder_size = int("9" * digits)
        file_entries[-1] = {
            "path": "manifest.json",
            "size": placeholder_size,
            "sha256": placeholder_sha,
        }
        manifest["files"] = file_entries
        placeholder_bytes = _canonical_json_bytes(manifest)
        real_size = len(placeholder_bytes)
        if len(str(real_size)) == digits:
            manifest_bytes = placeholder_bytes.replace(
                b'"sha256":"' + placeholder_sha.encode() + b'","size":' + str(placeholder_size).encode(),
                b'"sha256":"' + placeholder_sha.encode() + b'","size":' + str(real_size).encode(),
            )
            break

    self_sha = _sha256_bytes(manifest_bytes)
    manifest_bytes = manifest_bytes.replace(
        b'"sha256":"' + placeholder_sha.encode() + b'","size":' + str(len(manifest_bytes)).encode(),
        b'"sha256":"' + self_sha.encode() + b'","size":' + str(len(manifest_bytes)).encode(),
    )

    final_entries = [e for e in file_entries if e["path"] != "manifest.json"]
    final_entries.append(
        {
            "path": "manifest.json",
            "size": len(manifest_bytes),
            "sha256": self_sha,
        }
    )
    final_entries.sort(key=lambda e: e["path"])
    manifest["files"] = final_entries

    with tarfile.open(archive_path, "w:gz") as tar:
        for path, data in sorted(members.items()):
            info = tarfile.TarInfo(name=path)
            info.size = len(data)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
        info = tarfile.TarInfo(name="manifest.json")
        info.size = len(manifest_bytes)
        info.mtime = 0
        tar.addfile(info, io.BytesIO(manifest_bytes))

    return manifest


def _persist_manifest(manifest: dict[str, Any], archive_path: Path) -> None:
    """Persist the manifest to meta.db ``export_manifests`` when available."""
    try:
        meta = _require_db()("meta")
    except ApiError:  # pragma: no cover - defensive
        return
    checksums = {e["path"]: e["sha256"] for e in manifest["files"]}
    sizes = {e["path"]: e["size"] for e in manifest["files"]}
    try:
        with meta:
            _ = meta.execute(
                """
                INSERT OR REPLACE INTO export_manifests
                    (export_id, created_at, created_by, scopes, files, checksums,
                     sizes, schema_versions, includes_secrets, status,
                     archive_path, size_bytes, sha256)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    manifest["export_id"],
                    manifest["created_at"],
                    manifest["created_by"],
                    json.dumps(manifest["scopes"]),
                    json.dumps(manifest["files"]),
                    json.dumps(checksums),
                    json.dumps(sizes),
                    json.dumps(manifest["schema_versions"]),
                    1 if manifest["includes_secrets"] else 0,
                    "ready",
                    str(archive_path),
                    archive_path.stat().st_size,
                    _sha256_file(archive_path),
                ),
            )
    except sqlite3.OperationalError:
        # export_manifests table absent (older schema) — _EXPORTS still holds it.
        return


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


@exports_bp.route("/export", methods=["POST"])
def create_export():
    _require_db()

    data = request.get_json(silent=True) or {}
    requested = data.get("scopes", [])
    if not isinstance(requested, list):
        raise ApiError("scopes must be a list", code="validation_error", status_code=422)

    effective = [s for s in requested if s in SUPPORTED_SCOPES]
    unsupported = [s for s in requested if s not in SUPPORTED_SCOPES]

    export_id = str(uuid.uuid4())
    exports_dir = Path(os.environ.get("ACADEMIC_API_EXPORTS_DIR", "/tmp/academic-api-exports"))
    exports_dir.mkdir(parents=True, exist_ok=True)
    archive_path = exports_dir / f"{export_id}.tar.gz"

    created_by = "system"
    try:
        from flask import g

        created_by = getattr(g, "user", None) or getattr(g, "user_id", None) or "system"
    except Exception:  # pragma: no cover - defensive
        created_by = "system"

    manifest: dict[str, Any] = {
        "export_id": export_id,
        "created_at": _utcnow(),
        "created_by": created_by,
        "scopes": effective,
        "unsupported_scopes": unsupported,
        "files": [],
        "schema_versions": dict(SCHEMA_VERSIONS),
        "includes_secrets": False,
    }

    try:
        members = _build_members(effective)
        manifest = _write_archive(archive_path, members, manifest)
    except ApiError:
        raise
    except Exception as e:
        raise ApiError(f"Failed to create export: {e}")

    _persist_manifest(manifest, archive_path)

    _EXPORTS[export_id] = {
        "export_id": export_id,
        "archive_path": str(archive_path),
        "manifest": manifest,
    }

    return {"export_id": export_id, "manifest": manifest}, 201


@exports_bp.route("/export/<export_id>", methods=["GET"])
def get_export(export_id: str):
    _require_db()

    if export_id in _EXPORTS:
        exp = _EXPORTS[export_id]
        return send_file(exp["archive_path"], as_attachment=True)
    raise NotFoundError("Export not found")


@exports_bp.route("/export", methods=["GET"])
def list_exports():
    _require_db()

    exports = []
    for exp in _EXPORTS.values():
        exports.append(
            {
                "export_id": exp["export_id"],
                "manifest": exp["manifest"],
            }
        )
    return {"exports": exports}, 200
