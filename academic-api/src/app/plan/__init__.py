"""Plan domain: areas, goals, projects, commitments, habits and dependencies.

Design: design/10 §10.7. The HTTP layer lives in :mod:`app.api.plan`; this
package holds the SQLite-backed domain logic and is Flask-free so it can be
unit-tested with a bare connection.
"""
