"""Check actual fast-route calls and what makes it into the prompt."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest

from backend.services.rag.agentic import fast_answer


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    monkeypatch.setattr(fast_answer.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fast_answer, "_backoff_until", 0.0)
    monkeypatch.setattr(fast_answer, "_CONCURRENCY", asyncio.Semaphore(4))


def history(*messages):
    return [{"role": "user", "content": text} for text in messages]


def setup(monkeypatch):
    pricing = AsyncMock(return_value="catalogue quote")
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: SimpleNamespace(execute=pricing))
    complete = AsyncMock(return_value="Synthetic answer")
    monkeypatch.setattr(fast_answer, "complete_async", complete)
    vector = SimpleNamespace(
        execute=AsyncMock(return_value=json.dumps({"sources": [{"collection": "test"}]}))
    )
    return pricing, complete, vector


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,prior,expected",
    [
        ("Quanto viene aprire una PT PMA?", [], "business_setup"),
        ("How much does a KITAS visa cost?", [], "kitas"),
        ("Berapa biaya pendirian PT PMA?", [], "business_setup"),
        ("Quanto costa un visto?", history("Investor KITAS"), "visa"),
        ("Quanto mi costa un KITAS?", [], "kitas"),
        ("Quanto mi viene a costare la PT PMA?", [], "business_setup"),
        ("Quanto costerebbe il KITAS?", [], "kitas"),
        ("Quanto costano i visti?", [], "visa"),
        ("What are your prices for a KITAS?", [], "kitas"),
        ("What do you charge for a KITAS?", [], "kitas"),
        ("What are the service rates for a KITAS?", [], "kitas"),
        ("Bisa cicil PT PMA?", [], "business_setup"),
        (
            "Per questa attività quanto viene aprire una società?",
            history("PT PMA"),
            "business_setup",
        ),
        ("E quanto viene con Bali Zero, in tutto?", history("Un KITAS di due anni"), "kitas"),
        ("E quanto costa con Bali Zero, in tutto?", history("Un KITAS di due anni"), "kitas"),
        ("How much does it cost?", history("I need a KITAS"), "kitas"),
        ("Berapa biayanya?", history("Saya perlu PT PMA"), "business_setup"),
        ("Prezzo della PT PMA?", history("Vorrei un KITAS"), "business_setup"),
        ("Quanto costa?", history("Vorrei un KITAS", "Nuovo tema: patente"), "all"),
        ("Quanto costa?", history("KITAS o PT PMA?"), "all"),
        ("Quanto costa?", [{"role": "assistant", "content": "KITAS"}], "all"),
        ("What is the cost of a laptop?", history("Get a KITAS"), "all"),
        ("Quali misure proteggono la costa di Kuta?", [], None),
        ("Which classification fits a coffee shop?", [], None),
        ("Costa Rica company formation", [], None),
        ("How do I pay taxes?", [], None),
        ("Who is in charge of issuing a KITAS?", [], None),
        ("What is the approval rate of a KITAS?", [], None),
        ("Pada kemiringan berapa kegiatan usaha dikendalikan?", [], None),
        ("Berapa lama pengurusan KITAS?", [], None),
        ("What is the government PNBP fee?", [], None),
        ("What is the government fee for a KITAS?", [], None),
        ("How much is the government fee for a KITAS?", [], None),
        ("Berapa PNBP KITAS?", [], None),
        ("Quanto costa il PNBP per un KITAS?", [], None),
        ("What is the tax rate?", [], None),
        ("How much is the KITAS including government fees?", [], "kitas"),
        ("Does your KITAS price include the PNBP?", [], "kitas"),
        ("Is the government fee included in your KITAS price?", [], "kitas"),
        ("Total cost of KITAS including levy", [], "kitas"),
        ("Harga KITAS sudah termasuk PNBP?", [], "kitas"),
        ("Berapa biaya KITAS termasuk retribusi?", [], "kitas"),
        ("Il prezzo del KITAS include il PNBP?", [], "kitas"),
        ("KITAS price with PNBP", [], "kitas"),
        ("Your price for KITAS, is PNBP extra?", [], "kitas"),
        ("What's the price of a KITAS and the DKPTKA levy?", [], "kitas"),
        ("What's the PNBP for KITAS and your fee?", [], "kitas"),
        ("Quanto costa?", history("Non voglio il KITAS"), "all"),
        ("What does it cost?", history("KITAS for a non-resident"), "kitas"),
        ("Price?", history("I want a KITAS"), "kitas"),
        ("And the price?", history("I want a KITAS"), "kitas"),
        ("How much is this?", history("I want a KITAS"), "kitas"),
        ("What about the price?", history("I want a KITAS"), "kitas"),
        ("And the cost for that?", history("I want a KITAS"), "kitas"),
        ("How much would that be?", history("I want a KITAS"), "kitas"),
        ("Harganya?", history("Saya perlu PT PMA"), "business_setup"),
        ("Quanto costa?", history("KITAS " + "x" * 600), "all"),
    ],
)
async def test_quote_scope(monkeypatch, query, prior, expected):
    pricing, complete, vector = setup(monkeypatch)
    result = await fast_answer.try_fast_answer(
        query=query, conversation_history=prior, vector_tool=vector, start_time=time.time()
    )
    vector.execute.assert_awaited_once_with(query=query)
    assert pricing.await_args_list == ([call(service_type=expected)] if expected else [])
    prompt = complete.await_args.args[0]
    assert ("PRICING:\ncatalogue quote" in prompt) == bool(expected)
    assert result.tools_called == ["vector_search"] + (["get_pricing"] if expected else [])


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", ["timeout", "dict", "empty", "unavailable"])
async def test_price_errors_are_not_successful_calls(monkeypatch, fail):
    pricing, complete, vector = setup(monkeypatch)
    if fail == "timeout":
        pricing.side_effect = TimeoutError()
    elif fail == "dict":
        pricing.return_value = "{'error': True, 'message': 'Pricing lookup failed'}"
    elif fail == "empty":
        pricing.return_value = "  "
    else:
        pricing.return_value = '{"error": "Official prices not loaded"}'
    result = await fast_answer.try_fast_answer(
        query="KITAS price", conversation_history=None, vector_tool=vector, start_time=time.time()
    )
    pricing.assert_awaited_once_with(service_type="kitas")
    assert "PRICING:\n" not in complete.await_args.args[0]
    assert result.tools_called == ["vector_search"]
