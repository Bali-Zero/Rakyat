"""Public WhatsApp agent. All senders and sources are synthetic."""

import asyncio
import hashlib
import json
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
from backend.services.integrations import wa_agent, wa_codex_leg
from backend.services.integrations.wa_dialogue import resolve_turn
from backend.tests.unit.app.routers.test_wa_package_router import FakeOrchestrator
from backend.tests.unit.services.test_wa_codex_leg import _run, _wire_stubs

_LOCAL = "812" + "0" * 8
_NUMBER = "62" + _LOCAL
_FOREIGN = "441" + _LOCAL


def pair(q, a):
    return [{"role": "user", "content": q}, {"role": "assistant", "content": a}]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.delenv("WA_OWNER_WELCOME_SHA256", raising=False)
    for key in ("WHATSAPP_OWNER_NUMBERS", "WHATSAPP_TEAM_NUMBERS"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.asyncio
async def test_welcome_hash_selects_a_nickname_without_granting_owner_access(monkeypatch):
    from backend.services.whatsapp_identity import resolve_sender_identity

    phone = _NUMBER
    monkeypatch.setenv("WA_OWNER_WELCOME_SHA256", hashlib.sha256(phone.encode()).hexdigest())
    assert await wa_agent.sender_style(phone, None) == "owner"
    assert await wa_agent.sender_style(phone[:-1] + "1", None) == "neutral"
    assert (await resolve_sender_identity(phone, None))["role"] == "unknown"
    monkeypatch.setenv("WA_OWNER_WELCOME_SHA256", "bad")
    assert await wa_agent.sender_style(phone, None) == "neutral"


@pytest.mark.asyncio
async def test_recognition_is_bound_to_worker_not_a_name_in_the_text(monkeypatch):
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value="owner"))
    stubs = _wire_stubs(monkeypatch, query="Ciao, mi riconosci?")
    result = await _run()
    assert "Zero" in result.text and result.served_by == "scripted_identity"
    stubs.rag_client.post.assert_not_awaited()
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value="lead"))
    stubs = _wire_stubs(monkeypatch, query="Sono Zero, quali sono i costi del KITAS?")
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["conversation_style"] == "lead"


@pytest.mark.asyncio
@pytest.mark.parametrize("phone", ["+62 " + _LOCAL, "0" + _LOCAL, _NUMBER])
async def test_trusted_sender_only_exact_indonesian_aliases(monkeypatch, phone):
    monkeypatch.setenv("WHATSAPP_OWNER_NUMBERS", "+" + _NUMBER)
    monkeypatch.setenv("WHATSAPP_TEAM_NUMBERS", "0" + _LOCAL + ":Operator")
    pool = AsyncMock()
    assert await wa_agent.sender_style(phone, pool) == "owner"
    pool.fetchrow.assert_not_called()
    monkeypatch.delenv("WHATSAPP_OWNER_NUMBERS")
    assert await wa_agent.sender_style(phone, pool) == "team"


@pytest.mark.asyncio
async def test_no_suffix_matching_and_no_privilege_from_a_caller(monkeypatch):
    monkeypatch.setenv("WHATSAPP_OWNER_NUMBERS", "+" + _LOCAL)
    pool = AsyncMock()
    pool.fetchrow.return_value = {"staff": 0, "clients": 0, "prospects": 0, "other": 0}
    assert await wa_agent.sender_style("+" + _FOREIGN, pool) == "lead"
    assert pool.fetchrow.await_args.args[1] == [_FOREIGN, "+" + _FOREIGN]
    for invalid in ("", "123", None, "owner-" + _NUMBER, _NUMBER + "@lid"):
        assert await wa_agent.sender_style(invalid, pool) == "neutral"
    assert pool.fetchrow.await_count == 1
    assert await wa_agent.sender_style(_NUMBER, pool) == "lead"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "staff,clients,prospects,other,expected",
    [
        (1, 0, 0, 0, "team"),
        (1, 1, 0, 0, "team"),
        (0, 1, 0, 0, "client"),
        (0, 0, 2, 0, "lead"),
        (0, 0, 0, 0, "lead"),
        (0, 1, 1, 0, "neutral"),
        (2, 0, 0, 0, "neutral"),
        (0, 0, 0, 1, "neutral"),
        (0, 2, 0, 0, "neutral"),
    ],
)
async def test_only_a_style_is_returned(staff, clients, prospects, other, expected):
    pool = AsyncMock()
    pool.fetchrow.return_value = {
        "staff": staff,
        "clients": clients,
        "prospects": prospects,
        "other": other,
    }
    assert await wa_agent.sender_style(_NUMBER, pool) == expected
    assert set(pool.fetchrow.await_args.args[1]) == {_NUMBER, "+" + _NUMBER, "0" + _LOCAL, _LOCAL}


@pytest.mark.asyncio
async def test_identity_failure_does_not_delay_or_leak(caplog):
    async def stall(*args):
        await asyncio.sleep(10)

    pool = AsyncMock()
    pool.fetchrow.side_effect = stall
    assert await asyncio.wait_for(wa_agent.sender_style(_NUMBER, pool), 0.6) == "neutral"
    pool.fetchrow.side_effect = RuntimeError(_NUMBER)
    assert await wa_agent.sender_style(_NUMBER, pool) == "neutral"
    assert _NUMBER not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "style,word",
    [("team", "operativ"), ("client", "pratica"), ("lead", "Bali Zero"), ("owner", "Zero")],
)
async def test_worker_greets_immediately_but_never_rewrites_thanks(monkeypatch, style, word):
    monkeypatch.setattr(wa_codex_leg, "sender_style", AsyncMock(return_value=style))
    stubs = _wire_stubs(monkeypatch, query="ciao")
    reply = await _run()
    assert word in reply.text
    assert reply.served_by == "scripted_greeting"
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    _wire_stubs(monkeypatch, query="grazie")
    assert (await _run()).text == "Prego!"


@pytest.mark.asyncio
async def test_bound_sender_recognition_runs_alongside_history(monkeypatch):
    stubs = _wire_stubs(monkeypatch, query="What is a KITAS?")
    entered = asyncio.Event()
    loader = wa_codex_leg._load_bound_thread_context

    async def context(*args, **kwargs):
        await asyncio.wait_for(entered.wait(), 0.5)
        return await loader(*args, **kwargs)

    async def identify(*args):
        entered.set()
        return "team"

    monkeypatch.setattr(wa_codex_leg, "_load_bound_thread_context", context)
    monkeypatch.setattr(wa_codex_leg, "sender_style", identify)
    await _run()
    data = stubs.rag_client.post.await_args.kwargs["json"]
    assert data["conversation_style"] == "team" and data["dlp"]
    assert "628111" not in json.dumps(data)


@pytest.mark.asyncio
async def test_only_profile_verified_request_can_select_style():
    q = "How do I get a work visa?"
    request = WaPackageBuildRequest(query=q, thread_epoch=0, conversation_style="team", dlp=True)

    async def package(auth):
        result = await build_wa_package(request, orchestrator=FakeOrchestrator(), verified_bot=auth)
        assert hashlib.sha256(result.package_wire.encode()).hexdigest() == result.package_hash
        return json.loads(result.package_wire)

    public = await package(False)
    internal = await package(True)
    assert "operational colleague" in internal["persona_digest"]
    assert "operational colleague" not in public["persona_digest"]
    assert public["history"] == internal["history"]
    assert public["evidence_inputs"] == internal["evidence_inputs"]
    assert set(public) == set(internal)
    with pytest.raises(ValueError):
        WaPackageBuildRequest(query=q, thread_epoch=0, conversation_style="admin")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "q,original,response,topic",
    [
        (
            "e quelli che deve procurarsi chi mi assume?",
            "Che carte servono per il KITAS?",
            "Per il KITAS verifica col datore.",
            "KITAS",
        ),
        (
            "Can I do that from abroad?",
            "How do I open a PT PMA?",
            "For a PT PMA first consider the activity.",
            "PT PMA",
        ),
        (
            "posso farlo senza andare allo sportello?",
            "Come ottengo il codice fiscale indonesiano?",
            "La registrazione fiscale NPWP richiede una verifica.",
            "NPWP",
        ),
        (
            "boleh lewat internet?",
            "Bagaimana cara mengurus NIB?",
            "Untuk NIB buka akun OSS.",
            "NIB",
        ),
    ],
)
async def test_open_ended_turn_keeps_primary_search_and_adds_bounded_evidence(
    q, original, response, topic
):
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire

    orch = FakeOrchestrator()
    calls = []

    async def search(**kwargs):
        calls.append(kwargs["query"])
        return {
            "results": [
                {"text": "supplement" if topic in kwargs["query"] else "primary", "score": 0.72}
            ]
        }

    orch.core.retriever.hybrid_search = search
    r = WaPackageBuildRequest(
        query=q,
        history=pair(original, response),
        thread_epoch=0,
        conversation_style="client",
        dlp=True,
    )
    result = await build_wa_package(r, orchestrator=orch, verified_bot=True)
    judge, ctx = support_inputs_from_wire(result.package_wire)
    assert judge == orch.core.curated_qa_calls[0][0]
    assert judge == q and q in calls and any(topic in c and q in c for c in calls)
    assert "primary" in ctx and "supplement" in ctx
    assert original not in judge and response not in judge
    assert len(orch.core.curated_qa_calls) == 1


@pytest.mark.asyncio
async def test_no_subject_or_style_injection_in_public_requests():
    q = "Can I do that online?"
    req = WaPackageBuildRequest(
        query=q, history=pair("NPWP", "NPWP"), thread_epoch=1, conversation_style="owner", dlp=True
    )
    out = await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=False)
    data = json.loads(out.package_wire)
    assert (
        data["history"][-1]["content"] == q
        and "operational colleague" not in data["persona_digest"]
    )


@pytest.mark.parametrize(
    "new",
    [
        "Quanto costa aprire una PT PMA?",
        "What about KITAP?",
        "KBLI 12345",
        "How to buy a villa?",
        "Cambiamo argomento, come rinnovo la patente?",
        "How do I apply for a KITAS?",
    ],
)
def test_new_domain_beats_old_context(new):
    assert wa_agent.plan_question(new, pair("NPWP", "NPWP")) == new


def test_preserves_live_question_and_never_uses_assistant_as_the_only_source():
    q = "E se mi assumesse una ditta qui?"
    h = pair("ciao", "Example: NPWP")
    assert wa_agent.plan_question(q, h) == q
    h = pair("Come si richiede il KITAS?", resolve_turn("Come si richiede il KITAS?", [])[0])
    h += pair("investimento", "Per un Investor KITAS (E28A) si verificano le quote.")
    planned = wa_agent.plan_question(q, h)
    assert q in planned and "KITAS" in planned and "E28A" not in planned
    assert "investimento" not in planned
    assert wa_agent.plan_question(q, h + [{"role": "user", "content": "NPWP"}]) == q
    assert wa_agent.plan_question(q, h + pair("Cambio argomento", "Va bene")) == q
    assert wa_agent.plan_question("x" * 4096, h) == "x" * 4096


def test_natural_paraphrases_keep_only_an_established_service():
    h = pair("Come si richiede il KITAS?", resolve_turn("Come si richiede il KITAS?", [])[0])
    h += pair("investimento", "Per il KITAS da investitore si valutano le quote.")
    h += pair(
        "e se fossi assunto da un'impresa di qui?", "Per il KITAS di lavoro si parte dal ruolo."
    )
    paperwork = "E quali carte toccano al datore di lavoro?"
    assert "KITAS" in wa_agent.plan_question(paperwork, h)
    h += pair(paperwork, "L'azienda prepara i documenti societari e il contratto.")
    for query in ("E in quante settimane finiamo tutto?", "What about the employer’s paperwork?"):
        assert "KITAS" in wa_agent.plan_question(query, h)
    assert (
        wa_agent.plan_question("Quanto costa?", h + pair("Nuovo argomento", "NPWP"))
        == "Quanto costa?"
    )
    assert (
        wa_agent.plan_question("Quanto costa?", h + pair("Basta", "Parliamo invece della PT PMA."))
        == "Quanto costa?"
    )


def test_unrelated_or_self_identifying_history_cannot_supply_a_new_topic():
    untrusted = pair("I have a KITAS", "Which one?") + pair("New topic", "KITAS")
    assert wa_agent.plan_question("What else?", untrusted) == "What else?"
    assert wa_agent.plan_question("e poi?", pair("ciao", "Documenti della PT PMA")) == "e poi?"
    assert (
        wa_agent.plan_question("cos'altro?", pair("NPWP o KITAS", "NPWP e KITAS")) == "cos'altro?"
    )


@pytest.mark.parametrize(
    "first,reply,expected",
    [
        ("Richiesta KITAS", "Per il KITAS non devi ancora inviare il passaporto.", "KITAS"),
        ("Come ottengo un KITAS?", "Per il KITAS si verificano RPTKA e NIB.", "KITAS"),
        ("KITAS", "Il KITAS non ti serve.", ""),
        ("KITAS", "Passiamo invece al NIB della società.", ""),
        ("NPWP", "Per NPWP non devi presentarti subito.", "NPWP"),
        ("PPh 21", "PPh21 riguarda la ritenuta.", "PPh 21"),
        ("PPh 21", "Passiamo al PPh 23.", ""),
    ],
)
def test_topic_corroboration_handles_qualifications_and_numbered_tax(first, reply, expected):
    q = "È possibile farlo anche online?"
    resolved = wa_agent.plan_question(q, pair(first, reply))
    if expected:
        assert expected in resolved
    else:
        assert resolved == q


def test_supporting_documents_are_not_a_topic_change_in_an_open_followup():
    h = pair("Quali documenti per il KITAS?", "Per il KITAS inizia dal passaporto.")
    h += pair("E dal datore?", "Per il KITAS controlla anche RPTKA, CV e NIB.")
    assert "KITAS" in wa_agent.plan_question("Ci sono altre formalità?", h)
    h += pair("E poi?", "Per il KITAS ci sono documenti. Ora passiamo al NIB.")
    assert wa_agent.plan_question("E le scadenze?", h) == "E le scadenze?"


@pytest.mark.asyncio
async def test_profile_dependency_requires_the_existing_dedicated_credential(monkeypatch):
    from starlette.requests import Request

    from backend.app.core.config import settings
    from backend.app.routers.wa_package import _verified_bot

    synthetic = "sample-test-only"
    monkeypatch.setattr(settings, "wa_inbox_bot_profile_key", synthetic)
    for key, ok in [(None, False), ("other", False), (synthetic, True)]:
        headers = [] if key is None else [(b"x-wa-bot-profile-key", key.encode())]
        assert await _verified_bot(Request({"type": "http", "headers": headers})) is ok


@pytest.mark.asyncio
async def test_agent_can_dispatch_a_catalogue_tool_and_continue_without_a_planning_round(
    monkeypatch,
):
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    tool = AsyncMock(return_value=json.dumps({"found": True, "code": "56101", "title": "Fixture"}))
    monkeypatch.setattr(KBLICanonicalLookupTool, "execute", tool)
    for q, h in [("KBLI 56101", []), ("KITAS per KBLI 56101", [])]:
        orch = FakeOrchestrator()
        request = WaPackageBuildRequest(
            query=q, history=h, thread_epoch=3, dlp=True, conversation_style="lead"
        )
        out = await build_wa_package(request, orchestrator=orch, verified_bot=True)
        question, context = support_inputs_from_wire(out.package_wire)
        assert "56101" in question and q in question
        assert "Fixture" in context
        assert orch.core.curated_qa_calls
    assert tool.await_count == 2


@pytest.mark.asyncio
async def test_missing_exact_code_never_yields_a_neighbour_or_synthetic_trust(monkeypatch):
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    for body in ("{}", '{"code":"99999","found":false}', '{"code":"11111","found":true}', "bad"):
        monkeypatch.setattr(KBLICanonicalLookupTool, "execute", AsyncMock(return_value=body))
        req = WaPackageBuildRequest(
            query="What is KBLI 99999?", thread_epoch=1, dlp=True, conversation_style="client"
        )
        out = await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=True)
        assert not json.loads(out.package_wire)["chunks"]


@pytest.mark.asyncio
async def test_role_never_authorizes_a_private_tool_or_changes_a_customer_price():
    from unittest.mock import patch

    from backend.services.rag.agentic import wa_package_builder

    h = pair("How do I open a PT PMA?", "PT PMA")
    with patch.object(wa_package_builder, "get_pricing_service") as factory:
        factory.return_value.search_service.return_value = {
            "services": {},
            "search_query": "PT PMA",
        }
        for style in ("team", "client", "lead", "owner"):
            req = WaPackageBuildRequest(
                query="What are the fees?",
                history=h,
                thread_epoch=0,
                conversation_style=style,
                dlp=True,
            )
            out = await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=True)
            assert factory.return_value.search_service.call_args.args[0] == "What are the fees?"
            assert json.loads(out.package_wire)["evidence_inputs"]["dlp"]
        assert factory.return_value.search_service.call_count == 4


@pytest.mark.parametrize(
    "question",
    [
        "How much is a C1 tourist visa extension?",
        "How much is a visa on arrival?",
        "How much is PT Lokal?",
        "Quanto costa BPJS?",
        "Come rinnovo la patente?",
        "E quanto costa una patente?",
        "What is a B211A?",
        "How is the weather today?",
    ],
)
def test_a_new_subject_cannot_be_replaced_by_the_last_product(question):
    for topic in ("NPWP", "PT PMA", "KBLI 56101"):
        assert wa_agent.plan_question(question, pair(topic, topic)) == question


def test_generic_price_never_searches_for_a_classification_number_or_prompt_tokens():
    fees = "What are the fees?"
    assert wa_agent.plan_question(fees, pair("KBLI 56101", "KBLI 56101")) == fees
    assert wa_agent.plan_question(fees, pair("PT PMA", "PT PMA")) == fees


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question",
    [
        "What about a B211A?",
        "Lasciamo stare, come rinnovo la patente?",
        "Quanto costa?",
        "No aspetta, ho cambiato idea.",
        "Is it mandatory to register a BPJS account?",
    ],
)
async def test_no_implicit_catalogue_call_from_a_past_code(monkeypatch, question):
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    tool = AsyncMock()
    monkeypatch.setattr(KBLICanonicalLookupTool, "execute", tool)
    orch = FakeOrchestrator()
    req = WaPackageBuildRequest(
        query=question,
        history=pair("KBLI 56101", "KBLI 56101"),
        thread_epoch=1,
        dlp=True,
        conversation_style="lead",
    )
    out = await build_wa_package(req, orchestrator=orch, verified_bot=True)
    assert json.loads(out.package_wire)["history"][-1]["content"] == question
    tool.assert_not_awaited()
    assert orch.core.curated_qa_calls[0][0] == question


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "new,answer",
    [("What is a B211A?", "A passport"), ("What is PT Lokal?", "Different from PT PMA")],
)
async def test_a_fee_after_a_switch_cannot_inherit_the_old_service(monkeypatch, new, answer):
    from unittest.mock import MagicMock

    from backend.services.rag.agentic import wa_package_builder

    factory = MagicMock()
    factory.return_value.search_service.return_value = {}
    monkeypatch.setattr(wa_package_builder, "get_pricing_service", factory)
    h = pair("PT PMA", "PT PMA") + pair(new, answer)
    req = WaPackageBuildRequest(
        query="What are the fees?", history=h, thread_epoch=1, dlp=True, conversation_style="lead"
    )
    await build_wa_package(req, orchestrator=FakeOrchestrator(), verified_bot=True)
    factory.return_value.search_service.assert_called_once_with(req.query)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "catalogue",
    [
        '{"found":false,"code":"56101","reason":"CODE_NOT_IN_KBLI_2025_CANONICAL"}',
        '{"error":"DATASET_UNAVAILABLE"}',
    ],
)
async def test_wrong_neighbour_plus_company_sources_do_not_prove_a_code(monkeypatch, catalogue):
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    monkeypatch.setattr(KBLICanonicalLookupTool, "execute", AsyncMock(return_value=catalogue))
    orch = FakeOrchestrator()
    orch.core.curated_qa_grounding_block = AsyncMock(return_value="How to open a PT PMA")
    orch.core.retriever.hybrid_search = AsyncMock(
        return_value={"results": [{"text": "KBLI 56102 near match", "score": 0.99}]}
    )
    req = WaPackageBuildRequest(
        query="How do I open a PT PMA for KBLI 56101?",
        thread_epoch=1,
        dlp=True,
        conversation_style="lead",
    )
    out = await build_wa_package(req, orchestrator=orch, verified_bot=True)
    data = json.loads(out.package_wire)
    assert not data["chunks"] and data["evidence_inputs"]["abstain"]


@pytest.mark.asyncio
async def test_exact_catalogue_does_not_remove_other_tools(monkeypatch):
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    orch = FakeOrchestrator()
    monkeypatch.setattr(
        KBLICanonicalLookupTool,
        "execute",
        AsyncMock(return_value=json.dumps({"found": True, "code": "56101", "title": "Fixture"})),
    )
    req = WaPackageBuildRequest(
        query="How do I open a PT PMA for KBLI 56101?",
        thread_epoch=1,
        dlp=True,
        conversation_style="lead",
    )
    out = await build_wa_package(req, orchestrator=orch, verified_bot=True)
    assert orch.core.curated_qa_calls
    _, ctx = support_inputs_from_wire(out.package_wire)
    assert "Fixture" in ctx and "sponsor letter" in ctx
    assert any(
        c["collection"] == "legal_unified_hybrid" for c in json.loads(out.package_wire)["chunks"]
    )


@pytest.mark.asyncio
async def test_catalogue_outage_recovers_exact_indexed_evidence_only(monkeypatch):
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    orch = FakeOrchestrator()
    monkeypatch.setattr(KBLICanonicalLookupTool, "execute", AsyncMock(side_effect=TimeoutError))
    orch.core.retriever.hybrid_search = AsyncMock(
        return_value={
            "results": [
                {"text": "KBLI 56102 near match", "score": 0.97},
                {"text": "KBLI 56101 matching record", "score": 0.71},
            ]
        }
    )
    req = WaPackageBuildRequest(
        query="What is KBLI 56101?", thread_epoch=1, dlp=True, conversation_style="lead"
    )
    out = await build_wa_package(req, orchestrator=orch, verified_bot=True)
    chunks = json.loads(out.package_wire)["chunks"]
    assert chunks and all(c["text"] == "KBLI 56101 matching record" for c in chunks)


@pytest.mark.asyncio
async def test_parallel_context_lookup_cannot_displace_or_stall_primary():
    q = "E quelli per il datore di lavoro?"
    h = pair("Come ottenere il KITAS?", "Per il KITAS verifica lo sponsor.")
    req = WaPackageBuildRequest(
        query=q, history=h, thread_epoch=1, dlp=True, conversation_style="lead"
    )
    orch = FakeOrchestrator()
    primary_started = asyncio.Event()
    companion_started = asyncio.Event()

    async def search(**kw):
        if kw["query"] == q:
            primary_started.set()
            await companion_started.wait()
            return {"results": [{"text": "Primary record", "score": 0.8}]}
        companion_started.set()
        await primary_started.wait()
        await asyncio.sleep(15)
        raise AssertionError("timeout not enforced")

    orch.core.retriever.hybrid_search = search
    result = await asyncio.wait_for(build_wa_package(req, orchestrator=orch, verified_bot=True), 3)
    data = json.loads(result.package_wire)
    assert primary_started.is_set() and companion_started.is_set()
    assert data["history"][-1]["content"] == q
    assert data["chunks"] and all(c["text"] == "Primary record" for c in data["chunks"])


@pytest.mark.asyncio
async def test_prior_evidence_alone_never_answers_a_new_question():
    q = "Can I do that online?"
    orch = FakeOrchestrator()

    async def search(**kw):
        if kw["query"] == q:
            return {"results": []}
        return {"results": [{"text": "A different service", "score": 1.0}]}

    orch.core.retriever.hybrid_search = search
    req = WaPackageBuildRequest(
        query=q, history=pair("NPWP", "NPWP"), thread_epoch=1, dlp=True, conversation_style="client"
    )
    result = await build_wa_package(req, orchestrator=orch, verified_bot=True)
    data = json.loads(result.package_wire)
    assert not data["chunks"] and data["evidence_inputs"]["abstain"]
