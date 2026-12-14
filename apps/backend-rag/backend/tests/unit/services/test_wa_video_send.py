"""Unit tests for WA catalog video sending (service, routers, and outbox worker)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.dependencies import get_optional_database_pool, require_team_member
from backend.app.deps.database import get_database_pool
from backend.app.routers.wa_inbox import router as wa_inbox_router
from backend.app.routers.whatsapp_conversations import _outbound_rate
from backend.app.routers.whatsapp_conversations import router as whatsapp_router
from backend.services.integrations import wa_outbox_worker
from backend.services.integrations.whatsapp_service import WhatsAppService


class _FakeConn:
    def __init__(self, *, fetchrow_results=None, fetchval_results=None) -> None:
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self._fetchrow = list(fetchrow_results or [])
        self._fetchval = list(fetchval_results or [])

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.executed.append((sql, args))
        return self._fetchrow.pop(0) if self._fetchrow else None

    async def fetchval(self, sql: str, *args: Any) -> Any:
        self.executed.append((sql, args))
        return self._fetchval.pop(0) if self._fetchval else None

    async def execute(self, sql: str, *args: Any) -> str:
        self.executed.append((sql, args))
        return "OK"

    @asynccontextmanager
    async def transaction(self):
        yield self


class _FakePool:
    def __init__(self, conn: _FakeConn) -> None:
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


def _build_app() -> FastAPI:
    app = FastAPI()
    app.include_router(whatsapp_router)
    app.include_router(wa_inbox_router)
    return app


@pytest.mark.asyncio
async def test_whatsapp_service_send_video_rejects_untrusted_urls_and_posts_media(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    svc = WhatsAppService()
    monkeypatch.setattr(settings, "whatsapp_api_token", "test-tok")
    monkeypatch.setattr(settings, "whatsapp_phone_number_id", "9990001")

    with pytest.raises(ValueError):
        await svc.send_video(phone="99900011", video_url="https://evil.example.com/x.mp4")

    with pytest.raises(ValueError):
        await svc.send_video(
            phone="99900011",
            video_url="https://media.balizero.com/portal/ptl-01/x.mp4",
        )

    posted: dict[str, Any] = {}

    class _FakeResp:
        status_code = 200
        content = b"{}"

        def json(self) -> dict[str, Any]:
            return {"messages": [{"id": "wamid.vid.1"}]}

    class _FakeClient:
        async def post(self, url: str, headers: dict[str, str], json: dict[str, Any]):
            posted["url"] = url
            posted["json"] = json
            return _FakeResp()

    monkeypatch.setattr(svc, "_get_client", AsyncMock(return_value=_FakeClient()))

    res = await svc.send_video(
        phone="+99900011",
        video_url="https://media.balizero.com/wa/B2B-03_b2b-hgb-via-pma-vs-leasehold_WA_Mono.mp4",
        caption="Short HGB briefing",
        reply_to_message_id="wamid.orig",
    )
    assert res["messages"][0]["id"] == "wamid.vid.1"
    assert posted["json"]["type"] == "video"
    assert posted["json"]["to"] == "99900011"
    assert posted["json"]["video"]["link"].startswith("https://media.balizero.com/wa/")
    assert posted["json"]["video"]["caption"] == "Short HGB briefing"
    assert posted["json"]["context"] == {"message_id": "wamid.orig"}


def test_whatsapp_send_video_endpoint_validates_catalog_and_sends(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _outbound_rate.clear()
    fake_conn = _FakeConn(fetchval_results=[True])
    app = _build_app()
    app.dependency_overrides[require_team_member] = lambda: {"id": 1, "role": "admin"}
    app.dependency_overrides[get_optional_database_pool] = lambda: _FakePool(fake_conn)
    client = TestClient(app)

    send_mock = AsyncMock(return_value={"messages": [{"id": "wamid.conv.1"}]})
    monkeypatch.setattr(
        "backend.app.routers.whatsapp_conversations.whatsapp_service.send_video",
        send_mock,
    )

    missing = client.post(
        "/api/whatsapp/send-video",
        json={"phone": "+99900012", "video_id": "DOES-NOT-EXIST"},
    )
    assert missing.status_code == 404
    send_mock.assert_not_called()

    ok = client.post(
        "/api/whatsapp/send-video",
        json={"phone": "+99900012", "video_id": "b2b-03"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["success"] is True
    assert body["video_id"] == "B2B-03"
    assert body["message_id"] == "wamid.conv.1"
    send_mock.assert_awaited_once()
    _outbound_rate.clear()


def test_wa_inbox_send_video_gates_window_and_queues_video_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_hdr = "unit-inbox-hdr"
    monkeypatch.setattr(settings, "wa_inbox_api_key", stub_hdr)
    headers = {"X-API-Key": stub_hdr}

    closed_conn = _FakeConn(fetchrow_results=[{"thread_id": 11, "window_open": False}])
    app = _build_app()
    app.dependency_overrides[get_database_pool] = lambda: _FakePool(closed_conn)
    client = TestClient(app)

    r_closed = client.post(
        "/api/wa-inbox/threads/11/send-video",
        headers=headers,
        json={"video_id": "B2B-03", "idempotency_key": "idem-closed"},
    )
    assert r_closed.status_code == 409

    open_conn = _FakeConn(
        fetchrow_results=[
            {"thread_id": 11, "window_open": True},
            {"id": 901},
        ]
    )
    app.dependency_overrides[get_database_pool] = lambda: _FakePool(open_conn)
    r_open = client.post(
        "/api/wa-inbox/threads/11/send-video",
        headers=headers,
        json={"video_id": "B2B-03", "idempotency_key": "idem-open"},
    )
    assert r_open.status_code == 200
    assert r_open.json() == {"message_id": 901, "status": "queued"}
    inserts = [s for s, _ in open_conn.executed if "INSERT INTO meta_inbox_messages" in s]
    assert len(inserts) == 1
    assert "'video'" in inserts[0]


@pytest.mark.asyncio
async def test_wa_inbox_ledger_exposes_only_safe_video_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub_hdr = "unit-inbox-hdr"
    monkeypatch.setattr(settings, "wa_inbox_api_key", stub_hdr)
    now = datetime.now(timezone.utc)
    conn = _FakeConn(
        fetchrow_results=[
            {
                "thread_id": 11,
                "human_handling": False,
                "last_customer_at": now,
                "window_open": True,
            }
        ]
    )
    conn.fetch = AsyncMock(  # type: ignore[attr-defined]
        return_value=[
            {
                "id": 2,
                "meta_message_id": "wamid.2",
                "direction": "outbound",
                "sender_role": "human",
                "body": "Bad URL clip",
                "media_type": "video",
                "media_url": "https://evil.example.com/bad.mp4",
                "status": "sent",
                "error": None,
                "created_at": now,
                "sent_at": now,
            },
            {
                "id": 1,
                "meta_message_id": "wamid.1",
                "direction": "outbound",
                "sender_role": "bot",
                "body": "Valid R2 clip",
                "media_type": "video",
                "media_url": "https://media.balizero.com/wa/B2B-03_valid.mp4",
                "status": "sent",
                "error": None,
                "created_at": now,
                "sent_at": now,
            },
        ]
    )
    app = _build_app()
    app.dependency_overrides[get_database_pool] = lambda: _FakePool(conn)
    client = TestClient(app)

    res = client.get("/api/wa-inbox/threads/11/messages", headers={"X-API-Key": stub_hdr})
    assert res.status_code == 200
    items = res.json()["items"]
    assert items[0]["media_url"] == "https://media.balizero.com/wa/B2B-03_valid.mp4"
    assert items[1]["media_url"] is None


@pytest.mark.asyncio
async def test_bot_video_followup_respects_flag_abstain_dedup_and_queues_grounded_clip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WA_VIDEO_FOLLOWUP_ENABLED", raising=False)
    conn_off = _FakeConn()
    await wa_outbox_worker._maybe_enqueue_bot_video_followup(
        conn_off,
        outbox_id=10,
        message_id=20,
        thread_id=11,
        needs_generation=True,
        human_handling=False,
        persist_abstained=False,
        persist_served_by="codex",
    )
    assert conn_off.executed == []

    monkeypatch.setenv("WA_VIDEO_FOLLOWUP_ENABLED", "true")

    conn_abstain = _FakeConn()
    await wa_outbox_worker._maybe_enqueue_bot_video_followup(
        conn_abstain,
        outbox_id=10,
        message_id=20,
        thread_id=11,
        needs_generation=True,
        human_handling=False,
        persist_abstained=False,
        persist_served_by="support_abstain",
    )
    assert conn_abstain.executed == []

    conn_ok = _FakeConn(
        fetchval_results=[False, "How do I apply for an investor KITAS E28A in Bali?"],
        fetchrow_results=[{"id": 777}],
    )
    await wa_outbox_worker._maybe_enqueue_bot_video_followup(
        conn_ok,
        outbox_id=55,
        message_id=20,
        thread_id=11,
        needs_generation=True,
        human_handling=False,
        persist_abstained=False,
        persist_served_by="codex",
    )
    assert any("m.id = wo.inbound_message_id" in s for s, _ in conn_ok.executed)
    assert any("INSERT INTO meta_inbox_messages" in s for s, _ in conn_ok.executed)
    assert any("INSERT INTO wa_outbox" in s for s, _ in conn_ok.executed)

    # Burst regression: newer inbound arriving during generation must NOT trigger a video
    # using the older bound turn's eligibility.
    class _BurstStoreConn:
        def __init__(self) -> None:
            self.executed: list[tuple[str, tuple[Any, ...]]] = []
            self.messages = {
                10: {"id": 10, "thread_id": 11, "direction": "inbound", "body": "thanks for the update"},
                25: {
                    "id": 25,
                    "thread_id": 11,
                    "direction": "inbound",
                    "body": "How do I apply for an investor KITAS E28A in Bali?",
                },
            }
            self.bound_inbound_id = 10

        async def fetchval(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            if "SELECT EXISTS" in sql:
                return False
            if "JOIN wa_outbox" in sql:
                outbox_id_arg, thread_id_arg, msg_id_arg = args
                assert outbox_id_arg == 56
                assert thread_id_arg == 11
                assert msg_id_arg == 20
                return self.messages[self.bound_inbound_id]["body"]
            return None

        async def fetchrow(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            return None

        async def execute(self, sql: str, *args: Any) -> str:
            self.executed.append((sql, args))
            return "OK"

    burst_conn = _BurstStoreConn()
    await wa_outbox_worker._maybe_enqueue_bot_video_followup(
        burst_conn,
        outbox_id=56,
        message_id=20,
        thread_id=11,
        needs_generation=True,
        human_handling=False,
        persist_abstained=False,
        persist_served_by="codex",
    )
    assert not any("INSERT INTO meta_inbox_messages" in s for s, _ in burst_conn.executed)


@pytest.mark.asyncio
async def test_outbox_worker_dispatches_human_video_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(timezone.utc)

    class _WorkerConn:
        def __init__(self) -> None:
            self.executed: list[tuple[str, tuple[Any, ...]]] = []

        async def fetch(self, sql: str, *args: Any) -> list[Any]:
            self.executed.append((sql, args))
            if "FROM wa_outbox" in sql:
                return [{"id": 42, "thread_id": 11, "message_id": 901, "needs_generation": False, "attempts": 0}]
            return []

        async def fetchrow(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            if "FROM meta_inbox_threads" in sql:
                return {
                    "thread_id": 11,
                    "counterpart_phone": "99900011",
                    "human_handling": True,
                    "last_customer_at": now,
                    "handling_version": 1,
                }
            if "SELECT body, media_type, media_url, sender_role FROM meta_inbox_messages" in sql:
                return {
                    "body": "Quick briefing video",
                    "media_type": "video",
                    "media_url": "https://media.balizero.com/wa/B2B-03_valid.mp4",
                    "sender_role": "human",
                }
            if "UPDATE wa_outbox" in sql:
                return {"id": 42}
            if "wa_status_pending" in sql:
                return None
            return {"id": 42}

        async def fetchval(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            if "pg_try_advisory_lock" in sql or "pg_advisory_unlock" in sql or "last_customer_at IS NOT NULL" in sql:
                return True
            return None

        async def execute(self, sql: str, *args: Any) -> str:
            self.executed.append((sql, args))
            return "OK"

        @asynccontextmanager
        async def transaction(self):
            yield self

    class _WorkerPool:
        def __init__(self, conn: _WorkerConn) -> None:
            self._conn = conn

        async def execute(self, sql: str, *args: Any) -> str:
            return await self._conn.execute(sql, *args)

        @asynccontextmanager
        async def acquire(self):
            yield self._conn

    class _FakeWhatsApp:
        def __init__(self) -> None:
            self.video_calls: list[dict[str, Any]] = []
            self.text_calls: list[dict[str, Any]] = []

        async def send_video(self, **kwargs: Any) -> dict[str, Any]:
            self.video_calls.append(kwargs)
            return {"messages": [{"id": "wamid.outbox.vid.1"}]}

        async def send_message(self, **kwargs: Any) -> dict[str, Any]:
            self.text_calls.append(kwargs)
            return {"messages": [{"id": "wamid.outbox.txt.1"}]}

    monkeypatch.setenv("WA_VIDEO_FOLLOWUP_ENABLED", "false")
    wconn = _WorkerConn()
    fwa = _FakeWhatsApp()
    outcome = await wa_outbox_worker.process_outbox_once(_WorkerPool(wconn), fwa, AsyncMock())
    assert outcome == "sent"
    assert len(fwa.video_calls) == 1
    assert fwa.video_calls[0]["video_url"] == "https://media.balizero.com/wa/B2B-03_valid.mp4"
    assert fwa.video_calls[0]["caption"] == "Quick briefing video"
    assert fwa.text_calls == []


@pytest.mark.asyncio
async def test_outbox_worker_aborts_queued_bot_video_when_human_takeover_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(timezone.utc)

    class _TakeoverConn:
        def __init__(self) -> None:
            self.executed: list[tuple[str, tuple[Any, ...]]] = []

        async def fetch(self, sql: str, *args: Any) -> list[Any]:
            self.executed.append((sql, args))
            if "FROM wa_outbox" in sql:
                return [{"id": 43, "thread_id": 12, "message_id": 902, "needs_generation": False, "attempts": 0}]
            return []

        async def fetchrow(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            if "FROM meta_inbox_threads" in sql:
                return {
                    "thread_id": 12,
                    "counterpart_phone": "99900012",
                    "human_handling": True,
                    "last_customer_at": now,
                    "handling_version": 2,
                }
            if "SELECT body, media_type, media_url, sender_role FROM meta_inbox_messages" in sql:
                return {
                    "body": "Follow-up briefing video",
                    "media_type": "video",
                    "media_url": "https://media.balizero.com/wa/B2B-03_valid.mp4",
                    "sender_role": "bot",
                }
            if "UPDATE wa_outbox" in sql:
                return {"id": 43}
            return None

        async def fetchval(self, sql: str, *args: Any) -> Any:
            self.executed.append((sql, args))
            if "pg_try_advisory_lock" in sql or "pg_advisory_unlock" in sql:
                return True
            if "SELECT human_handling FROM meta_inbox_threads" in sql:
                return True
            return None

        async def execute(self, sql: str, *args: Any) -> str:
            self.executed.append((sql, args))
            return "OK"

        @asynccontextmanager
        async def transaction(self):
            yield self

    class _TakeoverPool:
        def __init__(self, conn: _TakeoverConn) -> None:
            self._conn = conn

        async def execute(self, sql: str, *args: Any) -> str:
            return await self._conn.execute(sql, *args)

        @asynccontextmanager
        async def acquire(self):
            yield self._conn

    class _NoSendWhatsApp:
        def __init__(self) -> None:
            self.video_calls: list[dict[str, Any]] = []

        async def send_video(self, **kwargs: Any) -> dict[str, Any]:
            self.video_calls.append(kwargs)
            return {}

    monkeypatch.setenv("WA_VIDEO_FOLLOWUP_ENABLED", "true")
    tconn = _TakeoverConn()
    fwa = _NoSendWhatsApp()
    outcome = await wa_outbox_worker.process_outbox_once(_TakeoverPool(tconn), fwa, AsyncMock())
    assert outcome == "aborted_human"
    assert fwa.video_calls == []
    assert any("aborted_human_takeover_pre_send" in str(s) for s, _ in tconn.executed)
