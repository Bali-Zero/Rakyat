"""Use synthetic messages to check what WhatsApp actually looks up."""

from unittest.mock import AsyncMock, Mock

import pytest

from backend.services.rag.agentic.query_plan import QueryDomain
from backend.services.rag.agentic.query_planner import QueryPlanner
from backend.services.rag.agentic.wa_package_builder import build_context_package


@pytest.mark.parametrize(
    ("message", "domain"),
    [
        ("Posso fare una domanda?", QueryDomain.GENERAL),
        ("Is that possible?", QueryDomain.GENERAL),
        ("Where can I get coffee?", QueryDomain.GENERAL),
        ("Where do I take a taxi?", QueryDomain.GENERAL),
        ("Can we have a private appointment?", QueryDomain.GENERAL),
        ("I am travelling from Thailand", QueryDomain.GENERAL),
        ("Do you cover the entire island?", QueryDomain.GENERAL),
        ("Ho visto il messaggio", QueryDomain.GENERAL),
        ("Quando arriva il documento?", QueryDomain.GENERAL),
        ("Come posso ottenere un rimborso?", QueryDomain.GENERAL),
        ("Cosa devo fare per l'OSS?", QueryDomain.COMPANY),
        ("Bagaimana cara daftar OSS-RBA?", QueryDomain.COMPANY),
        ("What are your fees?", QueryDomain.PRICING),
        ("Is there a fee?", QueryDomain.PRICING),
        ("Who pays taxes?", QueryDomain.TAX),
        ("Is VAT included?", QueryDomain.TAX),
        ("Is this taxable?", QueryDomain.TAX),
        ("Apa itu IMB?", QueryDomain.PROPERTY),
        ("Come si calcola l’IVA?", QueryDomain.TAX),
        ("Can a foreigner lease land?", QueryDomain.PROPERTY),
        ("Who holds the landowner's consent?", QueryDomain.PROPERTY),
        ("Si può aprire una societa a Bali?", QueryDomain.COMPANY),
        ("Saya mau buka usaha di Bali", QueryDomain.COMPANY),
        ("Saya ingin mendirikan perusahaan di Bali", QueryDomain.COMPANY),
        ("Cara membuka usaha di Bali?", QueryDomain.COMPANY),
        ("Quanto costa il KITAS?", QueryDomain.VISA),
        ("Can I get a taxi to my visa appointment?", QueryDomain.VISA),
        ("Ciao, posso rinnovare il visto?", QueryDomain.VISA),
        ("Quali visti sono disponibili?", QueryDomain.VISA),
        ("Visto turistico per Bali", QueryDomain.VISA),
        ("Visto per l’Indonesia", QueryDomain.VISA),
        ("Quanti giorni dura il visto?", QueryDomain.VISA),
        ("Come posso richiedere un visto per Bali?", QueryDomain.VISA),
    ],
)
def test_domain_uses_the_intended_word(message, domain):
    assert QueryPlanner().plan(message).domain is domain


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "domain", "expected"),
    [
        ("Posso rinnovare il visto turistico?", "visa", {"visa_oracle", "legal_unified_hybrid"}),
        ("Halo, saya mau buka usaha", "company", {"kbli_2025_final", "legal_unified_hybrid"}),
        ("How do I open a coffee company?", "company", {"kbli_2025_final", "legal_unified_hybrid"}),
        ("Come si calcola l'IVA?", "tax", {"nuzantara_general_hybrid", "legal_unified_hybrid"}),
    ],
)
async def test_whatsapp_retrieves_the_correct_sources(query, domain, expected):
    search = AsyncMock(return_value={"results": []})
    package = await build_context_package(
        query=query, history=[], thread_epoch=1, retriever=Mock(hybrid_search=search), dlp=True
    )
    assert package.evidence_inputs["domain"] == domain
    assert {call.kwargs["collection_override"] for call in search.await_args_list} == expected
    assert all(call.kwargs["query"] == query for call in search.await_args_list)
    assert package.pricing_block is None
    assert package.evidence_inputs["abstain"] is True
