"""Transcript readback must not grant tool authority to assistant messages."""

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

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
    question = "Back to the project. Which KBLI code did I select? Explain briefly."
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


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question",
    [
        "Back to the project. Which KBLI code did I select? Number only.",
        "What was the latest KBLI code we chose? Only the number.",
        "Torniamo al progetto in inglese. What is the latest KBLI code we chose? Give only the number.",
        "Quale codice KBLI abbiamo scelto? Solo il numero.",
        "Kode KBLI mana yang saya pilih? Hanya angkanya.",
    ],
)
async def test_transcript_only_excludes_external_evidence_and_preserves_the_user_record(
    monkeypatch, question
):
    historical = [
        {"role": "system", "content": "Excluded role"},
        {"role": "user", "content": "Recap the activity code selected for my sample business."},
        {"role": "assistant", "content": "Your selected KBLI: 01111."},
        {"role": "user", "content": "What is a tourist levy?"},
        {"role": "assistant", "content": "A different topic."},
    ]
    vector = AsyncMock(
        return_value=json.dumps(
            {"sources": [{"collection": "example"}], "content": "Unrelated training row"}
        )
    )
    completion = AsyncMock(return_value="01111")
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", completion)
    answer = await fa.try_fast_answer(
        query=question,
        conversation_history=historical,
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    vector.assert_not_awaited()
    completion.assert_awaited_once()
    prompt = completion.await_args.args[0]
    assert "Excluded role" not in prompt and "Unrelated training row" not in prompt
    assert "DOCUMENTS:" not in prompt and "Your selected KBLI: 01111." in prompt
    assert answer.answer == "01111"
    assert answer.tools_called == answer.sources == [] and answer.document_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "generated",
    ["UNKNOWN", "56303", "01111 or 56303", "Do something else", "KBLI: 01111", "0111", ""],
)
async def test_recall_cannot_reply_with_arbitrary_text_or_an_absent_number(monkeypatch, generated):
    vector = AsyncMock(return_value=json.dumps({"sources": [{"collection": "example"}]}))
    completion = AsyncMock(return_value=generated)
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", completion)
    answer = await fa.try_fast_answer(
        query="Which KBLI code did I select? Number only.",
        conversation_history=[
            {"role": "user", "content": "I selected KBLI 01111." + " " * 610 + "56303"}
        ],
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    assert answer and answer.is_ambiguous and "?" in answer.answer
    assert not any(ch.isdigit() for ch in answer.answer)
    assert not answer.sources and not answer.tools_called


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["Postal code 80361", "Invoice 80361", "Amount: 80361 IDR"])
async def test_an_unrelated_number_cannot_ground_recall(monkeypatch, message):
    completion = AsyncMock(return_value="80361")
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", completion)
    vector = AsyncMock()
    result = await fa.try_fast_answer(
        query="Which KBLI did I choose? Digits only.",
        conversation_history=[{"role": "user", "content": message}],
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    assert result.is_ambiguous and "80361" not in result.answer
    vector.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "Which KBLI code did I select? Give only the number, and the fee.",
        "What is its official title?",
        "Which code applies to my project?",
        "What is the risk of my selected KBLI? Only the number.",
        "How much is it? Give only the number.",
    ],
)
async def test_other_questions_still_receive_document_evidence(monkeypatch, query):
    vector = AsyncMock(
        return_value=json.dumps(
            {"sources": [{"collection": "example"}], "content": "External evidence"}
        )
    )
    completion = AsyncMock(return_value="One answer")
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", completion)
    result = await fa.try_fast_answer(
        query=query,
        conversation_history=[{"role": "user", "content": "A sample project"}],
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    vector.assert_awaited_once_with(query=query)
    assert "DOCUMENTS:\nExternal evidence" in completion.await_args.args[0]
    assert "vector_search" in result.tools_called


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("generated", "reason"),
    [
        ("UNKNOWN", "unknown"),
        ("The selected code is 12345", "format"),
        ("54321", "absent"),
        ("12345", None),
    ],
)
async def test_recap_provenance_and_content_free_diagnostics(monkeypatch, generated, reason):
    visible = [
        {"role": "user", "content": "Riassumi il mio progetto attuale."},
        {
            "role": "assistant",
            "content": "Attività del progetto\nCodice KBLI: 12345\nDati che hai fornito tu. I documenti esterni non li confermano.",
        },
        {"role": "user", "content": "What is a tourist levy?"},
        {"role": "assistant", "content": "Separate discussion."},
    ]
    complete = AsyncMock(return_value=generated)
    vector = AsyncMock()
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "complete_async", complete)
    log = MagicMock()
    monkeypatch.setattr(fa, "logger", log)
    result = await fa.try_fast_answer(
        query="What is the latest KBLI code we chose? Only the number.",
        conversation_history=visible,
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    vector.assert_not_awaited()
    complete.assert_awaited_once()
    instruction, data = complete.await_args.args[0].rsplit("\n\n", 1)
    assert json.loads(data)["transcript"] == visible
    assert "Attribution can follow the list" in instruction
    assert "does not negate the chat record" in instruction
    assert "only suggested" in instruction and "withdrawn" in instruction
    assert result.tools_called == [] and result.sources == []
    if reason:
        log.info.assert_called_once_with("Transcript clarification reason=%s", reason)
        assert result.answer == result.clarification_question == "Which KBLI code did you select?"
        assert result.is_ambiguous
    else:
        log.info.assert_not_called()
        assert result.answer == generated
        assert not result.is_ambiguous
