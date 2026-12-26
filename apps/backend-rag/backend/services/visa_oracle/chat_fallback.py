"""Second door of the public visa chat: the ChatGPT subscription bridge.

``POST /api/v1/visa-oracle/chat`` answers through the Claude Console seats. When every seat fails
(credit used up, expired key, outage) the question goes to the broker on Pro that already writes the
WhatsApp answers through the owner's ChatGPT plan (owner order 2026-12-24). The daemon needs no
change: the job is the same sealed wire, so its support judge still votes on whether the retrieved
evidence carries the answer, and nothing is released without a positive, authenticated verdict.
The two vetoes of the WhatsApp route apply here too: the model on Pro can read files, so an answer that
holds a secret or a canary is dropped, and so is one with a price that was not in what it was given.

Personal data the visitor wrote (question, history, wizard context) is replaced by plain words, such as
"(a phone number)", before the wire is built, and nothing is put back. The WhatsApp route sends numbered
placeholders and restores them in the answer; here the answer has no reason to repeat the visitor's own
details, and with no placeholder there is none the model can bend and the visitor see. The evidence
goes as it is: it is the public corpus this chat already quotes to anyone, and a fee or a regulation
number mistaken for a phone number could not be put back.
"""

from __future__ import annotations

import asyncio
import enum
import hashlib
import json
import logging
import math
import time
import uuid
from dataclasses import dataclass
from typing import Any

import asyncpg

from backend.app.core.config import settings
from backend.services.common.background import spawn
from backend.services.integrations import wa_broker
from backend.services.integrations.wa_codex_leg import _canary_tokens
from backend.services.integrations.wa_completion_envelope import decode_completion
from backend.services.integrations.wa_finalize import _codex_egress_veto
from backend.services.misc.passport_validity import (
    asks_old_passport_validity,
    passport_validity_evidence,
)
from backend.services.rag.agentic._support_signal import SupportVerdict
from backend.services.rag.agentic.wa_dlp import _PLACEHOLDER_RE, redact_package_fields
from backend.services.rag.agentic.wa_package_builder import ContextPackage, _canonical_wire

logger = logging.getLogger(__name__)

# The visitor waits on an open request: the search, Claude and this door share one budget, under the
# 60 s after which an idle connection is dropped in front of the backend.
TOTAL_BUDGET_S = 50.0
MAX_DEADLINE_S = wa_broker.WEB_DEADLINE_MAX_S
# Below this a normal answer (about 13 s, judge included) has no time to arrive.
MIN_DEADLINE_S = 15.0
# The job's deadline runs on the database clock from the moment it is offered. This is the wall-clock
# room around it for a busy connection pool or admission lock.
HARD_MARGIN_S = 4.0
# Shortest pause before an abandoned job is closed a second time.
SECOND_PASS_MIN_S = 1.0
# How much of each earlier turn the model reads, as at the Claude door.
HISTORY_CHARS = 200
# How much of it the redaction reads first: as long as a question may be, not megabytes.
REDACTED_CHARS = 4000
# The end of a turn cut there may be half a number, which the redaction does not recognise: dropped.
CUT_TAIL_CHARS = 100

# What the model reads in place of each kind of personal data wa_dlp finds.
_PLAIN_WORDS = {
    "BANK_ACCOUNT": "(a bank account number)",
    "CREDENTIAL": "(a password or key)",
    "EMAIL": "(an email address)",
    "NIK_KTP": "(an identity card number)",
    "NPWP": "(a tax number)",
    "PASSPORT": "(a passport number)",
    "PHONE": "(a phone number)",
}


class FallbackOutcome(str, enum.Enum):
    ANSWERED = "answered"
    UNSUPPORTED = "unsupported"  # the judge ruled that the evidence does not carry an answer
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class FallbackAnswer:
    outcome: FallbackOutcome
    text: str = ""


_UNAVAILABLE = FallbackAnswer(FallbackOutcome.UNAVAILABLE)


def _in_plain_words(redacted: str) -> str:
    return _PLACEHOLDER_RE.sub(
        lambda found: _PLAIN_WORDS.get(found.group(1), "(a personal detail)"), redacted
    )


def build_package(
    *,
    instructions: str,
    wizard_context: str,
    question: str,
    history: list[dict[str, str]],
    chunks: list[str],
) -> ContextPackage:
    """Seal the question, without the visitor's personal data, and its evidence in the daemon's wire.

    ``history`` comes whole and is shortened here, after the redaction: a number cut in half is one
    the redaction no longer recognises.
    """

    def _shortened(turn: dict[str, str], whole: dict[str, str]) -> dict[str, str]:
        text = _in_plain_words(turn["content"])
        if len(whole["content"]) > REDACTED_CHARS:
            text = text[:-CUT_TAIL_CHARS]
        return {**turn, "content": text[:HISTORY_CHARS]}

    redacted = redact_package_fields(
        [
            *({**turn, "content": turn["content"][:REDACTED_CHARS]} for turn in history),
            {"role": "user", "content": question},
        ],
        [],
        search_query=wizard_context,
    )
    fields: dict[str, Any] = {
        "history": [
            _shortened(turn, whole)
            for turn, whole in zip(redacted.history[:-1], history, strict=True)
        ]
        + [{**turn, "content": _in_plain_words(turn["content"])} for turn in redacted.history[-1:]],
        "chunks": [{"text": text} for text in chunks],
        "pricing_block": None,
        "persona_digest": f"{_in_plain_words(redacted.search_query or '')}{instructions}",
        # The three values the daemon reads before it drafts while the judge votes.
        "evidence_inputs": {"dlp": True, "abstain": False, "support_judge": "deferred:broker"},
        "thread_epoch": 0,
    }
    digest = hashlib.sha256(_canonical_wire(fields).encode("utf-8")).hexdigest()
    return ContextPackage(**fields, package_hash=digest)


async def answer_through_broker(
    pool: asyncpg.Pool,
    *,
    instructions: str,
    wizard_context: str,
    question: str,
    history: list[dict[str, str]],
    chunks: list[str],
    elapsed_s: float,
) -> FallbackAnswer:
    """One attempt through the bridge. Never raises: every failure is ``UNAVAILABLE``."""
    deadline_s = min(MAX_DEADLINE_S, TOTAL_BUDGET_S - elapsed_s)
    broker_key = settings.wa_broker_key
    if (
        not settings.visa_chat_broker_fallback
        or not broker_key
        or not math.isfinite(deadline_s)
        or deadline_s < MIN_DEADLINE_S
    ):
        return _UNAVAILABLE
    # A task of its own, left behind when the time is over: a cancelled call on a connection that went
    # silent ends only at the pool's command timeout (30 s), and the visitor is not held for it.
    asking = spawn(
        _ask_quietly(
            pool,
            broker_key=broker_key,
            deadline_s=deadline_s,
            instructions=instructions,
            wizard_context=wizard_context,
            question=question,
            history=history,
            chunks=chunks,
        ),
        name="visa-chat-fallback-ask",
    )
    try:
        await asyncio.wait({asking}, timeout=deadline_s + HARD_MARGIN_S)
    finally:
        asking.cancel()
    if asking.done() and not asking.cancelled():
        return asking.result()
    logger.error("visa chat fallback failed: out of time")
    return _UNAVAILABLE


async def _ask_quietly(
    pool: asyncpg.Pool, *, broker_key: str, deadline_s: float, instructions: str, **asked: Any
) -> FallbackAnswer:
    try:
        return await _ask(
            pool,
            package=build_package(instructions=instructions, **asked),
            instructions=instructions,
            broker_key=broker_key,
            deadline_s=deadline_s,
        )
    except Exception as exc:
        # The TYPE only: the text may carry the visitor's question.
        logger.error("visa chat fallback failed: %s", type(exc).__name__)
        return _UNAVAILABLE


async def _ask(
    pool: asyncpg.Pool,
    *,
    package: ContextPackage,
    instructions: str,
    broker_key: str,
    deadline_s: float,
) -> FallbackAnswer:
    job_id = uuid.uuid4()
    overdue_at = time.monotonic() + deadline_s + wa_broker.WEB_CLOSE_GRACE_S
    left_open = True
    try:
        async with pool.acquire() as conn:
            offer = await wa_broker.offer_web_job(
                conn,
                job_id=job_id,
                package=package.wire_text(),
                evidence_inputs=json.dumps(package.evidence_inputs),
                package_hash=package.package_hash,
                deadline_s=deadline_s,
            )
        if offer.outcome is not wa_broker.OfferOutcome.OFFERED:
            left_open = False
            logger.warning("visa chat fallback: not offered (%s)", offer.outcome.value)
            return _UNAVAILABLE
        wait = await wa_broker.wait_for_job(pool, job_id)
        if wait.outcome is not wa_broker.WaitOutcome.COMPLETED:
            logger.warning(
                "visa chat fallback: job %s ended %s (%s)",
                job_id,
                wait.outcome.value,
                wait.error_class,
            )
            return _UNAVAILABLE
        async with pool.acquire() as conn:
            sealed = await wa_broker.consume_result(conn, job_id)
        left_open = sealed is None
    finally:
        if left_open:
            # The visitor left, the time ran out or a call failed. A task of its own, because this
            # one may be under cancellation.
            spawn(_close(pool, job_id, overdue_at), name="visa-chat-fallback-close")
    # Our own instructions are no source of a price: their 60 and 180 are days.
    told = package.persona_digest.removesuffix(instructions)
    return _release(sealed, package, told=told, broker_key=broker_key, job_id=job_id)


async def _close(pool: asyncpg.Pool, job_id: uuid.UUID, overdue_at: float) -> None:
    """Erase the abandoned question now, and once more when its time is over.

    The daemon's next poll closes the row. The second pass is for what the first one missed: a
    database that was away, or an offer that was still being written when the visitor's time ended.
    """
    for wait_s in (0.0, max(SECOND_PASS_MIN_S, overdue_at - time.monotonic())):
        await asyncio.sleep(wait_s)
        try:
            async with pool.acquire() as conn:
                await wa_broker.close_web_jobs(conn, job_id)
        except Exception as exc:
            logger.warning("visa chat fallback: job %s not closed: %s", job_id, type(exc).__name__)


def _release(
    sealed: str | None, package: ContextPackage, *, told: str, broker_key: str, job_id: uuid.UUID
) -> FallbackAnswer:
    """Only an authentic, supported and clean answer becomes text for the visitor."""
    completion = decode_completion(sealed, key=broker_key, package_hash=package.package_hash)
    if completion is None:
        logger.error("visa chat fallback: job %s has no authentic verdict", job_id)
        return _UNAVAILABLE
    if completion.verdict is not SupportVerdict.SUPPORTED:
        logger.info("visa chat fallback: job %s %s", job_id, completion.verdict.value)
        return FallbackAnswer(FallbackOutcome.UNSUPPORTED)
    text = (completion.answer or "").strip()
    # Nor is the passport rule, whose figures are months and articles.
    passages = [c["text"] for c in package.chunks if c["text"] != passport_validity_evidence()]
    veto = _codex_egress_veto(
        text,
        price_sources=[*passages, told],
        price_rows=(),  # no total passes: a sum that no source states is withheld
        secret_scan=True,
        canary_tokens=(*_canary_tokens(), broker_key),  # the daemon's user holds that key too
        thread_id=f"web job {job_id}",
    )
    reason = veto[0] if veto else None
    if reason is None and asks_old_passport_validity(text):
        reason = "superseded_passport_validity"  # 18 or 30 months: the rule before August 2023
    if reason is not None:
        logger.error("visa chat fallback: job %s answer withheld (%s)", job_id, reason)
        return _UNAVAILABLE
    logger.info("visa chat fallback: job %s answered", job_id)
    return FallbackAnswer(FallbackOutcome.ANSWERED, text)
