"""Trial: which of several equal candidate invoices is shown first (28 December 2026).

A transfer often fits several open invoices equally well: same confidence, same distance from the
amount. The ranking then leaves them in the order the database returned them. Replayed on past
confirmations, putting the invoice dated nearest to the transfer first agreed with the accountant
more often. The accountant saw the old order while choosing, so the replay proves nothing yet.

While the trial is open each transfer is drawn, by a fixed hash of its id, to one of the two
orders, and always gets the same one. When the two orders would show a different invoice first,
both are written once per transfer in crm_audit_log (ids only). The page is not told that a trial
runs. After LAST_DAY the order of before is back by itself and nothing more is written.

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


async def record_shown(
    conn: asyncpg.Connection,
    *,
    txn_id: int,
    order: str,
    as_before: list[MatchCandidate],
    nearest_date: list[MatchCandidate],
) -> None:
    """Write once per transfer what each order shows first, when the two differ.

    Advice about a list never breaks the list: a failed write is logged and forgotten.
    """
    if today() > LAST_DAY or not as_before or not nearest_date:
        return
    if as_before[0].invoice_id == nearest_date[0].invoice_id:
        return
    shown = {
        "order": order,
        AS_BEFORE: as_before[0].invoice_id,
        NEAREST_DATE: nearest_date[0].invoice_id,
    }
    try:
        await conn.execute(
            """
            INSERT INTO crm_audit_log (entity_type, entity_id, change_type, user_email, new_state)
            SELECT $1::text, $2::int, $3::text, 'system', $4::text::jsonb
            WHERE NOT EXISTS (
                SELECT 1 FROM crm_audit_log
                WHERE entity_type = $1::text AND entity_id = $2::int AND change_type = $3::text
            )
            """,
            ENTITY_TYPE,
            txn_id,
            CHANGE_TYPE,
            json.dumps(shown),
        )
    except Exception as exc:  # the driver's own text can quote row values: the type only
        logger.warning("match order trial: not recorded (%s)", type(exc).__name__)
