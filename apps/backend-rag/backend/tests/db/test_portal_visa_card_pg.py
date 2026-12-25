"""The visa card of the home and the Visa page, on a real PostgreSQL.

They told the expiry date of the visa matter, a calculated day (creation + 365): a client whose
stay ended in two days read a date in three months. Here `practices` has no `expiry_date` at all,
so a reading that asks for it again fails. Invented rows only.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from backend.app.routers import portal_dashboard as home
from backend.app.routers import portal_matters, portal_process_timeline
from backend.services.portal._mixins import dashboard
from backend.services.portal.portal_service import PortalService
from backend.tests.db.test_portal_home_dates_pg import (
    HIDDEN,
    RE_ENTRY,
    UNPLACED,
    _client,
    _document,
    _in,
)

MATTER = "ZZ1 - Zz visa"
RELATIVE = {"family_member_id": 1}


class _Pool:
    """The one connection of the test's transaction, handed out like a pool."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *exc) -> bool:
        return False


async def _matter(db_tx, client: int, status: str, category: str = "visa") -> int:
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    await db_tx.execute("ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_visible boolean")
    await db_tx.execute("ALTER TABLE practices DROP COLUMN expiry_date")
    kind = await db_tx.fetchval(
        "INSERT INTO practice_types (code, name, category) VALUES ('ZZ1', 'Zz visa', $1)"
        " RETURNING id",
        category,
    )
    return await db_tx.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, start_date, completion_date)"
        " VALUES ($1, $2, $3, $4, $5) RETURNING id",
        client,
        kind,
        status,
        date(2026, 1, 5),
        date(2026, 3, 9),
    )


@pytest.fixture
def refused(monkeypatch) -> list[Any]:
    """The readings that the portal degrades: one that is refused must fail the test."""
    why: list[Any] = []
    for module in (home, dashboard):
        monkeypatch.setattr(module.logger, "warning", lambda *a, **_: why.append(a))
    return why


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("matter", "card", "documents", "told"),
    [
        # no document: the matter gives the name, the client card gives the date if it has one
        ("completed", None, [], ("active", MATTER, None)),
        ("completed", 40, [], ("warning", MATTER, 40)),
        ("completed", 0, [], ("expired", MATTER, 0)),
        ("completed", -1, [], ("active", MATTER, None)),
        ("in_progress", 40, [], ("pending", MATTER, None)),
        (None, 40, [], ("warning", "Stay permit", 40)),
        (None, -1, [], ("none", None, None)),
        # a document says the date and gives the name
        ("completed", 90, [("visa", 2, {})], ("warning", "visa", 2)),
        ("completed", 40, [("kitas", 200, {})], ("active", "kitas", 200)),
        ("in_progress", None, [("kitas", 40, {})], ("warning", "kitas", 40)),
        ("completed", 9, [("visa", 40, UNPLACED)], ("warning", "visa", 40)),
        ("completed", 9, [("kitas", 40, {}), ("visa", 300, RE_ENTRY)], ("warning", "kitas", 40)),
        # the stamp of the stay sets the day, not the longer validity of the visa
        (None, 300, [("visa", 300, {}), ("itk", 40, {})], ("warning", "visa", 40)),
        (None, None, [("itk", 40, {})], ("warning", "Stay permit", 40)),
        ("completed", None, [("itk", 40, {})], ("warning", MATTER, 40)),
        # a paper of a relative, or one the client may not see, says nothing
        ("completed", None, [("kitas", 40, RELATIVE)], ("active", MATTER, None)),
        ("completed", None, [("kitas", 40, HIDDEN)], ("active", MATTER, None)),
        (None, None, [("kitas", 40, RELATIVE)], ("none", None, None)),
        # a permit that is over is told for 30 days, a stamp that is over is not
        ("completed", None, [("kitas", -29, {})], ("expired", "kitas", -29)),
        ("completed", None, [("kitas", -30, {})], ("none", None, None)),
        ("completed", None, [("itk", -1, {})], ("none", None, None)),
        (None, 300, [("visa", 300, {}), ("itk", -1, {})], ("none", None, None)),
        ("in_progress", None, [("kitas", -30, {})], ("pending", MATTER, None)),
        (None, None, [("passport", 40, {})], ("none", None, None)),
        # a document without a date gives the name only, and only when there is no matter
        ("completed", 40, [("visa", None, {})], ("warning", MATTER, 40)),
        (None, 40, [("visa", None, {})], ("warning", "visa", 40)),
        (None, -40, [("visa", None, {})], ("active", "visa", None)),
        ("completed", None, [("kitas", -30, {}), ("visa", None, {})], ("active", "visa", None)),
        (None, None, [], ("none", None, None)),
    ],
    ids=str,
)
async def test_the_card_and_the_page_tell_the_same(
    db_tx, refused, matter, card, documents, told
) -> None:
    client = await _client(db_tx, visa=card)
    if matter:
        await _matter(db_tx, client, matter)
    for uploaded, (kind, ends, columns) in enumerate(documents):
        created = await db_tx.fetchval("SELECT now() + $1 * interval '1 hour'", uploaded)
        await _document(db_tx, client, kind, ends, created_at=created, **columns)
    service = PortalService(_Pool(db_tx))
    who = {"client_id": client, "email": "person.one@example.test"}

    tile = (await service.get_dashboard(client, current_user=who))["visa"]
    page = await service.get_visa_status(client, current_user=who)

    status, name, days = told
    assert (tile["status"], tile["type"], tile["daysRemaining"]) == told
    assert tile["expiryDate"] == (None if days is None else _in(days).isoformat())
    if status == "none":
        assert page["current"] is None
    elif matter != "in_progress":  # the page names completed matters only
        assert (page["current"]["type"], page["current"]["daysRemaining"]) == (name, days)
        assert (page["current"]["status"] == "expired") == (status == "expired")
    if matter == "completed":
        assert [h["period"] for h in page["history"]] == ["Jan 2026 - Mar 2026"]
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize("category", ["visa", "tax", "company"])
async def test_no_page_of_the_portal_asks_for_the_date_of_a_matter(
    db_tx, refused, category
) -> None:
    client = await _client(db_tx)
    matter = await _matter(db_tx, client, "completed", category)
    pool = _Pool(db_tx)
    service = PortalService(pool)
    who = {"client_id": client, "email": "person.one@example.test"}

    assert await home._fetch_deadlines(db_tx, client) == []
    await service.get_tax_overview(client, current_user=who)
    listed = await portal_matters.list_matters(client=who, pool=pool)
    assert [m["next_deadline"] for m in listed["matters"]] == [None]
    timeline = await portal_process_timeline._build_timeline(pool, matter, client)
    assert timeline["expiry_date"] is None
    assert refused == []
