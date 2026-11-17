"""academic-api — Flask REST API for the Unified Academic OS (Phase 4).

Usage::

    from app import create_app
    app = create_app()          # AppConfig.from_env()
    app.run()                   # bind per design/06 §6.2 (Tailscale only)

Design references: design/05 §5.2 (auth model — Tailscale-native; the auth
middleware itself is an OUT-OF-SCOPE hook point `app/auth.py`, owned by the
auth workstream), design/05 §5.3 (API under ``/api/v1``), design/01 §1.4
(SQLite DBs), design/01 §1.7 (security), design/06 §6.2 (Tailscale-only
bind), design/06 §6.6 (no secrets in git).

Responsibilities of this module:
- app factory :func:`create_app`
- JSON error handlers: domain ``ApiError`` + Flask ``HTTPException`` →
  ``{"error": {"code": ..., "message": ...}}`` (design/05 §5.8)
- registration of the shared ``/api/v1`` blueprint (``app.api``) plus
  OPTIONAL resource blueprints from :data:`OPTIONAL_RESOURCE_MODULES` —
  each is try-imported (importlib) and its blueprint is nested under
  ``/api/v1`` via ``app.api.register_resource``; absent modules are skipped
  so this foundation never hard-crashes while parallel workstreams land
- boot-time migrations: ``app.db.init_db`` is applied by the factory, so a
  freshly-booted app has its schema instead of serving "no such table" 500s
  (defensive import; the migrations themselves are idempotent —
  design/08 §104)
- boot-time scheduler: the APScheduler background scheduler is started with
  the app and stopped with it (design/08 Phase 4 task 3)
- teardown hook closing per-request DB connections via ``app.db.close_db``
  (defensive import)

SQLite expectations (ENFORCED by the `app.db` module, not here — design/01
§1.4, design/06 §6.7): all access flows through ``app.db.get_db()`` with
journal_mode=WAL, synchronous=NORMAL, busy_timeout=5000, foreign_keys=ON.
"""

from __future__ import annotations

import atexit
import importlib
import secrets
import weakref
from collections.abc import Callable, Sequence
from types import ModuleType
from typing import Protocol, cast

from flask import Blueprint, Flask, Response, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException

from .config import AppConfig
from .errors import ApiError, error_response

__all__ = ["AppConfig", "OPTIONAL_RESOURCE_MODULES", "_try_get_db", "create_app", "__version__"]
__version__ = "0.1.0"

# Resource modules under /api/v1 owned by parallel workstreams (design/05
# §5.3 resource table). Each is try-imported — missing modules are skipped,
# so this foundation never hard-crashes on absent sibling work. To add a
# resource, drop a module in app/api/ exposing `bp`/`<name>_bp` and append
# its name here. Routes on those blueprints must NOT set url_prefix (they
# nest under /api/v1 — see app/api/__init__.py docstring).
OPTIONAL_RESOURCE_MODULES: tuple[str, ...] = (
    "app.api.auth",        # /auth — auth workstream (app/auth.py hook, out of scope)
    "app.api.decks",       # /decks
    "app.api.cards",       # /cards
    "app.api.reviews",     # /reviews
    "app.api.scheduler",   # /scheduler/session
    "app.api.imports",     # /import/apkg
    "app.api.mff",         # /mff/recodex, /mff/sis
    "app.api.scholarship", # /scholarship
    "app.api.study",       # /study
    "app.api.skills",      # /skills — math skill tree (design/09 §8)
    "app.api.exports",     # /export
    "app.api.attachments", # /attachments
    "app.api.jobs",        # /admin/jobs
    # Life OS (design/10 Phase A) — Plan, platform System and the aggregated
    # Today/review surfaces. Each is registered at import time like the rest.
    "app.api.plan",        # /plan
    "app.api.time",        # /time — calendars, events, timer (design/10 Phase B)
    "app.api.money",       # /money — accounts, transactions, budgets (Phase C)
    "app.api.body",        # /body — measurements, workouts, nutrition (Phase D)
    "app.api.mind",        # /mind — journal, reading, learning (Phase E)
    "app.api.life",        # /life — contacts, documents, inventory, maintenance (Phase F)
    "app.api.system",      # /system
    "app.api.today",       # /today, /review
)

#: Health/readiness paths whose JSON payload carries the scheduler state
#: (see :func:`_register_scheduler_health_surface`).
_HEALTH_PATHS: frozenset[str] = frozenset(
    {"/api/v1/admin/health", "/api/v1/admin/health/ready"}
)


def _try_get_db() -> Callable[..., object] | None:
    """Return ``app.db.get_db`` or None — db module is a parallel workstream."""
    try:
        from app.db import get_db  # noqa: PLC0415
    except ImportError:
        return None
    return get_db


def _try_init_db() -> Callable[..., object] | None:
    """Return ``app.db.init_db`` or None — db module is a parallel workstream."""
    try:
        from app.db import init_db  # noqa: PLC0415
    except ImportError:
        return None
    return init_db


def _try_close_db(exc: BaseException | None) -> None:
    """Close per-request DB connection(s) if ``app.db.close_db`` exists."""
    try:
        from app.db import close_db  # noqa: PLC0415
    except ImportError:
        return
    try:
        close_db(exc)
    except TypeError:
        # Tolerate a close_db() signature without the exception argument.
        close_db()


def _module_blueprint(module: ModuleType) -> Blueprint | None:
    """Blueprint exported by a resource module.

    Recognizes ``bp``, ``<module>_bp``, or — as a last resort — a module
    exposing exactly one ``Blueprint`` instance.
    """
    attrs: dict[str, object] = vars(module)
    short_name = module.__name__.rsplit(".", 1)[-1]
    for key in ("bp", f"{short_name}_bp"):
        candidate = attrs.get(key)
        if isinstance(candidate, Blueprint):
            return candidate
    found: list[Blueprint] = []
    for value in attrs.values():
        if isinstance(value, Blueprint):
            found.append(value)
    return found[0] if len(found) == 1 else None


def _register_optional_resources() -> None:
    """Try-import resource modules and nest any blueprints under /api/v1."""
    # importlib (not `from app.api import ...`) keeps the static import graph
    # acyclic: this module is the package root, app.api imports back into
    # `app` (e.g. health → _try_get_db).
    api_pkg = importlib.import_module("app.api")
    register_resource = cast(
        Callable[[Blueprint], bool], getattr(api_pkg, "register_resource")
    )
    for module_name in OPTIONAL_RESOURCE_MODULES:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            # Module (or one of its deps) not present yet — expected while
            # parallel workstreams are still landing. Skip gracefully.
            continue
        resource_bp = _module_blueprint(module)
        if resource_bp is not None:
            _ = register_resource(resource_bp)


def _try_install_auth_guard(app: Flask) -> None:
    """Register the session guard from ``app.auth`` — defensive, like db edges."""
    try:
        from .auth import install_auth_guard  # noqa: PLC0415
    except ImportError:
        return
    install_auth_guard(app)


def _apply_migrations(app: Flask, cfg: AppConfig) -> None:
    """Apply the database migrations at boot (design/08 Phase 4 task 2).

    The migrations are idempotent (design/08 §104), so running them on every
    boot is safe. A failing migration is FATAL: the exception propagates and
    the boot fails loudly — a half-migrated schema must never serve traffic
    (that is exactly the "no such table: decks" outage this call prevents).

    The data directory must already exist. An absent directory means the
    storage mount is missing, and creating it here would mask that failure
    behind a healthy-looking schema (design/07 §7.2.1 — a readiness probe
    must not be able to miss a missing mount). The missing-mount case stays
    visible through ``GET /api/v1/admin/health/ready`` (503).
    """
    init_db = _try_init_db()
    if init_db is None:
        app.logger.warning("app.db is unavailable — database migrations skipped")
        return
    if not cfg.data_dir.is_dir():
        app.logger.warning(
            "Data directory %s does not exist — migrations skipped; readiness reports the missing data directory",
            cfg.data_dir,
        )
        return
    init_db(app)


def _seed_study_courses(app: Flask, cfg: AppConfig) -> None:
    """Seed the personal default courses after migrations (config-gated).

    The seed is idempotent and runs outside the schema migrations: a fresh
    database is created empty by :func:`_apply_migrations` and only the
    served app (``seed_study_courses=True``) opts into the personal data.
    Tests turn it off and seed explicitly where they need those courses.

    A seed failure is logged, not fatal: the schema is already valid and the
    API can serve an empty overview, so a personal-data problem must not take
    the whole service down. The failure is still visible in the boot log.
    """
    if not cfg.seed_study_courses:
        return
    get_db = _try_get_db()
    if get_db is None:
        return
    try:
        from app.study.seed import seed_default_courses  # noqa: PLC0415
    except ImportError:
        app.logger.warning("app.study.seed is unavailable — course seeding skipped")
        return
    try:
        with app.app_context():
            seed_default_courses(get_db("grades"))
    except Exception:  # noqa: BLE001 - seeding is best-effort at boot
        app.logger.exception("Failed to seed the default study courses")


class _Scheduler(Protocol):
    """The APScheduler surface the app factory touches."""

    @property
    def running(self) -> bool: ...

    def get_jobs(self) -> Sequence[object]: ...


class _SchedulerHandle:
    """``app.extensions``-shaped proxy for one app's scheduler.

    ``app.jobs.scheduler.shutdown_scheduler(app)`` reads the scheduler from
    ``app.extensions``; this proxy lets the factory reuse that function
    WITHOUT keeping the Flask app alive — a shutdown callback that captured
    the app would keep the app alive forever and never fire.
    """

    def __init__(self, scheduler: object) -> None:
        self.extensions: dict[str, object] = {"academic_scheduler": scheduler}


def _try_scheduler_module() -> ModuleType | None:
    """Return the ``app.jobs.scheduler`` module or None — jobs are a workstream.

    Loaded via importlib (not ``from app.jobs.scheduler import ...``) to keep
    the static import graph acyclic — ``app.jobs.tasks`` imports ``app`` back.
    """
    try:
        return importlib.import_module("app.jobs.scheduler")
    except ImportError:
        return None


def _register_scheduler_shutdown(app: Flask) -> None:
    """Bind the scheduler's lifetime to the app's — no leaked thread.

    Two independent triggers, both delegating to the idempotent
    ``app.jobs.scheduler.shutdown_scheduler``:

    - ``weakref.finalize`` — fires when the app object is garbage collected
      (the callback holds the scheduler, never the app),
    - ``atexit`` — fires at interpreter exit, for the long-lived process.
    """
    module = _try_scheduler_module()
    if module is None:
        return
    shutdown = getattr(module, "shutdown_scheduler", None)
    if shutdown is None:
        return
    stop = cast("Callable[[object], None]", shutdown)
    handle = _SchedulerHandle(app.extensions.get("academic_scheduler"))
    weakref.finalize(app, stop, handle)
    atexit.register(stop, handle)


def _start_scheduler(app: Flask) -> None:
    """Start the APScheduler background scheduler (design/08 Phase 4 task 3).

    Failure-tolerant in exactly one way: when APScheduler cannot start, the
    app still boots and serves requests, but the failure is logged
    (``app.logger.exception``) and surfaced on the health/readiness surface
    (design/08 Phase 4 exit criterion: "failures visible").
    """
    module = _try_scheduler_module()
    if module is None:
        app.logger.warning(
            "app.jobs.scheduler is unavailable — scheduled jobs are disabled"
        )
        app.extensions["academic_scheduler_error"] = "app.jobs.scheduler is unavailable"
        return
    start = getattr(module, "start_scheduler", None)
    if start is None:
        app.logger.warning(
            "app.jobs.scheduler has no start_scheduler — scheduled jobs are disabled"
        )
        app.extensions["academic_scheduler_error"] = "app.jobs.scheduler.start_scheduler is missing"
        return
    launch = cast("Callable[[Flask], _Scheduler | None]", start)
    scheduler: _Scheduler | None = None
    try:
        scheduler = launch(app)
        if scheduler is None:
            raise RuntimeError("start_scheduler returned no scheduler")
        if not scheduler.running:
            raise RuntimeError("APScheduler did not reach the running state")
    except Exception as exc:
        app.logger.exception("Job scheduler failed to start: %s", exc)
        app.extensions["academic_scheduler_error"] = str(exc) or exc.__class__.__name__
        return
    try:
        if not scheduler.get_jobs():
            app.logger.warning(
                "Job scheduler started with no registered jobs — scheduled jobs "
                "(mff refresh, optimizer, backups, exports) will not run"
            )
    except Exception:  # noqa: BLE001 — a status probe must never break boot
        pass
    _register_scheduler_shutdown(app)


def _register_scheduler_health_surface(app: Flask) -> None:
    """Expose a dead scheduler on the health/readiness endpoints.

    ``app.api.health`` is owned by another workstream, so the factory adds
    the scheduler state in an ``after_request`` hook. The payloads of
    ``/admin/health`` and ``/admin/health/ready`` gain a ``scheduler`` block
    ONLY when the scheduler failed to start — a healthy app keeps its current
    response shape. Readiness flips to 503: a dead scheduler means the
    scheduled jobs (mff refresh, optimizer, backups, exports) never run
    (design/08 Phase 4 exit criterion: "failures visible").
    """

    @app.after_request
    def _surface_scheduler_failure(response: Response) -> Response:
        error = cast("str | None", app.extensions.get("academic_scheduler_error"))
        if error is None or request.path not in _HEALTH_PATHS:
            return response
        raw = response.get_json(silent=True)
        if not isinstance(raw, dict):
            return response
        payload = cast("dict[str, object]", raw)
        payload["scheduler"] = {"status": "error", "message": str(error)}
        if request.path.endswith("/ready"):
            payload["ready"] = False
            checks = payload.get("checks")
            if isinstance(checks, dict):
                checks["scheduler"] = False
            response.status_code = 503
        response.set_data(app.json.dumps(payload))
        response.mimetype = "application/json"
        return response


def _register_error_handlers(app: Flask) -> None:
    """Map domain + HTTP errors to the structured JSON error contract."""

    @app.errorhandler(ApiError)
    def _handle_api_error(exc: ApiError):
        return error_response(exc)

    @app.errorhandler(HTTPException)
    def _handle_http_exception(exc: HTTPException):
        code = (exc.name or "error").lower().replace(" ", "_")
        message = exc.description or exc.name or "Request failed"
        return {"error": {"code": code, "message": message}}, exc.code or 500

    @app.errorhandler(Exception)
    def _handle_unexpected(exc: Exception):
        app.logger.exception("Unhandled exception", exc_info=exc)
        # Never leak internals to the client (design/01 §1.7).
        return {"error": {"code": "internal_error", "message": "Internal server error"}}, 500


def create_app(config: AppConfig | dict[str, object] | None = None) -> Flask:
    """Build the Flask app: config → migrations → blueprints → scheduler.

    ``config`` may be:
    - ``None`` (default): :meth:`AppConfig.from_env`,
    - an :class:`AppConfig` instance,
    - a plain dict for tests: ``DATA_DIR``/``data_dir`` roots the test config,
      ``TESTING``/``DEBUG`` pass straight to the Flask config.

    Boot contract:
    - the database migrations are applied, so the resource endpoints answer
      against a real schema instead of failing with "no such table"
      (a failing migration aborts the boot — see :func:`_apply_migrations`),
    - the APScheduler background scheduler runs with the app and stops with
      it, unless :attr:`AppConfig.enable_scheduler` is off.

    The app imports and starts even when ``app.db``, resource modules, or
    ``app.auth`` are absent (try-import everywhere; see module docstring).
    """
    flask_overrides: dict[str, object] = {}
    if config is None:
        cfg = AppConfig.from_env()
    elif isinstance(config, AppConfig):
        cfg = config
    else:
        data_dir = config.get("DATA_DIR") or config.get("data_dir") or "/tmp"
        cfg = AppConfig.test_config(str(data_dir))
        flask_overrides = {
            key: value
            for key, value in config.items()
            if key in ("TESTING", "DEBUG", "PROPAGATE_EXCEPTIONS")
        }

    app = Flask(__name__)
    # Keep insertion order in JSON responses (matches API docs/readability).
    provider = cast(DefaultJSONProvider, app.json)
    provider.sort_keys = False

    app.config["ACADEMIC_API"] = cfg
    app.config["VERSION"] = __version__
    # Session cookie (design/05 §5.2): Flask signs `session` with SECRET_KEY,
    # sourced from env only, never in git (design/06 §6.6). When
    # session_secret is empty (pure dev/test), fall back to an EPHEMERAL
    # per-process secret so login can still issue a signed cookie — runtime
    # generated, never hardcoded; such sessions do not survive a restart, so
    # production must set ACADEMIC_API_SESSION_SECRET.
    app.config["SECRET_KEY"] = getattr(cfg, "session_secret", "") or secrets.token_hex(32)
    # Cookie posture (design/05 §5.2): Secure + HttpOnly + SameSite=Lax.
    app.config["SESSION_COOKIE_SECURE"] = True
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    if flask_overrides:
        for key, value in flask_overrides.items():
            app.config[key] = value

    # Boot the data layer before any route can be reached: the migrations are
    # idempotent (design/08 §104) and a boot without them answers every
    # resource endpoint with "no such table" 500s.
    _apply_migrations(app, cfg)
    _seed_study_courses(app, cfg)

    # Shared /api/v1 blueprint (health + config nested at import), then any
    # optional resource blueprints — all BEFORE registering `bp` on the app.
    api_pkg = importlib.import_module("app.api")
    api_bp = cast(Blueprint, getattr(api_pkg, "bp"))

    _register_optional_resources()
    app.register_blueprint(api_bp)

    _register_error_handlers(app)
    _try_install_auth_guard(app)

    @app.teardown_appcontext
    def _teardown_db(exc: BaseException | None) -> None:
        # Closes per-request connections from app.db.get_db(); no-op until
        # the db module (parallel workstream) lands.
        _try_close_db(exc)

    # Scheduler lifecycle (design/08 Phase 4 task 3): started with the app,
    # stopped with it. Opt-out: AppConfig.enable_scheduler (off in tests).
    if cfg.enable_scheduler:
        _start_scheduler(app)
    _register_scheduler_health_surface(app)

    return app
