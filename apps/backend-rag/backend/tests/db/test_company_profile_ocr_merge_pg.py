"""Company-profile OCR merges custom_fields in one statement on a real Postgres (be-crm-h71).

Everything lives in a scratch schema inside the rolled-back ``db_tx`` transaction, with
``companies.custom_fields`` as ``jsonb`` as in production (the local public schema bootstraps
it as ``json`` and lacks the ``documents.ocr_*`` columns). Invented names only.
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers import crm_enhanced

ROUTER = "backend.app.routers.crm_enhanced"
SCHEMA = "zz_company_profile_ocr_merge"
AKTA = "ZZ-OCR-AKTA-991"
SK = "ZZ-OCR-SK-991"
ADDRESS = "ZZ-OCR-ADDRESS-991"
HOLDER = "ZZ-OCR-HOLDER-991"
EXTRACTED = {
    "akta_no": AKTA,
    "sk_no": SK,
    "registered_address": ADDRESS,
    "shareholders": [{"name": HOLDER, "shares": 100}],
}
DDL = """
CREATE TABLE clients (id serial PRIMARY KEY, full_name text);
CREATE TABLE companies (
    id serial PRIMARY KEY,
    company_name text,
    custom_fields jsonb,
    registered_address text,
    akta_pendirian_no varchar(100),
    sk_menhumkam_no varchar(100),
    updated_at timestamp DEFAULT now()
);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY,
    client_id integer NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
    company_id integer NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role text,
    status text
);
CREATE TABLE documents (
    id serial PRIMARY KEY,
    client_id integer REFERENCES clients(id),
    file_id text,
    document_type varchar(50),
    ocr_status varchar(20),
    ocr_completed_at timestamptz,
    ocr_extracted_data jsonb,
    updated_at timestamptz DEFAULT now()
);
"""


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest_asyncio.fixture
async def world(db_tx: asyncpg.Connection) -> asyncpg.Connection:
    await db_tx.execute(f"CREATE SCHEMA {SCHEMA}")
    await db_tx.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await db_tx.execute(DDL)
    return db_tx


async def _linked_company(
    conn: asyncpg.Connection, name: str, custom_fields: str | None
) -> tuple[int, int, int]:
    client_id = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ($1) RETURNING id", f"Zz {name}"
    )
    company_id = await conn.fetchval(
        "INSERT INTO companies (company_name, custom_fields) VALUES ($1, $2::text::jsonb) RETURNING id",
        f"Zz {name} PT",
        custom_fields,
    )
    await conn.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status) "
        "VALUES ($1, $2, 'owner', 'active')",
        client_id,
        company_id,
    )
    doc_id = await conn.fetchval(
        "INSERT INTO documents (client_id, file_id, document_type) "
        "VALUES ($1, $2, 'company_profile') RETURNING id",
        client_id,
        f"zz-ocr-{name}",
    )
    return client_id, company_id, doc_id


async def _run(conn: asyncpg.Connection, client_id: int, doc_id: int) -> dict:
    with (
        patch.object(
            crm_enhanced, "_download_drive_file", new=AsyncMock(return_value=(b"x", "image/jpeg"))
        ),
        patch.object(
            crm_enhanced, "_gemini_ocr", new=AsyncMock(return_value=json.dumps(EXTRACTED))
        ),
    ):
        return await crm_enhanced._auto_ocr_company_profile(
            _Pool(conn), client_id, "zz-drive-file", doc_id=doc_id
        )


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == ROUTER and r.levelno == logging.WARNING]


@pytest.mark.asyncio
async def test_object_custom_fields_keep_their_old_keys_and_gain_the_ocr_ones(
    world: asyncpg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    client_id, company_id, doc_id = await _linked_company(
        world, "Object", '{"legacy_key": "legacy_val", "akta_no": "OLD"}'
    )
    caplog.set_level(logging.DEBUG, logger=ROUTER)

    result = await _run(world, client_id, doc_id)

    assert result["success"] is True
    row = await world.fetchrow(
        "SELECT custom_fields, registered_address, akta_pendirian_no, sk_menhumkam_no "
        "FROM companies WHERE id = $1",
        company_id,
    )
    fields = json.loads(row["custom_fields"])
    assert fields["legacy_key"] == "legacy_val"
    assert fields["akta_no"] == AKTA
    assert fields["sk_no"] == SK
    assert json.loads(fields["shareholders"]) == [{"name": HOLDER, "shares": 100}]
    assert (row["registered_address"], row["akta_pendirian_no"], row["sk_menhumkam_no"]) == (
        ADDRESS,
        AKTA,
        SK,
    )
    assert _warnings(caplog) == []
    assert (
        await world.fetchval("SELECT ocr_status FROM documents WHERE id = $1", doc_id)
        == "completed"
    )


@pytest.mark.asyncio
async def test_array_custom_fields_stay_untouched_but_dedicated_columns_and_warning_are_written(
    world: asyncpg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    client_id, company_id, doc_id = await _linked_company(world, "Array", '["legacy", "keep"]')
    before = await world.fetchval(
        "SELECT custom_fields::text FROM companies WHERE id = $1", company_id
    )
    caplog.set_level(logging.DEBUG, logger=ROUTER)

    result = await _run(world, client_id, doc_id)

    assert result["success"] is True
    row = await world.fetchrow(
        "SELECT custom_fields::text AS raw, registered_address, akta_pendirian_no, sk_menhumkam_no "
        "FROM companies WHERE id = $1",
        company_id,
    )
    assert row["raw"] == before
    assert (row["registered_address"], row["akta_pendirian_no"], row["sk_menhumkam_no"]) == (
        ADDRESS,
        AKTA,
        SK,
    )
    warnings = _warnings(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert warnings[0].args == (str(company_id), "array")
    assert f"company {company_id} custom_fields is array" in message
    assert "not merged" in message
    for extracted_value in (AKTA, SK, ADDRESS, HOLDER):
        assert extracted_value not in message
        assert all(extracted_value not in repr(arg) for arg in (warnings[0].args or ()))
    assert (
        await world.fetchval("SELECT ocr_status FROM documents WHERE id = $1", doc_id)
        == "completed"
    )


@pytest.mark.asyncio
async def test_null_custom_fields_become_an_object_with_the_ocr_keys(
    world: asyncpg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    client_id, company_id, doc_id = await _linked_company(world, "Null", None)
    caplog.set_level(logging.DEBUG, logger=ROUTER)

    result = await _run(world, client_id, doc_id)

    assert result["success"] is True
    row = await world.fetchrow(
        "SELECT custom_fields, registered_address, akta_pendirian_no, sk_menhumkam_no "
        "FROM companies WHERE id = $1",
        company_id,
    )
    fields = json.loads(row["custom_fields"])
    assert fields["akta_no"] == AKTA
    assert fields["sk_no"] == SK
    assert json.loads(fields["shareholders"]) == [{"name": HOLDER, "shares": 100}]
    assert (row["registered_address"], row["akta_pendirian_no"], row["sk_menhumkam_no"]) == (
        ADDRESS,
        AKTA,
        SK,
    )
    assert _warnings(caplog) == []
    assert (
        await world.fetchval("SELECT ocr_status FROM documents WHERE id = $1", doc_id)
        == "completed"
    )
