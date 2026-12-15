"""Synthetic conversations. No network, broker, model or delivery."""

import json
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
from backend.services.integrations import wa_dialogue as d
from backend.services.integrations.wa_finalize import FinalizeOutcome, FinalizeResult
from backend.services.pricing.pricing_service import get_pricing_service
from backend.tests.unit.app.routers.test_wa_package_router import FakeOrchestrator
from backend.tests.unit.services import test_wa_codex_leg as leg
from backend.tests.unit.services.test_wa_scripted_recovery import CHANGE, DOCS, TIME, TOTAL

ANSWERED = TIME + leg._pair(CHANGE, "La procedura dipende dalla tua situazione.")
MENU = ANSWERED + leg._pair(TOTAL, d._FOCUS_PROMPTS["it"])


def pool(receipt=None):
    fake = leg._FakePool(leg.ScriptedConn([leg._thread()]))
    fake.fetchval = AsyncMock(return_value=receipt)
    return fake


@pytest.mark.parametrize("previous,kind", [(DOCS, "investor_documents"), (TIME, "investor_timing")])
async def test_receipt_comes_from_customer_resolution(monkeypatch, previous, kind):
    db = pool()
    leg._wire_stubs(monkeypatch, query=CHANGE, history=previous, media_type="text")
    assert (await leg._run(pool=db)).focus_kind == kind
    db.fetchval.assert_not_awaited()


@pytest.mark.parametrize("case", ["escalation", "reattached", "abstain", "unbound", "media"])
async def test_no_speculative_receipts(monkeypatch, case):
    options = {}
    if case == "escalation":
        options["finalize"] = FinalizeResult(FinalizeOutcome.SEND, "Example", human_reason="review")
    if case == "reattached":
        options["offer"] = leg.OfferResult(
            leg.OfferOutcome.REATTACHED, job_id=uuid.uuid4(), thread_epoch=3
        )
    if case == "abstain":
        options["build"] = {
            **leg._GOOD_BUILD,
            "package_wire": leg._GOOD_WIRE.replace("false", "true"),
        }
    leg._wire_stubs(
        monkeypatch,
        query=CHANGE,
        history=[] if case == "unbound" else TIME,
        media_type="image" if case == "media" else "text",
        **options,
    )
    assert (await leg._run(pool=pool())).focus_kind is None


@pytest.mark.parametrize(
    "receipt", ["investor_documents", "investor_timing", "investor_menu", None]
)
async def test_immediate_total_spends_no_model_call(monkeypatch, receipt):
    spies = leg._wire_stubs(monkeypatch, query=TOTAL, history=ANSWERED, media_type="text")
    result = await leg._run(pool=pool(receipt))
    ok = receipt in ("investor_documents", "investor_timing")
    assert result.text == (d._FOCUS_PROMPTS if ok else d._QUOTE_PROMPTS)["it"]
    assert result.focus_kind == ("investor_menu" if ok else None)
    assert (result.receipt.kind if result.receipt else None) == (receipt if ok else None)
    spies.rag_client.post.assert_not_awaited()
    spies.offer_job.assert_not_awaited()


@pytest.mark.parametrize(
    "total,lang,answer,pick,stage",
    [
        (TOTAL, "it", "dall’Indonesia", "onshore", "Onshore"),
        (TOTAL, "it", "dall'estero", "offshore", "Offshore"),
        (TOTAL, "it", "Rinnovo", "renewal", "Extend"),
        (TOTAL, "it", "KITAS lavoro", "work", None),
        ("What is the total?", "en", "renewal", "renewal", "Extend"),
        ("Berapa totalnya?", "id", "KITAS kerja", "work", None),
    ],
)
async def test_verified_choice_reaches_only_the_matching_official_rows(
    monkeypatch, total, lang, answer, pick, stage
):
    history = ANSWERED + leg._pair(total, d._FOCUS_PROMPTS[lang])
    question = d._STAGE_QUESTIONS[lang, pick]
    request = WaPackageBuildRequest(
        query=question,
        history=history[-2:],
        confirmed_choice=pick,
        thread_epoch=3,
        dlp=True,
        conversation_style="lead",
    )
    client = AsyncMock()
    bot = FakeOrchestrator()
    bot.core.retriever = AsyncMock()
    built = await build_wa_package(request, bot, True, client)
    client.chat_async.assert_not_called()
    assert not bot.core.curated_qa_calls and not bot.core.retriever.mock_calls
    wire = json.loads(built.package_wire)
    assert "confirmed_choice" not in wire
    assert wire["history"][-1]["content"] == question
    assert [chunk["collection"] for chunk in wire["chunks"]] == ["pricing"]
    assert not wire["evidence_inputs"]["abstain"] and wire["evidence_inputs"]["abstain_unsupported"]
    rows = wire["pricing_block"]["results"]["kitas_permits"]
    public = get_pricing_service().search_service(question)["results"]["kitas_permits"]
    product = "Investor KITAS" if stage else "Working KITAS"
    assert set(rows) == {k for k in public if k.startswith(product) and (not stage or stage in k)}
    assert len(rows) == (1 if stage else 3)
    assert all(v["price"] == public[k]["price"] for k, v in rows.items())
    spies = leg._wire_stubs(
        monkeypatch, query=answer, history=history, media_type="text", build=built.model_dump()
    )
    result = await leg._run(pool=pool("investor_menu"))
    assert result.reason == "completed" and result.focus_kind is None
    assert result.receipt.kind == "investor_menu" and result.receipt.inbound_id == 830
    sent = spies.rag_client.post.await_args.kwargs["json"]
    assert sent["query"] == question and sent["confirmed_choice"] == pick
    assert sent["history"] == history[-2:]


@pytest.mark.parametrize("a", ["PT PMA", "NPWP", "KITAS lavoro 1 anno", "KITAS investitore 2 anni"])
async def test_explicit_product_keeps_ordinary_pricing_and_the_send_check(monkeypatch, a):
    from backend.services.misc.pricing_intent import catalogue_query

    spies = leg._wire_stubs(monkeypatch, query=a, history=MENU, media_type="text")
    result = await leg._run(pool=pool("investor_menu"))
    payload = spies.rag_client.post.await_args.kwargs["json"]
    generic = leg._pair(TOTAL, d._QUOTE_PROMPTS["it"])
    assert payload["query"] == d.resolve_turn(a, generic)[1] and catalogue_query(payload["query"])
    assert "confirmed_choice" not in payload and result.receipt.kind == "investor_menu"
    missing = leg._wire_stubs(monkeypatch, query=a, history=MENU, media_type="text")
    assert (await leg._run(pool=pool())).text == d._QUOTE_PROMPTS["it"]
    missing.rag_client.post.assert_not_awaited()


@pytest.mark.parametrize(
    "a",
    ["KITAS", "KITAS per due anni", "rinnovo o estero?", "no al rinnovo", "KITAS lavoro e NPWP"],
)
async def test_other_requests_cannot_pick_a_stage(monkeypatch, a):
    spies = leg._wire_stubs(monkeypatch, query=a, history=MENU, media_type="text")
    db = pool("investor_menu")
    await leg._run(pool=db)
    db.fetchval.assert_not_awaited()
    payload = spies.rag_client.post.await_args.kwargs["json"]
    assert payload["query"] == a and "confirmed_choice" not in payload


@pytest.mark.parametrize("receipt", [None, "investor_documents", "investor_menu"])
async def test_absent_receipt_or_unscoped_wire_cannot_start_a_quote(monkeypatch, receipt):
    spies = leg._wire_stubs(monkeypatch, query="rinnovo", history=MENU, media_type="text")
    result = await leg._run(pool=pool(receipt))
    assert result.served_by == "scripted_clarification" and result.focus_kind is None
    assert spies.rag_client.post.await_count == int(receipt == "investor_menu")
    spies.offer_job.assert_not_awaited()


async def test_unverified_channel_or_conflicting_selection():
    req = WaPackageBuildRequest(
        query=d._STAGE_QUESTIONS["it", "work"],
        history=MENU,
        confirmed_choice="renewal",
        thread_epoch=3,
        dlp=True,
        conversation_style="lead",
    )
    with pytest.raises(HTTPException, match="403"):
        await build_wa_package(req, FakeOrchestrator(), False)
    result = await build_wa_package(req, FakeOrchestrator(), True)
    assert json.loads(result.package_wire)["pricing_block"] is None
