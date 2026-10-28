"""Tests for the attachment resource (app.api.attachments).

Covers upload/list/download round-trip, content hashing, validation
(extension, missing field, empty file, size limit), filename sanitization
and collisions, missing-directory listing, the vault-root override, and
symlink containment.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest

from app.api import attachments as attachments_mod

PDF_BYTES = b"%PDF-1.4\n% academic-api attachment fixture\n"


@pytest.fixture(autouse=True)
def vault_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate every test from the real ``~/Vault/AcademicOS``."""
    root = tmp_path / "vault"
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(root))
    return root


def _upload(api_client, filename: str, data: bytes):
    return api_client.post("/attachments", data={"file": (io.BytesIO(data), filename)})


def test_upload_list_download_round_trip(api_client, vault_root: Path) -> None:
    response = _upload(api_client, "lecture.pdf", PDF_BYTES)
    assert response.status_code == 201

    body = response.get_json()
    assert body["name"] == "lecture.pdf"
    assert body["size"] == len(PDF_BYTES)
    assert body["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert body["content_type"] == "application/pdf"
    assert body["url"] == "/api/v1/attachments/lecture.pdf"
    assert body["created_at"].endswith("Z")

    stored = vault_root / "attachments" / "lecture.pdf"
    assert stored.read_bytes() == PDF_BYTES

    listing = api_client.get("/attachments")
    assert listing.status_code == 200
    items = listing.get_json()["attachments"]
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "lecture.pdf"
    assert item["size"] == len(PDF_BYTES)
    assert item["sha256"] == body["sha256"]
    assert item["content_type"] == "application/pdf"
    assert item["url"] == "/api/v1/attachments/lecture.pdf"
    assert item["modified_at"].endswith("Z")

    download = api_client.get("/attachments/lecture.pdf")
    assert download.status_code == 200
    assert download.data == PDF_BYTES
    assert download.mimetype == "application/pdf"


def test_bad_extension_rejected(api_client, vault_root: Path) -> None:
    response = _upload(api_client, "notes.txt", b"not allowed")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"
    assert not (vault_root / "attachments").exists()


def test_traversal_filename_is_neutralized(api_client, vault_root: Path) -> None:
    response = _upload(api_client, "../../evil.pdf", PDF_BYTES)
    assert response.status_code == 201
    assert response.get_json()["name"] == "evil.pdf"

    attachments_dir = vault_root / "attachments"
    assert (attachments_dir / "evil.pdf").is_file()
    assert not (vault_root / "evil.pdf").exists()
    assert not (vault_root.parent / "evil.pdf").exists()

    download = api_client.get("/attachments/%2e%2e%2f%2e%2e%2fevil.pdf")
    assert download.status_code == 404


def test_collision_produces_a_distinct_file(api_client, vault_root: Path) -> None:
    first = _upload(api_client, "report.pdf", b"first version")
    second = _upload(api_client, "report.pdf", b"second version")
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.get_json()["name"] == "report.pdf"
    assert second.get_json()["name"] == "report-1.pdf"

    attachments_dir = vault_root / "attachments"
    assert (attachments_dir / "report.pdf").read_bytes() == b"first version"
    assert (attachments_dir / "report-1.pdf").read_bytes() == b"second version"


def test_missing_file_field_rejected(api_client) -> None:
    response = api_client.post("/attachments", data={})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_empty_filename_rejected(api_client) -> None:
    response = api_client.post(
        "/attachments", data={"file": (io.BytesIO(PDF_BYTES), "")}
    )
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"


def test_empty_file_rejected(api_client, vault_root: Path) -> None:
    response = _upload(api_client, "empty.pdf", b"")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"
    assert not (vault_root / "attachments").exists()


def test_oversized_payload_rejected(api_client, vault_root: Path, monkeypatch) -> None:
    monkeypatch.setattr(attachments_mod, "MAX_ATTACHMENT_BYTES", 8)
    response = _upload(api_client, "big.pdf", b"x" * 9)
    assert response.status_code == 413
    assert response.get_json()["error"]["code"] == "payload_too_large"
    assert not (vault_root / "attachments").exists()


def test_missing_download_returns_404(api_client) -> None:
    response = api_client.get("/attachments/does-not-exist.pdf")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_list_without_directory_is_empty(api_client, vault_root: Path) -> None:
    assert not (vault_root / "attachments").exists()
    response = api_client.get("/attachments")
    assert response.status_code == 200
    assert response.get_json() == {"attachments": []}


def test_vault_root_override_is_respected(api_client, tmp_path: Path, monkeypatch) -> None:
    custom_root = tmp_path / "custom-vault"
    monkeypatch.setenv("ACADEMIC_API_VAULT_ROOT", str(custom_root))

    response = _upload(api_client, "plan.pdf", PDF_BYTES)
    assert response.status_code == 201
    assert (custom_root / "attachments" / "plan.pdf").read_bytes() == PDF_BYTES


def test_symlink_escaping_root_is_skipped_and_not_served(
    api_client, vault_root: Path, tmp_path: Path
) -> None:
    attachments_dir = vault_root / "attachments"
    attachments_dir.mkdir(parents=True)
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"outside the vault")
    link = attachments_dir / "link.pdf"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("symlinks are not supported on this platform")

    listing = api_client.get("/attachments")
    assert listing.status_code == 200
    assert listing.get_json()["attachments"] == []

    download = api_client.get("/attachments/link.pdf")
    assert download.status_code == 404
