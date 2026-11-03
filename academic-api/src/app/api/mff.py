"""MFF read endpoints blueprint."""

from __future__ import annotations

import base64
import json
from typing import Any

from flask import Blueprint, current_app, request

from app.errors import ApiError, NotFoundError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

mff_bp = Blueprint("mff", __name__)


def _decode_cursor(cursor: str | None) -> tuple[Any, Any] | None:
    if not cursor:
        return None
    try:
        data = base64.urlsafe_b64decode(cursor.encode()).decode()
        obj = json.loads(data)
        if isinstance(obj, list) and len(obj) == 2:
            return obj[0], obj[1]
    except Exception:
        raise ValidationProblem("Invalid cursor")
    return None


def _encode_cursor(sort_key: Any, id_: Any) -> str:
    data = json.dumps([sort_key, id_], separators=(",", ":"))
    return base64.urlsafe_b64encode(data.encode()).decode()


@mff_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@mff_bp.route("/mff/recodex", methods=["GET"])
def get_recodex_status():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    db = get_db("grades")
    try:
        cur = db.execute(
            "SELECT imported_at, created_at FROM submissions_recodex ORDER BY id DESC LIMIT 1"
        )
        row = cur.fetchone()
        last_synced = None
        if row is not None:
            if row["imported_at"] is not None:
                last_synced = row["imported_at"]
            elif row["created_at"] is not None:
                last_synced = row["created_at"]
        return {"status": "ok", "last_synced": last_synced}, 200
    except Exception as e:
        # Reporting "ok" for a failed read would hide a broken grades.db
        # behind a healthy-looking status.
        current_app.logger.exception("Failed to read ReCodEx sync status")
        raise ApiError(
            f"Failed to read ReCodEx sync status: {e}",
            code="internal_error",
            status_code=500,
        ) from e


@mff_bp.route("/mff/owl", methods=["GET"])
def get_owl_overview():
    """Stored OWL snapshot (courses → topics → posts) plus credential state.

    Never contacts OWL: a GET must stay fast and work while the upstream is
    down. Credential *values* are never returned — only whether a credential
    is configured and which mode it uses.
    """
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)

    from app import owl as owl_store

    try:
        data = owl_store.overview(get_db("grades"))
    except Exception as e:
        current_app.logger.exception("Failed to read OWL snapshot")
        raise ApiError(
            f"Failed to read OWL snapshot: {e}",
            code="internal_error",
            status_code=500,
        ) from e

    configured = False
    auth_mode = None
    try:
        from mffkit.owl import OwlConfig

        config = OwlConfig.from_env()
        configured = config.has_credentials
        auth_mode = config.auth_mode
    except Exception:
        # mffkit absent or env invalid: the stored snapshot is still readable.
        configured = False
        auth_mode = None

    return {
        "status": "ok",
        "configured": configured,
        "auth_mode": auth_mode,
        **data,
    }, 200


@mff_bp.route("/mff/sis", methods=["GET"])
def get_sis_grades():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    cursor = request.args.get("cursor")
    limit = request.args.get("limit", type=int) or 50
    if limit < 1 or limit > 1000:
        limit = 50

    semester = request.args.get("semester")
    course_code = request.args.get("course_code")

    decoded = _decode_cursor(cursor)
    last_id = None
    if decoded is not None:
        last_id = decoded[1]

    db = get_db("grades")
    sql = "SELECT id, course_code, course_name, semester, control_type, grade_value, credits, recognized, attempt, passed, imported_at, source, checksum, parsed_at FROM sis_grades WHERE 1=1"
    params: list[Any] = []
    if semester is not None:
        sql += " AND semester = ?"
        params.append(semester)
    if course_code is not None:
        sql += " AND course_code = ?"
        params.append(course_code)
    if last_id is not None:
        sql += " AND id > ?"
        params.append(last_id)
    sql += " ORDER BY id ASC LIMIT ?"
    params.append(limit + 1)

    cur = db.execute(sql, params)
    rows = cur.fetchall()
    has_more = len(rows) > limit
    if has_more:
        rows = rows[:limit]
    grades = []
    for row in rows:
        grades.append(dict(row))
    next_cursor = None
    if has_more and grades:
        last = grades[-1]
        next_cursor = _encode_cursor(last["id"], last["id"])
    return {"grades": grades, "next_cursor": next_cursor}, 200
