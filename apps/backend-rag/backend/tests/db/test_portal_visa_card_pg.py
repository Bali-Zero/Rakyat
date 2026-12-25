"""The visa card of the home and the Visa page, on a real PostgreSQL.

They told the expiry date of the visa matter, a calculated day (creation + 365): a client whose
stay ended in two days read a date in three months. Here `practices` has no `expiry_date` at all,
so a reading that asks for it again fails. Invented rows only.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

import asyncpg
import pytest

from backend.app.routers import portal_dashboard as home
from backend.app.routers import portal_matters, portal_process_timeline
from backend.services.crm import client_attention
from backend.services.portal._mixins import dashboard
from backend.services.portal.portal_service import PortalService
from backend.tests.db import test_portal_home_dates_pg as papers
from backend.tests.db.test_portal_home_dates_pg import (
    HIDDEN,
    RE_ENTRY,
    STAMP,
    UNPLACED,
    _client,
    _document,
    _in,
)

MATTER = "ZZ1 - Zz visa"
RELATIVE = {"family_member_id": 1}
KITAS_TEXT = {"ocr_extracted_data": '{"raw_response": {"visa_type": "KITAS"}}'}
LONG_AGO = {"created_at": datetime(2026, 1, 1, tzinfo=timezone.utc)}


@pytest.fixture(autouse=True)
def one_day(monkeypatch) -> None:
    """One day in Bali for the rows and for the code, whatever the hour of the run."""
    day = client_attention.today_wita()
    for module in (client_attention, dashboard, papers):
        monkeypatch.setattr(module, "today_wita", lambda: day)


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


async def _papers(db_tx, client: int, documents: list[tuple[str, int | None, dict]]) -> None:
    """The first is filed first; all are filed today unless the row says when."""
    now = await db_tx.fetchval("SELECT now()")
    for uploaded, (kind, ends, columns) in enumerate(documents):
        when = {"created_at": now + timedelta(minutes=uploaded)}
        await _document(db_tx, client, kind, ends, **{**when, **columns})


async def _tile_and_page(db_tx, client: int) -> tuple[dict[str, Any], dict[str, Any]]:
    service = PortalService(_Pool(db_tx))
    who = {"client_id": client, "email": "person.one@example.test"}
    tile = (await service.get_dashboard(client, current_user=who))["visa"]
    return tile, await service.get_visa_status(client, current_user=who)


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
        (None, 40, [], ("warning", "Stay permit", 40)),
        (None, -1, [], ("none", None, None)),
        # a document says the date and gives the name
        ("completed", 90, [("visa", 2, {})], ("warning", "visa", 2)),
        ("completed", 40, [("kitas", 200, {})], ("active", "kitas", 200)),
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
        ("completed", None, [("itk", 0, {})], ("expired", MATTER, 0)),
        ("completed", None, [("itk", -1, {})], ("none", None, None)),
        (None, 300, [("visa", 300, {}), ("itk", -1, {})], ("none", None, None)),
        (None, None, [("passport", 40, {})], ("none", None, None)),
        # a document without a date gives the name only, and only when there is no matter
        ("completed", 40, [("visa", None, {})], ("warning", MATTER, 40)),
        (None, 40, [("visa", None, {})], ("warning", "visa", 40)),
        (None, -40, [("visa", None, {})], ("active", "visa", None)),
        (None, None, [], ("none", None, None)),
        # a stamp filed as a visa is a paper of the client like the others: it names itself
        (None, None, [("visa", 40, STAMP)], ("warning", "visa", 40)),
        ("completed", None, [("visa", -1, STAMP)], ("expired", "visa", -1)),
        ("completed", 9, [("visa", 300, {}), ("visa", -30, STAMP)], ("none", None, None)),
        # what is over is current again only through a paper that was filed after its end
        ("completed", None, [("kitas", -30, {}), ("visa", None, {})], ("active", "visa", None)),
        ("completed", None, [("kitas", -30, {}), ("visa", None, LONG_AGO)], ("none", None, None)),
        (None, None, [("itk", -1, {}), ("visa", 300, LONG_AGO)], ("none", None, None)),
        # the same paper filed twice, the later one hidden: the client can see what it says
        (None, None, [("visa", 40, {}), ("visa", 40, HIDDEN)], ("warning", "visa", 40)),
        # the latest paper is hidden: no day is told, and an ended paper is not told as active
        (None, None, [("kitas", 20, HIDDEN), ("kitas", -1, {})], ("none", None, None)),
        ("completed", None, [("kitas", -1, HIDDEN), ("kitas", -20, {})], ("none", None, None)),
        (None, None, [("visa", 60, {}), ("itk", 90, HIDDEN)], ("active", "visa", None)),
        # a re-entry permit names nothing; an exit permit closes the stay
        (None, 40, [("visa", 5, RE_ENTRY)], ("warning", "Stay permit", 40)),
        (None, None, [("itk", 40, {}), ("visa", 5, RE_ENTRY)], ("warning", "Stay permit", 40)),
        ("completed", 9, [("kitas", 10, {}), ("epo", 20, {})], ("none", None, None)),
        (
            None,
            None,
            [("visa", 60, {}), ("other", 200, KITAS_TEXT)],
            ("active", "Stay permit", 200),
        ),
    ],
    ids=str,
)
async def test_the_card_and_the_page_tell_the_same(
    db_tx, refused, matter, card, documents, told
) -> None:
    client = await _client(db_tx, visa=card)
    if matter:
        await _matter(db_tx, client, matter)
    await _papers(db_tx, client, documents)

    tile, page = await _tile_and_page(db_tx, client)

    status, name, days = told
    assert (tile["status"], tile["type"], tile["daysRemaining"]) == told
    assert tile["expiryDate"] == (None if days is None else _in(days).isoformat())
    if status == "none":
        assert page["current"] is None
    else:
        assert (page["current"]["type"], page["current"]["daysRemaining"]) == (name, days)
        assert page["current"]["status"] == ("expired" if status == "expired" else "active")
    if matter == "completed":
        assert [h["period"] for h in page["history"]] == ["Jan 2026 - Mar 2026"]
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "documents", "on_the_card", "on_the_page"),
    [
        (None, [], ("pending", MATTER, None), None),
        (40, [], ("pending", MATTER, None), ("active", "Stay permit", 40)),
        (None, [("kitas", 40, {})], ("warning", "kitas", 40), ("active", "kitas", 40)),
        (None, [("kitas", -1, {})], ("expired", "kitas", -1), ("expired", "kitas", -1)),
        (None, [("kitas", -30, {})], ("pending", MATTER, None), None),
        (None, [("kitas", 10, {}), ("epo", 20, {})], ("pending", MATTER, None), None),
    ],
    ids=str,
)
async def test_an_open_matter_is_named_on_the_card_and_not_on_the_page(
    db_tx, refused, card, documents, on_the_card, on_the_page
) -> None:
    client = await _client(db_tx, visa=card)
    await _matter(db_tx, client, "in_progress")
    await _papers(db_tx, client, documents)

    tile, page = await _tile_and_page(db_tx, client)

    assert (tile["status"], tile["type"], tile["daysRemaining"]) == on_the_card
    now = page["current"]
    assert (now and (now["status"], now["type"], now["daysRemaining"])) == on_the_page
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("documents", "number"),
    [
        ([("visa", 300, "A", True), ("itk", 40, "B", True)], "A"),  # the permit under the stamp
        ([("visa", 300, "A", True), ("visa", 40, "B", True)], "A"),
        ([("visa", 40, "B", True), ("visa", 40, "A", False)], "B"),  # filed twice, once hidden
        ([("visa", 300, "A", True), ("visa", 400, "RE-ENTRY", True), ("itk", 40, "B", True)], "A"),
        ([("visa", 60, "A", True), ("kitas", 200, "B", False)], "A"),  # no day: the visible one
        ([("visa", 60, "A", True), ("other", 200, "B", True)], "-"),  # never of another paper
        ([("visa", 300, "A", False), ("itk", 40, "B", True), ("visa", 60, "C", True)], "-"),
    ],
    ids=str,
)
async def test_the_number_is_the_one_of_the_paper_that_gives_the_stay(
    db_tx, refused, documents, number
) -> None:
    client = await _client(db_tx)
    text = {"other": "KITAS", "RE-ENTRY": "RE-ENTRY PERMIT"}
    await _papers(
        db_tx,
        client,
        [
            (
                kind,
                ends,
                {
                    "client_visible": shown,
                    "ocr_extracted_data": json.dumps(
                        {
                            "raw_response": {
                                "visa_number": n,
                                "visa_type": text.get(kind) or text.get(n),
                            }
                        }
                    ),
                },
            )
            for kind, ends, n, shown in documents
        ],
    )

    _, page = await _tile_and_page(db_tx, client)

    assert page["current"]["permitNumber"] == number
    assert refused == []


@pytest.mark.asyncio
async def test_a_failed_reading_of_the_documents_is_no_visa_status(db_tx, refused) -> None:
    client = await _client(db_tx, visa=40)
    await db_tx.execute("ALTER TABLE documents RENAME COLUMN issue_date TO issue_date_zz")
    service = PortalService(_Pool(db_tx))
    who = {"client_id": client, "email": "person.one@example.test"}

    # The page raises, and shows its "could not load"; the home goes on without the card.
    # Each reading in its own savepoint: a refused one closes the transaction of the test.
    with pytest.raises(asyncpg.UndefinedColumnError):
        async with db_tx.transaction():
            await service._current_permit(db_tx, client, None)
    with pytest.raises(asyncpg.UndefinedColumnError):
        async with db_tx.transaction():
            await service.get_visa_status(client, current_user=who)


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
