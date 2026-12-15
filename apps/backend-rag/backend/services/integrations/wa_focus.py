"""One-turn WhatsApp receipts. Neither free-form replies nor amounts are state."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import asyncpg

from backend.services.integrations import wa_dialogue as dialogue

if TYPE_CHECKING:
    from backend.services.integrations.wa_inbox_bot import BoundThreadContext

logger = logging.getLogger(__name__)

# Read the actual last four rows, including empty messages and unsent stubs.
# The webhook inserts each customer message and its bot stub in one transaction.
# A later inbound, manual reply or intervening media thus breaks the sequence.
_RECEIPT = """
WITH tail AS (
    SELECT ARRAY(SELECT id FROM meta_inbox_messages WHERE thread_id = $1
                 ORDER BY id DESC LIMIT 4) AS ids
)
SELECT prev.focus_kind
FROM tail
JOIN wa_outbox cur ON cur.id = $2 AND cur.thread_id = $1
JOIN meta_inbox_threads t ON t.thread_id = cur.thread_id
JOIN meta_inbox_messages anchor ON anchor.id = cur.inbound_message_id AND anchor.thread_id = $1
JOIN wa_outbox prev ON prev.message_id = ids[3] AND prev.thread_id = $1
JOIN meta_inbox_messages reply ON reply.id = prev.message_id AND reply.thread_id = $1
JOIN meta_inbox_messages cause ON cause.id = prev.inbound_message_id AND cause.thread_id = $1
WHERE cur.message_id = ids[1] AND anchor.id = ids[2] AND cause.id = ids[4]
  AND anchor.id = $3 AND cur.claim_token = $4 AND cur.status = 'generating'
  AND cur.needs_generation AND prev.needs_generation
  AND t.human_handling IS FALSE AND t.handling_version = $5 AND prev.focus_epoch = $5
  AND anchor.direction = 'inbound' AND anchor.sender_role = 'customer' AND anchor.media_type = 'text'
  AND cause.direction = 'inbound' AND cause.sender_role = 'customer' AND cause.media_type = 'text'
  AND btrim(cause.body) <> '' AND btrim(anchor.body) <> ''
  AND prev.status = 'done' AND prev.abstained_at IS NULL
  AND ((prev.served_by = 'codex' AND prev.focus_kind IN ('investor_documents', 'investor_timing'))
    OR (prev.served_by = 'scripted_clarification' AND prev.focus_kind = 'investor_menu'))
  AND reply.direction = 'outbound' AND reply.sender_role = 'bot' AND btrim(reply.body) <> ''
  AND reply.media_type IS NULL AND reply.status IN ('delivered', 'read')
  AND reply.meta_message_id IS NOT NULL AND reply.sent_at <= anchor.created_at
  AND reply.sent_at > now() - interval '24 hours'
"""


@dataclass(frozen=True)
class Receipt:
    inbound_id: int
    kind: str

    async def prepare_send(
        self,
        conn: asyncpg.Connection,
        *,
        thread_id: int,
        outbox_id: int,
        message_id: int,
        claim_token: UUID,
        epoch: int,
        body: str,
    ) -> str | None:
        """Last local step before transport. Never hold a lock across Graph."""
        async with conn.transaction():
            # Take the thread first, exactly as takeover does. The next
            # statement also sees any webhook that committed while we waited.
            await conn.fetchval(
                "SELECT 1 FROM meta_inbox_threads WHERE thread_id = $1 FOR UPDATE", thread_id
            )
            held = await conn.fetchval(
                """SELECT 1 FROM wa_outbox
                   WHERE id = $1 AND claim_token = $2 AND status = 'generating'
                     AND thread_id = $3 AND message_id = $4 FOR UPDATE""",
                outbox_id,
                claim_token,
                thread_id,
                message_id,
            )
            if not held:
                return "fenced"
            current = await conn.fetchval(
                _RECEIPT, thread_id, outbox_id, self.inbound_id, claim_token, epoch
            )
            if current != self.kind:
                await conn.execute(
                    """UPDATE wa_outbox SET status = 'failed',
                              generation_fall_off_reason = 'stand_down_drift',
                              generation_fall_off_at = NOW()
                       WHERE id = $1 AND claim_token = $2 AND status = 'generating'""",
                    outbox_id,
                    claim_token,
                )
                # An unsent draft must not enter the successor's history.
                await conn.execute(
                    """UPDATE meta_inbox_messages SET status = 'failed', body = NULL,
                              error = 'aborted_focus_drift'
                       WHERE id = $1 AND sender_role = 'bot'""",
                    message_id,
                )
                return "failed"
            await conn.execute(
                "UPDATE meta_inbox_messages SET status = 'sending', body = $2 WHERE id = $1",
                message_id,
                body,
            )
        return None


@dataclass(frozen=True)
class Turn:
    question: str
    clarification: str | None = None
    focus: str | None = None
    choice: str | None = None
    receipt: Receipt | None = None


def unavailable(history: list[dict[str, str]]) -> str:
    return {
        "it": "Non riesco a verificare questo totale sul listino. Per chiedere al team, scrivi «parlare con un consulente».",
        "en": "I can’t verify this total on the price list. To ask the team, reply “talk to a consultant”.",
        "id": "Saya belum bisa memastikan total ini di daftar harga. Untuk menghubungi tim, balas “bicara dengan konsultan”.",
    }[dialogue.focus_menu(history) or "en"]


async def resolve(
    pool: asyncpg.Pool,
    bound: BoundThreadContext,
    *,
    thread_id: int,
    outbox_id: int,
    claim_token: UUID,
    epoch: int,
) -> Turn:
    query, history = bound.query, bound.history
    clarification, question = dialogue.resolve_turn(query, history)
    ordinary = Turn(question, clarification)
    if bound.media_type != "text" or not bound.inbound_message_id:
        return ordinary
    if kind := dialogue.investor_request(query, question, history):
        return Turn(question, focus=kind)

    menu = dialogue.focus_menu(history)
    selection = dialogue.stage_selection(query, menu) if menu else None
    named = dialogue.named_product_quote(query, menu) if menu and not selection else None
    total = dialogue._total_language(query)
    pair = dialogue._pair(history)
    scenario = dialogue._scenario(pair[0]) if total and pair else None
    if not (selection or named or (scenario and scenario[1] == "investment")):
        return ordinary
    try:
        async with asyncio.timeout(0.35):
            receipt = await pool.fetchval(
                _RECEIPT, thread_id, outbox_id, bound.inbound_message_id, claim_token, epoch
            )
    except Exception as exc:
        logger.info("wa_focus: receipt unavailable (%s)", type(exc).__name__)
        receipt = None

    if total and receipt in ("investor_documents", "investor_timing"):
        return Turn(
            query,
            dialogue._FOCUS_PROMPTS[total],
            focus="investor_menu",
            receipt=Receipt(bound.inbound_message_id, receipt),
        )
    if menu and (selection or named):
        if receipt == "investor_menu":
            source = Receipt(bound.inbound_message_id, receipt)
            if named:
                return Turn(named, receipt=source)
            assert selection
            return Turn(
                dialogue._STAGE_QUESTIONS[menu, selection], choice=selection, receipt=source
            )
        # A fragment after an unverified menu must not reach an unconstrained lookup.
        return Turn(query, dialogue._QUOTE_PROMPTS[menu])
    return ordinary
