"""Client search by a NIB / NPWP that only a document or custom_fields holds (migration 412).

Runs the real router and the real migrations 358 and 412 on a local test database, in a schema of
its own. Every row and number is synthetic.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers.crm_clients import list_clients
from backend.db.migration_base import split_migration_sql
from backend.services.crm import client_search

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

_MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations_v2"
M358 = "358_clients_smart_search_keys.sql"
M412 = "412_client_search_document_identifiers.sql"
ADMIN = {"email": "director@example.test", "role": "admin"}

NIB = "9120000000011"
NPWP = "000000000000022"
CUSTOM_NPWP = "00.000.000.0-000.033"

# The columns the real tables have, as far as the client list reads them.
_TABLES = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY, uuid UUID NOT NULL DEFAULT gen_random_uuid(),
    full_name TEXT NOT NULL, email TEXT, phone TEXT, phone_normalized TEXT, whatsapp TEXT,
    nationality TEXT, status TEXT NOT NULL DEFAULT 'active',
    client_type TEXT NOT NULL DEFAULT 'individual', assigned_to TEXT, created_by TEXT, tax_consultant TEXT,
    avatar_url TEXT, first_contact_date TIMESTAMPTZ, last_interaction_date TIMESTAMPTZ,
    passport_number TEXT, passport_expiry DATE, date_of_birth DATE, gender TEXT,
    birthplace TEXT, company_name TEXT, custom_fields JSONB, address TEXT, notes TEXT,
    npwp TEXT, nib TEXT, tags TEXT[], ai_summary JSONB, ai_summary_generated_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE interactions (
    id SERIAL PRIMARY KEY, client_id INTEGER, sentiment TEXT, summary TEXT,
    interaction_type TEXT, team_member TEXT, interaction_date TIMESTAMPTZ
);
CREATE TABLE crm_guardian_summary_queue (
    id SERIAL PRIMARY KEY, client_id INTEGER, status TEXT, enqueued_at TIMESTAMPTZ
);
CREATE TABLE companies (
    id SERIAL PRIMARY KEY, company_name VARCHAR(255) NOT NULL, nib VARCHAR(100),
    npwp_company VARCHAR(100), status VARCHAR(50)
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY, client_id INTEGER NOT NULL, company_id INTEGER NOT NULL,
    is_primary BOOLEAN DEFAULT FALSE, status VARCHAR(50) DEFAULT 'active'
);
CREATE TABLE documents (
    id SERIAL PRIMARY KEY, client_id INTEGER, document_type TEXT, status TEXT,
    deleted_at TIMESTAMPTZ, is_archived BOOLEAN DEFAULT FALSE, ocr_extracted_data JSONB
);
"""


def _up(name: str, schema: str) -> str:
    up, _ = split_migration_sql((_MIGRATIONS / name).read_text(encoding="utf-8"))
    up = re.sub(r"public\.(clients|companies|documents)\b", rf'"{schema}".\1', up)
    return up.replace(
        "table_schema = 'public' AND table_name", f"table_schema = '{schema}' AND table_name"
    )


# clients.custom_fields is json where the ORM made the table and jsonb where SQL did: both work.
@pytest_asyncio.fixture(params=["jsonb", "json"])
async def pool(request: pytest.FixtureRequest) -> AsyncGenerator[asyncpg.Pool, None]:
    admin = await asyncpg.connect(_DB_URL)
    schema = "doc_ident_search_" + uuid4().hex
    created = None
    try:
        await admin.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            _DB_URL, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        async with created.acquire() as conn:
            await conn.execute(
                _TABLES.replace("custom_fields JSONB", f"custom_fields {request.param}")
            )
            for name in (M358, M412):
                async with conn.transaction():
                    await conn.execute(_up(name, schema))
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def add(pool: asyncpg.Pool, name: str, custom_fields: Any = None, **cols: Any) -> int:
    names = ["full_name", *cols]
    marks = ", ".join(f"${i + 2}" for i in range(len(names)))
    kind = await pool.fetchval(
        "SELECT data_type FROM information_schema.columns WHERE table_schema = current_schema()"
        " AND table_name = 'clients' AND column_name = 'custom_fields'"
    )
    return await pool.fetchval(
        f"INSERT INTO clients (custom_fields, {', '.join(names)})"
        f" VALUES ($1::text::{kind}, {marks}) RETURNING id",
        None if custom_fields is None else json.dumps(custom_fields),
        name,
        *cols.values(),
    )


async def add_doc(pool: asyncpg.Pool, client: int, ocr: Any, status: str = "active") -> int:
    return await pool.fetchval(
        "INSERT INTO documents (client_id, status, ocr_extracted_data)"
        " VALUES ($1, $2, $3::text::jsonb) RETURNING id",
        client,
        status,
        json.dumps(ocr),
    )


async def search(pool: asyncpg.Pool, q: str) -> list[str]:
    rows = await list_clients(
        status=None,
        assigned_to=None,
        search=q,
        nationality=None,
        unnamed=False,
        passport_expiring_days=None,
        limit=50,
        offset=0,
        db_pool=pool,
        current_user=ADMIN,
    )
    return sorted(r.full_name for r in rows)


async def book(pool: asyncpg.Pool) -> dict[str, int]:
    ids = {
        "nib": await add(pool, "Synthetic Nib"),
        "npwp": await add(pool, "Synthetic Npwp"),
        "custom": await add(pool, "Synthetic Custom", {"npwp": CUSTOM_NPWP, "kpp": "KPP"}),
        "none": await add(pool, "Synthetic Nobody", {}),
    }
    await add_doc(pool, ids["nib"], {"document_type": "nib", "raw_response": {"nib_number": NIB}})
    await add_doc(pool, ids["npwp"], {"raw_response": {"npwp_number": "00.000.000.0-000.022"}})
    return ids


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("typed", "found"),
    [
        (NIB, "Synthetic Nib"),
        ("9120 0000 00011", "Synthetic Nib"),
        ("  9120000000011 ", "Synthetic Nib"),
        ("912-0000-000-011", "Synthetic Nib"),
        (NPWP, "Synthetic Npwp"),
        ("00.000.000.0-000.022", "Synthetic Npwp"),
        ("000000000000033", "Synthetic Custom"),
        (CUSTOM_NPWP, "Synthetic Custom"),
        ("nib 9120000000011", "Synthetic Nib"),
    ],
)
async def test_the_digits_find_the_client_in_any_format(
    pool: asyncpg.Pool, typed: str, found: str
) -> None:
    await book(pool)
    assert await search(pool, typed) == [found]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "typed", ["912000000001", "120000000011", "91200000000110", "00000000000022", "00000000000033"]
)
async def test_the_match_is_exact_never_a_fragment(pool: asyncpg.Pool, typed: str) -> None:
    await book(pool)
    assert await search(pool, typed) == []


@pytest.mark.asyncio
async def test_one_number_returns_every_client_that_holds_it(pool: asyncpg.Pool) -> None:
    ids = await book(pool)
    await add_doc(pool, ids["none"], {"raw_response": {"nib_number": "9120 0000 00011"}})
    by_custom = await add(pool, "Synthetic Second", {"npwp": 9120000000011})
    company = await pool.fetchval(
        "INSERT INTO companies (company_name, nib) VALUES ('PT Synthetic', $1) RETURNING id", NIB
    )
    linked = await add(pool, "Synthetic Linked")
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id) VALUES ($1, $2)", linked, company
    )
    assert by_custom
    assert await search(pool, NIB) == [
        "Synthetic Linked",
        "Synthetic Nib",
        "Synthetic Nobody",
        "Synthetic Second",
    ]


@pytest.mark.asyncio
async def test_a_deleted_document_or_client_is_not_found_an_archived_document_is(
    pool: asyncpg.Pool,
) -> None:
    ids = await book(pool)
    await pool.execute("UPDATE documents SET is_archived = true WHERE client_id = $1", ids["nib"])
    assert await search(pool, NIB) == ["Synthetic Nib"]
    await pool.execute("UPDATE documents SET status = 'deleted' WHERE client_id = $1", ids["nib"])
    assert await search(pool, NIB) == []
    await pool.execute("UPDATE documents SET deleted_at = now() WHERE client_id = $1", ids["npwp"])
    assert await search(pool, NPWP) == []
    await pool.execute("UPDATE clients SET deleted_at = now() WHERE id = $1", ids["custom"])
    assert await search(pool, CUSTOM_NPWP) == []


@pytest.mark.asyncio
async def test_only_the_nib_and_npwp_fields_are_keys(pool: asyncpg.Pool) -> None:
    ids = await book(pool)
    await add_doc(
        pool,
        ids["none"],
        {"raw_response": {"visa_number": NIB, "passport_number": NPWP, "sponsor": "PT Synthetic"}},
    )
    assert await search(pool, NIB) == ["Synthetic Nib"]
    assert await search(pool, NPWP) == ["Synthetic Npwp"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "shape",
    [
        None,
        "text",
        "{not json",
        7,
        [],
        [NIB],
        {},
        {"raw_response": None},
        {"raw_response": "text"},
        {"raw_response": [{"nib_number": NIB}]},
        {"raw_response": {"nib_number": [NIB]}},
        {"raw_response": {"nib_number": {"value": NIB}}},
        {"raw_response": {"nib_number": None, "npwp_number": ""}},
        {"npwp": [NIB]},
        {"npwp": None},
    ],
)
async def test_an_unexpected_shape_is_stored_and_gives_no_key(
    pool: asyncpg.Pool, shape: Any
) -> None:
    client = await add(pool, "Synthetic Shape", custom_fields=shape)
    await add_doc(pool, client, shape)
    assert await search(pool, NIB) == []
    assert await search(pool, "shape") == ["Synthetic Shape"]


@pytest.mark.asyncio
async def test_before_migration_412_the_rest_of_the_search_still_answers(
    pool: asyncpg.Pool,
) -> None:
    await book(pool)
    await pool.execute("DROP INDEX idx_documents_ident_keys")
    assert await search(pool, NIB) == []
    assert await search(pool, "synthetic nib") == ["Synthetic Nib"]
    assert await search(pool, "synthetic nobody") == ["Synthetic Nobody"]


@pytest.mark.asyncio
async def test_the_new_arms_are_served_by_their_indexes(pool: asyncpg.Pool) -> None:
    await book(pool)
    async with pool.acquire() as conn:
        built = await client_search.build_client_search(conn, NIB, 1)
        assert built is not None
        # Tiny tables: force the planner to pick among the index paths.
        async with conn.transaction():
            await conn.execute("SET LOCAL enable_seqscan = off")
            await conn.execute("SET LOCAL enable_indexscan = off")
            rows = await conn.fetch(
                "EXPLAIN SELECT c.id FROM clients c WHERE c.deleted_at IS NULL" + built.clause,
                *built.params[:-1],  # the last param belongs to the ORDER BY
            )
    plan = "\n".join(r[0] for r in rows)
    for index in (*client_search.INDEX_NAMES, *client_search.DOCUMENT_IDENT_INDEX_NAMES):
        assert index in plan, plan
    assert "Seq Scan on clients" not in plan, plan
    assert "Seq Scan on documents" not in plan, plan


@pytest.mark.asyncio
async def test_the_migration_can_run_again_and_skips_a_schema_without_the_tables(
    pool: asyncpg.Pool,
) -> None:
    schema = await pool.fetchval("SELECT current_schema()")
    await pool.execute(_up(M412, schema))
    assert await pool.fetchval(
        "SELECT array_agg(provolatile::text) FROM pg_proc WHERE pronamespace = 'public'::regnamespace"
        " AND proname IN ('bz_document_ident_keys', 'bz_custom_npwp_key')"
    ) == ["i", "i"]
    other = "doc_ident_guard_" + uuid4().hex
    await pool.execute(f'CREATE SCHEMA "{other}"')
    try:
        await pool.execute(_up(M412, other))
    finally:
        await pool.execute(f'DROP SCHEMA "{other}" CASCADE')
