"""Body domain — measurements, workouts, nutrition and medical (design/10 §10.10).

Pure services over an open ``life.db`` connection; the HTTP layer is
:mod:`app.api.body`. No Flask imports here.
"""

from . import service

__all__ = ["service"]
