"""The page of an old permit reaches the portal and the lists of Kita from a real PostgreSQL."""

from __future__ import annotations

import json
from typing import Any

import pytest

from backend.services.crm.stay_dates import fetch_stay_dates
from backend.services.portal._client_dates import fetch_stay
from backend.tests.db.test_portal_home_dates_pg import (
    _client,
    _document,
    _in,
    _told,
    one_day,  # noqa: F401 - the fixture that holds the day still
)


def _page(days: int = 20, **said: Any) -> dict[str, Any]:
    page = {
        "file_id": "file-of-the-permit",
        "reader": 4,
        "permit_kind": "itas",
        "holder_name": "PERSON ONE",
        "visa_number": "N1",
        "visa_index": "E33F2C22",
        "issue_date": _in(-300).isoformat(),
        "expiry_date": _in(days).isoformat(),
        **said,
    }
    return {"ocr_extracted_data": json.dumps({"archive_reading": page})}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("columns", "end"),
    [
        ({"file_id": "file-of-the-permit"}, 20),
        ({"file_url": "https://drive.google.com/file/d/file-of-the-permit/view"}, 20),
        # The document has another file now.
        (
            {"file_id": "file-of-today", "file_url": "https://x.test/d/file-of-the-permit/view"},
            None,
        ),
        ({}, None),
        ({"file_id": "file-of-the-permit", "client_visible": False}, None),
    ],
)
async def test_the_portal_tells_the_day_of_the_page(db_tx, columns, end) -> None:
    client = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    await _document(db_tx, client, "misc_document", None, **_page(), **columns)
    assert await _told(db_tx, client) == ([("End of stay", end)] if end else [])
    stay = await fetch_stay(db_tx, client, _in(0))
    assert stay.end == _in(end)
    if end:
        assert stay.paper["ocr_visa_number"] == "N1"
    known = (await fetch_stay_dates(db_tx, [client]))[client]
    hidden = columns.get("client_visible") is False
    assert known.end == (_in(20) if hidden else _in(end))


@pytest.mark.asyncio
@pytest.mark.parametrize(("reader", "end"), [(None, None), (3, None), (4, 20), (5, 20)])
async def test_the_page_of_an_older_reader_says_nothing(db_tx, reader, end) -> None:
    client = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    file = {"file_id": "file-of-the-permit"}
    await _document(db_tx, client, "kitas", None, **_page(reader=reader), **file)
    assert (await fetch_stay_dates(db_tx, [client]))[client].end == _in(end)
    assert (await fetch_stay(db_tx, client, _in(0))).end == _in(end)


@pytest.mark.asyncio
async def test_a_re_entry_permit_gives_no_end(db_tx) -> None:
    """It prints the end of the stay, but the stay has its own permit."""
    client = await _client(db_tx)
    await _document(
        db_tx, client, "kitas", None, **_page(permit_kind="imk"), file_id="file-of-the-permit"
    )
    assert (await fetch_stay_dates(db_tx, [client]))[client].end is None
    await _document(db_tx, client, "kitas", None, **_page(days=15), file_id="file-of-the-permit")
    assert (await fetch_stay_dates(db_tx, [client]))[client].end == _in(15)


@pytest.mark.asyncio
async def test_a_page_of_somebody_else_or_in_doubt_tells_nothing(db_tx) -> None:
    client = await _client(db_tx)
    for table in ("practices", "practice_types"):
        await db_tx.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING DEFAULTS)")
    file = {"file_id": "file-of-the-permit"}
    await _document(db_tx, client, "kitas", None, **_page(holder_name="PERSON TWO"), **file)
    assert (await fetch_stay_dates(db_tx))[client].state == "unknown"
    await _document(db_tx, client, "kitas", None, **_page(holder_name="SOMEBODY ELSE"), **file)
    assert (await fetch_stay_dates(db_tx))[client].state == "misfiled"
    assert await _told(db_tx, client) == []
