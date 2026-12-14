"""A follow-up may narrow the lookup, never rewrite the user turn."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
from backend.services.integrations.wa_dialogue import resolve_turn
from backend.services.rag.agentic._support_signal import support_inputs_from_wire
from backend.services.rag.agentic.wa_package_builder import retrieval_query


def _exchange(question, answer):
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


@pytest.mark.parametrize(
    "reply",
    [
        "Per il KITAS di lavoro si parla di RPTKA, CV e NIB. Per l’Investor KITAS servono invece "
        "i documenti della PT PMA. Quale KITAS vuoi: lavoro, investimento, coniuge o pensione? "
        "Fonte: regolamento No. 11/2024.",
        "Per il KITAS investitore occorrono invece i documenti della PT PMA.",
        "Per il KITAS sono richiesti invece gli allegati della PT PMA.",
    ],
)
def test_contrasting_kitas_paperwork_retains_subject_through_choice(reply):
    q = "E quali documenti servono?"
    history = _exchange("Come si richiede il KITAS?", reply)
    assert retrieval_query(q, history) == f"KITAS {q}"
    clarification, _ = resolve_turn(q, history)
    assert clarification and "KITAS" in clarification and "documenti" in clarification
    prompt, resolved = resolve_turn("lavoro", history + _exchange(q, clarification))
    assert prompt is None and "lavoro" in resolved and "documenti" in resolved
    assert "PT PMA" not in resolved


@pytest.mark.parametrize(
    "reply",
    [
        "Per il KITAS abbiamo finito. Parliamo invece dei documenti della PT PMA.",
        "Per il KITAS servono invece i documenti. Passiamo alla PT PMA.",
        "Per il KITAS servono invece i documenti. Vuoi parlare del KITAS o della PT PMA?",
        "Per il KITAS non servono invece i documenti della PT PMA.",
        "Prima il KITAS. Per il resto servono invece i documenti della PT PMA.",
    ],
)
def test_paperwork_exception_cannot_erase_a_product_switch(reply):
    q = "E quali documenti servono?"
    history = _exchange("Come si richiede il KITAS?", reply)
    assert retrieval_query(q, history) == q
    assert resolve_turn(q, history) == (None, q)


@pytest.mark.parametrize(
    "prior",
    [
        "Mi serve il KITAS ma non ho ancora uno sponsor",
        "Non ho uno sponsor per il KITAS",
        "Ho bisogno del KITAS ma non ho ancora i documenti.",
        "I need a KITAS but don't have a sponsor.",
        "Saya butuh KITAS tapi tidak punya sponsor.",
        "Posso chiedere il KITAS senza sponsor?",
        "I have no sponsor yet. Can I get a KITAS?",
        "Saya mau KITAS tapi belum punya sponsor, tidak apa-apa?",
    ],
)
def test_negating_a_constraint_does_not_reject_the_service(prior):
    history = _exchange(prior, "Il KITAS dipende dalla situazione.")
    assert retrieval_query("Quali documenti servono?", history).startswith("KITAS ")


@pytest.mark.parametrize(
    "answer",
    [
        "Per il KITAS verifica NIB e OSS.",
        "Per il KITAS: passaporto o documento di viaggio.",
        "Per il KITAS verifica i documenti della società, tra cui NPWP e NIB.",
        "For a KITAS, prepare a passport or travel document.",
        "Dokumen KITAS mencakup NIB atau NPWP.",
        "For the KITAS, here is the sponsor paperwork: NIB, OSS and NPWP.",
        "Per il KITAS: CV, NIB o NPWP. Fonte: Regolamento No. 11/2024.",
        "Il KITAS dipende dal motivo: lavoro, investimento, coniuge o pensione? Fonte: No. 11/2024.",
    ],
)
def test_document_choices_are_not_changes_of_service(answer):
    history = _exchange("Come si richiede il KITAS?", answer)
    followup = "E quali documenti servono?"
    assert retrieval_query(followup, history) == f"KITAS {followup}"
    assert "KITAS" in resolve_turn(followup, history)[0]


@pytest.mark.parametrize(
    "user,reply",
    [
        ("Non voglio un KITAS", "KITAS"),
        ("Non ho bisogno del KITAS", "Va bene, niente KITAS. Come posso aiutarti?"),
        ("Il KITAS? Non mi serve.", "Il KITAS non ti serve."),
        ("Il KITAS non mi interessa", "KITAS"),
        ("I am not interested in a KITAS", "KITAS"),
        ("I'm not looking for a KITAS", "KITAS"),
        ("I don't need a KITAS or any documents", "KITAS"),
        ("Saya tidak membutuhkan KITAS", "Baik, Anda tidak membutuhkan KITAS. Ada lagi?"),
        ("Saya tidak memerlukan KITAS", "KITAS"),
        ("KITAS", "Ti servono i documenti per il KITAS, oppure per l'NPWP?"),
        ("KITAS", "Do you need documents for the KITAS, or for an NPWP?"),
        ("Il KITAS non mi serve", "KITAS"),
        ("I don't need a KITAS", "KITAS"),
        ("Saya tidak mau KITAS", "KITAS"),
        ("KITAS", "Passiamo dal KITAS alla PT PMA."),
        ("KITAS", "KITAS e PT PMA sono due pratiche distinte."),
        ("KITAS", "Do you need a KITAS or a PT PMA?"),
        ("KITAS", "Which documents, KITAS or NPWP?"),
        ("KITAS", "Per il KITAS o per la PT PMA servono i documenti?"),
        ("KITAS", "Ganti topik dari KITAS ke NPWP."),
        ("KITAS", "No, non hai bisogno del KITAS: basta il passaporto oppure il visto on arrival."),
        ("KITAS", "Il KITAS non è necessario, basta il documento o il passaporto."),
        ("KITAS", "A KITAS isn't required. A passport or travel document is enough."),
        ("KITAS", "KITAS tidak diperlukan. Paspor atau dokumen perjalanan saja."),
        ("KITAS", "Ti servono i documenti per il KITAS oppure vuoi prima aprire la PT PMA?"),
        ("KITAS", "KITAS: lavoro o pensione? Oppure vuoi cambiare servizio?"),
    ],
)
def test_actual_rejections_and_service_changes_win(user, reply):
    history = _exchange(user, reply)
    q = "E quali documenti servono?"
    assert retrieval_query(q, history) == q
    assert resolve_turn(q, history) == (None, q)


@pytest.mark.parametrize("other", ["altro", "other", "lainnya"])
def test_other_keeps_subject_without_inventing_a_category(other):
    opening = "Come si richiede il KITAS?"
    prompt = resolve_turn(opening, [])[0]
    history = _exchange(opening, prompt)
    clarify, _ = resolve_turn(other, history)
    history += _exchange(other, clarify)
    q = "E quali documenti servono?"
    assert retrieval_query(q, history) == f"KITAS {q}"
    assert "KITAS" in resolve_turn(q, history)[0]
    assert "lavoro" in resolve_turn("per il lavoro", history)[1]
    switched = "Quali documenti servono per il KITAP?"
    assert resolve_turn(switched, history) == (None, switched)


@pytest.mark.parametrize(
    "reply",
    [
        "Passiamo dal KITAS alla PT PMA.",
        "Passiamo dal KITAS all'E33G.",
        "A KITAS isn't required.",
        "KITAS tidak diperlukan.",
        "Il KITAS non è necessario.",
        "Documenti per il KITAS oppure vuoi prima aprire una PT PMA?",
    ],
)
def test_switch_also_wins_after_a_specific_purpose_was_selected(reply):
    opening = "Come si richiede il KITAS?"
    prompt = resolve_turn(opening, [])[0]
    history = _exchange(opening, prompt) + _exchange("lavoro", reply)
    q = "E quali documenti servono?"
    assert resolve_turn(q, history) == (None, q)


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
