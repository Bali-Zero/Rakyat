"""The portal home reads the visa and passport dates of the client from a real PostgreSQL.

It asked for a column that `clients` does not have: every reading failed, and the home said "no
deadlines in the next 30 days" to all. The table is a copy of the real one, so a wrong name fails.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from backend.app.routers.portal_dashboard import _fetch_deadlines
from backend.services.crm.issued_visa_fields import business_today


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visa", "passport", "told"),
    [
        (0, 30, ["Visa expiry", "Passport expiry"]),
        (30, 0, ["Passport expiry", "Visa expiry"]),
        (31, 12, ["Passport expiry"]),
        (12, 31, ["Visa expiry"]),
        (-1, -1, []),
        (None, None, []),
    ],
)
async def test_the_home_tells_the_dates_of_the_next_30_days(db_tx, visa, passport, told) -> None:
    await db_tx.execute("CREATE TEMP TABLE clients (LIKE public.clients INCLUDING DEFAULTS)")
    # production has the column, the schema of the tests does not (migration 451)
    await db_tx.execute("ALTER TABLE clients ADD COLUMN IF NOT EXISTS visa_expiry_date date")
    today = business_today()
    dates = [None if days is None else today + timedelta(days=days) for days in (visa, passport)]
    client = await db_tx.fetchval(
        "INSERT INTO clients (full_name, visa_expiry_date, passport_expiry)"
        " VALUES ('Person One', $1, $2) RETURNING id",
        *dates,
    )
    deadlines = await _fetch_deadlines(db_tx, client)
    assert [d["label"] for d in deadlines] == told
    assert {d["due_date"] for d in deadlines} <= {d.isoformat() for d in dates if d}
