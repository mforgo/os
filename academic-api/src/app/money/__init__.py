"""Money domain — accounts, transactions, budgets and derived insights (design/10 §10.9).

Pure services over an open ``finance.db`` connection; HTTP lives in
:mod:`app.api.money`.
"""

from . import service

__all__ = ["service"]
