"""Ego Jinpachi acceptance tests (design/11 §11.14).

No network: Gemini and Telegram are injected fakes, so the suite verifies the
orchestration, the deterministic fallback and the honest delivery reporting.
"""

from __future__ import annotations

import dataclasses
from datetime import datetime, timezone
from typing import Any

import pytest
from flask import Flask

from app.config import AppConfig
from app.db import get_db
from app.ego import context as ego_context
from app.ego import service, store
from app.ego.gemini import GeminiClient, GeminiError
from app.ego.telegram import TelegramClient, TelegramError, chunk_message
from app.jobs import JobContext
from app.jobs.tasks import ego_daily_brief_task, ego_nudge_task, ego_telegram_poll_task


def _client(app: Flask):
    return app.test_client()


def _request(client, method: str, path: str, **kwargs):
    return getattr(client, method)(f"/api/v1{path}", **kwargs)


def _cfg(app: Flask, **overrides: Any) -> AppConfig:
    return dataclasses.replace(app.config["ACADEMIC_API"], **overrides)


class FakeGemini:
    configured = True

    def __init__(self, reply: str = "Say it. Then do it.") -> None:
        self.reply = reply
        self.calls: list[dict[str, Any]] = []

    def generate(self, **kwargs: Any) -> str:
        self.calls.append(kwargs)
        return self.reply


class FakeTelegram:
    configured = True

    def __init__(self, updates: list[dict[str, Any]] | None = None) -> None:
        self.sent: list[tuple[str, str]] = []
        self.updates = updates or []
        self.next_offset = 7

    def send_message(self, chat_id: str, text: str) -> dict[str, Any]:
        self.sent.append((chat_id, text))
        return {"ok": True, "chunks": 1, "message_ids": [11]}

    def get_updates(self, *, offset: int | None = None, timeout: int = 0, limit: int = 50):
        return {"updates": self.updates, "next_offset": self.next_offset}


def _seed_overdue(app: Flask) -> None:
    with app.app_context():
        life = get_db("life")
        with life:
            life.execute(
                "INSERT INTO commitments "
                "(kind, title, status, due_date, importance, urgency) "
                "VALUES ('task', 'Finish the analysis', 'todo', '2026-12-01', 3, 3)"
            )


def _seed_habit(app: Flask) -> None:
    with app.app_context():
        life = get_db("life")
        with life:
            life.execute(
                "INSERT INTO commitments "
                "(kind, title, status, habit_target_count, habit_unit) "
                "VALUES ('habit', 'Judo', 'todo', 3, 'sessions')"
            )


# ---------------------------------------------------------------------------
# Migration / context
# ---------------------------------------------------------------------------


def test_meta_v7_ego_tables_and_module(app: Flask) -> None:
    with app.app_context():
        meta = get_db("meta")
        tables = {
            row[0] for row in meta.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"ego_conversations", "ego_messages", "ego_nudges", "ego_state"} <= tables
        row = meta.execute("SELECT enabled FROM modules WHERE name = 'ego'").fetchone()
        assert row is not None and row[0] == 1


def test_context_empty_is_bounded_and_safe(app: Flask) -> None:
    with app.app_context():
        snapshot = ego_context.build_context(get_db)
        assert snapshot["local_date"]
        assert snapshot["overdue"] == []
        assert snapshot["today"] == []
        assert snapshot["inbox_count"] == 0
        assert "Overdue commitments (0)" in ego_context.render_context(snapshot)


def test_context_reads_overdue_and_habit(app: Flask) -> None:
    _seed_overdue(app)
    _seed_habit(app)
    with app.app_context():
        snapshot = ego_context.build_context(
            get_db, now=datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc)
        )
        assert snapshot["overdue"][0]["title"] == "Finish the analysis"
        assert snapshot["overdue"][0]["days_overdue"] == 8
        assert snapshot["habits"][0]["logged_today"] is False
        assert snapshot["habits"][0]["target"] == 3


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------


def test_scan_ranks_overdue_and_missed_habit(app: Flask) -> None:
    _seed_overdue(app)
    _seed_habit(app)
    with app.app_context():
        result = service.scan(
            get_db,
            _cfg(app),
            now=datetime(2026, 12, 9, 19, 0, tzinfo=timezone.utc),
        )
        kinds = {finding["kind"] for finding in result["findings"]}
        assert {"overdue", "habit"} <= kinds
        assert result["severity"] >= 2
        assert result["eligible"] is True


def test_scan_outside_quiet_hours(app: Flask) -> None:
    _seed_overdue(app)
    with app.app_context():
        result = service.scan(
            get_db,
            _cfg(app),
            now=datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc),
        )
        assert result["quiet_hours"]["active"] is True
        assert result["eligible"] is False


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


def test_chat_fallback_stores_both_messages(app: Flask) -> None:
    with app.app_context():
        result = service.chat(get_db, _cfg(app), message="I am tired")
        assert result["reply"]
        assert result["degraded"] is True
        assert result["delivered"] is None
        meta = get_db("meta")
        roles = [row[0] for row in meta.execute("SELECT role FROM ego_messages ORDER BY id")]
        assert roles == ["user", "assistant"]


def test_chat_uses_gemini_when_configured(app: Flask) -> None:
    fake = FakeGemini("You are behind. Start now.")
    with app.app_context():
        result = service.chat(
            get_db,
            _cfg(app, gemini_api_key="key"),
            message="What should I do?",
            gemini=fake,
        )
        assert result["reply"] == "You are behind. Start now."
        assert result["degraded"] is False
        assert fake.calls and fake.calls[0]["contents"][-1]["text"] == "What should I do?"


def test_chat_falls_back_when_gemini_errors(app: Flask) -> None:
    class Broken(FakeGemini):
        def generate(self, **kwargs: Any) -> str:
            raise GeminiError("boom")

    with app.app_context():
        result = service.chat(
            get_db,
            _cfg(app, gemini_api_key="key"),
            message="Hello",
            gemini=Broken(),
        )
        assert result["degraded"] is True
        assert result["reply"]


# ---------------------------------------------------------------------------
# Nudges
# ---------------------------------------------------------------------------


def test_nudge_sent_and_mirrored_in_app(app: Flask) -> None:
    _seed_overdue(app)
    fake = FakeTelegram()
    with app.app_context():
        result = service.nudge(
            get_db,
            _cfg(app, telegram_bot_token="token", telegram_chat_id="42"),
            now=datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc),
            telegram=fake,
        )
        assert result["status"] == "sent"
        assert result["delivered"] is True
        assert fake.sent and fake.sent[0][0] == "42"
        meta = get_db("meta")
        row = meta.execute("SELECT status, sent_at FROM ego_nudges ORDER BY id DESC").fetchone()
        assert row[0] == "sent" and row[1]
        notice = meta.execute(
            "SELECT kind, title FROM notifications ORDER BY id DESC"
        ).fetchone()
        assert notice[0] == "ego_nudge"


def test_nudge_without_telegram_reports_skipped(app: Flask) -> None:
    _seed_overdue(app)
    with app.app_context():
        result = service.nudge(
            get_db,
            _cfg(app),
            now=datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc),
        )
        assert result["status"] == "skipped"
        assert result["delivered"] is False
        row = get_db("meta").execute(
            "SELECT status FROM ego_nudges ORDER BY id DESC"
        ).fetchone()
        assert row[0] == "skipped"


def test_nudge_respects_quiet_hours_and_dedupe(app: Flask) -> None:
    _seed_overdue(app)
    cfg = _cfg(app, telegram_bot_token="token", telegram_chat_id="42")
    fake = FakeTelegram()
    with app.app_context():
        quiet = service.nudge(
            get_db,
            cfg,
            now=datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc),
            telegram=fake,
        )
        assert quiet["status"] == "skipped" and "quiet" in quiet["reason"]

        first = service.nudge(
            get_db,
            cfg,
            now=datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc),
            telegram=fake,
        )
        assert first["status"] == "sent"
        second = service.nudge(
            get_db,
            cfg,
            now=datetime(2026, 12, 9, 18, 1, tzinfo=timezone.utc),
            telegram=fake,
        )
        assert second["status"] == "skipped" and second["reason"] == "duplicate"
        assert len(fake.sent) == 1


def test_nudge_manual_works_when_nothing_is_overdue(app: Flask) -> None:
    fake = FakeTelegram()
    with app.app_context():
        result = service.nudge(
            get_db,
            _cfg(app, telegram_bot_token="token", telegram_chat_id="42"),
            manual=True,
            now=datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),
            telegram=fake,
        )
        assert result["status"] == "sent"
        assert result["findings"]
        assert fake.sent


# ---------------------------------------------------------------------------
# Telegram polling
# ---------------------------------------------------------------------------


def test_telegram_poll_answers_and_persists_offset(app: Flask) -> None:
    update = {
        "update_id": 6,
        "message": {
            "message_id": 1,
            "chat": {"id": 42},
            "text": "I finished the analysis",
        },
    }
    fake = FakeTelegram(updates=[update])
    with app.app_context():
        result = service.telegram_poll(
            get_db,
            _cfg(app, telegram_bot_token="token", telegram_chat_id="42"),
            telegram=fake,
            now=datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc),
        )
        assert result["answered"] == 1
        assert fake.sent and fake.sent[0][0] == "42"
        assert store.state_get(get_db("meta"), "telegram_offset") == "7"


def test_telegram_poll_ignores_other_chats(app: Flask) -> None:
    update = {
        "update_id": 9,
        "message": {"chat": {"id": 999}, "text": "let me in"},
    }
    fake = FakeTelegram(updates=[update])
    with app.app_context():
        result = service.telegram_poll(
            get_db,
            _cfg(app, telegram_bot_token="token", telegram_chat_id="42"),
            telegram=fake,
        )
        assert result["answered"] == 0
        assert result["ignored"] == 1
        assert fake.sent == []


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def test_api_status_context_and_chat(app: Flask) -> None:
    client = _client(app)
    status = _request(client, "get", "/ego/status")
    assert status.status_code == 200
    payload = status.get_json()
    assert payload["enabled"] is True
    assert payload["tone"] == "full"
    assert "gemini_api_key" not in payload

    snapshot = _request(client, "get", "/ego/context")
    assert snapshot.status_code == 200
    assert "overdue" in snapshot.get_json()

    chat = _request(client, "post", "/ego/chat", json={"message": "what now?"})
    assert chat.status_code == 200
    assert chat.get_json()["reply"]

    history = _request(client, "get", "/ego/messages?channel=web")
    assert history.status_code == 200
    assert len(history.get_json()["messages"]) == 2


def test_api_scan_and_forced_nudge(app: Flask, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_overdue(app)
    fake = FakeTelegram()
    app.config["ACADEMIC_API"] = _cfg(
        app, telegram_bot_token="token", telegram_chat_id="42"
    )

    def fake_telegram(_cfg):
        return fake

    monkeypatch.setattr(service, "_telegram", fake_telegram)
    client = _client(app)
    scan = _request(client, "post", "/ego/scan", json={})
    assert scan.status_code == 200
    assert scan.get_json()["findings"]

    pushed = _request(client, "post", "/ego/nudge", json={})
    assert pushed.status_code == 200
    assert pushed.get_json()["status"] == "sent"
    assert fake.sent

    recent = _request(client, "get", "/ego/nudges")
    assert recent.status_code == 200
    assert recent.get_json()["nudges"]


def test_api_disabled_module_404s(client) -> None:
    assert _request(client, "patch", "/system/modules/ego", json={"enabled": False}).status_code == 200
    assert _request(client, "get", "/ego/status").status_code == 404
    assert _request(client, "post", "/ego/chat", json={"message": "hi"}).status_code == 404


def test_api_chat_requires_message(client) -> None:
    assert _request(client, "post", "/ego/chat", json={}).status_code == 400


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


def test_ego_jobs_are_noops_without_credentials(app: Flask) -> None:
    with app.app_context():
        ctx = JobContext(config=_cfg(app), get_db=get_db)
        assert ego_nudge_task(ctx).ok
        assert ego_daily_brief_task(ctx).ok
        poll = ego_telegram_poll_task(ctx)
        assert poll.ok
        assert poll.counters["status"] == "skipped"


# ---------------------------------------------------------------------------
# Clients
# ---------------------------------------------------------------------------


def test_gemini_client_parses_candidates_and_maps_roles() -> None:
    seen: dict[str, Any] = {}

    def transport(url: str, payload: dict[str, Any], timeout: float):
        seen["url"] = url
        seen["payload"] = payload
        return {"candidates": [{"content": {"parts": [{"text": "One "}, {"text": "message."}]}}]}

    client = GeminiClient(api_key="secret", model="m", request=transport)
    text = client.generate(
        system="sys",
        contents=[{"role": "assistant", "text": "old"}, {"role": "user", "text": "new"}],
    )
    assert text == "One message."
    assert seen["payload"]["contents"][0]["role"] == "model"
    assert "secret" in seen["url"]


def test_gemini_client_rejects_empty_candidate() -> None:
    client = GeminiClient(api_key="k", request=lambda *_: {"candidates": []})
    with pytest.raises(GeminiError):
        client.generate(system="s", contents=[{"role": "user", "text": "u"}])


def test_telegram_chunking_and_send() -> None:
    assert chunk_message("a" * 10, limit=5) == ["aaaaa", "aaaaa"]
    calls: list[tuple[str, dict[str, str], float]] = []

    def post(url: str, fields: dict[str, str], timeout: float):
        calls.append((url, fields, timeout))
        return {"ok": True, "result": {"message_id": 5}}

    client = TelegramClient(token="t", post=post)
    result = client.send_message("42", "hello")
    assert result["message_ids"] == [5]
    assert calls[0][1]["chat_id"] == "42"


def test_telegram_client_requires_configuration() -> None:
    with pytest.raises(TelegramError):
        TelegramClient(token="").send_message("42", "hi")


def test_config_rejects_invalid_tone(tmp_path) -> None:
    with pytest.raises(ValueError):
        AppConfig(data_dir=tmp_path, ego_tone="loud")
