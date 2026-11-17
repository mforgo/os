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


# --- Life OS Phase B: journal + calendar jobs -------------------------------


def _life_conn(ctx: JobContext):
    if ctx.get_db is None:
        return None
    try:
        return ctx.get_db("life")
    except Exception:
        return None


def journal_index_task(ctx: JobContext) -> JobResult:
    """Index changed Obsidian journal notes (design/10 §10.18)."""
    logger = _get_logger(ctx)
    cfg = ctx.config
    journal_dir = getattr(cfg, "journal_dir", None)
    if journal_dir is None and os.environ.get("OS_JOURNAL_DIR"):
        from pathlib import Path

        journal_dir = Path(os.environ["OS_JOURNAL_DIR"])
    if journal_dir is None:
        return JobResult(ok=True, summary="journal index skipped: OS_JOURNAL_DIR not configured",
                         counters={"indexed": 0})
    conn = _life_conn(ctx)
    if conn is None:
        return JobResult(ok=False, summary="journal index failed: life.db unavailable")
    try:
        from app.journal.indexer import index_journal

        counters = index_journal(conn, journal_dir, logger=logger)
    except Exception as exc:  # noqa: BLE001 - job must not crash the scheduler
        logger.warning("journal index failed: %s", exc)
        return JobResult(ok=False, summary=f"journal index failed: {exc}")
    return JobResult(ok=True, summary="journal index OK", counters=counters)


def journal_summary_task(ctx: JobContext) -> JobResult:
    """Write the app-owned `_system` daily summary (design/10 §10.16)."""
    logger = _get_logger(ctx)
    cfg = ctx.config
    write_dir = getattr(cfg, "journal_write_dir", None)
    if write_dir is None and os.environ.get("OS_JOURNAL_WRITE_DIR"):
        from pathlib import Path

        write_dir = Path(os.environ["OS_JOURNAL_WRITE_DIR"])
    if write_dir is None:
        return JobResult(ok=True, summary="journal summary skipped: write dir not configured",
                         counters={"written": 0})
    conn = _life_conn(ctx)
    if conn is None:
        return JobResult(ok=False, summary="journal summary failed: life.db unavailable")
    try:
        from datetime import datetime, timezone

        from app.journal.indexer import write_system_summary

        day = datetime.now(timezone.utc).date().isoformat()
        path = write_system_summary(conn, write_dir, day)
    except Exception as exc:  # noqa: BLE001
        logger.warning("journal summary failed: %s", exc)
        return JobResult(ok=False, summary=f"journal summary failed: {exc}")
    return JobResult(ok=True, summary=f"journal summary written: {path.name}",
                     counters={"written": 1, "path": str(path)})


def calendar_sync_task(ctx: JobContext) -> JobResult:
    """Refresh all enabled imported calendars (design/10 §10.18)."""
    logger = _get_logger(ctx)
    conn = _life_conn(ctx)
    if conn is None:
        return JobResult(ok=False, summary="calendar sync failed: life.db unavailable")
    try:
        from app.time import service as time_service

        calendars = conn.execute(
            "SELECT id, name FROM calendars WHERE enabled = 1 AND source != 'local' ORDER BY id"
        ).fetchall()
    except Exception as exc:  # noqa: BLE001
        return JobResult(ok=False, summary=f"calendar sync failed: {exc}")
    counters: dict[str, object] = {"calendars": len(calendars), "added": 0, "updated": 0, "removed": 0}
    errors = 0
    for row in calendars:
        try:
            result = time_service.sync_calendar(conn, int(row["id"]))
            for key in ("added", "updated", "removed"):
                counters[key] = int(counters[key]) + int(result.get(key, 0))
        except Exception as exc:  # noqa: BLE001 - failure isolate per source
            errors += 1
            logger.warning("calendar sync failed for %s: %s", row["name"], exc)
    counters["errors"] = errors
    return JobResult(ok=errors == 0, summary=f"calendar sync OK ({len(calendars)} sources)",
                     counters=counters)


def calendar_push_task(ctx: JobContext) -> JobResult:
    """One-way local → dedicated calendar push (exactly once into an outbox).

    A remote adapter can replace the outbox sink later without changing the
    idempotency contract: each event is emitted once per (id, checksum).
    """
    logger = _get_logger(ctx)
    conn = _life_conn(ctx)
    if conn is None:
        return JobResult(ok=False, summary="calendar push failed: life.db unavailable")
    try:
        from app.time.service import _meta_dict  # local helper, stable name
    except Exception:  # pragma: no cover
        def _meta_dict(raw):  # type: ignore
            import json
            try:
                value = json.loads(raw or "{}")
                return value if isinstance(value, dict) else {}
            except Exception:
                return {}
    rows = conn.execute(
        "SELECT e.id, e.uid, e.title, e.start_at, e.end_at, e.checksum, e.deleted_at, "
        "e.meta_json, c.push_target FROM events e JOIN calendars c ON c.id = e.calendar_id "
        "WHERE c.source = 'local'"
    ).fetchall()
    pending = [row for row in rows if _meta_dict(row["meta_json"]).get("push_pending")]
    if not pending:
        return JobResult(ok=True, summary="calendar push: nothing pending",
                         counters={"queued": 0, "emitted": 0})
    data_dir = getattr(ctx.config, "data_dir", None) or os.environ.get("ACADEMIC_API_DATA_DIR", ".")
    from pathlib import Path

    outbox = Path(str(data_dir)) / "calendar_push_outbox.jsonl"
    outbox.parent.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    if outbox.exists():
        for line in outbox.read_text(encoding="utf-8").splitlines():
            try:
                import json

                seen.add(json.loads(line)["key"])
            except Exception:  # noqa: BLE001 - ignore a torn last line
                continue
    emitted = 0
    with outbox.open("a", encoding="utf-8") as handle:
        import json

        for row in pending:
            key = f"{row['id']}:{row['checksum'] or ''}"
            if key in seen:
                continue
            handle.write(json.dumps({
                "key": key,
                "event_id": row["id"],
                "uid": row["uid"],
                "title": row["title"],
                "start_at": row["start_at"],
                "end_at": row["end_at"],
                "push_target": row["push_target"],
                "delete": bool(_meta_dict(row["meta_json"]).get("push_delete")),
            }, ensure_ascii=False, sort_keys=True) + "\n")
            seen.add(key)
            emitted += 1
            from app.time.service import _set_push_pending

            _set_push_pending(conn, int(row["id"]), False)
    logger.info("calendar push emitted %d event(s) to %s", emitted, outbox)
    return JobResult(ok=True, summary=f"calendar push emitted {emitted} event(s)",
                     counters={"queued": len(pending), "emitted": emitted})


# --- Life OS Phase C: money jobs -------------------------------------------


def _finance_context(ctx: JobContext) -> tuple[Any, int | None, int | None]:
    """Return (finance connection, default account id, default profile id)."""
    conn = None
    if ctx.get_db is not None:
        try:
            conn = ctx.get_db("finance")
        except Exception:
            conn = None
    cfg = ctx.config
    account_id = getattr(cfg, "finance_default_account_id", None)
    profile_id = getattr(cfg, "finance_import_profile_id", None)
    if account_id is None and os.environ.get("OS_FINANCE_DEFAULT_ACCOUNT_ID"):
        account_id = int(os.environ["OS_FINANCE_DEFAULT_ACCOUNT_ID"])
    if profile_id is None and os.environ.get("OS_FINANCE_IMPORT_PROFILE_ID"):
        profile_id = int(os.environ["OS_FINANCE_IMPORT_PROFILE_ID"])
    return conn, account_id, profile_id


def _processed_dir(drop_dir: Path) -> Path:
    target = drop_dir / ".processed"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _finance_drop_dir(ctx: JobContext, env_name: str, attr: str, leaf: str) -> Path:
    raw = (
        os.environ.get(env_name)
        or getattr(ctx.config, attr, None)
        or os.environ.get("ACADEMIC_API_DATA_DIR")
        or getattr(ctx.config, "data_dir", None)
    )
    base = Path(str(raw))
    return base / "finance" / leaf if base.name != leaf else base


def finance_watch_task(ctx: JobContext) -> JobResult:
    """Import CSV statements dropped into ``OS_FINANCE_IMPORT_DIR``."""
    logger = _get_logger(ctx)
    drop_dir = _finance_drop_dir(ctx, "OS_FINANCE_IMPORT_DIR", "finance_import_dir", "inbox")
    drop_dir.mkdir(parents=True, exist_ok=True)
    if not drop_dir.is_dir():
        return JobResult(ok=True, summary=f"finance_watch skipped: {drop_dir} is not a directory",
                         counters={"files": 0})
    conn, account_id, profile_id = _finance_context(ctx)
    if conn is None or account_id is None:
        return JobResult(ok=False, summary="finance_watch failed: finance DB or account not configured")
    from app.money import service as money_service

    counters: dict[str, object] = {"files": 0, "inserted": 0, "duplicates": 0, "errors": 0}
    for path in sorted(drop_dir.glob("*.csv")):
        try:
            batch = money_service.import_csv(
                conn, filename=path.name, csv_text=path.read_text(encoding="utf-8"),
                account_id=account_id, profile_id=profile_id,
            )
            counters["files"] = int(counters["files"]) + 1
            counters["inserted"] = int(counters["inserted"]) + int(batch["inserted"])
            counters["duplicates"] = int(counters["duplicates"]) + int(batch["skipped_duplicate"])
            shutil.move(str(path), str(_processed_dir(drop_dir) / path.name))
        except Exception as exc:  # noqa: BLE001 - isolate per file
            counters["errors"] = int(counters["errors"]) + 1
            logger.warning("finance_watch failed for %s: %s", path.name, exc)
    return JobResult(ok=int(counters["errors"]) == 0, summary="finance_watch OK", counters=counters)


def finance_email_task(ctx: JobContext) -> JobResult:
    """Parse bank notice ``.eml`` files dropped into ``OS_FINANCE_EMAIL_DIR``.

    A Gmail/IMAP adapter can replace the drop folder later without changing
    the parser or the idempotent insert path.
    """
    logger = _get_logger(ctx)
    drop_dir = _finance_drop_dir(ctx, "OS_FINANCE_EMAIL_DIR", "finance_email_dir", "email")
    drop_dir.mkdir(parents=True, exist_ok=True)
    if not drop_dir.is_dir():
        return JobResult(ok=True, summary=f"finance_email skipped: {drop_dir} is not a directory",
                         counters={"files": 0})
    conn, account_id, _ = _finance_context(ctx)
    if conn is None or account_id is None:
        return JobResult(ok=False, summary="finance_email failed: finance DB or account not configured")
    from email import policy
    from email.parser import BytesParser

    from app.integrations.george import parse_george_email
    from app.money import service as money_service

    counters: dict[str, object] = {"files": 0, "inserted": 0, "duplicates": 0, "ignored": 0}
    for path in sorted(drop_dir.glob("*.eml")):
        try:
            message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
            subject = str(message.get("subject") or "")
            body = ""
            if message.is_multipart():
                for part in message.walk():
                    if part.get_content_type() == "text/plain" and not part.is_multipart():
                        body = str(part.get_content())
                        break
            else:
                body = str(message.get_content())
            notice = parse_george_email(
                subject, body, account_hint=str(message.get("from") or "") or None
            )
            counters["files"] = int(counters["files"]) + 1
            if notice is None:
                counters["ignored"] = int(counters["ignored"]) + 1
            else:
                _, inserted = money_service.insert_transaction(
                    conn,
                    account_id=account_id,
                    posted_at=notice["posted_at"],
                    amount_minor=notice["amount_minor"],
                    description=notice.get("description") or "",
                    currency=notice.get("currency") or "CZK",
                    counterparty=notice.get("counterparty"),
                    source="george",
                    external_id=notice.get("external_id"),
                )
                counters["inserted" if inserted else "duplicates"] = (
                    int(counters["inserted" if inserted else "duplicates"]) + 1
                )
            shutil.move(str(path), str(_processed_dir(drop_dir) / path.name))
        except Exception as exc:  # noqa: BLE001 - isolate per message
            logger.warning("finance_email failed for %s: %s", path.name, exc)
            counters["ignored"] = int(counters["ignored"]) + 1
    return JobResult(ok=True, summary="finance_email OK", counters=counters)


def finance_recurring_task(ctx: JobContext) -> JobResult:
    """Promote merchants to recurring series after 3 consistent months."""
    conn, _, _ = _finance_context(ctx)
    if conn is None:
        return JobResult(ok=False, summary="finance_recurring failed: finance DB unavailable")
    from app.money import service as money_service

    counters = money_service.promote_recurring(conn)
    return JobResult(ok=True, summary="finance_recurring OK", counters=counters)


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
    # Life OS Phase B (design/10 §10.18).
    registry.register(
        "journal_index",
        journal_index_task,
        description="index changed Obsidian journal notes",
        schedule={"type": "interval", "minutes": 15},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "journal_summary",
        journal_summary_task,
        description="write app-owned _system daily summary",
        schedule={"type": "cron", "hour": 23, "minute": 30},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "calendar_sync",
        calendar_sync_task,
        description="refresh materialized events for imported calendars",
        schedule={"type": "interval", "minutes": 15},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "calendar_push",
        calendar_push_task,
        description="one-way local event push (exactly-once outbox)",
        schedule={"type": "interval", "minutes": 15},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    # Life OS Phase C (design/10 §10.18).
    registry.register(
        "finance_watch",
        finance_watch_task,
        description="import CSV statements dropped in OS_FINANCE_IMPORT_DIR",
        schedule={"type": "interval", "minutes": 5},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "finance_email",
        finance_email_task,
        description="parse George bank notices from OS_FINANCE_EMAIL_DIR",
        schedule={"type": "interval", "minutes": 15},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "finance_recurring",
        finance_recurring_task,
        description="promote recurring series from transaction history",
        schedule={"type": "cron", "hour": 4, "minute": 0},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
