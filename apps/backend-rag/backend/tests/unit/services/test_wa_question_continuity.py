"""The document-to-timeline conversation must stay localized and grounded."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.integrations import wa_dialogue as dialog
from backend.services.integrations.wa_finalize import finalize_wa_answer
from backend.services.rag.agentic._reasoning_stubs import get_localized_stub
from backend.tests.unit.services.test_wa_codex_leg import _pair

OPEN = "Documenti KITAS di lavoro"
ROLE = "Documenti dell’azienda"
REPLY = "Per il KITAS di lavoro l’azienda presenta il NIB e il RPTKA."
TIMING = "Quanto ci vuole?"
LOCATION = "I tempi dipendono dalla procedura. Sei in Indonesia o all’estero?"
SHIFT = "Se invece fossi un investitore?"
IT = "Quanto tempo ci vuole per ottenere il KITAS per investimento?"


@pytest.mark.parametrize(
    "opening,role,timing,reply,change,expected",
    [
        (OPEN, ROLE, TIMING, LOCATION, SHIFT, IT),
        (
            "Che documenti occorrono per il KITAS di lavoro?",
            "E quelli del dipendente?",
            "E quanto tempo ci vuole?",
            "I tempi dipendono dal RPTKA.",
            "E se fossi investitore?",
            IT,
        ),
        (
            "Work KITAS documents",
            "Documents from my employer",
            "How long does it take?",
            "Processing time varies. Are you in Indonesia or abroad?",
            "What if I were an investor?",
            "How long does an investment KITAS take?",
        ),
        (
            "Dokumen KITAS kerja",
            "Dokumen dari perusahaan",
            "Berapa lama?",
            "Waktu proses berbeda. Di Indonesia atau di luar negeri?",
            "Kalau saya investor?",
            "Berapa lama proses KITAS investasi?",
        ),
    ],
)
def test_ledger_replays_the_question_even_when_employer_sources_were_insufficient(
    opening, role, timing, reply, change, expected
):
    from backend.services.rag.agentic.query_planner import QueryPlanner
    from backend.services.rag.agentic.wa_tool_planner import planning_input

    history = _pair(opening, REPLY)
    for query, answer in [
        (role, get_localized_stub("abstain", "ITALIAN")),
        (timing, reply),
        (change, ""),
    ]:
        prompt, lookup = dialog.resolve_turn(query, history)
        assert prompt is None and "KITAS" in lookup
        assert planning_input(lookup, history, QueryPlanner().plan(lookup)) is None
        history += _pair(query, answer)
    assert lookup == expected


@pytest.mark.parametrize(
    "answer",
    [
        "Processing time for a student visa varies. Are you in Indonesia or abroad?",
        "Remote KITAS processing time varies.",
        "KITAS digital nomad.",
        "Tourist KITAS",
        "The timeline for a new service depends on location.",
        "Passiamo al NIB e al RPTKA.",
        "Processing time for a lease varies. Indonesia or abroad?",
        "📜 Source: KITAS di lavoro",
    ],
)
def test_an_unconfirmed_timeline_does_not_bind_a_new_scenario(answer):
    h = (
        _pair(OPEN, REPLY)
        + _pair(ROLE, "Il datore di lavoro prepara il RPTKA.")
        + _pair(TIMING, answer)
    )
    assert dialog.resolve_turn(SHIFT, h) == (None, SHIFT)


@pytest.mark.parametrize(
    "query",
    [
        "Se fossi investitore e dipendente?",
        "E se fossi un investitore da remoto?",
        "What if I were an investor? Contact me.",
        "E se fossi un investitore, quanto costa?",
        "Kalau saya investor di luar negeri?",
        "Non sono investitore",
    ],
)
def test_full_qualifiers_stay_with_the_model(query):
    assert dialog.resolve_turn(query, _pair(OPEN, REPLY)) == (None, query)


@pytest.mark.asyncio
async def test_visa_search_and_judge_receive_the_same_question():
    from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire

    history = (
        _pair(OPEN, REPLY)
        + _pair(ROLE, "Il datore di lavoro presenta il RPTKA.")
        + _pair(TIMING, LOCATION)
    )
    _, lookup = dialog.resolve_turn(SHIFT, history)
    assert lookup == IT
    search = AsyncMock(return_value={"results": []})
    core = SimpleNamespace(
        retriever=SimpleNamespace(hybrid_search=search),
        curated_qa_grounding_block=AsyncMock(return_value=""),
    )
    planner = AsyncMock()
    request = WaPackageBuildRequest(
        query=lookup, history=history, thread_epoch=1, dlp=True, conversation_style="client"
    )
    response = await build_wa_package(request, SimpleNamespace(core=core), True, planner)
    assert support_inputs_from_wire(response.package_wire) == (lookup, "")
    assert all(c.kwargs["query"] == lookup for c in search.await_args_list)
    assert "visa_oracle" in {c.kwargs["collection_override"] for c in search.await_args_list}
    planner.chat_async.assert_not_awaited()


@pytest.mark.parametrize(
    "query,language",
    [
        (SHIFT, "ITALIAN"),
        ("Kalau saya investor?", "INDONESIAN"),
        ("What if I were an investor?", "ENGLISH"),
    ],
)
async def test_fallback_uses_the_language_even_if_the_history_has_expired(query, language):
    assert dialog.resolve_turn(query, []) == (None, query)
    result = await finalize_wa_answer(
        data={"abstain": True, "answer": ""},
        query=query,
        thread_id=1,
        tell_a_human=AsyncMock(),
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert result.text == get_localized_stub("abstain", language)
