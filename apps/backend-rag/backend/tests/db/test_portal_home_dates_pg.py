"""The portal home reads the client's own dates from a real PostgreSQL.

It asked for a column that `clients` does not have: every reading failed, and the home said "no
deadlines in the next 30 days" to all. The tables are copies of the real ones, so a wrong name of
a column fails here. Invented rows only.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest

from backend.app.routers import portal_dashboard as home
from backend.services.crm import client_attention
from backend.services.crm.client_attention import build_client_attention, today_wita

# days from today, and "now": the clock is read when the row is written, not at collection
ISSUED = {"issue_date": -5}
ISSUED_BEFORE = {"issue_date": -50}
DELETED = {"deleted_at": "now"}
# a stamp filed under a generic type: only the reading of the document says what it is
STAMP = {"ocr_extracted_data": '{"raw_response": {"visa_type": "VISIT STAY PERMIT"}}'}
RE_ENTRY = {"ocr_extracted_data": '{"raw_response": {"visa_type": "RE-ENTRY PERMIT"}}'}
UNPLACED = {"ocr_extracted_data": '{"raw_response": {"visa_type": "MULTIPLE ENTRY"}}'}
HIDDEN = {"client_visible": False}


@pytest.fixture(autouse=True)
def one_day(monkeypatch) -> None:
    """One day in Bali for the rows and for the code, also when a test runs over midnight."""
    day = client_attention.today_wita()
    for module in (client_attention, sys.modules[__name__]):
        monkeypatch.setattr(module, "today_wita", lambda: day)


def _in(days: int | None) -> date | None:
    return None if days is None else today_wita() + timedelta(days=days)


async def _client(db_tx, visa: int | None = None, passport: int | None = None) -> int:
    for table in ("clients", "documents"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    # production has the column, the schema of the tests does not (migration 451)
    await db_tx.execute("ALTER TABLE clients ADD COLUMN IF NOT EXISTS visa_expiry_date date")
    return await db_tx.fetchval(
        "INSERT INTO clients (full_name, visa_expiry_date, passport_expiry)"
        " VALUES ('Person One', $1, $2) RETURNING id",
        _in(visa),
        _in(passport),
    )


async def _document(db_tx, client: int, kind: str, ends: int, **columns: Any) -> None:
    row = {
        "client_id": client,
        "document_type": kind,
        "expiry_date": _in(ends),
        "client_visible": True,
        **columns,
        "issue_date": _in(columns.get("issue_date")),
        "deleted_at": datetime.now(timezone.utc) if "deleted_at" in columns else None,
    }
    await db_tx.execute(
        f"INSERT INTO documents ({', '.join(row)})"
        f" VALUES ({', '.join(f'${n}' for n in range(1, len(row) + 1))})",
        *row.values(),
    )


async def _told(db_tx, client: int) -> list[tuple[str, int]]:
    # not through `_fetch_deadlines`: a refused reading must fail the test, not read as "none"
    told = await home._fetch_client_deadlines(db_tx, client)
    assert len({d["id"] for d in told}) == len(told)
    days = [(d["label"], (date.fromisoformat(d["due_date"]) - today_wita()).days) for d in told]
    return sorted(days, key=lambda d: d[1])


async def _kita(db_tx, client: int) -> list[int]:
    """Days to the end of the permit, by the client card of kita on the same documents."""
    rows = await db_tx.fetch("SELECT * FROM documents WHERE client_id = $1", client)
    documents = [
        {**d, "ocr_extracted_data": json.loads(d["ocr_extracted_data"] or "{}")} for d in rows
    ]
    card = build_client_attention(
        client={}, family_members=[], documents=documents, company_links=[], lkpm_reports=[]
    )
    return [
        i["days"] for i in card["attention"] if i["kind"] == "permit" and i["subject"] == "client"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visa", "passport", "told"),
    [
        (0, 30, [("Visa expiry", 0), ("Passport expiry", 30)]),
        (30, 0, [("Passport expiry", 0), ("Visa expiry", 30)]),
        (31, 31, []),
        (-1, -1, []),
        (None, None, []),
    ],
)
async def test_the_dates_of_the_card_within_30_days(db_tx, visa, passport, told) -> None:
    assert await _told(db_tx, await _client(db_tx, visa, passport)) == told


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("card", "documents", "told"),
    [
        # a document wins over the card, behind it or ahead of it
        (9, [("kitas", 200, {})], []),
        (9, [("kitas", 20, {})], [("End of stay", 20)]),
        (90, [("kitas", 5, {})], [("End of stay", 5)]),
        (90, [("kitap", 5, {})], [("End of stay", 5)]),
        (30, [("visit visa", 20, {})], [("Visa expiry", 20)]),
        (9, [("epo", 5, {})], []),
        # but not one that is deleted, archived, rejected or of a family member
        (9, [("kitas", 200, {"status": "rejected"})], [("Visa expiry", 9)]),
        (9, [("kitas", 200, {"is_archived": True})], [("Visa expiry", 9)]),
        (9, [("kitas", 200, DELETED)], [("Visa expiry", 9)]),
        (9, [("kitas", 200, {"family_member_id": 1})], [("Visa expiry", 9)]),
        # the stamp of the stay sets the end of a visit, before the visa's own
        (9, [("visit visa", 300, {}), ("itk", 12, {})], [("End of stay", 12)]),
        (30, [("visit visa", 20, ISSUED), ("itk", 12, ISSUED_BEFORE)], [("Visa expiry", 20)]),
        # a stamp alone says when the stay ends, and one that is past leaves no later date
        (None, [("itk", 5, {})], [("End of stay", 5)]),
        (30, [("itk", 5, {})], [("End of stay", 5)]),
        (30, [("itk", -1, {})], []),
        # a "visa" that nobody has read is a visa, unless a permit that was read says otherwise
        (None, [("visa", 5, {})], [("Visa expiry", 5)]),
        (9, [("visa", 300, {})], []),
        (9, [("visa", 300, {}), ("document", 12, STAMP)], [("End of stay", 12)]),
        (9, [("kitas", 5, {}), ("visa", 300, {})], [("End of stay", 5)]),
        (90, [("visa", 5, {})], [("Visa expiry", 5)]),
        (9, [("visa", 300, RE_ENTRY)], [("Visa expiry", 9)]),
        # and so is one read with words that kita cannot place
        (25, [("visa", 5, UNPLACED)], [("Visa expiry", 5)]),
        # a document the client may not see gives no date, unless another one says the same
        (9, [("kitas", 20, HIDDEN)], []),
        (9, [("kitas", 20, HIDDEN), ("kitas", 5, {})], []),
        (9, [("kitas", 20, HIDDEN), ("kitas", 20, {})], [("End of stay", 20)]),
        (9, [("kitas", 20, {}), ("kitas", 20, HIDDEN)], [("End of stay", 20)]),
        (9, [("kitas", 20, HIDDEN), ("kitas", 20, {"is_archived": True})], []),
        (9, [("itk", 20, HIDDEN)], []),
        (9, [("visa", 20, HIDDEN)], []),
        (9, [("kitas", 20, HIDDEN), ("passport", 20, {})], [("Passport expiry", 20)]),
    ],
    ids=str,
)
async def test_the_documents_say_the_date_before_the_card(db_tx, card, documents, told) -> None:
    client = await _client(db_tx, visa=card)
    for uploaded, (kind, ends, columns) in enumerate(documents):
        created = await db_tx.fetchval("SELECT now() + $1 * interval '1 hour'", uploaded)
        await _document(db_tx, client, kind, ends, created_at=created, **columns)
    assert await _told(db_tx, client) == told
    if kita := await _kita(db_tx, client):
        assert [days for _, days in told] in ([], kita)


@pytest.mark.asyncio
async def test_a_hidden_practice_and_another_client_give_no_date(db_tx) -> None:
    client = await _client(db_tx)
    await db_tx.execute("CREATE TEMP TABLE practices (LIKE public.practices INCLUDING DEFAULTS)")
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible) VALUES (1, $1, false)", client
    )
    await _document(db_tx, client, "kitas", 5, practice_id=1)
    await _document(db_tx, client + 1, "kitas", 6)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("category", "code", "completed", "told"),
    [
        ("kitas", "any", -2, []),  # renewed: the old date is no longer true
        ("other", "other_epo", -2, []),  # left
        ("other", "any", -2, [("End of stay", 5)]),  # a case that gives no stay
        ("kitas", "any", -300, [("End of stay", 5)]),  # the case that gave this very permit
    ],
)
async def test_a_completed_case_newer_than_the_permit_silences_it(
    db_tx, category, code, completed, told
) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, issue_date=-360)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    # production keeps the moment with its time zone, the schema of the tests without
    await db_tx.execute("ALTER TABLE practices ALTER completion_date TYPE timestamptz")
    await db_tx.execute(
        "INSERT INTO practice_types (id, code, name, category) VALUES (1, $1, 'Type', $2)",
        code,
        category,
    )
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, practice_type_id, status, completion_date)"
        " VALUES (1, $1, 1, 'completed', $2)",
        client,
        datetime.now(timezone.utc) + timedelta(days=completed),
    )
    assert await _told(db_tx, client) == told


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "issued", "ends"),
    [("kitas", -360, -1), ("kitas", -70, 20)],  # an ended permit, a last day to enter
)
async def test_the_home_tells_the_card_when_the_card_knows_more(db_tx, kind, issued, ends) -> None:
    client = await _client(db_tx, visa=25)
    await _document(db_tx, client, kind, ends, issue_date=issued)
    assert await _told(db_tx, client) == [("Visa expiry", 25)]


@pytest.mark.asyncio
async def test_a_paper_of_somebody_else_does_not_reveal_a_hidden_one(db_tx) -> None:
    client = await _client(db_tx)
    await _document(db_tx, client, "kitas", 5, **HIDDEN)
    other = {"ocr_extracted_data": '{"raw_response": {"full_name": "SOMEBODY ELSE"}}'}
    await _document(db_tx, client, "kitas", 5, **other)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_a_newer_passport_wins_over_the_card(db_tx) -> None:
    client = await _client(db_tx, passport=9)
    await _document(db_tx, client, "passport", 3000)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_the_database_accepts_every_reading_of_the_home(db_tx, monkeypatch) -> None:
    refused: list[Any] = []
    not_read: set[str] = set()
    monkeypatch.setattr(home.logger, "warning", lambda *why: refused.append(why))
    client = await _client(db_tx)
    await home._fetch_open_actions(db_tx, client, not_read)
    await home._fetch_deadlines(db_tx, client, not_read)
    await home._fetch_unread_count(db_tx, client, not_read)
    assert (refused, not_read) == ([], set())

    await db_tx.execute("ALTER TABLE clients DROP COLUMN visa_expiry_date")
    await home._fetch_deadlines(db_tx, client, not_read)
    assert refused[0] == ("client expiry fetch failed: %s", "UndefinedColumnError")
    assert not_read == {"upcoming_deadlines"}
