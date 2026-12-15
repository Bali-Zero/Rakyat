"""NIB OCR never replaces the NIB a company already has.

`_auto_ocr_nib` runs its real statements on real tables (synthetic rows); the OCR call is faked. An
empty NIB is filled when the name printed on the page is the company's; a different NIB is kept and a
conflict is logged without either number. The company name is never written.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers.crm_enhanced import _auto_ocr_nib

ROUTER = "backend.app.routers.crm_enhanced"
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

OCR_NIB = "9120000000011"
OTHER_NIB = "9120000000099"
CLIENT, COMPANY, DOC = 900301, 1, 11

_TABLES = f"""
CREATE TABLE companies (
    id integer PRIMARY KEY, company_name text, nib varchar(50) UNIQUE,
    updated_at timestamptz DEFAULT '2020-01-01'
);
CREATE TABLE clients (id integer PRIMARY KEY, full_name text);
CREATE TABLE client_company_links (client_id integer, company_id integer);
CREATE TABLE documents (
    id integer PRIMARY KEY, client_id integer, family_member_id integer, ocr_status text, ocr_completed_at timestamptz,
    ocr_extracted_data jsonb, updated_at timestamptz DEFAULT now()
);
INSERT INTO clients VALUES ({CLIENT}, 'Synthetic Holder');
INSERT INTO companies (id, company_name) VALUES ({COMPANY}, 'PT Synthetic Name');
INSERT INTO client_company_links VALUES ({CLIENT}, {COMPANY});
INSERT INTO documents (id, client_id) VALUES ({DOC}, {CLIENT});
"""


@pytest_asyncio.fixture
async def pool() -> AsyncGenerator[asyncpg.Pool, None]:
    admin = await asyncpg.connect(_DB_URL)
    schema = "nib_ocr_guard_" + uuid4().hex
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    created = await asyncpg.create_pool(
        _DB_URL, min_size=1, max_size=2, server_settings={"search_path": schema}
    )
    try:
        async with created.acquire() as c:
            await c.execute(_TABLES)
        yield created
    finally:
        await created.close()
        await admin.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await admin.close()


async def _run(pool: asyncpg.Pool, stored: str | None, extracted: dict[str, Any]) -> dict[str, Any]:
    await pool.execute("UPDATE companies SET nib = $1 WHERE id = $2", stored, COMPANY)
    with (
        patch(f"{ROUTER}._download_drive_file", new=AsyncMock(return_value=(b"x", "image/jpeg"))),
        patch(f"{ROUTER}.read_document", new=AsyncMock(return_value=extracted)),
    ):
        return await _auto_ocr_nib(pool, CLIENT, "synthetic-file", DOC)


async def _company(pool: asyncpg.Pool) -> tuple[str | None, str | None]:
    row = await pool.fetchrow("SELECT nib, company_name FROM companies WHERE id = $1", COMPANY)
    return row["nib"], row["company_name"]


OCR = {"nib_number": OCR_NIB, "printed_name": "PT. SYNTHETIC NAME"}


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", [None, "", "   "])
async def test_an_empty_nib_is_filled(pool: asyncpg.Pool, stored: str | None) -> None:
    assert (await _run(pool, stored, dict(OCR)))["success"] is True
    assert await _company(pool) == (OCR_NIB, "PT Synthetic Name")


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", [OTHER_NIB, "pending"])
async def test_a_different_nib_is_kept_and_the_conflict_is_logged_without_the_numbers(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture, stored: str
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert (await _run(pool, stored, dict(OCR)))["success"] is True
    # Neither the NIB nor the name of what may be another company's document is written.
    assert await _company(pool) == (stored, "PT Synthetic Name")
    assert await pool.fetchval("SELECT updated_at::date::text FROM companies") == "2020-01-01"
    conflicts = [r for r in caplog.records if "NIB OCR conflict" in r.getMessage()]
    assert len(conflicts) == 1
    assert conflicts[0].levelno == logging.WARNING
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert OCR_NIB not in logged
    assert stored not in logged


@pytest.mark.asyncio
async def test_the_document_keeps_its_ocr_when_the_company_is_not_written(
    pool: asyncpg.Pool,
) -> None:
    await _run(pool, OTHER_NIB, dict(OCR))
    row = await pool.fetchrow(
        "SELECT ocr_status, ocr_extracted_data::text AS ocr FROM documents WHERE id = $1", DOC
    )
    assert row["ocr_status"] == "completed"
    assert json.loads(row["ocr"])["raw_response"]["nib_number"] == OCR_NIB


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", [OCR_NIB, "9120 0000 00011"])
async def test_the_same_nib_is_no_conflict_and_keeps_its_stored_text(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture, stored: str
) -> None:
    with caplog.at_level(logging.WARNING):
        await _run(pool, stored, dict(OCR))
    assert await _company(pool) == (stored, "PT Synthetic Name")
    assert not [r for r in caplog.records if "NIB OCR conflict" in r.getMessage()]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "name",
    [
        "PT SYNTHETIC NAME TWO",
        "CV SYNTHETIC NAME",
        "PT NAME SYNTHETIC",
        "SYNTHETIC NAME",
        "SYNTHETIC HOLDER",
        None,
    ],
)
async def test_a_page_that_names_another_one_stays_on_the_document(
    pool: asyncpg.Pool, name: str | None
) -> None:
    result = await _run(pool, None, {"nib_number": OCR_NIB, "printed_name": name})
    assert result == {"success": True, "extracted": {"nib_number": OCR_NIB}, "card_updated": False}
    assert await _company(pool) == (None, "PT Synthetic Name")
    raw = await pool.fetchval("SELECT ocr_extracted_data::text FROM documents WHERE id = $1", DOC)
    assert json.loads(raw)["raw_response"] == {"nib_number": OCR_NIB}


@pytest.mark.asyncio
async def test_a_nib_another_company_holds_keeps_the_reading_on_the_document(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture
) -> None:
    await pool.execute("INSERT INTO companies (id, company_name, nib) VALUES (9, 'X', $1)", OCR_NIB)
    with caplog.at_level(logging.DEBUG):
        result = await _run(pool, None, dict(OCR))
    assert result["success"] is True and result["card_updated"] is False
    assert await _company(pool) == (None, "PT Synthetic Name")
    assert await pool.fetchval("SELECT ocr_status FROM documents WHERE id = $1", DOC) == "completed"
    assert OCR_NIB not in " ".join(r.getMessage() for r in caplog.records)


SECOND_COMPANY = 2


async def _link_second_company(pool: asyncpg.Pool, nib: str | None = None) -> None:
    await pool.execute(
        "INSERT INTO companies (id, company_name, nib) VALUES ($1, 'PT Synthetic Second', $2)",
        SECOND_COMPANY,
        nib,
    )
    await pool.execute("INSERT INTO client_company_links VALUES ($1, $2)", CLIENT, SECOND_COMPANY)


@pytest.mark.asyncio
async def test_a_client_with_two_companies_gets_no_company_write_and_ids_only_in_the_log(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture
) -> None:
    # DAI-236: the NIB cannot be tied to one of two companies, so neither is written.
    await _link_second_company(pool)
    with caplog.at_level(logging.DEBUG):
        assert (await _run(pool, None, dict(OCR)))["success"] is True
    assert await _company(pool) == (None, "PT Synthetic Name")
    second = await pool.fetchrow(
        "SELECT nib, company_name FROM companies WHERE id = $1", SECOND_COMPANY
    )
    assert (second["nib"], second["company_name"]) == (None, "PT Synthetic Second")
    assert (
        await pool.fetchval("SELECT count(*) FROM companies WHERE updated_at > '2020-01-01'") == 0
    )
    skipped = [r for r in caplog.records if "NIB OCR not written to any company" in r.getMessage()]
    assert len(skipped) == 1
    assert skipped[0].levelno == logging.WARNING
    assert skipped[0].args == ("NIB", CLIENT, 2, DOC)
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert OCR_NIB not in logged
    assert "PT Synthetic Name" not in logged
    # the document still keeps its OCR
    assert await pool.fetchval("SELECT ocr_status FROM documents WHERE id = $1", DOC) == "completed"


@pytest.mark.asyncio
async def test_the_same_company_linked_twice_is_still_one_company(pool: asyncpg.Pool) -> None:
    await pool.execute("INSERT INTO client_company_links VALUES ($1, $2)", CLIENT, COMPANY)
    assert (await _run(pool, None, dict(OCR)))["success"] is True
    assert await _company(pool) == (OCR_NIB, "PT Synthetic Name")
