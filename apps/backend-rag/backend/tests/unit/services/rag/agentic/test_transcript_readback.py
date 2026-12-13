"""Only explicit readback can copy a user's recorded activity code."""

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import fast_answer as fa

REQUEST = "Back to our project. Which KBLI code did we select? Give only the number."
SUMMARY = "Recap my current project details including my selected KBLI code."
RECORD = "Project: Cedar\nKBLI: 56303\nThese are the details you supplied."
DETOUR = ["How do business registrations work?", "A different topic."]


def turns(*messages):
    return [
        {"role": "assistant" if i % 2 else "user", "content": message}
        for i, message in enumerate(messages)
    ]


@pytest.fixture
def route(monkeypatch):
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    vector = AsyncMock(return_value=json.dumps({"sources": [{"collection": "example"}]}))
    generate = AsyncMock(return_value="Normal response")
    lookup = AsyncMock()
    monkeypatch.setattr(fa, "complete_async", generate)
    monkeypatch.setattr(fa, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup))

    async def ask(history, query=REQUEST, **kwargs):
        return await fa.try_fast_answer(
            query=query,
            conversation_history=history,
            vector_tool=SimpleNamespace(execute=vector),
            start_time=time.time(),
            **kwargs,
        )

    return ask, vector, generate, lookup


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "history,query,expected",
    [
        (turns(SUMMARY, RECORD, *DETOUR), REQUEST, "56303"),
        (turns(SUMMARY, RECORD, "Tell me about permits.", "Permits vary."), REQUEST, "56303"),
        (
            turns(SUMMARY, RECORD, "Apa itu sarana umum?", "Sarana umum adalah fasilitas publik."),
            REQUEST,
            "56303",
        ),
        (
            turns(
                "Summarize my current project and chosen code.",
                "Project: Cedar. KBLI: 56303. These are the details you supplied.",
                *DETOUR,
            ),
            REQUEST,
            "56303",
        ),
        (
            turns(SUMMARY, RECORD, "Correction: I chose KBLI 01112 instead.", "OK"),
            REQUEST,
            "01112",
        ),
        (
            turns(
                "Riporta i dati del mio progetto e il codice attività.",
                "Codice KBLI: 01113\nQuesti dati provengono da te.",
                *DETOUR,
            ),
            REQUEST,
            "01113",
        ),
        (
            turns(
                "Riepiloga i dati aggiornati del progetto e il codice attività.",
                "**Località:** Denpasar\n**Codice KBLI:** 55110\nDati forniti da te.",
                *DETOUR,
            ),
            "What was the latest KBLI code we chose? Only the number.",
            "55110",
        ),
        (
            turns("Ho scelto il KBLI 01111.", "Ricevuto.", *DETOUR),
            "Quale codice KBLI ho scelto? Solo il numero.",
            "01111",
        ),
        (
            turns("Saya memilih KBLI 56101.", "Baik."),
            "Kode KBLI mana yang saya pilih? Hanya angkanya.",
            "56101",
        ),
    ],
)
async def test_copy_only_the_recorded_number(route, history, query, expected):
    ask, vector, generate, lookup = route
    result = await ask(history, query)
    assert result.answer == expected
    assert result.sources == result.tools_called == []
    assert result.model_used == "transcript_readback"
    assert result.total_tokens == 0
    vector.assert_not_awaited()
    generate.assert_not_awaited()
    lookup.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "history",
    [
        [],
        turns(SUMMARY, "KBLI: 56303"),
        turns("Recommend a KBLI code.", RECORD),
        turns(SUMMARY, RECORD + "\nThis is just a suggestion."),
        turns(SUMMARY, RECORD + "\nNot confirmed."),
        turns(SUMMARY, RECORD, "That is not my selection.", "OK"),
        turns(SUMMARY, RECORD + "\nKBLI: 56101"),
        turns(SUMMARY, RECORD + "\nAn alternative is 56101."),
        turns(SUMMARY, RECORD, "I withdraw my selection.", "Understood."),
        turns(SUMMARY, RECORD, "That was wrong. I changed my mind.", "OK"),
        turns(SUMMARY, RECORD, "Now another project.", "OK"),
        turns("I chose KBLI 56101.", "OK", SUMMARY, RECORD),
        turns(SUMMARY, RECORD + " " * 610 + "Correction: 56101"),
        turns(SUMMARY, RECORD, *DETOUR, *DETOUR, *DETOUR),
        turns("I did not select KBLI 56101.", "OK"),
        turns("I chose KBLI 56101 or 56303.", "OK"),
        turns(
            "I chose KBLI 56101.",
            "Would 56102 fit better?",
            "Yes, go with that.",
            "Updated to 56102.",
        ),
        turns("I chose KBLI 56101.", "Other options exist.", "Use the one you suggested.", "Done."),
        turns(
            SUMMARY, RECORD, "Other suggestions?", "What about 56301?", "OK do it.", "Now 56301."
        ),
        turns("Ho scelto KBLI 01111.", "Preferisci 01112?", "Sì, va bene.", "Aggiornato a 01112."),
        turns("Saya memilih KBLI 56101.", "Bagaimana dengan 56102?", "Ya.", "Diubah ke 56102."),
        turns(SUMMARY, RECORD, "Can we discuss a change?", "I have updated your activity."),
        turns(SUMMARY, RECORD, "Does that work?", "I suggest another option."),
        turns(SUMMARY, RECORD, "Can we discuss a revision?", "Let's review the KBLI."),
        turns(SUMMARY, RECORD, "Go with that.", "OK."),
        turns(SUMMARY, RECORD, "Yes, go with that?", "OK."),
        turns("I chose KBLI 56303.", "Did you mean 56101?"),
        turns("I chose KBLI 56101.", "Noted.", "Can we use the bar one?", "Sure, done."),
        turns(
            "Ho scelto il KBLI 01111.",
            "Ricevuto.",
            "Possiamo prendere quello del bar?",
            "Certo, fatto.",
        ),
        turns(
            "Saya memilih KBLI 56101.",
            "Baik.",
            "Bisa pakai yang untuk bar?",
            "Bisa, sudah dicatat.",
        ),
        turns(
            SUMMARY, RECORD, "Shall we take the bar classification?", "Sure, I've set that for you."
        ),
        turns(
            SUMMARY, RECORD, "Would the bar classification fit better?", "Why not?", "Great, noted."
        ),
        turns(SUMMARY, RECORD, "Actually, can we take the bar one?", "Sure."),
        turns(SUMMARY, RECORD, "What about the bar one then?", "Done."),
        turns(SUMMARY, RECORD, "Can we go with the other one?", "Done."),
        turns(SUMMARY, RECORD, "E se prendessimo quello del bar?", "Va bene, fatto."),
        turns(SUMMARY, RECORD, "What is the other category?", "Sure, done."),
        turns(SUMMARY, RECORD, "Explain the other one.", "Noted."),
        turns(SUMMARY, RECORD, "How do permits work? Use the bar one.", "OK"),
        turns(SUMMARY, RECORD, *DETOUR, *DETOUR),
        turns(SUMMARY, RECORD, "What is a licence?", "Done."),
        [{"role": "assistant", "content": RECORD}],
    ],
)
async def test_missing_or_uncertain_record_preserves_normal_processing(route, history):
    ask, vector, generate, _ = route
    assert (await ask(history)).answer == "Normal response"
    vector.assert_awaited_once()
    generate.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "Which KBLI code did we select?",
        "What is the risk level of our KBLI? Give only the number.",
        REQUEST + " Also tell me the fee.",
        "What is my phone number? Give only the number.",
        "Can you file my application using that code?",
    ],
)
async def test_other_requests_use_normal_path(route, query):
    ask, _, generate, _ = route
    result = await ask(turns(SUMMARY, RECORD), query)
    assert result.answer == "Normal response"
    generate.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs", [{"channel": "whatsapp"}, {"agent_role": "staff"}, {"profile": {"role": "team"}}]
)
async def test_ineligible_turn_does_not_shortcut(route, kwargs):
    ask, vector, generate, _ = route
    assert await ask(turns(SUMMARY, RECORD), **kwargs) is None
    vector.assert_not_awaited()
    generate.assert_not_awaited()
