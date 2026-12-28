"""Trial, until 31 January 2027: which of several equal candidates comes first.

A transfer often fits several open invoices equally well: same confidence, same distance from the
amount. Which of them headed the list was the database's row order. Replayed on past
confirmations, the invoice dated nearest to the transfer was the accountant's choice more often;
but the accountant was looking at the old order, so the replay proves nothing yet.

Each transfer is drawn, by a fixed hash of its id, to one of two orders among equals: the lowest
invoice id first, or the nearest date first. Nothing is stored here and the page is not told.
Both orders are pure functions of the invoices open at that moment, so a read-only job outside
this app rebuilds them within the hour of each confirmation and keeps the two first ids. It does
not wait for the end of the trial, because an invoice issued again takes a new date and amount
(3 of 369 in the 40 days before). After LAST_DAY every transfer gets the lowest id first.

How it is judged on 15 February 2027, fixed before the first transfer was drawn. Counted are the
transfers first confirmed between the day after the trial went live and LAST_DAY, whose list on
the page would start with a different invoice in each order, both rebuilt as of the confirmation.
The measure is the share whose confirmed invoice heads the order drawn, nearest date against
lowest id. The nearest date wins only if the 95% interval of the difference is above zero and no
larger share of its confirmations was reversed within 15 days; with fewer than 40 such transfers
there is no verdict.

What the rebuilding cannot see. An invoice issued while the accountant had the list open has the
highest id: it can take the head of the rebuilt nearest-date order only, so it counts against the
nearest date, never for it. An invoice issued again in the hour after a confirmation is missing
from both orders. Transfers rebuilt more than a day late are left out, whatever their draw.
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
