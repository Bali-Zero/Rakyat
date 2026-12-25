"""The portal home reads the client's own dates from a real PostgreSQL.

It asked for a column that `clients` does not have: every reading failed, and the home said "no
deadlines in the next 30 days" to all. The tables are copies of the real ones, so a wrong name of
a column fails here. Invented rows only.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from backend.app.routers import portal_dashboard as home
from backend.services.crm.client_attention import today_wita

TODAY = today_wita()
# a stamp filed under a generic type: only the reading of the document says what it is
STAMP = {"ocr_extracted_data": '{"raw_response": {"visa_type": "VISIT STAY PERMIT"}}'}


async def _client(db_tx, visa: int | None = None, passport: int | None = None) -> int:
    for table in ("clients", "documents"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    # production has the column, the schema of the tests does not (migration 451)
    await db_tx.execute("ALTER TABLE clients ADD COLUMN IF NOT EXISTS visa_expiry_date date")
    return await db_tx.fetchval(
        "INSERT INTO clients (full_name, visa_expiry_date, passport_expiry)"
        " VALUES ('Person One', $1, $2) RETURNING id",
        *(None if days is None else TODAY + timedelta(days=days) for days in (visa, passport)),
    )


async def _document(db_tx, client: int, kind: str, ends: int, **columns: Any) -> None:
    row = {
        "client_id": client,
        "document_type": kind,
        "expiry_date": TODAY + timedelta(days=ends),
        "client_visible": True,
        **columns,
    }
    await db_tx.execute(
        f"INSERT INTO documents ({', '.join(row)})"
        f" VALUES ({', '.join(f'${n}' for n in range(1, len(row) + 1))})",
        *row.values(),
    )


async def _told(db_tx, client: int) -> list[tuple[str, int]]:
    return [
        (d["label"], (date.fromisoformat(d["due_date"]) - TODAY).days)
        for d in await home._fetch_deadlines(db_tx, client)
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
    ("documents", "told"),
    [
        # a renewal on file: the card is behind, and its date is not told
        ([("kitas", 200, {})], []),
        ([("kitas", 20, {})], [("Visa expiry", 20)]),
        # but not one that is deleted, archived, rejected or of a family member
        ([("kitas", 200, {"status": "rejected"})], [("Visa expiry", 9)]),
        ([("kitas", 200, {"is_archived": True})], [("Visa expiry", 9)]),
        ([("kitas", 200, {"family_member_id": 1})], [("Visa expiry", 9)]),
        # the stamp of the stay sets the end of a visit, before the visa's own
        ([("visit visa", 300, {}), ("itk", 12, {})], [("End of stay", 12)]),
        ([("itk", 9, {})], [("End of stay", 9)]),
        ([("visa", 300, {}), ("document", 12, STAMP)], [("End of stay", 12)]),
        # a document the client may not see gives no date
        ([("kitas", 20, {"client_visible": False})], []),
    ],
    ids=str,
)
async def test_a_later_live_document_wins_over_the_card(db_tx, documents, told) -> None:
    client = await _client(db_tx, visa=9)
    for uploaded, (kind, ends, columns) in enumerate(documents):
        created = await db_tx.fetchval("SELECT now() + $1 * interval '1 hour'", uploaded)
        await _document(db_tx, client, kind, ends, created_at=created, **columns)
    assert await _told(db_tx, client) == told


@pytest.mark.asyncio
async def test_a_newer_passport_wins_over_the_card(db_tx) -> None:
    client = await _client(db_tx, passport=9)
    await _document(db_tx, client, "passport", 3000)
    assert await _told(db_tx, client) == []


@pytest.mark.asyncio
async def test_the_database_accepts_every_reading_of_the_home(db_tx, monkeypatch) -> None:
    refused: list[Any] = []
    monkeypatch.setattr(home.logger, "warning", lambda *why: refused.append(why))
    client = await _client(db_tx)
    await home._fetch_open_actions(db_tx, client)
    await home._fetch_deadlines(db_tx, client)
    await home._fetch_unread_count(db_tx, client)
    assert refused == []

    await db_tx.execute("ALTER TABLE clients DROP COLUMN visa_expiry_date")
    await home._fetch_deadlines(db_tx, client)
    assert refused[0] == ("client expiry fetch failed: %s", "UndefinedColumnError")
