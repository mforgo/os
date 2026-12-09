"""Journal domain: index Obsidian notes and write app-owned summaries.

Design: design/10 §10.16. The user-owned ``Journal/YYYY/YYYY-MM-DD.md`` files
are only ever read; generated files go to the separate, strictly guarded
write directory. All functions accept a plain ``life.db`` SQLite connection
so they stay Flask-free and are unit-testable in isolation.
"""

from __future__ import annotations

from .indexer import index_journal, journal_status, write_system_summary

__all__ = ["index_journal", "journal_status", "write_system_summary"]
