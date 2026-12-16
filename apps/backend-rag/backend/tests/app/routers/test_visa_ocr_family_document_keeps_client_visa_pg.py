"""Visa OCR of a family member's document never rewrites the main client's visa.

`_auto_ocr_visa` stores the OCR on the document and syncs the client's own visa
fields (`current_visa_type`, `visa_expiry_date`) when the passport number printed
on the permit is the client's. A document with `family_member_id` is a family member's permit: its OCR stays on
the document and the client row is left as it was. Runs the real statements on
real tables (invented rows, no client data); the OCR call itself is faked.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers.crm_enhanced import _auto_ocr_visa
from backend.tests.db.test_permit_evidence_pg import DDL, MIGRATION

_DB_URL = os.environ.get("TEST_DATABASE_URL")


def _is_safe_test_database(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    name = re.sub(r"_gw\d+$", "", parsed.path.lstrip("/"))
    return parsed.hostname in {"localhost", "127.0.0.1"} and (
        name == "test" or name.endswith("_test")
    )


pytestmark = pytest.mark.skipif(
    not _is_safe_test_database(_DB_URL), reason="needs a local test database"
)

_CLIENT = 900101
_OWN_DOC = 1
_FAMILY_DOC = 2

_TABLES = (
    DDL
    + f"""
INSERT INTO clients (id, passport_number, full_name, current_visa_type, visa_expiry_date, current_visa_sponsor)
VALUES ({_CLIENT}, 'x-123 4567', 'Synthetic Holder', 'E33G', '2027-01-15', 'PT Synthetic Own Sponsor');
INSERT INTO client_family_members VALUES (7,{_CLIENT},'X1234567',NULL,NULL);
INSERT INTO documents (id, client_id, family_member_id, document_type,file_id)
VALUES ({_OWN_DOC}, {_CLIENT}, NULL, 'visa','synthetic-file'), ({_FAMILY_DOC}, {_CLIENT}, 7, 'visa','synthetic-family');
"""
)

_FAMILY_PERMIT_OCR = {
    "visa_type": "ITK",
    "permit_kind": "itk",
    "visa_index": "D122B15",
    "visa_number": "SYN-0001",
    "expiry_date": "2027-12-31",
    "issue_date": "2026-11-01",
}


@pytest_asyncio.fixture
async def pool() -> AsyncGenerator[asyncpg.Pool, None]:
    admin = await asyncpg.connect(_DB_URL)
    schema = "visa_ocr_family_" + uuid4().hex
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    created = await asyncpg.create_pool(
        _DB_URL, min_size=1, max_size=2, server_settings={"search_path": schema}
    )
    try:
        async with created.acquire() as c:
            async with c.transaction():
                await c.execute(_TABLES)
                await c.execute(MIGRATION)
        yield created
    finally:
        await created.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _run_ocr(
    pool: asyncpg.Pool, doc_id: int | None, passport: str | None = "X1234567"
) -> dict[str, Any]:
    with (
        patch(
            "backend.services.documents.visa_ocr_jobs.extract",
            new=AsyncMock(return_value={**_FAMILY_PERMIT_OCR, "passport_number": passport}),
        ),
        patch("backend.services.documents.visa_ocr_jobs.invalidate_cache", new=AsyncMock()),
    ):
        fid = "synthetic-family" if doc_id == _FAMILY_DOC else "synthetic-file"
        return await _auto_ocr_visa(pool, _CLIENT, fid, doc_id)


async def _client_visa(pool: asyncpg.Pool) -> tuple[Any, ...]:
    row = await pool.fetchrow(
        "SELECT current_visa_type, visa_expiry_date, current_visa_sponsor FROM clients WHERE id = $1",
        _CLIENT,
    )
    return tuple(row)


@pytest.mark.asyncio
async def test_family_member_document_leaves_the_client_visa_unchanged(
    pool: asyncpg.Pool,
) -> None:
    before = await _client_visa(pool)

    result = await _run_ocr(pool, _FAMILY_DOC)

    assert result["success"] is True
    assert await _client_visa(pool) == before
    # The OCR is still kept on the family member's document.
    doc = await pool.fetchrow(
        "SELECT ocr_status, expiry_date, issue_date FROM documents WHERE id = $1", _FAMILY_DOC
    )
    assert doc["ocr_status"] == "completed"
    assert doc["expiry_date"] == date(2027, 12, 31)
    assert doc["issue_date"] == date(2026, 11, 1)


@pytest.mark.asyncio
async def test_the_client_own_document_still_syncs_the_client_visa(pool: asyncpg.Pool) -> None:
    result = await _run_ocr(pool, _OWN_DOC)

    assert result["success"] is True
    assert await _client_visa(pool) == (
        "D12",
        date(2027, 12, 31),
        "PT Synthetic Own Sponsor",  # this path never writes the sponsor
    )


@pytest.mark.asyncio
async def test_ocr_without_an_id_resolves_a_unique_document_of_this_client(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, None)

    assert result["success"] is True
    visa_type, expiry, _ = await _client_visa(pool)
    assert (visa_type, expiry) == ("D12", date(2027, 12, 31))


@pytest.mark.asyncio
@pytest.mark.parametrize("passport", ["X1234568", "X123456", None])
async def test_a_permit_with_another_or_no_passport_number_leaves_the_client_visa_alone(
    pool: asyncpg.Pool, passport: str | None
) -> None:
    before = await _client_visa(pool)

    result = await _run_ocr(pool, _OWN_DOC, passport)

    assert result["status"] == "review" and result["client_updated"] is False
    assert await _client_visa(pool) == before
    doc = await pool.fetchrow("SELECT expiry_date FROM documents WHERE id = $1", _OWN_DOC)
    assert doc["expiry_date"] is None  # wrong-holder dates must not reach Overview


@pytest.mark.asyncio
@pytest.mark.parametrize("on_card", [None, "", " - "])
async def test_a_client_without_a_passport_number_is_never_matched(
    pool: asyncpg.Pool, on_card: str | None
) -> None:
    await pool.execute("UPDATE clients SET passport_number = $1", on_card)
    before = await _client_visa(pool)
    for passport in ("X1234567", "", None):
        assert (await _run_ocr(pool, _OWN_DOC, passport))["client_updated"] is False
    assert await _client_visa(pool) == before


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("on_card", "label", "changed"),
    [
        # A blank summary date does not prove a renewal over a different index.
        (None, "E33G", False),
        (None, "Visa", True),
        (None, "D12", True),
        ("2027-12-30", "E33G", True),
        ("2027-12-31", "D12", True),
        ("2027-12-31", "VISIT STAY PERMIT", True),
        ("2027-12-31", "E33G", False),  # A tie cannot settle two different indexes.
        ("2028-01-01", "E33G", False),
    ],
)
async def test_an_older_permit_never_takes_the_place_of_a_later_expiry(
    pool: asyncpg.Pool, on_card: str | None, label: str, changed: bool
) -> None:
    on_card = on_card and date.fromisoformat(on_card)
    await pool.execute(
        "UPDATE clients SET visa_expiry_date = $1,current_visa_type=$2", on_card, label
    )
    result = await _run_ocr(pool, _OWN_DOC)

    assert result["success"] is True and result["client_updated"] is changed
    visa_type, expiry, _ = await _client_visa(pool)
    assert (visa_type, expiry) == (("D12", date(2027, 12, 31)) if changed else (label, on_card))
    doc = await pool.fetchrow("SELECT expiry_date FROM documents WHERE id = $1", _OWN_DOC)
    assert doc["expiry_date"] == date(2027, 12, 31)
