"""Default job implementations."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sqlite3
from pathlib import Path

from .registry import JobContext, JobRegistry, JobResult


def _get_logger(ctx: JobContext) -> logging.Logger:
    return ctx.logger or logging.getLogger("academic.jobs")


def _check_sis_flags():
    try:
        from mffkit.sis import SisConfig

        cfg = SisConfig.from_env()
        return cfg.SIS_ENABLED, cfg.SIS_AUTOMATION
    except Exception:
        # fallback to env
        def _b(v):
            if v is None:
                return False
            return str(v).strip().lower() in ("1", "true", "yes", "on")

        return _b(os.environ.get("SIS_ENABLED")), _b(os.environ.get("SIS_AUTOMATION"))


def _recodex_token() -> str | None:
    """Return the configured ReCodEx token, or ``None`` when unset/placeholder."""
    token = (
        os.environ.get("RECODEX_ACCESS_TOKEN")
        or os.environ.get("RECODEX_TOKEN")
        or ""
    ).strip()
    if not token or token == "<empty>":
        return None
    return token


def _sync_recodex_now(
    ctx: JobContext, logger: logging.Logger
) -> tuple[bool, str, dict[str, object]]:
    """Run one read-only ReCodEx sync; return ``(ok, message, counters)``.

    A missing token is a valid "not configured" state, not a failure: the
    job stays green and simply skips the upstream call.
    """
    token = _recodex_token()
    if token is None:
        return (
            True,
            "recodex skipped: RECODEX_ACCESS_TOKEN not configured",
            {"recodex": "skipped"},
        )
    if ctx.get_db is None:
        return (
            False,
            "recodex unavailable: database handle missing",
            {"recodex": "unavailable"},
        )
    try:
        from mffkit.recodex import ReCodexClient, ReCodexConfig

        from app.api.imports import _sync_recodex
    except Exception as e:  # pragma: no cover - defensive import guard
        return False, f"recodex unavailable: {e}", {"recodex": "unavailable"}

    try:
        config = ReCodexConfig.from_env(access_token=token)
        with ReCodexClient(config) as client:
            user_id = client.authenticated_user_id
            instances = client.list_instances()
            counts = _sync_recodex(
                ctx.get_db("grades"), client, instances, user_id
            )
    except Exception as e:
        logger.warning("ReCodEx sync failed: %s", e)
        return False, f"recodex sync failed: {e}", {"recodex": "error"}

    summary = (
        f"recodex synced: {counts.get('instances', 0)} instances, "
        f"{counts.get('assignments', 0)} assignments, "
        f"{counts.get('submissions', 0)} submissions, "
        f"{counts.get('skipped', 0)} skipped"
    )
    return True, summary, {"recodex": counts}


def mff_refresh_task(ctx: JobContext) -> JobResult:
    logger = _get_logger(ctx)
    counters: dict[str, object] = {}
    messages = []
    # Try to import mffkit components
    try:
        import mffkit  # noqa
    except Exception:
        msg = "mffkit unavailable"
        logger.error(msg)
        return JobResult(ok=False, summary=msg, counters=counters)

    # ReCodEx part
    recodex_ok, recodex_msg, recodex_counters = _sync_recodex_now(ctx, logger)
    messages.append(recodex_msg)
    counters.update(recodex_counters)

    # SIS part
    sis_enabled, sis_automation = _check_sis_flags()
    if not sis_automation or not sis_enabled:
        msg = "SIS_AUTOMATION off or disabled; SIS part skipped"
        messages.append(msg)
        logger.info(msg)
        counters["sis"] = "skipped"
    else:
        try:
            from mffkit import sis  # noqa
            messages.append("sis automation attempted (stub)")
            counters["sis"] = "attempted"
        except Exception as e:
            messages.append(f"sis unavailable: {e}")
            counters["sis"] = "unavailable"

    summary = "; ".join(messages)
    return JobResult(ok=recodex_ok, summary=summary, counters=counters)


def optimizer_task(ctx: JobContext) -> JobResult:
    logger = _get_logger(ctx)
    try:
        import fsrsx  # noqa
        logger.info("fsrsx bindings available")
        return JobResult(ok=True, summary="fsrsx optimizer hook available", counters={"fsrsx": "available"})
    except Exception as e:
        msg = f"fsrsx bindings not importable: {e}"
        logger.warning(msg)
        return JobResult(ok=True, summary=msg, counters={"fsrsx": "unavailable"})


def backups_task(ctx: JobContext) -> JobResult:
    logger = _get_logger(ctx)
    # Determine backups dir
    backups_dir = None
    try:
        if ctx.config is not None:
            backups_dir = getattr(ctx.config, "backups_dir", None) or getattr(ctx.config, "BACKUPS_DIR", None)
    except Exception:
        pass
    if backups_dir is None:
        backups_dir = os.environ.get("ACADEMIC_BACKUPS_DIR") or os.environ.get("BACKUPS_DIR")
    if backups_dir is None:
        # default
        backups_dir = Path.home() / ".local" / "share" / "academic-os" / "backups"
    backups_dir = Path(backups_dir)
    backups_dir.mkdir(parents=True, exist_ok=True)

    # Get DB paths
    db_paths = []
    try:
        from app import db

        for name in getattr(db, "DB_NAMES", ["cards", "grades", "jobs", "meta"]):
            try:
                db_paths.append(db.db_path(name))
            except Exception:
                pass
    except Exception:
        pass

    produced = []
    for src in db_paths:
        try:
            if not src.exists():
                continue
            dest = backups_dir / src.name
            # Use sqlite3 backup API for consistency
            src_conn = sqlite3.connect(str(src))
            try:
                dst_conn = sqlite3.connect(str(dest))
                try:
                    src_conn.backup(dst_conn)
                finally:
                    dst_conn.close()
            finally:
                src_conn.close()
            # compute sha256
            h = hashlib.sha256()
            with open(dest, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    h.update(chunk)
            sha_path = dest.with_suffix(dest.suffix + ".sha256")
            sha_path.write_text(f"{h.hexdigest()}  {dest.name}\n")
            produced.append(str(dest))
            logger.info("Backed up %s to %s", src, dest)
        except Exception as e:
            logger.exception("Failed to backup %s: %s", src, e)

    if not produced:
        return JobResult(ok=True, summary="no databases backed up or none found", counters={"backed_up": 0})
    return JobResult(ok=True, summary=f"backed up {len(produced)} databases", counters={"backed_up": len(produced), "files": produced})


def exports_task(ctx: JobContext) -> JobResult:
    logger = _get_logger(ctx)
    try:
        # Try to import export module from another workstream
        import app.api.exports  # noqa
        logger.info("exports module available")
        return JobResult(ok=True, summary="export-manifest row creation hook available", counters={"exports": "available"})
    except Exception as e:
        msg = f"export module absent: {e}"
        logger.info(msg)
        return JobResult(ok=True, summary=msg, counters={"exports": "unavailable"})


def health_ping_task(ctx: JobContext) -> JobResult:
    logger = _get_logger(ctx)
    url = os.environ.get("HEALTHCHECKS_URL") or os.environ.get("HEALTHCHECK_URL")
    if not url:
        logger.info("healthchecks.io URL not configured; no network call")
        return JobResult(ok=True, summary="health ping skipped (no URL configured)", counters={"pinged": False})
    # Do not make real network calls in tests; just log
    logger.info("healthchecks.io URL configured but not pinged (no network in job)")
    return JobResult(ok=True, summary="health ping configured (no-op)", counters={"pinged": False})


def register_default_jobs(registry: JobRegistry) -> None:
    registry.register(
        "mff_refresh",
        mff_refresh_task,
        description="ReCodEx + optional SIS refresh",
        # Cron (not interval) so container restarts cannot starve the first fire.
        schedule={"type": "cron", "hour": "*/6", "minute": 17},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "optimizer",
        optimizer_task,
        description="fsrsx optimizer hook",
        schedule={"type": "interval", "hours": 24},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "backups",
        backups_task,
        description="SQLite backups with checksums",
        schedule={"type": "cron", "hour": 3, "minute": 0},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "exports",
        exports_task,
        description="export-manifest row creation hook",
        schedule={"type": "interval", "hours": 12},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "health_ping",
        health_ping_task,
        description="optional healthchecks.io ping",
        schedule={"type": "interval", "minutes": 5},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
