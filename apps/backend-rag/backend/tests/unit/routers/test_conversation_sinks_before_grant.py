"""Conversation sinks closed before the conversations INSERT grant.

Guilt and innocence per change, with canary values that must never reach a log,
a span attribute or the title model.
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import Request

from backend.app.core.config import Settings
from backend.app.routers import agentic_rag as agentic
from backend.app.routers.agentic_rag import AgenticQueryRequest

CANARY_EMAIL = "canary.person@example.test"
CANARY_USER = "canary-user-000000"
CANARY_SESSION = "canary-session-000000"
CANARY_TEXT = "canary-body-text-000000"
ALL_CANARIES = (CANARY_EMAIL, CANARY_USER, CANARY_SESSION, CANARY_TEXT)


def _assert_clean(caplog_text: str, *extra: str) -> None:
    for canary in (*ALL_CANARIES, *extra):
        assert canary not in caplog_text, canary


class _Acquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return False


def _pool(conn) -> MagicMock:
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=_Acquire(conn))
    return pool


# --- Change 1: history lookup, query path, stream path, spans -----------------


@pytest.mark.asyncio
async def test_history_lookup_logs_no_identifier_and_still_logs(caplog) -> None:
    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        side_effect=[{"email": CANARY_EMAIL}, {"messages": [{"role": "user", "content": "x"}]}]
    )
    with caplog.at_level(logging.DEBUG):
        out = await agentic.get_conversation_history_for_agentic(
            conversation_id=None,
            session_id=CANARY_SESSION,
            user_id=CANARY_USER,
            db_pool=_pool(conn),
        )
    assert len(out) == 1
    _assert_clean(caplog.text)
    assert "Retrieved 1 messages" in caplog.text
    assert "Resolved email" in caplog.text


@pytest.mark.asyncio
async def test_history_lookup_unresolved_and_no_pool_log_no_identifier(caplog) -> None:
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=[None, None])
    with caplog.at_level(logging.DEBUG):
        await agentic.get_conversation_history_for_agentic(
            conversation_id=None,
            session_id=CANARY_SESSION,
            user_id=CANARY_USER,
            db_pool=_pool(conn),
        )
        await agentic.get_conversation_history_for_agentic(
            conversation_id=None, session_id=None, user_id=CANARY_USER, db_pool=None
        )
    _assert_clean(caplog.text)
    assert "Could not find email" in caplog.text
    assert "Cannot retrieve conversation history" in caplog.text


@pytest.mark.asyncio
async def test_history_lookup_error_logs_type_not_message(caplog) -> None:
    conn = MagicMock()
    conn.fetchrow = AsyncMock(side_effect=RuntimeError(f"row {CANARY_EMAIL} {CANARY_TEXT}"))
    with caplog.at_level(logging.DEBUG):
        out = await agentic.get_conversation_history_for_agentic(
            conversation_id=7, session_id=None, user_id=CANARY_EMAIL, db_pool=_pool(conn)
        )
    assert out == []
    _assert_clean(caplog.text)
    assert "RuntimeError" in caplog.text


@pytest.mark.asyncio
async def test_query_error_logs_type_and_route_frames_but_not_the_message(caplog) -> None:
    orchestrator = AsyncMock()
    orchestrator.process_query = AsyncMock(side_effect=RuntimeError(f"boom {CANARY_TEXT}"))
    ab = MagicMock()
    ab.assign_variant = MagicMock(return_value="control")
    ab.get_variant_config = MagicMock(return_value={})
    user = {"email": CANARY_EMAIL, "user_id": CANARY_USER}
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(agentic, "get_ab_test_manager", return_value=ab),
        pytest.raises(Exception) as exc_info,
    ):
        await agentic.query_agentic_rag(
            request=AgenticQueryRequest(query=CANARY_TEXT, session_id=CANARY_SESSION),
            current_user=user,
            orchestrator=orchestrator,
            db_pool=None,
        )
    assert getattr(exc_info.value, "status_code", None) == 500
    _assert_clean(caplog.text)
    assert "Error in query_agentic_rag: RuntimeError" in caplog.text
    assert "File " in caplog.text
    assert "agentic_rag.py" in caplog.text
    assert "Sync query: user=id:" in caplog.text


@pytest.mark.asyncio
async def test_stream_logs_and_span_attributes_carry_no_identifier_or_preview(caplog) -> None:
    http_request = MagicMock(spec=Request)
    http_request.state = MagicMock()
    http_request.state.correlation_id = "corr-000000"
    http_request.is_disconnected = AsyncMock(return_value=False)
    http_request.headers = {}

    async def events():
        yield {"type": "token", "data": "answer"}
        yield {"type": "done", "data": "[DONE]"}

    orchestrator = AsyncMock()
    orchestrator.stream_query = MagicMock(return_value=events())

    class _Repo:
        def __init__(self, *_a, **_k):
            pass

        async def save_messages(self, **_k):
            raise RuntimeError(f"persist {CANARY_EMAIL} {CANARY_TEXT}")

    captured: list = []

    class _Span:
        def __init__(self, name, attrs=None):
            captured.append(("span", name, attrs))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    user = {"email": CANARY_EMAIL, "user_id": CANARY_USER}
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(agentic, "trace_span", side_effect=_Span),
        patch.object(
            agentic,
            "add_span_event",
            side_effect=lambda n, a=None: captured.append(("event", n, a)),
        ),
        patch.object(agentic, "ConversationRepository", _Repo),
        patch.object(
            agentic,
            "get_conversation_history_for_agentic",
            AsyncMock(side_effect=RuntimeError(f"hist {CANARY_EMAIL}")),
        ),
    ):
        response = await agentic.stream_agentic_rag(
            request_body=AgenticQueryRequest(
                query=CANARY_TEXT * 5, session_id=CANARY_SESSION, conversation_id=5
            ),
            http_request=http_request,
            current_user=user,
            orchestrator=orchestrator,
            db_pool=_pool(MagicMock()),
        )
        async for _ in response.body_iterator:
            pass
    _assert_clean(caplog.text)
    _assert_clean(repr(captured))
    assert "SSE stream request started" in caplog.text
    assert "query_hash=" in caplog.text
    assert "Failed to persist conversation: RuntimeError" in caplog.text
    assert "Failed to load history: RuntimeError" in caplog.text
    assert "correlation_id=corr-000000" in caplog.text


def test_context_manager_logs_no_identifier_name_or_facts(caplog) -> None:
    import asyncio

    from backend.services.rag.agentic import context_manager as cm

    conn = MagicMock()
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 1,
            "name": CANARY_TEXT,
            "role": "member",
            "department": None,
            "preferred_language": "en",
            "notes": None,
            "email": CANARY_EMAIL,
            "latest_conversation": None,
        }
    )
    facts = MagicMock()
    facts.profile_facts = [f"fact {CANARY_TEXT}"]
    facts.collective_facts = []
    facts.kg_entities = []
    facts.timeline_summary = ""
    facts.summary = ""
    facts.counters = {}
    orchestrator = MagicMock()
    orchestrator.get_user_context = AsyncMock(return_value=facts)
    fetch_profile = cm.fetch_profile_and_history
    fetch_memory = cm.fetch_memory_facts
    with caplog.at_level(logging.DEBUG):
        asyncio.run(fetch_profile(_pool(conn), CANARY_USER, CANARY_SESSION))
        asyncio.run(fetch_memory(orchestrator, CANARY_USER, "q"))
        conn.fetchrow = AsyncMock(side_effect=cm.asyncpg.PostgresError(CANARY_EMAIL))
        asyncio.run(fetch_profile(_pool(conn), CANARY_USER, CANARY_SESSION))
        orchestrator.get_user_context = AsyncMock(side_effect=ValueError(CANARY_EMAIL))
        asyncio.run(fetch_memory(orchestrator, CANARY_USER, "q"))
    _assert_clean(caplog.text)
    assert "Found profile" in caplog.text
    assert "Memory loaded" in caplog.text


# --- Change 3: title generation ----------------------------------------------


def test_stored_context_is_off_and_the_title_flag_is_gone() -> None:
    assert "whatsapp_openclaw_send_stored_context" not in Settings.model_fields
    assert "conversation_title_generation_enabled" not in Settings.model_fields
