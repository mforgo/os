"""Study-overview domain package.

``service`` holds the pure SQLite-backed computation; the HTTP surface lives
in ``app.api.study``.
"""

from __future__ import annotations

from . import service

__all__ = ["service"]
