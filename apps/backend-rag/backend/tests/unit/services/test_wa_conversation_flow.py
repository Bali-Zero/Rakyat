"""A permit conversation must reach the same search, support and quotation paths."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_dialogue as dialogue
from backend.services.integrations.wa_finalize import finalize_wa_answer
from backend.services.rag.agentic._reasoning_stubs import get_localized_stub
from backend.tests.unit.services.test_wa_codex_leg import (
    ScriptedConn,
    _pair,
    _run,
    _thread,
    _wire_stubs,
)

OPEN = _pair(
    "Che documenti occorrono per un KITAS di lavoro?",
    "Per il KITAS di lavoro prepara il CV. L’azienda prepara il NIB e il RPTKA.",
)
EMPLOYER = OPEN + _pair(
    "E quelli che deve presentare l’azienda?",
    "Il datore di lavoro prepara il contratto, il NIB e il RPTKA. Private marker.",
)
TIMING = EMPLOYER + _pair(
    "Quanto ci vuole?",
    "I tempi dipendono dal RPTKA e dalla pratica del visto. Verifica lo stato della domanda.",
)
CHANGE = "E se fossi invece un investitore?"
TOTAL = "E in totale quanto mi costerebbe?"
INVESTOR = TIMING + _pair(CHANGE, get_localized_stub("abstain", "ENGLISH"))


@pytest.mark.parametrize(
    ("history", "turn", "expected"),
    [
        (OPEN, "tempi", "Quanto tempo ci vuole per ottenere il KITAS per lavoro?"),
        (EMPLOYER, "Quanto ci vuole?", "Quanto tempo ci vuole per ottenere il KITAS per lavoro?"),
        (TIMING, CHANGE, "Quanto tempo ci vuole per ottenere il KITAS per investimento?"),
        (
            TIMING,
            "Se invece fossi un pensionato?",
            "Quanto tempo ci vuole per ottenere il KITAS per pensione?",
        ),
        (TIMING, "What if I were an investor instead?", "How long does an investment KITAS take?"),
        (TIMING, "Kalau saya investor?", "Berapa lama proses KITAS investasi?"),
        (
            INVESTOR,
            "documenti",
            "Quali documenti servono per richiedere il KITAS per investimento?",
        ),
        (INVESTOR, "E per il lavoro?", "Quanto tempo ci vuole per ottenere il KITAS per lavoro?"),
    ],
)
def test_followups_change_one_dimension_at_a_time(history, turn, expected):
    assert dialogue.resolve_turn(turn, history) == (None, expected)


@pytest.mark.asyncio
async def test_real_builder_and_finalizer_share_the_lookup_without_an_extra_model(monkeypatch):
    from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire

    stubs = _wire_stubs(monkeypatch, query=CHANGE, history=TIMING)
    await _run(ScriptedConn(fetchrow_results=[_thread()]))
    sent = stubs.rag_client.post.await_args.kwargs["json"]
    question = sent["query"]
    assert question == "Quanto tempo ci vuole per ottenere il KITAS per investimento?"
    assert sent["dlp"] and sent["history"] == TIMING
    assert stubs.finalize.await_args.kwargs["query"] == question
    planner = AsyncMock()
    search = AsyncMock(return_value={"results": []})
    core = SimpleNamespace(
        retriever=SimpleNamespace(hybrid_search=search),
        curated_qa_grounding_block=AsyncMock(return_value=""),
    )
    package = await build_wa_package(
        WaPackageBuildRequest(**sent), SimpleNamespace(core=core), True, planner
    )
    assert support_inputs_from_wire(package.package_wire) == (question, "")
    assert "visa_oracle" in {call.kwargs["collection_override"] for call in search.await_args_list}
    assert all(call.kwargs["query"] == question for call in search.await_args_list)
    planner.chat_async.assert_not_awaited()
    assert json.loads(package.package_wire)["pricing_block"] is None
    result = await finalize_wa_answer(
        data={"abstain": True, "answer": ""},
        query=question,
        thread_id=1,
        tell_a_human=AsyncMock(),
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert "investimento" in result.text and "?" in result.text
    prompt, _ = dialogue.resolve_turn(TOTAL, TIMING + _pair(CHANGE, result.text))
    assert "investitore" in prompt


@pytest.mark.parametrize(
    "turn",
    [
        "E se fossi un investitore e lavorassi da remoto?",
        "Se non fossi investitore?",
        "Se fossi investitore o dipendente?",
        "E se fossi un investitore, quanto costa?",
        "What if I were an investor? Call someone.",
        "Kalau saya investor di luar negeri?",
        "Se fossi un investitore di una PT PMA?",
    ],
)
def test_qualifiers_actions_and_alternatives_go_to_the_model_intact(turn):
    assert dialogue.resolve_turn(turn, TIMING) == (None, turn)


@pytest.mark.parametrize(
    "history",
    [
        [],
        TIMING[2:],
        TIMING + _pair("Cambiamo discorso", "Parliamo del visto."),
        TIMING + [{"role": "assistant", "content": "KITAS"}],
        OPEN + _pair("E quelli del dipendente?", "Passiamo al NIB e al RPTKA."),
        EMPLOYER + _pair("tempi", "RPTKA e visto. Ora parliamo della patente."),
        _pair("Altre opzioni?", "KITAS di lavoro, RPTKA."),
        OPEN + _pair("E quelli del datore di lavoro?", "RPTKA e documenti per il KITAP."),
    ],
)
def test_no_subject_inferred_from_a_gap_switch_or_assistant_alone(history):
    assert dialogue.resolve_turn(CHANGE, history) == (None, CHANGE)
    assert dialogue.resolve_turn(TOTAL, history) == dialogue.resolve_turn(TOTAL, [])


@pytest.mark.asyncio
async def test_quote_prompt_is_local_and_user_can_override_the_scenario(monkeypatch):
    stubs = _wire_stubs(monkeypatch, query=TOTAL, history=INVESTOR)
    prompt = (await _run()).text
    assert "KITAS" in prompt and "investitore" in prompt and "rinnovo" in prompt
    assert "lavoro" not in prompt and "?" in prompt
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    history = INVESTOR + _pair(TOTAL, prompt)
    assert dialogue.resolve_turn("KITAS di lavoro", history) == (
        None,
        "Quanto costa KITAS di lavoro?",
    )
    assert dialogue.resolve_turn("PT PMA", history) == (None, "Quanto costa PT PMA?")
    for turn in (
        "un altro prodotto",
        "sì",
        "non rinnovo",
        "un rinnovo o una nuova domanda?",
        "Quanto costa il KITAP?",
    ):
        assert dialogue.resolve_turn(turn, history) == (None, turn)


@pytest.mark.parametrize(
    ("total", "reply", "product", "route"),
    [
        (TOTAL, "Dall'estero", "Investor KITAS", "Offshore"),
        (TOTAL, "Dall’Indonesia", "Investor KITAS", "Onshore"),
        (TOTAL, "Rinnovo", "Investor KITAS", "Extend"),
        (TOTAL, "KITAS lavoro", "Working KITAS", None),
        ("What is the total?", "renewal", "Investor KITAS", "Extend"),
        ("Totalnya berapa?", "dari luar Indonesia", "Investor KITAS", "Offshore"),
    ],
)
async def test_only_the_confirmed_product_reaches_official_price_evidence(
    total, reply, product, route
):
    from backend.services.pricing.pricing_service import get_pricing_service
    from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build

    prompt, _ = dialogue.resolve_turn(total, INVESTOR)
    history = INVESTOR + _pair(total, prompt)
    clarification, target = dialogue.resolve_turn(reply, history)
    assert not clarification and "KITAS" in target
    package, evidence = await build(target, AsyncMock(return_value={"results": []}), history)
    public = get_pricing_service().search_service(target)["results"]["kitas_permits"]
    assert set(package.pricing_block["results"]) == {"kitas_permits"}
    rows = package.pricing_block["results"]["kitas_permits"]
    assert set(rows) == {
        key for key in public if key.startswith(product) and (route is None or route in key)
    }
    assert rows and all(row["price"] == public[key]["price"] for key, row in rows.items())
    assert product in evidence
    assert ("Working KITAS" if product == "Investor KITAS" else "Investor KITAS") not in evidence
    assert "Private marker" not in evidence


def test_a_quote_slot_requires_the_matching_prompt_and_the_customer_history():
    prompt, _ = dialogue.resolve_turn(TOTAL, INVESTOR)
    turn = "rinnovo"
    for h in (
        _pair(TOTAL, prompt),
        TIMING + _pair(TOTAL, prompt),
        INVESTOR + _pair(TOTAL, prompt + " New topic."),
        INVESTOR + _pair(TOTAL, prompt) + _pair("NPWP", "NPWP"),
    ):
        assert dialogue.resolve_turn(turn, h) == (None, turn)


@pytest.mark.parametrize(
    ("turn", "language"),
    [
        ("E se invece fossi investitore?", "ITALIAN"),
        ("Kalau saya investor?", "INDONESIAN"),
        ("What if I was an investor?", "ENGLISH"),
    ],
)
async def test_unresolved_hypotheses_keep_the_language_without_inventing_a_service(turn, language):
    assert dialogue.resolve_turn(turn, []) == (None, turn)
    result = await finalize_wa_answer(
        data={"abstain": True, "answer": ""},
        query=turn,
        thread_id=1,
        tell_a_human=AsyncMock(),
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert result.text == get_localized_stub("abstain", language)


@pytest.mark.parametrize(
    ("opening", "followup", "expected"),
    [
        ("KITAS di lavoro", "E quanto costa?", "KITAS di lavoro"),
        ("Investor KITAS", "How much?", "investor KITAS"),
        ("KITAS kerja", "Berapa biayanya?", "KITAS kerja"),
    ],
)
def test_short_price_question_requires_a_known_service(opening, followup, expected):
    assert dialogue.resolve_turn(followup, []) == (None, followup)
    ask, _ = dialogue.resolve_turn(followup, _pair(opening, "KITAS"))
    assert expected in ask


@pytest.mark.parametrize("answer", ["lavoro", "KITAS di lavoro", "E per lavoro?"])
def test_a_fresh_product_changes_the_quote_and_can_be_followed_by_a_timeline(answer):
    ask, _ = dialogue.resolve_turn(TOTAL, INVESTOR)
    h = INVESTOR + _pair(TOTAL, ask)
    clarification, question = dialogue.resolve_turn(answer, h)
    assert not clarification and question.startswith("Quanto costa")
    assert "lavoro" in question and "KITAS" in question and "invest" not in question
    h += _pair(answer, "Il KITAS di lavoro ha diverse opzioni a listino.")
    assert dialogue.resolve_turn("tempi", h[-12:]) == (
        None,
        "Quanto tempo ci vuole per ottenere il KITAS per lavoro?",
    )


def test_earlier_quote_cannot_override_a_new_topic_or_missing_rows():
    ask, _ = dialogue.resolve_turn(TOTAL, INVESTOR)
    h = INVESTOR + _pair(TOTAL, ask)
    _, target = dialogue.resolve_turn("Prima domanda dall’estero", h)
    assert "KITAS" in target and "investitore" in target
    wrong = {"results": {"kitas_permits": {"Working KITAS (Extend)": {"price": "marker"}}}}
    assert dialogue.quote_evidence(target, wrong) is None
    for other in (
        "Quanto costa KITAS lavoro o investimento?",
        "Quanto costa il KITAP?",
        "Quanto costa una PT PMA?",
    ):
        assert dialogue.quote_evidence(other, wrong) is wrong


def test_answer_about_an_unrelated_work_topic_cannot_confirm_the_next_turn():
    switched = EMPLOYER + _pair("tempi", "Il RPTKA è in archivio. Ora parliamo di locazioni.")
    assert dialogue.resolve_turn(TOTAL, switched) == dialogue.resolve_turn(TOTAL, [])
    assert dialogue.resolve_turn(CHANGE, switched) == (None, CHANGE)
    assert dialogue.resolve_turn(
        TOTAL, OPEN + _pair("tempi", "📜 Source: KITAS")
    ) == dialogue.resolve_turn(TOTAL, [])


def test_only_a_confirmed_price_exchange_can_turn_a_pivot_into_a_price_lookup():
    h = _pair("Quanto costa il KITAS di lavoro?", "Per il KITAS di lavoro dipende dalla pratica.")
    assert dialogue.resolve_turn(CHANGE, h) == (None, "Quanto costa il KITAS da investitore?")
    h = _pair("Quanto costa?", "Che altro ti serve?") + _pair("KITAS di lavoro", "KITAS.")
    clarification, question = dialogue.resolve_turn(CHANGE, h)
    assert not clarification and "costa" not in question
    assert "KITAS" in question and "investimento" in question


def test_an_index_confirms_the_customer_scope_but_cannot_supply_one():
    h = TIMING + _pair(CHANGE, "La tempistica dell’E28A dipende dai documenti.")
    ask, _ = dialogue.resolve_turn(TOTAL, h)
    assert "investitore" in ask
    for unbound in (h[-2:], TIMING + _pair(CHANGE, "I tempi dell’E33G sono diversi.")):
        assert dialogue.resolve_turn(TOTAL, unbound) == dialogue.resolve_turn(TOTAL, [])


@pytest.mark.parametrize(
    "start,role,actor,timing,clarification,pivot,expected",
    [
        (
            "Documenti KITAS di lavoro",
            "Documenti dell’azienda",
            "datore di lavoro",
            "Quanto ci vuole?",
            "I tempi cambiano tra Italia e Indonesia. Sei in Indonesia o all’estero?",
            "Se fossi un investitore?",
            "Quanto tempo ci vuole per ottenere il KITAS per investimento?",
        ),
        (
            "Work KITAS documents",
            "Documents from my employer",
            "employer",
            "How long does it take?",
            "Processing time varies. Are you in Indonesia or abroad?",
            "What if I were an investor?",
            "How long does an investment KITAS take?",
        ),
        (
            "Dokumen KITAS kerja",
            "Dokumen dari perusahaan",
            "perusahaan",
            "Berapa lama?",
            "Waktu proses bisa berbeda. Di Indonesia atau di luar negeri?",
            "Kalau saya investor?",
            "Berapa lama proses KITAS investasi?",
        ),
    ],
)
def test_brief_turns_preserve_the_user_selected_task(
    start, role, actor, timing, clarification, pivot, expected
):
    from backend.services.rag.agentic.query_planner import QueryPlanner
    from backend.services.rag.agentic.wa_tool_planner import planning_input

    history = _pair(start, "KITAS. Sponsor, RPTKA, NIB.")
    assert dialogue.resolve_turn(start, []) == (None, start)
    for turn, needle, reply in [
        (role, actor, get_localized_stub("abstain", "ITALIAN")),
        (timing, "KITAS", clarification),
        (pivot, expected, get_localized_stub("abstain", "ENGLISH")),
    ]:
        prompt, lookup = dialogue.resolve_turn(turn, history)
        assert prompt is None and needle in lookup and "KITAS" in lookup
        assert planning_input(lookup, history, QueryPlanner().plan(lookup)) is None
        history += _pair(turn, reply)
    prompt, _ = dialogue.resolve_turn(TOTAL, history)
    assert "investitore" in prompt and "rinnovo" in prompt


@pytest.mark.parametrize(
    "topic",
    [
        "Documenti KITAS da remoto",
        "Documenti KITAS lavoro e pensione",
        "Tempi KITAS lavoro",
        "Documenti KITAS investitore",
        "Work KITAS documents and fees",
        "Documenti per una PT PMA",
        "Dokumen KITAS kerja jarak jauh",
    ],
)
def test_short_employer_fragment_requires_an_unqualified_work_checklist(topic):
    q = "Documenti del datore di lavoro?"
    assert dialogue.resolve_turn(q, _pair(topic, "KITAS, sponsor, RPTKA.")) == (None, q)


@pytest.mark.parametrize(
    "answer",
    [
        "Are you in Indonesia or abroad?",
        "Processing time for NPWP. Indonesia or abroad?",
        "I tempi di apertura della PT PMA cambiano. Sei in Indonesia o all’estero?",
        "Tempi diversi. In Indonesia o all'estero? Passiamo al NIB.",
        "Processing time varies in Indonesia and abroad.",
        "📜 Source: Time in Indonesia or abroad?",
    ],
)
def test_location_text_cannot_confirm_another_subject(answer):
    h = EMPLOYER + _pair("tempi", answer)
    assert dialogue.resolve_turn(CHANGE, h) == (None, CHANGE)


@pytest.mark.parametrize(
    "answer",
    [
        "Processing time for a student visa varies. Are you in Indonesia or abroad?",
        "I tempi del visto turistico variano. Sei in Indonesia o all'estero?",
        "Waktu proses visa pelajar berbeda. Di Indonesia atau di luar negeri?",
        "Processing time for a work permit varies. Indonesia or abroad?",
        "The timeline for lease registration varies. Are you in Indonesia or abroad?",
    ],
)
def test_filing_question_cannot_validate_an_unrelated_permit_or_service(answer):
    h = _pair("How long does an investment KITAS take?", answer)
    for q in ("What is the total?", "And for work?"):
        assert dialogue.resolve_turn(q, h) == dialogue.resolve_turn(q, [])


@pytest.mark.parametrize("fragment", ["KITAS", "KITAP", "KITAS per un anno", "KITAS for 2 years"])
def test_a_permit_name_alone_does_not_authorize_a_quote(fragment):
    from backend.services.misc.pricing_intent import catalogue_query

    for prior in ([], INVESTOR):
        prompt, _ = dialogue.resolve_turn(TOTAL, prior)
        _, query = dialogue.resolve_turn(fragment, prior + _pair(TOTAL, prompt))
        assert query == fragment and not catalogue_query(query)


def test_only_a_local_employer_preserves_the_work_quote():
    opener = "Come si richiede il KITAS?"
    h = _pair(opener, dialogue.resolve_turn(opener, [])[0])
    _, request = dialogue.resolve_turn("lavoro", h)
    h += _pair("lavoro", dialogue.next_step(request, uncertain=True))
    local = h + _pair("azienda indonesiana", "Per il KITAS E23 conferma la posizione.")
    remote = h + _pair("da remoto", "Il KITAS E33G richiede una verifica.")
    prompt, _ = dialogue.resolve_turn(TOTAL, local)
    assert "KITAS di lavoro" in prompt and "rinnovo" in prompt
    _, lookup = dialogue.resolve_turn("rinnovo", local + _pair(TOTAL, prompt))
    assert "KITAS di lavoro" in lookup and "rinnovo" in lookup
    assert dialogue.resolve_turn(TOTAL, remote) == dialogue.resolve_turn(TOTAL, [])


@pytest.mark.parametrize(
    "question,reply",
    [
        (
            "How long does an investment KITAS take?",
            "Processing time for a work KITAS varies. Are you in Indonesia or abroad?",
        ),
        ("KITAS di lavoro", "I tempi del KITAS da investitore dipendono dalla domanda."),
        ("KITAS investor", "Waktu proses KITAS kerja berbeda."),
        ("Investor KITAS", "Student KITAS processing time varies."),
        ("Work KITAS", "For the **family KITAS**, please check with the sponsor."),
        ("KITAS lavoro", "Per il KITAS per pensione, verifichiamo la durata."),
        ("KITAS kerja", "KITAS kerja jarak jauh."),
        ("KITAS di lavoro", "Il KITAS - investitore ha requisiti diversi."),
    ],
)
def test_explicitly_different_permit_overrides_generic_kitas_confirmation(question, reply):
    history = _pair(question, reply)
    assert dialogue.resolve_turn("What is the total?", history) == dialogue.resolve_turn(
        "What is the total?", []
    )
    for fragment in ("And for work?", "documenti", "tempi"):
        assert dialogue.resolve_turn(fragment, history) == (None, fragment)


def test_a_menu_cannot_restore_the_previous_permit_after_an_explicit_switch():
    menu = dialogue.resolve_turn("Come si richiede il KITAS?", [])[0]
    history = _pair("Come si richiede il KITAS?", menu) + _pair(
        "investimento", "Il KITAS di lavoro richiede una verifica."
    )
    assert dialogue.resolve_turn("Quanto tempo ci vuole?", history) == (
        None,
        "Quanto tempo ci vuole?",
    )


@pytest.mark.parametrize(
    "question,product,variant",
    [
        ("how much is the investor KITAS for a renewal?", "Investor KITAS", "Extend"),
        ("HOW MUCH IS A WORKING KITAS FOR A RENEWAL", "Working KITAS", "Extend"),
        (
            "Quanto costa il KITAS da investitore per una prima domanda dall'estero?",
            "Investor KITAS",
            "Offshore",
        ),
        (
            "Quanto costa KITAS lavoro   per una prima domanda dall’Indonesia!",
            "Working KITAS",
            "Onshore",
        ),
        ("berapa biaya kitas kerja untuk perpanjangan?", "Working KITAS", "Extend"),
        ("Berapa biaya KITAS investor dari luar Indonesia", "Investor KITAS", "Offshore"),
    ],
)
async def test_typed_route_restricts_both_catalogue_and_support(question, product, variant):
    from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build

    package, evidence = await build(question, AsyncMock(return_value={"results": []}))
    categories = package.pricing_block["results"]
    assert list(categories) == ["kitas_permits"]
    [name] = categories["kitas_permits"]
    assert name.startswith(product) and variant in name and name in evidence
    assert ("Investor KITAS" if product == "Working KITAS" else "Working KITAS") not in evidence


@pytest.mark.parametrize(
    "question,product",
    [
        ("How much is a work KITAS for one year?", "Working KITAS"),
        ("Quanto costa KITAS lavoro per 12 mesi?", "Working KITAS"),
        ("Quanto costa il KITAS da investitore per due anni?", "Investor KITAS"),
        ("Berapa biaya KITAS investor selama dua tahun?", "Investor KITAS"),
        ("How much is a work KITAS for 13 months?", None),
        ("Quanto costa KITAS investimento per un anno?", None),
    ],
)
async def test_explicit_term_keeps_only_matching_official_validity(question, product):
    from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build

    package, evidence = await build(question, AsyncMock(return_value={"results": []}))
    if not product:
        assert package.pricing_block is None and not evidence
        return
    results = package.pricing_block["results"]
    assert list(results) == ["kitas_permits"]
    assert product in evidence and all(k.startswith(product) for k in results["kitas_permits"])
    if product == "Working KITAS":
        assert all(v.get("validity") == "1 year" for v in results["kitas_permits"].values())


def test_explicit_stage_and_new_role_override_the_earlier_quote_together():
    prompt, _ = dialogue.resolve_turn(TOTAL, INVESTOR)
    h = INVESTOR + _pair(TOTAL, prompt)
    q = "KITAS di lavoro per un rinnovo"
    assert dialogue.resolve_turn(q, h) == (None, f"Quanto costa {q}?")
    mixed = q + " o permesso famiglia?"
    assert dialogue.resolve_turn(mixed, h) == (None, mixed)


def test_user_typed_timeline_matches_the_generated_form_without_losing_case_or_qualifiers():
    q = "how long does an investment kitas take"
    assert dialogue.resolve_turn(q, []) == (None, q)
    for text, expected in [(q, True), (q + " if I also work remotely", False)]:
        ask, _ = dialogue.resolve_turn("What is the total?", _pair(text, "Investor KITAS E28A."))
        assert ("investor KITAS" in ask) == expected
