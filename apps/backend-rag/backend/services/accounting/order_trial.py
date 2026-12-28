"""Trial, until 31 January 2027: which of several equal candidates comes first.

A transfer often fits several open invoices equally well: same confidence, same distance from the
amount. Which of them headed the list was the database's row order. Replayed on past
confirmations, the invoice dated nearest to the transfer was the accountant's choice more often;
but the accountant was looking at the old order, so the replay proves nothing yet.

Each transfer is drawn, by a fixed hash of its id, to one of two orders among equals: the lowest
invoice id first, or the nearest date first. Nothing is stored and the page is not told. Both
orders are pure functions of the invoices open at that moment, so the verdict rebuilds them from
the confirmations already on record. After LAST_DAY every transfer gets the lowest id first.

How it is judged on 15 February 2027, fixed before the first transfer was drawn. Counted are the
transfers first confirmed between the day after the trial went live and LAST_DAY, whose list on
the page would start with a different invoice in each order, both rebuilt as of the confirmation.
The measure is the share whose confirmed invoice heads the order drawn, nearest date against
lowest id. Which transfers are counted does not depend on the draw. The nearest date wins only if
the 95% interval of the difference is above zero and no more of its confirmations were reversed
within 15 days; with fewer than 40 such transfers there is no verdict.
"""

from __future__ import annotations

import datetime as dt
import hashlib

from backend.services.accounting.done_today_service import BUSINESS_TZ

LAST_DAY = dt.date(2027, 1, 31)


def today() -> dt.date:
    return dt.datetime.now(BUSINESS_TZ).date()


def nearest_date_drawn(txn_id: int, on: dt.date) -> bool:
    """A coin toss that never changes for one transfer; always False once the trial is over."""
    if on > LAST_DAY:
        return False
    return hashlib.sha256(f"match-order-trial-1:{txn_id}".encode()).digest()[0] % 2 == 1
