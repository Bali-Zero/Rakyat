"""A follow-up may narrow the lookup, never rewrite the user turn."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
from backend.services.rag.agentic._support_signal import support_inputs_from_wire
from backend.services.rag.agentic.wa_package_builder import retrieval_query


def _exchange(question, answer):
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


@pytest.mark.parametrize(
    "answer",
    [
        "Il KITAS può riguardare una PT PMA. Quale KITAS vuoi, lavoro o investimento?",
        "Per il KITAS: CV, RPTKA, lettera dalla PT PMA, NIB. Quale KITAS ti interessa?",
        "For a KITAS you may have a sponsor. Is it for work or investment?",
        "Untuk KITAS, tujuannya kerja atau investasi?",
    ],
)
def test_an_assistant_menu_is_not_a_customer_topic_switch(answer):
    query = "E quali documenti servono?"
    assert (
        retrieval_query(query, _exchange("Come si richiede il KITAS?", answer)) == f"KITAS {query}"
    )


async def _build(query, history):
    search = AsyncMock(return_value={"results": []})
    curated = AsyncMock(return_value="")
    core = SimpleNamespace(
        retriever=SimpleNamespace(hybrid_search=search), curated_qa_grounding_block=curated
    )
    request = WaPackageBuildRequest(query=query, history=history, thread_epoch=1, dlp=True)
    response = await build_wa_package(request, SimpleNamespace(core=core))
    assert response.package_wire
    package = json.loads(response.package_wire)
    assert package["history"][-1] == {"role": "user", "content": query}
    assert support_inputs_from_wire(response.package_wire) == (query, "")
    assert package["pricing_block"] is None
    assert package["evidence_inputs"]["abstain"] is True
    lookup, metadata = curated.await_args.args
    assert metadata == {"domain": package["evidence_inputs"]["domain"]}
    assert {c.kwargs["query"] for c in search.await_args_list} == {lookup}
    return lookup, {c.kwargs["collection_override"] for c in search.await_args_list}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query", ["E quali documenti servono?", "How long does that take?", "Syaratnya apa?"]
)
@pytest.mark.parametrize(
    "topic,expected",
    [
        ("KITAS", "visa_oracle"),
        ("KITAP", "visa_oracle"),
        ("PT PMA", "kbli_2025_final"),
        ("NPWP", "nuzantara_general_hybrid"),
        ("E33G", "visa_oracle"),
        ("E28A", "visa_oracle"),
    ],
)
async def test_same_words_use_the_previous_subject_for_search_only(query, topic, expected):
    history = _exchange(f"Tell me about {topic} private-marker", f"We can discuss {topic}.")
    lookup, collections = await _build(query, history)
    assert lookup == f"{topic} {query}"
    assert expected in collections
    assert "training_conversations_hybrid" not in collections


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "history",
    [
        [],
        [{"role": "assistant", "content": "KITAS"}],
        _exchange("KITAS", "PT PMA"),
        _exchange("KITAS or PT PMA?", "KITAS"),
        _exchange("KITAS or C1?", "KITAS"),
        _exchange("KITAS", "Bukan KITAS"),
        _exchange("KITAS", "KITAS oppure C1"),
        _exchange("KITAS, PT PMA", "KITAS"),
        _exchange("KITAS", "KITAS or KITAP?"),
        _exchange("KITAS", "KITAS") + [{"role": "user", "content": "Another issue"}],
        _exchange("No topic", "KITAS"),
        _exchange("KITAS", "No topic"),
        _exchange("KBLI 12345", "KBLI 12345"),
        _exchange("KITAS", "KITAS") + _exchange("Thanks", "Welcome"),
    ],
)
async def test_no_guess_from_mixed_missing_or_older_subjects(history):
    query = "E quali documenti servono?"
    lookup, collections = await _build(query, history)
    assert lookup == query
    assert "training_conversations_hybrid" in collections


@pytest.mark.parametrize(
    "query",
    [
        "Quanto costa?",
        "How much?",
        "Berapa biayanya?",
        "Talk to a human",
        "Grazie",
        "What documents do I need? Also, fees?",
    ],
)
def test_no_inference_for_other_intents(query):
    assert retrieval_query(query, _exchange("KITAS", "KITAS")) == query


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "E quali documenti servono per la PT PMA?",
        "How long does that take for NPWP?",
        "Syaratnya apa untuk KITAP?",
    ],
)
async def test_new_subject_wins(query):
    lookup, _ = await _build(query, _exchange("KITAS", "KITAS"))
    assert lookup == query
