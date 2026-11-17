"""Mind domain — journal views, reading queue and learning tracks (design/10 §10.11).

Pure services over an open ``life.db`` connection; the HTTP layer is
:mod:`app.api.mind`. No Flask imports here.
"""

from . import service

__all__ = ["service"]
