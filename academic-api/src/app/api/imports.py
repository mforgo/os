"""Import endpoints: apkg ingest, SIS manual import, ReCodEx sync, job status.

Design: design/03 §3.2 (apkg → cards.db), §3.3.1 (ReCodEx read-only sync →
grades.db), §3.3.2 (SIS manual import → grades.db).

SIS/OWL imports still run synchronously and are recorded in the
process-local registry ``_IMPORT_JOBS``. The heavier .apkg ingest is queued
as the manual-only ``apkg_import`` job: after cheap validation (zip shape,
binary availability) the endpoint returns 202 with a job id, and the worker
runs apkg2fsrs + the cards.db merge on a background thread. Its progress is
durable in ``jobs.db.job_runs``/``job_logs`` and visible through
``GET /import/<job_id>`` as ``queued`` → ``running`` → ``completed``/``failed``.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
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
from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, UnavailableError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

try:
    from app.jobs.registry import (
        JobContext,
        enqueue_job,
        get_job_run,
        get_job_run_logs,
    )
except ImportError:  # pragma: no cover - jobs subsystem is optional at import time
    enqueue_job = None  # type: ignore[assignment]
    get_job_run = None  # type: ignore[assignment]
    get_job_run_logs = None  # type: ignore[assignment]
    JobContext = None  # type: ignore[assignment,misc]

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

#: Registry job used for queued apkg imports (manual-only in tasks.py).
_APKG_IMPORT_JOB = "apkg_import"

#: Cap on process-local import-job records (oldest evicted first).
_MAX_JOB_RECORDS = 256

#: SQL expression for "now" (UTC ISO), matching the schema DEFAULTs.
_SQL_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

# Process-local cache for completed synchronous import jobs. Durable state is
# stored in jobs.import_jobs so polling survives process restart.
_IMPORT_JOBS: dict[str, dict[str, Any]] = {}


@imports_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


# ---------------------------------------------------------------------------
# Import-job registry
# ---------------------------------------------------------------------------


def _persist_import_job(job_id: str, kind: str, status: str, summary: dict[str, Any], run_id: int | None = None) -> None:
    if get_db is None:
        return
    try:
        db = get_db("jobs")
        db.execute(
            """
            INSERT INTO import_jobs (job_id, kind, status, run_id, summary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'), strftime('%Y-%m-%dT%H:%M:%SZ','now'))
            ON CONFLICT(job_id) DO UPDATE SET
                kind = excluded.kind,
                status = excluded.status,
                run_id = COALESCE(excluded.run_id, import_jobs.run_id),
                summary = excluded.summary,
                updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now')
            """,
            (job_id, kind, status, run_id, json.dumps(summary, ensure_ascii=False)),
        )
        db.commit()
    except Exception as exc:
        current_app.logger.warning("Failed to persist import job %s: %s", job_id, type(exc).__name__)


def _load_import_job(job_id: str) -> dict[str, Any] | None:
    if get_db is None:
        return None
    try:
        db = get_db("jobs")
        row = db.execute("SELECT job_id, kind, status, run_id, summary, created_at, updated_at FROM import_jobs WHERE job_id = ?", (job_id,)).fetchone()
    except Exception as exc:
        current_app.logger.warning("Failed to load import job %s: %s", job_id, type(exc).__name__)
        return None
    if row is None:
        return None
    try:
        summary = json.loads(row["summary"] if hasattr(row, "keys") else row[4])
    except Exception:
        summary = {}
    return {
        "job_id": row["job_id"] if hasattr(row, "keys") else row[0],
        "kind": row["kind"] if hasattr(row, "keys") else row[1],
        "status": row["status"] if hasattr(row, "keys") else row[2],
        "run_id": row["run_id"] if hasattr(row, "keys") else row[3],
        "summary": summary,
        "recorded_at": row["created_at"] if hasattr(row, "keys") else row[5],
        "updated_at": row["updated_at"] if hasattr(row, "keys") else row[6],
    }


def _record_job(
    kind: str,
    summary: dict[str, Any],
    *,
    job_id: str | None = None,
    status: str = "completed",
    run_id: int | None = None,
) -> str:
    """Record an import job; returns its id."""
    job_id = job_id or uuid.uuid4().hex
    record = {
        "job_id": job_id,
        "status": status,
        "kind": kind,
        "summary": summary,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "run_id": run_id,
    }
    _IMPORT_JOBS[job_id] = record
    while len(_IMPORT_JOBS) > _MAX_JOB_RECORDS:
        _IMPORT_JOBS.pop(next(iter(_IMPORT_JOBS)))
    _persist_import_job(job_id, kind, status, summary, run_id)
    return job_id


def _finish_import_job(
    job_id: str,
    kind: str,
    summary: dict[str, Any],
    *,
    status: str = "completed",
    run_id: int | None = None,
) -> None:
    """Update an existing record (or insert one when the process restarted)."""
    previous = _IMPORT_JOBS.get(job_id) or _load_import_job(job_id) or {}
    resolved_kind = previous.get("kind", kind)
    resolved_run_id = run_id if run_id is not None else previous.get("run_id")
    _IMPORT_JOBS[job_id] = {
        "job_id": job_id,
        "status": status,
        "kind": resolved_kind,
        "summary": summary,
        "recorded_at": previous.get("recorded_at", datetime.now(timezone.utc).isoformat()),
        "run_id": resolved_run_id,
    }
    _persist_import_job(job_id, resolved_kind, status, summary, resolved_run_id)


def _import_job_ctx() -> JobContext | None:
    """JobContext for the enqueue helper (app/db handles from this request)."""
    if JobContext is None:  # pragma: no cover - defensive
        return None
    return JobContext(
        config=current_app.config.get("ACADEMIC_API"),
        get_db=get_db,
        logger=current_app.logger,
        app=current_app._get_current_object(),
    )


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
    """Validate an .apkg upload, enqueue apkg2fsrs + merge, return 202.

    Only cheap, synchronous checks happen here (upload presence, zip shape,
    binary availability) so client mistakes still produce 400/503. The actual
    export and database merge run in the manual-only ``apkg_import`` job;
    poll ``GET /import/<job_id>`` for ``queued``/``running``/``completed`` or
    ``failed`` (with ``error``/``log`` detail).
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    if "file" not in request.files:
        raise ValidationProblem("file is required")

    f = request.files["file"]
    if not f.filename:
        raise ValidationProblem("filename is required")

    data = f.read()
    job_id = uuid.uuid4().hex

    # Stage the upload under the configured data dir: it must outlive the
    # request so the worker can read it, and is removed by the job's finally.
    cfg = current_app.config.get("ACADEMIC_API")
    data_dir = getattr(cfg, "data_dir", None) or current_app.config.get("DATA_DIR")
    staging_dir = Path(data_dir) if data_dir else Path(tempfile.gettempdir())
    staging_dir = staging_dir / "imports"
    staged_path: Path | None = None
    try:
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_path = staging_dir / f"{job_id}.apkg"
        staged_path.write_bytes(data)

        # Zip validation runs before the binary lookup so a bad upload is a
        # 400 even on hosts without apkg2fsrs.
        if not zipfile.is_zipfile(staged_path):
            raise ValidationProblem("Invalid apkg file (not a zip)")

        binary = _find_apkg2fsrs()
    except Exception:
        if staged_path is not None:
            staged_path.unlink(missing_ok=True)
        raise

    assert staged_path is not None  # set above unless validation raised
    _record_job("apkg", {}, job_id=job_id, status="queued")
    payload = {
        "apkg_path": str(staged_path),
        "binary_path": str(binary),
        "job_id": job_id,
        "filename": f.filename,
    }
    try:
        if enqueue_job is None:
            raise RuntimeError("jobs subsystem unavailable")
        run_id = enqueue_job(
            _APKG_IMPORT_JOB,
            run_key=job_id,
            ctx=_import_job_ctx(),
            registry=current_app.extensions.get("academic_jobs_registry"),
            payload=payload,
            app=current_app._get_current_object(),
        )
        _finish_import_job(job_id, "apkg", {"message": "queued"}, status="queued", run_id=run_id)
    except Exception as e:
        staged_path.unlink(missing_ok=True)
        _finish_import_job(job_id, "apkg", {"error": type(e).__name__}, status="failed")
        current_app.logger.exception("Failed to enqueue apkg import", extra={"job_id": job_id, "error_type": type(e).__name__})
        raise ApiError("Failed to enqueue apkg import", code="internal_error", status_code=500)

    return {"status": "queued", "job_id": job_id}, 202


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
            current_app.logger.warning("Failed to parse SIS file upload: %s", type(e).__name__)
            raise ValidationProblem("Invalid SIS import file")

    body = request.get_json(silent=True)
    if body:
        try:
            return sis.parse_json(json.dumps(body))
        except Exception as e:
            current_app.logger.warning("Failed to parse SIS JSON body: %s", type(e).__name__)
            raise ValidationProblem("Invalid SIS import payload")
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
        current_app.logger.warning("mffkit.sis unavailable: %s", type(e).__name__)
        raise UnavailableError("SIS import dependency unavailable")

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


_GROUP_COURSE_CODE_RE = re.compile(
    r"(?:for\s+course|pro\s+předmět|pro\s+predmet)\s+`([A-Za-z0-9]+)`",
    re.IGNORECASE,
)


def _group_course_code(group: Any) -> str | None:
    """SIS course code from any localized description, then externalId, then id.

    ReCodEx localizes the group description and the course-code sentence is
    language-specific (``for course `X``` in English, ``pro předmět `X``` in
    Czech). ``Group.display_description`` prefers Czech, so every localized
    variant has to be inspected rather than just the preferred one.
    """
    descriptions = [group.description]
    descriptions.extend(text.description for text in (group.localized_texts or []))
    descriptions.append(group.display_description)
    for description in descriptions:
        if not description:
            continue
        match = _GROUP_COURSE_CODE_RE.search(description)
        if match is not None:
            return match.group(1)
    return group.external_id or group.id


def _upsert_recodex_course(
    db: sqlite3.Connection,
    *,
    code: str,
    name: str | None,
    semester: str | None,
    external_id: str | None,
) -> int:
    """Upsert the courses row identified by SIS course code; returns its id.

    Matching is by ``code`` alone so the same course spread over multiple
    lab groups (and the seeded course rows) maps to one local course.
    """
    existing = db.execute(
        "SELECT id FROM courses WHERE code = ? "
        "ORDER BY CASE WHEN semester IS ? THEN 0 WHEN semester IS NULL THEN 1 "
        "ELSE 2 END, id LIMIT 1",
        (code, semester),
    ).fetchone()
    if existing is not None:
        course_id = int(existing["id"])
        db.execute(
            "UPDATE courses SET name = COALESCE(?, name), "
            "semester = COALESCE(semester, ?), external_id = COALESCE(?, external_id), "
            "identity_key = COALESCE(identity_key, ?), source = 'recodex', "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (name, semester, external_id, code, course_id),
        )
        return course_id
    cur = db.execute(
        "INSERT INTO courses (code, name, semester, source, external_id, identity_key) "
        "VALUES (?, ?, ?, 'recodex', ?, ?)",
        (code, name, semester, external_id, code),
    )
    last_id = cur.lastrowid
    if last_id is None:
        raise ApiError("courses insert returned no row id", code="internal_error")
    return int(last_id)


def _upsert_recodex_assignment(
    db: sqlite3.Connection,
    assignment: Any,
    course_id: int | None,
    group_id: str | None,
) -> int:
    """Upsert an assignments row; returns its local id.

    Known values are never overwritten with NULL: title/description/points/
    deadlines use COALESCE so a sparse payload cannot erase a good row.
    """
    recodex_id = assignment.id
    display_name = assignment.display_name
    insert_title = display_name or recodex_id
    payload_title = (
        display_name if display_name and display_name != recodex_id else None
    )
    max_points = assignment.effective_max_points
    is_bonus = None if assignment.is_bonus is None else int(assignment.is_bonus)
    is_demo = int(assignment.is_demo)
    existing = db.execute(
        "SELECT id FROM assignments WHERE recodex_id = ?", (recodex_id,)
    ).fetchone()
    if existing is not None:
        assignment_id = int(existing["id"])
        db.execute(
            "UPDATE assignments SET course_id = COALESCE(?, course_id), "
            "title = COALESCE(?, title), description = COALESCE(?, description), "
            "due_at = COALESCE(?, due_at), second_deadline = COALESCE(?, second_deadline), "
            "max_points = COALESCE(?, max_points), is_bonus = COALESCE(?, is_bonus), "
            "is_demo = MAX(is_demo, ?), recodex_group_id = COALESCE(?, recodex_group_id), "
            "updated_at = " + _SQL_NOW + " WHERE id = ?",
            (
                course_id,
                payload_title,
                assignment.display_description,
                assignment.first_deadline,
                assignment.second_deadline,
                max_points,
                is_bonus,
                is_demo,
                group_id,
                assignment_id,
            ),
        )
        return assignment_id
    cur = db.execute(
        "INSERT INTO assignments (course_id, recodex_id, title, description, due_at, "
        "second_deadline, max_points, is_bonus, is_demo, recodex_group_id, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'recodex')",
        (
            course_id,
            recodex_id,
            insert_title,
            assignment.display_description,
            assignment.first_deadline,
            assignment.second_deadline,
            max_points,
            is_bonus,
            is_demo,
            group_id,
        ),
    )
    last_id = cur.lastrowid
    if last_id is None:
        raise ApiError(
            "assignments insert returned no row id", code="internal_error"
        )
    return int(last_id)


def _upsert_recodex_submission(
    db: sqlite3.Connection,
    submission: Any,
    assignment_id: int | None,
    *,
    solution_id: str | None,
    points_awarded: float | None,
    points_total: float | None,
    result_max_points: float | None,
    bonus_points: float | None,
    tests_total: int | None,
    tests_passed: int | None,
    verdict: str | None,
) -> bool | None:
    """Upsert a submissions_recodex row; True=inserted, False=updated,
    None=skipped (submission without an id — nothing to dedupe on).

    Every learned value is written with COALESCE so a result payload that
    omits points/tests cannot erase data stored by an earlier sync.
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
            "UPDATE submissions_recodex SET assignment_id = COALESCE(?, assignment_id), "
            "submitted_at = COALESCE(?, submitted_at), solution_id = COALESCE(?, solution_id), "
            "points_awarded = COALESCE(?, points_awarded), points_total = COALESCE(?, points_total), "
            "result_max_points = COALESCE(?, result_max_points), "
            "bonus_points = COALESCE(?, bonus_points), "
            "tests_total = COALESCE(?, tests_total), tests_passed = COALESCE(?, tests_passed), "
            "verdict = COALESCE(?, verdict), raw = ?, checksum = ?, source = 'recodex', "
            "imported_at = " + _SQL_NOW + " WHERE id = ?",
            (
                assignment_id,
                submission.submitted_at,
                solution_id,
                points_awarded,
                points_total,
                result_max_points,
                bonus_points,
                tests_total,
                tests_passed,
                verdict,
                raw,
                checksum,
                int(existing["id"]),
            ),
        )
        return False
    db.execute(
        "INSERT INTO submissions_recodex (assignment_id, recodex_id, submitted_at, "
        "solution_id, points_awarded, points_total, result_max_points, bonus_points, "
        "tests_total, tests_passed, verdict, raw, source, checksum) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'recodex', ?)",
        (
            assignment_id,
            recodex_id,
            submission.submitted_at,
            solution_id,
            points_awarded,
            points_total,
            result_max_points,
            bonus_points,
            tests_total,
            tests_passed,
            verdict,
            raw,
            checksum,
        ),
    )
    return True


def _sync_recodex(
    db: sqlite3.Connection, client: Any, instances: list[Any], user_id: str
) -> dict[str, int]:
    """Sync groups -> courses, group assignments -> assignments, and the
    authenticated user's submissions/results.

    One transaction over the whole sync: a failure mid-way rolls back
    everything (no half-imported state). Groups without assignments are
    skipped, so the courses table only gains courses that actually carry
    work; several lab groups for the same SIS code share one course row.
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
            for group in client.list_groups(instance_id=instance.id):
                if not group.id:
                    counts["skipped"] += 1
                    continue
                group_assignments = client.list_group_assignments(group.id)
                if not group_assignments:
                    counts["skipped"] += 1
                    continue
                code = _group_course_code(group)
                if not code:
                    counts["skipped"] += 1
                    continue
                course_id = _upsert_recodex_course(
                    db,
                    code=code,
                    name=group.display_name,
                    semester=instance.semester,
                    external_id=group.external_id or code,
                )
                for assignment in group_assignments:
                    if not assignment.id:
                        counts["skipped"] += 1
                        continue
                    assignment_id = _upsert_recodex_assignment(
                        db, assignment, course_id, group.id
                    )
                    counts["assignments"] += 1
                    max_points = assignment.effective_max_points
                    solutions = client.list_user_solutions(assignment.id, user_id)
                    best_solution = max(
                        (
                            solution
                            for solution in solutions
                            if solution.actual_points is not None
                        ),
                        key=lambda solution: solution.actual_points,
                        default=None,
                    )
                    best_points = (
                        best_solution.actual_points if best_solution else None
                    )
                    bonus_by_solution = {
                        solution.id: solution.bonus_points
                        for solution in solutions
                        if solution.id is not None
                    }
                    single_solution_id = (
                        solutions[0].id if len(solutions) == 1 else None
                    )
                    for submission in client.list_submissions(
                        assignment.id, user_id=user_id
                    ):
                        if not submission.id:
                            counts["skipped"] += 1
                            continue
                        result = client.get_submission_result(submission.id)
                        awarded = result.evaluation_points
                        if awarded is None:
                            awarded = result.points
                        solution_id = (
                            result.assignment_solution_id
                            or submission.assignment_solution_id
                            or single_solution_id
                        )
                        # Bonus points live on the solution, not on the
                        # individual submission evaluation; combine them so a
                        # teacher's 10+1 totals 11. When the evaluation is
                        # missing we fall back to the best solution's points,
                        # so take that solution's bonus too instead of mixing
                        # points and bonus from two different solutions.
                        if awarded is None:
                            awarded = best_points
                            bonus_points = (
                                best_solution.bonus_points
                                if best_solution is not None
                                else None
                            )
                        else:
                            bonus_points = (
                                bonus_by_solution.get(solution_id)
                                if solution_id is not None
                                else None
                            )
                        tests_total, tests_passed = result.test_counts
                        if tests_total is None and result.tests_total is not None:
                            tests_total = result.tests_total
                            if result.tests_failed is not None:
                                tests_passed = max(
                                    result.tests_total - result.tests_failed, 0
                                )
                        result_max_points = (
                            max_points
                            if max_points is not None
                            else result.max_points
                        )
                        outcome = _upsert_recodex_submission(
                            db,
                            submission,
                            assignment_id,
                            solution_id=solution_id,
                            points_awarded=awarded,
                            points_total=max_points,
                            result_max_points=result_max_points,
                            bonus_points=bonus_points,
                            tests_total=tests_total,
                            tests_passed=tests_passed,
                            verdict=result.verdict,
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
        current_app.logger.warning("mffkit.recodex unavailable: %s", type(e).__name__)
        raise UnavailableError("ReCodEx sync dependency unavailable")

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
            user_id = client.authenticated_user_id
            if instance_ids is not None:
                instances = [client.get_instance(i) for i in instance_ids]
            else:
                instances = client.list_instances()
            counts = _sync_recodex(get_db("grades"), client, instances, user_id)
    except ApiError:
        raise
    except ReCodexAuthError as e:
        current_app.logger.warning("ReCodEx auth rejected: %s", type(e).__name__)
        raise ApiError("ReCodEx rejected the access token", code="unauthorized", status_code=401)
    except ReCodexConfigError as e:
        current_app.logger.warning("ReCodEx config invalid: %s", type(e).__name__)
        raise UnavailableError("ReCodEx configuration invalid")
    except ReCodexApiError as e:
        current_app.logger.exception("ReCodEx API error: %s", type(e).__name__)
        raise ApiError("ReCodEx API error", code="upstream_error", status_code=502)
    except httpx.HTTPError as e:
        current_app.logger.warning("ReCodEx unreachable: %s", type(e).__name__)
        raise UnavailableError("ReCodEx unreachable")

    job_id = _record_job("recodex", counts)
    return {"status": "ok", "job_id": job_id, "synced": counts}, 200


# ---------------------------------------------------------------------------
# OWL sync (read-only web client, design/03 §3.3.1 analogue)
# ---------------------------------------------------------------------------


def _record_owl_failure(db: sqlite3.Connection, started_at: str, error: Exception) -> None:
    """Best-effort failed-run record; never masks the original error."""
    try:
        from app import owl as owl_store

        owl_store.record_failed_run(db, started_at, str(error))
    except Exception:
        pass


@imports_bp.route("/mff/owl", methods=["POST"])
def sync_owl():
    """Read-only Postal Owl sync into the dedicated ``owl_*`` tables.

    OWL has no student API, so this logs into the web UI with
    ``OWL_ACCESS_KEY`` or ``OWL_SESSION_COOKIE`` (environment only — never a
    request body) and parses the course/topic pages. Upstream failures are
    real 401/502/503 errors, never a fake success.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    try:
        from mffkit.owl import (
            OwlApiError,
            OwlAuthError,
            OwlClient,
            OwlConfig,
            OwlConfigError,
        )
    except Exception as e:
        current_app.logger.warning("mffkit.owl unavailable: %s", type(e).__name__)
        raise UnavailableError("OWL sync dependency unavailable")

    try:
        config = OwlConfig.from_env()
    except OwlConfigError as e:
        current_app.logger.warning("OWL configuration invalid: %s", type(e).__name__)
        raise UnavailableError("OWL configuration invalid")

    if not config.has_credentials:
        raise ApiError(
            "OWL credentials not configured (set OWL_ACCESS_KEY or OWL_SESSION_COOKIE)",
            code="unauthorized",
            status_code=401,
        )

    from app import owl as owl_store

    db = get_db("grades")
    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        with OwlClient(config) as client:
            snapshot = client.fetch_snapshot()
        counts = owl_store.upsert_snapshot(db, snapshot, started_at=started_at)
    except OwlAuthError as e:
        _record_owl_failure(db, started_at, e)
        current_app.logger.warning("OWL auth rejected: %s", type(e).__name__)
        raise ApiError("OWL rejected the configured credentials", code="unauthorized", status_code=401)
    except OwlConfigError as e:
        current_app.logger.warning("OWL configuration invalid: %s", type(e).__name__)
        raise UnavailableError("OWL configuration invalid")
    except OwlApiError as e:
        _record_owl_failure(db, started_at, e)
        current_app.logger.exception("OWL API error: %s", type(e).__name__)
        raise ApiError("OWL returned an error", code="upstream_error", status_code=502)
    except httpx.HTTPError as e:
        _record_owl_failure(db, started_at, e)
        current_app.logger.warning("OWL unreachable: %s", type(e).__name__)
        raise UnavailableError("OWL unreachable")
    except sqlite3.Error as e:
        current_app.logger.exception("Failed to store OWL snapshot: %s", type(e).__name__)
        raise ApiError("Failed to store the OWL snapshot", code="internal_error", status_code=500)

    job_id = _record_job("owl", counts)
    return {"status": "ok", "job_id": job_id, "synced": counts}, 200


# ---------------------------------------------------------------------------
# Import job status
# ---------------------------------------------------------------------------


#: job_runs.status -> public import-job status.
_RUN_STATUS_TO_IMPORT_STATUS = {
    "queued": "queued",
    "running": "running",
    "succeeded": "completed",
    "failed": "failed",
    "cancelled": "failed",
}




@imports_bp.route("/imports", methods=["GET"])
def list_imports():
    """List recent import jobs (durable records from jobs.import_jobs)."""
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    try:
        limit = int(request.args.get("limit", "50"))
    except Exception:
        limit = 50
    limit = max(1, min(limit, 200))
    try:
        db = get_db("jobs")
        rows = db.execute(
            "SELECT job_id, kind, status, run_id, summary, created_at, updated_at FROM import_jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    except Exception as exc:
        current_app.logger.warning("Failed to list import jobs: %s", type(exc).__name__)
        raise ApiError("Failed to list import jobs", code="internal_error", status_code=500)
    items = []
    for row in rows:
        try:
            summary = json.loads(row["summary"] if hasattr(row, "keys") else row[4])
        except Exception:
            summary = {}
        items.append({
            "job_id": row["job_id"] if hasattr(row, "keys") else row[0],
            "kind": row["kind"] if hasattr(row, "keys") else row[1],
            "status": row["status"] if hasattr(row, "keys") else row[2],
            "run_id": row["run_id"] if hasattr(row, "keys") else row[3],
            "summary": summary,
            "created_at": row["created_at"] if hasattr(row, "keys") else row[5],
            "updated_at": row["updated_at"] if hasattr(row, "keys") else row[6],
        })
    return {"items": items}, 200
@imports_bp.route("/import/<job_id>", methods=["GET"])
def get_import_status(job_id: str):
    """Poll an import job.

    .apkg imports are asynchronous: their status comes from the durable
    ``job_runs`` row (``queued`` → ``running`` → ``completed``/``failed``)
    together with a short log tail and any error message. Synchronous
    SIS/OWL jobs keep returning their process-local completed record.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    record = _IMPORT_JOBS.get(job_id) or _load_import_job(job_id)
    if record is not None:
        _IMPORT_JOBS.setdefault(job_id, record)
    ctx = _import_job_ctx()
    run = (
        get_job_run(_APKG_IMPORT_JOB, job_id, ctx)
        if get_job_run is not None
        else None
    )
    if run is not None:
        status = _RUN_STATUS_TO_IMPORT_STATUS.get(str(run.get("status")), str(run.get("status")))
        result: dict[str, Any] = {
            "job_id": job_id,
            "status": status,
            "kind": "apkg",
            "run_id": run.get("id"),
            "run_status": run.get("status"),
            "error": run.get("error"),
        }
        if record is not None:
            result["summary"] = record.get("summary")
        if run.get("error") and get_job_run_logs is not None:
            result["log"] = get_job_run_logs(int(run["id"]), ctx)
        if status == "completed" and record is not None:
            result["merged"] = (record.get("summary") or {}).get("merged", {})
        return result, 200

    if record is None:
        raise NotFoundError(f"import job {job_id!r} not found")
    return dict(record), 200
