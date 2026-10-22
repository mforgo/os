"""Background jobs subsystem for academic-api.

Exports the public API for job registration, execution, and scheduling.
"""

from __future__ import annotations

from .registry import JobContext, JobError, JobRegistry, JobResult, run_job_now
from .scheduler import build_scheduler, shutdown_scheduler, start_scheduler
from .tasks import register_default_jobs

__all__ = [
    "JobRegistry",
    "JobContext",
    "JobResult",
    "JobError",
    "build_scheduler",
    "register_default_jobs",
    "run_job_now",
    "start_scheduler",
    "shutdown_scheduler",
]
