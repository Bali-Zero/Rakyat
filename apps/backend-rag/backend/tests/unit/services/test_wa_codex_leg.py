"""Tests for the WA outbox worker's codex broker leg (BOT-V4 S2 PR-5).

Chaos-table ownership (design s2-pr5 §7): rows 2 (ALREADY_SPENT -> Gemini),
3-adjacent (fall-off semantics), 7 (typed failure -> fall-off), 9 (broker
dark -> Gemini-only) live here; rows 1/4 are pinned by PR-2's broker suite,
rows 5/6/8 by PR-6's daemon tests. Retry-budget update (spec gradino 2/5,
migration 296): row 2's ALREADY_SPENT still falls off (now a defensive
race fallback, not the normal retry path), but a retry offer on a row
with a STILL-ALIVE prior leg now returns REATTACHED — this leg proceeds
to wait/consume the SAME job rather than falling off, and a terminal
prior leg with budget left gets a fresh OFFERED leg instead of falling
off at all. See test_offer_job_retry_* in test_wa_broker.py for the
offer_job-side coverage; this file covers only wa_codex_leg.py's
consumption of the new outcomes.

Fake discipline: the real ``wa_broker`` enums travel through a stub
namespace, so every ``is not OfferOutcome.OFFERED`` identity check in the
module under test runs against the same objects production uses — a fake
enum would make the comparisons vacuously true (W114: a fake speaking a
vocabulary the code never emits proves nothing).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.integrations import (
    human_escalation_notifier,
    wa_broker,
    wa_codex_leg,
    wa_human_handoff,
)
from backend.services.integrations.wa_broker import (
    OfferOutcome,
    OfferResult,
    WaitOutcome,
    WaitResult,
)
from backend.services.integrations.wa_completion_envelope import encode_completion
from backend.services.integrations.wa_finalize import (
    FinalizeOutcome,
    FinalizeResult,
)
from backend.services.integrations.wa_inbox_bot import BoundThreadContext
from backend.services.rag.agentic._support_signal import SupportVerdict

# B2.4 PR-2: every consumed completion is now a MAC-authenticated envelope
# (`wa_completion_envelope.py`), never the model's raw text — this file's
# `_wire_stubs` seals its `consume` text into a SUPPORTED envelope under
# this key so the huge pre-existing test suite below keeps exercising the
# offer/wait/consume/drift/carrier machinery unchanged, without every test
# needing to know the envelope exists. The envelope-decode SWITCH itself
# (SUPPORTED/NOT_SUPPORTED/absent/forged/REATTACHED-hash-mismatch) is owned
# by the sibling `test_wa_codex_leg_support_negative.py`.
_TEST_BROKER_KEY = "unit-test-broker-key-not-a-real-secret"


class ScriptedConn:
    """Minimal scripted conn for the drift re-read + atomic stand-down."""

    def __init__(
        self,
        fetchrow_results: list[Any] | None = None,
        *,
        fetchrow_exc: Exception | None = None,
    ) -> None:
        self.executed: list[tuple[str, tuple[Any, ...]]] = []
        self._fetchrow = list(fetchrow_results or [])
        self._fetchrow_exc = fetchrow_exc

    async def fetchrow(self, sql: str, *args: Any) -> Any:
        self.executed.append((sql, args))
        if self._fetchrow_exc is not None:
            raise self._fetchrow_exc
        return self._fetchrow.pop(0) if self._fetchrow else None

    async def execute(self, sql: str, *args: Any) -> str:
        self.executed.append((sql, args))
        return "UPDATE 1"

    def transaction(self) -> Any:
        class _Tx:
            async def __aenter__(self) -> None:
                return None

            async def __aexit__(self, *exc: Any) -> bool:
                return False

        return _Tx()

    def sql_contains(self, needle: str) -> bool:
        return any(needle in sql for sql, _ in self.executed)


class _FakePool:
    """The leg is pool-only by contract (the worker's claim connection
    carries a concurrent heartbeat — Codex r1 finding 4): every acquire()
    hands out the one scripted conn so the drift-re-read script drives it.

    ``release_exc_on_acquire`` (1-based) makes THAT acquire's __aexit__
    raise on a CLEAN exit — the connection-release-after-commit shape from
    Codex r3. ``enter_exc_on_acquire`` makes THAT acquire's __aenter__
    raise — the certain nothing-ran-yet shape from Codex r4.
    ``release_exc_on_error_exit`` makes THAT acquire's __aexit__ raise
    while an exception is ALREADY propagating — the release-replaces-
    cancellation shape from Codex r6."""

    def __init__(
        self,
        conn: ScriptedConn,
        *,
        release_exc_on_acquire: int | None = None,
        enter_exc_on_acquire: int | None = None,
        release_exc_on_error_exit: int | None = None,
    ) -> None:
        self._conn = conn
        self.acquired = 0
        self.released = 0
        self._release_exc_on = release_exc_on_acquire
        self._enter_exc_on = enter_exc_on_acquire
        self._release_exc_on_error = release_exc_on_error_exit

    def acquire(self) -> Any:
        pool = self

        class _CM:
            async def __aenter__(self) -> ScriptedConn:
                pool.acquired += 1
                self._n = pool.acquired
                if pool._enter_exc_on == self._n:
                    raise RuntimeError("acquire failed")
                return pool._conn

            async def __aexit__(self, *exc: Any) -> bool:
                pool.released += 1
                if pool._release_exc_on == self._n and exc[0] is None:
                    raise RuntimeError("release failed")
                if pool._release_exc_on_error == self._n and exc[0] is not None:
                    raise RuntimeError("release failed during unwind")
                return False

        return _CM()


def _thread(
    *,
    last_customer_at: Any = "fresh",
    handling_version: int = 3,
) -> dict[str, Any]:
    if last_customer_at == "fresh":
        last_customer_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    return {
        "thread_id": 7,
        "counterpart_phone": "628111",
        "human_handling": False,
        "last_customer_at": last_customer_at,
        "handling_version": handling_version,
    }


def _build_response(payload: dict[str, Any]) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value=payload)
    return resp


_GOOD_WIRE = (
    '{"history":[],"chunks":[{"text":"KITAS costs Rp 12.000.000","score":0.9}],'
    '"pricing_block":null,"persona_digest":"pd",'
    '"evidence_inputs":{"abstain":false,"context_length":2,'
    '"evidence_score":0.85},"thread_epoch":3}'
)

# NOTE the build response carries NO evidence_inputs copy: the S2 gate's
# round 2 struck the unsealed top-level field from the contract — every
# consumer read comes from the sealed wire.
_GOOD_BUILD = {
    "package_wire": _GOOD_WIRE,
    "package_hash": "abc123",
    "unbuildable": None,
}


def _wire_stubs(
    monkeypatch: pytest.MonkeyPatch,
    *,
    build: dict[str, Any] | None = None,
    build_exc: Exception | None = None,
    offer: OfferResult | None = None,
    wait: WaitResult | None = None,
    consume: str | None = "the broker reply",
    query: str = "what is a KITAS?",
    finalize: FinalizeResult | None = None,
    media_type: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> SimpleNamespace:
    """Install fakes; return the namespace of spies."""
    monkeypatch.setenv("WA_GENERATION_PROVIDER", "codex")
    # The autoreply kill switch gates the leg BEFORE the provider switch
    # (Codex r1 finding 2) — armed here so every test past gate 0 runs.
    monkeypatch.setenv("WA_INBOX_BOT_AUTOREPLY", "true")
    # `wa_codex_leg.settings` is the shared Settings singleton — mutating
    # the attribute here is what a real deploy's Fly secret would do.
    monkeypatch.setattr(wa_codex_leg.settings, "wa_broker_key", _TEST_BROKER_KEY, raising=False)

    # B2.5 (migration 318): the leg now loads a context BOUND to its own
    # inbound message, never the thread's latest — `inbound_message_id=830`
    # is an arbitrary fixed id (the pre-existing suite below never asserts
    # on it; the binding-specific behaviour has its own tests further down).
    load = AsyncMock(
        return_value=BoundThreadContext(
            inbound_message_id=830,
            query=query,
            history=history if history is not None else [{"role": "user", "content": "hi"}],
            media_type=media_type,
        )
    )
    monkeypatch.setattr(wa_codex_leg, "_load_bound_thread_context", load)

    client = MagicMock()
    if build_exc is not None:
        client.post = AsyncMock(side_effect=build_exc)
    else:
        client.post = AsyncMock(return_value=_build_response(build or _GOOD_BUILD))
    monkeypatch.setattr(wa_codex_leg, "_get_rag_client", AsyncMock(return_value=client))

    # Default finalize: SEND with the consumed text unchanged, so the
    # fall-off/stand-down tests stay focused on their own gate. The tests
    # that pin the FINALIZATION contract override this.
    fin = AsyncMock(
        return_value=finalize
        if finalize is not None
        else FinalizeResult(outcome=FinalizeOutcome.SEND, text=consume or "")
    )
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", fin)

    # B2.4 PR-2: the broker never hands back raw model text any more — it
    # is a MAC-authenticated envelope (`wa_completion_envelope.py`) sealed
    # over THIS build's own `package_hash`, with a SUPPORTED verdict and
    # `consume` as its answer. `consume=None` (the consume-lost shape)
    # stays `None` — there is no envelope to decode when consume itself
    # never happened.
    consume_wire = (
        encode_completion(
            key=_TEST_BROKER_KEY,
            package_hash=(build or _GOOD_BUILD).get("package_hash") or _GOOD_BUILD["package_hash"],
            verdict=SupportVerdict.SUPPORTED,
            votes=(SupportVerdict.SUPPORTED, SupportVerdict.SUPPORTED, SupportVerdict.SUPPORTED),
            judge="codex:gpt-5.6-terra",
            answer=consume,
        )
        if consume is not None
        else None
    )

    stub = SimpleNamespace(
        # Real enums/dataclasses so identity comparisons are meaningful.
        OfferOutcome=OfferOutcome,
        OfferResult=OfferResult,
        WaitOutcome=WaitOutcome,
        WaitResult=WaitResult,
        deadline_seconds=lambda: 15,
        offer_job=AsyncMock(
            return_value=offer
            if offer is not None
            else OfferResult(
                OfferOutcome.OFFERED,
                job_id=uuid.uuid4(),
                # matches _thread()'s default handling_version=3 — most
                # tests never touch the epoch and just need the drift
                # check's `serving_epoch` to equal what `_thread()` hands
                # back as `fresh["handling_version"]`.
                thread_epoch=3,
            )
        ),
        wait_for_job=AsyncMock(
            return_value=wait if wait is not None else WaitResult(WaitOutcome.COMPLETED)
        ),
        consume_result=AsyncMock(return_value=consume_wire),
        discard_completion=AsyncMock(return_value=None),
        record_breaker_result=AsyncMock(return_value=None),
    )
    monkeypatch.setattr(wa_codex_leg, "wa_broker", stub)
    stub.rag_client = client
    stub.load_thread_context = load
    stub.finalize = fin
    return stub


async def _run(
    conn: ScriptedConn | None = None,
    thread: dict[str, Any] | None = None,
    pool: _FakePool | None = None,
) -> wa_codex_leg.CodexLegResult:
    return await wa_codex_leg.attempt(
        pool or _FakePool(conn or ScriptedConn()),  # type: ignore[arg-type]
        outbox_id=42,
        thread_id=7,
        message_id=4200,
        claim_token=uuid.uuid4(),
        outbox_expected_status="generating",
        thread=thread or _thread(),
    )


# ── gate 1: the env provider switch ─────────────────────────────────────────


def test_provider_gate_reads_env_live(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WA_GENERATION_PROVIDER", raising=False)
    assert wa_codex_leg.provider_is_codex() is False
    monkeypatch.setenv("WA_GENERATION_PROVIDER", "codex")
    assert wa_codex_leg.provider_is_codex() is True
    monkeypatch.setenv("WA_GENERATION_PROVIDER", "  CODEX  ")
    assert wa_codex_leg.provider_is_codex() is True
    monkeypatch.setenv("WA_GENERATION_PROVIDER", "gemini")
    assert wa_codex_leg.provider_is_codex() is False


# ── gate 2: 24h-window margin ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_window_margin_too_thin_falls_off_before_any_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A row about to lose its send window never waits on a broker: with
    2 x T_exec = 30s required and ~20s left, the leg steps aside before
    the loader or the HTTP client is ever touched."""
    stubs = _wire_stubs(monkeypatch)
    nearly_closed = datetime.now(timezone.utc) - (
        timedelta(hours=24) - timedelta(seconds=20)
    )
    result = await _run(thread=_thread(last_customer_at=nearly_closed))
    assert result.text is None and not result.stand_down
    assert result.reason == "window_margin"
    stubs.load_thread_context.assert_not_awaited()
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_window_never_opened_falls_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(monkeypatch)
    result = await _run(thread=_thread(last_customer_at=None))
    assert result.reason == "window_margin"
    stubs.offer_job.assert_not_awaited()


# ── gate 2b: the scripted greeting turn ─────────────────────────────────────


@pytest.mark.asyncio
async def test_a_bare_greeting_is_served_from_the_script_before_any_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cycle 359, measured on real delivery: a bare "halo" reached the package
    builder, was refused as `greeting_domain` (GREETING maps to zero
    collections by design), and — with the Gemini leg cut — took the full
    five-attempt retry ladder, ~7m45s, to arrive at an English error stub.

    The cure returns the scripted turn here, and the assertions that matter
    are the NEGATIVE ones: no build request, no broker offer, nothing
    generated. If the short-circuit is removed, `rag_client.post` is awaited
    and this test fails."""
    stubs = _wire_stubs(monkeypatch, query="halo")
    result = await _run()

    assert result.text is not None
    assert "Zantara" in result.text
    assert result.reason == "" and not result.stand_down and not result.fail
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "response"),
    [
        ("Grazie mille! 🙏", "Prego!"),
        ("ok thanks!!", "You're welcome!"),
        ("Makasih kak 🙏", "Sama-sama!"),
        ("Спасибо большое", "Пожалуйста!"),
        ("Дякую!", "Будь ласка!"),
        ("Ciao, posso chiederti una cosa?", "Certo, dimmi pure!"),
        ("Hi, can I ask a question?", "Of course! What would you like to know?"),
        ("Halo kak, boleh tanya?", "Tentu, silakan tanya!"),
    ],
)
async def test_courtesy_turn_skips_generation(
    monkeypatch: pytest.MonkeyPatch, query: str, response: str
) -> None:
    stubs = _wire_stubs(monkeypatch, query=query)
    result = await _run()
    assert result.text == response
    assert result.served_by == "scripted_greeting"
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "Grazie, quanto costa?",
        "Hi, can I ask a question about tax?",
        "Makasih kak, berapa lama?",
        "Ciaooo, come rinnovo il KITAS?",
    ],
)
async def test_courtesy_with_content_still_builds(
    monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    stubs = _wire_stubs(monkeypatch, query=query)
    await _run()
    stubs.rag_client.post.assert_awaited_once()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == query


@pytest.mark.asyncio
async def test_a_question_that_merely_opens_with_a_greeting_takes_the_normal_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence, and the expensive half: "halo, berapa harga PT PMA?" is a
    pricing question wearing a polite hat. It must reach the package build
    exactly as before — a greeting guard that eats real questions is a worse
    defect than the one it cures (scar family #3)."""
    stubs = _wire_stubs(monkeypatch, query="halo, berapa harga PT PMA?")
    await _run()

    stubs.rag_client.post.assert_awaited()


# ── gate 2c: the scripted identity turn (B2.5-1b) ───────────────────────────

_KITAS_OPEN = "Come si richiede il KITAS?"
_KITAS_MENU = (
    "Il KITAS può riguardare lavoro e investimento. La PT PMA ha un NIB. "
    "CV e RPTKA sono esempi. Quale KITAS ti interessa: lavoro, investor, coniuge o pensione?"
)


def _pair(question, answer):
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "opening,selection,followup,wanted",
    [
        (_KITAS_OPEN, "investimento", "mentre per lavoro?", "lavoro"),
        (_KITAS_OPEN, "investimento", "E per il lavoro?", "lavoro"),
        (_KITAS_OPEN, "lavoro", "E per investimento?", "investimento"),
        ("How do I apply for a KITAS?", "investment", "What about work?", "work"),
        ("Bagaimana cara mengurus KITAS?", "investasi", "Kalau untuk kerja?", "kerja"),
    ],
)
async def test_category_change_reaches_search_and_finalization(
    monkeypatch, opening, selection, followup, wanted
):
    _wire_stubs(monkeypatch, query=opening)
    prompt = (await _run()).text
    previous = "Investor KITAS (E28A), PT PMA, NIB. Sponsor paperwork and work KITAS."
    if selection == "lavoro":
        previous = "KITAS di lavoro (E23), RPTKA e CV."
    history = _pair(opening, prompt) + _pair(selection, previous)
    stubs = _wire_stubs(monkeypatch, query=followup, history=history)
    await _run(ScriptedConn(fetchrow_results=[_thread()]))
    payload = stubs.rag_client.post.await_args.kwargs["json"]
    question = payload["query"]
    assert wanted in question and "KITAS" in question and selection not in question
    assert payload["history"] == history and payload["dlp"] is True
    assert "PT PMA" not in question and "E28A" not in question
    assert stubs.finalize.await_args.kwargs["query"] == question


@pytest.mark.asyncio
async def test_short_change_carries_document_intent_and_can_continue(monkeypatch):
    opening = "E quali documenti servono?"
    older = _pair(_KITAS_OPEN, _KITAS_MENU)
    _wire_stubs(monkeypatch, query=opening, history=older)
    prompt = (await _run()).text
    history = (
        older + _pair(opening, prompt) + _pair("investimento", "Per l'Investor KITAS (E28A)...")
    )
    for q, expected, answer in [
        ("E per lavoro?", "documenti", "Per il KITAS di lavoro E23..."),
        ("tempi", "tempo", "Per il KITAS i tempi dipendono dal caso."),
        ("documenti", "documenti", "KITAS lavoro"),
    ]:
        stubs = _wire_stubs(monkeypatch, query=q, history=history)
        await _run()
        question = stubs.rag_client.post.await_args.kwargs["json"]
        assert "KITAS" in question["query"] and "lavoro" in question["query"]
        assert expected in question["query"]
        history += _pair(q, answer)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "E per lavoro da remoto?",
        "Non per lavoro",
        "E per lavoro quanto costa?",
        "mentre per lavoro o investimento?",
        "E per la PT PMA?",
        "E per lavoro? Contattami.",
    ],
)
async def test_change_never_drops_extra_terms(monkeypatch, query):
    _wire_stubs(monkeypatch, query=_KITAS_OPEN)
    prompt = (await _run()).text
    history = _pair(_KITAS_OPEN, prompt) + _pair("investimento", "Investor KITAS E28A")
    stubs = _wire_stubs(monkeypatch, query=query, history=history)
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == query


@pytest.mark.parametrize(
    "query", ["mentre per lavoro?", "e per lavoro?", "Come si richiede il KITAS per lavoro?"]
)
def test_italian_short_work_questions_are_never_english(query):
    from backend.services.rag.agentic.query_helpers import detect_query_language

    assert detect_query_language(query) == "ITALIAN"
    assert detect_query_language("We use LavoroTech") != "ITALIAN"


def test_old_abstention_is_recoverable_but_unrelated_exchanges_end_the_topic():
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.rag.agentic._reasoning_stubs import get_localized_stub

    opening = resolve_turn(_KITAS_OPEN, [])[0]
    history = [{"role": "assistant", "content": "older"}] + _pair(_KITAS_OPEN, opening)
    history += _pair("investimento", "Investor KITAS (E28A). Direttore o commissario.")
    history += _pair("mentre per lavoro?", get_localized_stub("abstain", "ENGLISH"))
    q = "e per lavoro?"
    assert resolve_turn(q, history) == (None, "Come si richiede il KITAS per lavoro?")
    assert resolve_turn(q, history + _pair("NPWP", "La tua pratica fiscale")) == (None, q)
    assert resolve_turn(q, history + [{"role": "user", "content": "PT PMA"}]) == (None, q)
    assert resolve_turn(q, []) == (None, q)
    assert resolve_turn(q, _pair("investimento", "Investor KITAS")) == (None, q)


@pytest.mark.parametrize(
    "query",
    [
        "Qual o investimento mínimo para o KITAS de investidor?",
        "Quero fazer um investimento em Bali",
    ],
)
def test_investment_alone_does_not_force_portuguese_into_italian(query):
    from backend.services.rag.agentic.query_helpers import detect_query_language

    assert detect_query_language(query) != "ITALIAN"


@pytest.mark.parametrize(
    "selection,reply,expected",
    [
        ("investimento", "Per l'ITAS E28A, hai già lo sponsor?", "investimento"),
        ("investimento", "Per il KITAS E28A non serve inviare documenti qui.", "investimento"),
        ("famiglia", "Per il KITAS E31A occorrono verifiche.", "famiglia"),
        ("famiglia", "Per il KITAS E31B occorrono verifiche.", "famiglia"),
        ("pensione", "Procedura per il KITAS E33F.", "pensione"),
        ("pensione", "Per l'ITAS E33E ecco i passaggi.", "pensione"),
        ("lavoro", "Per il KITAS di lavoro (E23) conferma il ruolo.", "lavoro"),
    ],
)
def test_confirmed_purpose_survives_its_own_index_and_caution(selection, reply, expected):
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.rag.agentic._reasoning_stubs import get_localized_stub

    opener = resolve_turn(_KITAS_OPEN, [])[0]
    for suffix in ("", get_localized_stub("low_confidence_note", "ITALIAN")):
        history = _pair(_KITAS_OPEN, opener) + _pair(selection, reply + suffix)
        clarify, resolved = resolve_turn("documenti", history)
        assert clarify is None
        assert expected in resolved and "KITAS" in resolved


@pytest.mark.parametrize(
    "reply",
    [
        "Non hai bisogno del KITAS.",
        "Il KITAS non è necessario.",
        "A KITAS isn't required.",
        "KITAS tidak diperlukan.",
        "Il KITAS non ti serve per questa attività.",
        "Non ti serve l’ITAS.",
        "The applicant doesn't need a KITAS.",
        "Per il KITAS passiamo all'E33G.",
        "Il KITAS è diverso dal KITAP.",
        "Ti serve il KITAS oppure vuoi aprire una PT PMA?",
    ],
)
def test_direct_rejection_and_product_changes_disable_inference(reply):
    from backend.services.integrations.wa_dialogue import resolve_turn

    opener = resolve_turn(_KITAS_OPEN, [])[0]
    history = _pair(_KITAS_OPEN, opener) + _pair("investimento", reply)
    question = "mentre per lavoro?"
    assert resolve_turn(question, history) == (None, question)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "answer",
    [
        "Dall’azienda sponsor servono invece documenti societari (atto e NIB) e RPTKA.",
        "Per l'azienda occorrono invece gli allegati dello sponsor, compreso il NIB.",
        "Il datore di lavoro presenta RPTKA e NIB. Hai il passaporto?",
        "Il datore di lavoro presenta il contratto. Verifica il ruolo.",
    ],
)
async def test_sponsor_paperwork_after_a_switch_keeps_the_timing_request(answer):
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.integrations.wa_finalize import finalize_wa_answer
    from backend.services.rag.agentic._reasoning_stubs import get_localized_stub

    change = "mentre per lavoro?"
    history = _pair(_KITAS_OPEN, resolve_turn(_KITAS_OPEN, [])[0])
    history += _pair("investimento", "Investor KITAS E28A.")
    history += _pair(change, get_localized_stub("abstain", "ENGLISH"))
    history += _pair(change, "Il KITAS di lavoro richiede lo sponsor.")
    _, request = resolve_turn("documenti", history)
    result = await finalize_wa_answer(
        data={"answer": answer + "\n\n📜 Source: example", "abstain": False},
        query=request,
        thread_id=1,
        tell_a_human=AsyncMock(),
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert result.text.endswith("📜 Source: example")
    assert result.text.count("«tempi»") == (0 if "?" in answer else 1)
    expected = (None, "Quanto tempo ci vuole per ottenere il KITAS per lavoro?")
    assert resolve_turn("tempi", history + _pair("documenti", result.text)) == expected
    if "NIB" in answer:
        # A previously sent checklist may not have a continuation.
        assert resolve_turn("tempi", history + _pair("documenti", answer)) == expected


@pytest.mark.parametrize(
    "change",
    [
        "Ora passiamo al NIB.",
        "Parliamo invece della PT PMA.",
        "Vuoi il KITAS oppure l'NPWP?",
        "Passiamo all'E33G.",
        "Non ti serve l'ITAS.",
    ],
)
def test_a_second_switch_after_sponsor_paperwork_still_wins(change):
    from backend.services.integrations.wa_dialogue import next_step, resolve_turn

    history = _pair(_KITAS_OPEN, resolve_turn(_KITAS_OPEN, [])[0])
    history += _pair("lavoro", "KITAS di lavoro.")
    _, request = resolve_turn("documenti", history)
    answer = "Dallo sponsor servono invece i documenti societari e il NIB. " + change
    assert next_step(request, uncertain=False, answer=answer) is None
    assert resolve_turn("tempi", history + _pair("documenti", answer)) == (None, "tempi")


@pytest.mark.parametrize(
    "opener,selection,choice,subject,index,cue",
    [
        (_KITAS_OPEN, "lavoro", "azienda indonesiana", "azienda indonesiana", "E23", "tempi"),
        (_KITAS_OPEN, "lavoro", "da remoto", "remoto", "E33G", "documenti"),
        (
            "How do I apply for a KITAS?",
            "work",
            "Indonesian employer",
            "Indonesian employer",
            "E23",
            "documents",
        ),
        ("How do I apply for a KITAS?", "work", "remotely", "remote", "E33G", "timeline"),
        (
            "Bagaimana cara mengurus KITAS?",
            "kerja",
            "perusahaan Indonesia",
            "perusahaan Indonesia",
            "E23",
            "waktu",
        ),
    ],
)
def test_confirmed_work_clarification_uses_the_answer_in_the_next_lookup(
    opener, selection, choice, subject, index, cue
):
    from backend.services.integrations.wa_dialogue import lookup_progress, next_step, resolve_turn

    h = _pair(opener, resolve_turn(opener, [])[0])
    _, question = resolve_turn(selection, h)
    prompt = next_step(question, uncertain=True)
    h += _pair(selection, prompt)
    _, resolved = resolve_turn(choice, h)
    assert "KITAS" in resolved and subject in resolved
    assert lookup_progress(choice, h)[0] == resolved
    assert next_step(resolved, uncertain=True) != prompt
    assert next_step(resolved, uncertain=False, answer=f"KITAS {index}")
    _, more = resolve_turn(cue, h + _pair(choice, f"KITAS {index}"))
    assert subject in more and "KITAS" in more and more != resolved
    assert resolve_turn(choice, []) == (None, choice)
    assert resolve_turn(choice, h + _pair("NPWP", "NPWP")) == (None, choice)
    assert resolve_turn(choice, _pair("NPWP", prompt)) == (None, choice)


@pytest.mark.asyncio
async def test_employer_choice_preserves_document_intent_without_copying_history(monkeypatch):
    from backend.services.integrations.wa_dialogue import next_step, resolve_turn

    history = _pair(_KITAS_OPEN, resolve_turn(_KITAS_OPEN, [])[0])
    history += _pair("investimento", "Investor KITAS E28A.")
    history += _pair("documenti", "Documenti KITAS per investimento.")
    _, q = resolve_turn("mentre per lavoro?", history)
    history += _pair("mentre per lavoro?", next_step(q, uncertain=True))
    for raw in (
        "azienda estera",
        "non da remoto",
        "azienda indonesiana o estera",
        "da remoto quanto costa?",
        "da remoto a Bali?",
    ):
        assert resolve_turn(raw, history) == (None, raw)
    stubs = _wire_stubs(monkeypatch, query="un’azienda indonesiana", history=history)
    await _run(ScriptedConn(fetchrow_results=[_thread()]))
    data = stubs.rag_client.post.await_args.kwargs["json"]
    assert "KITAS" in data["query"] and "documenti" in data["query"]
    assert "azienda indonesiana" in data["query"] and "E28A" not in data["query"]
    assert data["history"] == history and data["dlp"]
    assert stubs.finalize.await_args.kwargs["query"] == data["query"]


@pytest.mark.asyncio
async def test_real_finalizer_suggestions_are_actionable_without_kitas_in_the_answer():
    from backend.services.integrations.wa_dialogue import resolve_turn
    from backend.services.integrations.wa_finalize import finalize_wa_answer

    opening = resolve_turn(_KITAS_OPEN, [])[0]
    history = _pair(_KITAS_OPEN, opening) + _pair("investimento", "Investor KITAS (E28A).")
    q = "mentre per lavoro?"
    _, resolved = resolve_turn(q, history)
    result = await finalize_wa_answer(
        data={
            "answer": "Per il visto di lavoro e l'ITAS la procedura non è unica.\n\n📜 Source: example",
            "abstain": False,
        },
        query=resolved,
        thread_id=1,
        tell_a_human=AsyncMock(),
        provider="codex",
        price_sources=[],
        secret_scan=True,
    )
    assert "documenti" in result.text and "tempi" in result.text
    assert result.text.endswith("📜 Source: example")
    history += _pair(q, result.text)
    for choice, word in [("documenti", "documenti"), ("tempi", "tempo")]:
        clarify, request = resolve_turn(choice, history)
        assert not clarify and "lavoro" in request and word in request and "KITAS" in request


@pytest.mark.parametrize(
    "subject,query,expected",
    [
        ("NPWP", "tempi", "tempi"),
        ("PT PMA", "documents", "documents"),
        ("KITAP", "dokumen", "dokumen"),
        ("E33G", "tempi", "tempi"),
    ],
)
def test_short_requests_can_continue_other_confirmed_subjects(subject, query, expected):
    from backend.services.integrations.wa_dialogue import resolve_turn

    history = _pair(f"Information about {subject}", f"Details about {subject}")
    clarify, resolved = resolve_turn(query, history)
    assert not clarify and subject in resolved and expected in resolved
    assert "KITAS" not in resolved
    assert resolve_turn(query, []) == (None, query)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,followup,answer,expected",
    [
        (_KITAS_OPEN, "E quali documenti servono?", "lavoro", "lavoro"),
        ("How do I apply for a KITAS?", "What documents do I need?", "work", "work"),
        ("Bagaimana cara mengurus KITAS?", "Syaratnya apa?", "kerja", "kerja"),
    ],
)
async def test_kitas_clarification_keeps_the_request_across_three_turns(
    monkeypatch, query, followup, answer, expected
):
    from backend.services.whatsapp_ack import should_send_ack

    history = []
    for text in (query, followup):
        stubs = _wire_stubs(monkeypatch, query=text, history=history)
        result = await _run()
        assert result.served_by == "scripted_clarification"
        assert "KITAS" in result.text and expected in result.text.casefold() and "?" in result.text
        assert len(result.text) < 220
        if history:
            assert history[-1]["content"] != result.text
        assert not should_send_ack(text, "synthetic")
        stubs.rag_client.post.assert_not_awaited()
        stubs.offer_job.assert_not_awaited()
        history += _pair(text, result.text)
    stubs = _wire_stubs(monkeypatch, query=answer, history=history)
    await _run()
    payload = stubs.rag_client.post.await_args.kwargs["json"]
    assert payload["dlp"] is True
    assert "KITAS" in payload["query"] and expected in payload["query"].lower()
    assert any(x in payload["query"].lower() for x in ("document", "dokumen"))
    assert payload["history"] == history
    stubs.offer_job.assert_awaited_once()


@pytest.mark.asyncio
async def test_verbose_menu_does_not_trigger_an_abstention(monkeypatch):
    stubs = _wire_stubs(
        monkeypatch, query="E quali documenti servono?", history=_pair(_KITAS_OPEN, _KITAS_MENU)
    )
    result = await _run()
    assert result.served_by == "scripted_clarification"
    assert "KITAS" in result.text and "document" in result.text.lower()
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "Quanto costa il KITAS?",
        "E quanto costa?",
        "Come si richiede il KITAS per lavoro?",
        "Quali documenti servono per la PT PMA?",
        "How do I renew a KITAS?",
        "KITAS o KITAP?",
        "Quali documenti servono? E i costi?",
        "Come si richiede il KITAS? Ho già uno sponsor.",
    ],
)
async def test_kitas_does_not_override_explicit_content(monkeypatch, query):
    stubs = _wire_stubs(monkeypatch, query=query, history=_pair(_KITAS_OPEN, _KITAS_MENU))
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == query


@pytest.mark.asyncio
async def test_specific_kitas_followup_reaches_the_judge_with_the_right_topic(monkeypatch):
    history = _pair("Come posso ottenere il KITAS per lavoro?", "Il KITAS richiede il RPTKA.")
    stubs = _wire_stubs(monkeypatch, query="E quali documenti servono?", history=history)
    await _run()
    question = stubs.rag_client.post.await_args.kwargs["json"]["query"]
    assert "KITAS" in question and "lavoro" in question and "documenti" in question
    assert "RPTKA" not in question


@pytest.mark.asyncio
async def test_one_word_outside_a_question_is_not_a_kitas_selection(monkeypatch):
    stubs = _wire_stubs(monkeypatch, query="lavoro", history=_pair("PT PMA", "Una società"))
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == "lavoro"


@pytest.mark.asyncio
async def test_work_selection_drives_real_package_search_and_support_input(monkeypatch):
    from backend.app.routers.wa_package import WaPackageBuildRequest, build_wa_package
    from backend.services.rag.agentic._support_signal import support_inputs_from_wire

    user = "E quali documenti servono?"
    older = _pair(_KITAS_OPEN, _KITAS_MENU)
    _wire_stubs(monkeypatch, query=user, history=older)
    prompt = (await _run()).text
    stubs = _wire_stubs(monkeypatch, query="per lavoro", history=older + _pair(user, prompt))
    await _run()
    data = stubs.rag_client.post.await_args.kwargs["json"]
    search = AsyncMock(return_value={"results": []})
    core = SimpleNamespace(
        retriever=SimpleNamespace(hybrid_search=search),
        curated_qa_grounding_block=AsyncMock(return_value=""),
    )
    response = await build_wa_package(WaPackageBuildRequest(**data), SimpleNamespace(core=core))
    question, evidence = support_inputs_from_wire(response.package_wire)
    assert "documenti" in question and "KITAS" in question and "lavoro" in question
    assert "visa_oracle" in {call.kwargs["collection_override"] for call in search.await_args_list}
    assert all(call.kwargs["query"] == question for call in search.await_args_list)
    assert evidence == ""


@pytest.mark.asyncio
async def test_a_documents_followup_remembers_the_purpose_the_customer_chose(monkeypatch):
    _wire_stubs(monkeypatch, query=_KITAS_OPEN)
    prompt = (await _run()).text
    history = _pair(_KITAS_OPEN, prompt) + _pair(
        "investitore", "Per il KITAS, la PT PMA ha un NIB."
    )
    stubs = _wire_stubs(monkeypatch, query="Quali documenti servono?", history=history)
    await _run()
    question = stubs.rag_client.post.await_args.kwargs["json"]["query"]
    assert "documenti" in question and "KITAS" in question and "investimento" in question


@pytest.mark.asyncio
async def test_alternative_choice_is_an_open_question_not_an_invented_category(monkeypatch):
    _wire_stubs(monkeypatch, query=_KITAS_OPEN)
    prompt = (await _run()).text
    stubs = _wire_stubs(monkeypatch, query="altro", history=_pair(_KITAS_OPEN, prompt))
    result = await _run()
    assert result.served_by == "scripted_clarification" and result.text != prompt
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_repeat_does_not_loop_on_the_same_kitas_menu(monkeypatch):
    user = "E quali documenti servono?"
    _wire_stubs(monkeypatch, query=user, history=_pair(_KITAS_OPEN, _KITAS_MENU))
    prompt = (await _run()).text
    stubs = _wire_stubs(monkeypatch, query=user, history=_pair(user, prompt))
    await _run()
    question = stubs.rag_client.post.await_args.kwargs["json"]["query"]
    assert "KITAS" in question and user in question


@pytest.mark.asyncio
@pytest.mark.parametrize("previous", ["Non voglio un KITAS", "KITAS o KITAP?", "KITAS and C1"])
async def test_no_choice_inferred_for_competing_or_negated_services(monkeypatch, previous):
    query = "E quali documenti servono?"
    stubs = _wire_stubs(monkeypatch, query=query, history=_pair(previous, _KITAS_MENU))
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == query


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        "Come si richiede il KITAS per mia moglie? Io lavoro a Bali.",
        "Mi serve il KITAS. Sono in pensione ma vorrei lavorare.",
        "Come si richiede il KITAS per lavoro da remoto?",
        "My spouse needs a KITAS. I work here.",
        "Istri saya perlu KITAS. Saya kerja di sini.",
        "I need a KITAS for remote work",
    ],
)
async def test_never_turn_incidental_words_into_a_visa_category(monkeypatch, message):
    history = _pair(message, "Parliamo del KITAS.")
    stubs = _wire_stubs(monkeypatch, query="E quali documenti servono?", history=history)
    result = await _run()
    assert result.served_by == "scripted_clarification"
    assert "KITAS" in result.text
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", ["lavoro", "per lavoro", "per il lavoro"])
async def test_purpose_choice_also_applies_to_a_repeated_opener(monkeypatch, reply):
    _wire_stubs(monkeypatch, query=_KITAS_OPEN)
    prompt = (await _run()).text
    history = _pair(_KITAS_OPEN, prompt)
    stubs = _wire_stubs(monkeypatch, query=reply, history=history)
    await _run()
    resolved = stubs.rag_client.post.await_args.kwargs["json"]["query"]
    assert "lavoro" in resolved
    stubs = _wire_stubs(monkeypatch, query=_KITAS_OPEN, history=history + _pair(reply, "Il KITAS di lavoro..."))
    await _run()
    assert stubs.rag_client.post.await_args.kwargs["json"]["query"] == resolved


@pytest.mark.asyncio
async def test_an_identity_question_is_served_from_the_script_before_any_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured on real delivery, 2026-09-15 15:47-15:49 WITA: "ciao tu sei
    Zantara?" and "ti ho chiesto chi sei tu?" both reached the package build,
    found no chunk that says who Zantara is, and terminalized as the ABSTAIN
    stub — the second reply in English, to a client writing Italian.

    The assertions that matter are the NEGATIVE ones, same shape as the
    greeting test right above: no build request, no broker offer. If the
    identity short-circuit is removed, `rag_client.post` is awaited and this
    test fails."""
    stubs = _wire_stubs(monkeypatch, query="ciao tu sei Zantara?")
    result = await _run()

    assert result.text is not None
    assert "Zantara" in result.text
    assert result.reason == "" and not result.stand_down and not result.fail
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_second_real_production_message_also_short_circuits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exact second message of the same production thread, "ti ho
    chiesto chi sei tu?" — it must resolve to the SAME Italian presentation,
    not the English fallback the production incident actually sent."""
    stubs = _wire_stubs(monkeypatch, query="ti ho chiesto chi sei tu?")
    result = await _run()

    assert result.text is not None
    assert result.text == wa_codex_leg.match_identity_question(
        "ti ho chiesto chi sei tu?"
    ).text
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_case_question_that_carries_an_identity_phrase_takes_the_normal_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence, and the expensive half: "cosa puoi fare per la mia PT PMA?"
    contains the identity phrase "cosa puoi fare" but is really about a case
    — the domain veto must win and the package build must still run."""
    stubs = _wire_stubs(monkeypatch, query="cosa puoi fare per la mia PT PMA?")
    await _run()

    stubs.rag_client.post.assert_awaited()


# ── gate 2d: the scripted human-handoff turn (B2.5-2) ───────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query", ["voglio parlare con una persona", "_voglio parlare con una persona_"]
)
async def test_a_human_handoff_request_is_served_from_the_script_before_any_io(
    monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    """A client who asks to speak to a person is the highest-intent message
    the bot ever receives. Same shape as the greeting/identity short-circuit
    tests above: the assertions that matter are the NEGATIVE ones — no
    build request, no broker offer — plus the POSITIVE one that a human was
    actually notified, not just told a client-facing lie."""
    stubs = _wire_stubs(monkeypatch, query=query)
    notify = AsyncMock(return_value=True)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text is not None
    # notified=True -> today's copy: the turn actually promises a colleague.
    assert result.text == wa_codex_leg.match_human_request(
        "voglio parlare con una persona"
    ).text
    assert result.reason == "" and not result.stand_down and not result.fail
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    notify.assert_awaited_once()
    assert notify.await_args.kwargs["thread_id"] == 7
    assert notify.await_args.kwargs["counterpart_phone"] == "628111"
    assert notify.await_args.kwargs["language"] == "it"


@pytest.mark.asyncio
async def test_two_authorities_match_human_request_wins_over_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """"are you human or can I talk to a person" matches BOTH
    `match_identity_question` and `match_human_request`. This pins the
    ORDER: human-request is checked first, so a lead is never silently
    reduced to a capability list with nobody notified."""
    _wire_stubs(monkeypatch, query="are you human or can I talk to a person")
    notify = AsyncMock(return_value=True)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    notify.assert_awaited_once()
    assert result.text == wa_codex_leg.match_human_request(
        "are you human or can I talk to a person"
    ).text
    assert result.text != wa_codex_leg.match_identity_question(
        "are you human or can I talk to a person"
    ).text


@pytest.mark.asyncio
async def test_human_handoff_notification_failure_does_not_lose_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The client's REPLY must never be lost because Brevo failed — the
    notification is wrapped at THIS call site precisely so an exception
    from `notify_human_handoff` cannot turn a served turn into a text=None
    fall-off (see `attempt()`'s broad except). But (round-1 cross-family
    review, 2026-09-25) the reply is no longer the "a colleague will
    contact you" confirmation on a failure — that would be the exact lie
    this whole PR exists to stop. It is the honest, no-one-was-notified
    variant instead."""
    _wire_stubs(monkeypatch, query="talk to a human")
    notify = AsyncMock(side_effect=RuntimeError("brevo down"))
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text is not None
    assert result.text == wa_codex_leg._human_handoff_unreachable_text("en")
    assert result.text != wa_codex_leg.match_human_request("talk to a human").text
    assert result.reason == "" and not result.stand_down and not result.fail
    notify.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_repeated_human_handoff_request_notifies_once_and_the_second_reply_is_also_confirmed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The dedup window lives inside `notify_human_handoff` (reused from
    `human_escalation_notifier`), not at this call site — this test proves
    the call site does not defeat it: two real calls through the actual
    (unmocked) notifier, second one inside the window, only the first
    accepts a send. Both replies are non-None AND (S1, round 3, corrected
    from the round-1 shape this test previously pinned) they ARE the SAME
    text: `notify_human_handoff`'s dedup-suppressed return is True, not
    False — a colleague WAS reached, by the first call, and the second
    request must not tell the client otherwise. `sent.assert_awaited_once()`
    is what actually proves no second email went out; the reply text is not
    the signal for that."""
    human_escalation_notifier._recent_escalations.clear()
    wa_human_handoff._recent_failed_attempts.clear()
    sent = AsyncMock(return_value=True)
    monkeypatch.setattr(
        "backend.services.integrations.wa_human_handoff.send_internal_email", sent
    )
    monkeypatch.setattr(
        "backend.services.integrations.wa_human_handoff._resolve_assignee",
        AsyncMock(return_value=(None, None)),
    )

    _wire_stubs(monkeypatch, query="talk to a human")
    first = await _run()
    _wire_stubs(monkeypatch, query="talk to a human")
    second = await _run()

    assert first.text is not None and second.text is not None
    assert first.text == wa_codex_leg.match_human_request("talk to a human").text
    assert second.text == wa_codex_leg.match_human_request("talk to a human").text
    assert second.text != wa_codex_leg._human_handoff_unreachable_text("en")
    sent.assert_awaited_once()


@pytest.mark.asyncio
async def test_human_handoff_notified_false_gets_the_honest_variant_in_indonesian(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A plain `False` return (no exception — e.g. both channels failed,
    per `notify_human_handoff`'s own delivery-truth contract) must ALSO get
    the honest variant, in the CLIENT's language, not just the exception
    path — and it must never claim a colleague was reached."""
    _wire_stubs(monkeypatch, query="saya mau bicara dengan konsultan soal KITAS saya")
    notify = AsyncMock(return_value=False)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text == wa_codex_leg._human_handoff_unreachable_text("id")
    assert result.text != wa_codex_leg.match_human_request(
        "saya mau bicara dengan konsultan soal KITAS saya"
    ).text
    notify.assert_awaited_once()


def test_human_handoff_unreachable_texts_name_the_direct_contact_not_a_promise() -> None:
    """Every honest-variant string: (1) reuses the ONE existing 'write to
    us' constant (`_FALLBACK_RECIPIENT`, imported from `wa_human_handoff` —
    nothing invented), and (2) never claims a colleague was told."""
    for language, text in wa_codex_leg._HUMAN_HANDOFF_UNREACHABLE_TEXTS.items():
        assert wa_codex_leg._FALLBACK_RECIPIENT in text, language
    # English/Indonesian pinned verbatim — the two the reviewer asked for.
    assert wa_codex_leg._HUMAN_HANDOFF_UNREACHABLE_TEXTS["en"] == (
        "I couldn't reach a colleague automatically just now. Please try "
        "again in a few minutes, or write directly to zero@balizero.com."
    )
    assert wa_codex_leg._HUMAN_HANDOFF_UNREACHABLE_TEXTS["id"] == (
        "Saya belum berhasil menghubungi kolega secara otomatis saat ini. "
        "Silakan coba lagi dalam beberapa menit, atau kirim email langsung "
        "ke zero@balizero.com."
    )


# ── gate 2e: the scripted caption-less-attachment turn (B2.5-3) ────────────
#
# Placement note for every test below: this turn is checked BEFORE
# `if not query:`, so it can only ever fire when `query == ""` — the
# greeting/identity/human-handoff matchers above all require non-empty text
# and can never collide with it.


@pytest.mark.asyncio
async def test_a_caption_less_image_is_served_from_the_script_and_a_human_is_notified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The measured production defect (thread 394, inbound 899/901,
    2026-09-20): a bound inbound with `media_type='image'` and an empty
    body used to fall through to `no_customer_message` and burn the full
    retry ladder in silence. Same shape as the human-handoff turn's own
    guilt test: negative assertions (no build, no offer) plus the positive
    one that a human was actually notified, with the media-specific
    `reason`."""
    stubs = _wire_stubs(monkeypatch, query="", media_type="image")
    notify = AsyncMock(return_value=True)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text is not None
    assert result.served_by == "scripted_media_ack"
    assert result.reason == "" and not result.stand_down and not result.fail
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()
    notify.assert_awaited_once()
    assert notify.await_args.kwargs["thread_id"] == 7
    assert notify.await_args.kwargs["counterpart_phone"] == "628111"
    assert notify.await_args.kwargs["reason"] == "media_attachment_no_caption"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "media_type", ["image", "document", "audio", "video", "sticker", "unsupported"]
)
async def test_every_catalogued_media_type_is_served_from_the_script(
    monkeypatch: pytest.MonkeyPatch, media_type: str
) -> None:
    stubs = _wire_stubs(monkeypatch, query="", media_type=media_type)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", AsyncMock(return_value=True))

    result = await _run()

    assert result.text is not None
    assert result.served_by == "scripted_media_ack"
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_an_attachment_with_a_caption_takes_the_normal_route(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence: a real caption makes `query` non-empty, so the media-ack
    check's own `not query` guard steps aside and the package build runs
    exactly as before — an image is not, by itself, a reason to short-
    circuit. This exercises the LEG's own boundary at the bound context it
    is handed; whether ingestion actually populates `body` with a caption
    on a non-text message is a SEPARATE, known gap
    (`whatsapp_chat.py::_handle_meta_inbox_message` fills `body` only for
    `type == "text"`, ~:1227) — out of scope here, see the module-level
    comment above `_MEDIA_ACK_TYPES`."""
    stubs = _wire_stubs(
        monkeypatch, query="what is this document about?", media_type="document"
    )
    await _run()

    stubs.rag_client.post.assert_awaited()


@pytest.mark.asyncio
async def test_a_plain_text_message_is_unaffected_by_the_media_ack_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence: an ordinary text message (`media_type='text'`) takes the
    normal route untouched, same as every pre-existing test in this file."""
    stubs = _wire_stubs(monkeypatch, query="what is a KITAS?", media_type="text")
    await _run()

    stubs.rag_client.post.assert_awaited()


@pytest.mark.asyncio
async def test_a_thread_with_genuinely_no_customer_inbound_still_falls_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence: no anchor at all leaves `media_type=None` (the
    `BoundThreadContext` default), which is not in `_MEDIA_ACK_TYPES` — the
    row still falls off as `no_customer_message`, unchanged from before this
    turn existed (see `test_no_customer_message_falls_off_before_http`,
    which exercises the same default implicitly)."""
    stubs = _wire_stubs(monkeypatch, query="", media_type=None)
    result = await _run()

    assert result.reason == "no_customer_message"
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_media_ack_notification_failure_still_serves_the_same_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wording rule (hard, corrected 2026-09-25 review): `notify_human_
    handoff` can return True on a dedup-suppressed call or on an email
    `send_internal_email(..., raise_on_failure=False)` swallowed — so the
    reply text must NEVER brand on the return value at all, success or
    failure. A raised exception — same shape as `test_human_handoff_
    notification_failure_does_not_lose_the_confirmation` above — must never
    lose the scripted reply, and the served text is IDENTICAL to the
    success case below."""
    stubs = _wire_stubs(monkeypatch, query="", media_type="image")
    notify = AsyncMock(side_effect=RuntimeError("brevo down"))
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", notify)

    result = await _run()

    assert result.text == wa_codex_leg._MEDIA_ACK_TEXTS["en"]
    assert result.reason == "" and not result.stand_down and not result.fail
    notify.assert_awaited_once()
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_media_ack_notification_success_serves_the_same_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(monkeypatch, query="", media_type="image")
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", AsyncMock(return_value=True))

    result = await _run()

    assert result.text == wa_codex_leg._MEDIA_ACK_TEXTS["en"]
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.parametrize("language", sorted(wa_codex_leg._MEDIA_ACK_TEXTS))
def test_no_media_ack_text_claims_a_colleague_was_notified(language: str) -> None:
    """Review finding F2: `notify_human_handoff`'s success return does not
    prove delivery, so no language's copy may claim one — checked against
    the actual per-language word for "colleague", not just the English
    one (guard family #3: an under-match here would let a translated claim
    slip past an English-only substring check)."""
    colleague_word = {
        "en": "colleague",
        "id": "kolega",
        "it": "collega",
        "ru": "коллег",
        "uk": "колег",
    }[language]
    text_lower = wa_codex_leg._MEDIA_ACK_TEXTS[language].lower()
    assert colleague_word not in text_lower, (
        f"{language} media-ack text claims a colleague was notified: "
        f"{wa_codex_leg._MEDIA_ACK_TEXTS[language]!r}"
    )


@pytest.mark.asyncio
async def test_media_ack_language_comes_from_the_latest_prior_customer_text_turn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The empty-bodied attachment itself carries no language signal — the
    turn must look at the bound history, newest customer turn first, same
    order `_maybe_send_apology`'s history fallback uses."""
    history = [
        {"role": "user", "content": "ciao, quanto costa una PT PMA?"},
        {"role": "assistant", "content": "Il costo dipende dal pacchetto scelto."},
    ]
    stubs = _wire_stubs(monkeypatch, query="", media_type="image", history=history)
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", AsyncMock(return_value=True))

    result = await _run()

    assert result.text == wa_codex_leg._MEDIA_ACK_TEXTS["it"]
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_media_ack_language_falls_back_to_english_with_no_classifiable_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No customer turn classifies (empty history) — falls to the fixed
    English default, never a guess, same last-resort shape as
    `_apology_text`'s own English default."""
    stubs = _wire_stubs(monkeypatch, query="", media_type="sticker", history=[])
    monkeypatch.setattr(wa_codex_leg, "notify_human_handoff", AsyncMock(return_value=True))

    result = await _run()

    assert result.text == wa_codex_leg._MEDIA_ACK_TEXTS["en"]
    stubs.rag_client.post.assert_not_awaited()


# ── gate 3: the package build ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_customer_message_falls_off_before_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(monkeypatch, query="")
    result = await _run()
    assert result.reason == "no_customer_message"
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_customer_message_records_a_durable_fall_off_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Migration 290 — the exact shape measured live 2026-08-27 (outbox row
    346: generation_route stayed NULL, no broker_jobs row was ever created,
    because the fall-off happened at one of the PRE-OFFER conditions). This
    pins that a pre-offer fall-off writes a normalized, bounded reason to
    wa_outbox — not just an in-memory CodexLegResult that a log line loses
    a minute later. Without the write in attempt()'s wrapper this test
    fails: no execute() call ever mentions the column."""
    conn = ScriptedConn()
    stubs = _wire_stubs(monkeypatch, query="")
    result = await _run(conn=conn)
    assert result.reason == "no_customer_message"
    assert conn.sql_contains("generation_fall_off_reason")
    [written] = [
        args
        for sql, args in conn.executed
        if "generation_fall_off_reason" in sql
    ]
    assert written == (42, "standing_no_customer_message")
    stubs.rag_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_unbuildable_falls_off_offer_never_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(
        monkeypatch,
        build={"package_wire": None, "package_hash": None, "unbuildable": "greeting"},
    )
    result = await _run()
    assert result.reason == "unbuildable:greeting"
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("unbuildable_reason", "expected_stored"),
    [
        ("greeting_domain", "package_unbuildable_greeting_domain"),
        ("no_collections", "package_unbuildable_no_collections"),
        ("dlp_error", "package_unbuildable_dlp_error"),
    ],
)
async def test_unbuildable_sub_reason_recorded_distinctly(
    monkeypatch: pytest.MonkeyPatch,
    unbuildable_reason: str,
    expected_stored: str,
) -> None:
    """Migration 291: the codex leg's three PackageUnbuildable sub-reasons
    must each land in their own DB value, not collapse into the single
    "package_unbuildable" bucket the way they did before this migration
    (2026-08-27, measured live: wa_outbox row 348 fell off
    "package_unbuildable" and the sub-reason — WHICH of greeting_domain /
    no_collections / dlp_error fired — was already gone from Fly's ~60s
    log retention by the time anyone looked, twice)."""
    conn = ScriptedConn()
    _wire_stubs(
        monkeypatch,
        build={
            "package_wire": None,
            "package_hash": None,
            "unbuildable": unbuildable_reason,
        },
    )
    result = await _run(conn=conn)
    assert result.reason == f"unbuildable:{unbuildable_reason}"
    [written] = [
        args for sql, args in conn.executed if "generation_fall_off_reason" in sql
    ]
    assert written == (42, expected_stored)


@pytest.mark.asyncio
async def test_unbuildable_unrecognized_sub_reason_falls_back_to_generic_bucket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A PackageUnbuildable reason not yet in `_UNBUILDABLE_SUB_REASON_MAP`
    (a future sub-reason nobody has taught this module yet) must still
    land somewhere DISTINCTLY LABELED as "an unbuildable package", not in
    the module-wide "unknown" bucket a genuinely uncatalogued reason HEAD
    gets — the head here ("unbuildable") is perfectly well known, only the
    sub-reason is new."""
    conn = ScriptedConn()
    _wire_stubs(
        monkeypatch,
        build={
            "package_wire": None,
            "package_hash": None,
            "unbuildable": "some_future_reason",
        },
    )
    result = await _run(conn=conn)
    assert result.reason == "unbuildable:some_future_reason"
    [written] = [
        args for sql, args in conn.executed if "generation_fall_off_reason" in sql
    ]
    assert written == (42, "package_unbuildable")


@pytest.mark.asyncio
async def test_build_http_error_falls_off(monkeypatch: pytest.MonkeyPatch) -> None:
    stubs = _wire_stubs(monkeypatch, build_exc=RuntimeError("conn refused"))
    result = await _run()
    assert result.reason == "package_build_error"
    stubs.offer_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_build_contract_break_missing_wire_falls_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """200 with neither the wire nor an unbuildable reason is a contract
    break — never offered."""
    stubs = _wire_stubs(
        monkeypatch,
        build={"package_wire": None, "package_hash": None, "unbuildable": None},
    )
    result = await _run()
    assert result.reason == "build_contract_break"
    stubs.offer_job.assert_not_awaited()


# ── gate 4: the offer ───────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    [
        OfferOutcome.BROKER_ABSENT,
        OfferOutcome.BREAKER_OPEN,
        OfferOutcome.QUEUE_FULL,
        OfferOutcome.ALREADY_SPENT,
        OfferOutcome.FENCE_LOST,
        OfferOutcome.LEGS_EXHAUSTED,
    ],
)
async def test_every_non_offered_outcome_falls_off_without_waiting(
    monkeypatch: pytest.MonkeyPatch, outcome: OfferOutcome
) -> None:
    """Chaos rows 2/9: every admission refusal is a route decision, not an
    error — straight to Gemini, no wait, no consume, no fold. LEGS_EXHAUSTED
    (spec gradino 2/5) joins this set: named distinctly from ALREADY_SPENT
    in the reason string, but the same fall-off shape until Gemini itself
    is retired from this channel."""
    stubs = _wire_stubs(monkeypatch, offer=OfferResult(outcome))
    result = await _run()
    assert result.text is None and not result.stand_down
    assert result.reason == f"offer:{outcome.value}"
    stubs.wait_for_job.assert_not_awaited()
    stubs.consume_result.assert_not_awaited()
    stubs.record_breaker_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_legs_exhausted_offer_refusal_records_a_durable_fall_off_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Migration 290, offer-refusal half of the mandate (as opposed to the
    pre-offer half pinned above): LEGS_EXHAUSTED is named distinctly in the
    log/CodexLegResult.reason (spec gradino 2/5) but normalizes to the same
    bounded 'offer_refused' category as every other non-OFFERED/REATTACHED
    outcome — the DB column is a small closed vocabulary, not a mirror of
    every offer outcome string. Without the write this test fails: no
    execute() call ever mentions the column."""
    conn = ScriptedConn()
    stubs = _wire_stubs(monkeypatch, offer=OfferResult(OfferOutcome.LEGS_EXHAUSTED))
    result = await _run(conn=conn)
    assert result.reason == "offer:legs_exhausted"
    [written] = [
        args
        for sql, args in conn.executed
        if "generation_fall_off_reason" in sql
    ]
    assert written == (42, "offer_refused")
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_offer_passes_wire_hash_and_epoch_verbatim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The sealed envelope crosses untouched: offer_job receives EXACTLY the
    builder's wire string and hash — any re-serialization here would break
    the byte-fidelity contract PR-2 r4/r5 established."""
    stubs = _wire_stubs(monkeypatch)
    await _run()
    kwargs = stubs.offer_job.await_args.kwargs
    assert kwargs["package"] == _GOOD_BUILD["package_wire"]
    assert kwargs["package_hash"] == _GOOD_BUILD["package_hash"]
    assert kwargs["thread_epoch"] == 3
    assert '"context_length": 2' in kwargs["evidence_inputs"]


# ── wait / consume ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("wait_result", "expected_prefix"),
    [
        (WaitResult(WaitOutcome.FAILED, error_class="exec_timeout"), "wait:failed"),
        (WaitResult(WaitOutcome.DEADLINE), "wait:deadline"),
    ],
)
async def test_wait_failed_and_deadline_fall_off_without_consume_or_fold(
    monkeypatch: pytest.MonkeyPatch,
    wait_result: WaitResult,
    expected_prefix: str,
) -> None:
    """Chaos row 7 + breaker doctrine: FAILED/DEADLINE were folded by their
    transition owners — the worker adds NO second fold and simply falls off."""
    stubs = _wire_stubs(monkeypatch, wait=wait_result)
    result = await _run()
    assert result.text is None and not result.stand_down
    assert result.reason.startswith(expected_prefix)
    stubs.consume_result.assert_not_awaited()
    stubs.discard_completion.assert_not_awaited()
    stubs.record_breaker_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_completed_with_takeover_drift_discards_and_stands_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec 2.3: a takeover during exec means the completion must never be
    sent AND must never trigger a fresh generation. The verdict is ATOMIC
    (Codex r2 finding 3): fenced outbox abort + discard + ledger sentinel
    in one transaction, owned by the leg."""
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": True, "handling_version": 3},
            {"id": 42},  # atomic stand-down abort: fenced RETURNING
        ]
    )
    result = await _run(conn=conn)
    assert result.stand_down is True
    assert result.text is None
    stubs.discard_completion.assert_awaited_once()
    assert stubs.discard_completion.await_args.kwargs["reason"] == "takeover"
    stubs.consume_result.assert_not_awaited()
    # B2.5 (migration 318): the atomic abort now sets the fall-off reason
    # in the SAME statement — "UPDATE wa_outbox" and "SET status = 'failed'"
    # are no longer on one line, so pin the clauses that survive separately
    # (same pattern the B2.3b carrier comment above already established).
    assert conn.sql_contains("SET status = 'failed'")
    assert conn.sql_contains("generation_fall_off_reason = 'stand_down_drift'")
    assert conn.sql_contains("aborted_human_takeover_codex_drift")


@pytest.mark.asyncio
async def test_completed_with_epoch_drift_discards_and_stands_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A takeover+RELEASE during exec leaves human_handling false but moves
    handling_version — the epoch comparison catches what the boolean
    cannot."""
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": False, "handling_version": 4},
            {"id": 42},  # atomic stand-down abort: fenced RETURNING
        ]
    )
    result = await _run(conn=conn)
    assert result.stand_down is True
    stubs.discard_completion.assert_awaited_once()
    stubs.consume_result.assert_not_awaited()
    assert conn.sql_contains("aborted_human_takeover_codex_drift")


@pytest.mark.asyncio
async def test_completed_fresh_consumes_and_returns_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text == "the broker reply"
    assert result.stand_down is False
    stubs.discard_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_consume_lost_falls_off_without_second_fold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Losing the reaper's dead-consumer race is a fall-off, not a fold —
    the job's fold already happened at its transition."""
    stubs = _wire_stubs(monkeypatch, consume=None)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text is None and not result.stand_down
    assert result.reason == "consume_lost"
    stubs.record_breaker_result.assert_not_awaited()


# ── the never-raises contract ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_attempt_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """A PRE-OFFER escape from the leg is a fall-off, never an exception
    into the worker's retry ladder — before the offer nothing durable
    exists, so Gemini in the same claim is safe."""
    stubs = _wire_stubs(monkeypatch)
    stubs.load_thread_context.side_effect = RuntimeError("boom")
    result = await _run()
    assert result.text is None and not result.stand_down and not result.fail
    assert result.reason == "internal_error:RuntimeError"


@pytest.mark.asyncio
async def test_fall_off_reason_recording_failure_never_blocks_the_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mandate constraint 4: writing the durable reason must never be able
    to fail the send. A DB acquire that raises on the record-write's own
    connection must not surface — attempt() still returns the SAME
    fall-off result it would have returned had the write succeeded."""
    stubs = _wire_stubs(monkeypatch, query="")
    # window_margin/no_customer_message do zero pool.acquire() calls of
    # their own before returning — the record write is the FIRST and ONLY
    # acquire on this path, so `enter_exc_on_acquire=1` targets exactly it.
    pool = _FakePool(ScriptedConn(), enter_exc_on_acquire=1)
    result = await _run(pool=pool)
    assert result.text is None and not result.stand_down and not result.fail
    assert result.reason == "no_customer_message"
    stubs.rag_client.post.assert_not_awaited()


def test_fall_off_reason_map_covers_every_reason_the_module_can_emit() -> None:
    """The map must not be able to rot in silence — which is exactly what
    this PR exists to prevent. `_normalize_fall_off_reason` maps anything
    it does not recognise to "unknown" (correct runtime behaviour: it must
    never raise), which means a NEW ``CodexLegResult(fail="something_new:...")``
    added later, with nobody teaching `_FALL_OFF_REASON_PREFIX_MAP` its
    head, goes red NOWHERE at import or unit-test time — the column just
    quietly fills with "unknown", and "why didn't ChatGPT answer this one?"
    is unanswered again, this time disguised as a populated column.

    So this test extracts, from the SOURCE (not a hand-copied list, which
    would itself be a proof that cannot fail when it drifts from the code),
    every reason head the module's ``CodexLegResult(...)`` call sites can
    actually produce, plus the one literal `raw_reason=` the worker passes
    directly (the sole condition the leg itself never sees), and asserts
    each one is a real key in the map.
    """
    import ast
    from pathlib import Path

    from backend.services.integrations import wa_outbox_worker

    def _head_of(value: ast.expr) -> str:
        """The exact head `_normalize_fall_off_reason` would compute at
        runtime for the literal (or literal-prefixed f-string) this AST
        node represents — mirroring `raw.split(":", 1)[0]` on the STATIC
        leading text, since every interpolation in this module's reason
        strings comes after the first literal segment (never inside it)."""
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return value.value.split(":", 1)[0]
        if isinstance(value, ast.JoinedStr) and value.values:
            first = value.values[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                return first.value.split(":", 1)[0]
        raise AssertionError(
            f"cannot statically extract a reason head from {ast.dump(value)} "
            "— teach this helper the new shape before trusting the coverage "
            "assertion below"
        )

    assert wa_codex_leg.__file__ is not None
    tree = ast.parse(Path(wa_codex_leg.__file__).read_text(encoding="utf-8"))

    heads: set[str] = set()
    result_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "CodexLegResult"
    ]
    assert result_calls, "the module no longer constructs CodexLegResult — retarget this guard"
    for call in result_calls:
        by_kw = {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}
        if "text" in by_kw:
            # The ONE success shape (`text=result.text, reason="completed"`)
            # — never written to the DB (attempt() only records when
            # result.text is None), so "completed" is deliberately excluded
            # from the coverage requirement below.
            continue
        for kw_name in ("reason", "fail"):
            if kw_name in by_kw:
                heads.add(_head_of(by_kw[kw_name]))

    assert wa_outbox_worker.__file__ is not None
    worker_tree = ast.parse(Path(wa_outbox_worker.__file__).read_text(encoding="utf-8"))
    worker_calls = [
        node
        for node in ast.walk(worker_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "record_fall_off_reason"
    ]
    assert worker_calls, (
        "the worker no longer calls record_fall_off_reason directly — "
        "retarget this guard (condition 2, provider_not_codex, is the ONE "
        "reason the leg itself never emits)"
    )
    for call in worker_calls:
        by_kw = {kw.arg: kw.value for kw in call.keywords if kw.arg is not None}
        if "raw_reason" in by_kw and isinstance(by_kw["raw_reason"], ast.Constant):
            heads.add(_head_of(by_kw["raw_reason"]))
        # A non-literal raw_reason (the wrapper's own `result.fail or
        # result.reason` call inside wa_codex_leg.py) contributes nothing
        # NEW here — its possible values are already the CodexLegResult
        # heads collected above.

    assert heads, "extraction found nothing — the AST walk is broken, not the coverage"
    missing = {h for h in heads if h not in wa_codex_leg._FALL_OFF_REASON_PREFIX_MAP}
    assert not missing, (
        f"these reason heads are emitted by the module but have no entry in "
        f"_FALL_OFF_REASON_PREFIX_MAP — they would silently normalize to "
        f"'unknown': {sorted(missing)}"
    )


def test_normalize_fall_off_reason_unrecognized_head_defaults_to_unknown() -> None:
    """The coverage guard above proves every head the module CAN emit today
    has a map entry — it says nothing about what happens the day a NEW,
    not-yet-catalogued head shows up (a genuinely new failure mode, or a
    caller that got the string wrong). That path is this function's
    `.get(head, "unknown")` fallback, and nothing else in this file drives
    it: `_normalize_fall_off_reason` itself is never called directly
    anywhere in the suite. Left uncovered, a mutation of that literal
    default (e.g. to some other bounded-looking string) would leave all
    138 tests in this file's suite green while the DB CHECK constraint on
    ``generation_fall_off_reason`` (exactly 20 allowed values, see the
    module docstring) started rejecting every genuinely-new reason instead
    of gracefully bucketing it under "unknown" — silently reintroducing
    the blindness this column exists to end.
    """
    # A colon-delimited head that is not a key in the map.
    assert wa_codex_leg._normalize_fall_off_reason("totally_unheard_of_reason:detail") == "unknown"
    # No colon at all — the whole string is the head, still unrecognized.
    assert wa_codex_leg._normalize_fall_off_reason("totally_unheard_of_reason") == "unknown"
    # Falsy input takes the function's earlier explicit `if not raw` branch
    # rather than reaching the map lookup at all — cover it too so the
    # function's full return contract (never raises, always "unknown" for
    # anything it cannot place) is proven, not just the map-lookup tail.
    assert wa_codex_leg._normalize_fall_off_reason("") == "unknown"


# ── the offer boundary is fail-closed (Codex r3) ────────────────────────────


@pytest.mark.asyncio
async def test_offer_exception_is_uncertain_never_a_fall_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Once offer_job has begun, an exception's transactional outcome is
    uncertain — the job may be committed. Falling off would run Gemini in
    this claim beside a durable job, skipping the drift protocol; the
    retry ladder resolves it (ALREADY_SPENT or a fresh offer)."""
    stubs = _wire_stubs(monkeypatch)
    stubs.offer_job.side_effect = RuntimeError("boom")
    result = await _run()
    assert result.fail == "offer_uncertain:RuntimeError"
    assert result.text is None and not result.stand_down
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_connection_release_failure_after_offered_is_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Codex r3 shape verbatim: offer_job returns OFFERED, then the
    pool-acquire block's EXIT raises during connection release. The offer
    is durable — this must take the retry ladder, never Gemini."""
    stubs = _wire_stubs(monkeypatch)
    pool = _FakePool(ScriptedConn(), release_exc_on_acquire=1)
    result = await _run(pool=pool)
    assert result.fail == "offer_uncertain:RuntimeError"
    stubs.offer_job.assert_awaited_once()
    stubs.wait_for_job.assert_not_awaited()
    stubs.consume_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_offer_acquire_entry_failure_is_a_certain_fall_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex r4 finding 2: failing to ENTER the acquire means offer_job
    never ran — nothing durable exists, so burning a retry attempt would
    be wrong. Certain outcome: fall off to Gemini in the same claim."""
    stubs = _wire_stubs(monkeypatch)
    pool = _FakePool(ScriptedConn(), enter_exc_on_acquire=1)
    result = await _run(pool=pool)
    assert result.reason == "offer_acquire_error:RuntimeError"
    assert not result.fail and not result.stand_down
    stubs.offer_job.assert_not_awaited()
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_release_failure_after_certain_non_offered_keeps_the_outcome(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex r4 finding 2: a known non-OFFERED admission verdict is
    CERTAIN — a release failure after it must not launder it into
    offer_uncertain and burn a retry attempt."""
    stubs = _wire_stubs(
        monkeypatch, offer=OfferResult(OfferOutcome.BROKER_ABSENT)
    )
    pool = _FakePool(ScriptedConn(), release_exc_on_acquire=1)
    result = await _run(pool=pool)
    assert result.reason == "offer:broker_absent"
    assert not result.fail
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancellation_during_offer_releases_the_connection_and_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex r5: CancelledError is a BaseException — a manual __aexit__
    call outside a finally would be SKIPPED by cancellation during
    offer_job, leaving the connection checked out and hanging
    pool.close() at shutdown. The real async-with must release exactly
    once, and the cancellation must PROPAGATE (never be swallowed into a
    fall-off or fail)."""
    import asyncio

    stubs = _wire_stubs(monkeypatch)
    stubs.offer_job.side_effect = asyncio.CancelledError()
    pool = _FakePool(ScriptedConn())
    with pytest.raises(asyncio.CancelledError):
        await _run(pool=pool)
    assert pool.acquired == 1
    assert pool.released == 1
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_release_failure_cannot_replace_a_propagating_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex r6: when the release raises a plain Exception WHILE a
    CancelledError is propagating out of offer_job, PEP 3134 chaining
    makes the release error replace the cancellation — an outer
    except-Exception would swallow it into a fail and the worker would
    retry instead of stopping. The leg must restore and re-raise the
    cancellation."""
    import asyncio

    stubs = _wire_stubs(monkeypatch)
    stubs.offer_job.side_effect = asyncio.CancelledError()
    pool = _FakePool(ScriptedConn(), release_exc_on_error_exit=1)
    with pytest.raises(asyncio.CancelledError):
        await _run(pool=pool)
    assert pool.released == 1
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_offered_without_job_id_is_a_contract_break_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex r4 finding 1: OFFERED with no id is a broken transport
    contract over a possibly-durable job — Gemini beside it could never
    be waited on, consumed or discarded. Retry ladder, never fall-off."""
    stubs = _wire_stubs(monkeypatch, offer=OfferResult(OfferOutcome.OFFERED))
    result = await _run()
    assert result.fail == "offer_contract_break:missing_job_id"
    assert result.text is None and not result.stand_down
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_offered_without_thread_epoch_is_a_contract_break_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same contract-break class as a missing job_id (Codex r4 finding 1):
    without thread_epoch the post-completion drift check has nothing safe
    to fence against, so this must fail closed before ever waiting."""
    stubs = _wire_stubs(
        monkeypatch,
        offer=OfferResult(OfferOutcome.OFFERED, job_id=uuid.uuid4(), thread_epoch=None),
    )
    result = await _run()
    assert result.fail == "offer_contract_break:missing_thread_epoch"
    assert result.text is None and not result.stand_down
    stubs.wait_for_job.assert_not_awaited()


@pytest.mark.asyncio
async def test_reattached_proceeds_to_wait_like_offered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REATTACHED is the fix for the historical bug: a retry offer on a
    row whose prior codex leg is still alive gets that job's id back and
    must wait/consume/finalize it exactly like a fresh OFFERED — never
    fall off and lose it to Gemini."""
    job_id = uuid.uuid4()
    stubs = _wire_stubs(
        monkeypatch,
        offer=OfferResult(OfferOutcome.REATTACHED, job_id=job_id, thread_epoch=3),
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text == "the broker reply"
    assert result.stand_down is False
    stubs.wait_for_job.assert_awaited_once()
    assert stubs.wait_for_job.await_args.args[1] == job_id
    stubs.consume_result.assert_awaited_once()


@pytest.mark.asyncio
async def test_reattach_drift_check_fences_on_the_jobs_own_epoch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The critical correctness case: a REATTACHED job's post-completion
    drift check must compare against the PRIOR leg's own frozen
    thread_epoch (offer.thread_epoch), never this claim's freshly-read
    local epoch. Here the CURRENT claim's thread reads handling_version=5
    (it started later than the original leg), the reattached job was
    actually offered under epoch=3, and the thread's live handling_version
    is STILL 3 (nothing moved since the original offer) — using the local
    epoch (5) would wrongly declare drift and discard a perfectly valid
    completion; using the job's own epoch (3) correctly finds none."""
    job_id = uuid.uuid4()
    stubs = _wire_stubs(
        monkeypatch,
        offer=OfferResult(OfferOutcome.REATTACHED, job_id=job_id, thread_epoch=3),
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn, thread=_thread(handling_version=5))
    assert result.text == "the broker reply"
    assert result.stand_down is False
    stubs.discard_completion.assert_not_awaited()


@pytest.mark.asyncio
async def test_reattach_drift_check_still_catches_real_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INNOCENCE for the above: if the thread's live handling_version has
    actually moved PAST the reattached job's own frozen epoch, the drift
    check must still fire — the fix narrows WHICH epoch is authoritative,
    it does not disable the protocol."""
    job_id = uuid.uuid4()
    stubs = _wire_stubs(
        monkeypatch,
        offer=OfferResult(OfferOutcome.REATTACHED, job_id=job_id, thread_epoch=3),
    )
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": False, "handling_version": 4},  # moved past 3
            {"id": 42},  # atomic stand-down abort: fenced RETURNING
        ]
    )
    result = await _run(conn=conn, thread=_thread(handling_version=5))
    assert result.stand_down is True
    assert result.text is None
    stubs.discard_completion.assert_awaited_once()
    stubs.consume_result.assert_not_awaited()


def test_stub_namespace_mirrors_the_real_module() -> None:
    """The stub in _wire_stubs must name only attributes the real wa_broker
    exports — a fake speaking an invented vocabulary proves nothing (W114)."""
    for name in (
        "OfferOutcome",
        "OfferResult",
        "WaitOutcome",
        "WaitResult",
        "deadline_seconds",
        "offer_job",
        "wait_for_job",
        "consume_result",
        "discard_completion",
        "record_breaker_result",
    ):
        assert hasattr(wa_broker, name), f"stub names {name}, real module does not"


# ── gate 0: the autoreply kill switch (Codex r1 finding 2) ──────────────────


@pytest.mark.asyncio
async def test_autoreply_off_falls_off_before_any_io(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WA_INBOX_BOT_AUTOREPLY off must silence the codex route exactly as it
    silences the Gemini one: the leg steps aside with zero IO, the worker
    proceeds to bot_generate_fn, and ITS first statement raises the
    BotStandingCondition that owns this switch. Innocence is every other
    test in this file (the harness arms the flag)."""
    stubs = _wire_stubs(monkeypatch)
    monkeypatch.delenv("WA_INBOX_BOT_AUTOREPLY")
    result = await _run()
    assert result.text is None and not result.stand_down and not result.fail
    assert result.reason == "autoreply_disabled"
    stubs.load_thread_context.assert_not_awaited()
    stubs.rag_client.post.assert_not_awaited()
    stubs.offer_job.assert_not_awaited()


# ── finalization (Codex r1 finding 1) ───────────────────────────────────────


@pytest.mark.asyncio
async def test_served_text_is_the_finalized_text_not_the_raw_completion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The consumed completion is NEVER returned raw — what the worker sends
    is finalize_wa_answer's output (mutation pin: deleting the finalize call
    would return 'the broker reply' here and go red)."""
    stubs = _wire_stubs(
        monkeypatch,
        finalize=FinalizeResult(outcome=FinalizeOutcome.SEND, text="FINALIZED"),
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text == "FINALIZED"
    stubs.finalize.assert_awaited_once()


@pytest.mark.asyncio
async def test_finalize_receives_codex_provider_and_the_frozen_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The pipeline runs in its fail-closed codex configuration: provider
    'codex', secret_scan armed, price sources from the SAME wire the
    executor answered from, and the abstain verdict inputs from the FROZEN
    evidence — never recomputed."""
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    await _run(conn=conn)
    kwargs = stubs.finalize.await_args.kwargs
    assert kwargs["provider"] == "codex"
    assert kwargs["secret_scan"] is True
    assert "KITAS costs Rp 12.000.000" in kwargs["price_sources"]
    # the whole price list, though this question finds no row: VOA and its extension
    assert {("IDR", 750_000)} in kwargs["price_rows"] and {("IDR", 850_000)} in kwargs["price_rows"]
    assert callable(kwargs["tell_a_human"])
    assert kwargs["query"] == "what is a KITAS?"
    assert kwargs["data"]["answer"] == "the broker reply"
    assert kwargs["data"]["abstain"] is False
    assert kwargs["data"]["context_length"] == 2
    assert kwargs["data"]["evidence_score"] == 0.85


@pytest.mark.asyncio
async def test_finalize_receives_env_derived_canary_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR-6 canary wiring (spec 4.3): the values planted in the
    zantara-codex sandbox arrive as the WA_CODEX_CANARY_TOKENS Fly secret
    and MUST reach finalize's canary scan — an empty tuple here means the
    canary half of the tripwire is silently disarmed."""
    monkeypatch.setenv("WA_CODEX_CANARY_TOKENS", "canary-alpha-1, canary-beta-2 ,")
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    await _run(conn=conn)
    kwargs = stubs.finalize.await_args.kwargs
    assert kwargs["canary_tokens"] == ("canary-alpha-1", "canary-beta-2")


@pytest.mark.asyncio
async def test_no_canary_env_passes_an_empty_tuple_scan_still_armed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence: unset env is a legal state (pre-provisioning) — empty
    canaries, but secret_scan stays True (the pattern half never disarms)."""
    monkeypatch.delenv("WA_CODEX_CANARY_TOKENS", raising=False)
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    await _run(conn=conn)
    kwargs = stubs.finalize.await_args.kwargs
    assert kwargs["canary_tokens"] == ()
    assert kwargs["secret_scan"] is True


@pytest.mark.asyncio
async def test_finalize_defect_falls_off_to_gemini(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Spec 2.3 TEXT_DEFECT: a defective codex text fails off so the Gemini
    leg regenerates and re-enters the same pipeline — never sent, never a
    stand-down, never the retry ladder."""
    stubs = _wire_stubs(
        monkeypatch,
        finalize=FinalizeResult(
            outcome=FinalizeOutcome.DEFECT,
            defect_reason="oversized_output",
            defect_message="too long",
        ),
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text is None and not result.stand_down and not result.fail
    assert result.reason == "finalize:oversized_output"
    stubs.record_breaker_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_finalize_blank_send_text_falls_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Defensive: SEND promises non-empty text; a blank slipping through
    would otherwise read falsy in the worker and cascade into a Gemini
    generation AFTER a consumed completion."""
    stubs = _wire_stubs(
        monkeypatch,
        finalize=FinalizeResult(outcome=FinalizeOutcome.SEND, text="   "),
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text is None and not result.stand_down
    assert result.reason == "finalize:blank_send_text"
    assert stubs.finalize.await_count == 1


# ── post-completion verification is fail-closed (Codex r1 finding 3) ────────


@pytest.mark.asyncio
async def test_drift_reread_failure_fails_closed_not_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A completion exists and drift can no longer be ruled out: a broken
    drift re-read must take the worker's retry ladder (fail), NEVER an
    in-claim fall-off that would let Gemini answer from the pre-drift
    thread snapshot with the drift check silently skipped."""
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(fetchrow_exc=RuntimeError("pg gone"))
    result = await _run(conn=conn)
    assert result.fail == "post_completion:RuntimeError"
    assert result.text is None and not result.stand_down
    assert result.reason == ""
    stubs.consume_result.assert_not_awaited()
    stubs.record_breaker_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_discard_failure_after_detected_drift_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drift WAS detected but the discard broke: neither a stand-down (the
    completion is still pending-consume) nor a fall-off (fail-open) — the
    retry ladder re-claims with a fresh thread read. The transaction rolls
    the fenced abort back with it, so the row is still claimable."""
    stubs = _wire_stubs(monkeypatch)
    stubs.discard_completion.side_effect = RuntimeError("pg gone")
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": True, "handling_version": 3},
            {"id": 42},  # abort fence holds; the discard after it breaks
        ]
    )
    result = await _run(conn=conn)
    assert result.fail == "post_completion:RuntimeError"
    assert not result.stand_down
    stubs.consume_result.assert_not_awaited()


@pytest.mark.asyncio
async def test_stand_down_fence_lost_rolls_back_and_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The fence goes FIRST inside the atomic abort: when the claim is
    gone, the raise rolls the whole transaction back — the discard never
    runs, the still-pending completion is left for the new owner's own
    drift protocol."""
    stubs = _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": True, "handling_version": 3},
            None,  # abort fence returns no row: claim reclaimed elsewhere
        ]
    )
    result = await _run(conn=conn)
    assert result.fail == "stand_down_fence_lost"
    assert not result.stand_down
    stubs.discard_completion.assert_not_awaited()
    stubs.consume_result.assert_not_awaited()


# ── post-offer uncertainty is fail-closed (Codex r2 finding 2) ──────────────


@pytest.mark.asyncio
async def test_wait_exception_after_durable_offer_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """After OFFERED the job is durable: an UNTYPED wait failure means the
    daemon may have completed and the thread may have drifted while we
    could not see it — falling off to Gemini in this claim would skip the
    drift protocol entirely. The typed FAILED/DEADLINE outcomes keep
    falling off (their transitions leave no pending completion)."""
    stubs = _wire_stubs(monkeypatch)
    stubs.wait_for_job.side_effect = RuntimeError("pg gone")
    result = await _run()
    assert result.fail == "wait_error:RuntimeError"
    assert result.text is None and not result.stand_down
    stubs.consume_result.assert_not_awaited()
    stubs.discard_completion.assert_not_awaited()


# ── evidence comes ONLY from the sealed wire (Codex r2 finding 1) ───────────


@pytest.mark.asyncio
async def test_evidence_is_read_from_the_sealed_wire_never_a_response_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guilt: a build response smuggling a DIVERGENT top-level
    evidence_inputs (abstain=false) alongside a wire whose SEALED copy says
    abstain=true must not steer the finalize verdict — the leg parses
    evidence out of the bytes the hash covers, and the stray key is
    ignored."""
    divergent_wire = (
        '{"history":[],"chunks":[{"text":"c","score":0.1}],'
        '"pricing_block":null,"persona_digest":"pd",'
        '"evidence_inputs":{"abstain":true,"context_length":0,'
        '"evidence_score":0.0},"thread_epoch":3}'
    )
    stubs = _wire_stubs(
        monkeypatch,
        build={
            "package_wire": divergent_wire,
            "package_hash": "abc123",
            "unbuildable": None,
            # The stray unsealed copy a divergent/hostile response could carry:
            "evidence_inputs": {
                "abstain": False,
                "context_length": 2,
                "evidence_score": 0.85,
            },
        },
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    await _run(conn=conn)
    data = stubs.finalize.await_args.kwargs["data"]
    assert data["abstain"] is True
    assert data["context_length"] == 0
    assert data["evidence_score"] == 0.0
    # The offer row's evidence_inputs is the SEALED copy too.
    assert '"abstain": true' in stubs.offer_job.await_args.kwargs["evidence_inputs"]


@pytest.mark.asyncio
async def test_consume_failure_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stubs = _wire_stubs(monkeypatch)
    stubs.consume_result.side_effect = RuntimeError("pg gone")
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.fail == "post_completion:RuntimeError"
    assert result.text is None
    stubs.record_breaker_result.assert_not_awaited()


# ── G-P3 DLP wiring: the two load-bearing wires nothing else exercises ─────
#
# Final-gate finding (2026-08-20): 153 DLP tests existed, none through THIS
# module — a correct wa_dlp.py protects nothing if the leg that calls it
# never restores placeholders or never asks for redaction (scar family #2,
# "a correct function nothing exercises protects nothing"). These three
# tests pin BOTH wires through the real `_attempt` code path, using the
# harness above (no parallel harness).
#
# The default `_wire_stubs` finalize fake returns a FIXED FinalizeResult
# built from the `consume` kwarg at setup time — it never looks at what the
# leg actually passed as `data["answer"]`, so it cannot prove restore_text
# ran. These tests instead install an ECHO fake (`side_effect` reading
# `kwargs["data"]["answer"]`) so `result.text` reflects the REAL text the
# leg computed after restore_text — the closest thing to "prefer the real
# path" the mocked finalize boundary allows.


def _echo_finalize() -> AsyncMock:
    """Fake finalize that returns exactly what the leg passed as the
    answer — unlike `_wire_stubs`'s fixed-value default, this proves
    `restore_text`'s OUTPUT (not the harness's canned text) reaches
    `CodexLegResult.text`."""
    return AsyncMock(
        side_effect=lambda **kwargs: FinalizeResult(
            outcome=FinalizeOutcome.SEND, text=kwargs["data"]["answer"]
        )
    )


@pytest.mark.asyncio
async def test_leg_restores_placeholders_before_the_customer_sees_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guilt (restore): the build response carries a reversal_map and the
    consumed completion echoes a placeholder the generator saw in its
    redacted prompt — the leg must substitute it back BEFORE finalize/send.
    Mutation pin: deleting `text = restore_text(text, reversal_map)` in
    `wa_codex_leg._attempt` leaves the literal `[PII-PHONE-1]` token in
    `CodexLegResult.text` and this test goes red.

    The placeholder is embedded in an otherwise-normal sentence (not a bare
    token) so a real finalize's text-defect checks would not eat it —
    matching the coordinator's harness note.

    G-P3 r2 F6 (ORDER pin): asserting on `result.text` alone only proves
    restore happened SOMEWHERE in the pipeline — it cannot tell "restore
    before finalize" apart from "finalize first, then restore the
    RETURNED text", because `_echo_finalize` simply forwards whatever it
    is given straight back out, and either ordering would still leave
    `result.text` fully restored. The assertion on
    `echo_finalize.await_args.kwargs["data"]["answer"]` below closes that
    gap: it inspects the value the finalize call ITSELF received, which
    can only be the restored text if `restore_text` ran BEFORE that call.
    Mutation pin: moving the `restore_text` call to run on `result.text`
    AFTER `finalize_wa_answer` returns would leave this kwarg holding the
    raw `[PII-PHONE-1]` placeholder and this assertion goes red, even
    though the old `result.text`-only assertions below would still pass."""
    build = {**_GOOD_BUILD, "reversal_map": {"[PII-PHONE-1]": "+628111234567"}}
    stubs = _wire_stubs(
        monkeypatch,
        build=build,
        consume="Please call [PII-PHONE-1] to confirm your appointment.",
    )
    echo_finalize = _echo_finalize()
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", echo_finalize)
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text is not None
    assert "+628111234567" in result.text
    assert "[PII-" not in result.text
    stubs.rag_client.post.assert_awaited_once()  # sanity: build actually ran

    received_answer = echo_finalize.await_args.kwargs["data"]["answer"]
    assert "+628111234567" in received_answer
    assert "[PII-" not in received_answer


@pytest.mark.asyncio
async def test_build_request_always_carries_dlp_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guilt (flag): the leg is the ONLY caller of /api/wa-package/build
    that hands customer text to an external generator (module docstring,
    wa_codex_leg.py:240-243) — every build request must ask for redaction.
    Mutation pin: dropping `"dlp": True` from the POST body ships the
    UNREDACTED package to codex and this test goes red."""
    stubs = _wire_stubs(monkeypatch)
    await _run()
    kwargs = stubs.rag_client.post.await_args.kwargs
    captured = kwargs["json"]
    assert captured["dlp"] is True


@pytest.mark.asyncio
async def test_absent_reversal_map_passes_completion_through_byte_identical(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Innocence: a build response with NO reversal_map (a dlp=False build,
    or a redaction that found nothing to redact) must leave the consumed
    completion untouched — no strip, no crash, no placeholder-shaped noise
    introduced. `_GOOD_BUILD` carries no `reversal_map` key, so
    `built.get("reversal_map") or {}` resolves to `{}` here — the ordinary
    default every other test in this file already relies on implicitly;
    this test makes it an explicit, named guarantee."""
    original = "The office is open Monday to Friday, 9am-5pm."
    _wire_stubs(monkeypatch, consume=original)
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", _echo_finalize())
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text == original


# --- migration 297: finalize sub-reasons ---------------------------------
#
# Same shape of blindness migration 291 cured one row up in the map, and
# the same shape of proof. Measured cost: outbox row 363
# (2026-08-28T21:43:52Z) had THREE successful codex generations
# (`consumed_ok`, 9711/10137/8521 ms) discarded by the finalize stage, and
# every one recorded the same "finalize_defect" — the STAGE, never the
# CAUSE.


@pytest.mark.parametrize(
    ("defect_reason", "expected_stored"),
    [
        ("internal_monologue_leak", "finalize_internal_monologue_leak"),
        ("pricing_outside_package", "finalize_pricing_outside_package"),
        ("empty_rag_answer", "finalize_empty_rag_answer"),
        ("persona_escalate_marker", "finalize_persona_escalate_marker"),
        ("empty_after_escalate_strip", "finalize_empty_after_escalate_strip"),
        ("workflow_only_output", "finalize_workflow_only_output"),
        ("empty_after_channel_format", "finalize_empty_after_channel_format"),
        ("oversized_output", "finalize_oversized_output"),
        ("rag_abstain", "finalize_rag_abstain"),
        ("blank_send_text", "finalize_blank_send_text"),
    ],
)
def test_finalize_sub_reason_normalizes_distinctly(
    defect_reason: str, expected_stored: str
) -> None:
    """Every finalize DEFECT branch must land in its OWN DB value.

    Guilt, not innocence: each of these returned "finalize_defect" before
    migration 297, so this parametrization goes red on the pre-297 code.
    """
    assert (
        wa_codex_leg._normalize_fall_off_reason(f"finalize:{defect_reason}")
        == expected_stored
    )


def test_the_old_passport_validity_is_the_only_known_reason_with_the_generic_value() -> None:
    """Until a migration gives it a value of its own, the generic one must keep meaning one known cause."""
    generic = [k for k, v in wa_codex_leg._FINALIZE_SUB_REASON_MAP.items() if v == "finalize_defect"]
    assert generic == ["superseded_passport_validity"]


def test_finalize_unrecognized_sub_reason_falls_back_to_generic_bucket() -> None:
    """A future defect_reason nobody has taught this module yet must still
    land in a value that says "the finalize stage refused" — never in the
    module-wide "unknown" bucket a genuinely uncatalogued HEAD gets. The
    head here is perfectly well known; only the sub-reason is new."""
    assert (
        wa_codex_leg._normalize_fall_off_reason("finalize:some_future_defect")
        == "finalize_defect"
    )


def test_finalize_secret_egress_never_stores_the_pattern_name() -> None:
    """`secret_egress:<pattern-name>` is the ONE finalize reason with a
    variable suffix. The stored value must be the bare bucket: the suffix
    names which scanner pattern hit — this column is read by dashboards and
    pasted into reports, and an unbounded suffix would also defeat the
    CHECK constraint that exists to keep this vocabulary closed."""
    for pattern in ("anthropic_key", "canary_token", "some_future_pattern"):
        stored = wa_codex_leg._normalize_fall_off_reason(
            f"finalize:secret_egress:{pattern}"
        )
        assert stored == "finalize_secret_egress"
        assert pattern not in stored


def test_finalize_sub_reason_map_covers_every_defect_reason_wa_finalize_can_emit() -> None:
    """The map must not be able to rot in silence.

    Read the SOURCE of ``wa_finalize.py`` — never a hand-copied list, which
    would be a proof that cannot fail once it drifts from the code — and
    assert every ``defect_reason`` that module can actually produce is a
    key here. A new DEFECT branch added later with nobody teaching this map
    would otherwise fill the column with the generic bucket again, and
    "why was this answer discarded?" would be unanswerable a third time.

    A ``defect_reason=`` whose value this helper cannot resolve statically
    is a FAILURE, never a skip: an un-analysable node is exactly where a
    new shape would hide.
    """
    import ast
    from pathlib import Path

    from backend.services.integrations import wa_finalize

    assert wa_finalize.__file__ is not None
    tree = ast.parse(Path(wa_finalize.__file__).read_text(encoding="utf-8"))

    def _literal(node: ast.expr) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr) and node.values:
            first = node.values[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                # e.g. f"secret_egress:{hit}" -> the static leading segment
                return first.value
        return None

    # (a) every literal bound to a name the DEFECT sites forward verbatim,
    #     plus (b) the veto function's own returned tuples.
    #
    # An assignment to one of those names that this helper cannot resolve to
    # a literal is a FAILURE, not a skip. Waving it through was a real hole
    # (found by the adversarial review of this PR): a future dict-dispatch
    # refactor writing `human_reason = _LOOKUP["x"]` would forward a value
    # this scan never sees, `missing` would stay empty, and the guard would
    # pass while the map rotted — precisely what it exists to prevent.
    forwarded = {"reason", "veto", "human_reason"}
    indirect: set[str] = set()

    def _collect(node: ast.expr, where: str) -> None:
        lit = _literal(node)
        if lit is not None:
            indirect.add(lit)
            return
        if isinstance(node, ast.BoolOp):
            for operand in node.values:
                _collect(operand, where)
            return
        # `reason = "x" if cond else None` — a real shape in this module
        # (the strict resolver above found it; the permissive first draft
        # of this test walked straight past it). Both arms count.
        if isinstance(node, ast.IfExp):
            _collect(node.body, where)
            _collect(node.orelse, where)
            return
        # An explicit `None` is "no reason yet", not an unresolved shape.
        if isinstance(node, ast.Constant) and node.value is None:
            return
        # `reason = human_reason or "..."` legitimately references a name
        # whose own literal sources this same scan collects elsewhere.
        if isinstance(node, ast.Name) and node.id in forwarded:
            return
        # `veto = _codex_egress_veto(...)` binds the veto helper's return
        # value, and that helper's own returned tuples are collected by the
        # ast.Return branch below — so the call itself needs no resolving.
        # Any OTHER call bound to these names does, hence the name check.
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_codex_egress_veto"
        ):
            return
        raise AssertionError(
            f"cannot statically resolve {where} = {ast.dump(node)} — teach "
            "this helper the new shape before trusting the coverage "
            "assertion below"
        )

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in forwarded:
                    _collect(node.value, target.id)
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
            if node.value.elts:
                lit = _literal(node.value.elts[0])
                if lit is not None:
                    indirect.add(lit)

    # (c) the direct `defect_reason=` keywords.
    #
    # KEYWORD-ONLY BY CONVENTION, enforced here (second hole found by the
    # adversarial review): `FinalizeResult` is a plain frozen dataclass, so
    # `FinalizeResult(FinalizeOutcome.DEFECT, "", None, "new_defect", ...)`
    # is legal Python and completely invisible to a scan that reads only
    # `node.keywords`. Rather than teach the scan to count positions — which
    # silently breaks the day a field is inserted — require the call site to
    # keep naming its arguments.
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "FinalizeResult"
            and node.args
        ):
            raise AssertionError(
                "FinalizeResult(...) is constructed with positional "
                f"argument(s) at line {node.lineno} of wa_finalize.py — a "
                "positional defect_reason is invisible to the coverage scan "
                "below. Pass every field by keyword."
            )

    direct: set[str] = set()
    defect_calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        for kw in node.keywords
        if kw.arg == "defect_reason"
    ]
    assert defect_calls, (
        "wa_finalize no longer passes defect_reason= — retarget this guard"
    )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg != "defect_reason":
                continue
            lit = _literal(kw.value)
            if lit is not None:
                direct.add(lit)
                continue
            # Not a literal: it must be one of the names whose literal
            # sources (a)/(b) above already collected. Anything else is a
            # shape this helper has not been taught — fail loudly.
            if isinstance(kw.value, ast.Name) and kw.value.id in forwarded:
                continue
            if (
                isinstance(kw.value, ast.Subscript)
                and isinstance(kw.value.value, ast.Name)
                and kw.value.value.id in forwarded
            ):
                continue
            raise AssertionError(
                "cannot statically resolve defect_reason="
                f"{ast.dump(kw.value)} — teach this helper the new shape "
                "before trusting the coverage assertion below"
            )

    emitted = direct | indirect
    # The leg's own defensive fallback, which wa_finalize never emits.
    emitted.add("blank_send_text")

    known = set(wa_codex_leg._FINALIZE_SUB_REASON_MAP) | {
        wa_codex_leg._FINALIZE_EGRESS_SCAN_HEAD
    }
    missing = {
        reason
        for reason in emitted
        if reason.partition(":")[0] not in known
    }
    assert not missing, (
        f"wa_finalize can emit defect_reason(s) {sorted(missing)} that "
        "_FINALIZE_SUB_REASON_MAP does not know — they would silently "
        "collapse into the generic 'finalize_defect' bucket again"
    )


def test_every_stored_fall_off_value_is_allowed_by_the_live_check_constraint() -> None:
    """Code and DB must agree on the closed vocabulary.

    A value this module can WRITE that the CHECK constraint REJECTS is not
    a mislabel — it is an exception on the write path, i.e. a second reason
    nothing was recorded. Parse the newest migration that (re-)defines the
    constraint and assert it admits every value the maps can produce.
    """
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[4]
    migrations = root / "backend" / "db" / "migrations_v2"
    assert migrations.is_dir(), f"migrations dir not found at {migrations}"
    # Sort by the leading INTEGER, never by filename: lexicographically
    # "1000_..." sorts BEFORE "999_...", so a filename sort silently starts
    # validating against a stale constraint the day this repo passes
    # migration 999 (third finding of this PR's adversarial review; same
    # "a proxy is not the content" class as superscar #9).
    defining = sorted(
        (
            p
            for p in migrations.glob("*.sql")
            if "wa_outbox_generation_fall_off_reason_check"
            in p.read_text(encoding="utf-8")
        ),
        key=lambda p: int(p.name.split("_", 1)[0]),
    )
    assert defining, "no migration defines the fall-off-reason CHECK constraint"
    newest = defining[-1]
    # The UP block only — the file's ROLLBACK section restores the older,
    # narrower vocabulary on purpose.
    up = newest.read_text(encoding="utf-8").split("=== ROLLBACK ===")[0]
    # B2.5 (migration 318) introduced the first fall-off reason with a
    # digit in it (`window_closed_24h`) — widen from [a-z_]+ so extraction
    # does not silently drop a real, present value and report a false
    # "rejected by the CHECK constraint".
    allowed = set(re.findall(r"'([a-z0-9_]+)'", up))

    produced = (
        set(wa_codex_leg._FALL_OFF_REASON_PREFIX_MAP.values())
        | set(wa_codex_leg._UNBUILDABLE_SUB_REASON_MAP.values())
        | set(wa_codex_leg._FINALIZE_SUB_REASON_MAP.values())
        | {"finalize_secret_egress", "unknown"}
    )
    assert produced <= allowed, (
        f"{sorted(produced - allowed)} can be written by the code but is "
        f"rejected by the CHECK constraint in {newest.name}"
    )


# ── B2.3b carrier (research/operations/2026-09-11-bot-staff-room/
# B2-engine.md §4 PR B2.3b) — CodexLegResult's evidence_abstain_label/
# evidence_score/package_ref, set ONLY on the completed return; every
# fall-off/stand-down return leaves them at their None defaults. The
# support-negative return is covered by the sibling
# test_wa_codex_leg_support_negative.py, which owns that branch's fixtures.

# A second sealed wire with abstain=true, distinct from _GOOD_WIRE (which
# hardcodes abstain=false) — proves the completed return's carrier tracks
# the WIRE's own value both ways, not a hardcoded default.
_ABSTAIN_TRUE_WIRE = (
    '{"history":[],"chunks":[{"text":"KITAS costs Rp 12.000.000","score":0.9}],'
    '"pricing_block":null,"persona_digest":"pd",'
    '"evidence_inputs":{"abstain":true,"context_length":2,'
    '"evidence_score":0.1},"thread_epoch":3}'
)


@pytest.mark.asyncio
async def test_completed_carries_sealed_label_false_score_and_package_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_stubs(monkeypatch)  # _GOOD_WIRE: abstain=false, evidence_score=0.85
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.text == "the broker reply"
    assert result.served_by == "codex"
    assert result.evidence_abstain_label is False
    assert result.evidence_score == 0.85
    assert result.package_ref == "abc123"


@pytest.mark.asyncio
async def test_completed_carries_sealed_label_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_stubs(
        monkeypatch,
        build={
            "package_wire": _ABSTAIN_TRUE_WIRE,
            "package_hash": "pkg-hash-completed-abstain-true",
            "unbuildable": None,
        },
    )
    conn = ScriptedConn(
        fetchrow_results=[{"human_handling": False, "handling_version": 3}]
    )
    result = await _run(conn=conn)
    assert result.evidence_abstain_label is True
    assert result.evidence_score == 0.1
    assert result.package_ref == "pkg-hash-completed-abstain-true"


@pytest.mark.asyncio
async def test_reattached_completion_carries_no_carrier_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """I83 (F1, option b): a REATTACHED completion was offered by an
    EARLIER claim with its own package — this claim's rebuilt sealed wire
    does not describe the package that generated the text, so the three
    carrier fields stay None even though the completion still serves
    (``served_by`` stays "codex", unlike the support-negative/fall-off/
    stand-down branches which never reach here at all)."""
    job_id = uuid.uuid4()
    _wire_stubs(
        monkeypatch,
        offer=OfferResult(OfferOutcome.REATTACHED, job_id=job_id, thread_epoch=3),
    )
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    result = await _run(conn=conn)
    assert result.text == "the broker reply"
    assert result.served_by == "codex"
    assert result.evidence_abstain_label is None
    assert result.evidence_score is None
    assert result.package_ref is None


@pytest.mark.asyncio
async def test_fall_off_return_carries_no_carrier_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pre-offer fall-off (here: package build error) never reaches the
    sealed-wire parse — the carrier stays at its None defaults, never a
    stale/partial value."""
    _wire_stubs(monkeypatch, build_exc=RuntimeError("conn refused"))
    result = await _run()
    assert result.text is None
    assert result.evidence_abstain_label is None
    assert result.evidence_score is None
    assert result.package_ref is None


@pytest.mark.asyncio
async def test_stand_down_return_carries_no_carrier_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The drift stand-down discards the completion — nothing sealed is
    carried even though the wire WAS parsed (unlike the fall-off case
    above)."""
    _wire_stubs(monkeypatch)
    conn = ScriptedConn(
        fetchrow_results=[
            {"human_handling": True, "handling_version": 3},
            {"id": 42},  # atomic stand-down abort: fenced RETURNING
        ]
    )
    result = await _run(conn=conn)
    assert result.stand_down is True
    assert result.evidence_abstain_label is None
    assert result.evidence_score is None
    assert result.package_ref is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0.42, 0.42),
        (1, 1.0),
        (0, 0.0),
        (-0.5, -0.5),
        (True, None),  # bool is an int subclass — must not become 1.0
        (False, None),  # — likewise must not become 0.0
        (float("nan"), None),
        (float("inf"), None),
        (float("-inf"), None),
        ("0.5", None),  # a stringified number is not a number
        (None, None),
    ],
)
def test_normalize_evidence_score(raw: Any, expected: float | None) -> None:
    result = wa_codex_leg._normalize_evidence_score(raw)
    if expected is None:
        assert result is None
    else:
        assert result == expected
        assert isinstance(result, float)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "frozen", "current", "allowed"),
    [
        ("The price is Rp 12.000.000.", None, None, False),
        ("The price is Rp 12.000.000.", "750.000 IDR", "750.000 IDR", False),
        ("The price is Rp 12.000.000.", "12.000.000 IDR", "750.000 IDR", False),
        ("The price is Rp 12.000.000.", "12.000.000 IDR", None, False),
        ("The price is USD 750,000.", "750.000 IDR", "750.000 IDR", False),
        ("The price is Rp 750.000.", "750.000 IDR", "750.000 IDR", True),
        ("Which duration do you need?", None, None, True),
    ],
)
async def test_customer_quote_requires_a_current_public_price(
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
    frozen: str | None,
    current: str | None,
    allowed: bool,
) -> None:
    import json

    from backend.services.integrations.wa_finalize import finalize_wa_answer

    query = "How much is a KITAS? Is the price Rp 12.000.000?"

    def block(price: str | None) -> dict[str, Any]:
        return {
            "search_query": query,
            "results": {"permits": {"KITAS": {"price": price, "notes": query}}} if price else {},
        }

    wire = json.loads(_GOOD_WIRE)
    wire["pricing_block"] = block(frozen) if frozen else None
    _wire_stubs(
        monkeypatch,
        query=query,
        consume=answer,
        build={**_GOOD_BUILD, "package_wire": json.dumps(wire)},
    )
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", finalize_wa_answer)
    monkeypatch.setattr(wa_codex_leg, "_tell_a_human", AsyncMock(return_value=True))
    pricing = MagicMock()
    pricing.search_service.return_value = block(current)
    monkeypatch.setattr(wa_codex_leg, "get_pricing_service", lambda: pricing)
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    result = await _run(conn=conn)
    if allowed:
        assert answer in (result.text or "")
    else:
        assert result.text is None
        assert result.reason == "finalize:pricing_outside_package"


def test_quote_rechecks_the_same_row_and_keeps_only_supported_totals() -> None:
    from backend.services.integrations.wa_finalize import quote_matches_catalogue

    rows = {
        "first": {"price": "750.000 IDR"},
        "second": {"tier_range": ["850.000 IDR", "950.000 IDR"]},
    }
    block = {"results": {"permits": rows}}
    total = "First Rp 750.000 and second Rp 850.000, total Rp 1.600.000."
    assert quote_matches_catalogue(total, block, block)
    assert not quote_matches_catalogue(total.replace("1.600", "1.650"), block, block)
    renamed = {"results": {"permits": {"other": rows["first"]}}}
    assert not quote_matches_catalogue("Rp 750.000", block, renamed)
    assert not quote_matches_catalogue("Rp 750.000", block, {"results": {}})
    assert not quote_matches_catalogue("Total 13m", block, block)
    assert not quote_matches_catalogue("Total 3200000", block, block)
    assert not quote_matches_catalogue("PNBP Rp 750.000", block, block)
    assert quote_matches_catalogue("Do you mean 30 or 60 days in 2027?", None, None)


@pytest.mark.asyncio
async def test_quote_uses_the_builders_search_for_a_service_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from backend.services.integrations.wa_finalize import finalize_wa_answer
    from backend.services.misc.pricing_intent import catalogue_query
    from backend.services.rag.agentic.wa_package_builder import _sanitize_pricing_block

    query = "quanto chiedete per il kitas"
    assert catalogue_query(query) == "kitas"
    service = wa_codex_leg.get_pricing_service()
    block = _sanitize_pricing_block(service.search_service("kitas"))
    assert block
    price = next(
        row["price"]
        for row in block["results"]["kitas_permits"].values()
        if row.get("price") and wa_codex_leg.catalogue_price_rows(row)
    )
    wire = json.loads(_GOOD_WIRE)
    wire["pricing_block"] = block
    _wire_stubs(
        monkeypatch,
        query=query,
        consume=f"Prezzo: {price}.",
        build={**_GOOD_BUILD, "package_wire": json.dumps(wire)},
    )
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", finalize_wa_answer)
    monkeypatch.setattr(wa_codex_leg, "_tell_a_human", AsyncMock(return_value=True))
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    result = await _run(conn=conn)
    assert price in (result.text or "")


@pytest.mark.parametrize(
    ("reply", "allowed"),
    [
        ("PT PMA with KBLI 56101: Rp 750.000.", True),
        ("Valid to 31.12.2027. Total Rp 750.000.", True),
        ("Minimum capital is IDR 10 billion.", True),
        ("Modal minimum Rp 10 miliar.", True),
        ("Required bank deposit: USD 50,000. Our fee: Rp 750.000.", True),
        ("Required bank deposit: USD 50,000. Our fee: USD 50,000.", False),
        ("The cost is 12 M.", False),
        ("Our service fee is IDR 10 billion for capital registration.", False),
        ("The price is USD 50,000 including the bank deposit.", False),
        ("The price is 750,000 IDR, plus a government fee of Rp 750.000.", False),
    ],
)
def test_quote_keeps_non_price_references_separate(reply: str, allowed: bool) -> None:
    from backend.services.integrations.wa_finalize import quote_matches_catalogue

    block = {"results": {"permits": {"service": {"price": "750.000 IDR"}}}}
    evidence = ["Capital: IDR 10 billion.", "Required deposit: USD 50,000."]
    assert quote_matches_catalogue(reply, block, block, evidence) is allowed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "answer", "allowed"),
    [
        ("How much capital do I need?", "Minimum capital is IDR 10 billion.", True),
        ("How much capital do I need?", "Minimum capital is IDR 20 billion.", False),
        ("What documents are needed?", "Our service fee is IDR 10 billion.", False),
    ],
)
async def test_quote_preserves_grounding_for_capital_only(
    monkeypatch: pytest.MonkeyPatch, question: str, answer: str, allowed: bool
) -> None:
    from backend.services.integrations.wa_finalize import finalize_wa_answer

    wire = _GOOD_WIRE.replace("KITAS costs Rp 12.000.000", "Minimum capital is IDR 10 billion.")
    _wire_stubs(
        monkeypatch,
        query=question,
        consume=answer,
        build={**_GOOD_BUILD, "package_wire": wire},
    )
    monkeypatch.setattr(wa_codex_leg, "finalize_wa_answer", finalize_wa_answer)
    monkeypatch.setattr(wa_codex_leg, "_tell_a_human", AsyncMock(return_value=True))
    conn = ScriptedConn(fetchrow_results=[{"human_handling": False, "handling_version": 3}])
    result = await _run(conn=conn)
    if allowed:
        assert answer in (result.text or "")
    else:
        assert result.text is None and result.reason == "finalize:pricing_outside_package"


@pytest.mark.parametrize(
    ("text", "allowed"),
    [
        ("Rp 750.000. You need proof of income of at least USD 3,000/month.", True),
        ("Requires a USD 130,000 deposit. Price: Rp 750.000.", True),
        ("You need a minimum paid-up capital of IDR 10 billion.", True),
        ("The final income tax rate is 0.5% for gross turnover up to IDR 4.8 billion.", True),
        ("KBLI code 56101 and 56301, total Rp 750.000.", True),
        ("Our fee is USD 130,000.", False),
        ("Our fee includes a USD 130,000 deposit.", False),
        ("A USD 130,000 deposit is required. Our price is USD 130,000.", False),
        ("You need proof of income of at least USD 4,000/month.", False),
        ("The price is IDR 4.8 billion.", False),
        ("Your bank deposit is USD 3,500.", False),
    ],
)
def test_quote_checks_each_requirement_in_its_own_clause(text: str, allowed: bool) -> None:
    from backend.services.integrations.wa_finalize import quote_matches_catalogue

    row = {"price": "750.000 IDR", "notes": "USD 130,000 deposit and USD 3,000/month income"}
    block = {"search_query": "USD 3,500", "results": {"permit": {"example": row}}}
    evidence = ["Capital of IDR 10 billion.", "Turnover up to IDR 4.8 billion."]
    assert quote_matches_catalogue(text, block, block, evidence) is allowed


def test_quote_rejects_expired_requirement_notes() -> None:
    from backend.services.integrations.wa_finalize import quote_matches_catalogue

    old = {"results": {"visa": {"example": {"price": "750.000 IDR", "notes": "USD 3,000 income"}}}}
    new = {"results": {"visa": {"example": {"price": "750.000 IDR", "notes": "USD 4,000 income"}}}}
    assert not quote_matches_catalogue("Income of USD 3,000 per month.", old, new, [])
