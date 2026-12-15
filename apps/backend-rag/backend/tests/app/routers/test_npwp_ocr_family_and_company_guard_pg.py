"""NPWP OCR writes only where the NPWP belongs (DAI-208).

`_auto_ocr_npwp` stores the OCR on the document, then writes the NPWP to the
client's linked company (`companies.npwp_company`) or to the client's
`custom_fields`, whichever the name printed on the card is. These rules hold on real tables:

- a card that names neither the client nor the company stays on the document;

- a family member's document (`family_member_id` set) keeps its OCR on the
  document only: neither the company nor the client changes;
- a company NPWP is filled when empty and never replaced;
- an NPWP another company already holds (the column is unique) is skipped
  without an error.

Runs the real statements on real tables (invented rows, no client data); the
OCR call itself is faked.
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

from backend.app.routers.crm_enhanced import _auto_ocr_npwp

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

OCR_NPWP = "00.000.000.0-000.000"
OTHER_NPWP = "00.000.000.0-000.001"

_WITH_COMPANY = 900201  # linked to company 1 (empty NPWP)
_WITH_FILLED_COMPANY = 900202  # linked to company 2 (NPWP already set)
_NO_COMPANY = 900203  # no company

_DOCS = {
    # (client, family_member_id)
    11: (_WITH_COMPANY, None),
    12: (_WITH_COMPANY, 7),
    21: (_WITH_FILLED_COMPANY, None),
    31: (_NO_COMPANY, None),
    32: (_NO_COMPANY, 8),
}

# The columns the real tables have, as far as `_auto_ocr_npwp` reads or writes them.
_TABLES = f"""
CREATE TABLE clients (
    id integer PRIMARY KEY, full_name text, npwp text, custom_fields jsonb,
    updated_at timestamptz DEFAULT now()
);
CREATE TABLE companies (
    id integer PRIMARY KEY, company_name text, npwp_company varchar(100) UNIQUE,
    updated_at timestamptz DEFAULT now()
);
CREATE TABLE client_company_links (client_id integer, company_id integer);
CREATE TABLE documents (
    id integer PRIMARY KEY, client_id integer, family_member_id integer,
    document_type text, ocr_status text, ocr_completed_at timestamptz,
    ocr_extracted_data jsonb, updated_at timestamptz DEFAULT now()
);
INSERT INTO clients (id, full_name, custom_fields) VALUES
    ({_WITH_COMPANY}, 'Synthetic Holder', NULL),
    ({_WITH_FILLED_COMPANY}, 'Synthetic Holder', NULL),
    ({_NO_COMPANY}, 'Synthetic Holder', '{{"note": "synthetic", "kpp": "KPP Synthetic"}}');
INSERT INTO companies (id, company_name, npwp_company) VALUES
    (1, 'PT Synthetic Empty', NULL),
    (2, 'PT Synthetic Filled', '{OTHER_NPWP}');
INSERT INTO client_company_links (client_id, company_id) VALUES
    ({_WITH_COMPANY}, 1), ({_WITH_FILLED_COMPANY}, 2);
INSERT INTO documents (id, client_id, family_member_id, document_type) VALUES
    {", ".join(f"({d}, {c}, {'NULL' if f is None else f}, 'npwp')" for d, (c, f) in _DOCS.items())};
"""


@pytest_asyncio.fixture
async def pool() -> AsyncGenerator[asyncpg.Pool, None]:
    admin = await asyncpg.connect(_DB_URL)
    schema = "npwp_ocr_guard_" + uuid4().hex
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


async def _run_ocr(
    pool: asyncpg.Pool,
    client_id: int,
    doc_id: int | None,
    npwp: str = OCR_NPWP,
    name: str | None = "",
) -> dict[str, Any]:
    if name == "":  # the card of the company the client has, else the client's own
        name = {
            _WITH_COMPANY: "PT. SYNTHETIC EMPTY",
            _WITH_FILLED_COMPANY: "SYNTHETIC FILLED",  # the current card leaves "PT" out
            _NO_COMPANY: "HOLDER SYNTHETIC",
        }[client_id]
    with (
        patch(
            "backend.app.routers.crm_enhanced._download_drive_file",
            new=AsyncMock(return_value=(b"x", "image/jpeg")),
        ),
        patch(
            "backend.app.routers.crm_enhanced.read_document",
            new=AsyncMock(return_value={"npwp_number": npwp, "printed_name": name}),
        ),
    ):
        return await _auto_ocr_npwp(pool, client_id, "synthetic-file", doc_id)


async def _company_npwp(pool: asyncpg.Pool, company_id: int) -> str | None:
    return await pool.fetchval("SELECT npwp_company FROM companies WHERE id = $1", company_id)


async def _custom_fields(pool: asyncpg.Pool, client_id: int) -> dict[str, Any] | None:
    raw = await pool.fetchval("SELECT custom_fields FROM clients WHERE id = $1", client_id)
    return json.loads(raw) if raw else None


async def _doc_ocr_status(pool: asyncpg.Pool, doc_id: int) -> str | None:
    return await pool.fetchval("SELECT ocr_status FROM documents WHERE id = $1", doc_id)


@pytest.mark.asyncio
async def test_family_document_leaves_the_client_company_npwp_empty(pool: asyncpg.Pool) -> None:
    result = await _run_ocr(pool, _WITH_COMPANY, 12)

    assert result["success"] is True
    assert await _company_npwp(pool, 1) is None
    assert await _doc_ocr_status(pool, 12) == "completed"


@pytest.mark.asyncio
async def test_family_document_leaves_the_client_custom_fields_alone(pool: asyncpg.Pool) -> None:
    result = await _run_ocr(pool, _NO_COMPANY, 32)

    assert result["success"] is True
    assert await _custom_fields(pool, _NO_COMPANY) == {"note": "synthetic", "kpp": "KPP Synthetic"}
    assert await _doc_ocr_status(pool, 32) == "completed"


@pytest.mark.asyncio
async def test_a_company_npwp_already_set_is_never_replaced(pool: asyncpg.Pool) -> None:
    result = await _run_ocr(pool, _WITH_FILLED_COMPANY, 21)

    assert result["success"] is True
    assert await _company_npwp(pool, 2) == OTHER_NPWP


@pytest.mark.asyncio
async def test_an_empty_company_npwp_is_filled_from_the_client_own_document(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, _WITH_COMPANY, 11)

    assert result["success"] is True
    assert await _company_npwp(pool, 1) == OCR_NPWP


@pytest.mark.asyncio
async def test_a_client_without_company_gets_the_npwp_in_custom_fields(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, _NO_COMPANY, 31)

    assert result["success"] is True
    assert await _custom_fields(pool, _NO_COMPANY) == {
        "note": "synthetic",
        "npwp": OCR_NPWP,
        "kpp": "KPP Synthetic",
    }


@pytest.mark.asyncio
async def test_ocr_without_a_document_still_fills_an_empty_company_npwp(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, _WITH_COMPANY, None)

    assert result["success"] is True
    assert await _company_npwp(pool, 1) == OCR_NPWP


@pytest.mark.asyncio
async def test_an_npwp_held_by_another_company_is_skipped_without_an_error(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, _WITH_COMPANY, 11, npwp=OTHER_NPWP)

    assert result["success"] is True
    assert await _company_npwp(pool, 1) is None
    assert await _company_npwp(pool, 2) == OTHER_NPWP
    assert await _doc_ocr_status(pool, 11) == "completed"


@pytest.mark.asyncio
async def test_a_client_with_two_companies_gets_neither_a_company_nor_a_personal_npwp(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture
) -> None:
    # DAI-236: the NPWP cannot be tied to one of two companies, so neither company
    # is written, and it is not stored on the client as a personal NPWP either.
    await pool.execute(
        "INSERT INTO companies (id, company_name, npwp_company) VALUES (3, 'PT Synthetic Third', NULL)"
    )
    await pool.execute("INSERT INTO client_company_links VALUES ($1, 3)", _WITH_COMPANY)
    with caplog.at_level(logging.DEBUG):
        result = await _run_ocr(pool, _WITH_COMPANY, 11)

    assert result["success"] is True
    assert await _company_npwp(pool, 1) is None
    assert await _company_npwp(pool, 3) is None
    assert await _custom_fields(pool, _WITH_COMPANY) is None
    assert await _doc_ocr_status(pool, 11) == "completed"
    skipped = [r for r in caplog.records if "NPWP OCR not written to any company" in r.getMessage()]
    assert len(skipped) == 1
    assert skipped[0].args == ("NPWP", _WITH_COMPANY, 2, 11)
    assert all(OCR_NPWP not in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_personal_card_goes_to_the_client_even_when_there_is_a_company(
    pool: asyncpg.Pool,
) -> None:
    result = await _run_ocr(pool, _WITH_COMPANY, 11, name="SYNTHETIC HOLDER")

    assert result["card_updated"] is True
    assert await _custom_fields(pool, _WITH_COMPANY) == {"npwp": OCR_NPWP}
    assert await _company_npwp(pool, 1) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("before, kept", [(None, False), (" ", False), ("000000000000009", True)])
async def test_the_number_shown_on_the_client_card_is_filled_and_never_replaced(
    pool: asyncpg.Pool, before: str | None, kept: bool
) -> None:
    await pool.execute("UPDATE clients SET npwp = $1 WHERE id = $2", before, _NO_COMPANY)
    await _run_ocr(pool, _NO_COMPANY, 31)

    shown = await pool.fetchval("SELECT npwp FROM clients WHERE id = $1", _NO_COMPANY)
    assert shown == (before if kept else re.sub(r"[^0-9]", "", OCR_NPWP))


@pytest.mark.asyncio
@pytest.mark.parametrize("client_id, doc_id", [(_WITH_COMPANY, 11), (_NO_COMPANY, 31)])
@pytest.mark.parametrize("name", ["SOMEONE ELSE", "PT SYNTHETIC HOLDER", "PT SYNTHETIC", None])
async def test_a_card_that_names_another_one_stays_on_the_document(
    pool: asyncpg.Pool, client_id: int, doc_id: int, name: str | None
) -> None:
    before = await _custom_fields(pool, client_id)
    result = await _run_ocr(pool, client_id, doc_id, name=name)

    assert result == {
        "success": True,
        "extracted": {"npwp_number": OCR_NPWP},
        "card_updated": False,
    }
    assert await _company_npwp(pool, 1) is None
    assert await _custom_fields(pool, client_id) == before
    assert await _doc_ocr_status(pool, doc_id) == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("linked", ["only", "second", "not linked"])
async def test_a_name_that_fits_the_client_and_a_company_is_written_to_neither(
    pool: asyncpg.Pool, linked: str
) -> None:
    await pool.execute("INSERT INTO companies (id, company_name) VALUES (9, 'PT Synthétic Holder')")
    if linked == "only":
        await pool.execute("DELETE FROM client_company_links WHERE client_id = $1", _WITH_COMPANY)
    if linked != "not linked":
        await pool.execute("INSERT INTO client_company_links VALUES ($1, 9)", _WITH_COMPANY)
    result = await _run_ocr(pool, _WITH_COMPANY, 11, name="SYNTHETIC HOLDER")

    assert result["success"] is True and result["card_updated"] is False
    assert await _company_npwp(pool, 9) is None and await _company_npwp(pool, 1) is None
    assert await _custom_fields(pool, _WITH_COMPANY) is None
    assert await pool.fetchval("SELECT npwp FROM clients WHERE id = $1", _WITH_COMPANY) is None
    assert await _doc_ocr_status(pool, 11) == "completed"
    # With its legal form printed there is no doubt, and the one linked company takes it.
    await _run_ocr(pool, _WITH_COMPANY, 11, name="PT SYNTHETIC HOLDER")
    assert await _company_npwp(pool, 9) == (OCR_NPWP if linked == "only" else None)
    assert await _custom_fields(pool, _WITH_COMPANY) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("other", ["CV Synthetic Empty", None])
async def test_a_company_name_without_its_form_must_fit_one_holder_only(
    pool: asyncpg.Pool, other: str | None
) -> None:
    if other:
        await pool.execute("INSERT INTO companies (id, company_name) VALUES (9, $1)", other)
    else:  # a person of that name, somebody else's client
        await pool.execute("INSERT INTO clients (id, full_name) VALUES (9, 'Empty Synthetic')")
    await _run_ocr(pool, _WITH_COMPANY, 11, name="SYNTHETIC EMPTY")
    assert await _company_npwp(pool, 1) is None
    await pool.execute("DELETE FROM companies WHERE id = 9")
    await pool.execute("DELETE FROM clients WHERE id = 9")
    await _run_ocr(pool, _WITH_COMPANY, 11, name="SYNTHETIC EMPTY")
    assert await _company_npwp(pool, 1) == OCR_NPWP


@pytest.mark.asyncio
async def test_a_personal_number_already_stored_is_kept(pool: asyncpg.Pool) -> None:
    stored = {"npwp": "00.000.000.9-000.000"}
    await pool.execute(
        "UPDATE clients SET custom_fields = $1::text::jsonb WHERE id = $2",
        json.dumps(stored),
        _NO_COMPANY,
    )
    await _run_ocr(pool, _NO_COMPANY, 31)
    assert await _custom_fields(pool, _NO_COMPANY) == stored
