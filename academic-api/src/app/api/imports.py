"""Import endpoints: apkg ingest, SIS manual import, ReCodEx sync, job status.

Design: design/03 §3.2 (apkg → cards.db), §3.3.1 (ReCodEx read-only sync →
grades.db), §3.3.2 (SIS manual import → grades.db).

All import operations run synchronously inside the request. Completed jobs
are tracked in the process-local registry ``_IMPORT_JOBS``: there is no
durable import-job store (the meta.db schema is read-only for this
workstream), so ``GET /import/<job_id>`` returns 404 for jobs recorded by
an earlier process and 200 only for jobs completed by this one.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from flask import Blueprint, request

from app.errors import ApiError, NotFoundError, UnavailableError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

imports_bp = Blueprint("imports", __name__)

#: apkg2fsrs ``export-sql`` output tables, ordered so FK parents (decks,
#: notes, cards) merge before their children (card_states, reviews_fsrs).
APKG_MERGE_TABLES: tuple[str, ...] = (
    "meta",
    "decks",
    "notes",
    "cards",
    "card_states",
    "reviews_fsrs",
    "siblings",
    "fsrs_params",
)

#: ATTACH alias for the export database inside :func:`merge_apkg_export`.
_IMPORT_SCHEMA = "apkg_import"

#: Seconds ``apkg2fsrs export-sql`` may run before the import gives up.
_APKG_EXPORT_TIMEOUT = 300

#: Cap on process-local import-job records (oldest evicted first).
_MAX_JOB_RECORDS = 256

#: SQL expression for "now" (UTC ISO), matching the schema DEFAULTs.
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# Process-local registry of completed import jobs: job_id -> record.
# Records survive only for this process (see module docstring).
_IMPORT_JOBS: dict[str, dict[str, Any]] = {}


@imports_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


# ---------------------------------------------------------------------------
# Import-job registry
# ---------------------------------------------------------------------------


def _record_job(kind: str, summary: dict[str, Any]) -> str:
    """Record a finished synchronous import; returns its job id."""
    job_id = uuid.uuid4().hex
    _IMPORT_JOBS[job_id] = {
        "job_id": job_id,
        "status": "completed",
        "kind": kind,
        "summary": summary,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
    }
    while len(_IMPORT_JOBS) > _MAX_JOB_RECORDS:
        _IMPORT_JOBS.pop(next(iter(_IMPORT_JOBS)))
    return job_id


# ---------------------------------------------------------------------------
# apkg ingest
# ---------------------------------------------------------------------------


def _find_apkg2fsrs() -> Path:
    """Locate the apkg2fsrs Rust CLI binary.

    Precedence: ``APKG2FSRS_BIN`` environment override (must point at an
    executable file — an invalid override fails instead of silently
    falling back), then ``apkg2fsrs/target/{release,debug}/apkg2fsrs``
    under every ancestor directory of this module (the repo layout), then
    ``PATH`` via :func:`shutil.which`.

    Raises ``UnavailableError`` when the binary is not found.
    """
    override = os.environ.get("APKG2FSRS_BIN")
    if override:
        candidate = Path(override)
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
        raise UnavailableError(
            f"apkg2fsrs binary not found (APKG2FSRS_BIN={override!r} is not an executable file)"
        )
    for profile in ("release", "debug"):
        for ancestor in Path(__file__).resolve().parents:
            candidate = ancestor / "apkg2fsrs" / "target" / profile / "apkg2fsrs"
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    on_path = shutil.which("apkg2fsrs")
    if on_path:
        return Path(on_path)
    raise UnavailableError("apkg2fsrs binary not found")


def _table_columns(conn: sqlite3.Connection, schema: str, table: str) -> list[str]:
    """Column names of ``schema.table`` in table order (empty when absent).

    ``table`` must be one of the :data:`APKG_MERGE_TABLES` constants (never
    request data): PRAGMA cannot bind the table name as a parameter, so
    it is quoted inline after this guard.
    """
    if table not in APKG_MERGE_TABLES:
        raise ValueError(f"unexpected table {table!r}")
    rows = conn.execute(f'PRAGMA "{schema}".table_info("{table}")').fetchall()
    return [str(row[1]) for row in rows]


def merge_apkg_export(conn: sqlite3.Connection, export_db_path: str | Path) -> dict[str, int]:
    """Merge an apkg2fsrs ``export-sql`` database into cards.db ``conn``.

    The ATTACHed export DB is copied table by table with
    ``INSERT OR REPLACE`` inside ONE transaction (all-or-nothing), so
    re-importing the same deck is idempotent. Per-table columns are the
    intersection of both schemas' ``PRAGMA table_info``: export columns
    are a subset of cards.db (e.g. ``fsrs_params`` lacks
    ``source``/``version``/``created_at``), and the missing ones keep
    their cards.db DEFAULTs; cards.db's generated aliases
    (``reviews_fsrs.delta_t_days``/``reviewed_at``) are excluded by
    ``table_info`` and stay computed. Merge order puts FK parents before
    children (``foreign_keys=ON``); ``reviews_fsrs``
    ``UNIQUE(card_id, review_time)`` is honoured through REPLACE conflict
    semantics. Returns rows copied per table.
    """
    conn.execute(f"ATTACH DATABASE ? AS {_IMPORT_SCHEMA}", (os.fspath(export_db_path),))
    try:
        counts: dict[str, int] = {}
        with conn:
            for table in APKG_MERGE_TABLES:
                dest_cols = _table_columns(conn, "main", table)
                src_cols = _table_columns(conn, _IMPORT_SCHEMA, table)
                if not dest_cols or not src_cols:
                    # Table absent on either side — nothing to copy.
                    continue
                src_set = set(src_cols)
                common = [col for col in dest_cols if col in src_set]
                if not common:
                    continue
                quoted = ", ".join(f'"{col}"' for col in common)
                cur = conn.execute(
                    f'INSERT OR REPLACE INTO main."{table}" ({quoted}) '
                    f'SELECT {quoted} FROM {_IMPORT_SCHEMA}."{table}"'
                )
                counts[table] = int(cur.rowcount)
        return counts
    finally:
        conn.execute(f"DETACH DATABASE {_IMPORT_SCHEMA}")


def _export_failure_detail(proc: subprocess.CompletedProcess[str]) -> str:
    """Last output line of a failed apkg2fsrs run, truncated for responses."""
    lines = [ln.strip() for ln in (proc.stderr + "\n" + proc.stdout).splitlines() if ln.strip()]
    detail = lines[-1] if lines else "no output"
    if len(detail) > 300:
        detail = detail[:300] + "..."
    return f"apkg2fsrs could not export the apkg (exit {proc.returncode}): {detail}"


@imports_bp.route("/import/apkg", methods=["POST"])
def import_apkg():
    """Export the uploaded .apkg via apkg2fsrs and merge it into cards.db."""
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    if "file" not in request.files:
        raise ValidationProblem("file is required")

    f = request.files["file"]
    if not f.filename:
        raise ValidationProblem("filename is required")

    data = f.read()
    fd, tmp_path = tempfile.mkstemp(suffix=".apkg")
    os.close(fd)
    try:
        with open(tmp_path, "wb") as out:
            out.write(data)

        # Local zip validation runs before the binary lookup so a bad
        # upload is a 400 even on hosts without apkg2fsrs.
        if not zipfile.is_zipfile(tmp_path):
            raise ValidationProblem("Invalid apkg file (not a zip)")

        binary = _find_apkg2fsrs()
        with tempfile.TemporaryDirectory(prefix="apkg2fsrs-") as td:
            export_path = Path(td) / "export.db"
            try:
                proc = subprocess.run(
                    [str(binary), "export-sql", "--input", tmp_path, "--to", str(export_path)],
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=_APKG_EXPORT_TIMEOUT,
                )
            except subprocess.TimeoutExpired:
                raise UnavailableError(f"apkg2fsrs export-sql timed out after {_APKG_EXPORT_TIMEOUT}s")
            except OSError as e:
                raise UnavailableError(f"apkg2fsrs binary not found: {e}")
            if proc.returncode != 0:
                raise ValidationProblem(_export_failure_detail(proc))
            if not export_path.is_file():
                raise UnavailableError("apkg2fsrs export-sql produced no database")
            merged = merge_apkg_export(get_db("cards"), export_path)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    job_id = _record_job("apkg", {"merged": merged})
    return {"status": "ok", "job_id": job_id, "merged": merged}, 200


# ---------------------------------------------------------------------------
# SIS manual import
# ---------------------------------------------------------------------------


def _parse_sis_xlsx(sis: Any, data: bytes) -> tuple[list[Any], dict[str, Any]]:
    """parse_xlsx takes a path — stage the upload bytes to a temp file."""
    fd, path = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    try:
        with open(path, "wb") as out:
            out.write(data)
        return sis.parse_xlsx(path)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _parse_sis_payload(sis: Any) -> tuple[list[Any], dict[str, Any]]:
    """Parse the request payload (multipart file or JSON body) via mffkit.sis."""
    if "file" in request.files:
        f = request.files["file"]
        filename = (f.filename or "").lower()
        data = f.read()
        content_type = request.content_type or ""
        try:
            if filename.endswith(".csv") or "csv" in content_type:
                return sis.parse_csv(io.BytesIO(data))
            if filename.endswith(".json"):
                return sis.parse_json(io.BytesIO(data))
            if filename.endswith((".xlsx", ".xls")):
                return _parse_sis_xlsx(sis, data)
            # Fall back to the default manual-import format (CSV).
            try:
                return sis.parse_csv(io.BytesIO(data))
            except Exception:
                raise ValidationProblem("Unsupported file format")
        except ValidationProblem:
            raise
        except Exception as e:
            raise ValidationProblem(str(e))

    body = request.get_json(silent=True)
    if body:
        try:
            return sis.parse_json(json.dumps(body))
        except Exception as e:
            raise ValidationProblem(str(e))
    raise ValidationProblem("file or JSON body required")


def _grade_value_param(value: object) -> object:
    """Bind a SisGrade.grade_value (arbitrary object) to SQLite."""
    if value is None or isinstance(value, (str, int, float, bytes)):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _iso_param(value: object) -> str:
    """Bind a datetime-like provenance value as an ISO-8601 string."""
    isoformat = getattr(value, "isoformat", None)
    if callable(isoformat):
        return str(isoformat())
    return str(value)


def _upsert_sis_grades(conn: sqlite3.Connection, grades: list[Any]) -> tuple[int, int]:
    """Upsert parsed SisGrade rows into ``sis_grades``; (inserted, updated).

    The schema declares no UNIQUE constraint on sis_grades (only the
    non-unique ``idx_sis_grades_course``), and ``checksum`` is a whole-file
    hash — identical across every row of one upload — so it cannot key
    rows. Dedupe is therefore application-level on
    ``(course_code, semester, control_type, attempt)`` with NULL-safe
    ``IS`` matching: a re-import of the same file updates the existing
    rows (refreshing source/checksum/parsed_at/imported_at provenance)
    instead of duplicating them; a later import of a changed file updates
    the matching attempt in place.
    """
    inserted = 0
    updated = 0
    with conn:
        for g in grades:
            existing = conn.execute(
                "SELECT id FROM sis_grades "
                "WHERE course_code = ? AND semester IS ? AND control_type IS ? AND attempt IS ?",
                (g.course_code, g.semester, g.control_type, g.attempt),
            ).fetchone()
            if existing is not None:
                conn.execute(
                    "UPDATE sis_grades SET course_name = ?, control_type = ?, grade_value = ?, "
                    "credits = ?, recognized = ?, passed = ?, source = ?, checksum = ?, "
                    "parsed_at = ?, imported_at = "
                    + _SQL_NOW
                    + " WHERE id = ?",
                    (
                        g.course_name,
                        g.control_type,
                        _grade_value_param(g.grade_value),
                        g.credits,
                        int(g.recognized),
                        None if g.passed is None else int(g.passed),
                        g.source,
                        g.checksum,
                        _iso_param(g.parsed_at),
                        int(existing["id"]),
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    "INSERT INTO sis_grades (course_code, course_name, semester, control_type, "
                    "grade_value, credits, recognized, attempt, passed, source, checksum, parsed_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        g.course_code,
                        g.course_name,
                        g.semester,
                        g.control_type,
                        _grade_value_param(g.grade_value),
                        g.credits,
                        int(g.recognized),
                        g.attempt,
                        None if g.passed is None else int(g.passed),
                        g.source,
                        g.checksum,
                        _iso_param(g.parsed_at),
                    ),
                )
                inserted += 1
    return inserted, updated


@imports_bp.route("/mff/sis", methods=["POST"])
def import_sis():
    """Parse an uploaded SIS grade export (CSV/JSON/XLSX) and upsert it."""
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    try:
        from mffkit import sis
    except Exception as e:
        raise UnavailableError(f"mffkit.sis unavailable: {e}")

    grades, provenance = _parse_sis_payload(sis)
    inserted, updated = _upsert_sis_grades(get_db("grades"), grades)
    job_id = _record_job(
        "sis", {"count": len(grades), "inserted": inserted, "updated": updated}
    )
    return {
        "count": len(grades),
        "inserted": inserted,
        "updated": updated,
        "warnings": [],
        "provenance": provenance,
        "job_id": job_id,
        "grades": [g.model_dump(mode="json") for g in grades],
    }, 200


# ---------------------------------------------------------------------------
# ReCodEx sync (read-only GETs, design/03 §3.3.1)
# ---------------------------------------------------------------------------


def _upsert_recodex_course(db: sqlite3.Connection, instance: Any) -> int | None:
    """Upsert a courses row for a course instance; returns its local id."""
    code = instance.course_code
    if not code:
        return None
    existing = db.execute(
        "SELECT id FROM courses WHERE code = ? AND semester IS ?",
        (code, instance.semester),
    ).fetchone()
    if existing is not None:
        db.execute(
            "UPDATE courses SET name = ?, updated_at = " + _SQL_NOW + " WHERE id = ?",
            (instance.name, int(existing["id"])),
        )
        return int(existing["id"])
    cur = db.execute(
        "INSERT INTO courses (code, name, semester, source) VALUES (?, ?, ?, 'recodex')",
        (code, instance.name, instance.semester),
    )
    return cur.lastrowid


def _upsert_recodex_assignment(
    db: sqlite3.Connection, assignment: Any, course_id: int | None
) -> int:
    """Upsert an assignments row; returns its local id."""
    recodex_id = assignment.id
    title = assignment.name if assignment.name else recodex_id
    existing = db.execute(
        "SELECT id FROM assignments WHERE recodex_id = ?", (recodex_id,)
    ).fetchone()
    if existing is not None:
        db.execute(
            "UPDATE assignments SET course_id = ?, title = ?, due_at = ?, max_points = ?, "
            "updated_at = "
            + _SQL_NOW
            + " WHERE id = ?",
            (course_id, title, assignment.first_deadline, assignment.max_points, int(existing["id"])),
        )
        return int(existing["id"])
    cur = db.execute(
        "INSERT INTO assignments (course_id, recodex_id, title, due_at, max_points, source) "
        "VALUES (?, ?, ?, ?, ?, 'recodex')",
        (course_id, recodex_id, title, assignment.first_deadline, assignment.max_points),
    )
    last_id = cur.lastrowid
    if last_id is None:
        raise ApiError(
            "assignments insert returned no row id", code="internal_error"
        )
    return last_id


def _upsert_recodex_submission(
    db: sqlite3.Connection,
    submission: Any,
    assignment_id: int | None,
    points_total: float | None,
) -> bool | None:
    """Upsert a submissions_recodex row; True=inserted, False=updated,
    None=skipped (submission without an id — nothing to dedupe on).

    ``graded_at`` stays NULL: the sync fetches submission rows only, not
    per-submission evaluation results.
    """
    recodex_id = submission.id
    if not recodex_id:
        return None
    raw = json.dumps(submission.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
    checksum = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    existing = db.execute(
        "SELECT id FROM submissions_recodex WHERE recodex_id = ?", (recodex_id,)
    ).fetchone()
    if existing is not None:
        db.execute(
            "UPDATE submissions_recodex SET assignment_id = ?, submitted_at = ?, "
            "points_awarded = ?, points_total = ?, raw = ?, checksum = ?, source = 'recodex', "
            "imported_at = "
            + _SQL_NOW
            + " WHERE id = ?",
            (assignment_id, submission.submitted_at, submission.points, points_total, raw, checksum, int(existing["id"])),
        )
        return False
    db.execute(
        "INSERT INTO submissions_recodex (assignment_id, recodex_id, submitted_at, "
        "points_awarded, points_total, raw, source, checksum) "
        "VALUES (?, ?, ?, ?, ?, ?, 'recodex', ?)",
        (assignment_id, recodex_id, submission.submitted_at, submission.points, points_total, raw, checksum),
    )
    return True


def _sync_recodex(db: sqlite3.Connection, client: Any, instances: list[Any]) -> dict[str, int]:
    """Fetch assignments/submissions for each instance and upsert them.

    One transaction over the whole sync: a failure mid-way rolls back
    everything (no half-imported state).
    """
    counts: dict[str, int] = {
        "instances": 0,
        "assignments": 0,
        "submissions": 0,
        "skipped": 0,
    }
    with db:
        for instance in instances:
            counts["instances"] += 1
            if not instance.id:
                counts["skipped"] += 1
                continue
            course_id = _upsert_recodex_course(db, instance)
            for assignment in client.list_assignments(instance.id):
                if not assignment.id:
                    counts["skipped"] += 1
                    continue
                assignment_id = _upsert_recodex_assignment(db, assignment, course_id)
                counts["assignments"] += 1
                for submission in client.list_submissions(assignment.id):
                    outcome = _upsert_recodex_submission(
                        db, submission, assignment_id, assignment.max_points
                    )
                    if outcome is None:
                        counts["skipped"] += 1
                    else:
                        counts["submissions"] += 1
    return counts


@imports_bp.route("/mff/recodex", methods=["POST"])
def sync_recodex():
    """Read-only ReCodEx sync into courses/assignments/submissions_recodex.

    Requires ``RECODEX_ACCESS_TOKEN`` (env only — never a request body).
    Optional JSON body ``{"instance_ids": ["..."]}`` limits the scope;
    without it every visible course instance is synced. Network or
    upstream-auth failures surface as real errors (503/502/401) — never
    as fake success.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    token = os.environ.get("RECODEX_ACCESS_TOKEN") or os.environ.get("RECODEX_TOKEN")
    if not token:
        raise ApiError("ReCodEx token not configured", code="unauthorized", status_code=401)

    try:
        from mffkit.recodex import (
            ReCodexApiError,
            ReCodexAuthError,
            ReCodexClient,
            ReCodexConfig,
            ReCodexConfigError,
        )
    except Exception as e:
        raise UnavailableError(f"mffkit.recodex unavailable: {e}")

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        raise ValidationProblem("JSON body must be an object")
    instance_ids = body.get("instance_ids")
    if instance_ids is not None and (
        not isinstance(instance_ids, list)
        or not all(isinstance(item, str) and item for item in instance_ids)
    ):
        raise ValidationProblem("instance_ids must be a list of non-empty strings")

    try:
        config = ReCodexConfig.from_env(access_token=token)
        with ReCodexClient(config) as client:
            if instance_ids is not None:
                instances = [client.get_instance(i) for i in instance_ids]
            else:
                instances = client.list_instances()
            counts = _sync_recodex(get_db("grades"), client, instances)
    except ApiError:
        raise
    except ReCodexAuthError as e:
        raise ApiError(f"ReCodEx rejected the access token: {e}", code="unauthorized", status_code=401)
    except ReCodexConfigError as e:
        raise UnavailableError(f"ReCodEx configuration invalid: {e}")
    except ReCodexApiError as e:
        raise ApiError(f"ReCodEx API error: {e}", code="upstream_error", status_code=502)
    except httpx.HTTPError as e:
        raise UnavailableError(f"ReCodEx unreachable: {e}")

    job_id = _record_job("recodex", counts)
    return {"status": "ok", "job_id": job_id, "synced": counts}, 200


# ---------------------------------------------------------------------------
# Import job status
# ---------------------------------------------------------------------------


@imports_bp.route("/import/<job_id>", methods=["GET"])
def get_import_status(job_id: str):
    """Status of an import job completed by this process; 404 otherwise.

    Imports are synchronous, so a record exists only after its work
    finished (status ``completed``); failed imports never get a record.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    record = _IMPORT_JOBS.get(job_id)
    if record is None:
        raise NotFoundError(f"import job {job_id!r} not found")
    return dict(record), 200
