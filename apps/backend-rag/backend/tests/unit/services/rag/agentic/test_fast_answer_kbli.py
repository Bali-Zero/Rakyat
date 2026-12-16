"""Regression cases for KBLI selection, bounded history and catalogue reporting."""

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.services.rag.agentic import fast_answer as fa


def _turns(*texts: str) -> list[dict]:
    return [{"role": "user", "content": text} for text in texts]


@pytest.mark.parametrize(
    "query,history,expected",
    [
        ("Il codice postale 80361 è in questa zona?", [], []),
        ("Ho 25000 euro.", [], []),
        ("How about KBLI 56303 in postal code 80361 for EUR 25000?", [], ["56303"]),
        ("How about KBLI 56303 and 56101?", [], ["56303", "56101"]),
        ("56101", [], ["56101"]),
        ("KBLI 00000?", [], ["00000"]),
        ("My KBLI is 56101. What is its title?", [], ["56101"]),
        ("What is code 56101?", [], ["56101"]),
        ("Is 56101 allowed for foreigners?", [], ["56101"]),
        ("Can foreigners own 100% of 56101?", [], ["56101"]),
        ("What is the risk level of 56101?", [], ["56101"]),
        ("Is 56101 under the Bali moratorium?", [], ["56101"]),
        ("Which licence does 56101 need?", [], ["56101"]),
        ("Requirements for 56101 in Bali", [], ["56101"]),
        ("Il 56101 è aperto agli stranieri?", [], ["56101"]),
        ("Posso aprire un ristorante con il 56101?", [], ["56101"]),
        ("Apakah 56101 terbuka untuk asing?", [], ["56101"]),
        ("Apakah 56101 risiko tinggi?", [], ["56101"]),
        ("Persyaratan 56101 untuk PMA", [], ["56101"]),
        ("56101 is open to PMA?", [], ["56101"]),
        ("Tell me about 56101 and 55130", [], ["56101", "55130"]),
        ("KBLI 56101 56303 55130", [], ["56101", "56303", "55130"]),
        ("Dimmi tutto su 55130.", [], ["55130"]),
        ("Our PT PMA has 12000 employees", [], []),
        ("PT PMA capital 10000 million", [], []),
        ("Can my PT PMA move to 80361?", [], []),
        ("My number is +62 81234 56789", [], []),
        ("Compare KBLI 56101 with the budget of 25000 dollars.", [], ["56101"]),
        ("Title of that code?", _turns("Ship to 80361"), []),
        (
            "Title of that code?",
            [
                {"role": "user", "content": "KBLI 56101"},
                {"role": "assistant", "content": "Maybe you mean 56303?"},
            ],
            ["56101"],
        ),
        ("Cos'è il codice 56101?", [], ["56101"]),
        ("Apa itu kode 56101?", [], ["56101"]),
        ("Is 56101 open to foreign investment?", [], ["56101"]),
        ("Can a PT PMA use 56101?", [], ["56101"]),
        ("Una PT PMA può usare 56101?", [], ["56101"]),
        ("Bolehkah PT PMA menggunakan 56101?", [], ["56101"]),
        ("What is ZIP code 80361?", [], []),
        ("What is ZIP-code 80361?", [], []),
        ("Il mio budget per la PT PMA è di 25000 euro.", [], []),
        ("Can a PT PMA use ZIP code 80361?", [], []),
        ("Phone number 08123 45678 for a PT PMA", [], []),
        ("Can a PT PMA with IDR 25000 use KBLI 56101?", [], ["56101"]),
        ("Per quel codice con budget 25000 euro?", _turns("KBLI 56101"), ["56101"]),
        ("Il nome di quel codice?", _turns("KBLI 56101", "E quel codice?"), ["56101"]),
        ("Non conosco il titolo di quel codice", _turns("KBLI 56101"), ["56101"]),
        ("KBLI 2025: 56303", [], ["56303"]),
        ("KBLI 2025 56101", [], ["56101"]),
        ("KBLI 56101 and 25000 euro", [], ["56101"]),
        ("Qual è quel codice postale?", _turns("KBLI 56101"), []),
        ("Title of that code?", _turns("KBLI 56101", "Please check the postal code"), []),
        ("Title of that code?", _turns("KBLI 56101", "No, ignore that code"), []),
        ("Usa il codice precedente con 56101.", _turns("KBLI 56303"), ["56101"]),
        ("Quel codice?", _turns("KBLI 56303", "Il codice precedente con 56101."), ["56101"]),
        ("Title of that code?", _turns("KBLI 56101", "List the latest activity code"), ["56101"]),
        ("Apa judul kode itu?", _turns("KBLI 56101"), ["56101"]),
        ("Title of that code?", _turns("KBLI 56303 and 56101"), []),
        ("Title of that code?", _turns("KBLI 56101", "Now let's discuss visas"), []),
        ("Title of that code?", _turns("KBLI 56101", "Forget that code"), []),
        ("Title of that code?", _turns("KBLI 56101", "Change topic to a new classification"), []),
        ("Title of that code?", _turns("KBLI 56101, updated to 56303"), []),
        ("Title of that code?", _turns("KBLI 56101 " + "x " * 310 + "Correction: KBLI 56303"), []),
        ("Title of that code?", _turns("Not KBLI 56303"), []),
        ("Title of that code?", [{"role": "assistant", "content": "KBLI 56101"}], []),
        ("Title of that code?", _turns("x" * 602 + " KBLI 56101"), []),
        (
            "Title of that code?",
            _turns("KBLI 56303", "one", "two", "three", "four", "five", "six"),
            [],
        ),
        ("Title of KBLI 56101?", _turns("KBLI 56303"), ["56101"]),
        (
            "Per questa attività, titolo ufficiale e prezzo per aprire la società?",
            _turns("PT PMA con codice KBLI 56303"),
            ["56303"],
        ),
        ("KBLI 56101 - 56303 – 55130", [], ["56101", "56303", "55130"]),
        ("KBLI 56101, 56303 55130 56303 62010", [], ["56101", "56303", "55130"]),
        ("KBLI 56101-56303 and IDR 20000", [], ["56101", "56303"]),
        ("Transfer 50000 to account 12345", [], []),
        ("Kode pos 81111. Apakah KBLI 55130 berlaku?", [], ["55130"]),
        ("Order ID 23456, invoice #12345. KBLI: 56101.", [], ["56101"]),
        ("KBLI 56101. Contact +62 81234 56789.", [], ["56101"]),
        ("Phone +62 81234-56789", [], []),
        ("Area 45000 m2 for 56101", [], ["56101"]),
        ("Title of that code?", _turns("Telephone 81234 in a PT PMA"), []),
        ("Title of that code?", _turns("PT PMA with 25000 EUR"), []),
        ("Title of that code?", _turns("PT PMA and postcode 80361"), []),
        ("Title of that code?", _turns("I noted 56303 yesterday"), []),
        ("Title of that code?", _turns("56101"), ["56101"]),
        ("Title of that code?", _turns("Can my PT PMA use 56101?"), ["56101"]),
        (
            "Title of that code?",
            _turns("KBLI 56101", "What about that code?", "Title of that code?"),
            [],
        ),
        ("1" * 4000, [], []),
        ("KBLI " + "56101 " * 600, [], ["56101"]),
    ],
)
def test_kbli_selection(query, history, expected):
    assert fa._resolve_kbli_codes(query, history) == expected


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(fa.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fa, "_backoff_until", 0.0)
    complete = AsyncMock(return_value="Synthetic answer")
    monkeypatch.setattr(fa, "complete_async", complete)
    return complete


async def _ask(query, history=None):
    search = AsyncMock(
        return_value=json.dumps({"content": "Synthetic", "sources": [{"collection": "test"}]})
    )
    result = await fa.try_fast_answer(
        query=query,
        conversation_history=history,
        vector_tool=SimpleNamespace(execute=search),
        start_time=time.time(),
    )
    assert result is not None
    search.assert_awaited_once_with(query=query)
    return result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    [
        "",
        None,
        "{}",
        "[]",
        "null",
        "Error: unavailable",
        "KBLI lookup failed",
        '{"error":"DATASET_UNAVAILABLE","found":false}',
        TimeoutError(),
    ],
)
async def test_failed_lookup_never_claims_a_catalogue_hit(fast, monkeypatch, outcome):
    execute = AsyncMock(side_effect=[outcome])
    monkeypatch.setattr(fa, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=execute))
    result = await _ask("KBLI 56101?")
    execute.assert_awaited_once_with(code="56101")
    assert result.tools_called == ["vector_search"]
    assert "KBLI CATALOGUE:\n" not in fast.await_args.args[0]


@pytest.mark.asyncio
async def test_canonical_miss_after_failure_still_informs_the_model(fast, monkeypatch):
    missing = '{"code":"00000","found":false,"reason":"CODE_NOT_IN_KBLI_2025_CANONICAL"}'
    execute = AsyncMock(side_effect=[TimeoutError(), missing])
    monkeypatch.setattr(fa, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=execute))
    result = await _ask("KBLI 56101, 00000?")
    assert result.tools_called == ["vector_search", "kbli_lookup"]
    assert "KBLI CATALOGUE:\n" + missing in fast.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,history,code,title",
    [
        (
            "Tornando al progetto, qual è il titolo ufficiale in indonesiano di quel codice? Usa soltanto il dato aggiornato.",
            _turns(
                "Il codice attività è KBLI 56303.",
                "Correzione: sostituisci il codice precedente con 56101.",
                "Summarize the project. Include only the latest activity code.",
            ),
            "56101",
            "Aktivitas Penyediaan Makanan di Bangunan Tetap",
        ),
        (
            "Per questa attività, qual è il titolo ufficiale in indonesiano?",
            _turns("Il progetto riguarda una PT PMA con codice KBLI 56303."),
            "56303",
            "Aktivitas Rumah Minum/Kafe",
        ),
    ],
)
async def test_real_catalogue_supplies_title_without_an_assistant_hint(
    fast, query, history, code, title
):
    result = await _ask(query, history)
    assert result.tools_called == ["vector_search", "kbli_lookup"]
    prompt = fast.await_args.args[0]
    block = prompt.split("KBLI CATALOGUE:\n")[1].split("\n\n")[0]
    data = json.loads(block)
    assert data["found"] and data["code"] == code and data["title"] == title
    assert "exact Indonesian title" in prompt and "plain digits without Markdown" in prompt
    assert prompt.endswith("QUESTION:\n" + query)
