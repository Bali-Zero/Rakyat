"""Capture the real worker path without a delivery transport."""

from unittest.mock import AsyncMock

import pytest

from backend.services import whatsapp_ack
from backend.services.integrations import wa_codex_leg as leg
from backend.tests.unit.services.test_wa_codex_leg import _run, _wire_stubs


@pytest.mark.asyncio
async def test_answer_to_the_workers_own_invitation_is_immediate(monkeypatch):
    monkeypatch.setattr(leg, "sender_style", AsyncMock(return_value="owner"))
    _wire_stubs(monkeypatch, query="Mi riconosci?")
    first = await _run()
    assert "Zero" in first.text
    history = [
        {"role": "user", "content": "Mi riconosci?"},
        {"role": "assistant", "content": first.text},
    ]
    query = "Su cosa possiamo lavorare"
    stubs = _wire_stubs(monkeypatch, query=query, history=history)
    result = await _run()
    assert result.served_by == "scripted_identity"
    assert "Zero" in result.text and "KBLI" in result.text and "checklist" in result.text
    assert "?" in result.text
    assert not whatsapp_ack.should_send_ack(query, "synthetic")
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    stubs.finalize.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text,style,expected",
    [
        ("Ciao Zantara! Su che cosa possiamo lavorare insieme oggi?", "owner", "Zero"),
        ("Su quali attività possiamo lavorare?", "team", "checklist"),
        ("Che cosa possiamo fare insieme?", "client", "pratica"),
        ("Come puoi aiutarmi oggi?", "lead", "Indonesia"),
        ("What can we work on together?", "team", "checklist"),
        ("What can you help me with?", "owner", "Zero"),
        ("How can you help me?", "client", "case"),
        ("Apa yang bisa kita kerjakan bersama?", "team", "dokumen"),
        ("Apa yang bisa kamu bantu?", "lead", "Indonesia"),
    ],
)
async def test_short_capability_turn_is_localized_and_not_acked(monkeypatch, text, style, expected):
    monkeypatch.setattr(leg, "sender_style", AsyncMock(return_value=style))
    stubs = _wire_stubs(monkeypatch, query=text)
    result = await _run()
    assert result.served_by == "scripted_identity" and expected in result.text
    assert not whatsapp_ack.should_send_ack(text, "orientation")
    stubs.offer_job.assert_not_awaited()
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "Su cosa possiamo lavorare con il mio KITAS?",
        "Possiamo lavorare in Indonesia?",
        "Cosa possiamo fare?",
        "What can we do?",
        "Apa yang bisa kita lakukan?",
        "Posso lavorare con questo permesso?",
        "Su cosa possiamo lavorare? E quanto costa?",
        "Cosa possiamo fare con la PT PMA?",
        "Su cosa possiamo lavorare senza documenti?",
        "What can we work on if my passport expired?",
        "Can we work on a tourist visa?",
        "Can you help me with an invoice?",
        "Apa yang bisa kita kerjakan dengan visa ini?",
    ],
)
async def test_a_concrete_question_still_goes_to_retrieval(monkeypatch, text):
    monkeypatch.setattr(leg, "sender_style", AsyncMock(return_value="owner"))
    stubs = _wire_stubs(monkeypatch, query=text)
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == text
