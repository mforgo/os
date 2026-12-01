"""cards.db schema migrations — FSRS decks/notes/cards/reviews state.

Design: design/01 §1.4 (cards.db table list), design/03 §3.2 (apkg
import + revlog → FSRS mapping), design/05 §5.4 (on review record
``rating``/``delta_t_days``/``duration_ms``/``sibling_key``).

apkg2fsrs compatibility (integration contract with Phase 2):
``apkg2fsrs export-sql`` (apkg2fsrs/lib/src/export_sql.rs) emits exactly
tables ``decks``, ``notes``, ``cards``, ``card_states``, ``reviews_fsrs``,
``siblings``, ``fsrs_params`` and ``meta`` and writes the columns listed
below with ``INSERT OR REPLACE`` using *explicit column lists*. Every
column name it writes is preserved verbatim; columns it omits carry
DEFAULTs so its inserts succeed unchanged.

Intentional divergences (documented):
- ``meta`` is not in the design/01 §1.4 cards.db table list, but is part
  of the apkg2fsrs export contract (provenance: checksum, generator,
  report) — kept as a table.
- ``reviews_fsrs.review_time`` (epoch ms) and ``reviews_fsrs.delta_t``
  (days) are the apkg2fsrs canonical column names; design/05 §5.4 prose
  calls them ``reviewed_at`` / ``delta_t_days``. Both design names are
  exposed as *virtual generated columns* so either vocabulary works and
  they can never disagree.
- ``fsrs_params`` is versioned (design/01 §1.4 "versioned params"):
  apkg2fsrs writes a single row ``id=1`` without ``version``, so
  ``version`` is nullable-UNIQUE (NULL = imported/unversioned row).
"""

from __future__ import annotations

from .base import Migration, run_script

__all__ = ["MIGRATIONS"]

# NOTE: apkg2fsrs export-sql writes these tables with INSERT OR REPLACE and
# explicit column lists (read from apkg2fsrs/lib/src/export_sql.rs). Keep
# column names and NOT NULL/DEFAULT semantics stable for compatibility.
_INITIAL_SCHEMA = """\
-- Provenance key/value store written by apkg2fsrs (generator, checksum,
-- migration report). Divergence from design/01 §1.4: see module docstring.
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decks (
    id   INTEGER PRIMARY KEY,
    name TEXT
);

CREATE TABLE IF NOT EXISTS notes (
    id       INTEGER PRIMARY KEY,
    model_id INTEGER,
    flds     TEXT,
    sfld     TEXT,
    tags     TEXT,
    source   TEXT NOT NULL DEFAULT 'apkg'
);

CREATE TABLE IF NOT EXISTS cards (
    id      INTEGER PRIMARY KEY,
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    deck_id INTEGER REFERENCES decks(id) ON DELETE SET NULL,
    ord     INTEGER NOT NULL DEFAULT 0,
    due     INTEGER,
    source  TEXT NOT NULL DEFAULT 'apkg'
);

-- FSRS memory state: D (difficulty), S (stability), R is derived from
-- stability + elapsed days; timestamps in epoch seconds (design/01 §1.4).
CREATE TABLE IF NOT EXISTS card_states (
    card_id        INTEGER PRIMARY KEY REFERENCES cards(id) ON DELETE CASCADE,
    difficulty     REAL    NOT NULL,
    stability      REAL    NOT NULL,
    state          INTEGER NOT NULL,
    lapses         INTEGER NOT NULL,
    reps           INTEGER NOT NULL,
    last_review    INTEGER NOT NULL,
    migration_path TEXT    NOT NULL DEFAULT 'new'
);

-- Normalized review log (design/03 §3.2 revlog mapping). review_time is
-- epoch ms; delta_t is days since the previous review of the card.
CREATE TABLE IF NOT EXISTS reviews_fsrs (
    id           INTEGER PRIMARY KEY,
    card_id      INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    review_time  INTEGER NOT NULL,
    delta_t      REAL    NOT NULL,
    rating       INTEGER NOT NULL,
    review_state INTEGER NOT NULL,
    duration_ms  INTEGER NOT NULL,
    sibling_key  TEXT,
    -- Learning telemetry (additive, nullable; v2). reveal_ms = prompt->reveal,
    -- rate_ms = reveal->rating, session_pos = 0-based index within session.
    reveal_ms    INTEGER,
    rate_ms      INTEGER,
    session_pos  INTEGER,
    session_id   TEXT,
    -- Confidence before rating (1=guess,2=unsure,3=sure), nullable; v3.
    confidence   INTEGER,
    -- Card-state snapshot taken before the rating (v4). Lets the newest
    -- rating be undone without trusting client-side state; NULL values mean
    -- the card had no card_states row yet (a fresh card).
    undo_snapshot    INTEGER NOT NULL DEFAULT 0,
    prev_difficulty  REAL,
    prev_stability   REAL,
    prev_state       INTEGER,
    prev_lapses      INTEGER,
    prev_reps        INTEGER,
    prev_last_review INTEGER,
    -- design/05 §5.4 vocabulary as virtual aliases of the canonical
    -- apkg2fsrs columns (never stored twice, never divergent):
    delta_t_days REAL GENERATED ALWAYS AS (delta_t) VIRTUAL,
    reviewed_at  TEXT GENERATED ALWAYS AS
        (strftime('%Y-%m-%dT%H:%M:%SZ', review_time / 1000, 'unixepoch')) VIRTUAL,
    UNIQUE (card_id, review_time)
);

-- Interleaving index: number of cards sharing a sibling key (nid:{nid}).
CREATE TABLE IF NOT EXISTS siblings (
    sibling_key TEXT PRIMARY KEY,
    card_count  INTEGER NOT NULL
);

-- Versioned FSRS parameters (design/01 §1.4). version is nullable so the
-- apkg2fsrs default row (id=1, no version) coexists with versioned rows.
CREATE TABLE IF NOT EXISTS fsrs_params (
    id                INTEGER PRIMARY KEY,
    version           INTEGER UNIQUE,
    params            TEXT    NOT NULL,
    desired_retention REAL    NOT NULL DEFAULT 0.9,
    source            TEXT    NOT NULL DEFAULT 'apkg2fsrs',
    is_active         INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT    NOT NULL
        DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_cards_note_id ON cards(note_id);
CREATE INDEX IF NOT EXISTS idx_cards_deck_id ON cards(deck_id);
CREATE INDEX IF NOT EXISTS idx_reviews_time ON reviews_fsrs(review_time);
CREATE INDEX IF NOT EXISTS idx_reviews_sibling ON reviews_fsrs(sibling_key);
"""

def _apply_review_telemetry_v2(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reviews_fsrs)").fetchall()}
    for col, typ in [("reveal_ms","INTEGER"),("rate_ms","INTEGER"),("session_pos","INTEGER"),("session_id","TEXT")]:
        if col not in cols:
            conn.execute(f"ALTER TABLE reviews_fsrs ADD COLUMN {col} {typ}")


def _apply_review_confidence_v3(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reviews_fsrs)").fetchall()}
    if "confidence" not in cols:
        conn.execute("ALTER TABLE reviews_fsrs ADD COLUMN confidence INTEGER")


def _apply_review_undo_v4(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(reviews_fsrs)").fetchall()}
    for col, typ in [
        ("undo_snapshot", "INTEGER NOT NULL DEFAULT 0"),
        ("prev_difficulty", "REAL"),
        ("prev_stability", "REAL"),
        ("prev_state", "INTEGER"),
        ("prev_lapses", "INTEGER"),
        ("prev_reps", "INTEGER"),
        ("prev_last_review", "INTEGER"),
    ]:
        if col not in cols:
            conn.execute(f"ALTER TABLE reviews_fsrs ADD COLUMN {col} {typ}")


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        name="initial_cards_schema",
        up=lambda conn: run_script(conn, _INITIAL_SCHEMA),
    ),
    Migration(
        version=2,
        name="review_telemetry",
        up=_apply_review_telemetry_v2,
    ),
    Migration(
        version=3,
        name="review_confidence",
        up=_apply_review_confidence_v3,
    ),
    Migration(
        version=4,
        name="review_undo_snapshot",
        up=_apply_review_undo_v4,
    ),
)
