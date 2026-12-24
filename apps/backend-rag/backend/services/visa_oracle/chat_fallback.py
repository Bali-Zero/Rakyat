"""Second door of the public visa chat: the ChatGPT subscription bridge.

``POST /api/v1/visa-oracle/chat`` answers through the Claude Console seats. When every seat fails
(credit used up, expired key, outage) the question goes to the broker on Pro that already writes the
WhatsApp answers through the owner's ChatGPT plan (owner order 2026-12-24). The daemon needs no
change: the job is the same sealed wire, so its support judge still votes on whether the retrieved
evidence carries the answer, and nothing is released without a positive, authenticated verdict.

Personal data in the question, the history and the wizard context is redacted before the wire is
built and restored only in the answer, exactly as on the WhatsApp route.
"""

from __future__ import annotations

import enum
import hashlib
import json
import logging
import math
from dataclasses import dataclass
from typing import Any

import asyncpg

from backend.app.core.config import settings
from backend.services.integrations import wa_broker
from backend.services.integrations.wa_completion_envelope import decode_completion
from backend.services.rag.agentic._support_signal import SupportVerdict
from backend.services.rag.agentic.wa_dlp import redact_package_fields, restore_text
from backend.services.rag.agentic.wa_package_builder import ContextPackage, _canonical_wire

logger = logging.getLogger(__name__)

# The visitor waits on an open request: Claude and this door share one budget, under the 60 s after
# which an idle connection is dropped in front of the backend.
TOTAL_BUDGET_S = 50.0
MAX_DEADLINE_S = 40.0
# Below this a normal answer (about 13 s, judge included) has no time to arrive.
MIN_DEADLINE_S = 15.0


class FallbackOutcome(str, enum.Enum):
    ANSWERED = "answered"
    UNSUPPORTED = "unsupported"  # the judge ruled that the evidence does not carry an answer
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class FallbackAnswer:
    outcome: FallbackOutcome
    text: str = ""


_UNAVAILABLE = FallbackAnswer(FallbackOutcome.UNAVAILABLE)


def build_package(
    *,
    instructions: str,
    wizard_context: str,
    question: str,
    history: list[dict[str, str]],
    chunks: list[str],
) -> ContextPackage:
    """Seal the redacted question and its evidence in the wire the daemon reads."""
    redacted = redact_package_fields(
        [*history, {"role": "user", "content": question}],
        [{"text": text} for text in chunks],
        search_query=wizard_context,
    )
    fields: dict[str, Any] = {
        "history": redacted.history,
        "chunks": redacted.chunks,
        "pricing_block": None,
        "persona_digest": f"{redacted.search_query or ''}{instructions}",
        # The three values the daemon reads before it drafts while the judge votes.
        "evidence_inputs": {"dlp": True, "abstain": False, "support_judge": "deferred:broker"},
        "thread_epoch": 0,
    }
    digest = hashlib.sha256(_canonical_wire(fields).encode("utf-8")).hexdigest()
    return ContextPackage(**fields, package_hash=digest, reversal_map=redacted.reversal_map)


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
    try:
        package = build_package(
            instructions=instructions,
            wizard_context=wizard_context,
            question=question,
            history=history,
            chunks=chunks,
        )
        async with pool.acquire() as conn:
            offer = await wa_broker.offer_web_job(
                conn,
                package=package.wire_text(),
                evidence_inputs=json.dumps(package.evidence_inputs),
                package_hash=package.package_hash,
                deadline_s=deadline_s,
            )
        if offer.job_id is None:
            logger.warning("visa chat fallback: not offered (%s)", offer.outcome.value)
            return _UNAVAILABLE
        wait = await wa_broker.wait_for_job(pool, offer.job_id)
        if wait.outcome is not wa_broker.WaitOutcome.COMPLETED:
            logger.warning(
                "visa chat fallback: job %s ended %s (%s)",
                offer.job_id,
                wait.outcome.value,
                wait.error_class,
            )
            return _UNAVAILABLE
        async with pool.acquire() as conn:
            sealed = await wa_broker.consume_result(conn, offer.job_id)
        completion = decode_completion(sealed, key=broker_key, package_hash=package.package_hash)
        if completion is None:
            logger.error("visa chat fallback: job %s has no authentic verdict", offer.job_id)
            return _UNAVAILABLE
        if completion.verdict is not SupportVerdict.SUPPORTED:
            logger.info("visa chat fallback: job %s %s", offer.job_id, completion.verdict.value)
            return FallbackAnswer(FallbackOutcome.UNSUPPORTED)
        text = restore_text(completion.answer or "", package.reversal_map).strip()
        if not text:
            return _UNAVAILABLE
        logger.info("visa chat fallback: job %s answered", offer.job_id)
        return FallbackAnswer(FallbackOutcome.ANSWERED, text)
    except Exception as exc:
        # The TYPE only: the text may carry the visitor's question.
        logger.error("visa chat fallback failed: %s", type(exc).__name__)
        return _UNAVAILABLE
