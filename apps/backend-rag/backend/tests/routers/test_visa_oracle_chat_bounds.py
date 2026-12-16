"""Input-bound and history-typing tests for POST /api/v1/visa-oracle/chat."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_database_pool
from backend.app.routers.visa_oracle import router
from backend.llm.claude_oauth_client import ClaudeOAuthResponse

CHAT_URL = "/api/v1/visa-oracle/chat"


class _StrongSearch:
    async def search_hybrid(self, **_kw: Any) -> dict[str, Any]:
        return {
            "results": [{"content": "C1 is the tourist visa.", "score": 0.9, "source": "imigrasi"}]
        }


@pytest.fixture
def captured_prompts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    prompts: list[str] = []

    async def _complete(prompt: str, **_kw: Any) -> ClaudeOAuthResponse:
        prompts.append(prompt)
        return ClaudeOAuthResponse(
            text="Stay up to 60 days.", token_label="console_1", elapsed_s=0.1, attempts=1
        )

    monkeypatch.setattr("backend.services.rag.hybrid_search.HybridSearchService", _StrongSearch)
    monkeypatch.setattr("backend.llm.claude_oauth_client.complete_async", _complete)
    monkeypatch.setattr(
        "backend.app.routers.visa_oracle._persist_session_append_message",
        AsyncMock(),
    )
    return prompts


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_database_pool] = lambda: MagicMock()
    return TestClient(app, raise_server_exceptions=False)


def _payload(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "session_id": "vo_1765700000000_ab12cd3",
        "message": "How long can I stay on a C1?",
    }
    body.update(overrides)
    return body


def test_non_dict_history_item_returns_422(client: TestClient, captured_prompts: list[str]) -> None:
    resp = client.post(
        CHAT_URL,
        json=_payload(conversation_history=[{"role": "user", "content": "Hi"}, "bad-item"]),
    )
    assert resp.status_code == 422
    assert captured_prompts == []


@pytest.mark.parametrize("item", [{"role": "user", "content": 42}, {"role": 7, "content": "Hi"}])
def test_non_string_history_field_returns_422(
    client: TestClient, captured_prompts: list[str], item: dict[str, Any]
) -> None:
    resp = client.post(CHAT_URL, json=_payload(conversation_history=[item]))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_500_item_history_accepted_and_only_last_4_reach_prompt(
    client: TestClient, captured_prompts: list[str]
) -> None:
    history = [
        {
            "role": "user" if i % 2 == 0 else "assistant",
            "content": f"history-msg-{i}",
        }
        for i in range(500)
    ]
    resp = client.post(CHAT_URL, json=_payload(conversation_history=history))
    assert resp.status_code == 200
    assert len(captured_prompts) == 1
    prompt = captured_prompts[0]
    history_block = prompt.split("[Previous conversation:\n", 1)[1].split("]\n\n", 1)[0]
    assert history_block.splitlines() == [
        "user: history-msg-496",
        "assistant: history-msg-497",
        "user: history-msg-498",
        "assistant: history-msg-499",
    ]


def test_long_history_slices_before_item_validation(
    client: TestClient, captured_prompts: list[str]
) -> None:
    history: list[Any] = ["dropped"] * 480 + [
        {"role": "user", "content": f"kept-{i}"} for i in range(20)
    ]
    resp = client.post(CHAT_URL, json=_payload(conversation_history=history))
    assert resp.status_code == 200
    assert len(captured_prompts) == 1
    assert "user: kept-19" in captured_prompts[0]
    assert "dropped" not in captured_prompts[0]


def test_message_over_4000_chars_returns_422(
    client: TestClient, captured_prompts: list[str]
) -> None:
    resp = client.post(CHAT_URL, json=_payload(message="x" * 4001))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_message_at_4000_chars_accepted(client: TestClient, captured_prompts: list[str]) -> None:
    resp = client.post(CHAT_URL, json=_payload(message="x" * 4000))
    assert resp.status_code == 200
    assert len(captured_prompts) == 1


@pytest.mark.parametrize("field", ["message", "session_id"])
def test_empty_required_string_returns_422(
    client: TestClient, captured_prompts: list[str], field: str
) -> None:
    resp = client.post(CHAT_URL, json=_payload(**{field: ""}))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_session_id_over_128_chars_returns_422(
    client: TestClient, captured_prompts: list[str]
) -> None:
    resp = client.post(CHAT_URL, json=_payload(session_id="s" * 129))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_session_id_at_128_chars_accepted(client: TestClient, captured_prompts: list[str]) -> None:
    resp = client.post(CHAT_URL, json=_payload(session_id="s" * 128))
    assert resp.status_code == 200
    assert len(captured_prompts) == 1


def test_mouth_shaped_request_succeeds_with_extra_history_keys(
    client: TestClient, captured_prompts: list[str]
) -> None:
    resp = client.post(
        CHAT_URL,
        json=_payload(
            language="en",
            quiz_answers={
                "nationality": "US",
                "purpose": "visit",
                "duration": "short",
                "family": "solo",
            },
            conversation_history=[
                {
                    "role": "system",
                    "content": "I provide information based on current Indonesian immigration data.",
                },
                {"role": "user", "content": "Hello"},
                {
                    "role": "assistant",
                    "content": "Hi! How can I help?",
                    "confidence": "NORMAL",
                    "sources": ["imigrasi.go.id"],
                },
            ],
        ),
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "success": True,
        "answer": "Stay up to 60 days.",
        "confidence": "NORMAL",
        "sources": ["imigrasi"],
        "session_id": "vo_1765700000000_ab12cd3",
        "review_reasons": [],
    }
    assert len(captured_prompts) == 1
    assert "user: Hello\nassistant: Hi! How can I help?" in captured_prompts[0]


@pytest.mark.parametrize("key", ["nationality", "purpose", "duration"])
def test_quiz_answer_over_100_chars_returns_422(
    client: TestClient, captured_prompts: list[str], key: str
) -> None:
    quiz = {"nationality": "German", "purpose": "work", "duration": "long", key: "x" * 101}
    resp = client.post(CHAT_URL, json=_payload(quiz_answers=quiz))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_nested_quiz_answer_counts_as_its_text(
    client: TestClient, captured_prompts: list[str]
) -> None:
    resp = client.post(CHAT_URL, json=_payload(quiz_answers={"nationality": {"x": "y" * 200}}))
    assert resp.status_code == 422
    assert captured_prompts == []


def test_mouth_quiz_answers_at_100_chars_accepted(
    client: TestClient, captured_prompts: list[str]
) -> None:
    quiz = {"nationality": "x" * 100, "purpose": "work", "duration": "long", "family": "solo"}
    resp = client.post(CHAT_URL, json=_payload(quiz_answers=quiz))
    assert resp.status_code == 200
    assert len(captured_prompts) == 1
