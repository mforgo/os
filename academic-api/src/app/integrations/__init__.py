"""External integrations — ICS calendar import (design/10 §10.19).

This package holds Flask-free adapters. The ICS parser lives in
:mod:`app.integrations.ics` and is re-exported here for callers that prefer
``from app.integrations import parse_ics``.
"""

from __future__ import annotations

from .ics import parse_ics, window_range

__all__ = ["parse_ics", "window_range"]
