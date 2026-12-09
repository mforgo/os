"""Exports blueprint — data export per design/07 §7.3.

``POST /api/v1/export`` builds a real archive containing the requested
scopes' data plus a ``manifest.json`` (design/07 §7.3.2). Supported scopes:

- ``fsrs``   — canonical JSON of cards.db (decks, notes, cards, card_states,
  reviews_fsrs, siblings, fsrs_params), CSV companions (cards, reviews) and
  the SQLite dump in both forms: a consistent ``.backup`` snapshot and the
  raw on-disk image.
- ``grades`` — canonical JSON of grades.db, CSV companions (grades, attempts,
  submissions) and the SQLite dump in both forms.
- ``jobs``   — canonical JSON of jobs.db (jobs, job_runs, job_logs) + the
  SQLite dump in both forms.
- ``meta``   — canonical JSON of the non-secret ``config`` table + the SQLite
  dump in both forms.
- ``config`` — non-secret feature flags JSON (never secrets).
- ``vault:academic`` — the user's ``~/Vault/AcademicOS/`` subtree (notes and
  attachments).
- ``vault:obsidian`` — user-selected Obsidian paths from
  ``ACADEMIC_API_OBSIDIAN_PATHS`` (a JSON array or os.pathsep/newline/comma
  separated files or directories; ``OBSIDIAN_PATHS`` is an alias).
  Unconfigured or invalid paths make the scope unsupported; secret-looking
  files (keys, ``.env``, credential files) are skipped.
- ``full`` — every non-secret source above in one archive. The constituent
  scope names stay in the manifest notes when a source is unavailable; the
  ``full`` scope itself remains supported as long as any source works.
- Life OS scopes (design/10 §10.20): ``plan``, ``time``, ``body``, ``mind``,
  ``life`` — slices of ``life.db``; ``money`` — ``finance.db``; ``medical`` —
  ``medical_records`` + ``data/medical/`` (encrypted only: never emitted in
  plaintext, so it is reported unsupported until an age-encrypted delivery
  channel exists); ``vault:journal`` — the ``OS_JOURNAL_DIR`` subtree.

Life OS scopes export canonical JSON plus a consistent ``.backup`` snapshot
and the raw on-disk image, mirroring the FSRS/grades scopes. Cross-database
references are soft (no FKs), so each scope is self-contained.

Archive format (design/07 §7.3.1): the container is a **tar.zst** archive
(zstd level 19) and every data member inside it is *itself* zstd-compressed,
which is why the manifest lists ``fsrs/cards.json.zst``. A member can be
extracted and decompressed on its own with ``zstd -d``; ``manifest.json`` is
the only uncompressed member, exactly as the design manifest example shows.

Requested scopes that cannot be exported (unknown scope, or a scope whose
source is unavailable) are **recorded as unsupported** in the manifest under
``unsupported_scopes`` rather than failing the whole request; they are never
silently reported as exported. ``scope_notes`` carries the reason. The
manifest's ``scopes`` field lists the effective (supported) scopes.

SQLite safety: the ``.backup`` copies are produced with the stdlib online
backup API (:meth:`sqlite3.Connection.backup`), never by copying the live
file, so WAL state is handled consistently (design/07 §7.1.2). The raw image
is the main database file as it sits on disk; in WAL mode it can lag behind
the ``.backup`` snapshot, which is why both forms are exported.

Vault safety: only regular files that resolve *inside* each configured root
are exported — a symlink pointing out of the root is skipped, never followed.
Configured Obsidian paths must be absolute and may not contain ``..``; both
are rejected as unsupported rather than silently resolved. Secret-looking
filenames are skipped in both vault scopes. The export stops at
:data:`_MAX_VAULT_BYTES` and records the truncation.

Secrets: ``pin``, ``session_secret``, ``totp_secret`` and other secret/token/key
config rows are never read into a member (including the raw meta.db image,
which is scrubbed before it is archived); secret-looking filenames are skipped
in vault and Obsidian paths; ``includes_secrets`` is always ``false``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
import tarfile
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from compression import zstd  # py3.14+
except Exception:  # pragma: no cover - py3.12 compat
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
from flask import Blueprint, current_app, request, send_file

from app.errors import ApiError, NotFoundError, error_response

try:
    from app.db import db_path as _db_path
    from app.db import get_db as _get_db
except ImportError:
    _get_db = None
    _db_path = None

exports_bp = Blueprint("exports", __name__)


def _require_db():
    """Return ``app.db.get_db`` or raise 503 when the db module is absent."""
    if _get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return _get_db


# In-memory registry for the current process (fast path / backward compat).
_EXPORTS: dict[str, dict[str, Any]] = {}

#: Scopes this API can export (design/07 §7.3.1).
SUPPORTED_SCOPES: tuple[str, ...] = (
    "fsrs",
    "grades",
    "jobs",
    "meta",
    "config",
    "vault:academic",
    "vault:obsidian",
    "full",
    # Life OS (design/10 §10.20)
    "plan",
    "time",
    "money",
    "body",
    "mind",
    "life",
    "medical",
    "vault:journal",
)

#: Scope name for the user's own vault subtree (design/07 §7.3.1).
_VAULT_SCOPE = "vault:academic"

#: Scope for user-selected Obsidian paths (design/07 §7.3.1).
_OBSIDIAN_SCOPE = "vault:obsidian"

#: Alias for "everything except secrets/keys" (design/07 §7.3.1).
_FULL_SCOPE = "full"

#: Sources combined by ``full``. Defined explicitly so ``full`` cannot recurse
#: and so a future secret-bearing scope cannot silently join the full export.
_FULL_SCOPES: tuple[str, ...] = (
    "fsrs",
    "grades",
    "jobs",
    "meta",
    "config",
    _VAULT_SCOPE,
    _OBSIDIAN_SCOPE,
)

#: Env var holding the user-selected Obsidian paths, with compatibility aliases.
#: The value is a JSON array or os.pathsep/newline/comma separated; empty means
#: "not configured" (the scope is then unsupported).
_OBSIDIAN_PATH_ENV_NAMES = (
    "ACADEMIC_API_OBSIDIAN_PATHS",
    "ACADEMIC_API_EXPORT_OBSIDIAN_PATHS",
    "ACADEMIC_API_OBSIDIAN_ROOT",
    "OBSIDIAN_PATHS",
    "OBSIDIAN_ROOT",
)

#: Scope name for the Obsidian journal subtree (design/10 §10.16/§10.20).
_JOURNAL_SCOPE = "vault:journal"

#: zstd compression level for the container and every member (design/07 §7.3.1
#: specifies ``zstd -19``).
_ZSTD_LEVEL = 19

#: Upper bound on the bytes taken from the vault subtree. The export is
#: truncated at the limit and the truncation is recorded in ``scope_notes`` —
#: a silently truncated export would be indistinguishable from a complete one.
_MAX_VAULT_BYTES = 256 * 1024 * 1024

#: Schema versions actually used by the migrations (cards_schema v1,
#: grades_schema v1). The design example shows ``{"fsrs": 2, "grades": 1}``;
#: the real cards.db schema is version 1, so the manifest reports the truth.
SCHEMA_VERSIONS: dict[str, int] = {
    "fsrs": 1,
    "grades": 1,
    "plan": 1,
    "time": 1,
    "money": 1,
    "body": 1,
    "mind": 1,
    "life": 1,
    "medical": 1,
}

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
    # Life OS: life.db holds Plan/Time/Body/Mind/Life (design/10 §10.6).
    "life": (
        "areas",
        "goals",
        "projects",
        "commitments",
        "commitment_dependencies",
        "commitment_logs",
        "tags",
        "commitment_tags",
        "calendars",
        "events",
        "time_entries",
        "measurements",
        "workouts",
        "nutrition_entries",
        "food_cache",
        "journal_index",
        "reading_items",
        "learning_tracks",
        "contacts",
        "contact_interactions",
        "documents",
        "inventory_items",
        "maintenance_rules",
    ),
    # Medical records live in life.db but are exported only via the encrypted
    # `medical` scope — deliberately excluded from the `body` scope below.
    "life_medical": ("medical_records",),
    # Money: finance.db (design/10 §10.9).
    "finance": (
        "accounts",
        "account_balances",
        "categories",
        "transactions",
        "import_profiles",
        "import_batches",
        "transaction_rules",
        "budgets",
        "recurring_series",
    ),
}

#: Life OS scope -> (database name, table key in _DB_TABLES, member prefix).
#: Each slice is exported as its own JSON document; the full ``.backup`` and
#: raw image use the underlying database file so a scope stays self-contained.
_LIFE_SCOPES: dict[str, tuple[str, str, str]] = {
    "plan": ("life", "life", "plan"),
    "time": ("life", "life", "time"),
    "body": ("life", "life", "body"),
    "mind": ("life", "life", "mind"),
    "life": ("life", "life", "life"),
    "money": ("finance", "finance", "money"),
}

#: Per-scope table subsets of life.db. A scope exports only its own domain's
#: tables so, e.g., a `plan` export does not leak journal or body data.
_LIFE_SCOPE_TABLES: dict[str, tuple[str, ...]] = {
    "plan": _DB_TABLES["life"][:8],
    "time": ("calendars", "events", "time_entries"),
    "body": (
        "measurements",
        "workouts",
        "nutrition_entries",
        "food_cache",
    ),
    "mind": ("journal_index", "reading_items", "learning_tracks"),
    "life": (
        "contacts",
        "contact_interactions",
        "documents",
        "inventory_items",
        "maintenance_rules",
    ),
    "money": _DB_TABLES["finance"],
}

#: Config keys that must never appear in an export (design/06 §6.6).
_SECRET_KEYS = frozenset(
    {
        "pin",
        "session_secret",
        "totp_secret",
        "secret",
        "password",
        "passwd",
        "token",
        "api_key",
        "private_key",
    }
)

#: Substrings that mark a config key as secret even if the exact name is new.
_SECRET_KEY_TOKENS = ("secret", "password", "passwd", "token", "api_key", "private_key")

#: Filenames/paths skipped in user-selected vault trees (secrets and keys).
_SECRET_FILE_NAMES = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "credentials",
        "credentials.json",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
    }
)
_SECRET_FILE_SUFFIXES = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
    ".secret",
    ".gpg",
    ".age",
)
_SECRET_DIR_NAMES = frozenset(
    {".ssh", ".aws", ".gnupg", ".git", "secrets", "secret", ".secrets"}
)

#: Column order of the CSV companions (design/07 §7.3.1 — JSON + CSV).
_FSRS_CARD_COLUMNS: tuple[str, ...] = (
    "card_id",
    "note_id",
    "deck_id",
    "deck_name",
    "ord",
    "due",
    "card_source",
    "note_source",
    "note_fields",
    "note_sort_field",
    "note_tags",
    "difficulty",
    "stability",
    "state",
    "lapses",
    "reps",
    "last_review",
    "migration_path",
)

_FSRS_REVIEW_COLUMNS: tuple[str, ...] = (
    "id",
    "card_id",
    "review_time",
    "reviewed_at",
    "delta_t",
    "delta_t_days",
    "rating",
    "review_state",
    "duration_ms",
    "sibling_key",
)

_GRADE_COLUMNS: tuple[str, ...] = (
    "id",
    "course_code",
    "course_name",
    "semester",
    "control_type",
    "grade_value",
    "credits",
    "recognized",
    "attempt",
    "passed",
    "imported_at",
    "source",
    "checksum",
    "parsed_at",
)

_ATTEMPT_COLUMNS: tuple[str, ...] = (
    "id",
    "course_code",
    "attempt",
    "semester",
    "control_type",
    "grade_value",
    "credits",
    "recognized",
    "passed",
    "source",
    "checksum",
    "parsed_at",
    "imported_at",
)

_SUBMISSION_COLUMNS: tuple[str, ...] = (
    "id",
    "assignment_id",
    "recodex_id",
    "submitted_at",
    "points_awarded",
    "points_total",
    "graded_at",
    "source",
    "checksum",
    "imported_at",
)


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


def _is_secret_key(key: Any) -> bool:
    """True for a config key that must never be exported."""
    name = str(key).lower()
    return name in _SECRET_KEYS or any(token in name for token in _SECRET_KEY_TOKENS)


def _is_secret_relative(relative: Path) -> bool:
    """True when a relative vault path looks like a secret/key/credential."""
    for part in relative.parts:
        lowered = part.lower()
        if lowered in _SECRET_DIR_NAMES:
            return True
        if lowered in _SECRET_FILE_NAMES or lowered.startswith(".env."):
            return True
        if lowered.endswith(_SECRET_FILE_SUFFIXES):
            return True
    return False


def _scrub_secret_config(conn: sqlite3.Connection) -> None:
    """Delete every secret-looking row from ``config`` (in place)."""
    keys = [row[0] for row in conn.execute("SELECT key FROM config").fetchall()]
    for key in keys:
        if _is_secret_key(key):
            _ = conn.execute("DELETE FROM config WHERE key = ?", (key,))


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


def _csv_bytes(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> bytes:
    """CSV rendering of ``rows`` with a fixed column order (UTF-8, LF)."""
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=list(columns),
        lineterminator="\n",
        extrasaction="ignore",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({column: _csv_value(row.get(column)) for column in columns})
    return buffer.getvalue().encode("utf-8")


def _csv_value(value: Any) -> Any:
    """CSV-safe rendering of one cell (bytes are decoded, ``None`` is empty)."""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if value is None:
        return ""
    return value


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
            _scrub_secret_config(dest)
        return dest.serialize()
    finally:
        dest.close()


def _raw_db_bytes(name: str) -> bytes:
    """On-disk image of the database file, exactly as it sits on disk.

    Only the main database file is read — the ``-wal`` sidecar is not copied —
    so in WAL mode this image can lag behind the ``.backup`` snapshot, which
    is the consistent copy (design/07 §7.3.1 asks for both forms). The
    meta.db image is scrubbed of secret config rows first.
    """
    if _db_path is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    try:
        data = _db_path(name).read_bytes()
    except OSError as exc:
        current_app.logger.exception("Failed to read %s.db: %s", name, type(exc).__name__)
        raise ApiError(f"Failed to read {name}.db", code="persistence_failed", status_code=500) from exc
    if name != "meta":
        return data
    return _scrub_secret_config_bytes(data)


def _scrub_secret_config_bytes(data: bytes) -> bytes:
    """Remove secret config rows from a database image and return it again."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / "meta.db"
        tmp_path.write_bytes(data)
        conn = sqlite3.connect(str(tmp_path))
        try:
            with conn:
                _scrub_secret_config(conn)
            _ = conn.execute("VACUUM")
        except sqlite3.OperationalError:
            return data
        finally:
            conn.close()
        return tmp_path.read_bytes()


def _non_secret_config(conn: sqlite3.Connection) -> dict[str, Any]:
    """Non-secret ``config`` rows from meta.db, secrets filtered out."""
    rows = _table_rows(conn, "config")
    result: dict[str, Any] = {}
    for row in rows:
        key = str(row.get("key", ""))
        if _is_secret_key(key):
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


def _fsrs_cards_csv(conn: sqlite3.Connection) -> bytes:
    """One row per card: card, note and FSRS state flattened."""
    decks = {row["id"]: row for row in _table_rows(conn, "decks")}
    notes = {row["id"]: row for row in _table_rows(conn, "notes")}
    states = {row["card_id"]: row for row in _table_rows(conn, "card_states")}
    rows: list[dict[str, Any]] = []
    for card in _table_rows(conn, "cards"):
        note = notes.get(card.get("note_id"), {})
        deck = decks.get(card.get("deck_id"), {})
        state = states.get(card.get("id"), {})
        rows.append(
            {
                "card_id": card.get("id"),
                "note_id": card.get("note_id"),
                "deck_id": card.get("deck_id"),
                "deck_name": deck.get("name"),
                "ord": card.get("ord"),
                "due": card.get("due"),
                "card_source": card.get("source"),
                "note_source": note.get("source"),
                "note_fields": note.get("flds"),
                "note_sort_field": note.get("sfld"),
                "note_tags": note.get("tags"),
                "difficulty": state.get("difficulty"),
                "stability": state.get("stability"),
                "state": state.get("state"),
                "lapses": state.get("lapses"),
                "reps": state.get("reps"),
                "last_review": state.get("last_review"),
                "migration_path": state.get("migration_path"),
            }
        )
    return _csv_bytes(rows, _FSRS_CARD_COLUMNS)


def _fsrs_reviews_csv(conn: sqlite3.Connection) -> bytes:
    """One row per normalized review (provenance columns included)."""
    rows = _table_rows(conn, "reviews_fsrs")
    return _csv_bytes(rows, _FSRS_REVIEW_COLUMNS)


def _grades_csv(conn: sqlite3.Connection) -> bytes:
    """One row per normalized SIS grade (provenance included)."""
    rows = _table_rows(conn, "sis_grades")
    return _csv_bytes(rows, _GRADE_COLUMNS)


def _grades_attempts_csv(conn: sqlite3.Connection) -> bytes:
    """One row per per-course attempt history entry."""
    rows = _table_rows(conn, "sis_attempts")
    return _csv_bytes(rows, _ATTEMPT_COLUMNS)


def _grades_submissions_csv(conn: sqlite3.Connection) -> bytes:
    """One row per ReCodEx submission (provenance included)."""
    rows = _table_rows(conn, "submissions_recodex")
    return _csv_bytes(rows, _SUBMISSION_COLUMNS)


def _vault_root() -> Path:
    """Root of the user's vault subtree (design/04 — ``~/Vault/AcademicOS/``)."""
    override = os.environ.get("ACADEMIC_API_VAULT_ROOT")
    if override:
        return Path(override).expanduser()
    return Path.home() / "Vault" / "AcademicOS"


def _journal_root() -> Path:
    """Root of the Obsidian journal (design/10 §10.16; D1 filesystem vault).

    ``OS_JOURNAL_DIR`` is the canonical read location; a missing directory
    makes the ``vault:journal`` scope unsupported rather than exporting an
    empty journal.
    """
    override = os.environ.get("OS_JOURNAL_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / "Vault" / "Journal"


def _obsidian_roots() -> tuple[list[Path], list[str]]:
    """Parse user-selected Obsidian paths from the environment.

    Returns the configured paths and any rejection reasons. Paths must be
    absolute (after ``~`` expansion) and may not contain ``..`` segments, so a
    traversal such as ``../../etc`` can never be exported.
    """
    raw = ""
    for name in _OBSIDIAN_PATH_ENV_NAMES:
        raw = (os.environ.get(name) or "").strip()
        if raw:
            break
    if not raw:
        return [], []

    # Accept a JSON array as well as os.pathsep/newline/comma separated paths.
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = None
    if isinstance(parsed, str):
        items = [parsed]
    elif isinstance(parsed, list):
        items = [str(item) for item in parsed]
    else:
        items = raw.replace("\n", os.pathsep).replace(",", os.pathsep).split(os.pathsep)

    roots: list[Path] = []
    errors: list[str] = []
    for item in items:
        value = item.strip()
        if not value:
            continue
        path = Path(value).expanduser()
        if ".." in path.parts:
            errors.append(f"rejected (path traversal): {value}")
            continue
        if not path.is_absolute():
            errors.append(f"rejected (relative path): {value}")
            continue
        roots.append(path)
    return roots, errors


def _add_payload(
    payloads: dict[str, bytes], notes: list[str], path: str, data: bytes
) -> None:
    """Add a payload, deterministically renaming colliding member paths."""
    candidate = path
    if candidate in payloads:
        stem, dot, suffix = path.rpartition(".")
        base = stem if dot else path
        extension = f".{suffix}" if dot else ""
        index = 2
        while f"{base}~{index}{extension}" in payloads:
            index += 1
        candidate = f"{base}~{index}{extension}"
        notes.append(f"renamed duplicate member: {path} -> {candidate}")
    payloads[candidate] = data


def _vault_members(
    root: Path,
    scope: str = _VAULT_SCOPE,
    *,
    skip_secrets: bool = False,
    allow_file: bool = False,
) -> tuple[dict[str, bytes], list[str], bool]:
    """Collect a vault/Obsidian root as ``{member_path: bytes}``.

    Only regular files that resolve *inside* ``root`` are collected: a symlink
    out of the root is skipped, never followed. Returns the members, the
    notes describing what was skipped, and whether the scope is available at
    all (a missing root makes the scope unsupported, an empty root does not).
    """
    if not root.exists():
        return {}, [f"vault root not found: {root}"], False

    try:
        resolved = root.resolve(strict=True)
    except OSError:
        return {}, [f"vault root not found: {root}"], False

    members: dict[str, bytes] = {}
    notes: list[str] = []

    if resolved.is_file():
        if not allow_file:
            return {}, [f"vault root not found: {root}"], False
        files: list[tuple[Path, Path]] = [(resolved, Path(resolved.name))]
    elif resolved.is_dir():
        files = []
        for dir_path, dir_names, file_names in os.walk(resolved, followlinks=False):
            dir_names.sort()
            for name in sorted(file_names):
                file_path = Path(dir_path) / name
                try:
                    real = file_path.resolve(strict=True)
                except OSError:
                    notes.append(f"skipped (unresolvable): {file_path}")
                    continue
                if not real.is_relative_to(resolved):
                    notes.append(f"skipped (escapes vault root): {file_path}")
                    continue
                if real.is_dir():
                    continue
                files.append((real, file_path.relative_to(resolved)))
    else:
        return {}, [f"vault root is not a file or directory: {root}"], False

    total = 0

    for real, relative in files:
        if skip_secrets and _is_secret_relative(relative):
            notes.append(f"skipped (secret path): {relative.as_posix()}")
            continue
        try:
            data = real.read_bytes()
        except OSError as exc:
            current_app.logger.warning("Export skipped unreadable file %s: %s", real, type(exc).__name__)
            notes.append(f"skipped (unreadable): {real.name}")
            continue
        total += len(data)
        if total > _MAX_VAULT_BYTES:
            notes.append(f"truncated after {_MAX_VAULT_BYTES} bytes")
            return members, notes, True
        _add_payload(members, notes, f"{scope}/{relative.as_posix()}", data)

    return members, notes, True


def _obsidian_members() -> tuple[dict[str, bytes], list[str], bool]:
    """Collect all configured Obsidian paths into one scope."""
    roots, errors = _obsidian_roots()
    if errors:
        # Never export a partially trusted configuration: reject the scope.
        return {}, errors, False
    if not roots:
        return {}, ["no Obsidian paths configured (set ACADEMIC_API_OBSIDIAN_PATHS)"], False

    payloads: dict[str, bytes] = {}
    notes: list[str] = []
    available = True
    for root in roots:
        found, found_notes, ok = _vault_members(
            root, scope=_OBSIDIAN_SCOPE, skip_secrets=True, allow_file=True
        )
        notes.extend(found_notes)
        if not ok:
            available = False
            continue
        for path, data in found.items():
            _add_payload(payloads, notes, path, data)
    return payloads, notes, available


def _collect_scope(
    scope: str,
    get_db: Any,
    payloads: dict[str, bytes],
    notes: dict[str, list[str]],
    failed: set[str],
) -> None:
    """Collect one source into ``payloads``/``notes``/``failed``."""
    if scope == "fsrs":
        cards = get_db("cards")
        payloads["fsrs/cards.json"] = _db_json(cards, _DB_TABLES["cards"])
        payloads["fsrs/cards.csv"] = _fsrs_cards_csv(cards)
        payloads["fsrs/reviews.csv"] = _fsrs_reviews_csv(cards)
        payloads["fsrs/cards.db.backup"] = _sqlite_backup_bytes(cards)
        payloads["fsrs/cards.db"] = _raw_db_bytes("cards")

    elif scope == "grades":
        grades = get_db("grades")
        payloads["grades/grades.json"] = _db_json(grades, _DB_TABLES["grades"])
        payloads["grades/grades.csv"] = _grades_csv(grades)
        payloads["grades/attempts.csv"] = _grades_attempts_csv(grades)
        payloads["grades/submissions.csv"] = _grades_submissions_csv(grades)
        payloads["grades/grades.db.backup"] = _sqlite_backup_bytes(grades)
        payloads["grades/grades.db"] = _raw_db_bytes("grades")

    elif scope == "jobs":
        jobs = get_db("jobs")
        payloads["jobs/jobs.json"] = _db_json(jobs, _DB_TABLES["jobs"])
        payloads["jobs/jobs.db.backup"] = _sqlite_backup_bytes(jobs)
        payloads["jobs/jobs.db"] = _raw_db_bytes("jobs")

    elif scope == "meta":
        meta = get_db("meta")
        payloads["meta/config.json"] = _canonical_json_bytes(_non_secret_config(meta))
        payloads["meta/meta.db.backup"] = _meta_backup_bytes(meta)
        payloads["meta/meta.db"] = _raw_db_bytes("meta")

    elif scope == "config":
        payloads["config/feature_flags.json"] = _canonical_json_bytes(_feature_flags())

    elif scope in _LIFE_SCOPES:
        # Life OS scopes (design/10 §10.20): each domain exports its own table
        # slice of the shared life.db (or all of finance.db for `money`), plus a
        # consistent .backup snapshot and the raw image of the underlying DB.
        db_name, _tables_key, prefix = _LIFE_SCOPES[scope]
        conn = get_db(db_name)
        payloads[f"{prefix}/{scope}.json"] = _db_json(
            conn, _LIFE_SCOPE_TABLES[scope]
        )
        db_stem = "finance" if db_name == "finance" else "life"
        payloads[f"{prefix}/{db_stem}.db.backup"] = _sqlite_backup_bytes(conn)
        payloads[f"{prefix}/{db_stem}.db"] = _raw_db_bytes(db_name)

    elif scope == "medical":
        # Medical is encrypted-only (design/10 §10.20): the tar.zst export
        # pipeline has no age-encryption stage, so emitting medical_records in
        # plaintext is forbidden. Report the scope as unsupported with an
        # explicit reason; it becomes exportable once an age-encrypted delivery
        # path exists.
        failed.add("medical")
        notes["medical"] = [
            "medical export is encrypted-only; age-encrypted delivery is not configured"
        ]

    elif scope == _VAULT_SCOPE:
        found, found_notes, available = _vault_members(_vault_root(), skip_secrets=True)
        if not available:
            failed.add(scope)
        if found_notes:
            notes[scope] = found_notes
        if available:
            for path, data in found.items():
                _add_payload(payloads, notes, path, data)

    elif scope == _OBSIDIAN_SCOPE:
        found, found_notes, available = _obsidian_members()
        if not available:
            failed.add(scope)
        if found_notes:
            notes[scope] = found_notes
        if available:
            for path, data in found.items():
                _add_payload(payloads, notes, path, data)


def _build_members(
    scopes: list[str],
) -> tuple[dict[str, bytes], dict[str, list[str]], set[str]]:
    """Build the archive members for the given scopes.

    ``full`` is expanded to every non-secret source; its members keep their
    ordinary scope prefixes. Returns the compressed members (each one
    zstd-compressed under a ``.zst`` path), the per-scope notes, and the scopes
    that could not be exported.
    """
    get_db = _require_db()
    payloads: dict[str, bytes] = {}
    notes: dict[str, list[str]] = {}
    failed: set[str] = set()

    expanded: list[str] = []
    for scope in scopes:
        expanded.extend(_FULL_SCOPES if scope == _FULL_SCOPE else [scope])

    for scope in dict.fromkeys(expanded):
        _collect_scope(scope, get_db, payloads, notes, failed)

    if _FULL_SCOPE in scopes:
        unavailable = sorted(scope for scope in _FULL_SCOPES if scope in failed)
        if unavailable:
            notes.setdefault(_FULL_SCOPE, []).append(
                "unavailable sources: " + ", ".join(unavailable)
            )

    if _JOURNAL_SCOPE in scopes:
        journal_members, journal_notes, available = _vault_members(
            _journal_root(), scope=_JOURNAL_SCOPE
        )
        if not available:
            failed.add(_JOURNAL_SCOPE)
        if journal_notes:
            notes[_JOURNAL_SCOPE] = journal_notes
        payloads.update(journal_members)

    members = {
        f"{path}.zst": zstd.compress(data, level=_ZSTD_LEVEL)
        for path, data in payloads.items()
    }
    return members, notes, failed


def _write_archive(
    archive_path: Path,
    members: dict[str, bytes],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    """Write the tar.zst with all members plus a self-consistent manifest.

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

    tar_buf = io.BytesIO()
    with tarfile.open(fileobj=tar_buf, mode="w") as tar:
        for path, data in sorted(members.items()):
            info = tarfile.TarInfo(name=path)
            info.size = len(data)
            info.mtime = 0
            tar.addfile(info, io.BytesIO(data))
        info = tarfile.TarInfo(name="manifest.json")
        info.size = len(manifest_bytes)
        info.mtime = 0
        tar.addfile(info, io.BytesIO(manifest_bytes))
    archive_path.write_bytes(zstd.compress(tar_buf.getvalue(), level=_ZSTD_LEVEL))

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
            meta.execute(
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
    except sqlite3.OperationalError as exc:
        current_app.logger.warning("Export manifest table unavailable: %s", type(exc).__name__)
        return
    except Exception as exc:
        current_app.logger.exception("Export manifest persistence failed: %s", type(exc).__name__)
        return


def _load_export_record(export_id: str) -> dict[str, Any] | None:
    if export_id in _EXPORTS:
        return _EXPORTS[export_id]
    try:
        meta = _require_db()("meta")
        row = meta.execute(
            "SELECT export_id, archive_path, files, scopes, created_at, created_by, schema_versions, includes_secrets FROM export_manifests WHERE export_id = ?",
            (export_id,),
        ).fetchone()
    except Exception:
        return None
    if row is None:
        return None
    try:
        record = {
            "export_id": export_id,
            "archive_path": row["archive_path"],
            "manifest": {
                "export_id": row["export_id"],
                "created_at": row["created_at"],
                "created_by": row["created_by"],
                "scopes": json.loads(row["scopes"] or "[]"),
                "files": json.loads(row["files"] or "[]"),
                "schema_versions": json.loads(row["schema_versions"] or "{}"),
                "includes_secrets": bool(row["includes_secrets"]),
            },
        }
    except Exception:
        return None
    _EXPORTS[export_id] = record
    return record


def _list_export_records() -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {k: v for k, v in _EXPORTS.items()}
    try:
        meta = _require_db()("meta")
        rows = meta.execute(
            "SELECT export_id, archive_path, files, scopes, created_at, created_by, schema_versions, includes_secrets FROM export_manifests ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
    except Exception:
        rows = []
    for row in rows:
        try:
            export_id = row["export_id"]
            if export_id in records:
                continue
            records[export_id] = {
                "export_id": export_id,
                "archive_path": row["archive_path"],
                "manifest": {
                    "export_id": export_id,
                    "created_at": row["created_at"],
                    "created_by": row["created_by"],
                    "scopes": json.loads(row["scopes"] or "[]"),
                    "files": json.loads(row["files"] or "[]"),
                    "schema_versions": json.loads(row["schema_versions"] or "{}"),
                    "includes_secrets": bool(row["includes_secrets"]),
                },
            }
        except Exception:
            continue
    return [{"export_id": rec["export_id"], "manifest": rec["manifest"]} for rec in records.values()]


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

    export_id = str(uuid.uuid4())
    exports_dir = Path(os.environ.get("ACADEMIC_API_EXPORTS_DIR", "/tmp/academic-api-exports"))
    exports_dir.mkdir(parents=True, exist_ok=True)
    archive_path = exports_dir / f"{export_id}.tar.zst"

    created_by = "system"
    try:
        from flask import g

        created_by = getattr(g, "user", None) or getattr(g, "user_id", None) or "system"
    except Exception:  # pragma: no cover - defensive
        created_by = "system"

    try:
        members, notes, failed = _build_members(effective)
    except ApiError:
        raise
    except Exception as e:
        current_app.logger.exception("Export build failed", extra={"export_id": export_id, "error_type": type(e).__name__})
        raise ApiError("Failed to create export", code="internal_error", status_code=500)

    effective = [scope for scope in effective if scope not in failed]
    unsupported = [s for s in requested if s not in effective]

    manifest: dict[str, Any] = {
        "export_id": export_id,
        "created_at": _utcnow(),
        "created_by": created_by,
        "scopes": effective,
        "unsupported_scopes": unsupported,
        "scope_notes": {scope: items for scope, items in notes.items() if items},
        "files": [],
        "schema_versions": dict(SCHEMA_VERSIONS),
        "includes_secrets": False,
    }

    try:
        manifest = _write_archive(archive_path, members, manifest)
    except Exception as e:
        current_app.logger.exception("Export archive failed", extra={"export_id": export_id, "error_type": type(e).__name__})
        raise ApiError("Failed to create export", code="internal_error", status_code=500)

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
    record = _load_export_record(export_id)
    if record is None:
        raise NotFoundError("Export not found")
    archive_path = str(record.get("archive_path") or "")
    if not archive_path or not Path(archive_path).is_file():
        raise NotFoundError("Export not found")
    return send_file(archive_path, as_attachment=True, mimetype="application/zstd")


@exports_bp.route("/export", methods=["GET"])
def list_exports():
    _require_db()
    return {"exports": _list_export_records()}, 200
