"""The visa chat's second door: what leaves for the bridge and what may come back."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest

from backend.app.core.config import settings
from backend.services.integrations import wa_broker
from backend.services.integrations.wa_codex_daemon import _can_draft
from backend.services.integrations.wa_completion_envelope import encode_completion
from backend.services.misc.passport_validity import passport_validity_evidence
from backend.services.rag.agentic._support_signal import SupportVerdict, support_inputs_from_wire
from backend.services.rag.agentic.wa_dlp import _CATEGORY_PATTERNS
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
        self.closed: list[uuid.UUID] = []
        self.outcome = wa_broker.OfferOutcome.OFFERED
        self.wait = wa_broker.WaitResult(wa_broker.WaitOutcome.COMPLETED)
        self.verdict = SupportVerdict.SUPPORTED
        self.answer: str | None = "Up to 60 days."
        self.key = KEY

    async def offer(self, _conn: Any, **job: Any) -> wa_broker.OfferResult:
        self.offers.append(job)
        offered = self.outcome is wa_broker.OfferOutcome.OFFERED
        return wa_broker.OfferResult(self.outcome, job_id=job["job_id"] if offered else None)

    async def wait_for(self, _pool: Any, _job_id: uuid.UUID) -> wa_broker.WaitResult:
        return self.wait

    async def close(self, _conn: Any, job_id: uuid.UUID) -> None:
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


async def test_personal_data_leaves_as_plain_words_and_no_placeholder_exists(
    bridge: _Bridge,
) -> None:
    ask = {
        **ASK,
        "question": "I am on +62 812 3456 7890 and visitor@example.com. How long is a C1?",
        "chunks": ["C1: 60 days. Overstay is IDR 1000000 a day, office 0361 8765 4321."],
    }
    assert (await answer_through_broker(_Pool(), **ask)).outcome is FallbackOutcome.ANSWERED
    package = bridge.offers[0]["package"]
    for private in ("3456", "example.com", "PII"):
        assert private not in package
    wire = json.loads(package)
    assert wire["history"][-1]["content"] == (
        "I am on (a phone number) and (an email address). How long is a C1?"
    )
    assert wire["chunks"] == [{"text": ask["chunks"][0]}]  # public evidence, never reworded
    assert wire["persona_digest"].startswith("The visitor wrote from (a phone number).")


async def test_earlier_turns_are_shortened_after_the_redaction_not_before(bridge: _Bridge) -> None:
    turn = (
        "x" * 190 + " 3171012345678901 and more" * 9000
    )  # an identity number across character 200
    ask = {**ASK, "history": [{"role": "user", "content": turn}], "question": "y" * 300}
    await answer_through_broker(_Pool(), **ask)
    first, question = json.loads(bridge.offers[0]["package"])["history"]
    assert "317101" not in first["content"]
    assert len(first["content"]) == chat_fallback.HISTORY_CHARS
    assert question["content"] == "y" * 300


async def test_a_number_across_the_cut_before_the_redaction_does_not_leave(bridge: _Bridge) -> None:
    said = (
        " and " + "so on " * 22 + "3171012345678901"
    )  # the cut keeps half of this identity number
    address = "x" * (chat_fallback.REDACTED_CHARS - len(said) + 8 - 12) + "@example.com"
    turn = address + said
    assert turn[: chat_fallback.REDACTED_CHARS].endswith(" 31710123")
    await answer_through_broker(_Pool(), **{**ASK, "history": [{"role": "user", "content": turn}]})
    first, _question = json.loads(bridge.offers[0]["package"])["history"]
    assert first["content"].startswith("(an email address) ")
    assert "317" not in first["content"]


@pytest.mark.parametrize(
    ("answer", "shown"),
    [
        ("The file holds sk-" + "a1" * 15, False),
        ('"refresh_token": "1//' + "b2" * 12 + '"', False),
        ("-----BEGIN OPENSSH " + "PRIVATE KEY-----", False),
        ("The word is planted-canary-77.", False),
        (f"WA_BROKER_KEY={KEY}", False),
        ("A C1 costs IDR 9,900,000.", False),
        ("A C1 costs USD 180.", False),  # the 180 of the instructions are days
        ("A C1 costs USD 103.", False),  # nor is an article of the passport rule a price
        ("IDR 2,300,000 plus IDR 1,000,000 makes IDR 3,300,000.", False),
        ("Your passport must be valid for at least 18 months.", False),
        ("Your passport must be valid for at least 6 months.", True),
        ("Overstay is IDR 1,000,000 a day.", True),
        ("Our fee is IDR 2,300,000.", True),
        ("The bearer of the visa may stay up to 60 days.", True),
    ],
)
async def test_secrets_and_invented_prices_never_reach_the_visitor(
    bridge: _Bridge,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    answer: str,
    shown: bool,
) -> None:
    monkeypatch.setenv("WA_CODEX_CANARY_TOKENS", "planted-canary-77")
    bridge.answer = answer
    ask = {
        **ASK,
        "chunks": [passport_validity_evidence(), "C1: 60 days. Overstay is IDR 1.000.000 per day."],
        "wizard_context": "Quoted price: IDR 2,300,000.\n",
        "instructions": "A C1 allows 180 days at most.",
    }
    result = await answer_through_broker(_Pool(), **ask)
    if shown:
        assert (result.outcome, result.text) == (FallbackOutcome.ANSWERED, answer)
    else:
        assert (result.outcome, result.text) == (FallbackOutcome.UNAVAILABLE, "")
        assert "withheld" in caplog.text
        assert answer not in caplog.text


def test_every_kind_of_personal_data_has_its_plain_words() -> None:
    assert set(chat_fallback._PLAIN_WORDS) == {category for category, _ in _CATEGORY_PATTERNS}
    assert chat_fallback._in_plain_words("x [PII-NEW_KIND-3] y") == "x (a personal detail) y"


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


@pytest.mark.parametrize(
    "cut", ["visitor_leaves", "offer_answer_lost", "offer_still_running", "read_fails", "deadline"]
)
async def test_abandoned_question_is_erased_at_once_and_again_when_its_time_is_over(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    """Whatever cuts the wait, both passes name the job and end within its deadline and grace."""
    closed_at: list[tuple[uuid.UUID, float]] = []
    offered: list[uuid.UUID] = []

    async def _close(_conn: Any, job_id: uuid.UUID) -> None:
        closed_at.append((job_id, time.monotonic()))
        if len(closed_at) == 1:
            raise RuntimeError("database is away")  # a failed first pass never cancels the second

    async def _hang(*_a: Any) -> None:
        await asyncio.Event().wait()

    async def _written_then_cut(conn: Any, **job: Any) -> None:
        offered.append(job["job_id"])
        if cut == "offer_still_running":
            await asyncio.Event().wait()
        raise TimeoutError

    async def _boom(*_a: Any) -> None:
        raise RuntimeError(QUESTION)

    deadline_s, grace_s, margin_s = 0.4, 0.2, 0.1
    monkeypatch.setattr(chat_fallback, "MAX_DEADLINE_S", deadline_s)
    monkeypatch.setattr(chat_fallback, "MIN_DEADLINE_S", 0.01)
    monkeypatch.setattr(chat_fallback, "HARD_MARGIN_S", margin_s)
    monkeypatch.setattr(chat_fallback, "SECOND_PASS_MIN_S", 0.02)
    monkeypatch.setattr(wa_broker, "WEB_CLOSE_GRACE_S", grace_s)
    monkeypatch.setattr(wa_broker, "close_web_jobs", _close)
    if cut.startswith("offer"):
        monkeypatch.setattr(wa_broker, "offer_web_job", _written_then_cut)
    elif cut == "visitor_leaves":
        monkeypatch.setattr(wa_broker, "wait_for_job", _hang)
    elif cut == "read_fails":
        monkeypatch.setattr(wa_broker, "consume_result", _boom)
    else:
        bridge.wait = wa_broker.WaitResult(wa_broker.WaitOutcome.DEADLINE)

    started = time.monotonic()
    visitor = asyncio.create_task(answer_through_broker(_Pool(), **ASK))
    if cut == "visitor_leaves":
        await asyncio.sleep(0.02)
        visitor.cancel()
        with pytest.raises(asyncio.CancelledError):
            await visitor
    else:
        assert (await visitor).outcome is FallbackOutcome.UNAVAILABLE
    ended = time.monotonic()
    async with asyncio.timeout(5):
        while len(closed_at) < 2:
            await asyncio.sleep(0.01)

    job_id = offered[0] if offered else bridge.offers[-1]["job_id"]
    assert [closed for closed, _ in closed_at] == [job_id, job_id]
    assert closed_at[0][1] - ended < 0.4
    assert closed_at[1][1] - started >= deadline_s + grace_s
    # Counted from the offer: a count that restarts at the cut would end after 1.1 s.
    assert closed_at[1][1] - started < 1.0


async def test_a_consumed_or_refused_job_is_not_closed(bridge: _Bridge) -> None:
    await answer_through_broker(_Pool(), **ASK)
    bridge.outcome = wa_broker.OfferOutcome.QUEUE_FULL
    await answer_through_broker(_Pool(), **ASK)
    await asyncio.sleep(0.01)
    assert bridge.closed == []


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


async def test_a_silent_connection_cannot_hold_the_visitor(
    bridge: _Bridge, monkeypatch: pytest.MonkeyPatch
) -> None:
    """asyncpg ends a cancelled call only when the server answers or its command timeout is over."""
    freed: list[float] = []

    async def _silent(_conn: Any, **job: Any) -> None:
        bridge.offers.append(job)
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0.6)
            freed.append(time.monotonic())

    monkeypatch.setattr(chat_fallback, "MAX_DEADLINE_S", 0.02)
    monkeypatch.setattr(chat_fallback, "MIN_DEADLINE_S", 0.01)
    monkeypatch.setattr(chat_fallback, "HARD_MARGIN_S", 0.02)
    monkeypatch.setattr(wa_broker, "offer_web_job", _silent)
    started = time.monotonic()
    result = await answer_through_broker(_Pool(), **ASK)
    assert result.outcome is FallbackOutcome.UNAVAILABLE
    assert time.monotonic() - started < 0.4
    assert freed == []
    async with asyncio.timeout(5):
        while not bridge.closed:  # the question is still erased once the connection is back
            await asyncio.sleep(0.01)
    assert bridge.closed[0] == bridge.offers[0]["job_id"]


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
