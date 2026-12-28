"""Trial: which of several equal candidate invoices is shown first (28 December 2026).

A transfer often fits several open invoices equally well: same confidence, same distance from the
amount. The ranking then leaves them in the order the database returned them. Replayed on past
confirmations, putting the invoice dated nearest to the transfer first agreed with the accountant
more often. The accountant saw the old order while choosing, so the replay proves nothing yet.

While the trial is open each transfer is drawn, by a fixed hash of its id, to one of the two
orders, and always gets the same one. When the two orders make the page show a different open
invoice first, both are written once per transfer in crm_audit_log (ids only). The page is not
told that a trial runs. After LAST_DAY the order of before is back by itself and nothing more is
written.

How it is judged, fixed before the first row: among the recorded transfers confirmed by the
accountant and not reversed 15 days later, the share whose chosen invoice is the one shown first,
"nearest_date" against "as_before". The nearest date wins only if the 95% interval of the
difference is above zero and it has no more reversals; with fewer than 40 such transfers there is
no verdict.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging

import asyncpg

from backend.services.accounting.done_today_service import BUSINESS_TZ
from backend.services.accounting.matcher import MatchCandidate

logger = logging.getLogger(__name__)

AS_BEFORE = "as_before"
NEAREST_DATE = "nearest_date"
LAST_DAY = dt.date(2027, 1, 31)
# The page (plainTransferReason.ts, OpenedTransfer.tsx) lists the open invoices of the transfer's
# amount first, those tied to the client at their head, then the others; when no open invoice has
# the amount and a paid one does, the paid ones head the list. A test keeps the prefixes equal.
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
# Longest wait of each statement of the write: the page answers within its own 30 seconds.
WRITE_TIMEOUT = "500ms"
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


def first_on_page(ranked: list[MatchCandidate], paid: list[MatchCandidate]) -> int | None:
    """The open invoice the page shows first for this order; None when none heads the list."""
    same = [c for c in ranked if _has(c, SAME_AMOUNT)]
    if same:
        return next((c for c in same if _has(c, TIES_TO_CLIENT)), same[0]).invoice_id
    if not ranked or any(_has(c, SAME_AMOUNT) for c in paid):
        return None
    return ranked[0].invoice_id


async def record_shown(
    conn: asyncpg.Connection,
    *,
    txn_id: int,
    order: str,
    as_before: list[MatchCandidate],
    nearest_date: list[MatchCandidate],
    paid: list[MatchCandidate],
) -> None:
    """Write once per transfer what each order puts first on the page, when the two differ.

    Advice about a list never breaks or delays the list: a write that fails or waits is dropped
    and logged. The lock makes two requests for one transfer take turns, and the insert, a
    statement of its own, then sees the row of the first.
    """
    if today() > LAST_DAY:
        return
    before, by_date = first_on_page(as_before, paid), first_on_page(nearest_date, paid)
    if before == by_date:
        return
    shown = json.dumps({"order": order, AS_BEFORE: before, NEAREST_DATE: by_date})
    try:
        async with conn.transaction():
            await conn.execute(f"SET LOCAL statement_timeout = '{WRITE_TIMEOUT}'")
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
                shown,
            )
    except Exception as exc:  # the driver's own text can quote row values: the type only
        logger.warning("match order trial: not recorded (%s)", type(exc).__name__)
