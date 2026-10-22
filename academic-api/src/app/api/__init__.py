"""Shared `/api/v1` blueprint — the single base path for the whole API.

Design: design/05 §5.3 (base path `/api/v1`, JSON, cursor pagination).

Layout:
- ``bp`` — Blueprint named ``api``, ``url_prefix="/api/v1"``.
- ``health``, ``config_api`` and ``openapi`` blueprints are nested here at
  import time.
- Additional resource blueprints (decks, cards, reviews, ...) are nested
  lazily from ``create_app`` via :func:`register_resource`, driven by a
  try-imported module list (``app.OPTIONAL_RESOURCE_MODULES``) — modules
  owned by parallel workstreams that do not exist yet are skipped, so the
  skeleton always imports.

Resource module contract (for agents extending this package):
- expose ``bp`` or ``<module>_bp`` — a Flask ``Blueprint`` with a UNIQUE name,
- routes are relative to ``/api/v1`` (e.g. ``@bp.get("/decks")``),
- do NOT set ``url_prefix`` on the blueprint (nesting adds ``/api/v1``).

SQLite: any route touching the DB must use ``app.db.get_db()`` — connections
carry journal_mode=WAL, synchronous=NORMAL, busy_timeout=5000,
foreign_keys=ON (design/01 §1.4, design/06 §6.7). That module is owned by a
parallel workstream; import it defensively (see ``app.create_app``).
"""

from __future__ import annotations

from flask import Blueprint

from . import config_api as _config_api
from . import health as _health
from . import openapi as _openapi

__all__ = ["bp", "register_resource"]

bp = Blueprint("api", __name__, url_prefix="/api/v1")

# Core admin resources provided by this scaffold; nested once at import.
bp.register_blueprint(_health.bp)
bp.register_blueprint(_config_api.bp)
bp.register_blueprint(_openapi.bp)

# Every blueprint nested under `bp` — idempotence guard so repeated
# create_app calls (tests) never double-nest a resource.
_nested: list[Blueprint] = [_health.bp, _config_api.bp, _openapi.bp]


def register_resource(blueprint: Blueprint) -> bool:
    """Nest a resource blueprint under ``/api/v1``.

    Idempotent: nesting the same blueprint twice is a no-op. Returns True
    when the blueprint was newly nested.
    """
    if any(existing.name == blueprint.name for existing in _nested):
        return False
    bp.register_blueprint(blueprint)
    _nested.append(blueprint)
    return True
