"""A price question requires a user-selected service and matching official evidence."""

from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_dialogue as dialogue
from backend.services.rag.agentic._reasoning_stubs import get_localized_stub
from backend.tests.unit.services.test_wa_codex_leg import _pair, _run, _wire_stubs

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


@pytest.mark.parametrize(
    "applicant,answer",
    [
        ("Investor KITAS", "Remote KITAS processing time varies."),
        ("Investor KITAS", "The work KITAS takes time."),
        (
            "How long does an investment KITAS take?",
            "Processing time for a student visa varies. Are you in Indonesia or abroad?",
        ),
        ("KITAS investimento", "KITAS di lavoro. Verifica il contratto."),
        ("KITAS investor", "Waktu proses KITAS kerja berbeda."),
        ("KITAS lavoro", "KITAS per investimento."),
        ("KITAS lavoro", "Rental application. 📜 Source: KITAS di lavoro"),
        ("work KITAS", "Digital nomad KITAS. Also a working KITAS."),
        ("Investor KITAS", "Investor KITAS or an unknown permit?"),
        ("Investor KITAS", "Investor KITAS or work?"),
        ("KITAS investitore", "KITAS da investitore oppure lavoro?"),
        ("KITAS investor", "KITAS investor atau keluarga?"),
        ("Investor KITAS", "The company registration needs NPWP, not the E28A."),
        ("Investor KITAS", "An investor KITAS and a work KITAS are different."),
        ("Work KITAS", "Remote work KITAS."),
        ("Investor KITAS", "A new subtype KITAS E28A."),
        ("work KITAS", "Not a working KITAS."),
        ("Compare work and investor KITAS", "Investor KITAS."),
        ("Could you help?", "Investor KITAS."),
        ("Investor KITAS", "KITAS"),
        ("Work KITAS", "RPTKA"),
    ],
)
def test_an_assistant_cannot_select_a_product(applicant, answer):
    history = _pair(applicant, answer)
    assert dialogue.resolve_turn(TOTAL, history) == dialogue.resolve_turn(TOTAL, [])


def test_only_a_matching_system_fallback_can_preserve_a_customer_selected_product():
    _, q = dialogue.resolve_turn(CHANGE, TIMING)
    answer = dialogue.next_step(q, uncertain=True)
    assert answer
    ask, _ = dialogue.resolve_turn(TOTAL, TIMING + _pair(CHANGE, answer))
    assert "investitore" in ask
    for h in (
        _pair(CHANGE, answer),
        TIMING + _pair(CHANGE, answer) + [{"role": "assistant", "content": answer}],
    ):
        assert dialogue.resolve_turn(TOTAL, h) == dialogue.resolve_turn(TOTAL, [])


def test_no_unrelated_price_evidence_or_change_to_a_mixed_question():
    block = {"results": {"kitas_permits": {"Working KITAS (Extend)": {"price": "fixture"}}}}
    assert dialogue.quote_evidence("How much is the investor KITAS for a renewal?", block) is None
    for question in (
        "Quanto costa KITAS lavoro o investimento?",
        "Quanto costa il KITAP?",
        "How much is a work KITAS and PT PMA?",
    ):
        assert dialogue.quote_evidence(question, block) is block


@pytest.mark.parametrize(
    "query,expected",
    [
        ("How much is a work KITAS for six months?", None),
        ("How much does a work KITAS cost for six months?", None),
        ("Price for a work KITAS for 6 months?", None),
        ("Could you check a work KITAS for half a year and tell me the price?", None),
        ("Hi, how much is an investor KITAS for renewal?", "(Extend)"),
        ("What is the price of an investor KITAS for renewal?", "(Extend)"),
        ("Quanto costa il KITAS di lavoro per un anno e mezzo?", None),
        ("How much is a work KITAS for a year?", "Working KITAS"),
        ("How much is an investor KITAS for renewal?", "(Extend)"),
        ("How much is an investor KITAS for four years?", None),
        ("How much is a work KITAS for a trial period?", None),
        ("How much is an investor KITAS under a special procedure?", None),
        ("Quanto costa il KITAS da investitore per sei mesi?", None),
        ("Quanto costa un KITAS di lavoro per una proroga speciale?", None),
        ("Berapa biaya KITAS kerja selama enam bulan?", None),
        ("Berapa biaya KITAS investor untuk tahap khusus?", None),
    ],
)
async def test_explicit_unmatched_stage_or_term_cannot_restore_the_whole_catalogue(query, expected):
    from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build

    package, evidence = await build(query, AsyncMock(return_value={"results": []}))
    if expected is None:
        assert package.pricing_block is None
        assert not evidence and not [c for c in package.chunks if c["collection"] == "pricing"]
        return
    assert set(package.pricing_block["results"]) == {"kitas_permits"}
    rows = package.pricing_block["results"]["kitas_permits"]
    assert rows and all(expected in name for name in rows)
    assert expected in evidence and "Freelance" not in evidence


@pytest.mark.parametrize(
    "answer",
    [
        "Per il KITAS di lavoro non serve inviare nulla qui.",
        "The work KITAS is a stay permit. Do not send documents here.",
        "Per il KITAS di lavoro il datore prepara invece la documentazione aziendale.",
        "Untuk KITAS kerja, tidak perlu mengirim dokumen di sini.",
    ],
)
def test_paperwork_cautions_are_not_product_rejections(answer):
    prompt, _ = dialogue.resolve_turn(TOTAL, _pair("KITAS di lavoro", answer))
    assert "KITAS di lavoro" in prompt


@pytest.mark.parametrize(
    "answer",
    [
        "The work KITAS is not suitable.",
        "You do not qualify for the work KITAS.",
        "Per te non va bene il KITAS di lavoro.",
        "Il KITAS di lavoro non è necessario.",
        "Tidak perlu KITAS kerja.",
        "The work KITAS is different from a student visa.",
    ],
)
def test_negative_recommendation_cannot_trigger_a_quote(answer):
    assert dialogue.resolve_turn(TOTAL, _pair("KITAS di lavoro", answer)) == dialogue.resolve_turn(
        TOTAL, []
    )


def test_an_unavailable_duration_is_not_lost_in_a_later_stage_question():
    history = _pair(
        "How much is a work KITAS for 13 months?", get_localized_stub("abstain", "ENGLISH")
    )
    assert dialogue.resolve_turn(TOTAL, history) == dialogue.resolve_turn(TOTAL, [])


@pytest.mark.parametrize(
    "answer",
    [
        "E28A is unavailable. A work permit is required.",
        "An employment permit is required instead of E28A.",
        "E28A processing time varies.",
        "Investor KITAS is unavailable.",
        "The Investor KITAS was refused. You need a work permit.",
        "The Investor KITAS is ineligible for this applicant.",
        "Investor KITAS. Apply for a work permit.",
        "E28A non disponibile. Occorre un permesso di lavoro.",
        "Per il KITAS da investitore serve invece il visto di lavoro.",
        "KITAS investor. Anda memerlukan izin kerja.",
        "For the investor KITAS consider applying for a student visa.",
        "The investor KITAS application was rejected.",
        "The investor KITAS was declined.",
        "Consider a different route than the investor KITAS.",
        "The investor KITAS is not an option.",
        "Applicant holds an expired investor KITAS.",
        "Investor KITAS has been revoked.",
        "Investor KITAS or a new application?",
        "Remote KITAS E28A. Apply for a work permit.",
    ],
)
def test_a_code_or_contrary_recommendation_cannot_authorize_a_stage_reply(answer):
    total = "What is the total?"
    history = _pair("Investor KITAS", answer)
    generic = dialogue.resolve_turn(total, [])[0]
    ask, _ = dialogue.resolve_turn(total, history)
    assert ask == generic
    assert dialogue.resolve_turn("renewal", history + _pair(total, ask)) == (None, "renewal")


@pytest.mark.parametrize(
    "question",
    [
        "What is the price difference between a work KITAS and a student visa?",
        "How much is a work KITAS compared with a student visa?",
        "What is the fee difference between an investor KITAS and a work permit?",
        "Differenza di prezzo tra KITAS di lavoro e visto per studenti?",
        "Berapa biaya KITAS investor dan izin kerja?",
        "How much is a work KITAS versus a study permit?",
        "Price difference between a work KITAS and C1?",
        "How much is a work KITAS vs B211A?",
        "Berapa perbandingan biaya KITAS investor dan D12?",
        "Quanto costa un KITAS di lavoro rispetto al C1?",
    ],
)
def test_an_explicit_comparison_does_not_drop_the_existing_price_block(question):
    block = {"results": {"kitas_permits": {"Working KITAS (Extend)": {"price": "fixture"}}}}
    assert dialogue.quote_evidence(question, block) is block
    assert dialogue.resolve_turn(question, INVESTOR) == (None, question)


@pytest.mark.parametrize(
    "answer",
    [
        "Per il KITAS da investitore servono i documenti della PT PMA.",
        "Investor KITAS. Sponsor paperwork includes the NIB of the PT PMA.",
        "The investor KITAS is an investment visa.",
        "Il KITAS da investitore è un permesso di soggiorno.",
        "I tempi per il KITAS da investitore dipendono dalla domanda.",
        "I tempi del KITAS da investitore dipendono dalla procedura.",
        "Processing times for an investor KITAS depend on the application.",
        "Proses KITAS investor tergantung pada permohonan.",
        "The investor KITAS is a stay permit. Are you in Indonesia or abroad?",
    ],
)
def test_product_definition_and_sponsor_paperwork_can_affirm_a_selection(answer):
    h = _pair("Investor KITAS", answer)
    ask, _ = dialogue.resolve_turn(TOTAL, h)
    assert "investitore" in ask


@pytest.mark.parametrize(
    "query",
    [
        "How much does a work KITAS cost in total?",
        "How much is a work KITAS altogether?",
        "Quanto costa in tutto il KITAS di lavoro?",
        "Quanto costa il KITAS di lavoro in totale?",
    ],
)
async def test_explicit_total_is_not_an_unknown_application_stage(query):
    from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build

    package, evidence = await build(query, AsyncMock(return_value={"results": []}))
    assert package.pricing_block
    assert set(package.pricing_block["results"]) == {"kitas_permits"}
    assert "Working KITAS" in evidence and "Investor KITAS" not in evidence
