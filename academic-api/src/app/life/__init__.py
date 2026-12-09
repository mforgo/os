"""Life domain — contacts, documents, inventory and maintenance (design/10 §10.12).

Pure services over an open ``life.db`` connection; the HTTP layer is
:mod:`app.api.life`. No Flask imports here.
"""

from . import service

__all__ = ["service"]
