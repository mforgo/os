"""Migration runner + schema contract tests.

Covers: registry shape, idempotency, ascending-order/transactional
application, unknown-version errors (design/01 §1.4, design/05 §5.9),
per-DB tables vs design, `sis_grades` ↔ `mffkit.sis.models.SisGrade`
field mapping (design/03 §3.3.2), apkg2fsrs `export-sql` compatibility
(design/03 §3.2), and meta.db manifest fields (design/07 §7.1.2/§7.3.2).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.db import DB_NAMES, _connect, db_path  # pyright: ignore[reportPrivateUsage]
from app.migrations import MIGRATIONS, Migration, MigrationError, apply_migrations
from app.migrations import meta_schema
from app.migrations.base import run_script

_MFFKIT_SRC = Path(__file__).resolve().parents[2] / "mffkit" / "src"
if _MFFKIT_SRC.is_dir() and str(_MFFKIT_SRC) not in sys.path:
    sys.path.insert(0, str(_MFFKIT_SRC))


def open_db(tmp_path: Path, name: str) -> sqlite3.Connection:
    return _connect(db_path(name, {"DATA_DIR": str(tmp_path)}))


def migrated(tmp_path: Path, name: str) -> sqlite3.Connection:
    conn = open_db(tmp_path, name)
    _ = apply_migrations(conn, name)
    return conn


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows: list[tuple[str]] = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {row[0] for row in rows}


def column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    rows: list[tuple[int, str, str, int, object, int]] = conn.execute(
        f"PRAGMA table_info({table})"
    ).fetchall()
    return {row[1] for row in rows}


def index_names(conn: sqlite3.Connection) -> set[str]:
    rows: list[tuple[str]] = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index'"
    ).fetchall()
    return {row[0] for row in rows}


def test_registry_covers_all_databases() -> None:
    assert set(MIGRATIONS) == set(DB_NAMES)
    for name, migrations in MIGRATIONS.items():
        assert migrations, f"{name}: empty migration registry"
        versions = [m.version for m in migrations]
        assert versions == sorted(versions), f"{name}: versions not ascending"
        assert len(versions) == len(set(versions)), f"{name}: duplicate versions"
        assert all(m.name for m in migrations)


@pytest.mark.parametrize("name", DB_NAMES)
def test_apply_migrations_idempotent(tmp_path: Path, name: str) -> None:
    conn = open_db(tmp_path, name)
    first = apply_migrations(conn, name)
    assert first
    assert first == sorted(first)
    second = apply_migrations(conn, name)
    assert second == []
    rows: list[tuple[int, str, str]] = conn.execute(
        "SELECT version, name, applied_at FROM migrations WHERE db_name = ? "
        + "ORDER BY version",
        (name,),
    ).fetchall()
    assert [row[0] for row in rows] == first
    assert all(row[1] and row[2] for row in rows)
    conn.close()


def test_multiple_migrations_apply_in_ascending_order(tmp_path: Path) -> None:
    conn = open_db(tmp_path, "jobs")
    assert apply_migrations(conn, "jobs") == [1, 2, 3]
    assert apply_migrations(conn, "jobs") == []
    conn.close()


def test_cards_review_telemetry_migration(tmp_path: Path) -> None:
    conn = open_db(tmp_path, "cards")
    assert apply_migrations(conn, "cards") == [1, 2, 3, 4]
    cols = column_names(conn, "reviews_fsrs")
    assert {"reveal_ms", "rate_ms", "session_pos", "session_id", "confidence"} <= cols
    assert {
        "undo_snapshot",
        "prev_difficulty",
        "prev_stability",
        "prev_state",
        "prev_lapses",
        "prev_reps",
        "prev_last_review",
    } <= cols
    conn.close()


def test_unknown_applied_version_raises(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "cards")
    _ = conn.execute(
        "INSERT INTO migrations (db_name, version, name, applied_at) "
        + "VALUES ('cards', 99, 'from_the_future', '2099-01-01T00:00:00Z')"
    )
    with pytest.raises(MigrationError, match="cards") as excinfo:
        _ = apply_migrations(conn, "cards")
    assert "99" in str(excinfo.value)
    assert "from_the_future" in str(excinfo.value)
    conn.close()


def test_unknown_database_raises(tmp_path: Path) -> None:
    conn = open_db(tmp_path, "meta")
    with pytest.raises(MigrationError, match="unknown database"):
        _ = apply_migrations(conn, "nope")
    conn.close()


def test_failed_migration_rolls_back_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(conn: sqlite3.Connection) -> None:
        _ = conn.execute("CREATE TABLE partial_tbl (x INTEGER)")
        raise RuntimeError("boom")

    monkeypatch.setitem(MIGRATIONS, "meta", (Migration(1, "boom", boom),))
    conn = open_db(tmp_path, "meta")
    with pytest.raises(RuntimeError, match="boom"):
        _ = apply_migrations(conn, "meta")
    assert "partial_tbl" not in table_names(conn)
    counts: list[tuple[int]] = conn.execute(
        "SELECT count(*) FROM migrations WHERE db_name = 'meta'"
    ).fetchall()
    assert counts[0][0] == 0
    conn.close()


def test_run_script_keeps_transaction_open(tmp_path: Path) -> None:
    conn = open_db(tmp_path, "meta")
    _ = conn.execute("BEGIN")
    run_script(
        conn,
        "CREATE TABLE t_one (a);\n-- comment; with semicolon\nCREATE TABLE t_two (b)",
    )
    assert {"t_one", "t_two"} <= table_names(conn)
    conn.rollback()
    assert "t_one" not in table_names(conn)
    conn.close()


EXPECTED_TABLES: dict[str, set[str]] = {
    # design/01 §1.4 (+ `meta` from the apkg2fsrs export contract,
    # + `migrations` bookkeeping kept per database).
    "cards": {
        "decks", "notes", "cards", "card_states", "reviews_fsrs",
        "siblings", "fsrs_params", "meta", "migrations",
    },
    "grades": {
        "courses", "assignments", "submissions_recodex", "sis_grades",
        "sis_attempts", "scholarship_periods", "scholarship_results",
        "owl_courses", "owl_topics", "owl_posts", "owl_sync_runs",
        "migrations",
    },
    "jobs": {"jobs", "job_runs", "job_logs", "migrations"},
    "meta": {"config", "migrations", "export_manifests", "backup_manifests"},
}


@pytest.mark.parametrize("name", sorted(EXPECTED_TABLES))
def test_expected_tables_exist(tmp_path: Path, name: str) -> None:
    conn = migrated(tmp_path, name)
    assert EXPECTED_TABLES[name] <= table_names(conn)
    conn.close()


def test_life_deadline_index_is_applied(tmp_path: Path) -> None:
    """Phase H: the Today/weekly deadline window must use a covering index."""
    conn = migrated(tmp_path, "life")
    assert "idx_commitments_deleted_due" in index_names(conn)
    plan = " | ".join(
        row[3] for row in conn.execute(
            "EXPLAIN QUERY PLAN SELECT * FROM commitments "
            "WHERE deleted_at IS NULL AND status NOT IN ('done','cancelled') "
            "AND due_date BETWEEN ? AND ? ORDER BY due_date",
            ("2026-01-01", "2026-12-31"),
        )
    )
    assert "idx_commitments_deleted_due" in plan
    conn.close()


def test_sis_grades_matches_sisgrade_model(tmp_path: Path) -> None:
    from mffkit.sis.models import SisGrade  # pyright: ignore[reportMissingTypeStubs]

    conn = migrated(tmp_path, "grades")
    cols = column_names(conn, "sis_grades")
    assert set(SisGrade.model_fields) <= cols
    assert {"id", "imported_at"} <= cols  # design/03 §3.3.2 extras

    grade = SisGrade(
        course_code="NI-OPEN",
        course_name="Test Course",
        semester="ZS26",
        control_type="Z",
        grade_value=1.5,
        credits=6.0,
        recognized=False,
        attempt=1,
        passed=True,
        source="manual",
        checksum=hashlib.sha256(b"payload").hexdigest(),
        parsed_at=datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc),
    )
    _ = conn.execute(
        "INSERT INTO sis_grades (course_code, course_name, semester, "
        + "control_type, grade_value, credits, recognized, attempt, passed, "
        + "source, checksum, parsed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            grade.course_code, grade.course_name, grade.semester,
            grade.control_type, grade.grade_value, grade.credits,
            1 if grade.recognized else 0, grade.attempt,
            1 if grade.passed else 0,
            grade.source, grade.checksum, grade.parsed_at.isoformat(),
        ),
    )
    sis_rows: list[sqlite3.Row] = conn.execute("SELECT * FROM sis_grades").fetchall()
    assert len(sis_rows) == 1
    row = sis_rows[0]
    assert row["course_code"] == grade.course_code
    assert row["grade_value"] == 1.5  # affinity-free column keeps the float
    assert row["recognized"] == 0  # SQLite stores booleans as 0/1
    assert row["passed"] == 1
    assert row["checksum"] == grade.checksum
    assert row["parsed_at"] == grade.parsed_at.isoformat()

    _ = conn.execute(
        "INSERT INTO sis_grades (course_code, grade_value, credits, checksum, "
        + "parsed_at) VALUES ('NI-LETTER', 'A', 4.0, ?, ?)",
        (grade.checksum, grade.parsed_at.isoformat()),
    )
    letter_rows: list[sqlite3.Row] = conn.execute(
        "SELECT grade_value FROM sis_grades WHERE course_code = 'NI-LETTER'"
    ).fetchall()
    assert len(letter_rows) == 1
    letter = letter_rows[0]
    assert letter["grade_value"] == "A"  # letter grades survive round-trip too
    conn.close()


# Verbatim write shape of `apkg2fsrs export-sql`
# (apkg2fsrs/lib/src/export_sql.rs: SCHEMA const + INSERT OR REPLACE
# statements). Running them against a migrated cards.db proves the schemas
# are integration-compatible with the Phase 2 artifact.
APKG2FSRS_INSERTS: tuple[str, ...] = (
    "INSERT OR REPLACE INTO decks (id, name) VALUES (1, 'Default')",
    "INSERT OR REPLACE INTO notes (id, model_id, flds, sfld, tags, source) "
    + "VALUES (10, 100, 'front<html>back', 'front', 'tag1', 'apkg')",
    "INSERT OR REPLACE INTO cards (id, note_id, deck_id, ord, due, source) "
    + "VALUES (1000, 10, 1, 0, 12345, 'apkg')",
    "INSERT OR REPLACE INTO card_states (card_id, difficulty, stability, "
    + "state, lapses, reps, last_review, migration_path) "
    + "VALUES (1000, 5.5, 21.0, 2, 1, 3, 1760000000, 'fsrs_state')",
    "INSERT OR REPLACE INTO reviews_fsrs (card_id, review_time, delta_t, "
    + "rating, review_state, duration_ms, sibling_key) "
    + "VALUES (1000, 1760000000000, 2.5, 3, 2, 1500, 'nid:10')",
    "INSERT OR REPLACE INTO siblings (sibling_key, card_count) "
    + "VALUES ('nid:10', 1)",
    "INSERT OR REPLACE INTO fsrs_params (id, params, desired_retention) "
    + "VALUES (1, '[0.4,0.6]', 0.9)",
    "INSERT OR REPLACE INTO meta (key, value) "
    + "VALUES ('generator', 'apkg2fsrs 0.1.0')",
)

# Tables/columns written by export-sql (export_sql.rs SCHEMA const).
EXPORT_SQL_CONTRACT: dict[str, set[str]] = {
    "meta": {"key", "value"},
    "decks": {"id", "name"},
    "notes": {"id", "model_id", "flds", "sfld", "tags", "source"},
    "cards": {"id", "note_id", "deck_id", "ord", "due", "source"},
    "card_states": {
        "card_id", "difficulty", "stability", "state",
        "lapses", "reps", "last_review", "migration_path",
    },
    "reviews_fsrs": {
        "id", "card_id", "review_time", "delta_t", "rating",
        "review_state", "duration_ms", "sibling_key",
    },
    "siblings": {"sibling_key", "card_count"},
    "fsrs_params": {"id", "params", "desired_retention"},
}


def test_cards_schema_accepts_apkg2fsrs_export_sql(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "cards")

    for table, expected in EXPORT_SQL_CONTRACT.items():
        assert expected <= column_names(conn, table), table

    # Two passes: export-sql is idempotent (INSERT OR REPLACE), and the
    # second pass exercises parent-row REPLACE against the FK cascades.
    for _ in range(2):
        for statement in APKG2FSRS_INSERTS:
            _ = conn.execute(statement)
        conn.commit()

    assert conn.execute("SELECT count(*) FROM reviews_fsrs").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM cards").fetchone()[0] == 1
    review_rows: list[sqlite3.Row] = conn.execute(
        "SELECT * FROM reviews_fsrs"
    ).fetchall()
    assert len(review_rows) == 1
    row = review_rows[0]
    assert row["delta_t"] == 2.5
    assert row["sibling_key"] == "nid:10"
    # design/05 §5.4 vocabulary resolves via the virtual aliases
    alias_rows: list[tuple[float, str]] = conn.execute(
        "SELECT delta_t_days, reviewed_at FROM reviews_fsrs"
    ).fetchall()
    assert alias_rows[0][0] == 2.5
    assert alias_rows[0][1].startswith("2025-")
    conn.close()


def test_fsrs_params_versioned_and_import_shaped(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "cards")
    _ = conn.execute(
        "INSERT INTO fsrs_params (id, params, desired_retention) "
        + "VALUES (1, '[0.4]', 0.9)"
    )
    _ = conn.execute(
        "INSERT INTO fsrs_params (version, params, desired_retention, "
        + "is_active) VALUES (1, '[0.4,0.6]', 0.9, 1)"
    )
    _ = conn.execute(
        "INSERT INTO fsrs_params (version, params, desired_retention) "
        + "VALUES (2, '[0.5,0.7]', 0.85)"
    )
    assert conn.execute("SELECT count(*) FROM fsrs_params").fetchone()[0] == 3
    with pytest.raises(sqlite3.IntegrityError):
        _ = conn.execute(
            "INSERT INTO fsrs_params (version, params, desired_retention) "
            + "VALUES (2, '[0.9]', 0.9)"
        )
    conn.close()


def test_card_cascade_removes_state_and_reviews(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "cards")
    _ = conn.execute("INSERT INTO decks (id, name) VALUES (1, 'D')")
    _ = conn.execute("INSERT INTO notes (id, flds) VALUES (10, 'f')")
    _ = conn.execute("INSERT INTO cards (id, note_id, deck_id) VALUES (1000, 10, 1)")
    _ = conn.execute(
        "INSERT INTO card_states (card_id, difficulty, stability, state, "
        + "lapses, reps, last_review) VALUES (1000, 5.0, 20.0, 2, 0, 1, 0)"
    )
    _ = conn.execute(
        "INSERT INTO reviews_fsrs (card_id, review_time, delta_t, rating, "
        + "review_state, duration_ms) VALUES (1000, 1, 0.0, 3, 2, 100)"
    )
    _ = conn.execute("DELETE FROM cards WHERE id = 1000")
    assert conn.execute("SELECT count(*) FROM card_states").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM reviews_fsrs").fetchone()[0] == 0
    conn.close()


def test_job_runs_idempotency_key(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "jobs")
    _ = conn.execute("INSERT INTO jobs (name) VALUES ('backup')")
    _ = conn.execute(
        "INSERT INTO job_runs (job_id, job_name, run_key, status, started_at, "
        + "finished_at, error) VALUES (1, 'backup', 'backup:2026-10-20', "
        + "'failed', '2026-10-20T01:00:00Z', '2026-10-20T01:05:00Z', 'boom')"
    )
    with pytest.raises(sqlite3.IntegrityError):
        _ = conn.execute(
            "INSERT INTO job_runs (job_name, run_key, status) "
            + "VALUES ('backup', 'backup:2026-10-20', 'queued')"
        )
    _ = conn.execute(
        "INSERT INTO job_runs (job_name, run_key, status) "
        + "VALUES ('backup', 'backup:2026-10-21', 'queued')"
    )
    _ = conn.execute("INSERT INTO job_runs (job_name, status) VALUES ('backup', 'queued')")
    _ = conn.execute("INSERT INTO job_runs (job_name, status) VALUES ('backup', 'queued')")
    assert conn.execute("SELECT count(*) FROM job_runs").fetchone()[0] == 4
    conn.close()


def test_jobs_monitoring_indexes_exist(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "jobs")
    index_rows: list[tuple[str]] = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index'"
    ).fetchall()
    indexes = {row[0] for row in index_rows}
    assert {
        "idx_job_runs_status_started",
        "idx_job_runs_job",
        "idx_job_logs_run",
    } <= indexes
    conn.close()


def test_skill_problems_statement_column(tmp_path: Path) -> None:
    """v3 adds the imported statement; it defaults to empty (UI fallback)."""
    conn = migrated(tmp_path, "meta")
    assert "statement" in column_names(conn, "skill_problems")

    _ = conn.execute(
        "INSERT INTO skill_branches (branch, title, source_hash) "
        "VALUES ('b', 'B', 'hash')"
    )
    _ = conn.execute(
        "INSERT INTO skill_nodes (id, branch, name, kind) VALUES ('n', 'b', 'N', 'skill')"
    )
    _ = conn.execute(
        "INSERT INTO skill_problems (id, node_id, stars) VALUES ('p', 'n', 0)"
    )
    row = conn.execute(
        "SELECT statement FROM skill_problems WHERE id = 'p'"
    ).fetchone()
    assert row[0] == ""

    # The column is NOT NULL, so a resync never stores NULL.
    columns = {
        info[1]: info for info in conn.execute("PRAGMA table_info(skill_problems)")
    }
    assert columns["statement"][3] == 1  # notnull flag
    conn.close()


def test_skill_problems_solution_columns(tmp_path: Path) -> None:
    """v4 adds imported solutions plus provenance; they default to empty."""
    conn = migrated(tmp_path, "meta")
    columns = {
        info[1]: info for info in conn.execute("PRAGMA table_info(skill_problems)")
    }
    assert {"solution", "solution_provenance", "solution_source"} <= set(columns)
    assert columns["solution"][3] == 1  # notnull flag
    assert columns["solution_provenance"][3] == 1
    assert columns["solution_source"][3] == 1

    _ = conn.execute(
        "INSERT INTO skill_branches (branch, title, source_hash) "
        "VALUES ('b', 'B', 'hash')"
    )
    _ = conn.execute(
        "INSERT INTO skill_nodes (id, branch, name, kind) VALUES ('n', 'b', 'N', 'skill')"
    )
    _ = conn.execute(
        "INSERT INTO skill_problems (id, node_id, stars) VALUES ('p', 'n', 0)"
    )
    row = conn.execute(
        "SELECT solution, solution_provenance, solution_source "
        "FROM skill_problems WHERE id = 'p'"
    ).fetchone()
    assert tuple(row) == ("", "", "")
    conn.close()


def test_meta_v2_database_upgrades_to_v4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An existing meta.db that only has v2 gains statements and solutions."""
    monkeypatch.setitem(MIGRATIONS, "meta", meta_schema.MIGRATIONS[:2])
    conn = open_db(tmp_path, "meta")
    assert apply_migrations(conn, "meta") == [1, 2]
    assert "statement" not in column_names(conn, "skill_problems")
    assert "solution" not in column_names(conn, "skill_problems")

    monkeypatch.setitem(MIGRATIONS, "meta", meta_schema.MIGRATIONS)
    # Master adds meta v5 (scheduler_sessions); Life OS adds v6
    # (modules/vocabularies/sources/search) on top of the academic v4 skill
    # schema (design/10 §10.6); Ego Jinpachi adds v7 (design/11 §11.5).
    assert apply_migrations(conn, "meta") == [3, 4, 5, 6, 7]
    assert "statement" in column_names(conn, "skill_problems")
    assert {"solution", "solution_provenance", "solution_source"} <= set(
        column_names(conn, "skill_problems")
    )
    assert apply_migrations(conn, "meta") == []
    conn.close()


def test_meta_v3_database_upgrades_to_v4(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A meta.db at v3 gains only the solution columns on the next migration."""
    monkeypatch.setitem(MIGRATIONS, "meta", meta_schema.MIGRATIONS[:3])
    conn = open_db(tmp_path, "meta")
    assert apply_migrations(conn, "meta") == [1, 2, 3]
    assert "statement" in column_names(conn, "skill_problems")
    assert "solution" not in column_names(conn, "skill_problems")

    monkeypatch.setitem(MIGRATIONS, "meta", meta_schema.MIGRATIONS)
    assert apply_migrations(conn, "meta") == [4, 5, 6, 7]
    assert {"solution", "solution_provenance", "solution_source"} <= set(
        column_names(conn, "skill_problems")
    )
    conn.close()


def test_meta_manifest_tables_match_design(tmp_path: Path) -> None:
    conn = migrated(tmp_path, "meta")
    assert {
        "export_id", "created_at", "created_by", "scopes", "files",
        "checksums", "sizes", "schema_versions", "includes_secrets",
    } <= column_names(conn, "export_manifests")
    assert {
        "backup_id", "created_at", "paths", "sizes", "sha256",
        "db_sizes", "wal_checkpointed_at",
    } <= column_names(conn, "backup_manifests")
    assert {"key", "value"} <= column_names(conn, "config")

    manifest = {
        "export_id": "0f9d6f2a-0000-4000-8000-000000000001",
        "created_at": "2026-10-18T12:34:56Z",
        "created_by": "system",
        "scopes": ["fsrs", "grades"],
        "files": [{"path": "fsrs/cards.json.zst", "size": 12345, "sha256": "ab" * 32}],
        "checksums": {"fsrs/cards.json.zst": "ab" * 32},
        "sizes": {"fsrs/cards.json.zst": 12345},
        "schema_versions": {"fsrs": 2, "grades": 1},
        "includes_secrets": 0,
    }
    _ = conn.execute(
        "INSERT INTO export_manifests (export_id, created_at, created_by, "
        + "scopes, files, checksums, sizes, schema_versions, includes_secrets) "
        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            manifest["export_id"], manifest["created_at"], manifest["created_by"],
            json.dumps(manifest["scopes"]), json.dumps(manifest["files"]),
            json.dumps(manifest["checksums"]), json.dumps(manifest["sizes"]),
            json.dumps(manifest["schema_versions"]), manifest["includes_secrets"],
        ),
    )
    manifest_rows: list[tuple[str, str]] = conn.execute(
        "SELECT scopes, files FROM export_manifests"
    ).fetchall()
    assert json.loads(manifest_rows[0][0]) == ["fsrs", "grades"]
    assert json.loads(manifest_rows[0][1])[0]["sha256"] == "ab" * 32
    _ = conn.execute(
        "INSERT INTO backup_manifests (backup_id, created_at, paths, sizes, "
        + "sha256, db_sizes, wal_checkpointed_at) VALUES "
        + "('2026-10-20', '2026-10-20T02:00:00Z', ?, ?, ?, ?, ?)",
        (
            json.dumps(["cards.db"]),
            json.dumps({"cards.db": 4096}),
            json.dumps({"cards.db": "cd" * 32}),
            json.dumps({"cards.db": 4096}),
            "2026-10-20T01:59:58Z",
        ),
    )
    conn.close()
