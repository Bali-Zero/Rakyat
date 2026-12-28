"""Trial: which of several equal candidate invoices is shown first (28 December 2026).

A transfer often fits several open invoices equally well: same confidence, same distance from the
amount. The ranking then leaves them in the order the database returned them. Replayed on past
confirmations, putting the invoice dated nearest to the transfer first agreed with the accountant
more often. The accountant saw the old order while choosing, so the replay proves nothing yet.

While the trial is open each transfer is drawn, by a fixed hash of its id, to one of the two
orders, and always gets the same one. Observed are the transfers whose page is a plain list to
choose from (yellow light) headed by a different open invoice in each order: both heads are
written once per transfer in crm_audit_log (ids only), after the page has had its answer. The
page is not told that a trial runs. After LAST_DAY the order of before is back by itself and
nothing more is written.

How it is judged, fixed before the first row: among the written transfers confirmed by the
accountant and not reversed 15 days later, the share whose chosen invoice is the head of the
order drawn, "nearest_date" against "as_before". Which transfers are written does not depend on
the draw, so the two groups compare. The nearest date wins only if the 95% interval of the
difference is above zero and it has no more reversals; with fewer than 40 such transfers there
is no verdict.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import logging

import asyncpg

from backend.services.accounting.done_today_service import BUSINESS_TZ
from backend.services.accounting.lights import YELLOW
from backend.services.accounting.matcher import MatchCandidate

logger = logging.getLogger(__name__)

AS_BEFORE = "as_before"
NEAREST_DATE = "nearest_date"
LAST_DAY = dt.date(2027, 1, 31)
# The page (plainTransferReason.ts, OpenedTransfer.tsx) puts at the head of a yellow transfer's
# list the open invoices of its amount, those tied to the client first. When no open invoice has
# the amount a paid one heads the list. A test keeps these prefixes equal to the page's.
SAME_AMOUNT = (
    "exact amount match",
    "exact remaining balance",
    "matches amount net of PPh23",
    "FX difference",
)
TIES_TO_CLIENT = (
    "invoice number in bank memo",
    "payer matches the company on the invoice",
    "payer name ~ client",
    "payer paid for this client before",
)
WRITE_SECONDS = 10  # the write runs after the answer: this only gives the connection back
ENTITY_TYPE = "bank_transaction"
CHANGE_TYPE = "match_order_shown"


def today() -> dt.date:
    return dt.datetime.now(BUSINESS_TZ).date()


def drawn_order(txn_id: int) -> str:
    """The order this transfer is shown in: a coin toss that never changes for one transfer."""
    if today() > LAST_DAY:
        return AS_BEFORE
    digest = hashlib.sha256(f"match-order-trial-1:{txn_id}".encode()).digest()
    return NEAREST_DATE if digest[0] % 2 else AS_BEFORE


def _has(candidate: MatchCandidate, prefixes: tuple[str, ...]) -> bool:
    return any(reason.startswith(prefixes) for reason in candidate.reasons)


def head_of_list(ranked: list[MatchCandidate]) -> int | None:
    """The open invoice at the head of the page's list; None when no open one has the amount."""
    same = [c for c in ranked if _has(c, SAME_AMOUNT)]
    if not same:
        return None
    return next((c for c in same if _has(c, TIES_TO_CLIENT)), same[0]).invoice_id


def heads_to_record(
    light: str, *, as_before: list[MatchCandidate], nearest_date: list[MatchCandidate]
) -> dict[str, int] | None:
    """The head of the list in each order, or None when this transfer tells the trial nothing.

    A green or recorded transfer opens on its one suggested invoice, not on the list. A recorded
    one whose link is refused does open on the list; it is left out too, in both orders alike.
    """
    if today() > LAST_DAY or light != YELLOW:
        return None
    before, by_date = head_of_list(as_before), head_of_list(nearest_date)
    if before is None or by_date is None or before == by_date:
        return None
    return {AS_BEFORE: before, NEAREST_DATE: by_date}


async def record_heads(
    pool: asyncpg.Pool, *, txn_id: int, order: str, heads: dict[str, int]
) -> None:
    """Write them once per transfer. Runs after the answer, on a connection of its own.

    The lock makes two requests for one transfer take turns, and the insert, a statement of its
    own, then sees the row of the first. A write that fails or waits too long is dropped.
    """
    try:
        async with asyncio.timeout(WRITE_SECONDS), pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", f"{CHANGE_TYPE}:{txn_id}"
            )
            await conn.execute(
                """
                INSERT INTO crm_audit_log
                    (entity_type, entity_id, change_type, user_email, new_state)
                SELECT $1::text, $2::int, $3::text, 'system', $4::text::jsonb
                WHERE NOT EXISTS (
                    SELECT 1 FROM crm_audit_log
                    WHERE entity_type = $1::text AND entity_id = $2::int AND change_type = $3::text
                )
                """,
                ENTITY_TYPE,
                txn_id,
                CHANGE_TYPE,
                json.dumps({"order": order, **heads}),
            )
    except Exception as exc:  # the driver's own text can quote row values: the type only
        logger.warning("match order trial: not recorded (%s)", type(exc).__name__)
