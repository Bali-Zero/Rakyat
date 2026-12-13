"""WhatsApp read-only routing tests. Only synthetic inputs and fake transports."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import wa_package_builder as package
from backend.services.rag.agentic import wa_sources
from backend.services.rag.agentic._support_signal import support_inputs_from_wire

pytestmark = pytest.mark.asyncio


def exchange(q, a):
    return [{"role": "user", "content": q}, {"role": "assistant", "content": a}]


async def build(q, search, history=None, curated="", style="lead"):
    retriever = AsyncMock()
    retriever.hybrid_search = search
    result = await package.build_context_package(
        query=q,
        history=history or [],
        thread_epoch=1,
        retriever=retriever,
        conversation_style=style,
        dlp=True,
        curated_qa_block=curated,
    )
    sealed, ctx = support_inputs_from_wire(result.wire_text())
    assert sealed == q
    assert result.evidence_inputs["dlp"] and result.evidence_inputs["support_verdict"] is None
    return result, ctx


@pytest.mark.parametrize(
    "q",
    [
        "E quelli che deve procurarsi chi mi assume?",
        "Can that all be handled online?",
        "Bisa dibantu dari luar negeri?",
    ],
)
async def test_one_parallel_read_reuses_the_original_query_and_respects_priority(q):
    h = exchange("How do I get a KITAS?", "The KITAS depends on your situation.")
    seen = []
    primary = asyncio.Event()
    extra = asyncio.Event()

    async def search(**kwargs):
        assert kwargs["query"] == q and not kwargs["fallback_to_plain"]
        name = kwargs["collection_override"]
        seen.append(name)
        if name == "visa_oracle":
            extra.set()
            await primary.wait()
            return {"results": [{"text": "KITAS additional source", "score": 0.93}]}
        primary.set()
        await extra.wait()
        return {"results": [{"text": "KITAS initial source", "score": 0.55}]}

    result, ctx = await asyncio.wait_for(build(q, search, h), 3)
    assert seen.count("visa_oracle") == 1
    assert result.chunks[0]["text"] == "KITAS initial source"
    assert "KITAS additional source" in ctx


@pytest.mark.parametrize("mode", ["slow", "empty", "unrelated", "full", "duplicate"])
async def test_secondary_evidence_cannot_replace_the_primary(mode):
    async def search(**kwargs):
        if kwargs["collection_override"] == "visa_oracle":
            if mode == "slow":
                await asyncio.sleep(10)
            text = "KITAS similar" if mode == "duplicate" else "KITAS extra"
            return {"results": [{"text": text, "score": 1.0}]}
        if mode == "empty":
            return {"results": []}
        return {
            "results": [
                {
                    "text": "driving licence" if mode == "unrelated" else "KITAS similar",
                    "score": 0.5,
                }
            ]
            * (8 if mode == "full" else 1)
        }

    q = "Can I do this online?"
    history = exchange("KITAS", "KITAS details")
    old, _ = await build(q, search, history, style=None)
    current, ctx = await asyncio.wait_for(build(q, search, history), 2)
    assert old.chunks == current.chunks and old.evidence_inputs == current.evidence_inputs
    assert "KITAS extra" not in ctx


@pytest.mark.parametrize(
    "q",
    [
        "What are the fees?",
        "How much is a C1 tourist visa extension?",
        "Quanto costa BPJS?",
        "What about B211A?",
        "Lasciamo stare, come rinnovo la patente?",
    ],
)
async def test_old_subject_never_rewrites_a_tool_call_or_a_quote(monkeypatch, q):
    pricing = AsyncMock()
    from unittest.mock import MagicMock

    pricing.search_service = MagicMock(return_value={})
    monkeypatch.setattr(package, "get_pricing_service", lambda: pricing)
    exact = AsyncMock()
    monkeypatch.setattr(wa_sources, "exact_evidence", exact)
    search = AsyncMock(return_value={"results": []})
    for h in [
        exchange("KBLI 56101", "KBLI 56101"),
        exchange("PT PMA", "PT PMA") + exchange("What is PT Lokal?", "PT PMA is different."),
        exchange("PT PMA", "PT PMA") + exchange("What is B211A?", "Passport required."),
    ]:
        await build(q, search, h)
    exact.assert_not_awaited()
    assert end_to_end_queries(search) == {q}
    assert all(c.args[0] == q for c in pricing.search_service.call_args_list)


def end_to_end_queries(search):
    return {call.kwargs["query"] for call in search.await_args_list}


@pytest.mark.parametrize(
    "question",
    ["KBLI 56101", "How do I open a PT PMA for KBLI 56101?", "Do I need a KITAS for KBLI: 56101?"],
)
async def test_canonical_code_does_not_drop_other_collections_or_cross_references(
    monkeypatch, question
):
    record = json.dumps({"code": "56101", "title": "Fixture", "found": True})
    exact = AsyncMock(return_value=record)
    monkeypatch.setattr(wa_sources, "exact_evidence", exact)

    async def search(**kw):
        if kw["collection_override"] == "kbli_2025_final":
            return {"results": [{"text": "# KBLI 56102: wrong", "score": 0.99}]}
        return {
            "results": [
                {
                    "text": "General rule for Kode 56101; see also 56210 and postal area 12345.",
                    "score": 0.73,
                }
            ]
        }

    out, ctx = await build(
        question, search, curated="Licence authority, KBLI: 56101, related code 56210."
    )
    exact.assert_awaited_once_with("56101")
    assert out.chunks[0]["collection"] == "kbli_lookup"
    assert "wrong" not in ctx and "General rule" in ctx and "Licence authority" in ctx


@pytest.mark.parametrize(
    "title",
    [
        "# KBLI 56101: restaurant. Excludes 56210.",
        "Kode 56101 - restaurant",
        "KBLI: 56101, postal area 12345",
    ],
)
async def test_exact_indexed_record_can_back_up_an_unavailable_catalogue(monkeypatch, title):
    monkeypatch.setattr(wa_sources, "exact_evidence", AsyncMock(return_value=None))
    search = AsyncMock(
        return_value={
            "results": [
                {"text": title, "score": 0.72},
                {"text": "KBLI 56102: related to 56101", "score": 0.98},
            ]
        }
    )
    out, ctx = await build("What is KBLI 56101?", search)
    assert out.chunks[0]["text"] == title and "56102" not in ctx


@pytest.mark.parametrize("outcome", ["", None])
async def test_unknown_or_wrong_record_cannot_be_rescued_by_prices_or_company_context(
    monkeypatch, outcome
):
    monkeypatch.setattr(wa_sources, "exact_evidence", AsyncMock(return_value=outcome))
    hit = {"text": "# KBLI 56102: see also 56101", "score": 1.0, "metadata": {"kode_kbli": "56101"}}
    result, _ = await build(
        "What is the cost of a PT PMA for KBLI 56101?",
        AsyncMock(return_value={"results": [hit]}),
        curated="Company paperwork",
    )
    assert result.chunks == [] and not result.pricing_block and result.evidence_inputs["abstain"]


async def test_exact_tool_disambiguates_current_request_and_neighbour(monkeypatch):
    assert wa_sources.requested_code("postal code 56101") is None
    assert wa_sources.requested_code("KBLI 56101 vs 56102") is None
    tool = AsyncMock()
    monkeypatch.setattr(wa_sources, "_catalogue", lambda: tool)
    tool.execute.return_value = json.dumps({"code": "56101", "found": True, "title": "Fixture"})
    assert "Fixture" in await wa_sources.exact_evidence("56101")
    tool.execute.return_value = json.dumps(
        {"code": "56101", "found": False, "reason": "CODE_NOT_IN_KBLI_2025_CANONICAL"}
    )
    assert await wa_sources.exact_evidence("56101") == ""
    tool.execute.side_effect = TimeoutError()
    assert await wa_sources.exact_evidence("56101") is None
