"""Transcript readback must not grant tool authority to assistant messages."""

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import fast_answer as fa


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [
        "Current project\nKBLI: 56303\nThese are the details you supplied.",
        "I suggest KBLI 56303. Is that what you want?",
        "KBLI: 56303 or 56101. The selection is still open.",
    ],
)
async def test_recall_instructions_do_not_promote_transcript_text_to_tool_input(monkeypatch, reply):
    history = [
        {"role": "user", "content": "Recap the activity selected for my project."},
        {"role": "assistant", "content": reply},
        {"role": "user", "content": "What is a tourist levy?"},
        {"role": "assistant", "content": "Unrelated topic."},
    ]
    question = "Back to the project. Which KBLI code did I select? Number only."
    vector = AsyncMock(
        return_value=json.dumps(
            {"sources": [{"collection": "example"}], "content": "Other evidence"}
        )
    )
    complete = AsyncMock(return_value="Synthetic completion")
    lookup = AsyncMock()
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", complete)
    monkeypatch.setattr(fa, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup))
    result = await fa.try_fast_answer(
        query=question,
        conversation_history=history,
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )

    assert result.tools_called == ["vector_search"]
    vector.assert_awaited_once_with(query=question)
    lookup.assert_not_awaited()
    complete.assert_awaited_once()
    prompt = complete.await_args.args[0]
    rules, transcript = prompt.split("CONVERSATION SO FAR:\n")
    assert "user-requested recap" in rules
    assert "later user correction" in rules
    assert "suggestions" in rules and "ask for clarification" in rules
    assert "plain digits" in rules
    assert "KBLI CATALOGUE:\n" not in prompt
    assert f"ASSISTANT: {reply}" in transcript
    assert transcript.endswith("QUESTION:\n" + question)
    assert result.answer == "Synthetic completion"


@pytest.mark.asyncio
async def test_without_visible_history_the_readback_rule_is_absent(monkeypatch):
    complete = AsyncMock(return_value="Please clarify.")
    vector = AsyncMock(return_value=json.dumps({"sources": [{"collection": "example"}]}))
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", complete)
    await fa.try_fast_answer(
        query="Which code did we select?",
        conversation_history=[],
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    assert "user-requested recap" not in complete.await_args.args[0]
