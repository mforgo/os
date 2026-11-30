"""Scholarship blueprint."""

from __future__ import annotations

import enum
import json
from datetime import datetime, timezone

from flask import Blueprint, current_app, request

from app.errors import ApiError, ValidationProblem, error_response

try:
    from app.db import get_db
except ImportError:
    get_db = None

scholarship_bp = Blueprint("scholarship", __name__)


@scholarship_bp.errorhandler(ApiError)
def _handle_api_error(exc: ApiError):
    return error_response(exc)


@scholarship_bp.route("/scholarship", methods=["GET"])
def get_scholarship():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return _compute_scholarship()


@scholarship_bp.route("/scholarship", methods=["POST"])
def post_scholarship():
    if get_db is None:
        raise ApiError("Database unavailable", code="unavailable", status_code=503)
    return _compute_scholarship()


def _compute_scholarship():
    try:
        from mffkit.calc import calculate
        from mffkit.calc.models import ScholarshipRequest, CourseResult
        from mffkit.calc.enums import ControlType, Group
    except Exception as e:
        current_app.logger.warning("mffkit.calc unavailable: %s", type(e).__name__)
        raise ApiError("Scholarship calculation dependency unavailable", code="unavailable", status_code=503)

    data = request.get_json(silent=True) or {}
    try:
        results = []
        for r in data.get("results", []):
            results.append(
                CourseResult(
                    course_code=r.get("course_code", ""),
                    control_type=ControlType(r.get("control_type", "exam")),
                    grade_value=float(r.get("grade_value", 1.0)),
                    credits=float(r.get("credits", 0.0)),
                    recognized=bool(r.get("recognized", False)),
                )
            )
        req = ScholarshipRequest(
            group=Group(data.get("group", "II")),
            year_of_study=data.get("year_of_study"),
            semester=data.get("semester"),
            standard_duration_years=data.get("standard_duration_years"),
            credits_obtained_year=data.get("credits_obtained_year"),
            credits_obtained_total=data.get("credits_obtained_total"),
            results=results,
        )
        res = calculate(req)
        result_dict = res.model_dump() if hasattr(res, "model_dump") else res.__dict__

        period_id = None
        result_id = None
        try:
            db = get_db("grades")
            effective_from = result_dict.get("effective_from")
            if hasattr(effective_from, "isoformat"):
                effective_from_str = effective_from.isoformat()
            elif effective_from is not None:
                effective_from_str = str(effective_from)
            else:
                effective_from_str = datetime.now(timezone.utc).date().isoformat()

            rule_version = result_dict.get("rule_version") or ""

            best_group = result_dict.get("best_group")
            best_group_str = None
            if best_group is not None:
                if isinstance(best_group, dict):
                    best_group_str = best_group.get("group") or best_group.get("name")
                    if best_group_str is None and "group" in best_group:
                        best_group_str = str(best_group["group"])
                    elif best_group_str is not None and hasattr(best_group_str, "value"):
                        best_group_str = best_group_str.value
                    else:
                        best_group_str = str(best_group_str) if best_group_str is not None else None
                elif hasattr(best_group, "group"):
                    bg = getattr(best_group, "group")
                    best_group_str = bg.value if hasattr(bg, "value") else str(bg)
                elif hasattr(best_group, "value"):
                    best_group_str = best_group.value
                else:
                    best_group_str = str(best_group)

            groups = result_dict.get("groups") or []
            checks = result_dict.get("base_checks") or result_dict.get("checks") or []
            notes = result_dict.get("notes") or []

            def _serialize(obj):
                # Branch order is load-bearing: dict/Enum ahead of __dict__,
                # and Enum classes must not reach json.dumps raw.
                if isinstance(obj, enum.Enum):
                    return obj.value
                if isinstance(obj, dict):
                    return {k: _serialize(v) for k, v in obj.items()}
                if isinstance(obj, (list, tuple)):
                    return [_serialize(x) for x in obj]
                if isinstance(obj, type):
                    return obj.__name__
                if hasattr(obj, "model_dump"):
                    return _serialize(obj.model_dump())
                if hasattr(obj, "isoformat"):
                    return obj.isoformat()
                if hasattr(obj, "value"):
                    return obj.value
                if hasattr(obj, "__dict__"):
                    return _serialize(vars(obj))
                return obj

            groups_json = json.dumps(_serialize(groups))
            checks_json = json.dumps(_serialize(checks))
            notes_json = json.dumps(_serialize(notes))
            request_json = json.dumps(data)

            cur = db.execute(
                """INSERT INTO scholarship_results
                (period_id, rule_version, effective_from, request, weighted_average,
                 total_credits_included, total_weighted_sum, gradeable_results_count,
                 base_eligible, best_group, amount_kc, groups, checks, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    period_id,
                    rule_version,
                    effective_from_str,
                    request_json,
                    result_dict.get("weighted_average"),
                    float(result_dict.get("total_credits_included") or 0.0),
                    float(result_dict.get("total_weighted_sum") or 0.0),
                    int(result_dict.get("gradeable_results_count") or 0),
                    1 if result_dict.get("base_eligible") else 0,
                    best_group_str,
                    result_dict.get("amount_kc"),
                    groups_json,
                    checks_json,
                    notes_json,
                ),
            )
            db.commit()
            result_id = cur.lastrowid
        except Exception as e:
            # Never report a failed write as success: a 200 would tell the
            # client the result was stored when it was silently dropped.
            current_app.logger.exception("Failed to persist scholarship result: %s", type(e).__name__)
            raise ApiError(
                "Failed to persist scholarship result",
                code="persistence_failed",
                status_code=500,
            ) from e

        response = dict(result_dict)
        if period_id is not None:
            response["period_id"] = period_id
        if result_id is not None:
            response["result_id"] = result_id
        return response, 200
    except ApiError:
        # ApiError carries its own status/code; ValidationProblem is a
        # subclass, so it passes through here unchanged.
        raise
    except Exception as e:
        current_app.logger.warning("Scholarship calculation failed: %s", type(e).__name__)
        raise ValidationProblem("Invalid scholarship calculation request")
