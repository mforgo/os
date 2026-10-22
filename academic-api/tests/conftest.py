"""Shared fixtures for academic-api tests.

The app is built with :meth:`AppConfig.test_config` rooted in ``tmp_path``:
no secrets, no env reads, no real network — per design/06 §6.6 (secrets only
via env/mounted files, never in the repo).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app import create_app
from app.config import AppConfig


@pytest.fixture
def app(tmp_path: Path) -> Flask:
    """Application under test: test config, data dir in tmp_path."""
    application = create_app(AppConfig.test_config(tmp_path))
    application.config["TESTING"] = True
    return application


@pytest.fixture
def client(app: Flask) -> FlaskClient:
    """Plain Flask test client (no extra plugins)."""
    return app.test_client()


class ApiClient:
    """Namespace of HTTP helpers prefixed with the ``/api/v1`` base path."""

    _client: FlaskClient

    def __init__(self, flask_client: FlaskClient) -> None:
        self._client = flask_client

    def get(self, path: str, **kwargs: object) -> TestResponse:
        return self._client.get(f"/api/v1{path}", **kwargs)

    def post(self, path: str, **kwargs: object) -> TestResponse:
        return self._client.post(f"/api/v1{path}", **kwargs)

    def put(self, path: str, **kwargs: object) -> TestResponse:
        return self._client.put(f"/api/v1{path}", **kwargs)

    def patch(self, path: str, **kwargs: object) -> TestResponse:
        return self._client.patch(f"/api/v1{path}", **kwargs)

    def delete(self, path: str, **kwargs: object) -> TestResponse:
        return self._client.delete(f"/api/v1{path}", **kwargs)


@pytest.fixture
def api_client(app: Flask) -> ApiClient:
    """``ApiClient`` namespace — routes relative to ``/api/v1``."""
    return ApiClient(app.test_client())
