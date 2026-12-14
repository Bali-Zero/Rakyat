"""Public follow-up evidence, including the cold planning path. No sends."""

import asyncio
from datetime import date
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import wa_public_references as refs
from backend.services.rag.agentic import wa_sources
from backend.services.rag.agentic import wa_tool_planner as agent
from backend.tests.unit.services.test_wa_model_tools import (
    PLAN,
    FakeOrchestrator,
    build,
    model,
    pair,
    request,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def reference_window(monkeypatch):
    monkeypatch.setattr(refs, "_today", lambda: refs._CHECKED)
    monkeypatch.delenv("WA_PUBLIC_REFERENCES_ENABLED", raising=False)
    monkeypatch.delenv("CURATED_QA_INJECTION_ENABLED", raising=False)
    monkeypatch.delenv("WA_ACTION_GUIDANCE", raising=False)


TOPIC = pair(
    "Che documenti occorrono per un KITAS di lavoro?",
    "Per il KITAS il dipendente prepara i documenti personali. La società sponsor prepara il contratto e la richiesta RPTKA.",
)
FOLLOW = "Quelli che deve raccogliere chi mi assume?"
SOURCE = "wa_official_reference"


def references(data):
    return [c["text"] for c in data["chunks"] if c["collection"] == SOURCE]


async def paused(**kwargs):
    await asyncio.sleep(12)


async def cold(q, history, monkeypatch):
    monkeypatch.setattr(agent, "EXTRA_WAIT", 0.025)
    client = model()
    client.chat_async.side_effect = paused
    return await asyncio.wait_for(build(request(q, history), FakeOrchestrator(), client), 1)


@pytest.mark.parametrize(
    "q,h",
    [
        (FOLLOW, TOPIC),
        ("E quelli del datore di lavoro?", TOPIC),
        (
            "And those from my employer?",
            pair(
                "What documents for a work KITAS?",
                "The KITAS application needs the employer's documents too.",
            ),
        ),
        (
            "Yang dari perusahaan?",
            pair(
                "Apa saja dokumen KITAS kerja?",
                "Dokumen KITAS disiapkan pemohon dan perusahaan sponsor.",
            ),
        ),
    ],
)
async def test_late_plan_can_recover_the_confirmed_employer_file(q, h, monkeypatch):
    data, ctx = await cold(q, h, monkeypatch)
    assert len(references(data)) == 1
    assert "Permenaker 8/2021" in ctx and "NIB" in ctx and "RPTKA" in ctx
    assert "six months" in ctx and "organisation chart" in ctx
    assert data["history"][-1]["content"] == q and not data["pricing_block"]
    assert data["evidence_inputs"]["support_judge"] == "deferred:broker"


@pytest.mark.parametrize(
    "q,h",
    [
        ("Quelli del datore di lavoro per la patente?", TOPIC),
        ("Chi mi assume?", TOPIC),
        ("E quelli di mia moglie?", TOPIC),
        (
            "E quelli del datore di lavoro?",
            pair("Documenti per un KITAS investitore?", "La società sponsor del KITAS."),
        ),
        (
            FOLLOW,
            pair(
                "Quali documenti per il KITAS di lavoro o il KITAS da investitore?",
                "Il KITAS richiede uno sponsor.",
            ),
        ),
        (FOLLOW, pair("Documenti per il KITAS di lavoro?", "Passiamo alla PT PMA con sponsor.")),
        (FOLLOW, pair("Quali documenti per il KITAS di lavoro?", "Il KITAS dipende dal caso.")),
        (FOLLOW, TOPIC + pair("Cambio argomento", "Vediamo.")),
        ("E quanto costano quelli dello sponsor?", TOPIC),
        ("Quelli per il KBLI 56101?", TOPIC),
        ("Quelli del datore di lavoro?", TOPIC + pair("demo@example.invalid", "OK")),
    ],
)
async def test_cold_path_cannot_inherit_stale_or_unrelated_context(q, h, monkeypatch):
    # Test routing without loading a real classification index on a cold runner.
    exact = AsyncMock(return_value='{"code":"56101","title":"Synthetic activity"}')
    monkeypatch.setattr(wa_sources, "exact_evidence", exact)
    data, _ = await cold(q, h, monkeypatch)
    assert not references(data)
    if "KBLI 56101" in q:
        exact.assert_awaited_once_with("56101")
        assert data["chunks"][0]["collection"] == "kbli_lookup"
    else:
        exact.assert_not_awaited()


@pytest.mark.parametrize(
    "subject,prior,q,terms,needle",
    [
        (
            "KITAS",
            "Che documenti servono per il KITAS di lavoro?",
            FOLLOW,
            ["employer", "sponsor", "work", "documents"],
            "Permenaker",
        ),
        (
            "NPWP",
            "Devo registrare il mio NPWP personale",
            "Posso farlo online?",
            ["individual", "online", "registration"],
            "Coretax",
        ),
        (
            "PT PMA",
            "Sto valutando una PT PMA",
            "Si può fare senza soci locali?",
            ["foreign", "shareholders", "ownership"],
            "Perpres",
        ),
    ],
)
async def test_authorities_do_not_replace_primary_results(subject, prior, q, terms, needle):
    async def retrieve(**kw):
        return {
            "results": [
                {"text": f"{kw['collection_override']} {i}", "score": 0.7} for i in range(3)
            ]
        }

    orch = FakeOrchestrator()
    orch.core.retriever.hybrid_search = retrieve
    h = pair(prior, "Parliamo di " + subject)
    baseline, _ = await build(request(q, h), orch, None)
    client = model({"subject": subject, "tools": ["curated"], "terms": terms})
    data, ctx = await build(request(q, h), orch, client)
    client.chat_async.assert_awaited_once()
    assert data["chunks"][: len(baseline["chunks"])] == baseline["chunks"]
    assert len(references(data)) == 1 and needle in ctx
    assert "https://" in references(data)[0] and "2026-12-14" in ctx
    if subject == "PT PMA":
        assert "two foreign shareholders" in ctx and "KBLI" in ctx and "Annex III" in ctx
    if subject == "NPWP":
        assert "Access alone" in ctx and "NIK" in ctx
    assert len(data["chunks"]) <= 8 and data["pricing_block"] is None
    assert data["evidence_inputs"]["dlp"] and data["history"][-1]["content"] == q


@pytest.mark.parametrize(
    "bad",
    [
        {},
        dict(PLAN, tools=["crm_query"]),
        dict(PLAN, terms=["documents", "send"]),
        dict(PLAN, subject="NPWP"),
    ],
)
async def test_rejection_never_triggers_recovery(bad):
    baseline, _ = await build(request(FOLLOW, TOPIC), FakeOrchestrator(), None)
    selected, _ = await build(request(FOLLOW, TOPIC), FakeOrchestrator(), model(bad))
    assert baseline == selected


@pytest.mark.parametrize("when", [date(2026, 12, 13), date(2027, 1, 13)])
async def test_review_window_gates_both_paths(when, monkeypatch):
    monkeypatch.setattr(refs, "_today", lambda: when)
    active, _ = await build(request(FOLLOW, TOPIC), FakeOrchestrator(), model())
    late, _ = await cold(FOLLOW, TOPIC, monkeypatch)
    assert not references(active) and not references(late)


@pytest.mark.parametrize("flag", ["WA_PUBLIC_REFERENCES_ENABLED", "CURATED_QA_INJECTION_ENABLED"])
async def test_reference_switch_and_egress_guards(monkeypatch, flag):
    from backend.core.score_provenance import CURATED_SYNTHETIC

    req = request(FOLLOW, TOPIC)
    active, _ = await build(req, FakeOrchestrator(), model())
    [hit] = [c for c in active["chunks"] if c["collection"] == SOURCE]
    assert hit["score_kind"] == CURATED_SYNTHETIC and "E23" in hit["text"]
    assert "specific duration" in active["persona_digest"]
    for r, trust in [(req, False), (request(FOLLOW, TOPIC, False), True)]:
        client = model()
        data, _ = await build(r, FakeOrchestrator(), client, trust)
        assert not references(data)
        client.chat_async.assert_not_awaited()
    monkeypatch.setenv(flag, "false")
    disabled, _ = await build(req, FakeOrchestrator(), model())
    late, _ = await cold(FOLLOW, TOPIC, monkeypatch)
    assert not references(disabled) and not references(late)
    assert "specific duration" not in disabled["persona_digest"]


async def test_cold_path_checks_the_entire_previous_answer(monkeypatch):
    h = pair(TOPIC[0]["content"], TOPIC[1]["content"] + " Detail." * 45 + " Passiamo alla PT PMA.")
    data, _ = await cold(FOLLOW, h, monkeypatch)
    assert not references(data)


@pytest.mark.parametrize(
    "plan",
    [
        dict(PLAN, terms=["family", "sponsor", "documents"]),
        dict(PLAN, terms=["work", "sponsor", "documents", "remote"]),
        dict(PLAN, tools=["visa_oracle"]),
        dict(PLAN, terms=["work", "duration", "sponsor"]),
    ],
)
async def test_selected_reference_must_fit_the_selected_tool_and_filing(plan):
    data, _ = await build(request(FOLLOW, TOPIC), FakeOrchestrator(), model(plan))
    assert not references(data)


async def test_local_evidence_precedes_slow_optional_reads_but_never_primary_hits(monkeypatch):
    monkeypatch.setattr(agent, "EXTRA_WAIT", 0.05)
    orch = FakeOrchestrator()

    async def search(**kwargs):
        if kwargs["query"] != FOLLOW:
            await asyncio.sleep(8)
        return {"results": [{"text": "Primary evidence", "score": 0.75}]}

    orch.core.retriever.hybrid_search = search
    data, ctx = await asyncio.wait_for(build(request(FOLLOW, TOPIC), orch, model()), 1)
    assert data["chunks"][0]["text"] == "Primary evidence"
    assert "Permenaker 8/2021" in ctx


async def test_full_budget_preserves_all_sources_and_does_not_append_guidance():
    orch = FakeOrchestrator()

    async def search(**kw):
        return {
            "results": [
                {"text": f"{kw['collection_override']} {i}", "score": 0.85} for i in range(8)
            ]
        }

    orch.core.retriever.hybrid_search = search
    baseline, _ = await build(request(FOLLOW, TOPIC), orch, None)
    data, _ = await build(request(FOLLOW, TOPIC), orch, model())
    assert data == baseline and "specific duration" not in data["persona_digest"]


async def test_conflicting_business_or_investor_context_cannot_be_overridden():
    for prior, plan in [
        ("Mi serve il KITAS per investimento", PLAN),
        (
            "Come aprire un NPWP aziendale?",
            dict(
                PLAN,
                subject="NPWP",
                tools=["curated"],
                terms=["online", "individual", "registration"],
            ),
        ),
    ]:
        data, _ = await build(
            request("Come procedo?", pair(prior, "Ok")), FakeOrchestrator(), model(plan)
        )
        assert not references(data)


async def test_failed_selection_does_not_recover_when_primary_search_is_slow(monkeypatch):
    monkeypatch.setattr(agent, "TOTAL_BUDGET", 0.04)
    orch = FakeOrchestrator()

    async def search(**kw):
        await asyncio.sleep(0.08)
        return {"results": []}

    orch.core.retriever.hybrid_search = search
    client = model()
    client.chat_async.side_effect = RuntimeError()
    data, _ = await build(request(FOLLOW, TOPIC), orch, client)
    assert not references(data)


@pytest.mark.parametrize(
    "label,prior,reply,q,plan",
    [
        (
            "truncated",
            TOPIC[0]["content"],
            TOPIC[1]["content"] + " Detail." * 45 + " Passiamo alla PT PMA.",
            FOLLOW,
            PLAN,
        ),
        (
            "employee",
            TOPIC[0]["content"],
            TOPIC[1]["content"],
            "Which ones must the employee hand to the company?",
            dict(PLAN, terms=["work", "documents", "employee", "employer"]),
        ),
        (
            "negated",
            "Non voglio una RPTKA",
            "La RPTKA riguarda il datore.",
            FOLLOW,
            dict(PLAN, subject="RPTKA"),
        ),
        (
            "corporate",
            "Devo registrare un NPWP",
            "NPWP",
            "Posso farlo online per me e la mia azienda?",
            {
                "subject": "NPWP",
                "tools": ["curated"],
                "terms": ["personal", "business", "online", "registration"],
            },
        ),
        (
            "prior",
            "Quali dati servono per l'NPWP della mia azienda?",
            "NPWP",
            "Posso farlo online?",
            {
                "subject": "NPWP",
                "tools": ["curated"],
                "terms": ["individual", "online", "registration"],
            },
        ),
        (
            "last",
            "Devo registrare il mio NPWP",
            "NPWP",
            "Posso farlo online anche per la mia azienda?",
            {
                "subject": "NPWP",
                "tools": ["curated"],
                "terms": ["individual", "online", "registration"],
            },
        ),
        (
            "residence",
            "Sto valutando una PT PMA",
            "Quale attività?",
            "Do foreign shareholders get a residence permit?",
            {
                "subject": "PT PMA",
                "tools": ["curated"],
                "terms": ["foreign", "shareholders", "residence", "permit"],
            },
        ),
        (
            "land",
            "Sto valutando una PT PMA",
            "Quale attività?",
            "Can foreign shareholders own this land?",
            {"subject": "PT PMA", "tools": ["curated"], "terms": ["foreign", "ownership", "land"]},
        ),
        (
            "tax",
            "Sto valutando una PT PMA",
            "Quale attività?",
            "Are foreign shareholders taxed?",
            {
                "subject": "PT PMA",
                "tools": ["curated"],
                "terms": ["foreign", "shareholders", "tax"],
            },
        ),
    ],
)
async def test_conflicting_signals_veto_even_an_accepted_plan(label, prior, reply, q, plan):
    data, _ = await build(request(q, pair(prior, reply)), FakeOrchestrator(), model(plan))
    assert not references(data), label


@pytest.mark.parametrize(
    "q,reply",
    [
        ("I documenti che deve fornire per azienda?", TOPIC[1]["content"]),
        ("And the documents for my employer?", TOPIC[1]["content"]),
        ("Dokumen untuk perusahaan?", TOPIC[1]["content"]),
        ("E quelli dell'azienda?", "Invece del KITAS, l'azienda deve registrare l'NPWP."),
        (FOLLOW, "Il KITAS con sponsor. Ora parliamo di pensione."),
    ],
)
async def test_direction_and_ambiguity_on_deadline(q, reply, monkeypatch):
    data, _ = await cold(q, pair(TOPIC[0]["content"], reply), monkeypatch)
    assert not references(data)


@pytest.mark.parametrize("answer", ["{}", "not JSON"])
async def test_late_decline_wins_even_during_cleanup(monkeypatch, answer):
    monkeypatch.setattr(agent, "EXTRA_WAIT", 0.03)

    async def late(**kwargs):
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            return {"text": answer}

    client = model()
    client.chat_async.side_effect = late
    data, _ = await build(request(FOLLOW, TOPIC), FakeOrchestrator(), client)
    assert not references(data)


@pytest.mark.parametrize(
    "q",
    [
        "Quali documenti o attestati servono per il KITAS di lavoro?",
        "Which documents or certificates for a work KITAS?",
    ],
)
async def test_ordinary_document_alternatives_preserve_topic(q, monkeypatch):
    history = pair(q, TOPIC[1]["content"])
    active, _ = await build(request(FOLLOW, history), FakeOrchestrator(), model())
    late, _ = await cold(FOLLOW, history, monkeypatch)
    assert references(active) and references(late)


@pytest.mark.parametrize(
    "prior,reply",
    [
        ("Apa saja dokumen KITAS kerja jarak jauh?", "Untuk KITAS perlu kontrak perusahaan asing."),
        ("Apa saja dokumen KITAS kerja atau KITAS pensiun?", "Dokumen KITAS dari perusahaan."),
        ("Dokumen KITAS kerja dengan sponsor pasangan?", "Dokumen KITAS dari perusahaan."),
        ("Dokumen KITAS kerja?", "KITAS kerja jarak jauh untuk perusahaan luar negeri."),
        ("Dokumen KITAS kerja?", "KITAS pensiun, bukan dari perusahaan."),
        ("Quali documenti per il KITAS di lavoro a distanza?", "Il KITAS usa uno sponsor."),
        (
            "What documents for a work KITAS?",
            "A KITAS for a foreign company abroad, working from home.",
        ),
    ],
)
async def test_local_employer_is_never_assumed_for_other_work_and_family_routes(
    prior, reply, monkeypatch
):
    history = pair(prior, reply)
    q = "Yang dari perusahaan?"
    fast, _ = await build(request(q, history), FakeOrchestrator(), model())
    late, _ = await cold(q, history, monkeypatch)
    assert not references(fast) and not references(late)


@pytest.mark.parametrize(
    "q",
    [
        "Which documents do I send to my employer?",
        "And the documents for my sponsor?",
        "Quali documenti devo consegnare all'azienda?",
        "Dokumen apa yang saya serahkan ke perusahaan?",
        "And what do we provide for the employer?",
        "Quelli che devo dare allo sponsor?",
        "What should I give my employer?",
        "Yang saya siapkan untuk sponsor?",
        "Quale durata per chi mi assume?",
        "Devo firmare anche io?",
        "Patente italiana?",
    ],
)
async def test_model_terms_cannot_manufacture_employer_direction(q):
    data, _ = await build(request(q, TOPIC), FakeOrchestrator(), model())
    assert not references(data)


@pytest.mark.parametrize(
    "prior,reply,q",
    [
        ("Can a PT PMA own land?", "Depends on title.", "What if all shareholders are foreign?"),
        ("Sto valutando una PT PMA", "Vediamo.", "Can foreign shareholders buy a villa?"),
        ("Sto valutando una PT PMA", "Vediamo.", "I soci stranieri sono tassati?"),
        (
            "Sto valutando una PT PMA",
            "Vediamo.",
            "Apakah pemegang saham asing mendapat izin tinggal?",
        ),
        (
            "Sto valutando una PT PMA",
            "Vediamo la proprietà di un immobile.",
            "Anche senza soci locali?",
        ),
        (
            "Sto valutando una PT PMA",
            "Vediamo.",
            "What if the foreign shareholders have a property dispute?",
        ),
        (
            "Can I register a PT PMA?",
            "Consider tax residence first.",
            "Is a local shareholder needed?",
        ),
        ("Una PT PMA può acquistare terreni?", "Vediamo.", "Anche senza soci locali?"),
        ("Sto valutando una PT PMA", "Vediamo.", "E l'imposta per i soci stranieri?"),
        (
            "Can I set up a PT PMA?",
            "Which activity?",
            "Can foreign shareholders open bank accounts?",
        ),
        ("Sto valutando una PT PMA", "Vediamo.", "Quanto guadagnano i soci stranieri?"),
    ],
)
async def test_shareholder_status_is_not_an_ownership_question(prior, reply, q):
    plan = {
        "subject": "PT PMA",
        "terms": ["foreign", "ownership", "shareholders"],
        "tools": ["curated"],
    }
    client = model(plan)
    data, _ = await build(request(q, pair(prior, reply)), FakeOrchestrator(), client)
    assert not references(data)


@pytest.mark.parametrize(
    "prior",
    [
        "Come recupero la password del mio NPWP?",
        "How to get access to my existing NPWP?",
        "Bagaimana akses NPWP pribadi?",
    ],
)
async def test_tax_account_access_is_not_new_registration(prior):
    plan = {
        "subject": "NPWP",
        "terms": ["online", "personal", "registration"],
        "tools": ["curated"],
    }
    data, _ = await build(
        request("Posso farlo online?", pair(prior, "NPWP")), FakeOrchestrator(), model(plan)
    )
    assert not references(data)
