"""POST /api/v1/visa-oracle/chat when every Claude seat has failed."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers.visa_oracle import (
    ABSTAIN_FALLBACK_BY_LANG,
    HEDGING_PREFIX_BY_LANG,
    TIMEOUT_FALLBACK_BY_LANG,
    router,
)
from backend.llm.claude_oauth_client import ClaudeOAuthError, ClaudeOAuthResponse
from backend.services.visa_oracle.chat_fallback import FallbackAnswer, FallbackOutcome

BRIDGE = "backend.services.visa_oracle.chat_fallback.answer_through_broker"


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch):
    persisted = AsyncMock()
    monkeypatch.setattr(
        "backend.app.routers.visa_oracle._persist_session_append_message", persisted
    )
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    client = TestClient(app, raise_server_exceptions=False)

    def _ask(
        *,
        claude: Any,
        bridge: AsyncMock,
        score: float = 0.9,
        message: str = "How long can I stay on a C1?",
        earlier: str = "Hi",
        search_s: float = 0.0,
    ) -> tuple[dict[str, Any], Any]:
        class _Search:
            async def search_hybrid(self, **_kw: Any) -> dict[str, Any]:
                await asyncio.sleep(search_s)
                hit = {"content": "C1 is the tourist visa.", "score": score, "source": "imigrasi"}
                return {"results": [hit]}

        monkeypatch.setattr("backend.services.rag.hybrid_search.HybridSearchService", _Search)
        monkeypatch.setattr("backend.llm.claude_oauth_client.complete_async", claude)
        monkeypatch.setattr(BRIDGE, bridge)
        response = client.post(
            "/api/v1/visa-oracle/chat",
            json={
                "session_id": "vo_1765700000000_ab12cd3",
                "message": message,
                "conversation_history": [{"role": "user", "content": earlier}],
            },
        )
        assert response.status_code == 200
        return response.json(), persisted

    return _ask


def _down() -> AsyncMock:
    return AsyncMock(side_effect=ClaudeOAuthError("every seat failed"))


def test_visitor_gets_the_bridge_answer(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.ANSWERED, "Up to 60 days."))
    body, persisted = chat(claude=_down(), bridge=bridge)
    assert (body["answer"], body["confidence"]) == ("Up to 60 days.", "NORMAL")
    assert body["sources"] == ["imigrasi"]
    sent = bridge.await_args.kwargs
    assert sent["question"] == "How long can I stay on a C1?"
    assert sent["history"] == [{"role": "user", "content": "Hi"}]
    assert sent["chunks"] == ["C1 is the tourist visa."]
    assert "Respond in English" in sent["instructions"]
    assert "at least 6 months" in sent["instructions"]  # the passport rule of today
    assert persisted.call_count == 2


def test_weak_evidence_keeps_the_hedging_prefix(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.ANSWERED, "Up to 60 days."))
    body, _ = chat(claude=_down(), bridge=bridge, score=0.4)
    assert body["answer"] == HEDGING_PREFIX_BY_LANG["en"] + "Up to 60 days."


def test_unsupported_evidence_abstains(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.UNSUPPORTED))
    body, persisted = chat(claude=_down(), bridge=bridge)
    assert body["answer"] == ABSTAIN_FALLBACK_BY_LANG["en"]
    assert (body["confidence"], body["sources"]) == ("ABSTAIN", [])
    assert persisted.call_count == 0


def test_unsupported_evidence_still_explains_a_retired_code(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.UNSUPPORTED))
    body, _ = chat(claude=_down(), bridge=bridge, message="Can I extend my B211A?")
    assert "B211A" in body["answer"]
    assert body["answer"] != ABSTAIN_FALLBACK_BY_LANG["en"]
    assert body["review_reasons"]
    assert (body["confidence"], body["sources"]) == ("ABSTAIN", [])


def test_the_bridge_gets_whole_turns_and_the_time_already_spent(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.UNAVAILABLE))
    chat(claude=_down(), bridge=bridge, earlier="z" * 300, search_s=0.2)
    sent = bridge.await_args.kwargs
    assert sent["history"] == [{"role": "user", "content": "z" * 300}]  # shortened once redacted
    assert sent["elapsed_s"] >= 0.2  # the search counts too


def test_both_doors_down_keep_todays_message(chat) -> None:
    bridge = AsyncMock(return_value=FallbackAnswer(FallbackOutcome.UNAVAILABLE))
    body, _ = chat(claude=_down(), bridge=bridge)
    assert body["answer"] == TIMEOUT_FALLBACK_BY_LANG["en"]


def test_bridge_is_not_asked_while_claude_answers(chat) -> None:
    bridge = AsyncMock()
    ok = ClaudeOAuthResponse(text="60 days.", token_label="console_1", elapsed_s=0.1, attempts=1)
    claude = AsyncMock(return_value=ok)
    body, _ = chat(claude=claude, bridge=bridge)
    assert body["answer"] == "60 days."
    assert "at least 6 months" in claude.await_args.args[0]
    bridge.assert_not_awaited()
