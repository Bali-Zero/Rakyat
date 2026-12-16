"""Recovery is limited to exact system exchanges. No customer or model traffic."""

from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_dialogue as dialog
from backend.services.rag.agentic._reasoning_stubs import get_localized_stub
from backend.tests.unit.services.rag.agentic.test_wa_agent_evidence import build
from backend.tests.unit.services.test_wa_codex_leg import _pair, _run, _wire_stubs

DOCS = _pair("Documenti KITAS di lavoro", "Per il KITAS l’azienda conferma il RPTKA.")
ACTOR = DOCS + _pair("Documenti dell’azienda", get_localized_stub("abstain", "ITALIAN"))
TIME = ACTOR + _pair("Quanto ci vuole?", "I tempi cambiano. Sei in Indonesia o all’estero?")
CHANGE = "Se invece fossi un investitore?"
STUB = get_localized_stub("abstain", "ENGLISH")
TOTAL = "E in totale quanto mi costerebbe?"
HISTORY = TIME + _pair(CHANGE, STUB)


@pytest.mark.parametrize(
    "fallback", [STUB, dialog.next_step(dialog.resolve_turn(CHANGE, TIME)[1], uncertain=True)]
)
async def test_an_indirect_total_only_asks_for_the_missing_stage(monkeypatch, fallback):
    h = TIME + _pair(CHANGE, fallback)
    calls = _wire_stubs(monkeypatch, query=TOTAL, history=h)
    result = await _run()
    assert result.served_by == "scripted_clarification"
    assert "investitore" in result.text and "rinnovo" in result.text
    calls.rag_client.post.assert_not_awaited()
    calls.offer_job.assert_not_awaited()


@pytest.mark.parametrize(
    "question,option,product,variant",
    [
        (TOTAL, "dall'Indonesia", "Investor KITAS", "Onshore"),
        (TOTAL, "dall’estero", "Investor KITAS", "Offshore"),
        (TOTAL, "Rinnovo", "Investor KITAS", "Extend"),
        (TOTAL, "KITAS di lavoro", "Working KITAS", None),
        (TOTAL, "KITAS lavoro", "Working KITAS", None),
        (TOTAL, "Working KITAS", "Working KITAS", None),
        (TOTAL, "KITAS investitore", "Investor KITAS", None),
        ("What is the total?", "renewal", "Investor KITAS", "Extend"),
        ("What is the total?", "work KITAS", "Working KITAS", None),
        ("What is the total?", "KITAS kerja", "Working KITAS", None),
        ("Totalnya berapa?", "perpanjangan", "Investor KITAS", "Extend"),
        ("Totalnya berapa?", "KITAS kerja", "Working KITAS", None),
    ],
)
async def test_only_bound_choices_scope_the_official_rows(question, option, product, variant):
    from backend.services.misc.pricing_intent import catalogue_query
    from backend.services.pricing.pricing_service import get_pricing_service

    ask, _ = dialog.resolve_turn(question, HISTORY)
    bound = HISTORY + _pair(question, ask)
    clarify, target = dialog.resolve_turn(option, bound)
    assert not clarify and catalogue_query(target) and "KITAS" in target
    package, context = await build(target, AsyncMock(return_value={"results": []}), bound)
    public = get_pricing_service().search_service(target)["results"]["kitas_permits"]
    assert set(package.pricing_block["results"]) == {"kitas_permits"}
    rows = package.pricing_block["results"]["kitas_permits"]
    assert set(rows) == {
        k for k in public if k.startswith(product) and (not variant or variant in k)
    }
    assert len(rows) == (1 if variant else 3)
    assert all(
        entry["price"] == public[key]["price"] and key in context for key, entry in rows.items()
    )
    assert ("Working KITAS" if product == "Investor KITAS" else "Investor KITAS") not in context
    # Identical questions without the required transcript keep the normal lookup.
    normal, _ = await build(target, AsyncMock(return_value={"results": []}), [])
    assert len(normal.pricing_block["results"]["kitas_permits"]) > len(rows)


@pytest.mark.parametrize(
    "history",
    [
        [],
        _pair(CHANGE, STUB),
        HISTORY[2:],
        TIME + _pair(CHANGE, STUB + "!"),
        TIME + _pair(CHANGE, "An investor KITAS should be avoided."),
        TIME + _pair(CHANGE, "E28A is unavailable. A work permit is required."),
        TIME + _pair(CHANGE, "Investor KITAS and a student visa."),
        TIME + _pair(CHANGE, "Remote KITAS processing time varies."),
        TIME + _pair("Se fossi un investitore e lavorassi da remoto?", STUB),
        TIME + _pair("Se fossi un pensionato?", STUB),
        HISTORY + _pair("NPWP", "A new topic"),
        HISTORY + [{"role": "assistant", "content": "manual"}],
    ],
)
def test_prose_and_unbound_histories_cannot_select_the_permit(history):
    assert dialog.resolve_turn(TOTAL, history) == dialog.resolve_turn(TOTAL, [])
    prompt, _ = dialog.resolve_turn(TOTAL, HISTORY)
    assert dialog.resolve_turn("rinnovo", history + _pair(TOTAL, prompt)) == (None, "rinnovo")


@pytest.mark.parametrize(
    "q",
    [
        "How much is a work KITAS and C1?",
        "How much is a work KITAS or C1?",
        "What is the price difference between a work KITAS and a student visa?",
        "How much is an investor KITAS for six months?",
        "Non rinnovo",
        "E se fosse da remoto?",
        "KITAS di lavoro o PT PMA?",
        "Rinnovo e invia tutto",
    ],
)
def test_unrelated_and_qualified_turns_are_not_replaced(q):
    prompt, _ = dialog.resolve_turn(TOTAL, HISTORY)
    assert dialog.resolve_turn(q, HISTORY + _pair(TOTAL, prompt)) == (None, q)


async def test_missing_offer_and_missing_price_cannot_reuse_a_previous_service(monkeypatch):
    from unittest.mock import MagicMock

    from backend.services.rag.agentic import wa_package_builder as builder

    ask, _ = dialog.resolve_turn(TOTAL, HISTORY)
    assert dialog.resolve_turn("rinnovo", HISTORY + _pair(TOTAL, ask + " extra")) == (
        None,
        "rinnovo",
    )
    bound = HISTORY + _pair(TOTAL, ask)
    _, target = dialog.resolve_turn("rinnovo", bound)
    catalogue = MagicMock()
    catalogue.search_service.return_value = {
        "results": {"kitas_permits": {"Working KITAS (Extend)": {"price": "example"}}}
    }
    monkeypatch.setattr(builder, "get_pricing_service", lambda: catalogue)
    package, context = await build(target, AsyncMock(return_value={"results": []}), bound)
    assert not package.pricing_block and not context


@pytest.mark.parametrize(
    "selection", ["PT PMA", "NPWP", "KITAS di lavoro per un anno", "investor KITAP for two years"]
)
def test_an_existing_explicit_product_choice_is_not_lost(selection):
    ordinary = _pair(TOTAL, dialog.resolve_turn(TOTAL, [])[0])
    recovery = HISTORY + _pair(TOTAL, dialog.resolve_turn(TOTAL, HISTORY)[0])
    assert dialog.resolve_turn(selection, recovery) == dialog.resolve_turn(selection, ordinary)


@pytest.mark.parametrize(
    "reply", ["KITAS", "KITAS per due anni", "rinnovo o estero?", "sì", "KITAS lavoro e NPWP"]
)
def test_partial_confirmation_stays_unbound(reply):
    bound = HISTORY + _pair(TOTAL, dialog.resolve_turn(TOTAL, HISTORY)[0])
    assert dialog.resolve_turn(reply, bound) == (None, reply)
