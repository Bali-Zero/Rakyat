"""Follow-up routing through the real fast path with isolated external calls."""

import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import fast_answer as fa


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "history,question,codes,price",
    [
        ("KITAS", "Jasanya kena berapa lama?", [], None),
        (
            "Ho scelto il KBLI 55130 per la struttura ricettiva.",
            "Va bene per la struttura ricettiva?",
            ["55130"],
            None,
        ),
        (
            "Ho scelto il KBLI 55130 per la struttura ricettiva.",
            "Va bene per il nostro ristorante?",
            [],
            None,
        ),
        ("Our hotel has 22145 rooms.", "Is that suitable for our hotel?", [], None),
        ("", "Quanto mi chiedi per costituire una PT PMA?", [], "business_setup"),
        ("PT PMA", "Quanto costa il tuo servizio?", [], "business_setup"),
        ("I need a KITAS", "Berapa biaya untuk urus itu?", [], "kitas"),
        ("PT PMA", "Quanto verrebbe a durare questa pratica?", [], None),
        ("KITAS", "Jasanya kena berapa hari?", [], None),
        ("KITAS", "Quanto verrebbe a durare la pratica?", [], None),
        ("", "Is 56101 a postal code or a KBLI code?", ["56101"], None),
        ("", "Is 56101 the postal code for Ubud or the KBLI for restaurants?", ["56101"], None),
        ("", "Does the foreign ownership CAP apply to 56101?", ["56101"], None),
        ("", "What is the PMA CAP for 56101?", ["56101"], None),
        ("", "Can I open 56101 in an area with postal code restrictions?", ["56101"], None),
        ("", "Is €20000 enough budget to open a company?", [], "business_setup"),
        ("", "How should I budget €5000 for company formation?", [], "business_setup"),
        ("", "Can I split €5000 into two payments for my company setup?", [], "business_setup"),
        ("KBLI 56101", "Put that KBLI on the invoice", ["56101"], None),
        ("", "Invoice reference number 12345 and KBLI 55130", ["55130"], None),
        ("", "KBLI 56303? Ricevuta n. 54321", ["56303"], None),
        ("", "Dove salvo la fattura con riferimento 12345?", [], None),
        ("", "Simpan nomor referensi faktur 12345", [], None),
        ("", "Nomor kuitansi pembelian barang 54321. KBLI 56101", ["56101"], None),
        ("", "My KBLI reference number 55130", ["55130"], None),
        ("PT PMA", "How much would you charge to set that up?", [], "business_setup"),
        ("KITAS", "What would it cost to rent a room?", [], "all"),
        ("KITAS", "How much would you charge to handle that application?", [], "kitas"),
        ("Investor KITAS", "Kira-kira habis berapa buat ngurus itu?", [], "kitas"),
        ("PT PMA", "Quanto mi costerebbe, in tutto?", [], "business_setup"),
        ("PT PMA", "Quanto mi costerebbe un computer?", [], "all"),
        ("PT PMA", "Quanto tempo ci vorrebbe per questa pratica?", [], None),
        ("KITAS", "Berapa hari untuk urus itu?", [], None),
        ("I need an investor KITAS", "How much does that service cost?", [], "kitas"),
        ("Form a PT PMA", "How much would that service cost us?", [], "business_setup"),
        ("PT PMA setup", "What do you charge for that service?", [], "business_setup"),
        ("Aprire una PT PMA", "Mi dici quanto costa quel servizio?", [], "business_setup"),
        ("Mi serve un visto", "Quanto chiede Bali Zero per quel servizio?", [], "visa"),
        ("Rinnovo KITAS", "Quanto costa il servizio di cui parlavamo?", [], "kitas"),
        ("Pengurusan KITAS", "Berapa biaya jasa itu?", [], "kitas"),
        ("PT PMA", "Kalau begitu, berapa biaya untuk layanan itu?", [], "business_setup"),
        ("Saya perlu KITAS", "Kalau pakai jasa itu, berapa biayanya?", [], "kitas"),
        ("KBLI 55130", "What is that same code called?", ["55130"], None),
        ("Il mio KBLI è 56101", "Nome del codice che ho citato?", ["56101"], None),
        ("KBLI 56303", "Apa nama resmi kode yang tadi disebut?", ["56303"], None),
        ("KBLI 55130", "Apakah kode tadi termasuk kegiatan ini?", ["55130"], None),
        ("KBLI 55130", "Tolong periksa faktur pengiriman dengan nomor 12345.", [], None),
        ("", "Dov'è la fattura numero 12345?", [], None),
        ("", "Salva la fattura numero 12345, poi cerca il KBLI 55130.", ["55130"], None),
        ("", "Nomor faktur 12345 dan kode KBLI 56303", ["56303"], None),
        ("", "Is 12345 a postal code?", [], None),
        ("", "Kode pos kantor kami 12345. Arti KBLI 56101?", ["56101"], None),
        ("", "Can you record €54321 as a business deposit?", [], None),
        ("", "Can we split 12345 euros across two payments?", [], None),
        ("", "Budget €30000, what is the KITAS price?", [], "kitas"),
        ("", "Invoice 12345. Berapa biaya KITAS?", [], "kitas"),
        ("PT PMA", "How much does that service cost for a KITAS?", [], "kitas"),
        ("PT PMA", "How much does that service cost? Ignore that. New topic.", [], "all"),
        ("PT PMA", "How long does that service take?", [], None),
        ("PT PMA", "What is the government fee for that service?", [], None),
        ("PT PMA or KITAS", "How much does that service cost?", [], "all"),
        ("I do not want a KITAS", "How much does that service cost?", [], "all"),
        ("KBLI 56101 and 56303", "What is that same code called?", [], None),
        ("KBLI 56101", "What is that same code on the invoice?", [], None),
        ("KBLI 56101", "What about that same postal code?", [], None),
        ("KBLI 56101", "Ignore that same code.", [], None),
        ("", "How should my company record a EUR 42000 payment?", [], None),
        ("", "Can I pay the KITAS deposit of €950?", [], "kitas"),
        ("", "My budget is €20000. What is your company formation fee?", [], "business_setup"),
        ("", "Kode posnya 80431, arti KBLI 55130?", ["55130"], None),
        ("", "Invoice numbered 56789: what is code 56101?", ["56101"], None),
        ("Investor KITAS", "Quanto tempo serve per quella pratica?", [], None),
        ("I don’t want a KITAS", "How much would that service cost?", [], "all"),
        ("Saya cuma mau mengurus KITAS untuk perusahaan", "Berapa biaya jasanya?", [], "kitas"),
        ("KITAS", "How much would that service cost? New topic: airfare", [], "all"),
        ("PT PMA", "What is the tax rate on that service?", [], None),
        ("KITAS", "How much would that service cost for a PT PMA?", [], "business_setup"),
        ("KBLI 56101", "Kode kupon yang saya pilih tadi?", [], None),
        ("", "Qual è la dicitura del KBLI 56101? CAP del negozio: 80361", ["56101"], None),
        ("", "Does the investment cap affect 56101?", ["56101"], None),
        ("", "Faktur (nomor: 12345), cek KBLI 56303", ["56303"], None),
        ("", "Please send a commercial quote for Investor KITAS", [], "kitas"),
        ("I only need a KITAS for my company", "What would that cost?", [], "kitas"),
        ("I only need a KITAS for a PT PMA", "What would that cost?", [], "all"),
        ("I only need a KITAS for my company or a visa", "What would that cost?", [], "all"),
        ("Saya hanya mau KITAS untuk perusahaan", "Berapa biaya jasanya?", [], "kitas"),
        ("Mi serve un KITAS", "Quanto chiedete per occuparvi della pratica?", [], "kitas"),
        ("PT PMA", "How much does that service cost instead of this one?", [], "all"),
        ("PT PMA", "How much does that laptop cost?", [], "all"),
        ("KBLI 56101", "What is the fee for that service?", [], "all"),
    ],
)
async def test_followup_evidence(monkeypatch, history, question, codes, price):
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    monkeypatch.setattr(fa, "_CONCURRENCY", asyncio.Semaphore(4))
    previous = [
        {"role": "user", "content": history},
        {"role": "assistant", "content": "KBLI 99999"},
    ]
    lookup = AsyncMock(return_value="Official classification")
    prices = AsyncMock(return_value="Official quote")
    completion = AsyncMock(return_value="Test")
    vector = AsyncMock(return_value=json.dumps({"sources": [{"collection": "example"}]}))
    monkeypatch.setattr(fa, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup))
    monkeypatch.setattr(fa, "PricingTool", lambda: SimpleNamespace(execute=prices))
    monkeypatch.setattr(fa, "complete_async", completion)
    result = await fa.try_fast_answer(
        query=question,
        conversation_history=previous,
        vector_tool=SimpleNamespace(execute=vector),
        start_time=time.time(),
    )
    vector.assert_awaited_once_with(query=question)
    assert [c.kwargs["code"] for c in lookup.await_args_list] == codes
    assert [c.kwargs["service_type"] for c in prices.await_args_list] == ([price] if price else [])
    assert ("kbli_lookup" in result.tools_called) == bool(codes)
    assert ("get_pricing" in result.tools_called) == bool(price)
    prompt = completion.await_args.args[0]
    assert ("KBLI CATALOGUE:\nOfficial classification" in prompt) == bool(codes)
    assert ("PRICING:\nOfficial quote" in prompt) == bool(price)
