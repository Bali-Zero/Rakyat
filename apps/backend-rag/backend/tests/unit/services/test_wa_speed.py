"""Concurrency, gating and response quality on synthetic WhatsApp turns."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_codex_daemon as daemon
from backend.services.integrations.wa_completion_envelope import decode_completion
from backend.tests.unit.services.test_wa_codex_daemon import (
    _PACKAGE_WIRE,
    _RESULT_TEXT,
    _Broker,
    _claim_payload,
    _complete_bodies,
    _config,
    _daemon,
    _StubCodex,
)

pytestmark = pytest.mark.asyncio


def ready(**overrides):
    data = json.loads(_PACKAGE_WIRE)
    data["evidence_inputs"].update(dlp=True, abstain=False, support_judge="deferred:broker")
    data["evidence_inputs"].update(overrides)
    return json.dumps(data)


async def execute(client, wire, **config):
    broker = _Broker(claim_results=[_claim_payload(package=wire)])
    worker = _daemon(broker, client, _config(**config))
    worker._version_ok = True
    claim = await worker._claim()
    try:
        await worker._execute_and_complete(claim)
        [body] = _complete_bodies(broker)
        decision = decode_completion(
            body.get("result_text"), key=worker._config.broker_key, package_hash=claim.package_hash
        )
        return body, decision
    finally:
        await worker._http.aclose()


class Race(_StubCodex):
    def __init__(self, verdict, *, block_draft=False, fail=False):
        super().__init__(
            judge_text=verdict.copy() if isinstance(verdict, list) else verdict,
            judge_raises=RuntimeError() if verdict == "unavailable" else None,
        )
        self.draft = asyncio.Event()
        self.release = asyncio.Event()
        self.finished = asyncio.Event()
        self.block_draft = block_draft
        self.fail = fail
        self.judges = 0
        self.drafts = 0

    async def generate(self, prompt, **kw):
        if prompt.startswith("{"):
            self.drafts += 1
            self.draft.set()
            try:
                if self.block_draft:
                    await asyncio.Event().wait()
                if self.fail:
                    raise daemon.CodexExecTimeoutError("fixture")
            finally:
                self.finished.set()
        else:
            self.judges += 1
            await self.release.wait()
        return await super().generate(prompt, **kw)


@pytest.mark.parametrize(
    "verdict",
    [
        "SUPPORTED",
        "NOT_SUPPORTED",
        "UNKNOWN",
        "ambiguous",
        "unavailable",
        ["SUPPORTED", "UNKNOWN", "NOT_SUPPORTED"],
    ],
)
@pytest.mark.parametrize("block", [False, True])
async def test_draft_cannot_release_early_or_survive_rejection(verdict, block):
    accepted = verdict == "SUPPORTED"
    client = Race(verdict, block_draft=block and not accepted)
    work = asyncio.create_task(execute(client, ready()))
    try:
        await asyncio.wait_for(client.draft.wait(), 0.6)
        assert not work.done()
    finally:
        client.release.set()
        body, decision = await asyncio.wait_for(work, 1)
    assert client.judges == 3 and client.drafts == 1 and client.finished.is_set()
    if accepted:
        assert decision.answer == _RESULT_TEXT
    else:
        assert _RESULT_TEXT not in json.dumps(body)
        if verdict == "unavailable":
            assert body["error_class"] == "support_judge_unavailable"
        else:
            assert decision.answer is None and decision.verdict.value != "SUPPORTED"


async def test_cancellation_reaps_all_tasks():
    client = Race("SUPPORTED", block_draft=True)
    work = asyncio.create_task(execute(client, ready()))
    try:
        await asyncio.wait_for(client.draft.wait(), 0.6)
    finally:
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
    assert client.finished.is_set()


async def test_draft_failure_maps_to_timeout_only_after_supported_vote():
    for vote in ("SUPPORTED", "NOT_SUPPORTED"):
        client = Race(vote, fail=True)
        client.release.set()
        body, decision = await execute(client, ready())
        if vote == "SUPPORTED":
            assert body["error_class"] == "exec_timeout" and not body.get("result_text")
        else:
            assert decision.verdict.value == vote and decision.answer is None


@pytest.mark.parametrize(
    "meta", [{"abstain": True}, {"dlp": False}, {"support_judge": "other"}, None]
)
async def test_ineligible_and_disabled_packages_stay_serial(meta):
    client = _StubCodex(judge_text="NOT_SUPPORTED")
    await execute(client, ready(**(meta or {})), parallel_draft=meta is not None)
    assert len(client.calls) == 3 and all(not c["prompt"].startswith("{") for c in client.calls)


async def test_primary_search_and_specialist_plan_overlap_vetted_prefetch():
    from backend.tests.unit.services.test_wa_model_tools import (
        FakeOrchestrator,
        build,
        model,
        pair,
        request,
    )

    q = "E per l'azienda che mi vuole assumere, quali carte ci vogliono?"
    req = request(q, pair("Quali documenti servono per il KITAS?", "Iniziamo dai tuoi."))
    orch = FakeOrchestrator()
    searching = asyncio.Event()
    planning = asyncio.Event()
    client = model()
    result = client.chat_async.return_value

    async def choose(**kwargs):
        planning.set()
        return result

    async def curated(query, details):
        if query == q:
            await searching.wait()
            await planning.wait()
            return "Original vetted source"
        return "Supplemental vetted source"

    async def search(**kw):
        if kw["query"] == q:
            searching.set()
        return {"results": [{"text": kw["collection_override"], "score": 0.7}]}

    client.chat_async.side_effect = choose
    orch.core.curated_qa_grounding_block = curated
    orch.core.retriever.hybrid_search = search
    data, ctx = await asyncio.wait_for(build(req, orch, client), 1)
    assert data["chunks"][0]["text"] == "Original vetted source"
    assert "visa_oracle" in ctx and "Supplemental vetted source" in ctx
    assert data["history"][-1]["content"] == q


async def test_declined_plan_keeps_primary_wire_and_coaching_is_additive(monkeypatch):
    from backend.prompts.channel_overlays import whatsapp_agent_instructions
    from backend.services.rag.agentic.wa_package_builder import build_context_package
    from backend.tests.unit.services.test_wa_model_tools import (
        FakeOrchestrator,
        build,
        model,
        pair,
        request,
    )

    q = "E la mia azienda?"
    req = request(q, pair("KITAS", "Che cosa ti serve?"))
    orch = FakeOrchestrator()
    orch.core.curated_qa_grounding_block = AsyncMock(return_value="Original evidence")
    actual, _ = await build(req, orch, model({}))
    assert "future delivery" in actual["persona_digest"]
    monkeypatch.setenv("WA_ACTION_GUIDANCE", "false")
    baseline, _ = await build(req, orch, model({}))
    expected = await build_context_package(
        query=q,
        history=[m.model_dump() for m in req.history],
        thread_epoch=req.thread_epoch,
        dlp=True,
        conversation_style="client",
        retriever=orch.core.retriever,
        curated_qa_block="Original evidence",
    )
    assert baseline == json.loads(expected.wire_text())
    assert baseline["persona_digest"].endswith(whatsapp_agent_instructions("client"))
    assert actual.pop("persona_digest").startswith(baseline.pop("persona_digest"))
    assert actual == baseline


@pytest.mark.parametrize(
    ("q", "reply", "prefix"),
    [
        ("e in tutto quanto mi verrebbe a costare?", "KITAS di lavoro per un anno", "Quanto costa"),
        ("How much would that cost in total?", "PT PMA", "How much"),
        ("Jadi totalnya berapa?", "KITAS kerja", "Berapa"),
    ],
)
async def test_indirect_totals_require_an_explicit_product_before_quoting(q, reply, prefix):
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.misc.pricing_intent import catalogue_query
    from backend.tests.unit.services.test_wa_model_tools import pair

    previous = pair("NPWP", "NPWP")
    clarification, _ = resolve_turn(q, previous)
    assert clarification and "NPWP" not in clarification and "?" in clarification
    history = previous + pair(q, clarification)
    message, target = resolve_turn(reply, history)
    assert not message and target.startswith(prefix) and reply in target
    assert catalogue_query(target) and "NPWP" not in target
    for other in (
        "Quanti giorni servono?",
        "PT PMA o KITAS?",
        "KITAS non mi interessa",
        "Quanto costa il KITAS?",
        "sì",
        "KITAS per 100000000",
        "Mi servono i documenti del KITAS",
    ):
        assert resolve_turn(other, history) == resolve_turn(other, [])
    assert resolve_turn("Quanto costa una PT PMA?", previous) == (None, "Quanto costa una PT PMA?")


async def test_approved_but_timed_out_draft_finishes_cleanup_before_completion():
    client = Race("SUPPORTED", block_draft=True)
    client.release.set()
    broker = _Broker(
        claim_results=[
            _claim_payload(
                package=ready(),
                server_now="2020-01-01T00:00:00+00:00",
                deadline_at="2020-01-01T00:00:00.100000+00:00",
            )
        ]
    )
    worker = _daemon(broker, client, _config(net_margin_s=0.0))
    worker._version_ok = True
    try:
        claim = await worker._claim()
        before = asyncio.all_tasks()
        await asyncio.wait_for(worker._execute_and_complete(claim), 1)
        assert not (asyncio.all_tasks() - before)
        [body] = _complete_bodies(broker)
        assert (
            body["error_class"] == "exec_timeout"
            and client.finished.is_set()
            and not body.get("result_text")
        )
    finally:
        await worker._http.aclose()


@pytest.mark.parametrize(
    "reply",
    [
        "work KITAS",
        "work KITAS for 1 year",
        "investor KITAP for two years",
        "PT PMA per un anno",
        "NPWP for one year",
        "KITAS lavoro per 12 mesi",
        "working KITAS",
    ],
)
async def test_a_confirmed_quote_uses_only_the_fresh_product(reply):
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.misc.pricing_intent import catalogue_query
    from backend.tests.unit.services.test_wa_model_tools import pair

    q = "What's the total cost?"
    clarify, _ = resolve_turn(q, [])
    assert clarify
    _, target = resolve_turn("Hi, " + reply + "!", pair(q, clarify))
    assert target == f"How much is {reply}?"
    assert catalogue_query(target)
    assert resolve_turn(reply, pair(q, "Unrelated answer"))[1] == reply
