"""Attachments blueprint — storage for PDFs, SVGs and images (design/05 §5.5).

Contract (the drag-drop upload target for Phase 5):

- ``POST /attachments`` — ``multipart/form-data`` with the required ``file``
  field. Stores the file under ``<vault>/attachments/`` and returns 201::

      {"name", "size", "sha256", "content_type", "url", "created_at"}

  Validation: a missing field or empty filename is a 400 ``validation_error``;
  the extension must be one of :data:`ALLOWED_EXTENSIONS`; an empty file is a
  400; a payload larger than :data:`MAX_ATTACHMENT_BYTES` is a 413
  ``payload_too_large``; a filename that sanitizes to nothing is a 400.
- ``GET /attachments`` — 200 ``{"attachments": [...]}`` sorted by name, read
  from the attachments directory. A missing directory is an empty list, never
  an error.
- ``GET /attachments/<path:name>`` — streams the stored file with its real
  mimetype (``as_attachment=False``); 404 when absent.

Storage (design/04 §4.7): the root is ``ACADEMIC_API_VAULT_ROOT`` when set,
else ``~/Vault/AcademicOS``; files live in its ``attachments/`` subdirectory.
Filenames are reduced to a safe basename — directory separators (``/`` and
``\\``), NUL/control characters and ``.``/``..`` are neutralized — and a
collision gets a ``-1``, ``-2``, ... suffix instead of overwriting. Listing
and download only touch regular files that resolve *inside* the attachments
root: a symlink pointing out of it is skipped (list) or 404 (download).
"""

from __future__ import annotations

import hashlib
import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from flask import Blueprint, request, send_file
from werkzeug.datastructures import FileStorage

from app.errors import ApiError, NotFoundError, ValidationProblem, error_response

attachments_bp = Blueprint("attachments", __name__)

#: Maximum accepted attachment size (25 MiB). A module constant so tests can
#: monkeypatch it to a tiny value without building a 25 MiB payload.
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024

#: Extensions the drag-drop UI may upload (design/05 §5.5).
ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {".pdf", ".svg", ".png", ".jpg", ".jpeg", ".webp"}
)

#: Upper bound on collision suffixes before the upload gives up.
_MAX_COLLISION_SUFFIX = 10_000

#: Hash chunk size for listing stored files (never loads a whole file twice).
_HASH_CHUNK_BYTES = 64 * 1024


@attachments_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


# ---------------------------------------------------------------------------
# Storage location and naming
# ---------------------------------------------------------------------------


def _vault_root() -> Path:
    """Root of the user's vault subtree (design/04 — ``~/Vault/AcademicOS/``)."""
    override = os.environ.get("ACADEMIC_API_VAULT_ROOT")
    if override:
        return Path(override).expanduser()
    return Path.home() / "Vault" / "AcademicOS"


def _attachments_root() -> Path:
    """Directory all attachments live in (created on upload)."""
    return _vault_root() / "attachments"


def _sanitize_filename(raw: str) -> str:
    """Reduce an upload filename to a safe basename.

    Backslashes are treated as separators (Windows-style traversal), so
    ``..\\..\\evil.pdf`` and ``../../evil.pdf`` both become ``evil.pdf``.
    Control characters are dropped and ``.``/``..`` are rejected.
    """
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch >= " " and ch != "\x7f")
    name = name.strip()
    if name in ("", ".", ".."):
        return ""
    return name


def _requested_name(raw: str) -> str:
    """Validate a URL-decoded path segment as a stored basename.

    Anything that would need sanitizing (subdirectories, backslashes,
    control characters, leading/trailing whitespace) cannot name a stored
    attachment — the upload path only ever stores sanitized basenames.
    """
    name = _sanitize_filename(raw)
    if not name or name != raw:
        raise NotFoundError(f"attachment {raw!r} not found")
    return name


def _split_name(name: str) -> tuple[str, str]:
    """Split a filename into ``(stem, suffix)`` for collision suffixes."""
    path = Path(name)
    return path.stem, path.suffix


def _attachment_url(name: str) -> str:
    """Public URL of a stored attachment (name percent-encoded)."""
    return f"/api/v1/attachments/{quote(name, safe='')}"


def _content_type(name: str) -> str:
    """Mimetype from the filename extension, with a binary fallback."""
    guessed, _ = mimetypes.guess_type(name)
    return guessed or "application/octet-stream"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_HASH_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utcnow() -> str:
    """Current UTC timestamp in ISO-8601 (``...Z``)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _utc_from_timestamp(timestamp: float) -> str:
    """Filesystem mtime as an ISO-8601 UTC string."""
    return (
        datetime.fromtimestamp(timestamp, timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _write_unique(root: Path, name: str, data: bytes) -> Path:
    """Create ``root/name`` exclusively, suffixing ``-1``, ``-2``, ... on collision.

    ``O_EXCL`` makes the create atomic, so two concurrent uploads of the same
    name can never overwrite each other. Only regular files are ever created;
    an existing symlink (even a dangling one) is treated as a collision rather
    than followed.
    """
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    stem, suffix = _split_name(name)

    for attempt in range(_MAX_COLLISION_SUFFIX + 1):
        candidate = name if attempt == 0 else f"{stem}-{attempt}{suffix}"
        path = root / candidate
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        except OSError as exc:
            raise ApiError(
                f"Failed to store attachment: {exc}",
                code="persistence_failed",
                status_code=500,
            ) from exc
        try:
            with os.fdopen(fd, "wb") as handle:
                _ = handle.write(data)
        except OSError as exc:
            try:
                path.unlink()
            except OSError:
                pass
            raise ApiError(
                f"Failed to store attachment: {exc}",
                code="persistence_failed",
                status_code=500,
            ) from exc
        return path

    raise ApiError(
        "Too many attachments with this name",
        code="conflict",
        status_code=409,
    )


def _resolve_attachment(raw_name: str) -> Path:
    """Resolve a download target, guaranteeing it stays inside the root."""
    name = _requested_name(raw_name)
    root = _attachments_root()
    try:
        resolved_root = root.resolve(strict=True)
    except OSError:
        raise NotFoundError(f"attachment {raw_name!r} not found")
    try:
        real = (root / name).resolve(strict=True)
    except (OSError, RuntimeError):
        raise NotFoundError(f"attachment {raw_name!r} not found")
    if not real.is_relative_to(resolved_root) or not real.is_file():
        raise NotFoundError(f"attachment {raw_name!r} not found")
    return real


def _list_attachments(root: Path) -> list[dict[str, object]]:
    """Stored attachments sorted by name; missing directory yields ``[]``.

    Symlinks that resolve outside the root, unreadable files and non-files are
    skipped — the listing never reports something the download would refuse.
    """
    try:
        resolved_root = root.resolve(strict=True)
    except OSError:
        return []

    try:
        entries = sorted(os.scandir(resolved_root), key=lambda entry: entry.name)
    except OSError:
        return []

    attachments: list[dict[str, object]] = []
    for entry in entries:
        try:
            real = Path(entry.path).resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if not real.is_relative_to(resolved_root) or not real.is_file():
            continue
        try:
            stat = real.stat()
            digest = _sha256_file(real)
        except OSError:
            continue
        attachments.append(
            {
                "name": entry.name,
                "size": stat.st_size,
                "sha256": digest,
                "content_type": _content_type(entry.name),
                "url": _attachment_url(entry.name),
                "modified_at": _utc_from_timestamp(stat.st_mtime),
            }
        )
    return attachments


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@attachments_bp.route("/attachments", methods=["POST"])
def upload_attachment():
    """Store one uploaded attachment; 201 with its metadata."""
    if "file" not in request.files:
        raise ValidationProblem("file is required")

    upload: FileStorage = request.files["file"]
    if not upload.filename:
        raise ValidationProblem("filename is required")

    name = _sanitize_filename(upload.filename)
    if not name:
        raise ValidationProblem("filename is invalid")

    extension = Path(name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ValidationProblem(
            f"unsupported file type {extension or '(none)'!r}; allowed: {allowed}"
        )

    # Read at most one byte past the limit: an oversized upload is rejected
    # without ever buffering the whole body in memory.
    data = upload.stream.read(MAX_ATTACHMENT_BYTES + 1)
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ApiError(
            f"attachment exceeds the {MAX_ATTACHMENT_BYTES} byte limit",
            code="payload_too_large",
            status_code=413,
        )
    if not data:
        raise ValidationProblem("file is empty")

    path = _write_unique(_attachments_root(), name, data)
    return {
        "name": path.name,
        "size": len(data),
        "sha256": _sha256_bytes(data),
        "content_type": _content_type(path.name),
        "url": _attachment_url(path.name),
        "created_at": _utcnow(),
    }, 201


@attachments_bp.route("/attachments", methods=["GET"])
def list_attachments():
    """List stored attachments sorted by name; missing directory is empty."""
    return {"attachments": _list_attachments(_attachments_root())}, 200


@attachments_bp.route("/attachments/<path:name>", methods=["GET"])
def download_attachment(name: str):
    """Stream a stored attachment inline with its real mimetype."""
    path = _resolve_attachment(name)
    return send_file(
        path,
        mimetype=_content_type(path.name),
        as_attachment=False,
        download_name=path.name,
    )
