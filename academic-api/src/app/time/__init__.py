"""Time domain — calendars, events, timer and derived summaries (design/10 §10.8).

Pure service functions over an open ``life.db`` connection; the HTTP layer is
:mod:`app.api.time`. No Flask imports here.
"""

from . import service

__all__ = ["service"]
