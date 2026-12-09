"""Default job implementations."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .registry import JobContext, JobRegistry, JobResult


def _get_logger(ctx: JobContext) -> logging.Logger:
    return ctx.logger or logging.getLogger("academic.jobs")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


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


def apkg_import_task(ctx: JobContext) -> JobResult:
    """Run apkg → apkg2fsrs export → merge for one queued upload.

    The upload bytes are staged by ``POST /import/apkg`` under the data dir;
    the path and binary are passed through ``ctx.payload``. The staged file
    is always removed, including on failure, and failure details are stored
    by ``run_job_now`` in ``job_runs.error`` / ``job_logs`` for polling.
    """
    logger = _get_logger(ctx)
    payload = ctx.payload
    apkg_path = Path(str(payload.get("apkg_path", "")))
    binary = Path(str(payload.get("binary_path", "")))
    job_id = str(payload.get("job_id", ""))

    try:
        if not apkg_path.is_file():
            return JobResult(
                ok=False,
                summary="apkg import failed: staged upload is missing",
                counters={"merged": {}, "job_id": job_id},
            )
        if ctx.get_db is None:
            return JobResult(
                ok=False,
                summary="apkg import failed: database unavailable",
                counters={"merged": {}, "job_id": job_id},
            )

        # Imported here to avoid an import cycle at module load: imports.py
        # calls this job through the registry, not the other way around.
        from app.api.imports import (
            _APKG_EXPORT_TIMEOUT,
            _export_failure_detail,
            merge_apkg_export,
        )

        with tempfile.TemporaryDirectory(prefix="apkg2fsrs-") as td:
            export_path = Path(td) / "export.db"
            try:
                proc = subprocess.run(
                    [
                        str(binary),
                        "export-sql",
                        "--input",
                        str(apkg_path),
                        "--to",
                        str(export_path),
                    ],
                    capture_output=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=_APKG_EXPORT_TIMEOUT,
                )
            except subprocess.TimeoutExpired:
                return JobResult(
                    ok=False,
                    summary=f"apkg2fsrs export-sql timed out after {_APKG_EXPORT_TIMEOUT}s",
                    counters={"merged": {}, "job_id": job_id},
                )
            except OSError as e:
                return JobResult(
                    ok=False,
                    summary=f"apkg2fsrs binary not found: {e}",
                    counters={"merged": {}, "job_id": job_id},
                )
            if proc.returncode != 0:
                detail = _export_failure_detail(proc)
                logger.warning("apkg import %s failed: %s", job_id, detail)
                return JobResult(
                    ok=False,
                    summary=detail,
                    counters={"merged": {}, "job_id": job_id},
                )
            if not export_path.is_file():
                return JobResult(
                    ok=False,
                    summary="apkg2fsrs export-sql produced no database",
                    counters={"merged": {}, "job_id": job_id},
                )
            merged = merge_apkg_export(ctx.get_db("cards"), export_path)
    finally:
        try:
            apkg_path.unlink(missing_ok=True)
        except OSError:
            pass

    # Keep the process-local status record in sync for GET /import/<job_id>.
    try:
        from app.api.imports import _finish_import_job

        _finish_import_job(job_id, "apkg", {"merged": merged})
    except Exception:  # pragma: no cover - persistence is best-effort
        pass

    summary = f"apkg imported: {sum(merged.values())} rows across {len(merged)} tables"
    logger.info("%s (job %s)", summary, job_id)
    return JobResult(
        ok=True,
        summary=summary,
        counters={"merged": merged, "job_id": job_id},
    )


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


#: card_states.state integer spellings as used by apkg2fsrs / cards.db.
_CARD_STATE_NAMES = {0: "New", 1: "Learning", 2: "Review", 3: "Relearning"}

#: meta.db config key holding the newest optimizer/session snapshot.
_OPTIMIZER_CONFIG_KEY = "fsrs.optimizer.last"


def _optimizer_cards(ctx: JobContext, limit: int = 500) -> list[dict[str, Any]]:
    """Load a bounded set of cards for deterministic session planning."""
    if ctx.get_db is None:
        return []
    rows = ctx.get_db("cards").execute(
        "SELECT c.id, c.note_id, c.due, cs.state, cs.stability, cs.difficulty, "
        "cs.lapses, cs.reps, cs.last_review FROM cards c "
        "LEFT JOIN card_states cs ON cs.card_id = c.id ORDER BY c.id LIMIT ?",
        (limit,),
    ).fetchall()
    columns = ("id", "note_id", "due", "state", "stability", "difficulty", "lapses", "reps", "last_review")
    cards: list[dict[str, Any]] = []
    for row in rows:
        values = dict(zip(columns, row))
        try:
            state = _CARD_STATE_NAMES.get(int(values.get("state") or 0), "Review")
        except (TypeError, ValueError):
            state = "Review"
        cards.append(
            {
                "card_id": values["id"],
                "note_id": values["note_id"],
                "state": state,
                "stability": float(values.get("stability") or 0.0),
                "difficulty": float(values.get("difficulty") or 0.0),
                "lapses": int(values.get("lapses") or 0),
                "reps": int(values.get("reps") or 0),
                "last_seen": float(values.get("last_review") or 0.0),
                # apkg2fsrs sibling keys are `nid:<note id>` (design/03 §3.2).
                "sibling_key": f"nid:{values['note_id']}",
            }
        )
    return cards


def _rt_summary(ctx: JobContext, limit: int = 5000) -> dict[str, float | int]:
    """Reaction-time metrics from the review log (design/02 §2.6, logging only)."""
    if ctx.get_db is None:
        return {"count": 0}
    rows = ctx.get_db("cards").execute(
        "SELECT duration_ms FROM reviews_fsrs WHERE duration_ms > 0 "
        "ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    durations = sorted(float(row[0]) for row in rows if row[0] is not None)
    if not durations:
        return {"count": 0, "mean_ms": 0.0, "p95_ms": 0.0}
    index = min(len(durations) - 1, max(0, int(len(durations) * 0.95) - 1))
    return {
        "count": len(durations),
        "mean_ms": round(sum(durations) / len(durations), 2),
        "p95_ms": round(durations[index], 2),
    }


def _store_optimizer_plan(ctx: JobContext, plan: dict[str, Any]) -> bool:
    """Persist the snapshot in meta.db ``config`` (non-secret JSON)."""
    if ctx.get_db is None:
        return False
    try:
        with ctx.get_db("meta") as conn:
            conn.execute(
                "INSERT OR REPLACE INTO config (key, value, value_type, description) "
                "VALUES (?, ?, 'json', ?)",
                (
                    _OPTIMIZER_CONFIG_KEY,
                    json.dumps(plan, sort_keys=True),
                    "Latest FSRS optimizer / session-planning snapshot (design/02)",
                ),
            )
        return True
    except Exception:
        return False


def optimizer_task(ctx: JobContext) -> JobResult:
    """Run the optimizer with the app context when one is attached.

    Scheduled callbacks have no Flask context of their own, so DB lookups
    must be scoped to the app the scheduler came from.
    """
    app = getattr(ctx, "app", None)
    app_ctx = app.app_context() if app is not None else nullcontext()
    with app_ctx:
        return _optimizer_task_impl(ctx)


def _optimizer_task_impl(ctx: JobContext) -> JobResult:
    """Build and store an FSRS session-planning snapshot (design/02).

    Uses the real ``fsrsx`` bindings when importable; otherwise the adapter's
    deterministic fallback. The two design/02 flags are read from
    ``AppConfig`` (``FSRSX_ENABLE_RT`` /
    ``FSRSX_INTERLEAVE_WITH_SIBLINGS``) and recorded in the snapshot.
    """
    logger = _get_logger(ctx)
    config = ctx.config
    enable_rt = bool(getattr(config, "fsrsx_enable_rt", False))
    interleave = bool(getattr(config, "fsrsx_interleave_with_siblings", False))

    plan: dict[str, Any] = {
        "generated_at": _utcnow_iso(),
        "fsrsx_enable_rt": enable_rt,
        "fsrsx_interleave_with_siblings": interleave,
        "cards": 0,
        "queue": [],
        "degraded": False,
    }
    degraded_reason: str | None = None
    try:
        from app import fsrs

        cards = _optimizer_cards(ctx)
        queue = fsrs.build_session(
            cards,
            max_cards=20,
            cooldown_seconds=30 if interleave else 0,
            sibling_key="sibling_key" if interleave else None,
        )
        plan["cards"] = len(cards)
        plan["queue"] = [
            {
                "card_id": card.get("card_id"),
                "state": card.get("state"),
                "sibling_key": card.get("sibling_key"),
            }
            for card in queue
        ]
        plan["rust_bindings"] = bool(getattr(fsrs, "USING_RUST_BINDINGS", False))
        # The adapter falls back automatically when an older binding does not
        # accept the additive extension flags; no exception escapes here.
        fsrs.build_scheduler(
            {"enable_rt": enable_rt, "interleave_with_siblings": interleave}
        )
        if enable_rt:
            plan["rt"] = _rt_summary(ctx)
    except Exception as e:
        degraded_reason = f"{type(e).__name__}: {e}"
        plan["degraded"] = True
        plan["degraded_reason"] = degraded_reason
        logger.warning("FSRS optimizer degraded to empty plan: %s", degraded_reason)

    stored = _store_optimizer_plan(ctx, plan)
    summary = (
        f"fsrs optimizer plan: {plan['cards']} cards, {len(plan['queue'])} queued"
        f", rt={enable_rt}, siblings={interleave}"
        + (f", degraded ({degraded_reason})" if degraded_reason else "")
    )
    counters: dict[str, Any] = {
        "cards": plan["cards"],
        "queued": len(plan["queue"]),
        "stored": stored,
        "rust": bool(plan.get("rust_bindings", False)),
        "fsrsx_enable_rt": enable_rt,
        "fsrsx_interleave_with_siblings": interleave,
    }
    return JobResult(ok=True, summary=summary, counters=counters)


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


def _scheduled_export_scopes(ctx: JobContext) -> list[str]:
    """DB-only scopes for the scheduled export (vault scopes stay user-triggered)."""
    raw = os.environ.get("ACADEMIC_API_EXPORT_SCOPES") or os.environ.get("EXPORT_SCOPES")
    if raw:
        scopes = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        scopes = ["fsrs", "grades", "jobs", "meta", "config"]
    configured = getattr(getattr(ctx, "config", None), "export_scopes", None)
    if configured:
        scopes = list(configured)
    try:
        from app.api.exports import SUPPORTED_SCOPES
    except Exception:
        return scopes
    # Never pull vault/Obsidian trees on a timer: those are explicit opt-ins.
    allowed = set(SUPPORTED_SCOPES) - {"vault:academic", "vault:obsidian", "full"}
    return [scope for scope in scopes if scope in allowed] or ["fsrs", "grades"]


def exports_task(ctx: JobContext) -> JobResult:
    """Create a scheduled export artifact + manifest via the exports service.

    The service's ``create_export`` route function needs a request context for
    ``request.get_json``/``g``; the scheduler supplies the Flask app through
    ``ctx.app``, so the job can reuse the service unchanged. When no app is
    attached (ad-hoc offline invocation), the job reports a deliberate skip
    instead of touching the production data dir by accident.
    """
    logger = _get_logger(ctx)
    app = getattr(ctx, "app", None)
    if app is None:
        msg = "scheduled export skipped: no Flask app attached to job context"
        logger.info(msg)
        return JobResult(ok=True, summary=msg, counters={"exports": "skipped"})
    try:
        from app.api.exports import create_export
    except Exception as e:
        msg = f"scheduled export skipped: exports service unavailable ({type(e).__name__})"
        logger.warning(msg)
        return JobResult(ok=True, summary=msg, counters={"exports": "unavailable"})

    scopes = _scheduled_export_scopes(ctx)
    try:
        with app.test_request_context("/export", method="POST", json={"scopes": scopes}):
            body, status = create_export()
    except Exception as e:
        msg = f"scheduled export failed: {type(e).__name__}: {e}"
        logger.exception("Scheduled export failed")
        return JobResult(ok=False, summary=msg, counters={"exports": "error"})

    manifest = body.get("manifest") if isinstance(body, dict) else None
    export_id = body.get("export_id") if isinstance(body, dict) else None
    files = manifest.get("files", []) if isinstance(manifest, dict) else []
    summary = f"scheduled export {export_id}: {len(files)} files across {len(scopes)} scopes (HTTP {status})"
    logger.info("%s", summary)
    return JobResult(
        ok=200 <= int(status) < 300,
        summary=summary,
        counters={"exports": "created", "export_id": export_id, "scopes": scopes, "files": len(files)},
    )


def health_ping_task(ctx: JobContext) -> JobResult:
    """GET the configured healthchecks.io ping URL with a short timeout.

    The URL is secret-like and is NEVER logged or included in the result.
    Tests (Flask ``TESTING`` mode) and monitors with ``MONITORING_ENABLED``
    off skip the network entirely.
    """
    logger = _get_logger(ctx)
    if not _env_bool("MONITORING_ENABLED", True):
        logger.info("monitoring disabled; health ping skipped")
        return JobResult(ok=True, summary="health ping skipped (monitoring disabled)", counters={"pinged": False})

    url = (os.environ.get("HEALTHCHECKS_URL") or os.environ.get("HEALTHCHECK_URL") or "").strip()
    if not url or url == "<empty>":
        logger.info("healthchecks.io URL not configured; no network call")
        return JobResult(ok=True, summary="health ping skipped (no URL configured)", counters={"pinged": False})

    app = getattr(ctx, "app", None)
    if app is not None and bool(getattr(app, "config", {}).get("TESTING")):
        logger.info("health ping skipped in testing mode (no network call)")
        return JobResult(ok=True, summary="health ping skipped (testing)", counters={"pinged": False, "configured": True})

    timeout_raw = os.environ.get("HEALTHCHECKS_TIMEOUT", "3")
    try:
        timeout = max(0.1, min(30.0, float(timeout_raw)))
    except (TypeError, ValueError):
        timeout = 3.0
    try:
        import httpx

        response = httpx.get(url, timeout=timeout, follow_redirects=True)
    except Exception as e:
        # Only the exception TYPE is reported: its message may contain the URL.
        msg = f"health ping failed ({type(e).__name__})"
        logger.warning(msg)
        return JobResult(ok=False, summary=msg, counters={"pinged": False})
    ok = 200 <= response.status_code < 300
    logger.info("health ping %s (HTTP %s)", "ok" if ok else "unexpected status", response.status_code)
    return JobResult(
        ok=ok,
        summary=f"health ping {'ok' if ok else 'unexpected status'} (HTTP {response.status_code})",
        counters={"pinged": True, "status_code": response.status_code},
    )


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


def _ego_config(ctx: JobContext):
    """Resolve AppConfig for an Ego job (worker ctx has no direct config)."""
    from app.ego.service import config_from_ctx

    return config_from_ctx(ctx)


def _ego_result(result: dict) -> JobResult:
    status = str(result.get("status") or "unknown")
    reason = result.get("reason") or ""
    summary = f"ego {status}: {reason}" if reason else f"ego {status}"
    counters = {
        "status": status,
        "findings": len(result.get("findings") or []),
        "severity": result.get("severity", 0),
        "delivered": bool(result.get("delivered")),
    }
    return JobResult(ok=status not in ("failed",), summary=summary, counters=counters)


def ego_nudge_task(ctx: JobContext) -> JobResult:
    """Accountability scan + Telegram nudge (design/11 §11.7, §11.9)."""
    logger = _get_logger(ctx)
    cfg = _ego_config(ctx)
    if cfg is None:
        return JobResult(ok=False, summary="ego nudge failed: config unavailable")
    if not getattr(cfg, "ego_enabled", True):
        return JobResult(ok=True, summary="ego nudge skipped: disabled", counters={"status": "disabled"})
    if ctx.get_db is None:
        return JobResult(ok=False, summary="ego nudge failed: database unavailable")
    try:
        from app.ego import service

        result = service.nudge(ctx.get_db, cfg, kind="accountability")
    except Exception as exc:  # noqa: BLE001 - job must not crash the scheduler
        logger.warning("ego nudge failed: %s", exc)
        return JobResult(ok=False, summary=f"ego nudge failed: {exc}")
    return _ego_result(result)


def ego_daily_brief_task(ctx: JobContext) -> JobResult:
    """Morning brief: today's plan + one demand (design/11 §11.9)."""
    logger = _get_logger(ctx)
    cfg = _ego_config(ctx)
    if cfg is None:
        return JobResult(ok=False, summary="ego brief failed: config unavailable")
    if not getattr(cfg, "ego_enabled", True):
        return JobResult(ok=True, summary="ego brief skipped: disabled", counters={"status": "disabled"})
    if not getattr(cfg, "ego_daily_brief", True):
        return JobResult(ok=True, summary="ego brief skipped: disabled by config", counters={"status": "disabled"})
    if ctx.get_db is None:
        return JobResult(ok=False, summary="ego brief failed: database unavailable")
    try:
        from app.ego import service

        result = service.nudge(ctx.get_db, cfg, kind="daily_brief", force=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ego brief failed: %s", exc)
        return JobResult(ok=False, summary=f"ego brief failed: {exc}")
    return _ego_result(result)


def ego_telegram_poll_task(ctx: JobContext) -> JobResult:
    """Answer pending Telegram messages (design/11 §11.9)."""
    logger = _get_logger(ctx)
    cfg = _ego_config(ctx)
    if cfg is None:
        return JobResult(ok=False, summary="ego telegram poll failed: config unavailable")
    if not getattr(cfg, "ego_enabled", True):
        return JobResult(ok=True, summary="ego telegram poll skipped: disabled", counters={"status": "disabled"})
    if ctx.get_db is None:
        return JobResult(ok=False, summary="ego telegram poll failed: database unavailable")
    try:
        from app.ego import service

        result = service.telegram_poll(ctx.get_db, cfg)
    except Exception as exc:  # noqa: BLE001
        logger.warning("ego telegram poll failed: %s", exc)
        return JobResult(ok=False, summary=f"ego telegram poll failed: {exc}")
    status = str(result.get("status") or "unknown")
    return JobResult(
        ok=status in ("ok", "partial", "skipped", "disabled"),
        summary=f"ego telegram poll {status}",
        counters=dict(result),
    )


def register_default_jobs(registry: JobRegistry) -> None:
    # Manual-only: POST /import/apkg enqueues this job with a unique run key.
    # It is registered but disabled so the background scheduler never fires it
    # without an upload.
    registry.register(
        "apkg_import",
        apkg_import_task,
        description="Queued apkg → apkg2fsrs → cards.db merge",
        schedule=None,
        idempotency_scope="manual",
        enabled_by_default=False,
        enabled=False,
    )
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
    # Ego Jinpachi (design/11 §11.9). The poller is only scheduled when a bot
    # token exists, so a fresh install does not write a no-op job run every
    # 30 seconds.
    registry.register(
        "ego_nudge",
        ego_nudge_task,
        description="accountability scan and Telegram nudge",
        schedule={"type": "cron", "minute": "*/20", "hour": "7-22"},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "ego_daily_brief",
        ego_daily_brief_task,
        description="morning brief with today's plan and one demand",
        schedule={"type": "cron", "hour": 7, "minute": 30},
        idempotency_scope="scheduled",
        enabled_by_default=True,
    )
    registry.register(
        "ego_telegram_poll",
        ego_telegram_poll_task,
        description="answer pending Telegram messages",
        schedule={"type": "interval", "seconds": 30},
        idempotency_scope="scheduled",
        enabled_by_default=True,
        enabled=bool(os.environ.get("OS_TELEGRAM_BOT_TOKEN", "").strip()),
    )
