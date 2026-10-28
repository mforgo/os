"""Standalone scheduled-jobs worker (design/06 §6.3 — the ``jobs`` service).

The API process serves HTTP; this process owns the APScheduler background
scheduler. Splitting the two means a restart of the web tier never drops a
scheduled job, and a second API replica can never run the same schedule twice
— the API container runs with ``ACADEMIC_API_ENABLE_SCHEDULER=0`` and this
worker runs with it enabled.

Usage::

    python -m app.jobs.worker

The worker builds the app (so the boot-time migrations run and the schema
exists), starts the scheduler, and blocks until SIGTERM/SIGINT, then shuts the
scheduler down. A scheduler that fails to start is a hard failure: the worker
exits non-zero instead of idling silently, because an idle worker means the
scheduled jobs (mff refresh, optimizer, backups, exports) never run.
"""

from __future__ import annotations

import logging
import signal
import threading

from app import create_app

__all__ = ["main"]

logger = logging.getLogger("academic.jobs.worker")


def _install_signal_handlers(stop: threading.Event) -> None:
    """Turn SIGTERM/SIGINT into a clean shutdown request.

    Docker sends SIGTERM on ``docker compose down``/``restart``; without a
    handler the process would be killed mid-job and a running job would be
    left in the ``running`` state in the jobs database.
    """

    def _handle(signum: int, _frame: object) -> None:
        logger.info("received signal %s — shutting down", signum)
        stop.set()

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, _handle)


def main(stop: threading.Event | None = None) -> int:
    """Run the scheduled-jobs worker until a termination signal arrives.

    ``stop`` is injectable so a caller (and the tests) can end the wait
    without a signal. Returns the process exit code: ``0`` on a clean
    shutdown, ``1`` when the scheduler refused to start.
    """
    app = create_app()
    scheduler = app.extensions.get("academic_scheduler")
    if scheduler is None or not getattr(scheduler, "running", False):
        logger.error(
            "scheduler did not start — the worker has nothing to do. "
            "Check ACADEMIC_API_ENABLE_SCHEDULER and the app boot log"
        )
        return 1

    stop_event = stop if stop is not None else threading.Event()
    _install_signal_handlers(stop_event)
    try:
        job_count = len(scheduler.get_jobs())
    except Exception:  # noqa: BLE001 — a status probe must never break the worker
        job_count = -1
    logger.info("worker ready — %s job(s) scheduled", job_count)

    stop_event.wait()

    from app.jobs.scheduler import shutdown_scheduler

    shutdown_scheduler(app)
    logger.info("worker stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
