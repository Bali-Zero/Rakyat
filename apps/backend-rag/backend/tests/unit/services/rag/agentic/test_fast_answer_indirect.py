"""Real dispatcher, with synthetic retrieval and completion only."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import fast_answer as fa
from backend.services.rag.agentic.fast_answer_pricing import price_category


@pytest.mark.parametrize(
    ("previous", "query", "expected"),
    [
        ("Investor KITAS", "Berapa biaya jasa buat yang tadi?", "kitas"),
        ("PT PMA", "Potrei avere un'indicazione del costo per procedere?", "business_setup"),
        ("Investor KITAS", "How much would it cost to arrange that?", "kitas"),
        ("KITAS", "Che cifra dovrei mettere in conto per questo servizio?", "kitas"),
        ("PT PMA", "Untuk jasa tersebut, berapa biaya yang perlu kami siapkan?", "business_setup"),
        ("PT PMA formation", "What will that set us back?", "business_setup"),
        ("Investor KITAS", "What should we budget for that?", "kitas"),
        ("PT PMA setup", "What should I budget to get that set up?", "business_setup"),
        ("Getting an investor KITAS", "How much would that come to?", "kitas"),
        ("I want a KITAS", "What is your fee for handling that application?", "kitas"),
        ("Aprire una società", "Mi sapete dire a quanto ammonterebbe la spesa?", "business_setup"),
        ("Voglio il KITAS", "Per quella pratica, su che cifra siamo?", "kitas"),
        ("Aprire una PT PMA", "E quanto verrebbe a costarci, in tutto?", "business_setup"),
        ("Voglio il KITAS", "Mi può indicare il costo del servizio?", "kitas"),
        ("Pengurusan KITAS", "Berapa tarif layanan yang kita bahas tadi?", "kitas"),
        ("Pendirian PT PMA", "Kira-kira siapkan anggaran berapa ya?", "business_setup"),
        ("PT PMA", "Kalau dilanjutkan, perlu siapin dana berapa?", "business_setup"),
        ("KITAS", "What is your service quote for PT PMA incorporation?", "business_setup"),
        ("PT PMA", "Quanto mi preventivate per il KITAS?", "kitas"),
        ("", "Quanto quotate il servizio di costituzione della PT PMA?", "business_setup"),
        ("", "How should I account for the payment on receipt number 12345?", None),
        ("PT PMA", "How should I account for a payment documented by a receipt?", None),
        ("PT PMA", "What should I budget for a coffee machine?", None),
        ("KITAS", "What should we budget for that holiday?", None),
        ("KITAS", "Quanto verrebbe a durare la pratica?", None),
        ("PT PMA", "Kalau lanjut, perlu siapkan dana berapa hari sebelumnya?", None),
        ("PT PMA", "Berapa lama pengurusan yang tadi?", None),
        ("PT PMA", "How much is that government fee?", "all"),
        ("I need a KITAS", "How much would that service cost for a visa?", "visa"),
        ("Forget PT PMA", "What should I budget for that?", None),
        ("PT PMA or investor KITAS", "What should I budget for that?", None),
        ("A laptop", "How much would that service cost?", "all"),
        ("PT PMA", "What is the price of a bicycle?", "all"),
        ("PT PMA", "I requested a service quote last Monday.", None),
        ("", "I already have a service quote for a KITAS.", None),
        (
            "",
            "How do I record the payment on a receipt? Can I make payments for my KITAS?",
            "kitas",
        ),
    ],
)
def test_service_context(previous, query, expected):
    history = [
        {"role": "user", "content": previous},
        {"role": "assistant", "content": "I suggest a visa."},
    ]
    assert price_category(query, history) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Should I put 12345 in the field labelled Postal Code?", []),
        ("Enter 12345 in the form's postal code field.", []),
        ("Is 56101 a postal code or a KBLI code?", ["56101"]),
        ("Kwitansi nomor 12345 untuk pembayaran.", []),
        ("Bukti penerimaan nomor 12345 disimpan di mana?", []),
        ("Nomor faktur saya 12345. Arti KBLI 56303?", ["56303"]),
        ("KBLI 56101, nomor faktur saya 12345.", ["56101"]),
        ("KBLI 56101 and a form field labeled Postal Code.", ["56101"]),
        ("Il codice che abbiamo scelto copre anche il catering?", ["56303"]),
        ("Il codice che abbiamo scelto per la fattura?", []),
    ],
)
def test_number_scope(text, expected):
    assert fa._resolve_kbli_codes(text, [{"role": "user", "content": "KBLI 56303"}]) == expected


@pytest.mark.asyncio
async def test_budget_continuation_has_evidence_but_retrieves_only_the_current_text(monkeypatch):
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "_CONCURRENCY", asyncio.Semaphore(4))
    complete = AsyncMock(return_value="test")
    monkeypatch.setattr(fa, "complete_async", complete)
    vector = AsyncMock(return_value=json.dumps({"sources": [{"collection": "example"}]}))
    prices = AsyncMock(return_value="synthetic company package")
    monkeypatch.setattr(fa, "PricingTool", lambda: SimpleNamespace(execute=prices))
    question = "What should we budget to get that set up?"
    result = await fa.try_fast_answer(
        query=question,
        conversation_history=[{"role": "user", "content": "We are considering a PT PMA."}],
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    vector.assert_awaited_once_with(query=question)
    prices.assert_awaited_once_with(service_type="business_setup")
    assert "PRICING:\nsynthetic company package" in complete.await_args.args[0]
    assert result.tools_called == ["vector_search", "get_pricing"]
