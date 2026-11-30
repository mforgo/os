from __future__ import annotations

from app import create_app
from app.config import AppConfig


def test_request_id_header_roundtrip(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    client = app.test_client()
    r = client.get("/api/v1/admin/health", headers={"X-Request-ID": "rid-test"})
    assert r.status_code == 200
    assert r.headers.get("X-Request-ID") == "rid-test"


def test_error_includes_request_id(tmp_path):
    app = create_app(AppConfig.test_config(tmp_path))
    client = app.test_client()
    r = client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "rid-404"})
    assert r.status_code == 404
    body = r.get_json()
    assert body["error"]["request_id"] == "rid-404"
