import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest

from backend.services.rag.agentic import fast_answer


def _vector(*, sources=None, content="Synthetic document") -> SimpleNamespace:
    return SimpleNamespace(
        execute=AsyncMock(
            return_value=json.dumps(
                {
                    "content": content,
                    "sources": sources if sources is not None else [{"collection": "legal_test"}],
                }
            )
        )
    )


@pytest.fixture(autouse=True)
def _fast_answer_state(monkeypatch):
    monkeypatch.setattr(fast_answer.settings, "fast_answer_enabled", True)
    monkeypatch.setattr(fast_answer.settings, "fast_answer_model", "claude-sonnet-5-5")
    monkeypatch.setattr(fast_answer, "_backoff_until", 0.0)
    monkeypatch.setattr(fast_answer, "_CONCURRENCY", asyncio.Semaphore(4))


@pytest.mark.asyncio
async def test_fast_answer_happy_path_builds_grounded_prompt(monkeypatch) -> None:
    vector = _vector(content="Synthetic legal document")
    complete = AsyncMock(return_value=SimpleNamespace(text="  Synthetic answer [1].  "))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    result = await fast_answer.try_fast_answer(
        query="What does the synthetic document require?",
        conversation_history=None,
        vector_tool=vector,
        start_time=time.time(),
    )

    prompt = complete.await_args.args[0]
    assert "Reply in the language of the question." in prompt
    assert "plain digits without Markdown or commentary" in prompt
    assert "If the reference is ambiguous, ask" in prompt
    assert "DOCUMENTS:\nSynthetic legal document" in prompt
    assert "QUESTION:\nWhat does the synthetic document require?" in prompt
    assert result is not None
    assert result.answer == "Synthetic answer [1]."
    assert result.route_used == "fast_answer"
    assert result.model_used == "claude-sonnet-5-5"
    assert result.sources == [{"collection": "legal_test"}]
    assert set(result.timings) == {
        "total",
        "search",
        "tools",
        "llm",
        "reasoning",
        "embedding",
        "rerank",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "kwargs"),
    [
        ("flag", {}),
        ("images", {"images": [{"id": "synthetic"}]}),
        ("agent", {"agent_role": "synthetic-role"}),
        ("profile", {"profile": {"id": "synthetic-user"}}),
        ("whatsapp", {"channel": "whatsapp"}),
        ("empty", {"query": ""}),
        ("blank", {"query": "   "}),
        ("long", {"query": "x" * 4001}),
        ("backoff", {}),
        ("full", {}),
    ],
)
async def test_ineligible_fast_answer_never_searches(monkeypatch, case, kwargs) -> None:
    vector = _vector()
    if case == "flag":
        monkeypatch.setattr(fast_answer.settings, "fast_answer_enabled", False)
    elif case == "backoff":
        monkeypatch.setattr(fast_answer, "_backoff_until", time.monotonic() + 60)
    elif case == "full":
        monkeypatch.setattr(fast_answer, "_CONCURRENCY", asyncio.Semaphore(0))
    query = kwargs.pop("query", "Synthetic eligibility question")

    result = await fast_answer.try_fast_answer(
        query=query,
        conversation_history=None,
        vector_tool=vector,
        start_time=time.time(),
        **kwargs,
    )

    assert result is None
    vector.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_missing_vector_tool_returns_none() -> None:
    assert (
        await fast_answer.try_fast_answer(
            query="Synthetic question",
            conversation_history=None,
            vector_tool=None,
            start_time=time.time(),
        )
        is None
    )


@pytest.mark.asyncio
async def test_no_sources_skips_completion(monkeypatch) -> None:
    complete = AsyncMock()
    monkeypatch.setattr(fast_answer, "complete_async", complete)
    assert (
        await fast_answer.try_fast_answer(
            query="Synthetic question",
            conversation_history=None,
            vector_tool=_vector(sources=[]),
            start_time=time.time(),
        )
        is None
    )
    complete.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "completion", [RuntimeError("synthetic failure"), SimpleNamespace(text=" ")]
)
async def test_completion_failure_arms_backoff(monkeypatch, completion) -> None:
    vector = _vector()
    complete = AsyncMock(side_effect=completion if isinstance(completion, Exception) else None)
    if not isinstance(completion, Exception):
        complete.return_value = completion
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    assert (
        await fast_answer.try_fast_answer(
            query="Synthetic question",
            conversation_history=None,
            vector_tool=vector,
            start_time=time.time(),
        )
        is None
    )
    assert fast_answer._backoff_until > time.monotonic()
    assert (
        await fast_answer.try_fast_answer(
            query="Second synthetic question",
            conversation_history=None,
            vector_tool=vector,
            start_time=time.time(),
        )
        is None
    )
    assert vector.execute.await_count == 1


@pytest.mark.asyncio
async def test_kbli_block_uses_first_three_distinct_codes(monkeypatch) -> None:
    lookup = SimpleNamespace(execute=AsyncMock(side_effect=["K1", "K2", "K3"]))
    monkeypatch.setattr(fast_answer, "KBLICanonicalLookupTool", lambda: lookup)
    complete = AsyncMock(return_value=SimpleNamespace(text="Synthetic answer"))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    result = await fast_answer.try_fast_answer(
        query="Compare 12345, 23456, 12345, 34567 and 45678",
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )

    assert result is not None
    assert lookup.execute.await_args_list == [
        call(code="12345"),
        call(code="23456"),
        call(code="34567"),
    ]
    prompt = complete.await_args.args[0]
    assert prompt.count("KBLI CATALOGUE:") == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "service_type"),
    [("KITAS price", "kitas"), ("company cost", "business_setup"), ("legal fee", "all")],
)
async def test_pricing_block_uses_expected_service_type(monkeypatch, query, service_type) -> None:
    pricing = SimpleNamespace(execute=AsyncMock(return_value="Synthetic pricing"))
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: pricing)
    complete = AsyncMock(return_value=SimpleNamespace(text="Synthetic answer"))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    result = await fast_answer.try_fast_answer(
        query=query,
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )

    assert result is not None
    pricing.execute.assert_awaited_once_with(service_type=service_type)
    assert "PRICING:\nSynthetic pricing" in complete.await_args.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "How much does Bali Zero charge for an investor KITAS?",
        "What is the retribusi tariff for a market kiosk?",
    ],
)
async def test_every_prompt_carries_the_all_inclusive_price_rule(monkeypatch, query) -> None:
    pricing = SimpleNamespace(execute=AsyncMock(return_value="Synthetic pricing"))
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: pricing)
    complete = AsyncMock(return_value=SimpleNamespace(text="Synthetic answer"))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    result = await fast_answer.try_fast_answer(
        query=query,
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )

    assert result is not None
    rules = complete.await_args.args[0].split("DOCUMENTS:\n")[0]
    assert "Bali Zero quotes ONE all-inclusive price." in rules
    assert "never state, list or cite a government fee, PNBP, levy or retribusi figure" in rules
    assert "never split the price into a government part and a Bali Zero part" in rules
    assert "in place of a price the PRICING block does not list" in rules


def test_the_price_rule_leaves_a_government_tariff_question_a_legal_one() -> None:
    rules = fast_answer._RULES.format(today="2026-01-01")
    price_rule = next(line for line in rules.splitlines() if "ONE all-inclusive price" in line)
    tariff_rule = next(line for line in rules.splitlines() if "government tariff itself" in line)

    assert price_rule.startswith("- ") and tariff_rule.startswith("- ")
    assert "When the question asks what a service costs" in price_rule
    assert "is a legal question: answer it from the DOCUMENTS" in tariff_rule
    assert "with no Bali Zero price beside the figure" in tariff_rule
    assert rules.index(price_rule) < rules.index(tariff_rule)


@pytest.mark.asyncio
async def test_pricing_failure_drops_only_pricing_block(monkeypatch) -> None:
    pricing = SimpleNamespace(execute=AsyncMock(side_effect=RuntimeError("synthetic")))
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: pricing)
    complete = AsyncMock(return_value=SimpleNamespace(text="Synthetic answer"))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    result = await fast_answer.try_fast_answer(
        query="What is the legal fee?",
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )

    assert result is not None
    assert "\n\nPRICING:" not in complete.await_args.args[0]


@pytest.mark.asyncio
async def test_history_keeps_six_roles_and_truncates_content(monkeypatch) -> None:
    history = [{"role": "system", "content": "exclude"}] + [
        {"role": "user" if index % 2 else "assistant", "content": str(index) + "x" * 700}
        for index in range(7)
    ]
    complete = AsyncMock(return_value=SimpleNamespace(text="Synthetic answer"))
    monkeypatch.setattr(fast_answer, "complete_async", complete)

    await fast_answer.try_fast_answer(
        query="Synthetic history question",
        conversation_history=history,
        vector_tool=_vector(),
        start_time=time.time(),
    )

    block = (
        complete.await_args.args[0]
        .split("CONVERSATION SO FAR:\n", 1)[1]
        .split("\n\nQUESTION:", 1)[0]
    )
    lines = block.splitlines()
    assert len(lines) == 6
    assert lines[0].startswith("USER: 1")
    assert all(len(line.split(": ", 1)[1]) == 600 for line in lines)


def _turns(*texts: str) -> list[dict]:
    return [{"role": "user", "content": text} for text in texts]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,history,codes,category",
    [
        ("Quanto viene aprire una PT PMA?", [], [], "business_setup"),
        ("Quanto costa?", _turns("Mi serve un KITAS investitore."), [], "kitas"),
        ("E quanto viene con Bali Zero, in tutto?", _turns("Un KITAS di due anni"), [], "kitas"),
        ("How much does it cost?", _turns("I need a KITAS"), [], "kitas"),
        ("Berapa biayanya?", _turns("Saya perlu PT PMA"), [], "business_setup"),
        ("Prezzo della PT PMA?", _turns("Vorrei un KITAS"), [], "business_setup"),
        ("Quanto costa?", _turns("Vorrei un KITAS", "Nuovo tema: patente"), [], "all"),
        ("Quanto costa?", _turns("KITAS o PT PMA?"), [], "all"),
        ("Quanto costa?", [{"role": "assistant", "content": "KITAS"}], [], "all"),
        ("What is the cost of a laptop?", _turns("Get a KITAS"), [], "all"),
        ("Quali interventi tutelano la costa di Kuta?", [], [], None),
        ("Which KBLI applies to a coffee shop?", [], [], None),
        ("Pada kemiringan berapa kegiatan usaha dikendalikan?", [], [], None),
        ("What is the government PNBP fee?", [], [], None),
        ("Il codice postale 80361 è in questa zona?", [], [], None),
        ("Ho 25000 euro.", [], [], None),
        ("How about KBLI 56303 in postal code 80361 for EUR 25000?", [], ["56303"], None),
        ("How about KBLI 56303 and 56101?", [], ["56303", "56101"], None),
        ("56101", [], ["56101"], None),
        ("KBLI 00000?", [], ["00000"], None),
        ("My KBLI is 56101. What is its title?", [], ["56101"], None),
        ("What is code 56101?", [], ["56101"], None),
        ("Is 56101 allowed for foreigners?", [], ["56101"], None),
        ("Can foreigners own 100% of 56101?", [], ["56101"], None),
        ("What is the risk level of 56101?", [], ["56101"], None),
        ("Is 56101 under the Bali moratorium?", [], ["56101"], None),
        ("Which licence does 56101 need?", [], ["56101"], None),
        ("Requirements for 56101 in Bali", [], ["56101"], None),
        ("Il 56101 è aperto agli stranieri?", [], ["56101"], None),
        ("Posso aprire un ristorante con il 56101?", [], ["56101"], None),
        ("Apakah 56101 terbuka untuk asing?", [], ["56101"], None),
        ("Apakah 56101 risiko tinggi?", [], ["56101"], None),
        ("Persyaratan 56101 untuk PMA", [], ["56101"], None),
        ("56101 is open to PMA?", [], ["56101"], None),
        ("Tell me about 56101 and 55130", [], ["56101", "55130"], None),
        ("KBLI 56101 56303 55130", [], ["56101", "56303", "55130"], None),
        ("Dimmi tutto su 55130.", [], ["55130"], None),
        ("Our PT PMA has 12000 employees", [], [], None),
        ("PT PMA capital 10000 million", [], [], None),
        ("Can my PT PMA move to 80361?", [], [], None),
        ("My number is +62 81234 56789", [], [], None),
        ("Compare KBLI 56101 with the budget of 25000 dollars.", [], ["56101"], None),
        ("What are your prices for a KITAS?", [], [], "kitas"),
        ("Quanto costano i visti?", [], [], "visa"),
        ("Quanto mi costa un KITAS?", [], [], "kitas"),
        ("Quanto mi viene a costare la PT PMA?", [], [], "business_setup"),
        ("Quanto costerebbe il KITAS?", [], [], "kitas"),
        ("Costa Rica company formation", [], [], None),
        ("La costa sud di Bali", [], [], None),
        ("What about the price?", _turns("I want a KITAS"), [], "kitas"),
        ("And the cost for that?", _turns("I want a KITAS"), [], "kitas"),
        ("How much would that be?", _turns("I want a KITAS"), [], "kitas"),
        ("Harganya?", _turns("Saya perlu PT PMA"), [], "business_setup"),
        ("Title of that code?", _turns("Ship to 80361"), [], None),
        (
            "Title of that code?",
            [
                {"role": "user", "content": "KBLI 56101"},
                {"role": "assistant", "content": "Maybe you mean 56303?"},
            ],
            ["56101"],
            None,
        ),
        ("Cos'è il codice 56101?", [], ["56101"], None),
        ("Apa itu kode 56101?", [], ["56101"], None),
        ("Is 56101 open to foreign investment?", [], ["56101"], None),
        ("Can a PT PMA use 56101?", [], ["56101"], None),
        ("Una PT PMA può usare 56101?", [], ["56101"], None),
        ("Bolehkah PT PMA menggunakan 56101?", [], ["56101"], None),
        ("What is ZIP code 80361?", [], [], None),
        ("Il mio budget per la PT PMA è di 25000 euro.", [], [], None),
        ("Can a PT PMA use ZIP code 80361?", [], [], None),
        ("Phone number 08123 45678 for a PT PMA", [], [], None),
        ("Can a PT PMA with IDR 25000 use KBLI 56101?", [], ["56101"], None),
        ("Per quel codice con budget 25000 euro?", _turns("KBLI 56101"), ["56101"], None),
        ("Il nome di quel codice?", _turns("KBLI 56101", "E quel codice?"), ["56101"], None),
        ("Non conosco il titolo di quel codice", _turns("KBLI 56101"), ["56101"], None),
        ("Quanto costa?", _turns("Non voglio il KITAS"), [], "all"),
        ("What does it cost?", _turns("KITAS for a non-resident"), [], "kitas"),
        ("Price?", _turns("I want a KITAS"), [], "kitas"),
        ("And the price?", _turns("I want a KITAS"), [], "kitas"),
        ("How much is this?", _turns("I want a KITAS"), [], "kitas"),
        ("What is the approval rate of a KITAS?", [], [], None),
        ("Who is in charge of issuing a KITAS?", [], [], None),
        ("What do you charge for a KITAS?", [], [], "kitas"),
        ("How do I pay taxes?", [], [], None),
        ("What are the service rates for a KITAS?", [], [], "kitas"),
        ("KBLI 2025: 56303", [], ["56303"], None),
        ("KBLI 2025 56101", [], ["56101"], None),
        ("KBLI 56101 and 25000 euro", [], ["56101"], None),
        ("Qual è quel codice postale?", _turns("KBLI 56101"), [], None),
        ("Title of that code?", _turns("KBLI 56101", "Please check the postal code"), [], None),
        ("Title of that code?", _turns("KBLI 56101", "No, ignore that code"), [], None),
        ("How much does a KITAS visa cost?", [], [], "kitas"),
        ("How much?", _turns("Not a KITAS"), [], "all"),
        ("Quanto costa un visto?", _turns("KITAS investitore"), [], "visa"),
        ("Berapa lama pengurusan KITAS?", [], [], None),
        ("What is the tax rate?", [], [], None),
        ("Usa il codice precedente con 56101.", _turns("KBLI 56303"), ["56101"], None),
        ("Quel codice?", _turns("KBLI 56303", "Il codice precedente con 56101."), ["56101"], None),
        (
            "Title of that code?",
            _turns("KBLI 56101", "List the latest activity code"),
            ["56101"],
            None,
        ),
        ("Apa judul kode itu?", _turns("KBLI 56101"), ["56101"], None),
        ("What is its price?", _turns("PT PMA with KBLI 56303"), [], "business_setup"),
        ("Title of that code?", _turns("KBLI 56303 and 56101"), [], None),
        ("Title of that code?", _turns("KBLI 56101", "Now let's discuss visas"), [], None),
        ("Title of that code?", _turns("KBLI 56101", "Forget that code"), [], None),
        (
            "Title of that code?",
            _turns("KBLI 56101", "Change topic to a new classification"),
            [],
            None,
        ),
        ("Title of that code?", _turns("KBLI 56101, updated to 56303"), [], None),
        (
            "Title of that code?",
            _turns("KBLI 56101 " + "x " * 310 + "Correction: KBLI 56303"),
            [],
            None,
        ),
        ("Title of that code?", _turns("Not KBLI 56303"), [], None),
        ("Title of that code?", [{"role": "assistant", "content": "KBLI 56101"}], [], None),
        ("Title of that code?", _turns("x" * 602 + " KBLI 56101"), [], None),
        (
            "Title of that code?",
            _turns("KBLI 56303", "one", "two", "three", "four", "five", "six"),
            [],
            None,
        ),
        ("Title of KBLI 56101?", _turns("KBLI 56303"), ["56101"], None),
        ("What documents are needed?", _turns("KBLI 56303"), [], None),
        (
            "Per questa attività, titolo ufficiale e prezzo per aprire la società?",
            _turns("PT PMA con codice KBLI 56303"),
            ["56303"],
            "business_setup",
        ),
    ],
)
async def test_fast_answer_resolves_only_relevant_recent_user_turns(
    monkeypatch,
    query,
    history,
    codes,
    category,
) -> None:
    lookup = AsyncMock(
        side_effect=lambda code: json.dumps(
            {"code": code, "found": True, "title": "catalogue title"}
        )
    )
    pricing = AsyncMock(side_effect=lambda service_type: json.dumps({"category": service_type}))
    monkeypatch.setattr(
        fast_answer, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup)
    )
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: SimpleNamespace(execute=pricing))
    complete = AsyncMock(return_value="Synthetic answer")
    monkeypatch.setattr(fast_answer, "complete_async", complete)
    result = await fast_answer.try_fast_answer(
        query=query, conversation_history=history, vector_tool=_vector(), start_time=time.time()
    )
    assert result is not None
    assert lookup.await_args_list == [call(code=code) for code in codes]
    assert pricing.await_args_list == ([call(service_type=category)] if category else [])
    expected = ["vector_search"]
    if codes:
        expected.append("kbli_lookup")
    if category:
        expected.append("get_pricing")
    assert result.tools_called == expected
    prompt = complete.await_args.args[0]
    assert prompt.count("KBLI CATALOGUE:") == len(codes)
    assert prompt.count("PRICING:\n") == int(category is not None)
    if category:
        assert json.dumps({"category": category}) in prompt
    if codes:
        assert "catalogue title" in prompt
    assert prompt.endswith("QUESTION:\n" + query)


@pytest.mark.asyncio
@pytest.mark.parametrize("raises", [True, False])
async def test_failed_tools_produce_neither_success_names_nor_context(monkeypatch, raises):
    lookup = AsyncMock(return_value='{"found":false,"error":"DATASET_UNAVAILABLE"}')
    pricing = AsyncMock(return_value="{'error': True, 'message': 'Pricing lookup failed'}")
    if raises:
        lookup.side_effect = pricing.side_effect = TimeoutError()
    monkeypatch.setattr(
        fast_answer, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup)
    )
    monkeypatch.setattr(fast_answer, "PricingTool", lambda: SimpleNamespace(execute=pricing))
    complete = AsyncMock(return_value="Synthetic answer")
    monkeypatch.setattr(fast_answer, "complete_async", complete)
    result = await fast_answer.try_fast_answer(
        query="Prezzo per KBLI 56303",
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )
    assert result.tools_called == ["vector_search"]
    assert lookup.await_count == pricing.await_count == 1
    prompt = complete.await_args.args[0]
    assert "KBLI CATALOGUE:" not in prompt and "PRICING:\n" not in prompt


@pytest.mark.asyncio
async def test_one_failed_lookup_does_not_discard_a_valid_catalogue_miss(monkeypatch):
    missing = '{"code":"00000","found":false,"reason":"CODE_NOT_IN_KBLI_2025_CANONICAL"}'
    lookup = AsyncMock(side_effect=[TimeoutError(), missing])
    monkeypatch.setattr(
        fast_answer, "KBLICanonicalLookupTool", lambda: SimpleNamespace(execute=lookup)
    )
    complete = AsyncMock(return_value="Unknown code")
    monkeypatch.setattr(fast_answer, "complete_async", complete)
    result = await fast_answer.try_fast_answer(
        query="KBLI 56101, 00000?",
        conversation_history=None,
        vector_tool=_vector(),
        start_time=time.time(),
    )
    assert result.tools_called == ["vector_search", "kbli_lookup"]
    assert "KBLI CATALOGUE:\n" + missing in complete.await_args.args[0]
