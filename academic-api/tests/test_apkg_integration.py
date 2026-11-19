"""End-to-end integration test for the Phase 2 → Phase 4 chain.

Exercises the real seams rather than mocks: an ``.apkg`` upload is handed to
the ``apkg2fsrs`` Rust CLI, its ``export-sql`` output is merged into
``cards.db``, and the imported rows are then served, reviewed and planned by
the API (design/08 Phase 4 exit criteria: CRUD, session build, review action).

Skips when the ``apkg2fsrs`` binary is not built on this host.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path

import pytest

from app import create_app
from app.db import get_db, init_db

FIXTURE = Path(__file__).parent / "fixtures" / "sample.apkg"


def _apkg2fsrs_available() -> bool:
    if shutil.which("apkg2fsrs"):
        return True
    repo_root = Path(__file__).resolve().parents[2]
    for profile in ("release", "debug"):
        candidate = repo_root / "apkg2fsrs" / "target" / profile / "apkg2fsrs"
        if candidate.is_file():
            return True
    return False


pytestmark = pytest.mark.skipif(
    not _apkg2fsrs_available(),
    reason="apkg2fsrs binary not built (run: cargo build --manifest-path apkg2fsrs/Cargo.toml)",
)


def _wait_for_import(client, job_id: str, timeout: float = 15.0) -> dict:
    """Poll the queued apkg job until the worker reports a final status."""
    deadline = time.monotonic() + timeout
    last: dict | None = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/import/{job_id}")
        assert response.status_code == 200
        last = response.get_json()
        if last["status"] in ("completed", "failed"):
            return last
        time.sleep(0.02)
    pytest.fail(f"apkg import job {job_id} did not finish (last status: {last})")


def test_apkg_import_review_and_session_chain(tmp_path: Path):
    app = create_app({"TESTING": True, "DATA_DIR": str(tmp_path)})
    init_db(app)
    client = app.test_client()

    upload = client.post(
        "/api/v1/import/apkg",
        data={"file": (FIXTURE.open("rb"), FIXTURE.name)},
        content_type="multipart/form-data",
    )
    assert upload.status_code == 202
    job_id = upload.get_json()["job_id"]
    status = _wait_for_import(client, job_id)
    assert status["status"] == "completed"
    merged = status["merged"]
    assert merged["decks"] == 1
    assert merged["notes"] == 2
    assert merged["cards"] == 3
    assert merged["card_states"] == 3
    assert merged["reviews_fsrs"] == 4

    decks = client.get("/api/v1/decks").get_json()["decks"]
    assert len(decks) == 1

    cards = client.get("/api/v1/cards").get_json()["cards"]
    assert len(cards) == 3
    card_id = cards[0]["id"]

    with app.app_context():
        db = get_db("cards")
        before = db.execute(
            "SELECT COUNT(*) FROM reviews_fsrs WHERE card_id = ?", (card_id,)
        ).fetchone()[0]

    review = client.post(
        f"/api/v1/cards/{card_id}/review", json={"rating": 3, "duration_ms": 4200}
    )
    assert review.status_code == 201
    state = review.get_json()["updated_state"]
    assert state["stability"] > 0
    assert state["difficulty"] > 0

    with app.app_context():
        db = get_db("cards")
        after = db.execute(
            "SELECT COUNT(*) FROM reviews_fsrs WHERE card_id = ?", (card_id,)
        ).fetchone()[0]
        row = db.execute(
            "SELECT duration_ms FROM reviews_fsrs WHERE card_id = ? ORDER BY id DESC LIMIT 1",
            (card_id,),
        ).fetchone()
    assert after == before + 1
    assert row["duration_ms"] == 4200

    # The reviewed card's note just reached a three-correct streak, so the
    # scheduler suspends that whole note (two fixture cards share it); only
    # the sibling note's card is still offered.
    assert "streak-correct-3" in review.get_json()["tags"].split()
    with app.app_context():
        db = get_db("cards")
        reviewed_note = db.execute(
            "SELECT note_id FROM cards WHERE id = ?", (card_id,)
        ).fetchone()["note_id"]
        expected_ids = [
            row["id"]
            for row in db.execute(
                "SELECT id FROM cards WHERE note_id != ? ORDER BY id", (reviewed_note,)
            )
        ]

    session = client.post("/api/v1/scheduler/session", json={"max_cards": 5})
    assert session.status_code == 201
    queue = session.get_json()["queue"]
    assert [card["id"] for card in queue] == expected_ids
