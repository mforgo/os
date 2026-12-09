"""Hand-written OpenAPI metadata for every academic-api route.

Design: design/05 §5.3 (resource table, ``/api/v1`` base path, cursor
pagination), design/05 §5.8 (structured error envelope), design/07 §7.3
(export manifest layout).

This module holds DATA ONLY — the per-route documentation table and the
component schemas. The document assembly lives in ``app/api/openapi.py``.

Why the split: the metadata table is long, and keeping it apart from the
builder makes both reviewable in isolation. The table is keyed by
``(flask_rule, HTTP_METHOD)`` — e.g. ``("/api/v1/cards/<int:card_id>", "GET")``
— so every entry lines up 1:1 with a ``app.url_map`` rule and can be audited
against it directly.

The table MUST cover every live route: ``app/api/openapi.py`` falls back to a
generated default for undocumented routes (so the endpoint never crashes),
while ``tests/test_openapi.py`` asserts full coverage — that combination is
what makes route drift impossible to merge unnoticed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "COMPONENT_SCHEMAS",
    "ROUTE_DOCS",
    "TAGS",
    "RouteDoc",
]


@dataclass(frozen=True)
class RouteDoc:
    """Hand-written documentation for one ``(rule, method)`` operation."""

    summary: str
    description: str
    tags: tuple[str, ...]
    responses: dict[str, dict[str, Any]]
    parameters: tuple[dict[str, Any], ...] = ()
    request_body: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Schema helpers
# ---------------------------------------------------------------------------


def _ref(name: str) -> dict[str, Any]:
    """JSON-Schema reference to a component schema."""
    return {"$ref": f"#/components/schemas/{name}"}


def _error_response(description: str) -> dict[str, Any]:
    """Standard structured error response (design/05 §5.8)."""
    return {
        "description": description,
        "content": {"application/json": {"schema": _ref("Error")}},
    }


def _json_response(description: str, schema: dict[str, Any]) -> dict[str, Any]:
    """JSON success response carrying ``schema``."""
    return {
        "description": description,
        "content": {"application/json": {"schema": schema}},
    }


def _json_body(
    schema: dict[str, Any], *, required: bool = True
) -> dict[str, Any]:
    """JSON request body wrapping ``schema``."""
    return {
        "required": required,
        "content": {"application/json": {"schema": schema}},
    }


def _query(
    name: str,
    schema: dict[str, Any],
    description: str,
    *,
    required: bool = False,
) -> dict[str, Any]:
    """Query-string parameter entry."""
    return {
        "name": name,
        "in": "query",
        "required": required,
        "description": description,
        "schema": schema,
    }


_LIMIT_SCHEMA: dict[str, Any] = {
    "type": "integer",
    "minimum": 1,
    "maximum": 1000,
    "default": 50,
}
_CURSOR_SCHEMA: dict[str, Any] = {"type": ["string", "null"]}


# ---------------------------------------------------------------------------
# Component schemas
# ---------------------------------------------------------------------------

COMPONENT_SCHEMAS: dict[str, dict[str, Any]] = {
    "Error": {
        "type": "object",
        "description": "Standard error envelope returned by every endpoint (design/05 §5.8).",
        "required": ["error"],
        "properties": {
            "error": {
                "type": "object",
                "required": ["code", "message"],
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Machine-readable error code (e.g. `validation_error`).",
                    },
                    "message": {
                        "type": "string",
                        "description": "Human-readable error message.",
                    },
                },
            }
        },
    },
    "FeatureFlags": {
        "type": "object",
        "description": "Non-secret feature flags and posture (secrets are never exposed).",
        "required": [
            "tailscale_only", "sis_enabled", "sis_automation", "medical_enabled",
            "reauth_minutes",
        ],
        "properties": {
            "tailscale_only": {"type": "boolean"},
            "sis_enabled": {"type": "boolean"},
            "sis_automation": {"type": "boolean"},
            "medical_enabled": {"type": "boolean", "description": "Medical endpoints enabled (design/10 D8)."},
            "reauth_minutes": {
                "type": "integer", "minimum": 0, "maximum": 1440,
                "description": "0 = step-up re-auth off; N = money/medical need a login within N minutes (design/10 §10.21).",
            },
        },
    },
    "ConfigResponse": {
        "type": "object",
        "description": "Runtime posture of the API process (design/05 §5.3).",
        "required": ["version", "bind", "port", "debug", "flags"],
        "properties": {
            "version": {"type": "string"},
            "bind": {"type": "string"},
            "port": {"type": "integer"},
            "debug": {"type": "boolean"},
            "flags": _ref("FeatureFlags"),
            "warnings": {"type": "array", "items": {"type": "string"}},
        },
    },
    "Health": {
        "type": "object",
        "description": "Liveness payload — process is up and serving JSON.",
        "required": ["status", "version"],
        "properties": {
            "status": {"type": "string", "examples": ["ok"]},
            "version": {"type": "string"},
            "auth": {"type": "object", "additionalProperties": True},
            "scheduler": {"type": "object", "additionalProperties": True},
            "fsrs": {"type": "object", "additionalProperties": True},
            "config": {"type": "object", "additionalProperties": True},
        },
    },
    "Readiness": {
        "type": "object",
        "description": "Readiness payload with dependency checks.",
        "required": ["ready", "db", "checks"],
        "properties": {
            "ready": {"type": "boolean"},
            "db": {"type": "string", "enum": ["ok", "error", "unavailable"]},
            "db_detail": {"type": "object", "additionalProperties": True},
            "checks": {"type": "object", "additionalProperties": True},
            "scheduler": {"type": "object", "additionalProperties": True},
            "fsrs": {"type": "object", "additionalProperties": True},
            "auth": {"type": "object", "additionalProperties": True},
            "config": {"type": "object", "additionalProperties": True},
        },
    },
    "AuthStatus": {
        "type": "object",
        "description": "Session state and which second factors are configured (never secrets).",
        "required": ["authenticated", "pin_required", "totp_required"],
        "properties": {
            "authenticated": {"type": "boolean"},
            "pin_required": {"type": "boolean"},
            "totp_required": {"type": "boolean"},
        },
    },
    "LoginRequest": {
        "type": "object",
        "description": "Login payload — the PIN is required only when one is configured.",
        "properties": {
            "pin": {"type": "string", "description": "Login PIN (ignored when no PIN is configured)."},
            "totp": {"type": "string", "description": "6-digit TOTP code (required only when TOTP is enabled)."},
        },
    },
    "Deck": {
        "type": "object",
        "required": ["id", "name"],
        "properties": {
            "id": {"type": "integer"},
            "name": {"type": "string"},
        },
    },
    "DeckList": {
        "type": "object",
        "required": ["decks", "next_cursor"],
        "properties": {
            "decks": {"type": "array", "items": _ref("Deck")},
            "next_cursor": {
                "type": ["string", "null"],
                "description": "Opaque keyset cursor for the next page (`null` on the last page).",
            },
        },
    },
    "DeckWrite": {
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string", "minLength": 1, "description": "Deck name — non-empty."},
        },
    },
    "Card": {
        "type": "object",
        "description": "Card joined with its note fields and deck name.",
        "required": [
            "id",
            "note_id",
            "deck_id",
            "ord",
            "due",
            "source",
            "model_id",
            "flds",
            "sfld",
            "tags",
            "deck_name",
        ],
        "properties": {
            "id": {"type": "integer"},
            "note_id": {"type": "integer"},
            "deck_id": {"type": ["integer", "null"], "description": "`null` for a detached card."},
            "ord": {"type": "integer", "description": "Card ordinal inside its note."},
            "due": {"type": ["integer", "null"], "description": "Anki due day."},
            "source": {"type": "string", "description": "Origin of the row (e.g. `apkg`)."},
            "model_id": {"type": ["integer", "null"], "description": "Anki note model id."},
            "flds": {"type": "string", "description": "Raw note fields."},
            "sfld": {"type": "string", "description": "Sort field (defaults to `flds`)."},
            "tags": {"type": "string"},
            "deck_name": {"type": ["string", "null"]},
        },
    },
    "CardList": {
        "type": "object",
        "required": ["cards", "next_cursor"],
        "properties": {
            "cards": {"type": "array", "items": _ref("Card")},
            "next_cursor": {"type": ["string", "null"]},
        },
    },
    "CardTagList": {
        "type": "object",
        "description": "Distinct note tags available for session filtering (design/02/09).",
        "required": ["tags", "deck_id"],
        "properties": {
            "tags": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["name", "card_count"],
                    "properties": {
                        "name": {"type": "string"},
                        "card_count": {"type": "integer"},
                    },
                },
            },
            "deck_id": {"type": ["integer", "null"]},
        },
    },
    "CardCreate": {
        "type": "object",
        "required": ["deck_id"],
        "properties": {
            "deck_id": {"type": "integer", "description": "Target deck — must exist."},
            "ord": {"type": "integer", "default": 0},
            "due": {"type": ["integer", "null"]},
            "model_id": {"type": ["integer", "null"]},
            "flds": {"type": "string", "default": ""},
            "sfld": {"type": "string", "description": "Defaults to `flds` (Anki semantics)."},
            "tags": {"type": "string", "default": ""},
            "source": {"type": "string", "default": "apkg"},
        },
    },
    "CardUpdate": {
        "type": "object",
        "description": "Partial card/note update — unknown fields are ignored.",
        "properties": {
            "deck_id": {"type": "integer", "description": "Target deck — must exist."},
            "ord": {"type": "integer"},
            "due": {"type": ["integer", "null"], "description": "`null` clears the due day."},
            "flds": {"type": "string"},
            "sfld": {"type": "string"},
            "tags": {"type": "string"},
        },
    },
    "CardState": {
        "type": "object",
        "description": "FSRS card state (design/02 §2.3).",
        "required": ["stability", "difficulty", "lapses", "reps", "state"],
        "properties": {
            "stability": {"type": "number"},
            "difficulty": {"type": "number"},
            "lapses": {"type": "integer"},
            "reps": {"type": "integer"},
            "state": {
                "type": "integer",
                "enum": [0, 1, 2, 3],
                "description": "0 New, 1 Review, 2 Relearning, 3 Learning.",
            },
        },
    },
    "ReviewRecord": {
        "type": "object",
        "description": "One row of the review history (`reviews_fsrs`).",
        "required": [
            "id",
            "card_id",
            "review_time",
            "delta_t",
            "rating",
            "review_state",
            "duration_ms",
            "sibling_key",
        ],
        "properties": {
            "id": {"type": "integer"},
            "card_id": {"type": "integer"},
            "review_time": {"type": "integer", "description": "Epoch milliseconds UTC."},
            "delta_t": {"type": "number", "description": "Elapsed days between reviews."},
            "rating": {"type": "integer", "enum": [1, 2, 3, 4]},
            "review_state": {"type": "integer", "enum": [0, 1, 2, 3]},
            "duration_ms": {"type": "integer", "description": "Answer time in milliseconds."},
            "sibling_key": {"type": ["string", "null"], "description": "Sibling burst key (`nid:<note_id>`)."},
            "reveal_ms": {"type": ["integer", "null"], "description": "Prompt->reveal milliseconds."},
            "rate_ms": {"type": ["integer", "null"], "description": "Reveal->rating milliseconds."},
            "session_pos": {"type": ["integer", "null"], "description": "0-based position in review session."},
            "session_id": {"type": ["string", "null"], "description": "Client session id."},
            "confidence": {"type": ["integer", "null"], "enum": [1, 2, 3, None], "description": "Pre-rating confidence: 1 guess, 2 unsure, 3 sure."},
        },
    },
    "ReviewList": {
        "type": "object",
        "required": ["reviews", "next_cursor"],
        "properties": {
            "reviews": {"type": "array", "items": _ref("ReviewRecord")},
            "next_cursor": {"type": ["string", "null"]},
        },
    },
    "ReviewRequest": {
        "type": "object",
        "required": ["rating"],
        "properties": {
            "rating": {"type": "integer", "enum": [1, 2, 3, 4], "description": "1 Again, 2 Hard, 3 Good, 4 Easy."},
            "duration_ms": {"type": "integer", "minimum": 0, "default": 0},
            "reveal_ms": {"type": ["integer", "null"], "minimum": 0, "description": "Prompt->reveal ms."},
            "rate_ms": {"type": ["integer", "null"], "minimum": 0, "description": "Reveal->rating ms."},
            "session_pos": {"type": ["integer", "null"], "minimum": 0},
            "session_id": {"type": ["string", "null"]},
            "confidence": {"type": ["integer", "null"], "enum": [1, 2, 3, None], "description": "Optional pre-rating confidence: 1 guess, 2 unsure, 3 sure."},
            "reviewed_at": {"type": ["integer", "string", "null"], "description": "Epoch milliseconds or ISO 8601; defaults to now."},
            "delta_t_days": {"type": ["number", "null"], "description": "Elapsed days — wins over the value derived from the card state."},
        },
    },
    "ReviewResult": {
        "type": "object",
        "description": "Outcome of a review submission including the updated FSRS state.",
        "required": ["card_id", "rating", "duration_ms", "delta_t_days", "updated_state"],
        "properties": {
            "review_id": {"type": ["integer", "null"], "description": "Id of the new review row; pass it to the undo endpoint."},
            "card_id": {"type": "integer"},
            "rating": {"type": "integer", "enum": [1, 2, 3, 4]},
            "duration_ms": {"type": "integer"},
            "reveal_ms": {"type": ["integer", "null"]},
            "rate_ms": {"type": ["integer", "null"]},
            "session_pos": {"type": ["integer", "null"]},
            "session_id": {"type": ["string", "null"]},
            "confidence": {"type": ["integer", "null"], "enum": [1, 2, 3, None]},
            "delta_t_days": {"type": "number"},
            "updated_state": _ref("CardState"),
        },
    },
    "UndoResult": {
        "type": "object",
        "description": "Outcome of undoing the newest rating on a card.",
        "required": ["ok", "review_id", "card_id", "card"],
        "properties": {
            "ok": {"type": "boolean", "examples": [True]},
            "review_id": {"type": "integer"},
            "card_id": {"type": "integer"},
            "card": _ref("Card"),
        },
    },
    "JobDefinition": {
        "type": "object",
        "description": "A scheduled job known to the registry.",
        "required": ["name", "description", "schedule", "enabled", "idempotency_scope"],
        "properties": {
            "name": {"type": "string"},
            "description": {"type": "string"},
            "schedule": {
                "type": ["object", "string", "null"],
                "description": "Cron-like schedule expression or trigger mapping.",
            },
            "enabled": {"type": "boolean"},
            "idempotency_scope": {"type": "string"},
        },
    },
    "JobRun": {
        "type": "object",
        "description": "One execution of a job.",
        "required": ["id", "status", "started_at", "finished_at", "error", "run_key"],
        "properties": {
            "id": {"type": "integer"},
            "status": {"type": "string", "examples": ["success", "failed", "running"]},
            "started_at": {"type": ["string", "null"]},
            "finished_at": {"type": ["string", "null"]},
            "error": {"type": ["string", "null"]},
            "run_key": {"type": ["string", "null"], "description": "Idempotency key of the run."},
        },
    },
    "JobLogEntry": {
        "type": "object",
        "description": "One log line emitted during a job run.",
        "required": ["id", "run_id", "ts", "level", "message"],
        "properties": {
            "id": {"type": "integer"},
            "run_id": {"type": "integer"},
            "ts": {"type": "string"},
            "level": {"type": "string"},
            "message": {"type": "string"},
        },
    },
    "JobSummary": {
        "type": "object",
        "description": "A job plus a summary of its most recent run.",
        "required": ["name", "description", "schedule", "enabled", "idempotency_scope", "last_run"],
        "properties": {
            "name": {"type": "string"},
            "description": {"type": "string"},
            "schedule": {"type": ["object", "string", "null"]},
            "enabled": {"type": "boolean"},
            "idempotency_scope": {"type": "string"},
            "last_run": {
                "type": ["object", "null"],
                "description": "Latest run — `{id, status, summary, started_at, finished_at}`.",
            },
        },
    },
    "JobList": {
        "type": "object",
        "required": ["jobs"],
        "properties": {"jobs": {"type": "array", "items": _ref("JobSummary")}},
    },
    "JobDetail": {
        "type": "object",
        "required": ["job", "runs", "logs"],
        "properties": {
            "job": _ref("JobDefinition"),
            "runs": {"type": "array", "items": _ref("JobRun")},
            "logs": {"type": "array", "items": _ref("JobLogEntry")},
        },
    },
    "JobRunResult": {
        "type": "object",
        "description": "Outcome of a manually triggered job run.",
        "required": ["ok", "summary", "counters", "run_id"],
        "properties": {
            "ok": {"type": "boolean"},
            "summary": {"type": "string"},
            "counters": {"type": "object", "additionalProperties": True},
            "run_id": {"type": ["integer", "null"]},
        },
    },
    "JobRunRequest": {
        "type": "object",
        "properties": {
            "force": {
                "type": "boolean",
                "default": False,
                "description": "Accepted for backward compatibility; manual runs are ad-hoc.",
            }
        },
    },
    "ExportFile": {
        "type": "object",
        "description": "One member of an export archive.",
        "required": ["path", "size", "sha256"],
        "properties": {
            "path": {"type": "string"},
            "size": {"type": "integer"},
            "sha256": {"type": "string"},
        },
    },
    "ExportManifest": {
        "type": "object",
        "description": "Manifest of an export archive (design/07 §7.3.2).",
        "required": [
            "export_id",
            "created_at",
            "created_by",
            "scopes",
            "unsupported_scopes",
            "files",
            "schema_versions",
            "includes_secrets",
        ],
        "properties": {
            "export_id": {"type": "string"},
            "created_at": {"type": "string", "description": "UTC ISO-8601 timestamp."},
            "created_by": {"type": "string"},
            "scopes": {
                "type": "array",
                "items": {"type": "string", "enum": ["fsrs", "grades", "jobs", "meta", "config"]},
                "description": "Scopes actually exported.",
            },
            "unsupported_scopes": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Requested scopes this API cannot export (recorded, never silently dropped).",
            },
            "files": {"type": "array", "items": _ref("ExportFile")},
            "schema_versions": {"type": "object", "additionalProperties": {"type": "integer"}},
            "includes_secrets": {
                "type": "boolean",
                "const": False,
                "description": "Always false — secrets are never exported (design/06 §6.6).",
            },
        },
    },
    "ExportCreated": {
        "type": "object",
        "required": ["export_id", "manifest"],
        "properties": {
            "export_id": {"type": "string"},
            "manifest": _ref("ExportManifest"),
        },
    },
    "ExportList": {
        "type": "object",
        "required": ["exports"],
        "properties": {
            "exports": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["export_id", "manifest"],
                    "properties": {
                        "export_id": {"type": "string"},
                        "manifest": _ref("ExportManifest"),
                    },
                },
            }
        },
    },
    "ExportCreateRequest": {
        "type": "object",
        "properties": {
            "scopes": {
                "type": "array",
                "default": [],
                "items": {"type": "string"},
                "description": "Requested export scopes; unsupported ones are reported in the manifest.",
            }
        },
    },
    "SessionPlan": {
        "type": "object",
        "description": "A built study-session queue (design/02 §2.5).",
        "required": ["session_id", "queue", "max_cards", "easy_day_factor", "cooldown_seconds", "sibling_key"],
        "properties": {
            "session_id": {"type": "string", "format": "uuid"},
            "queue": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "max_cards": {"type": "integer"},
            "easy_day_factor": {"type": "number"},
            "cooldown_seconds": {"type": "integer"},
            "sibling_key": {"type": ["string", "null"]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "tag_match": {"type": "string", "enum": ["all", "any"]},
        },
    },
    "SessionRequest": {
        "type": "object",
        "description": (
            "Session planner inputs — an explicit card list or a deck filter, optionally sliced "
            "by note tags so one large deck can serve many topics (e.g. `judo`, `math analysis`)."
        ),
        "properties": {
            "cards": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "deck_id": {"type": ["integer", "null"], "description": "Used when `cards` is empty."},
            "max_cards": {"type": "integer", "default": 20},
            "easy_day_factor": {"type": "number", "default": 1.0},
            "cooldown_seconds": {"type": "integer", "default": 0},
            "sibling_key": {"type": ["string", "null"]},
            "tags": {
                "oneOf": [
                    {
                        "type": "string",
                        "description": "Space-separated tags, or comma-separated tag names that may contain spaces.",
                    },
                    {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Explicit tag names; each item may contain spaces (the Review menu sends this form).",
                    },
                ]
            },
            "tag_match": {"type": "string", "enum": ["all", "any"], "default": "all"},
        },
    },
    "ScholarshipRequest": {
        "type": "object",
        "description": "Scholarship calculation input (mffkit calculation rules).",
        "properties": {
            "results": {
                "type": "array",
                "default": [],
                "items": {
                    "type": "object",
                    "required": ["course_code", "control_type", "grade_value", "credits"],
                    "properties": {
                        "course_code": {"type": "string"},
                        "course_name": {"type": ["string", "null"]},
                        "control_type": {"type": "string", "examples": ["exam", "credit"]},
                        "grade_value": {"type": "number"},
                        "credits": {"type": "number"},
                        "recognized": {"type": "boolean", "default": False},
                    },
                },
            },
            "group": {"type": "string", "examples": ["II"]},
            "year_of_study": {"type": ["integer", "null"]},
            "semester": {"type": ["integer", "null"]},
            "standard_duration_years": {"type": ["integer", "null"]},
            "credits_obtained_year": {"type": ["number", "null"]},
            "credits_obtained_total": {"type": ["number", "null"]},
        },
    },
    "ScholarshipResult": {
        "type": "object",
        "description": "Scholarship calculation outcome.",
        "required": [
            "weighted_average",
            "total_credits_included",
            "total_weighted_sum",
            "gradeable_results_count",
            "base_checks",
            "base_eligible",
            "groups",
            "best_group",
            "amount_kc",
            "rule_version",
            "effective_from",
        ],
        "properties": {
            "weighted_average": {"type": ["number", "null"]},
            "total_credits_included": {"type": "number"},
            "total_weighted_sum": {"type": "number"},
            "gradeable_results_count": {"type": "integer"},
            "base_checks": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "base_eligible": {"type": "boolean"},
            "groups": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
            "best_group": {"type": ["object", "null"]},
            "amount_kc": {"type": ["integer", "null"], "description": "Scholarship amount in CZK."},
            "rule_version": {"type": "string"},
            "effective_from": {"type": "string"},
            "period_id": {"type": ["integer", "null"]},
            "result_id": {"type": ["integer", "null"]},
        },
    },
    "RecodexStatus": {
        "type": "object",
        "description": "ReCodEx sync state.",
        "required": ["status", "last_synced"],
        "properties": {
            "status": {"type": "string", "examples": ["ok"]},
            "last_synced": {"type": ["string", "null"], "description": "Timestamp of the last imported submission."},
        },
    },
    "RecodexSyncResult": {
        "type": "object",
        "required": ["status", "job_id", "synced"],
        "properties": {
            "status": {"type": "string", "examples": ["ok"]},
            "job_id": {"type": "string"},
            "synced": {"type": "object", "additionalProperties": {"type": "integer"}},
        },
    },
    "RecodexSyncRequest": {
        "type": "object",
        "properties": {
            "instance_ids": {
                "type": ["array", "null"],
                "items": {"type": "string"},
                "description": "Limit the sync to these course instances; all visible ones are synced otherwise.",
            }
        },
    },
    "OwlPost": {
        "type": "object",
        "description": "One post in an OWL topic thread.",
        "required": ["post_key"],
        "properties": {
            "post_key": {"type": "string"},
            "author": {"type": ["string", "null"]},
            "kind": {"type": ["string", "null"]},
            "posted_at": {"type": ["string", "null"], "description": "Local time, `YYYY-MM-DDTHH:MM`."},
            "posted_at_raw": {"type": ["string", "null"]},
            "points": {"type": ["number", "null"]},
            "points_raw": {"type": ["string", "null"]},
            "comment": {"type": ["string", "null"]},
        },
    },
    "OwlTopic": {
        "type": "object",
        "description": "One OWL topic (homework, exam, …) with its thread.",
        "required": ["tident", "title"],
        "properties": {
            "tident": {"type": "string"},
            "title": {"type": "string"},
            "url": {"type": ["string", "null"]},
            "deadline": {"type": ["string", "null"]},
            "deadline_raw": {"type": ["string", "null"]},
            "points": {"type": ["number", "null"]},
            "points_raw": {"type": ["string", "null"]},
            "max_points": {"type": ["number", "null"]},
            "binary": {"type": "boolean"},
            "position": {"type": ["integer", "null"]},
            "posts": {"type": "array", "items": _ref("OwlPost")},
        },
    },
    "OwlCourse": {
        "type": "object",
        "description": "One OWL course with its stored topics.",
        "required": ["sident", "cident", "name", "topics"],
        "properties": {
            "sident": {"type": "string"},
            "cident": {"type": "string"},
            "name": {"type": "string"},
            "semester": {"type": ["string", "null"]},
            "url": {"type": ["string", "null"]},
            "is_teacher": {"type": "boolean"},
            "total_points": {"type": ["number", "null"]},
            "total_max": {"type": ["number", "null"]},
            "pass_threshold": {"type": ["number", "null"]},
            "synced_at": {"type": ["string", "null"]},
            "topics": {"type": "array", "items": _ref("OwlTopic")},
        },
    },
    "OwlOverview": {
        "type": "object",
        "description": "Stored OWL snapshot plus credential state (no secret is exposed).",
        "required": ["status", "configured", "auth_mode", "courses", "counts"],
        "properties": {
            "status": {"type": "string", "examples": ["ok"]},
            "configured": {"type": "boolean"},
            "auth_mode": {"type": ["string", "null"], "enum": ["access_key", "session_cookie", None]},
            "last_synced": {"type": ["string", "null"]},
            "last_run": {"type": ["object", "null"], "additionalProperties": True},
            "counts": {"type": "object", "additionalProperties": {"type": "integer"}},
            "courses": {"type": "array", "items": _ref("OwlCourse")},
        },
    },
    "OwlSyncResult": {
        "type": "object",
        "required": ["status", "job_id", "synced"],
        "properties": {
            "status": {"type": "string", "examples": ["ok"]},
            "job_id": {"type": "string"},
            "synced": {"type": "object", "additionalProperties": {"type": "integer"}},
        },
    },
    "SisGrade": {
        "type": "object",
        "description": "One normalized grade row from the SIS export.",
        "required": [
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
        ],
        "properties": {
            "id": {"type": "integer"},
            "course_code": {"type": ["string", "null"]},
            "course_name": {"type": ["string", "null"]},
            "semester": {"type": ["string", "null"]},
            "control_type": {"type": ["string", "null"]},
            "grade_value": {"type": ["number", "string", "null"]},
            "credits": {"type": ["number", "null"]},
            "recognized": {"type": ["boolean", "null"]},
            "attempt": {"type": ["integer", "null"]},
            "passed": {"type": ["boolean", "null"]},
            "imported_at": {"type": ["string", "null"]},
            "source": {"type": ["string", "null"]},
            "checksum": {"type": ["string", "null"]},
            "parsed_at": {"type": ["string", "null"]},
        },
    },
    "SisGradeList": {
        "type": "object",
        "required": ["grades", "next_cursor"],
        "properties": {
            "grades": {"type": "array", "items": _ref("SisGrade")},
            "next_cursor": {"type": ["string", "null"]},
        },
    },
    "SisImportResult": {
        "type": "object",
        "required": ["count", "inserted", "updated", "warnings", "provenance", "job_id", "grades"],
        "properties": {
            "count": {"type": "integer"},
            "inserted": {"type": "integer"},
            "updated": {"type": "integer"},
            "warnings": {"type": "array", "items": {"type": "string"}},
            "provenance": {"type": "object", "additionalProperties": True},
            "job_id": {"type": "string"},
            "grades": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        },
    },
    "ApkgImportAccepted": {
        "type": "object",
        "description": "Acknowledgement of a queued .apkg import (design/05 §5.3).",
        "required": ["status", "job_id"],
        "properties": {
            "status": {"type": "string", "examples": ["queued"]},
            "job_id": {
                "type": "string",
                "description": "Poll `GET /import/{job_id}` with this id.",
            },
        },
    },
    "ApkgImportResult": {
        "type": "object",
        "description": "Completion summary of an .apkg import (rows copied per table).",
        "required": ["merged"],
        "properties": {
            "merged": {"type": "object", "additionalProperties": {"type": "integer"}},
        },
    },
    "ImportJob": {
        "type": "object",
        "description": "Import job status. Async .apkg jobs report jobs.db status; durable import records are persisted in jobs.import_jobs.",
        "required": ["job_id", "status", "kind"],
        "properties": {
            "job_id": {"type": "string"},
            "status": {
                "type": "string",
                "enum": ["queued", "running", "completed", "failed"],
                "examples": ["completed"],
            },
            "kind": {"type": "string", "examples": ["apkg", "sis", "recodex", "owl"]},
            "run_id": {"type": "integer", "description": "jobs.db job_runs id (async imports)."},
            "run_status": {
                "type": "string",
                "description": "Raw job_runs.status for async imports.",
                "examples": ["succeeded"],
            },
            "error": {
                "type": ["string", "null"],
                "description": "Failure detail for a failed async import.",
            },
            "log": {
                "type": "array",
                "description": "Last job log entries (included on failure).",
                "items": {
                    "type": "object",
                    "properties": {
                        "ts": {"type": "string"},
                        "level": {"type": "string"},
                        "message": {"type": "string"},
                    },
                },
            },
            "summary": {"type": "object", "additionalProperties": True},
            "merged": {"type": "object", "additionalProperties": {"type": "integer"}},
            "recorded_at": {"type": "string"},
            "created_at": {"type": "string"},
            "updated_at": {"type": "string"},
        },
    },
    "ImportJobList": {
        "type": "object",
        "required": ["items"],
        "properties": {"items": {"type": "array", "items": _ref("ImportJob")}},
    },
    "Attachment": {
        "type": "object",
        "description": "A stored attachment (design/05 §5.5 drag-drop).",
        "required": ["name", "size", "sha256", "content_type", "url", "created_at"],
        "properties": {
            "name": {
                "type": "string",
                "description": "Sanitized basename actually stored (collision suffix included).",
            },
            "size": {"type": "integer", "minimum": 1, "description": "Stored size in bytes."},
            "sha256": {
                "type": "string",
                "pattern": "^[0-9a-f]{64}$",
                "description": "SHA-256 of the stored bytes.",
            },
            "content_type": {
                "type": "string",
                "description": "Mimetype derived from the stored filename.",
                "examples": ["application/pdf", "image/svg+xml", "image/png"],
            },
            "url": {
                "type": "string",
                "description": "Download URL of the stored attachment.",
                "examples": ["/api/v1/attachments/lecture.pdf"],
            },
            "created_at": {"type": "string", "description": "UTC ISO-8601 upload timestamp."},
        },
    },
    "AttachmentList": {
        "type": "object",
        "required": ["attachments"],
        "properties": {
            "attachments": {
                "type": "array",
                "description": "Stored attachments sorted by name.",
                "items": {
                    "type": "object",
                    "required": [
                        "name",
                        "size",
                        "sha256",
                        "content_type",
                        "url",
                        "modified_at",
                    ],
                    "properties": {
                        "name": {"type": "string"},
                        "size": {"type": "integer", "minimum": 1},
                        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                        "content_type": {"type": "string"},
                        "url": {"type": "string"},
                        "modified_at": {
                            "type": "string",
                            "description": "UTC ISO-8601 filesystem modification timestamp.",
                        },
                    },
                },
            }
        },
    },
    "SkillTree": {
        "type": "object",
        "description": "The full math skill tree with derived statuses (design/09 §8).",
        "required": ["branches", "nodes", "edges", "summary"],
        "properties": {
            "branches": {
                "type": "array",
                "items": _ref("SkillBranch"),
            },
            "nodes": {"type": "array", "items": _ref("SkillNode")},
            "edges": {
                "type": "array",
                "description": "Prerequisite edges, source → target.",
                "items": {
                    "type": "object",
                    "required": ["source", "target"],
                    "properties": {
                        "source": {"type": "string"},
                        "target": {"type": "string"},
                    },
                },
            },
            "summary": {
                "type": "object",
                "required": [
                    "nodes",
                    "mastered",
                    "available",
                    "locked",
                    "solved_problems",
                    "checkpoints_passed",
                    "branches",
                    "edges",
                ],
                "properties": {
                    "nodes": {"type": "integer"},
                    "mastered": {"type": "integer"},
                    "available": {"type": "integer"},
                    "locked": {"type": "integer"},
                    "solved_problems": {"type": "integer"},
                    "checkpoints_passed": {"type": "integer"},
                    "branches": {"type": "integer"},
                    "edges": {"type": "integer"},
                },
            },
        },
    },
    "SkillBranch": {
        "type": "object",
        "required": [
            "id",
            "title",
            "description",
            "node_count",
            "counts",
            "synced_at",
        ],
        "properties": {
            "id": {"type": "string"},
            "title": {"type": "string"},
            "description": {"type": "string"},
            "data_version": {"type": "integer"},
            "synced_at": {"type": "string"},
            "node_count": {"type": "integer"},
            "counts": {
                "type": "object",
                "required": ["mastered", "available", "locked"],
                "properties": {
                    "mastered": {"type": "integer"},
                    "available": {"type": "integer"},
                    "locked": {"type": "integer"},
                },
            },
        },
    },
    "SkillNode": {
        "type": "object",
        "description": "One skill, concept or checkpoint node with derived status.",
        "required": [
            "id",
            "branch",
            "name",
            "tags",
            "kind",
            "prereq",
            "unlock",
            "gate",
            "problems",
            "status",
            "progress",
        ],
        "properties": {
            "id": {"type": "string"},
            "branch": {"type": "string"},
            "name": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "kind": {
                "type": "string",
                "enum": ["concept", "skill", "checkpoint"],
            },
            "prereq": {"type": "array", "items": {"type": "string"}},
            "unlock": {"type": "array", "items": {"type": "string"}},
            "gate": {
                "type": "object",
                "properties": {
                    "min_solved": {"type": ["integer", "null"]},
                    "min_stars": {"type": ["integer", "null"]},
                    "checkpoint": {"type": ["string", "null"]},
                },
            },
            "sources": {"type": "array", "items": {"type": "object"}},
            "problems": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["id", "stars", "solved"],
                    "properties": {
                        "id": {
                            "type": "string",
                            "description": "Source-qualified id, e.g. `stovicek@w03:3.9`.",
                        },
                        "stars": {"type": "integer"},
                        "solved": {"type": "boolean"},
                        "solved_at": {"type": ["string", "null"]},
                    },
                },
            },
            "status": {
                "type": "string",
                "enum": ["mastered", "available", "locked"],
            },
            "progress": {
                "type": "object",
                "properties": {
                    "solved": {"type": "integer"},
                    "stars": {"type": "integer"},
                    "required_solved": {"type": ["integer", "null"]},
                    "required_stars": {"type": ["integer", "null"]},
                    "met": {"type": "boolean"},
                    "checkpoint_status": {"type": ["string", "null"]},
                    "score": {"type": ["number", "null"]},
                    "max_score": {"type": ["number", "null"]},
                    "attempted_at": {"type": ["string", "null"]},
                    "note": {"type": "string"},
                },
            },
        },
    },
    "SkillProgressRequest": {
        "type": "object",
        "required": ["problem_id"],
        "properties": {
            "problem_id": {
                "type": "string",
                "description": "Source-qualified problem id from the dataset.",
            },
            "evidence": {
                "type": "string",
                "description": "Optional free-form note (e.g. a solution URL).",
            },
            "solved_at": {
                "type": ["string", "null"],
                "description": "ISO-8601 timestamp; defaults to now (UTC).",
            },
        },
    },
    "SkillCheckpointRequest": {
        "type": "object",
        "required": ["status"],
        "properties": {
            "status": {
                "type": "string",
                "enum": ["passed", "failed", "not-attempted"],
            },
            "score": {"type": ["number", "null"]},
            "max_score": {"type": ["number", "null"]},
            "note": {"type": "string"},
        },
    },
    # -- study overview (design/03 §3.3.4) --------------------------------
    "StudyOverview": {
        "type": "object",
        "description": "Per-course progress plus the imported SIS grade summary.",
        "required": ["generated_at", "summary", "grades", "courses"],
        "properties": {
            "generated_at": {"type": "string"},
            "summary": _ref("StudySummary"),
            "grades": {"type": "array", "items": _ref("StudyGrade")},
            "courses": {"type": "array", "items": _ref("StudyCourse")},
        },
    },
    "StudySummary": {
        "type": "object",
        "required": [
            "credits_earned",
            "credits_attempted",
            "weighted_average",
            "graded_courses",
            "failed_courses",
            "recognized_courses",
        ],
        "properties": {
            "credits_earned": {"type": "number"},
            "credits_attempted": {"type": "number"},
            "weighted_average": {"type": ["number", "null"]},
            "graded_courses": {"type": "integer"},
            "failed_courses": {"type": "integer"},
            "recognized_courses": {"type": "integer"},
        },
    },
    "StudyGrade": {
        "type": "object",
        "description": "One normalized ``sis_grades`` row (design/03 §3.3.2).",
        "required": [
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
        ],
        "properties": {
            "id": {"type": "integer"},
            "course_code": {"type": ["string", "null"]},
            "course_name": {"type": ["string", "null"]},
            "semester": {"type": ["string", "null"]},
            "control_type": {"type": ["string", "null"]},
            "grade_value": {
                "type": ["number", "string", "null"],
                "description": "Numeric grade, letter grade, or null.",
            },
            "credits": {"type": ["number", "null"]},
            "recognized": {"type": ["boolean", "null"]},
            "attempt": {"type": ["integer", "null"]},
            "passed": {"type": ["boolean", "null"]},
            "imported_at": {"type": "string"},
            "source": {"type": "string"},
            "checksum": {"type": "string"},
            "parsed_at": {"type": "string"},
        },
    },
    "StudyCourse": {
        "type": "object",
        "description": "One course and the evidence-derived component statuses.",
        "required": [
            "id",
            "code",
            "name",
            "semester",
            "source",
            "exam_required",
            "status",
            "components",
            "assignments",
            "entries",
            "refreshed_at",
            "detail",
        ],
        "properties": {
            "id": {"type": "integer"},
            "code": {"type": "string"},
            "name": {"type": "string"},
            "semester": {"type": ["string", "null"]},
            "source": {
                "type": "string",
                "enum": ["recodex", "gsheet", "pdf", "manual"],
            },
            "exam_required": {"type": "boolean"},
            "status": {
                "type": "string",
                "enum": ["ok", "at_risk", "unknown"],
            },
            "components": {
                "type": "array",
                "items": _ref("StudyComponent"),
            },
            "assignments": {
                "type": "array",
                "items": _ref("StudyAssignment"),
            },
            "entries": {
                "type": "array",
                "items": _ref("StudyEntry"),
            },
            "refreshed_at": {"type": ["string", "null"]},
            "detail": {"type": "object"},
        },
    },
    "StudyComponent": {
        "type": "object",
        "required": [
            "component",
            "current",
            "required",
            "maximum",
            "status",
            "detail",
        ],
        "properties": {
            "component": {
                "type": "string",
                "enum": [
                    "points",
                    "assignments_passed",
                    "assessment",
                    "attendance",
                    "exam",
                ],
            },
            "current": {"type": ["number", "null"]},
            "required": {"type": ["number", "null"]},
            "maximum": {"type": ["number", "null"]},
            "status": {
                "type": "string",
                "enum": ["ok", "at_risk", "unknown"],
            },
            "detail": {"type": "object"},
        },
    },
    "StudyAssignment": {
        "type": "object",
        "required": [
            "id",
            "title",
            "due_at",
            "max_points",
            "points",
            "bonus_points",
            "total_points",
            "is_bonus",
            "tests_passed",
            "tests_total",
            "verdict",
            "status",
        ],
        "properties": {
            "id": {"type": "integer"},
            "title": {"type": "string"},
            "due_at": {"type": ["string", "null"]},
            "max_points": {"type": ["number", "null"]},
            "points": {"type": ["number", "null"]},
            "bonus_points": {"type": ["number", "null"]},
            "total_points": {"type": ["number", "null"]},
            "is_bonus": {"type": "boolean"},
            "tests_passed": {"type": ["integer", "null"]},
            "tests_total": {"type": ["integer", "null"]},
            "verdict": {"type": ["string", "null"]},
            "status": {
                "type": "string",
                "enum": ["ok", "at_risk", "unknown"],
            },
        },
    },
    "StudyEntry": {
        "type": "object",
        "description": "One manual evidence entry (assessment, absence, exam, points).",
        "required": [
            "id",
            "course_id",
            "kind",
            "name",
            "score",
            "max_score",
            "passed",
            "occurred_at",
            "note",
        ],
        "properties": {
            "id": {"type": "integer"},
            "course_id": {"type": "integer"},
            "kind": {
                "type": "string",
                "enum": ["assessment", "absence", "exam", "points"],
            },
            "name": {"type": ["string", "null"]},
            "score": {"type": ["number", "null"]},
            "max_score": {"type": ["number", "null"]},
            "passed": {"type": ["boolean", "null"]},
            "occurred_at": {"type": ["string", "null"]},
            "note": {"type": ["string", "null"]},
        },
    },
    "StudyEntryRequest": {
        "type": "object",
        "required": ["kind"],
        "properties": {
            "kind": {
                "type": "string",
                "enum": ["assessment", "absence", "exam", "points"],
            },
            "name": {"type": ["string", "null"]},
            "score": {"type": ["number", "null"]},
            "max_score": {"type": ["number", "null"]},
            "passed": {"type": ["boolean", "null"]},
            "occurred_at": {"type": ["string", "null"]},
            "note": {"type": ["string", "null"]},
        },
    },
    "StudyRequirement": {
        "type": "object",
        "required": ["component", "target", "config", "rule_version"],
        "properties": {
            "component": {
                "type": "string",
                "enum": [
                    "points",
                    "assignments_passed",
                    "assessment",
                    "attendance",
                    "exam",
                ],
            },
            "target": {"type": ["number", "null"]},
            "config": {"type": "object"},
            "rule_version": {"type": "string"},
        },
    },
    "StudyRequirementsRequest": {
        "type": "object",
        "required": ["requirements"],
        "properties": {
            "requirements": {
                "type": "array",
                "items": _ref("StudyRequirementInput"),
            },
        },
    },
    "StudyRequirementInput": {
        "type": "object",
        "required": ["component"],
        "properties": {
            "component": {
                "type": "string",
                "enum": [
                    "points",
                    "assignments_passed",
                    "assessment",
                    "attendance",
                    "exam",
                ],
            },
            "target": {"type": ["number", "null"]},
            "config": {"type": "object"},
            "rule_version": {
                "type": "string",
                "description": "Defaults to the latest rule version for the component.",
            },
        },
    },
    "StudyRequirementsResponse": {
        "type": "object",
        "required": ["requirements"],
        "properties": {
            "requirements": {
                "type": "array",
                "items": _ref("StudyRequirement"),
            },
        },
    },
    "StudyRefresh": {
        "type": "object",
        "description": "Per-course refresh outcome; failures never fail the request.",
        "required": ["status", "courses", "errors"],
        "properties": {
            "status": {
                "type": "string",
                "enum": ["ok", "partial", "error"],
            },
            "courses": {
                "type": "array",
                "items": _ref("StudyRefreshCourse"),
            },
            "errors": {"type": "array", "items": {"type": "string"}},
        },
    },
    "StudyRefreshCourse": {
        "type": "object",
        "required": ["id", "source", "status", "message"],
        "properties": {
            "id": {"type": "integer"},
            "source": {"type": "string"},
            "status": {"type": "string", "enum": ["ok", "error"]},
            "message": {"type": ["string", "null"]},
        },
    },
}

TAGS: list[dict[str, str]] = [
    {"name": "admin", "description": "Health, runtime posture and scheduled jobs."},
    {"name": "auth", "description": "Session gate (PIN/TOTP), login, logout and session status."},
    {"name": "decks", "description": "FSRS deck CRUD."},
    {"name": "cards", "description": "Card CRUD and review submission."},
    {"name": "reviews", "description": "Review history for analytics."},
    {"name": "scheduler", "description": "Study-session queue planning."},
    {"name": "imports", "description": "Anki .apkg ingestion and import-job status."},
    {"name": "mff", "description": "MFF UK integration: ReCodEx sync and SIS grades."},
    {"name": "scholarship", "description": "Scholarship calculation."},
    {"name": "study", "description": "Per-course study overview, manual evidence and thresholds."},
    {"name": "skills", "description": "Math skill tree: datasets, derived statuses, progress and checkpoints."},
    {"name": "exports", "description": "Data export archives (design/07 §7.3)."},
    {"name": "attachments", "description": "Attachment upload, listing and download (design/05 §5.5)."},
    {"name": "openapi", "description": "The OpenAPI description of this API."},
    {"name": "today", "description": "Daily dashboard and weekly review (design/10 §10.15)."},
    {"name": "plan", "description": "Areas, goals, projects and commitments (design/10 §10.14)."},
    {"name": "system", "description": "Modules, vocabularies, sources, notifications and search (design/10 §10.14)."},
    {"name": "ego", "description": "Ego Jinpachi: whole-life mentor, accountability scan, nudges and Telegram chat (design/11)."},
]


# ---------------------------------------------------------------------------
# Route documentation table
# ---------------------------------------------------------------------------

ROUTE_DOCS: dict[tuple[str, str], RouteDoc] = {
    # -- admin -------------------------------------------------------------
    ("/api/v1/admin/config", "GET"): RouteDoc(
        summary="Read runtime posture and feature flags",
        description=(
            "Returns the non-secret runtime posture (bind address, port, debug mode) and the "
            "public feature flags (including `medical_enabled` and `reauth_minutes`). "
            "Secrets (session secret, PIN, TOTP secret) are never included — "
            "flags are changed through the environment only (design/05 §5.3, design/06 §6.6)."
        ),
        tags=("admin",),
        responses={
            "200": _json_response("Current posture and feature flags.", _ref("ConfigResponse")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/admin/config", "PATCH"): RouteDoc(
        summary="Config updates are not supported",
        description=(
            "Always fails with 501: configuration is mutated through the environment, never "
            "through the API — the endpoint exists so clients get a structured error instead of "
            "a 404 (design/05 §5.3, design/06 §6.6)."
        ),
        tags=("admin",),
        responses={"501": _error_response("Config is read-only via the API.")},
    ),
    ("/api/v1/admin/health", "GET"): RouteDoc(
        summary="Liveness probe",
        description=(
            "Reports that the process is up and serving JSON. Never touches a dependency, so it "
            "stays green even when the database is broken (design/05 §5.3)."
        ),
        tags=("admin",),
        responses={
            "200": _json_response("The process is alive.", _ref("Health")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/admin/health/ready", "GET"): RouteDoc(
        summary="Readiness probe",
        description=(
            "Checks data directory and per-DB integrity, and reports scheduler/FSRS/auth/config "
            "status. Answers 200 when ready and 503 otherwise."
        ),
        tags=("admin",),
        responses={
            "200": _json_response("The service is ready to serve traffic.", _ref("Readiness")),
            "503": _json_response("Not ready — data dir missing or the database is unhealthy.", _ref("Readiness")),
        },
    ),
    ("/api/v1/admin/jobs", "GET"): RouteDoc(
        summary="List registered jobs",
        description=(
            "Lists every job known to the registry with its schedule, enabled flag, idempotency "
            "scope and a summary of the most recent run."
        ),
        tags=("admin",),
        responses={
            "200": _json_response("The registered jobs.", _ref("JobList")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/admin/jobs/<name>", "GET"): RouteDoc(
        summary="Read one job with its runs and logs",
        description=(
            "Returns the job definition plus its recent runs (at most 20) and the log lines of "
            "those runs."
        ),
        tags=("admin",),
        responses={
            "200": _json_response("The job, its runs and logs.", _ref("JobDetail")),
            "404": _error_response("No job with this name."),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/admin/jobs/<name>/run", "POST"): RouteDoc(
        summary="Run a job now",
        description=(
            "Triggers the job synchronously. Manual invocations are ad-hoc (`run_key` is null) "
            "and always execute. A job that raises is reported as `ok: false` with a 200 status; "
            "an unknown job name is a 404."
        ),
        tags=("admin",),
        request_body=_json_body(_ref("JobRunRequest"), required=False),
        responses={
            "200": _json_response("The job finished — inspect `ok` for success.", _ref("JobRunResult")),
            "404": _error_response("No job with this name."),
            "500": _error_response("Unexpected server error."),
        },
    ),
    # -- auth --------------------------------------------------------------
    ("/api/v1/auth/login", "POST"): RouteDoc(
        summary="Log in and obtain a session cookie",
        description=(
            "Validates the PIN (constant-time comparison) and, when enabled, the TOTP code, then "
            "issues the signed `session` cookie (Secure, HttpOnly, SameSite=Lax). In presence "
            "mode — no PIN and no TOTP configured — the call succeeds without credentials and "
            "still issues the cookie (design/05 §5.2). Every successful login refreshes the "
            "step-up timestamp used when `OS_REAUTH_MINUTES` is enabled (design/10 §10.21)."
        ),
        tags=("auth",),
        request_body=_json_body(_ref("LoginRequest"), required=False),
        responses={
            "200": _json_response("Logged in — the session cookie is set.", _ref("AuthStatus")),
            "400": _error_response("Malformed body or non-string credential field."),
            "401": _error_response("Invalid or missing PIN/TOTP."),
            "503": _error_response("TOTP is enabled but the configured secret is invalid."),
        },
    ),
    ("/api/v1/auth/logout", "POST"): RouteDoc(
        summary="Log out and clear the session cookie",
        description="Clears the server-side session and expires the `session` cookie.",
        tags=("auth",),
        responses={
            "200": _json_response("Logged out.", _ref("AuthStatus")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/auth/status", "GET"): RouteDoc(
        summary="Read the session state",
        description=(
            "Reports whether the caller carries an authenticated session and which factors are "
            "configured. Never exposes secrets."
        ),
        tags=("auth",),
        responses={
            "200": _json_response("The current session state.", _ref("AuthStatus")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    # -- cards -------------------------------------------------------------
    ("/api/v1/cards", "GET"): RouteDoc(
        summary="List cards",
        description=(
            "Returns cards joined with their note fields and deck name, ordered by id. Supports "
            "an optional deck filter and keyset pagination on id; `limit` defaults to 50 and is "
            "clamped to 1..1000."
        ),
        tags=("cards",),
        parameters=(
            _query("limit", dict(_LIMIT_SCHEMA), "Page size (1..1000, default 50)."),
            _query("cursor", dict(_CURSOR_SCHEMA), "Opaque cursor from a previous `next_cursor`."),
            _query("deck_id", {"type": "integer"}, "Only return cards of this deck."),
        ),
        responses={
            "200": _json_response("A page of cards.", _ref("CardList")),
            "400": _error_response("Invalid `deck_id` or cursor."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards/tags", "GET"): RouteDoc(
        summary="List available note tags",
        description=(
            "Returns distinct note tags with per-card counts, optionally limited to one deck. "
            "Powers the Review page tag menu; read-only and never writes cards or notes."
        ),
        tags=("cards",),
        parameters=(_query("deck_id", {"type": "integer"}, "Only count tags in this deck."),),
        responses={
            "200": _json_response("The available tags and their counts.", _ref("CardTagList")),
            "400": _error_response("Invalid `deck_id`."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards", "POST"): RouteDoc(
        summary="Create a card",
        description=(
            "Creates the note, the card and its FSRS state row in one transaction. `deck_id` is "
            "required and must reference an existing deck; a fresh card starts with stability 0, "
            "difficulty 0, state 0 (New) — see design/02 §2.3."
        ),
        tags=("cards",),
        request_body=_json_body(_ref("CardCreate")),
        responses={
            "201": _json_response("The created card.", _ref("Card")),
            "400": _error_response("Missing or malformed field."),
            "404": _error_response("The referenced deck does not exist."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards/<int:card_id>", "GET"): RouteDoc(
        summary="Read one card",
        description="Returns the card joined with its note fields and deck name.",
        tags=("cards",),
        responses={
            "200": _json_response("The card.", _ref("Card")),
            "404": _error_response("No card with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards/<int:card_id>", "PATCH"): RouteDoc(
        summary="Update a card",
        description=(
            "Updates card fields (`deck_id`, `ord`, `due`) and/or the shared note fields "
            "(`flds`, `sfld`, `tags`). Unknown body fields are ignored; a `deck_id` must "
            "reference an existing deck."
        ),
        tags=("cards",),
        request_body=_json_body(_ref("CardUpdate"), required=False),
        responses={
            "200": _json_response("The updated card.", _ref("Card")),
            "400": _error_response("Malformed field value."),
            "404": _error_response("No card with this id, or the target deck does not exist."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards/<int:card_id>", "DELETE"): RouteDoc(
        summary="Delete a card",
        description=(
            "Deletes the card, its FSRS state and its review rows in one transaction. The shared "
            "note is removed only when no other card references it."
        ),
        tags=("cards",),
        responses={
            "204": {"description": "The card was deleted."},
            "404": _error_response("No card with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/cards/<int:card_id>/review", "POST"): RouteDoc(
        summary="Submit a review for a card",
        description=(
            "Records a review (rating, duration) and returns the updated FSRS state. A new row "
            "yields 201; resubmitting the same `(card_id, review_time)` pair is idempotent and "
            "yields 200 with the previously persisted state (design/05 §5.4)."
        ),
        tags=("cards",),
        request_body=_json_body(_ref("ReviewRequest")),
        responses={
            "200": _json_response("Duplicate submission — the existing state is returned unchanged.", _ref("ReviewResult")),
            "201": _json_response("The review was recorded.", _ref("ReviewResult")),
            "400": _error_response("Malformed body."),
            "404": _error_response("No card with this id."),
            "422": _error_response("Invalid rating, duration or timestamp."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- decks -------------------------------------------------------------
    ("/api/v1/decks", "GET"): RouteDoc(
        summary="List decks",
        description=(
            "Returns decks ordered by id with keyset pagination; `limit` defaults to 50 and is "
            "clamped to 1..1000."
        ),
        tags=("decks",),
        parameters=(
            _query("limit", dict(_LIMIT_SCHEMA), "Page size (1..1000, default 50)."),
            _query("cursor", dict(_CURSOR_SCHEMA), "Opaque cursor from a previous `next_cursor`."),
        ),
        responses={
            "200": _json_response("A page of decks.", _ref("DeckList")),
            "400": _error_response("Invalid cursor."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/decks", "POST"): RouteDoc(
        summary="Create a deck",
        description=(
            "Creates a deck. `name` must be a non-empty string; duplicate names are allowed "
            "because the schema declares no unique constraint on `decks.name`."
        ),
        tags=("decks",),
        request_body=_json_body(_ref("DeckWrite")),
        responses={
            "201": _json_response("The created deck.", _ref("Deck")),
            "400": _error_response("`name` is missing or empty."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/decks/<int:deck_id>", "GET"): RouteDoc(
        summary="Read one deck",
        description="Returns the deck with its id and name.",
        tags=("decks",),
        responses={
            "200": _json_response("The deck.", _ref("Deck")),
            "404": _error_response("No deck with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/decks/<int:deck_id>", "PATCH"): RouteDoc(
        summary="Update a deck",
        description="Renames the deck. Unknown body fields are ignored.",
        tags=("decks",),
        request_body=_json_body(_ref("DeckWrite"), required=False),
        responses={
            "200": _json_response("The updated deck.", _ref("Deck")),
            "400": _error_response("`name` must be a non-empty string."),
            "404": _error_response("No deck with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/decks/<int:deck_id>", "DELETE"): RouteDoc(
        summary="Delete a deck",
        description=(
            "Deletes the deck and detaches its cards (`cards.deck_id` becomes null). The cards, "
            "notes, FSRS state and review history are preserved."
        ),
        tags=("decks",),
        responses={
            "204": {"description": "The deck was deleted."},
            "404": _error_response("No deck with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- exports -----------------------------------------------------------
    ("/api/v1/export", "GET"): RouteDoc(
        summary="List exports created by this process",
        description="Returns the export manifests of every archive created by this process.",
        tags=("exports",),
        responses={
            "200": _json_response("The known exports.", _ref("ExportList")),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/export", "POST"): RouteDoc(
        summary="Create an export archive",
        description=(
            "Builds a `tar.gz` archive containing the requested scopes (`fsrs`, `grades`, "
            "`jobs`, `meta`, `config`) plus a self-consistent `manifest.json`. Unsupported scopes "
            "are reported in `unsupported_scopes` instead of failing the request, and secrets "
            "are never included (design/07 §7.3)."
        ),
        tags=("exports",),
        request_body=_json_body(_ref("ExportCreateRequest"), required=False),
        responses={
            "201": _json_response("The export was created.", _ref("ExportCreated")),
            "422": _error_response("`scopes` is not a list."),
            "503": _error_response("The database is unavailable or the archive could not be built."),
        },
    ),
    ("/api/v1/export/<export_id>", "GET"): RouteDoc(
        summary="Download an export archive",
        description="Streams the export archive created by this process as an attachment.",
        tags=("exports",),
        responses={
            "200": {
                "description": "The export archive.",
                "content": {
                    "application/octet-stream": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                },
            },
            "404": _error_response("No export with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- attachments -------------------------------------------------------
    ("/api/v1/attachments", "GET"): RouteDoc(
        summary="List stored attachments",
        description=(
            "Returns the files stored under the vault's `attachments/` directory, sorted by "
            "name, with size, SHA-256, mimetype, download URL and modification time. A missing "
            "directory yields an empty list; symlinks escaping the attachments root are skipped."
        ),
        tags=("attachments",),
        responses={
            "200": _json_response("The stored attachments.", _ref("AttachmentList")),
            "500": _error_response("Unexpected server error."),
        },
    ),
    ("/api/v1/attachments", "POST"): RouteDoc(
        summary="Upload an attachment",
        description=(
            "Stores one `multipart/form-data` file under the vault's `attachments/` directory "
            "and returns 201 with its metadata. Allowed extensions: `.pdf`, `.svg`, `.png`, "
            "`.jpg`, `.jpeg`, `.webp`; the payload limit is 25 MiB. Filenames are reduced to a "
            "safe basename and collisions get a `-1`, `-2`, ... suffix instead of overwriting "
            "(design/05 §5.5, design/04 §4.7)."
        ),
        tags=("attachments",),
        request_body={
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {
                                "type": "string",
                                "format": "binary",
                                "description": "PDF, SVG or image file (max 25 MiB).",
                            }
                        },
                    }
                }
            },
        },
        responses={
            "201": _json_response("The stored attachment.", _ref("Attachment")),
            "400": _error_response(
                "Missing file/filename, empty file, invalid filename, or unsupported extension."
            ),
            "413": _error_response("The file exceeds the 25 MiB limit."),
            "500": _error_response("The attachment could not be stored."),
        },
    ),
    ("/api/v1/attachments/<path:name>", "GET"): RouteDoc(
        summary="Download an attachment",
        description=(
            "Streams a stored attachment inline (never as an attachment disposition) with the "
            "mimetype derived from its extension. Returns 404 when the file is absent or when a "
            "symlink would escape the attachments root."
        ),
        tags=("attachments",),
        responses={
            "200": {
                "description": "The stored file bytes.",
                "content": {
                    "application/pdf": {"schema": {"type": "string", "format": "binary"}},
                    "image/svg+xml": {"schema": {"type": "string", "format": "binary"}},
                    "image/png": {"schema": {"type": "string", "format": "binary"}},
                    "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                    "image/webp": {"schema": {"type": "string", "format": "binary"}},
                },
            },
            "404": _error_response("No attachment with this name."),
        },
    ),
    # -- imports -----------------------------------------------------------
    ("/api/v1/imports", "GET"): RouteDoc(
        summary="List import jobs",
        description="Returns recent durable import job records from jobs.import_jobs.",
        tags=("imports",),
        parameters=(
            _query("limit", {"type": "integer", "default": 50, "minimum": 1, "maximum": 200}, "Maximum number of jobs to return."),
        ),
        responses={
            "200": _json_response("Import jobs.", _ref("ImportJobList")),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/import/<job_id>", "GET"): RouteDoc(
        summary="Poll the status of an import job",
        description=(
            "For queued .apkg imports this reads the durable jobs.db run and reports "
            "`queued` → `running` → `completed`/`failed`, including `error` and a short "
            "`log` tail on failure. Synchronous SIS/OWL imports return durable completed records."
        ),
        tags=("imports",),
        responses={
            "200": _json_response("The import job status.", _ref("ImportJob")),
            "404": _error_response("No import job with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/import/apkg", "POST"): RouteDoc(
        summary="Queue an Anki .apkg import",
        description=(
            "Validates the upload (zip shape, apkg2fsrs availability), stages it, and enqueues "
            "the manual-only `apkg_import` job. The worker runs `apkg2fsrs export-sql` and merges "
            "the result into cards.db in one transaction (re-imports stay idempotent). Poll "
            "`GET /import/{job_id}` for progress, `merged` counts, or failure detail."
        ),
        tags=("imports",),
        request_body={
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary", "description": "The .apkg archive."}
                        },
                    }
                }
            },
        },
        responses={
            "202": _json_response("The import was queued; poll using `job_id`.", _ref("ApkgImportAccepted")),
            "400": _error_response("Missing file, missing filename, or an invalid (non-zip) archive."),
            "503": _error_response("The database or the apkg2fsrs binary is unavailable."),
        },
    ),
    # -- mff ---------------------------------------------------------------
    ("/api/v1/mff/recodex", "GET"): RouteDoc(
        summary="Read the ReCodEx sync state",
        description="Reports the timestamp of the most recently imported ReCodEx submission.",
        tags=("mff",),
        responses={
            "200": _json_response("The ReCodEx sync state.", _ref("RecodexStatus")),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/mff/recodex", "POST"): RouteDoc(
        summary="Sync ReCodEx into the local database",
        description=(
            "Read-only sync of courses, assignments and submissions. Requires "
            "`RECODEX_ACCESS_TOKEN` in the environment — the token is never read from the "
            "request body. Upstream failures surface as real errors (401/502/503), never as a "
            "fake success (design/03 §3.3.1)."
        ),
        tags=("mff",),
        request_body=_json_body(_ref("RecodexSyncRequest"), required=False),
        responses={
            "200": _json_response("The sync finished — `synced` counts rows per table.", _ref("RecodexSyncResult")),
            "400": _error_response("Malformed body."),
            "401": _error_response("The ReCodEx token is missing or rejected."),
            "502": _error_response("The ReCodEx API returned an error."),
            "503": _error_response("The database or mffkit is unavailable."),
        },
    ),
    ("/api/v1/mff/owl", "GET"): RouteDoc(
        summary="Read the stored Postal Owl snapshot",
        description=(
            "Returns courses → topics → posts from the last OWL sync, plus whether "
            "credentials are configured. This never contacts OWL and never returns the "
            "credential value."
        ),
        tags=("mff",),
        responses={
            "200": _json_response("The stored OWL snapshot.", _ref("OwlOverview")),
            "500": _error_response("The OWL snapshot could not be read."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/mff/owl", "POST"): RouteDoc(
        summary="Sync Postal Owl into the local database",
        description=(
            "Read-only sync of OWL courses, topics, deadlines, points and comment threads. "
            "Requires `OWL_ACCESS_KEY` or `OWL_SESSION_COOKIE` in the environment — "
            "credentials are never read from the request body. OWL has no student API, so "
            "the web UI is parsed; upstream failures surface as real errors (401/502/503)."
        ),
        tags=("mff",),
        responses={
            "200": _json_response("The sync finished — `synced` counts rows per table.", _ref("OwlSyncResult")),
            "401": _error_response("OWL credentials are missing or rejected."),
            "502": _error_response("OWL returned an error or an unparseable page."),
            "503": _error_response("The database, mffkit or OWL is unavailable."),
        },
    ),
    ("/api/v1/mff/sis", "GET"): RouteDoc(
        summary="List imported SIS grades",
        description=(
            "Returns normalized grade rows ordered by id, optionally filtered by semester and "
            "course code, with keyset pagination."
        ),
        tags=("mff",),
        parameters=(
            _query("limit", dict(_LIMIT_SCHEMA), "Page size (1..1000, default 50)."),
            _query("cursor", dict(_CURSOR_SCHEMA), "Opaque cursor from a previous `next_cursor`."),
            _query("semester", {"type": "string"}, "Only return grades of this semester."),
            _query("course_code", {"type": "string"}, "Only return grades of this course."),
        ),
        responses={
            "200": _json_response("A page of SIS grades.", _ref("SisGradeList")),
            "400": _error_response("Invalid cursor."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/mff/sis", "POST"): RouteDoc(
        summary="Import an SIS grade export",
        description=(
            "Parses an uploaded SIS export (CSV, JSON or XLSX) or a JSON body and upserts the "
            "normalized grades into grades.db. Returns warnings instead of failing on "
            "partially bad rows (design/05 §5.8)."
        ),
        tags=("mff",),
        request_body={
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary", "description": "CSV, JSON or XLSX export."}
                        },
                    }
                },
                "application/json": {
                    "schema": {
                        "type": "object",
                        "description": "Alternative to the file upload — the SIS payload as JSON.",
                        "additionalProperties": True,
                    }
                },
            },
        },
        responses={
            "200": _json_response("The import finished.", _ref("SisImportResult")),
            "400": _error_response("Neither a file nor a JSON body was provided, or the payload is unsupported."),
            "503": _error_response("The database or mffkit.sis is unavailable."),
        },
    ),
    # -- reviews -----------------------------------------------------------
    ("/api/v1/reviews", "GET"): RouteDoc(
        summary="List the review history",
        description=(
            "Returns review rows ordered by `(review_time, id)` ascending, optionally filtered by "
            "card, deck and an inclusive date range. Date filters accept epoch milliseconds or "
            "ISO 8601 and are compared against epoch-millisecond UTC timestamps."
        ),
        tags=("reviews",),
        parameters=(
            _query("limit", dict(_LIMIT_SCHEMA), "Page size (1..1000, default 50)."),
            _query("cursor", dict(_CURSOR_SCHEMA), "Opaque cursor from a previous `next_cursor`."),
            _query("card_id", {"type": "integer"}, "Only return reviews of this card."),
            _query("deck_id", {"type": "integer"}, "Only return reviews of cards in this deck."),
            _query(
                "start_date",
                {"type": ["string", "integer"]},
                "Inclusive lower bound — epoch milliseconds or ISO 8601.",
            ),
            _query(
                "end_date",
                {"type": ["string", "integer"]},
                "Inclusive upper bound — epoch milliseconds or ISO 8601.",
            ),
        ),
        responses={
            "200": _json_response("A page of review records.", _ref("ReviewList")),
            "400": _error_response("Invalid cursor or filter value."),
            "422": _error_response("A date filter is neither epoch milliseconds nor ISO 8601."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/reviews/<int:review_id>/undo", "POST"): RouteDoc(
        summary="Undo the newest rating on a card",
        description=(
            "Deletes the review and restores the FSRS state snapshotted before it was submitted. "
            "Streak tags are recomputed from the remaining history, preserving any tags added "
            "since the rating. Only the newest review of the card can be undone; older reviews "
            "and reviews recorded before undo support return 409."
        ),
        tags=("reviews",),
        responses={
            "200": _json_response("The rating was undone; `card` is the refreshed card.", _ref("UndoResult")),
            "404": _error_response("No review with this id."),
            "409": _error_response("The review is not the newest one or has no state snapshot."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- scheduler ---------------------------------------------------------
    ("/api/v1/scheduler/session", "POST"): RouteDoc(
        summary="Build a study session queue",
        description=(
            "Plans a deterministic study queue from an explicit card list or from a deck filter, "
            "optionally sliced by note tags so one large deck can serve many topics. Applies "
            "sibling cooldown and easy-day load balancing (design/02 §2.5)."
        ),
        tags=("scheduler",),
        request_body=_json_body(_ref("SessionRequest"), required=False),
        responses={
            "201": _json_response("The planned session.", _ref("SessionPlan")),
            "400": _error_response("Invalid tag filter."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/scheduler/plan", "GET"): RouteDoc(
        summary="Plan today's slots: reviews vs. next problem",
        description=(
            "Read-only proposal built from the FSRS review backlog and the skill DAG. "
            "Solve slots are listed first and reviews are never required before solving "
            "(design/09 §8 v2). No session is created."
        ),
        tags=("scheduler",),
        parameters=(
            _query("max_cards", {"type": "integer", "default": 20}, "Maximum review slots."),
            _query("max_solve", {"type": "integer", "default": 3}, "Maximum solve suggestions."),
            _query("deck_id", {"type": "integer"}, "Limit the review backlog to one deck."),
            _query(
                "tags",
                {"type": "string"},
                "Topic tags for the review slice. Space-separated tags, or comma-separated names containing spaces (e.g. `tachi waza,judo`).",
            ),
            _query(
                "tag_match",
                {"type": "string", "enum": ["all", "any"], "default": "all"},
                "Require all listed tags or any of them.",
            ),
        ),
        responses={
            "200": _json_response("The proposed slots and non-coercive policy.", {"type": "object"}),
            "400": _error_response("Invalid query parameter."),
            "503": _error_response("The planner is unavailable."),
        },
    ),
    ("/api/v1/scheduler/session/<session_id>", "GET"): RouteDoc(
        summary="Read a planned session",
        description="Returns the session previously created by `POST /scheduler/session`.",
        tags=("scheduler",),
        responses={
            "200": _json_response("The planned session.", _ref("SessionPlan")),
            "404": _error_response("No session with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- openapi ----------------------------------------------------------
    ("/api/v1/openapi.json", "GET"): RouteDoc(
        summary="Read the OpenAPI description of this API",
        description=(
            "Returns the OpenAPI 3.1.0 document for the whole `/api/v1` surface. The document "
            "is generated from the live Flask url_map and enriched with the hand-written "
            "metadata table, so it always matches the running service (design/05 §5.3)."
        ),
        tags=("openapi",),
        responses={
            "200": {
                "description": "The OpenAPI 3.1.0 document.",
                "content": {"application/json": {"schema": {"type": "object"}}},
            },
            "500": _error_response("Unexpected server error."),
        },
    ),
    # -- scholarship -------------------------------------------------------
    ("/api/v1/scholarship", "GET"): RouteDoc(
        summary="Evaluate the scholarship rules",
        description=(
            "Runs the mffkit scholarship calculation over the supplied result set. A GET without a "
            "body evaluates an empty result set; the result is persisted to grades.db."
        ),
        tags=("scholarship",),
        request_body=_json_body(_ref("ScholarshipRequest"), required=False),
        responses={
            "200": _json_response("The calculation result.", _ref("ScholarshipResult")),
            "400": _error_response("Malformed request payload."),
            "503": _error_response("The database or mffkit.calc is unavailable."),
        },
    ),
    ("/api/v1/scholarship", "POST"): RouteDoc(
        summary="Compute the scholarship for a result set",
        description=(
            "Runs the mffkit scholarship calculation over the supplied course results and returns "
            "the weighted average, the per-group outcomes and the awarded amount. The result is "
            "persisted to grades.db."
        ),
        tags=("scholarship",),
        request_body=_json_body(_ref("ScholarshipRequest"), required=False),
        responses={
            "200": _json_response("The calculation result.", _ref("ScholarshipResult")),
            "400": _error_response("Malformed request payload."),
            "503": _error_response("The database or mffkit.calc is unavailable."),
        },
    ),
    # -- study (design/03 §3.3.4) -----------------------------------------
    ("/api/v1/study", "GET"): RouteDoc(
        summary="Read the study overview",
        description=(
            "Combines imported SIS grades with per-course progress derived from three evidence "
            "families: ReCodEx assignments/submissions, cached gsheet/pdf progress, and manual "
            "entries. Thresholds come from the latest `course_requirements` row per component; "
            "every course carries its component statuses (`ok`/`at_risk`/`unknown`)."
        ),
        tags=("study",),
        responses={
            "200": _json_response("The per-course overview.", _ref("StudyOverview")),
            "500": _error_response("The overview could not be computed."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/study/refresh", "POST"): RouteDoc(
        summary="Refresh external point sources",
        description=(
            "Re-pulls the gsheet and pdf course sources, caches their points in "
            "`course_progress` and reports one outcome per course. Each source is isolated: a "
            "failure makes the overall status `partial` (some failed) or `error` (all failed) "
            "instead of failing the request."
        ),
        tags=("study",),
        responses={
            "200": _json_response("The per-course refresh outcome.", _ref("StudyRefresh")),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/study/courses/<int:course_id>/entries", "POST"): RouteDoc(
        summary="Add a manual study entry",
        description=(
            "Records one assessment, absence, exam or points entry for a course. Manual "
            "evidence feeds the matching component status alongside the automatic sources."
        ),
        tags=("study",),
        request_body=_json_body(_ref("StudyEntryRequest")),
        responses={
            "201": _json_response("The stored entry.", _ref("StudyEntry")),
            "400": _error_response("Malformed body or unknown entry kind."),
            "404": _error_response("No course with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/study/entries/<int:entry_id>", "DELETE"): RouteDoc(
        summary="Delete a manual study entry",
        description="Removes one manual evidence entry; the course overview is recomputed on the next read.",
        tags=("study",),
        responses={
            "204": {"description": "The entry was deleted."},
            "404": _error_response("No entry with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    ("/api/v1/study/courses/<int:course_id>/requirements", "PUT"): RouteDoc(
        summary="Upsert course thresholds",
        description=(
            "Upserts requirements on `(course_id, component, rule_version)` and returns the "
            "normalized rows. `rule_version` defaults to the latest version already stored for "
            "the component, then to the default academic-year rule version."
        ),
        tags=("study",),
        request_body=_json_body(_ref("StudyRequirementsRequest")),
        responses={
            "200": _json_response("The normalized requirements.", _ref("StudyRequirementsResponse")),
            "400": _error_response("Malformed body, unknown component, or invalid rule version."),
            "404": _error_response("No course with this id."),
            "503": _error_response("The database is unavailable."),
        },
    ),
    # -- skills (design/09 §8) --------------------------------------------
    ("/api/v1/skills", "GET"): RouteDoc(
        summary="Read the math skill tree",
        description=(
            "Returns every branch, node, prerequisite edge and the derived `mastered` / "
            "`available` / `locked` status, plus a summary. The tree is a synced snapshot of the "
            "validated `design/skill-tree/*.yaml` datasets in meta.db. Progress lives in a ledger "
            "without a foreign key to the definitions, so resyncs never erase history."
        ),
        tags=("skills",),
        responses={
            "200": _json_response("The whole skill tree.", _ref("SkillTree")),
            "503": _error_response("The datasets or the database are unavailable."),
        },
    ),
    ("/api/v1/skills/<node_id>", "GET"): RouteDoc(
        summary="Read one skill node",
        description="Returns a single node in the same shape it appears in the tree.",
        tags=("skills",),
        responses={
            "200": _json_response("The requested node.", _ref("SkillNode")),
            "404": _error_response("No node with this id."),
            "503": _error_response("The datasets or the database are unavailable."),
        },
    ),
    ("/api/v1/skills/progress", "POST"): RouteDoc(
        summary="Mark a problem solved",
        description=(
            "Records a source-qualified problem as solved for the current learner. Stars come "
            "from the dataset, never from the client. Returns the affected node with refreshed "
            "status and gate progress."
        ),
        tags=("skills",),
        request_body=_json_body(_ref("SkillProgressRequest")),
        responses={
            "200": _json_response("The updated node.", _ref("SkillNode")),
            "400": _error_response("Missing or malformed body."),
            "404": _error_response("No problem with this id in the datasets."),
            "503": _error_response("The datasets or the database are unavailable."),
        },
    ),
    ("/api/v1/skills/progress/<problem_id>", "DELETE"): RouteDoc(
        summary="Unmark a solved problem",
        description=(
            "Removes a solved mark (idempotent when it was not set). Useful when a solution was "
            "recorded by mistake; dependent nodes re-lock if the gate is no longer met."
        ),
        tags=("skills",),
        responses={
            "204": {"description": "The mark was removed."},
            "404": _error_response("No problem with this id in the datasets."),
            "503": _error_response("The datasets or the database are unavailable."),
        },
    ),
    ("/api/v1/skills/checkpoints/<node_id>", "POST"): RouteDoc(
        summary="Record a checkpoint attempt",
        description=(
            "Records `passed` / `failed` / `not-attempted` for a checkpoint node, optionally "
            "with score and note. `not-attempted` clears the attempt. Non-checkpoint nodes are "
            "rejected with 400."
        ),
        tags=("skills",),
        request_body=_json_body(_ref("SkillCheckpointRequest")),
        responses={
            "200": _json_response("The updated checkpoint node.", _ref("SkillNode")),
            "400": _error_response("Missing body, invalid status, or not a checkpoint node."),
            "404": _error_response("No node with this id."),
            "503": _error_response("The datasets or the database are unavailable."),
        },
    ),
    ("/api/v1/skills/progress/<problem_id>/mint", "POST"): RouteDoc(
        summary="Mint a concept flashcard from the skill tree",
        description=(
            "Copies one concept problem into cards.db as a fresh FSRS card (one-way "
            "tree→deck). Repeating the call returns the existing card; the skill "
            "ledger is not changed by minting."
        ),
        tags=("skills",),
        request_body=_json_body({"type": "object"}, required=False),
        responses={
            "200": _json_response("The previously minted card.", {"type": "object"}),
            "201": _json_response("The newly minted card.", {"type": "object"}),
            "400": _error_response("Problem is not a concept or body is malformed."),
            "404": _error_response("No problem with this id."),
            "503": _error_response("The skill tree or cards database is unavailable."),
        },
    ),
    ("/api/v1/skills/selfscore/import", "POST"): RouteDoc(
        summary="Import the caller's own self-scored rows",
        description=(
            "Parses pasted Řešitel / Sovička DÚ / LA-checkpoint rows via mffkit.selfscore "
            "and credits matching problems and checkpoints. Only the caller's identity "
            "rows are read; no network access. `dry_run: true` previews without writing."
        ),
        tags=("skills",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Parsed, credited and skipped rows.", {"type": "object"}),
            "400": _error_response("Malformed text, identity or options."),
            "503": _error_response("mffkit.selfscore or the database is unavailable."),
        },
    ),
    # -- Money (design/10 Phase C) ---------------------------------------
    ("/api/v1/money/accounts", "GET"): RouteDoc(
        summary="List accounts",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List accounts.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/accounts", "POST"): RouteDoc(
        summary="Create an account",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create an account.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/accounts/<int:account_id>", "PATCH"): RouteDoc(
        summary="Update an account",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update an account.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/accounts/<int:account_id>", "DELETE"): RouteDoc(
        summary="Archive an account",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Archive an account.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/balances", "GET"): RouteDoc(
        summary="List balance snapshots",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List balance snapshots.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/balances", "POST"): RouteDoc(
        summary="Add a balance snapshot",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a balance snapshot.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/balances/<int:balance_id>", "PATCH"): RouteDoc(
        summary="Update a balance snapshot",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a balance snapshot.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/balances/<int:balance_id>", "DELETE"): RouteDoc(
        summary="Delete a balance snapshot",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Delete a balance snapshot.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/categories", "GET"): RouteDoc(
        summary="List categories",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List categories.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/categories", "POST"): RouteDoc(
        summary="Create a category",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create a category.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/categories/<int:category_id>", "PATCH"): RouteDoc(
        summary="Update a category",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a category.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/categories/<int:category_id>", "DELETE"): RouteDoc(
        summary="Archive a category",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Archive a category.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/transactions", "GET"): RouteDoc(
        summary="List transactions",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List transactions.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/transactions", "POST"): RouteDoc(
        summary="Create a transaction",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create a transaction.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/transactions/<int:tx_id>", "PATCH"): RouteDoc(
        summary="Update a transaction",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a transaction.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/transactions/<int:tx_id>", "DELETE"): RouteDoc(
        summary="Delete a transaction",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Delete a transaction.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/uncategorized", "GET"): RouteDoc(
        summary="Uncategorized transactions",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Uncategorized transactions.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/imports", "POST"): RouteDoc(
        summary="Import a CSV statement",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Import a CSV statement.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/imports/<int:batch_id>", "GET"): RouteDoc(
        summary="Get an import batch",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Get an import batch.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/import-profiles", "GET"): RouteDoc(
        summary="List CSV import profiles",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List CSV import profiles.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/import-profiles", "POST"): RouteDoc(
        summary="Create a CSV import profile",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create a CSV import profile.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/import-profiles/<int:profile_id>", "PATCH"): RouteDoc(
        summary="Update a CSV import profile",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a CSV import profile.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/import-profiles/<int:profile_id>", "DELETE"): RouteDoc(
        summary="Disable a CSV import profile",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Disable a CSV import profile.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/rules", "GET"): RouteDoc(
        summary="List categorization rules",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List categorization rules.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/rules", "POST"): RouteDoc(
        summary="Create a categorization rule",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create a categorization rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/rules/<int:rule_id>", "PATCH"): RouteDoc(
        summary="Update a categorization rule",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a categorization rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/rules/<int:rule_id>", "DELETE"): RouteDoc(
        summary="Delete a categorization rule",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"204": _json_response("Delete a categorization rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/budgets", "GET"): RouteDoc(
        summary="List budgets with spend",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("List budgets with spend.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/budgets", "PUT"): RouteDoc(
        summary="Upsert a budget",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Upsert a budget.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/budgets", "POST"): RouteDoc(
        summary="Create a budget",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Create a budget.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/budgets/<int:budget_id>", "PATCH"): RouteDoc(
        summary="Update a budget",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a budget.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/overview", "GET"): RouteDoc(
        summary="Monthly money overview",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Monthly money overview.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/net-worth", "GET"): RouteDoc(
        summary="Current net worth",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Current net worth.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/net-worth/delta", "GET"): RouteDoc(
        summary="Net-worth movement",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Net-worth movement.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/recurring", "GET"): RouteDoc(
        summary="Recurring charges",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Recurring charges.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/recurring/promote", "POST"): RouteDoc(
        summary="Promote recurring series",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Promote recurring series.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/money/insights", "GET"): RouteDoc(
        summary="Money insights",
        description="Money domain endpoint (design/10 §10.9); integer minor units + ISO-4217 (D7).",
        tags=("money",),
        responses={"200": _json_response("Money insights.", {"type": "object"}),
                   "400": _error_response("Invalid payload."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    # -- Body (design/10 Phase D) ----------------------------------------
    ("/api/v1/body/measurements", "GET"): RouteDoc(
        summary="List body measurements",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("List body measurements.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/measurements", "POST"): RouteDoc(
        summary="Record a measurement",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Record a measurement.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/measurements/bulk", "POST"): RouteDoc(
        summary="Bulk-record measurements",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Bulk-record measurements.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/measurements/<int:measurement_id>", "DELETE"): RouteDoc(
        summary="Delete a measurement",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"204": _json_response("Delete a measurement.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/summary", "GET"): RouteDoc(
        summary="Aggregated Body summary",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("Aggregated Body summary.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/workouts", "GET"): RouteDoc(
        summary="List workouts",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("List workouts.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/workouts", "POST"): RouteDoc(
        summary="Record a workout",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Record a workout.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/workouts/<int:workout_id>", "PATCH"): RouteDoc(
        summary="Update a workout",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a workout.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/workouts/<int:workout_id>", "DELETE"): RouteDoc(
        summary="Delete a workout",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"204": _json_response("Delete a workout.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/nutrition", "GET"): RouteDoc(
        summary="List nutrition entries",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("List nutrition entries.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/nutrition", "POST"): RouteDoc(
        summary="Add a nutrition entry",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a nutrition entry.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/nutrition/<int:entry_id>", "PATCH"): RouteDoc(
        summary="Update a nutrition entry",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a nutrition entry.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/nutrition/<int:entry_id>", "DELETE"): RouteDoc(
        summary="Delete a nutrition entry",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"204": _json_response("Delete a nutrition entry.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/foods/search", "GET"): RouteDoc(
        summary="Search the offline food cache",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("Search the offline food cache.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/medical", "GET"): RouteDoc(
        summary="List medical records (gated)",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        responses={"200": _json_response("List medical records (gated).", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    ("/api/v1/body/medical", "POST"): RouteDoc(
        summary="Add a medical record (gated)",
        description="Body domain endpoint (design/10 §10.10); vocabulary-driven kinds, source-tagged (device/form/journal).",
        tags=("body",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a medical record (gated).", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row, module disabled, or medical export unavailable.")},
    ),
    # -- Mind (design/10 Phase E) ----------------------------------------
    ("/api/v1/mind/journal", "GET"): RouteDoc(
        summary="List indexed journal entries",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"200": _json_response("List indexed journal entries.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/journal/<day>", "GET"): RouteDoc(
        summary="Read one journal day from the vault",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"200": _json_response("Read one journal day from the vault.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/journal/reindex", "POST"): RouteDoc(
        summary="Reindex the journal vault",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Reindex the journal vault.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/reading", "GET"): RouteDoc(
        summary="List reading items",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"200": _json_response("List reading items.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/reading", "POST"): RouteDoc(
        summary="Add a reading item",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a reading item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/reading/<int:item_id>", "PATCH"): RouteDoc(
        summary="Update a reading item",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a reading item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/reading/<int:item_id>", "DELETE"): RouteDoc(
        summary="Delete a reading item",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"204": _json_response("Delete a reading item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/learning", "GET"): RouteDoc(
        summary="List learning tracks",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"200": _json_response("List learning tracks.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/learning", "POST"): RouteDoc(
        summary="Add a learning track",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a learning track.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/learning/<int:track_id>", "PATCH"): RouteDoc(
        summary="Update a learning track",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a learning track.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/mind/learning/<int:track_id>", "DELETE"): RouteDoc(
        summary="Delete a learning track",
        description="Mind domain endpoint (design/10 §10.11); journal content stays in the filesystem vault (D1).",
        tags=("mind",),
        responses={"204": _json_response("Delete a learning track.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    # -- Life (design/10 Phase F) ----------------------------------------
    ("/api/v1/life/contacts", "GET"): RouteDoc(
        summary="List contacts",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("List contacts.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/contacts", "POST"): RouteDoc(
        summary="Add a contact",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a contact.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/contacts/<int:contact_id>", "PATCH"): RouteDoc(
        summary="Update a contact",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a contact.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/contacts/<int:contact_id>", "DELETE"): RouteDoc(
        summary="Delete a contact",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"204": _json_response("Delete a contact.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/contacts/<int:contact_id>/interactions", "GET"): RouteDoc(
        summary="List contact interactions",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("List contact interactions.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/contacts/<int:contact_id>/interactions", "POST"): RouteDoc(
        summary="Log a contact interaction",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Log a contact interaction.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/birthdays", "GET"): RouteDoc(
        summary="Upcoming birthdays in the next N days",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("Upcoming birthdays in the next N days.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/documents", "GET"): RouteDoc(
        summary="List documents",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("List documents.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/documents/expiring", "GET"): RouteDoc(
        summary="Documents expiring in the next N days",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("Documents expiring in the next N days.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/documents", "POST"): RouteDoc(
        summary="Add a document",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a document.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/documents/<int:document_id>", "PATCH"): RouteDoc(
        summary="Update a document",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a document.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/documents/<int:document_id>", "DELETE"): RouteDoc(
        summary="Delete a document",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"204": _json_response("Delete a document.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/inventory", "GET"): RouteDoc(
        summary="List inventory items",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("List inventory items.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/inventory", "POST"): RouteDoc(
        summary="Add an inventory item",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add an inventory item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/inventory/<int:item_id>", "PATCH"): RouteDoc(
        summary="Update an inventory item",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update an inventory item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/inventory/<int:item_id>", "DELETE"): RouteDoc(
        summary="Delete an inventory item",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"204": _json_response("Delete an inventory item.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/maintenance", "GET"): RouteDoc(
        summary="List maintenance rules",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("List maintenance rules.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/maintenance/due", "GET"): RouteDoc(
        summary="Maintenance due in the next N days",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"200": _json_response("Maintenance due in the next N days.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/maintenance", "POST"): RouteDoc(
        summary="Add a maintenance rule",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Add a maintenance rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/maintenance/<int:rule_id>", "PATCH"): RouteDoc(
        summary="Update a maintenance rule",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Update a maintenance rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    ("/api/v1/life/maintenance/<int:rule_id>", "DELETE"): RouteDoc(
        summary="Delete a maintenance rule",
        description="Life domain endpoint (design/10 §10.12); 14-day alerts are derived at read time.",
        tags=("life",),
        responses={"204": _json_response("Delete a maintenance rule.", {"type": "object"}),
                   "400": _error_response("Invalid payload or unknown vocabulary value."),
                   "404": _error_response("No such row or module disabled.")},
    ),
    # -- Life OS (design/10) ---------------------------------------------
    ("/api/v1/time/calendars", "GET"): RouteDoc(
        summary="List calendars",
        description="Enabled calendars. Remote calendars are read-only (D9).",
        tags=("time",),
        responses={"200": _json_response("List calendars.", {"type": "object"})},
    ),
    ("/api/v1/time/calendars", "POST"): RouteDoc(
        summary="Create a calendar",
        description="Local calendars are writeable; remote sources are read-only.",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Created calendar.", {"type": "object"}),
            "400": _error_response("Invalid calendar definition."),
        },
    ),
    ("/api/v1/time/events", "GET"): RouteDoc(
        summary="List events",
        description="Events in a time window, optionally filtered by calendar and text.",
        tags=("time",),
        responses={"200": _json_response("List events.", {"type": "object"})},
    ),
    ("/api/v1/time/events", "POST"): RouteDoc(
        summary="Create a local event",
        description="Creates an event on a local, writeable calendar and queues one-way push.",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Created event.", {"type": "object"}),
            "400": _error_response("Invalid event or non-local calendar."),
            "409": _error_response("Calendar is read-only."),
        },
    ),
    ("/api/v1/time/agenda", "GET"): RouteDoc(
        summary="Agenda",
        description="Events grouped by day for the requested window.",
        tags=("time",),
        responses={"200": _json_response("Agenda days.", {"type": "object"})},
    ),
    ("/api/v1/time/free-slots", "GET"): RouteDoc(
        summary="Free slots",
        description="Gaps of at least `minutes` length inside working hours.",
        tags=("time",),
        responses={"200": _json_response("Free slots.", {"type": "object"})},
    ),
    ("/api/v1/time/plan/suggest", "GET"): RouteDoc(
        summary="Suggest a daily plan",
        description=(
            "Read-only T7 suggestion (design/10 §10.8): ranks due/overdue commitments by "
            "priority and fits their estimates into free work slots for `date` "
            "(default today). Nothing is scheduled — the client sets `scheduled_date` "
            "to accept a suggestion."
        ),
        tags=("time",),
        responses={"200": _json_response("Day slots and commitment suggestions.", {"type": "object"})},
    ),
    ("/api/v1/time/entries", "GET"): RouteDoc(
        summary="List time entries",
        description="Manual timer entries; `active=1` returns the running timer.",
        tags=("time",),
        responses={"200": _json_response("List entries.", {"type": "object"})},
    ),
    ("/api/v1/time/entries/start", "POST"): RouteDoc(
        summary="Start the timer",
        description="One active manual timer at a time (O4).",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Started entry.", {"type": "object"}),
            "409": _error_response("A timer is already running."),
        },
    ),
    ("/api/v1/time/entries/<int:entry_id>/stop", "POST"): RouteDoc(
        summary="Stop the timer",
        description="Closes the entry and computes duration in minutes.",
        tags=("time",),
        responses={"200": _json_response("Stopped entry.", {"type": "object"})},
    ),
    ("/api/v1/time/summary", "GET"): RouteDoc(
        summary="Time summary",
        description="Derived minutes from events, completed commitments and study reviews (D10).",
        tags=("time",),
        responses={"200": _json_response("Aggregated totals.", {"type": "object"})},
    ),
    ("/api/v1/time/calendars/<int:calendar_id>", "PATCH"): RouteDoc(
        summary="Update a calendar",
        description="Editable metadata; remote sources stay read-only.",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Updated calendar.", {"type": "object"}),
                   "404": _error_response("No such calendar.")},
    ),
    ("/api/v1/time/calendars/<int:calendar_id>", "DELETE"): RouteDoc(
        summary="Disable a calendar",
        description="Disables (archives) a calendar; events remain in the database.",
        tags=("time",),
        responses={"204": _json_response("Calendar disabled.", {"type": "null"}),
                   "404": _error_response("No such calendar.")},
    ),
    ("/api/v1/time/calendars/<int:calendar_id>/sync", "POST"): RouteDoc(
        summary="Sync one imported calendar",
        description="Replaces the materialized now-30d..now+365d window from the ICS source.",
        tags=("time",),
        responses={"200": _json_response("Sync counters.", {"type": "object"}),
                   "404": _error_response("No such calendar.")},
    ),
    ("/api/v1/time/events/<int:event_id>", "GET"): RouteDoc(
        summary="Get an event",
        description="Returns one event with decoded meta, attendees and reminders.",
        tags=("time",),
        responses={"200": _json_response("Event.", {"type": "object"}),
                   "404": _error_response("No such event.")},
    ),
    ("/api/v1/time/events/<int:event_id>", "PATCH"): RouteDoc(
        summary="Update a local event",
        description="Only local, writeable calendar events can be changed (D9).",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Updated event.", {"type": "object"}),
                   "409": _error_response("Calendar is read-only.")},
    ),
    ("/api/v1/time/events/<int:event_id>", "DELETE"): RouteDoc(
        summary="Delete a local event",
        description="Soft-deletes the event and queues the one-way push removal.",
        tags=("time",),
        responses={"204": _json_response("Event deleted.", {"type": "null"})},
    ),
    ("/api/v1/time/entries", "POST"): RouteDoc(
        summary="Create a manual time entry",
        description="Explicitly logs time; duration is derived from start/end when omitted.",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Created entry.", {"type": "object"})},
    ),
    ("/api/v1/time/entries/<int:entry_id>", "PATCH"): RouteDoc(
        summary="Update a time entry",
        description="Correct a manually logged entry.",
        tags=("time",),
        request_body=_json_body({"type": "object"}),
        responses={"200": _json_response("Updated entry.", {"type": "object"})},
    ),
    ("/api/v1/time/entries/<int:entry_id>", "DELETE"): RouteDoc(
        summary="Delete a time entry",
        description="Soft-deletes a manual entry.",
        tags=("time",),
        responses={"204": _json_response("Entry deleted.", {"type": "null"})},
    ),
    ("/api/v1/today", "GET"): RouteDoc(
        summary="Today dashboard",
        description=(
            "Aggregates overdue and today's plan items, habits, deadlines, study items and notifications. Each module block is loaded independently so one failure becomes an error block instead of a 500."
        ),
        tags=("today",),
        responses={
            "200": _json_response("Today dashboard.", {"type": "object"}),
        },
    ),
    ("/api/v1/review/weekly", "GET"): RouteDoc(
        summary="Weekly review",
        description=(
            "Goals, projects, completed work, habit adherence and study items for a week, plus prompts for the domains that ship later."
        ),
        tags=("today",),
        responses={
            "200": _json_response("Weekly review.", {"type": "object"}),
        },
    ),
    ("/api/v1/plan/areas", "GET"): RouteDoc(
        summary="List areas",
        description=(
            "Areas are the 'why' behind commitments (O2); there is no separate why field. Archived areas are omitted."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List areas.", {"type": "object"}),
        },
    ),
    ("/api/v1/plan/areas", "POST"): RouteDoc(
        summary="Create an area",
        description=(
            "Creates an area; the slug is generated from the name unless supplied explicitly."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Create an area.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "409": _error_response("Conflict with the current state."),
        },
    ),
    ("/api/v1/plan/areas/<int:area_id>", "PATCH"): RouteDoc(
        summary="Update an area",
        description=(
            "Updates the mutable fields of an area (name, kind, color, position, meta)."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Update an area.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/areas/<int:area_id>", "DELETE"): RouteDoc(
        summary="Archive an area",
        description=(
            "Archives an area instead of deleting it; existing commitments are left intact."
        ),
        tags=("plan",),
        responses={
            "204": {"description": "The operation succeeded."},
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/goals", "GET"): RouteDoc(
        summary="List goals",
        description=(
            "Lists non-archived goals, optionally filtered by area."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List goals.", {"type": "object"}),
        },
    ),
    ("/api/v1/plan/goals", "POST"): RouteDoc(
        summary="Create a goal",
        description=(
            "Creates a goal with a horizon, optional target date and manual or derived progress."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Create a goal.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/goals/<int:goal_id>", "PATCH"): RouteDoc(
        summary="Update a goal",
        description=(
            "Updates a goal's title, description, status, progress or area."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Update a goal.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/goals/<int:goal_id>", "DELETE"): RouteDoc(
        summary="Archive a goal",
        description=(
            "Archives a goal without touching its projects or commitments."
        ),
        tags=("plan",),
        responses={
            "204": {"description": "The operation succeeded."},
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/projects", "GET"): RouteDoc(
        summary="List projects",
        description=(
            "Lists non-archived projects, optionally filtered by area or goal."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List projects.", {"type": "object"}),
        },
    ),
    ("/api/v1/plan/projects", "POST"): RouteDoc(
        summary="Create a project",
        description=(
            "Creates a project in an area, optionally attached to a goal."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Create a project.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/projects/<int:project_id>", "PATCH"): RouteDoc(
        summary="Update a project",
        description=(
            "Updates a project's title, description, status, dates or parent area/goal."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Update a project.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/projects/<int:project_id>", "DELETE"): RouteDoc(
        summary="Archive a project",
        description=(
            "Archives a project without deleting its commitments."
        ),
        tags=("plan",),
        responses={
            "204": {"description": "The operation succeeded."},
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments", "GET"): RouteDoc(
        summary="List commitments",
        description=(
            "Filtered, keyset-paginated commitment list. The Eisenhower quadrant is derived from importance × urgency, never stored."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List commitments.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
        },
    ),
    ("/api/v1/plan/commitments", "POST"): RouteDoc(
        summary="Capture a commitment",
        description=(
            "Title is the only required field: the item lands in the Inbox area. Due items also create pending in-app and email notices."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Capture a commitment.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>", "PATCH"): RouteDoc(
        summary="Update a commitment",
        description=(
            "Updates any mutable field of a commitment and refreshes the search index."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Update a commitment.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>", "DELETE"): RouteDoc(
        summary="Delete a commitment",
        description=(
            "Soft-deletes a commitment and removes it from the search index."
        ),
        tags=("plan",),
        responses={
            "204": {"description": "The operation succeeded."},
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/complete", "POST"): RouteDoc(
        summary="Complete a commitment",
        description=(
            "Marks a one-off commitment done, or logs one occurrence of a recurring one."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Complete a commitment.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/reopen", "POST"): RouteDoc(
        summary="Reopen a commitment",
        description=(
            "Returns a completed commitment to the todo state."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("Reopen a commitment.", {"type": "object"}),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/log", "POST"): RouteDoc(
        summary="Log an occurrence",
        description=(
            "Records a habit/recurring occurrence as done, partial or skipped. A skipped log requires a reason."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Log an occurrence.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/reschedule", "POST"): RouteDoc(
        summary="Reschedule a commitment",
        description=(
            "Changes the due date/time or scheduled date of a commitment."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Reschedule a commitment.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/dependencies", "GET"): RouteDoc(
        summary="List dependencies",
        description=(
            "Returns outgoing dependencies and incoming blockers for a commitment."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List dependencies.", {"type": "object"}),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/dependencies", "POST"): RouteDoc(
        summary="Add a dependency",
        description=(
            "Adds a dependency after rejecting self-references and cycles."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Add a dependency.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
            "409": _error_response("Conflict with the current state."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/dependencies/<int:dep_id>", "DELETE"): RouteDoc(
        summary="Remove a dependency",
        description=(
            "Removes one outgoing dependency by its id."
        ),
        tags=("plan",),
        responses={
            "204": {"description": "The operation succeeded."},
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/commitments/<int:commitment_id>/tags", "PUT"): RouteDoc(
        summary="Set commitment tags",
        description=(
            "Replaces the tag set of a commitment with the supplied tag ids."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Set commitment tags.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/inbox", "GET"): RouteDoc(
        summary="List the inbox",
        description=(
            "Captured items awaiting triage (status = inbox)."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List the inbox.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
        },
    ),
    ("/api/v1/plan/inbox/<int:commitment_id>/triage", "POST"): RouteDoc(
        summary="Triage an inbox item",
        description=(
            "Assigns meaning to a captured item (kind, area, goal, project, importance, urgency, due date) and moves it to todo."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Triage an inbox item.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/tags", "GET"): RouteDoc(
        summary="List tags",
        description=(
            "All tags ordered by name."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("List tags.", {"type": "object"}),
        },
    ),
    ("/api/v1/plan/tags", "POST"): RouteDoc(
        summary="Create a tag",
        description=(
            "Creates a tag; names are unique."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Create a tag.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "409": _error_response("Conflict with the current state."),
        },
    ),
    ("/api/v1/plan/habits/adherence", "GET"): RouteDoc(
        summary="Habit adherence",
        description=(
            "Per-habit adherence, streak and skip reasons for a date window (defaults to the last seven days)."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("Habit adherence.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
        },
    ),
    ("/api/v1/plan/views/<view>", "GET"): RouteDoc(
        summary="Plan view",
        description=(
            "Derived views: today, board (columns by status) or calendar (items in a date range)."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("Plan view.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/plan/study-items", "GET"): RouteDoc(
        summary="Study union items",
        description=(
            "Study deadlines and exams unioned from grades.db at read time; they are never copied into life.db (D12)."
        ),
        tags=("plan",),
        responses={
            "200": _json_response("Study union items.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
        },
    ),
    ("/api/v1/plan/study-items/<path:ref>/complete", "POST"): RouteDoc(
        summary="Complete a study item",
        description=(
            "Delegates completion back to the study domain, writing evidence into grades.db; idempotent (O5)."
        ),
        tags=("plan",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Complete a study item.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/system/modules", "GET"): RouteDoc(
        summary="List modules",
        description=(
            "Module enablement state; disabling a module 404s its endpoints while keeping its data intact (D14)."
        ),
        tags=("system",),
        responses={
            "200": _json_response("List modules.", {"type": "object"}),
        },
    ),
    ("/api/v1/system/modules/<name>", "PATCH"): RouteDoc(
        summary="Toggle a module",
        description=(
            "Enables or disables a module, or changes its position."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Toggle a module.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/system/vocabularies", "GET"): RouteDoc(
        summary="List vocabularies",
        description=(
            "Fixed-schema vocabularies (D11), optionally filtered by namespace."
        ),
        tags=("system",),
        responses={
            "200": _json_response("List vocabularies.", {"type": "object"}),
        },
    ),
    ("/api/v1/system/vocabularies/<int:vocab_id>", "PATCH"): RouteDoc(
        summary="Update a vocabulary entry",
        description=(
            "Changes the label, value, active flag or position of a vocabulary entry."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Update a vocabulary entry.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/system/sources", "GET"): RouteDoc(
        summary="List sources",
        description=(
            "Integration sources, sync health and secret-free config/manual-fallback hints."
        ),
        tags=("system",),
        responses={
            "200": _json_response("List sources.", {"type": "object"}),
        },
    ),
    ("/api/v1/system/sources/<int:source_id>", "PATCH"): RouteDoc(
        summary="Enable or disable a source",
        description=(
            "Kill switch for one integration; a disabled source 409s on manual sync."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Updated source.", {"type": "object"}),
            "400": _error_response("enabled must be a boolean."),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/system/sources/<int:source_id>/sync", "POST"): RouteDoc(
        summary="Run a manual source sync",
        description=(
            "Runs the source adapter and records ok/skipped/error health; failures "
            "degrade Today gracefully and keep the manual entry path available."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Source sync result.", {"type": "object"}),
            "404": _error_response("The requested resource was not found."),
            "409": _error_response("The source is disabled."),
        },
    ),
    ("/api/v1/system/notifications", "GET"): RouteDoc(
        summary="List notifications",
        description=(
            "In-app and email notices, optionally excluding already-read ones."
        ),
        tags=("system",),
        responses={
            "200": _json_response("List notifications.", {"type": "object"}),
        },
    ),
    ("/api/v1/system/notifications/<int:notification_id>/read", "POST"): RouteDoc(
        summary="Mark a notification read",
        description=(
            "Marks one notification as read (idempotent)."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Mark a notification read.", {"type": "object"}),
            "404": _error_response("The requested resource was not found."),
        },
    ),
    ("/api/v1/system/notifications/dispatch", "POST"): RouteDoc(
        summary="Dispatch pending notices",
        description=(
            "Delivers pending email notices when SMTP is configured; reports sent/failed/skipped counts."
        ),
        tags=("system",),
        request_body=_json_body({"type": "object"}),
        responses={
            "200": _json_response("Dispatch pending notices.", {"type": "object"}),
        },
    ),
    ("/api/v1/system/search", "GET"): RouteDoc(
        summary="Search",
        description=(
            "Full-text search with diacritic folding (`zkouska` matches `Zkouška`)."
        ),
        tags=("system",),
        responses={
            "200": _json_response("Search.", {"type": "object"}),
            "400": _error_response("Invalid input or malformed body."),
        },
    ),
    ("/api/v1/system/vault/status", "GET"): RouteDoc(
        summary="Vault status",
        description=(
            "Reports journal paths and counts only; never returns journal content (design/10 §10.16)."
        ),
        tags=("system",),
        responses={
            "200": _json_response("Vault status.", {"type": "object"}),
        },
    ),
    ("/api/v1/ego/status", "GET"): RouteDoc(
        summary="Ego Jinpachi status",
        description=(
            "Non-secret configuration posture: tone, whether Gemini/Telegram are configured, quiet hours, last nudge and today's nudge count (design/11 §11.8)."
        ),
        tags=("ego",),
        responses={
            "200": _json_response("Ego status.", {"type": "object"}),
        },
    ),
    ("/api/v1/ego/messages", "GET"): RouteDoc(
        summary="Ego conversation history",
        description="Messages for one channel (`web` or `telegram`), oldest first.",
        tags=("ego",),
        parameters=(
            {"name": "channel", "in": "query", "schema": {"type": "string", "enum": ["web", "telegram"]}},
            {"name": "external_id", "in": "query", "schema": {"type": "string"}},
            {"name": "limit", "in": "query", "schema": {"type": "integer"}},
        ),
        responses={
            "200": _json_response("Conversation history.", {"type": "object"}),
            "400": _error_response("Invalid channel."),
        },
    ),
    ("/api/v1/ego/chat", "POST"): RouteDoc(
        summary="Talk to Ego Jinpachi",
        description=(
            "Stores the user turn, answers it with Gemini (or a deterministic fallback when no key is configured) and returns the reply, context summary and delivery result."
        ),
        tags=("ego",),
        request_body=_json_body(
            {
                "type": "object",
                "required": ["message"],
                "properties": {
                    "message": {"type": "string"},
                    "channel": {"type": "string", "enum": ["web", "telegram"]},
                    "external_id": {"type": "string"},
                },
            }
        ),
        responses={
            "200": _json_response("Assistant reply.", {"type": "object"}),
            "400": _error_response("Missing message or invalid channel."),
            "409": _error_response("Ego is disabled."),
        },
    ),
    ("/api/v1/ego/scan", "POST"): RouteDoc(
        summary="Run the accountability scan",
        description=(
            "Returns ranked findings (overdue commitments, missed habits, goals, study deadlines, inbox) and whether an automatic nudge is currently allowed."
        ),
        tags=("ego",),
        request_body=_json_body({"type": "object"}, required=False),
        responses={
            "200": _json_response("Scan result.", {"type": "object"}),
            "409": _error_response("Ego is disabled."),
        },
    ),
    ("/api/v1/ego/nudge", "POST"): RouteDoc(
        summary="Force a nudge",
        description=(
            "Manually triggers one accountability message, bypassing quiet hours and cooldown but keeping delivery honest (`sent`, `failed` or `skipped`)."
        ),
        tags=("ego",),
        request_body=_json_body({"type": "object"}, required=False),
        responses={
            "200": _json_response("Nudge result.", {"type": "object"}),
            "409": _error_response("Ego is disabled."),
        },
    ),
    ("/api/v1/ego/nudges", "GET"): RouteDoc(
        summary="Recent nudges",
        description="Recent accountability/daily-brief messages with their delivery status.",
        tags=("ego",),
        parameters=(
            {"name": "limit", "in": "query", "schema": {"type": "integer"}},
        ),
        responses={
            "200": _json_response("Recent nudges.", {"type": "object"}),
        },
    ),
    ("/api/v1/ego/context", "GET"): RouteDoc(
        summary="Ego context snapshot",
        description=(
            "The bounded, read-only snapshot Ego uses: overdue/today commitments, habits, goals, study deadlines, budget overruns, body summary and inbox counts."
        ),
        tags=("ego",),
        responses={
            "200": _json_response("Context snapshot.", {"type": "object"}),
        },
    ),
    ("/api/v1/ego/telegram/test", "POST"): RouteDoc(
        summary="Send a Telegram test message",
        description="Verifies the bot token/chat id; returns `skipped` when Telegram is not configured.",
        tags=("ego",),
        request_body=_json_body({"type": "object"}, required=False),
        responses={
            "200": _json_response("Delivery result.", {"type": "object"}),
            "409": _error_response("Ego is disabled."),
        },
    ),

}
