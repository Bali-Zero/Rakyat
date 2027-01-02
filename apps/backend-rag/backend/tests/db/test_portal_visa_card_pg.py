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
from backend.services.crm import client_attention, stay_dates
from backend.services.portal import _client_dates
from backend.services.portal._mixins import dashboard
from backend.services.portal.portal_service import PortalService
from backend.tests.db import test_portal_home_dates_pg as papers
from backend.tests.db.test_portal_home_dates_pg import (
    DECLARED_RE_ENTRY,
    E_VISA,
    EXIT_BY_NAME,
    HIDDEN,
    OTHER_PERSON,
    RE_ENTRY,
    READ_E_VISA,
    STAMP,
    UNPLACED,
    _client,
    _document,
    _in,
)

MATTER = "ZZ1 - Zz visa"
RELATIVE = {"family_member_id": 1}
EXIT = {"ocr_extracted_data": '{"raw_response": {"visa_type": "EXIT PERMIT ONLY"}}'}
KITAS_TEXT = {"ocr_extracted_data": '{"raw_response": {"visa_type": "KITAS"}}'}
REJECTED = {"status": "rejected"}


@pytest.fixture(autouse=True)
def one_day(monkeypatch) -> None:
    """One day in Bali for the rows and for the code, whatever the hour of the run."""
    day = client_attention.today_wita()
    for module in (client_attention, stay_dates, _client_dates, dashboard, papers):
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
    # production keeps the moment with its time zone, the schema of the tests without
    await db_tx.execute("ALTER TABLE practices ALTER completion_date TYPE timestamptz")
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
        datetime(2026, 3, 9, 4, tzinfo=timezone.utc),
    )


async def _papers(db_tx, client: int, documents: list[tuple[str, int | None, dict]]) -> None:
    """The first is filed first; all are filed today unless the row says when."""
    now = await db_tx.fetchval("SELECT now()")
    for uploaded, (kind, ends, columns) in enumerate(documents):
        when = {"created_at": now + timedelta(minutes=uploaded)}
        await _document(db_tx, client, kind, ends, **{**when, **columns})


def _on_the_page(days: int | None) -> str:
    return "-" if days is None else _in(days).strftime("%d %b %Y")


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
        # no document: the client card gives the date and no name, without a date the matter is named
        ("completed", None, [], ("active", MATTER, None)),
        ("completed", 40, [], ("warning", "Stay permit", 40)),
        ("completed", 0, [], ("expired", "Stay permit", 0)),
        ("completed", -1, [], ("active", MATTER, None)),
        (None, 40, [], ("warning", "Stay permit", 40)),
        (None, -1, [], ("none", None, None)),
        # a document says the date and gives the name
        ("completed", 90, [("kitas", 2, {})], ("warning", "kitas", 2)),
        # a visit visa without its stamp gives no day, and neither does the card beside it
        ("completed", 90, [("visa", 2, {})], ("active", MATTER, None)),
        ("completed", None, [("visit visa", 300, {})], ("active", MATTER, None)),
        (None, 90, [("visit visa", 300, {})], ("none", None, None)),
        (None, None, [("visit visa", -3, {})], ("none", None, None)),
        # nobody can enter with it any more: not told as active, whatever the matter that is completed
        ("completed", None, [("visit visa", -1, {})], ("none", None, None)),
        ("completed", None, [("visit visa", 0, {})], ("active", MATTER, None)),
        *(  # the e-visa of the next KITAS still proves that somebody can come in, until its last day
            (
                "completed",
                None,
                [
                    ("visit visa", -1, {"issue_date": -91}),
                    ("kitas", ends, {"issue_date": ends - 90}),
                ],
                told,
            )
            for ends, told in ((0, ("active", MATTER, None)), (-1, ("none", None, None)))
        ),
        (  # an e-visa that the person used for a KITAS lets nobody in again
            "completed",
            None,
            [
                ("kitas", 70, {"issue_date": -20}),
                ("kitas", -5, {"issue_date": -10}),
                ("visit visa", -1, {"issue_date": -4}),
            ],
            ("none", None, None),
        ),
        (  # or for a visit whose visa nobody could place, with its stamp
            "completed",
            None,
            [
                ("kitas", 70, {"issue_date": -20}),
                ("visa", -5, {"issue_date": -10, **UNPLACED}),
                ("itk", -5, {"issue_date": -10}),
                ("visit visa", -1, {"issue_date": -4}),
            ],
            ("none", None, None),
        ),
        ("completed", None, [("visit visa", -1, {}), ("passport", 900, {})], ("none", None, None)),
        # a KITAS is given to who came in with its e-visa: the matter still speaks, as before
        ("completed", None, [("kitas", -1, {"issue_date": -91})], ("active", MATTER, None)),
        (
            "completed",
            None,
            [("kitas", -10, {"issue_date": -360}), ("visit visa", -5, {"issue_date": -95})],
            ("none", None, None),
        ),
        (  # the stamp of the visit before it goes on until its day
            None,
            30,
            [("visit visa", 20, {"issue_date": -5}), ("itk", 12, {"issue_date": -50})],
            ("warning", "Stay permit", 12),
        ),
        (None, None, [("visit visa", 300, {}), ("itk", 40, {})], ("warning", "Stay permit", 40)),
        ("completed", 40, [("kitas", 200, {})], ("active", "kitas", 200)),
        ("completed", 9, [("visa", 40, UNPLACED)], ("active", MATTER, None)),
        ("completed", 9, [("kitas", 40, {}), ("visa", 300, RE_ENTRY)], ("warning", "kitas", 40)),
        # the stamp of the stay sets the day, not the longer validity of the visa; it never takes
        # the name of that visa, only its own when it was filed as a visa
        (None, 300, [("visa", 300, {}), ("itk", 40, {})], ("warning", "Stay permit", 40)),
        (None, None, [("itk", 40, {})], ("warning", "Stay permit", 40)),
        ("completed", None, [("itk", 40, {})], ("warning", "Stay permit", 40)),
        (None, None, [("visa", 40, STAMP)], ("warning", "visa", 40)),
        # an e-visa to enter with gives no end and hides none, however far that end is
        ("completed", None, [("visa", 30, E_VISA)], ("active", MATTER, None)),
        (None, 30, [("visa", 30, E_VISA)], ("none", None, None)),
        (
            None,
            None,
            [("kitas", 20, {"issue_date": -345}), ("visa", 30, E_VISA)],
            ("warning", "kitas", 20),
        ),
        (
            None,
            None,
            [
                ("visit visa", -33, {"issue_date": -123}),
                ("itk", 16, {"issue_date": -74}),
                ("visa", 30, E_VISA),
            ],
            ("warning", "Stay permit", 16),
        ),
        # a re-entry permit with the index of a KITAS, an exit that only the file name tells
        (
            None,
            None,
            [("kitas", 300, {"issue_date": -60}), ("visa", 100, DECLARED_RE_ENTRY)],
            ("active", "kitas", 300),
        ),
        (
            "completed",
            None,
            [("kitas", 300, {"issue_date": -60}), ("visa", 10, EXIT_BY_NAME)],
            ("none", None, None),
        ),
        (None, None, [("visa", None, EXIT_BY_NAME)], ("none", None, None)),
        # after an exit, somebody with an e-visa to come back with has a matter that goes on
        (
            "completed",
            None,
            [("epo", -33, {"issue_date": -40}), ("visa", 30, E_VISA)],
            ("active", MATTER, None),
        ),
        (
            "completed",
            None,
            [("visa", 30, E_VISA), ("epo", 31, {"issue_date": -1})],
            ("active", MATTER, None),
        ),
        # the same e-visa as the reader of documents files it: no expiry, the day in its own field
        (
            "completed",
            None,
            [("epo", -33, {"issue_date": -40}), ("visa", None, READ_E_VISA)],
            ("active", MATTER, None),
        ),
        # a KITAS that is over, and the e-visa for the next one
        (
            "completed",
            None,
            [("kitas", -40, {"issue_date": -400}), ("visa", 30, E_VISA)],
            ("active", MATTER, None),
        ),
        # nobody can enter with this one any more
        (
            "completed",
            None,
            [("kitas", -10, {"issue_date": -400}), ("visa", -5, {**E_VISA, "issue_date": -95})],
            ("expired", "kitas", -10),
        ),
        # but not after the last day to enter, nor when a permit followed that e-visa
        (
            "completed",
            None,
            [("visa", -29, {**E_VISA, "issue_date": -119}), ("epo", 6, {"issue_date": -1})],
            ("none", None, None),
        ),
        (
            "completed",
            None,
            [
                ("visa", 30, E_VISA),
                ("kitas", 330, {"issue_date": -35}),
                ("epo", 9, {"issue_date": -1}),
            ],
            ("none", None, None),
        ),
        (None, None, [("visa", None, DECLARED_RE_ENTRY)], ("none", None, None)),
        (None, None, [("visa", None, READ_E_VISA)], ("none", None, None)),
        # a paper of a relative, or one the client may not see, says nothing
        ("completed", None, [("kitas", 40, RELATIVE)], ("active", MATTER, None)),
        ("completed", None, [("kitas", 40, HIDDEN)], ("active", MATTER, None)),
        (None, None, [("kitas", 40, RELATIVE)], ("none", None, None)),
        # a permit that is over is told for 30 days, a stamp that is over is not
        ("completed", None, [("kitas", -29, {})], ("expired", "kitas", -29)),
        ("completed", None, [("kitas", -30, {})], ("none", None, None)),
        ("completed", None, [("itk", 0, {})], ("expired", "Stay permit", 0)),
        ("completed", None, [("itk", -1, {})], ("none", None, None)),
        (None, 300, [("visa", 300, {}), ("itk", -1, {})], ("none", None, None)),
        ("completed", None, [("visa", -1, STAMP)], ("expired", "visa", -1)),
        ("completed", 9, [("visa", 300, {}), ("visa", -30, STAMP)], ("none", None, None)),
        (None, None, [("passport", 40, {})], ("none", None, None)),
        # a document without a date gives a name only when there is no date and no matter
        ("completed", 40, [("visa", None, {})], ("warning", "Stay permit", 40)),
        ("completed", None, [("visa", None, {})], ("active", MATTER, None)),
        (None, 40, [("visa", None, {})], ("warning", "Stay permit", 40)),
        (None, -40, [("visa", None, {})], ("active", "visa", None)),
        (None, None, [], ("none", None, None)),
        # rejected, of a relative, a re-entry permit by its type, an exit permit: it names nothing
        (None, None, [("visa", None, REJECTED)], ("none", None, None)),
        (None, None, [("visa", None, RELATIVE)], ("none", None, None)),
        (None, None, [("re-entry visa", None, {})], ("none", None, None)),
        (None, None, [("visa", None, EXIT)], ("none", None, None)),
        # what is over is never current again through a document without a date
        ("completed", None, [("kitas", -30, {}), ("visa", None, {})], ("none", None, None)),
        (None, None, [("kitas", -31, {}), ("visa", None, REJECTED)], ("none", None, None)),
        (None, None, [("kitas", -1, {}), ("visa", None, {})], ("expired", "kitas", -1)),
        (None, None, [("kitas", -1, HIDDEN), ("visa", None, {})], ("none", None, None)),
        (None, None, [("itk", -1, {}), ("visa", None, {})], ("none", None, None)),
        (None, None, [("epo", 20, {}), ("visa", None, {})], ("none", None, None)),
        # the same paper filed twice, the later one hidden: the client can see what it says
        (None, None, [("kitas", 40, {}), ("kitas", 40, HIDDEN)], ("warning", "kitas", 40)),
        (None, None, [("visa", 40, {}), ("visa", 40, HIDDEN)], ("none", None, None)),
        # the latest paper is hidden: no day is told, and an ended paper is not told as active
        (None, None, [("kitas", 20, HIDDEN), ("kitas", -1, {})], ("none", None, None)),
        ("completed", None, [("kitas", -1, HIDDEN), ("kitas", -20, {})], ("none", None, None)),
        (None, None, [("visa", 60, {}), ("itk", 90, HIDDEN)], ("none", None, None)),
        (None, None, [("kitas", 40, HIDDEN), ("visa", None, {})], ("active", "visa", None)),
        # the paper of another person gives no day, no number and no sponsor
        (None, None, [("kitas", 40, OTHER_PERSON)], ("none", None, None)),
        ("completed", 40, [("kitas", 40, OTHER_PERSON)], ("active", MATTER, None)),
        (None, None, [("kitas", 40, OTHER_PERSON), ("kitas", 20, {})], ("warning", "kitas", 20)),
        # and the e-visa of another person is no way back in after an exit
        (
            "completed",
            None,
            [("epo", -33, {}), ("kitas", 57, {**OTHER_PERSON, "issue_date": -33})],
            ("none", None, None),
        ),
        # a re-entry permit says nothing of the stay; an exit permit closes it
        (None, 40, [("visa", 5, RE_ENTRY)], ("warning", "Stay permit", 40)),
        (None, 40, [("re-entry visa", 5, {})], ("warning", "Stay permit", 40)),
        (None, None, [("visa", 40, HIDDEN), ("visa", 40, RE_ENTRY)], ("none", None, None)),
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
    if name in (MATTER, "Stay permit"):  # nothing on paper: no number and no sponsor is made up
        assert (page["current"]["permitNumber"], page["current"]["sponsor"]) == ("-", "-")
    if status == "none":
        assert page["current"] is None
    else:
        assert (page["current"]["type"], page["current"]["daysRemaining"]) == (name, days)
        assert page["current"]["status"] == ("expired" if status == "expired" else "active")
        assert page["current"]["expiryDate"] == _on_the_page(days)
    if matter == "completed":
        assert [h["period"] for h in page["history"]] == ["Jan 2026 - Mar 2026"]
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("code", "completed", "card", "paper", "told"),
    [
        ("ZZ1", -300, None, ("kitas", 5, {}), ("warning", "kitas", 5)),
        # the case, or the exit before it, was closed weeks after this permit was given
        ("ext_x", -2, None, ("kitas", 20, {"issue_date": -40}), ("warning", "kitas", 20)),
        ("other_epo", -2, None, ("kitas", 20, {"issue_date": -40}), ("warning", "kitas", 20)),
        ("ext_x", -2, None, ("kitas", 5, {}), ("active", "ext_x - Zz visa", None)),  # renewed
        # a visa to come back with: the person is still here on the old stay
        ("visa_x", -2, None, ("kitas", 5, {}), ("warning", "kitas", 5)),
        ("other_epo", -2, None, ("kitas", 5, {}), ("none", None, None)),  # left
        ("ZZ1", -300, 5, ("kitas", 5, OTHER_PERSON), ("active", MATTER, None)),
        ("other_epo", -2, None, ("kitas", 5, OTHER_PERSON), ("none", None, None)),
        # a card that is over too does not make an ended permit active
        ("ZZ1", -300, -5, ("kitas", -10, {}), ("expired", "kitas", -10)),
        ("ZZ1", -300, -50, ("kitas", -60, {}), ("none", None, None)),
        # one that is still to come does: the new permit is not on file
        ("ZZ1", -300, 300, ("kitas", -10, {}), ("active", "Stay permit", 300)),
    ],
    ids=str,
)
async def test_a_completed_case_another_name_and_an_old_card(
    db_tx, refused, code, completed, card, paper, told
) -> None:
    client = await _client(db_tx, visa=card)
    await _matter(db_tx, client, "completed")
    noon_in_bali = datetime(*_in(completed).timetuple()[:3], 4, tzinfo=timezone.utc)
    await db_tx.execute(
        "UPDATE practices SET completion_date = $1, start_date = $2",
        noon_in_bali,
        noon_in_bali.replace(tzinfo=None) - timedelta(days=45),
    )
    await db_tx.execute("UPDATE practice_types SET code = $1", code)
    kind, ends, columns = paper
    await _papers(db_tx, client, [(kind, ends, {"issue_date": -360, **columns})])

    tile, page = await _tile_and_page(db_tx, client)

    assert (tile["status"], tile["type"], tile["daysRemaining"]) == told
    assert (page["current"] or {}).get("daysRemaining") == told[2]
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("category", "completed", "seen", "told"),
    [
        # a newer case renewed the stay: it is named, not the visa matter of before
        ("kitas", -2, True, "ext_x - Zz extension"),
        ("kitas", -2, None, "ext_x - Zz extension"),
        ("kitas", -2, False, None),  # the client may not see it, and the older one is not told
        # a visa matter completed that day or later is not of the stay before
        ("visa", -40, True, MATTER),
        ("visa", -30, True, MATTER),
        ("visa", -41, True, "ext_x - Zz extension"),
    ],
    ids=str,
)
async def test_after_a_renewal_an_older_matter_is_not_the_active_one(
    db_tx, refused, category, completed, seen, told
) -> None:
    client = await _client(db_tx)
    matter = await _matter(db_tx, client, "completed")
    await db_tx.execute(
        "INSERT INTO practice_types (code, name, category) VALUES ('ext_x', 'Zz extension', $1)",
        "kitas" if category == "kitas" else "visa_extension",
    )
    # the renewal: completed 40 days ago, on an old case that has the code of its type only
    await db_tx.execute(
        "INSERT INTO practices (client_id, practice_type_code, status, client_visible,"
        " start_date, completion_date, created_at)"
        " VALUES ($1, 'ext_x', 'completed', $2, $3, $4, now() - interval '1 day')",
        client,
        seen,
        _in(-60),
        datetime(*_in(-40).timetuple()[:3], 4, tzinfo=timezone.utc),
    )
    if category == "visa":  # the visa matter is the one completed near the renewal
        await db_tx.execute(
            "UPDATE practices SET completion_date = $1, start_date = $2 WHERE id = $3",
            datetime(*_in(completed).timetuple()[:3], 4, tzinfo=timezone.utc),
            _in(-60),
            matter,
        )
    await _papers(db_tx, client, [("kitas", 5, {"issue_date": -360})])

    tile, page = await _tile_and_page(db_tx, client)

    assert tile["type"] == told
    assert tile["status"] == ("none" if told is None else "active")
    assert (page["current"] or {}).get("type") == told
    assert refused == []

    # one that is still open is current whatever was renewed
    await db_tx.execute("UPDATE practices SET status = 'in_progress' WHERE id = $1", matter)
    tile, _ = await _tile_and_page(db_tx, client)
    assert (tile["type"], tile["status"]) == (MATTER, "pending")


@pytest.mark.asyncio
@pytest.mark.parametrize("hidden", [{"client_visible": False}, {"is_archived": True}], ids=str)
async def test_the_card_does_not_tell_the_day_of_a_paper_that_the_client_may_not_see(
    db_tx, refused, hidden
) -> None:
    client = await _client(db_tx, visa=50)
    hidden = {"issue_date": -20, **hidden}
    await _papers(db_tx, client, [("kitas", -10, {"issue_date": -360}), ("visa", 50, hidden)])
    tile, _ = await _tile_and_page(db_tx, client)
    assert (tile["status"], tile["daysRemaining"]) == ("expired", -10)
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
        (None, [("kitas", -30, {}), ("visa", None, {})], ("pending", MATTER, None), None),
        (None, [("visa", None, {})], ("pending", MATTER, None), ("active", "visa", None)),
        (None, [("visit visa", -1, {})], ("pending", MATTER, None), None),
        (None, [("itk", 40, {})], ("warning", "Stay permit", 40), ("active", "Stay permit", 40)),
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
    assert tile["expiryDate"] == (on_the_card[2] and _in(on_the_card[2]).isoformat())
    now = page["current"]
    assert (now and (now["status"], now["type"], now["daysRemaining"])) == on_the_page
    assert (now and now["expiryDate"]) == (on_the_page and _on_the_page(on_the_page[2]))
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "documents", "told"),
    [
        (None, [("visa", 300, "A", STAMP), ("visa", 40, "B", STAMP)], "A"),
        (None, [("visa", 40, "B", STAMP), ("visa", 40, "A", {**STAMP, **HIDDEN})], "B"),  # twice
        (None, [("visa", 40, "A", STAMP), ("visa", 40, "B", {**STAMP, "issue_date": -90})], "A"),
        (None, [("visa", 300, "A", STAMP), ("re-entry visa", 400, "B", {})], "A"),
        (None, [("visa", 60, "A", {}), ("visa", 40, "B", STAMP)], "B"),
        (None, [("visa", None, "A", {})], "A"),
        (None, [("visa", None, "A", {}), ("visa", None, "B", REJECTED)], "A"),
        # never of another paper than the one that says the day
        (None, [("visa", 300, "A", {}), ("itk", 40, "B", {})], None),
        (40, [("visa", None, "A", {})], None),
        (40, [("re-entry visa", 5, "A", {})], None),
    ],
    ids=str,
)
async def test_number_sponsor_and_issue_date_are_of_the_paper_that_says_the_day(
    db_tx, refused, card, documents, told
) -> None:
    client = await _client(db_tx, visa=card)
    issued = {"A": -60, "B": -30}
    rows = []
    for kind, ends, n, columns in documents:
        read = json.loads(columns.get("ocr_extracted_data", '{"raw_response": {}}'))
        read["raw_response"] |= {"visa_number": f"N-{n}", "sponsor": f"PT Zz {n}"}
        rows.append(
            (
                kind,
                ends,
                {"issue_date": issued[n], **columns, "ocr_extracted_data": json.dumps(read)},
            )
        )
    await _papers(db_tx, client, rows)

    now = (await _tile_and_page(db_tx, client))[1]["current"]

    assert (now["permitNumber"], now["sponsor"], now["issueDate"]) == (
        (f"N-{told}", f"PT Zz {told}", _on_the_page(issued[told])) if told else ("-", "-", "-")
    )
    assert refused == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "left_out",
    [{"client_visible": False}, {"status": "cancelled"}, {"status": "rejected"}],
    ids=str,
)
async def test_the_matter_that_is_named_is_the_latest_one_the_client_can_see(
    db_tx, refused, left_out
) -> None:
    client = await _client(db_tx)
    await _matter(db_tx, client, "completed")
    for n, columns in ((2, {}), (3, left_out)):
        kind = await db_tx.fetchval(
            "INSERT INTO practice_types (code, name, category) VALUES ($1, 'Zz visa', 'visa')"
            " RETURNING id",
            f"ZZ{n}",
        )
        row = {"client_id": client, "practice_type_id": kind, "status": "completed", **columns}
        await db_tx.execute(
            f"INSERT INTO practices ({', '.join(row)}, created_at)"
            f" VALUES ({', '.join(f'${i}' for i in range(1, len(row) + 1))},"
            f" now() + interval '{n} hours')",
            *row.values(),
        )

    tile, page = await _tile_and_page(db_tx, client)

    assert tile["type"] == page["current"]["type"] == "ZZ2 - Zz visa"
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

    deadlines = await home._fetch_deadlines(db_tx, client, set())
    # a completed visa matter is a stay of ours whose end nothing gives: listed with no day
    assert [d["due_date"] for d in deadlines] == ([None] if category == "visa" else [])
    await service.get_tax_overview(client, current_user=who)
    listed = await portal_matters.list_matters(client=who, pool=pool)
    assert [m["next_deadline"] for m in listed["matters"]] == [None]
    timeline = await portal_process_timeline._build_timeline(pool, matter, client)
    assert timeline["expiry_date"] is None
    assert refused == []
