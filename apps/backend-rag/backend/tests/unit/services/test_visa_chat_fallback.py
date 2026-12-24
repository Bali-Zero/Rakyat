"""The visa chat's second door: what leaves for the bridge and what may come back."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest

from backend.app.core.config import settings
from backend.services.integrations import wa_broker
from backend.services.integrations.wa_codex_daemon import _can_draft
from backend.services.integrations.wa_completion_envelope import encode_completion
from backend.services.rag.agentic._support_signal import SupportVerdict, support_inputs_from_wire
from backend.services.visa_oracle import chat_fallback
from backend.services.visa_oracle.chat_fallback import FallbackOutcome, answer_through_broker

KEY = "k" * 40
QUESTION = "I am on +62 812 3456 7890, how long can I stay on a C1?"
ASK: dict[str, Any] = {
    "instructions": "Answer in English.",
    "wizard_context": "The visitor wrote from +62 812 3456 7890.\n",
    "question": QUESTION,
    "history": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}],
    "chunks": ["C1 is the tourist visa: 60 days."],
    "elapsed_s": 1.0,
}


class _Pool:
    @asynccontextmanager
    async def acquire(self):
        yield object()


class _Bridge:
    """Plays the broker and the daemon: seals what a real daemon would."""

    def __init__(self) -> None:
        self.offers: list[dict[str, Any]] = []
        self.closed: list[uuid.UUID | None] = []
        self.outcome = wa_broker.OfferOutcome.OFFERED
        self.wait = wa_broker.WaitResult(wa_broker.WaitOutcome.COMPLETED)
        self.verdict = SupportVerdict.SUPPORTED
        self.answer: str | None = "Up to 60 days."
        self.key = KEY

    async def offer(self, _conn: Any, **job: Any) -> wa_broker.OfferResult:
        self.offers.append(job)
        offered = self.outcome is wa_broker.OfferOutcome.OFFERED
        return wa_broker.OfferResult(self.outcome, job_id=uuid.uuid4() if offered else None)

    async def wait_for(self, _pool: Any, _job_id: uuid.UUID) -> wa_broker.WaitResult:
        return self.wait

    async def close(self, _conn: Any, job_id: uuid.UUID | None = None) -> None:
        self.closed.append(job_id)

    async def consume(self, _conn: Any, _job_id: uuid.UUID) -> str:
        return encode_completion(
            key=self.key,
            package_hash=self.offers[-1]["package_hash"],
            verdict=self.verdict,
            votes=(self.verdict,) * 3,
            judge="codex:gpt-5.6-terra",
            answer=self.answer if self.verdict is SupportVerdict.SUPPORTED else None,
        )


@pytest.fixture
def bridge(monkeypatch: pytest.MonkeyPatch) -> _Bridge:
    fake = _Bridge()
    monkeypatch.setattr(settings, "wa_broker_key", KEY)
    monkeypatch.setattr(settings, "visa_chat_broker_fallback", True)
    monkeypatch.setattr(wa_broker, "offer_web_job", fake.offer)
    monkeypatch.setattr(wa_broker, "wait_for_job", fake.wait_for)
    monkeypatch.setattr(wa_broker, "consume_result", fake.consume)
    monkeypatch.setattr(wa_broker, "close_web_jobs", fake.close)
    return fake


async def test_answer_comes_back_and_the_daemon_can_read_the_wire(bridge: _Bridge) -> None:
    result = await answer_through_broker(_Pool(), **ASK)
    assert (result.outcome, result.text) == (FallbackOutcome.ANSWERED, "Up to 60 days.")
    job = bridge.offers[0]
    assert hashlib.sha256(job["package"].encode()).hexdigest() == job["package_hash"]
    query, context = support_inputs_from_wire(job["package"])
    assert "how long can I stay on a C1?" in query
    assert context == "C1 is the tourist visa: 60 days."
    assert _can_draft(job["package"])
    assert json.loads(job["package"])["persona_digest"].endswith("Answer in English.")


async def test_personal_data_stays_home_and_returns_only_in_the_answer(bridge: _Bridge) -> None:
    placeholder = chat_fallback.build_package(
        **{k: v for k, v in ASK.items() if k != "elapsed_s"}
    ).reversal_map
    (token,) = placeholder
    bridge.answer = f"We will write to {token}."
    result = await answer_through_broker(_Pool(), **ASK)
    assert "3456" not in bridge.offers[0]["package"]
    assert "3456 7890" in result.text


@pytest.mark.parametrize("verdict", [SupportVerdict.NOT_SUPPORTED, SupportVerdict.UNKNOWN])
async def test_evidence_that_carries_no_answer_is_unsupported(
    bridge: _Bridge, verdict: SupportVerdict
) -> None:
    bridge.verdict = verdict
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNSUPPORTED


async def test_text_sealed_with_another_key_is_never_released(bridge: _Bridge) -> None:
    bridge.key = "z" * 40
    result = await answer_through_broker(_Pool(), **ASK)
    assert (result.outcome, result.text) == (FallbackOutcome.UNAVAILABLE, "")


async def test_refused_failed_or_broken_bridge_is_unavailable(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    bridge.outcome = wa_broker.OfferOutcome.WEB_CAP
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE
    bridge.outcome = wa_broker.OfferOutcome.OFFERED
    bridge.wait = wa_broker.WaitResult(wa_broker.WaitOutcome.DEADLINE)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE

    async def _boom(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError(QUESTION)

    monkeypatch.setattr(wa_broker, "offer_web_job", _boom)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE


async def test_visitor_who_leaves_and_a_read_that_fails_close_the_job(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    await answer_through_broker(_Pool(), **ASK)
    await asyncio.sleep(0)
    assert bridge.closed == []  # consumed: nothing left to close

    pauses: list[float] = []
    real_sleep = asyncio.sleep

    async def _instant(seconds: float) -> None:
        pauses.append(seconds)
        await real_sleep(0)

    async def _settle() -> None:
        for _ in range(5):
            await real_sleep(0)

    monkeypatch.setattr(chat_fallback.asyncio, "sleep", _instant)
    waiting = asyncio.Event()

    async def _never(*_a: Any) -> None:
        waiting.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(wa_broker, "wait_for_job", _never)
    visitor = asyncio.create_task(answer_through_broker(_Pool(), **ASK))
    await waiting.wait()
    visitor.cancel()
    with pytest.raises(asyncio.CancelledError):
        await visitor
    await _settle()
    # Now this job; then, past its deadline and the grace, whatever a dead daemon left behind.
    assert len(bridge.closed) == 2
    assert bridge.closed[0] is not None
    assert bridge.closed[1] is None
    assert pauses[0] > bridge.offers[-1]["deadline_s"] + wa_broker.WEB_CLOSE_GRACE_S

    async def _boom(*_a: Any) -> None:
        raise RuntimeError(QUESTION)

    monkeypatch.setattr(wa_broker, "wait_for_job", bridge.wait_for)
    monkeypatch.setattr(wa_broker, "consume_result", _boom)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE
    await _settle()
    assert len(bridge.closed) == 4

    # The offer itself was cut short: the row may exist, but nobody knows its id.
    monkeypatch.setattr(wa_broker, "offer_web_job", _boom_offer)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE
    await _settle()
    assert bridge.closed[4:] == [None]

    # A first pass that fails does not cancel the second.
    async def _first_pass_fails(_conn: Any, job_id: uuid.UUID | None = None) -> None:
        if job_id is not None:
            raise RuntimeError("database is away")
        bridge.closed.append(job_id)

    monkeypatch.setattr(wa_broker, "offer_web_job", bridge.offer)
    monkeypatch.setattr(wa_broker, "close_web_jobs", _first_pass_fails)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE
    await _settle()
    assert bridge.closed[5:] == [None]


async def _boom_offer(*_a: Any, **_kw: Any) -> None:
    raise TimeoutError


async def test_words_that_only_look_like_a_placeholder_are_shown(bridge: _Bridge) -> None:
    bridge.answer = "The VIP II lounge follows PP II and PT PI Indonesia, shipping included."
    assert (await answer_through_broker(_Pool(), **ASK)).text == bridge.answer


async def test_a_blocked_pool_cannot_hold_the_visitor(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Exhausted:
        @asynccontextmanager
        async def acquire(self):
            await asyncio.Event().wait()
            yield object()

    monkeypatch.setattr(chat_fallback, "MAX_DEADLINE_S", 0.02)
    monkeypatch.setattr(chat_fallback, "MIN_DEADLINE_S", 0.01)
    monkeypatch.setattr(chat_fallback, "HARD_MARGIN_S", 0.02)
    async with asyncio.timeout(2):
        result = await answer_through_broker(_Exhausted(), **ASK)
    assert result.outcome is FallbackOutcome.UNAVAILABLE


@pytest.mark.parametrize(
    "bent",
    [
        "[pii-phone-1]",
        "[PII-PHONE-1",
        "Pii-Phone-1",
        "[PII-PHONE- 1]",
        "[PII -PHONE-1]",
        "[P II-PHONE-1]",
        "[PII_PHONE_1]",
        "PIIPHONE1",
        "[P\u200bII-PHONE-1]",
    ],
)
async def test_a_bent_placeholder_is_never_shown(bridge: _Bridge, bent: str) -> None:
    bridge.answer = f"We will write to {bent}."
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE


@pytest.mark.parametrize(
    ("name", "value"), [("visa_chat_broker_fallback", False), ("wa_broker_key", None)]
)
async def test_closed_door_offers_nothing(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch, name: str, value: Any
) -> None:
    monkeypatch.setattr(settings, name, value)
    assert (await answer_through_broker(_Pool(), **ASK)).outcome is FallbackOutcome.UNAVAILABLE
    assert bridge.offers == []


async def test_both_doors_share_one_budget(bridge: _Bridge) -> None:
    await answer_through_broker(_Pool(), **ASK)
    assert bridge.offers[0]["deadline_s"] == chat_fallback.MAX_DEADLINE_S
    await answer_through_broker(_Pool(), **{**ASK, "elapsed_s": 30.0})
    assert bridge.offers[1]["deadline_s"] == chat_fallback.TOTAL_BUDGET_S - 30.0
    late = {**ASK, "elapsed_s": chat_fallback.TOTAL_BUDGET_S - chat_fallback.MIN_DEADLINE_S + 1}
    assert (await answer_through_broker(_Pool(), **late)).outcome is FallbackOutcome.UNAVAILABLE
    assert len(bridge.offers) == 2
