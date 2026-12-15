"""Q37 (be-crm-h42 / be-crm-h69) against real PostgreSQL: BOTH doors of the link gate.

Door 1, the link route: a refused call leaves ``client_company_links`` unchanged,
an allowed call inserts exactly one row, the first link on a free company succeeds
and a second caller with no tie is refused (that link made the company owned).

Door 2, the practice form: create and PATCH with an invoice company chosen by id,
by NPWP or by typed name refuse with HTTP 403 before anything is written; a free
company, a company the call creates and a company the client is already linked to
still succeed. Synthetic data only (@example.test).

Runs on the mandate-owned disposable cluster (``pgrun.sh``); skips elsewhere.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import BackgroundTasks, HTTPException

from backend.app.core.database import init_asyncpg_connection
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.crm.company_router import router as company_router
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeCreate, PracticeUpdate
from backend.app.utils import client_pools
from backend.db.migration_base import split_migration_sql
from backend.services.crm.company_link_access import LINK_REFUSAL
from backend.services.invoicing.invoice_company import resolve_invoice_company

pytestmark = pytest.mark.integration

MIGRATION_356 = (
    Path(__file__).resolve().parents[2] / "db/migrations_v2/356_practices_invoice_company.sql"
)

STAFF = {"email": "staff.linker@example.test", "role": "Consultant"}
STAFF_B = {"email": "second.linker@example.test", "role": "Consultant"}
OTHER = "other.owner@example.test"
COLLEAGUE = "colleague.pool@example.test"
THIRD = "third.owner@example.test"

_SCHEMA_SQL = """
CREATE TABLE team_members (id SERIAL PRIMARY KEY, email text, department text, active boolean, full_name text, name text, role text, created_at timestamptz default now());
CREATE TABLE practice_types (
    id SERIAL PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, category TEXT,
    base_price NUMERIC, is_active BOOLEAN NOT NULL DEFAULT true, required_documents JSONB
);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY, full_name VARCHAR NOT NULL, email VARCHAR, phone VARCHAR,
    address TEXT, assigned_to VARCHAR, tax_consultant VARCHAR,
    last_interaction_date TIMESTAMPTZ,
    google_drive_folder_id VARCHAR, nationality VARCHAR,
    created_by VARCHAR, deleted_at TIMESTAMPTZ
);
CREATE TABLE companies (
    id SERIAL PRIMARY KEY, uuid VARCHAR DEFAULT (gen_random_uuid())::text UNIQUE,
    company_name VARCHAR NOT NULL, company_type VARCHAR NOT NULL DEFAULT 'PT PMA',
    nib VARCHAR UNIQUE, npwp_company VARCHAR UNIQUE, registered_address TEXT,
    status VARCHAR DEFAULT 'active', created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(), created_by VARCHAR, updated_by VARCHAR
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY, client_id INTEGER NOT NULL, company_id INTEGER NOT NULL,
    role VARCHAR NOT NULL DEFAULT 'shareholder', is_primary BOOLEAN DEFAULT false,
    status VARCHAR DEFAULT 'active', end_date DATE, ownership_percentage NUMERIC,
    shares_count INTEGER, start_date DATE,
    created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(),
    UNIQUE (client_id, company_id)
);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY, uuid UUID NOT NULL DEFAULT gen_random_uuid(),
    client_id INTEGER, practice_type_code VARCHAR, title VARCHAR, description TEXT,
    status VARCHAR DEFAULT 'inquiry', priority VARCHAR DEFAULT 'normal',
    quoted_price NUMERIC, final_price NUMERIC, currency VARCHAR DEFAULT 'USD',
    assigned_to VARCHAR, start_date DATE, expected_completion_date DATE,
    actual_completion_date DATE, notes TEXT, metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP, created_by VARCHAR,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP, updated_by VARCHAR,
    practice_type_id INTEGER, expiry_date DATE, next_renewal_date DATE,
    inquiry_date TIMESTAMPTZ DEFAULT now(), completion_date TIMESTAMPTZ,
    actual_price NUMERIC, payment_status VARCHAR DEFAULT 'unpaid',
    paid_amount NUMERIC DEFAULT 0, documents JSONB DEFAULT '[]'::jsonb,
    missing_documents JSONB DEFAULT '[]'::jsonb, custom_fields JSONB DEFAULT '{}'::jsonb,
    internal_notes TEXT, user_profile_id UUID, client_visible BOOLEAN DEFAULT true,
    client_summary TEXT, client_notification_sent BOOLEAN DEFAULT false,
    family_member_id BIGINT, discount_amount NUMERIC DEFAULT NULL::numeric,
    discount_reason TEXT, source_idempotency_key TEXT
);
CREATE TABLE activity_log (
    id SERIAL PRIMARY KEY, entity_type TEXT, entity_id INTEGER, action TEXT,
    performed_by TEXT, description TEXT, changes JSONB, performed_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE invoices (
    id SERIAL PRIMARY KEY,
    practice_id INTEGER NOT NULL UNIQUE,
    client_id INTEGER,
    invoice_number VARCHAR,
    invoice_source VARCHAR,
    amount_idr NUMERIC,
    generated_at TIMESTAMPTZ DEFAULT now(),
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE practice_delivery_slots (id SERIAL PRIMARY KEY, practice_id INTEGER NOT NULL);
CREATE TABLE practice_delivery_titles (id SERIAL PRIMARY KEY, practice_id INTEGER NOT NULL);
"""
# The practice read names the status log: take it, and its trigger, from the migration.
_SCHEMA_SQL += split_migration_sql(
    (
        Path(__file__).resolve().parents[2] / "db/migrations_v2/310_practice_status_log.sql"
    ).read_text(encoding="utf-8")
)[0]


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[asyncpg.Pool]:
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    if not expected or not dsn:
        pytest.skip("Requires mandate-owned disposable PostgreSQL")
    admin = await asyncpg.connect(dsn)
    schema = "company_link_access_" + uuid4().hex
    created = None
    try:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected}:
            pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection,  # the production jsonb codec
        )
        async with created.acquire() as conn:
            await conn.execute(_SCHEMA_SQL)
            up, _ = split_migration_sql(MIGRATION_356.read_text(encoding="utf-8"))
            await conn.execute(up.replace("public", schema))
            await conn.execute(
                "INSERT INTO practice_types (code, name, category, base_price) VALUES"
                " ('tax_annual_company','Tax annual','tax_standalone',1000000),"
                " ('pt_pma_setup','PT setup','corporate',2000000),"
                " ('kitas_working_onshore','KITAS','kitas',3000000)"
            )
            await conn.execute(
                "INSERT INTO team_members (email, active, role) VALUES"
                " ($1, true, $2), ($3, true, $4)",
                STAFF["email"],
                STAFF["role"],
                STAFF_B["email"],
                STAFF_B["role"],
            )

        async def no_cache(*_a: object, **_k: object) -> int:
            return 0

        monkeypatch.setattr(crm_practices, "invalidate_cache", no_cache)
        monkeypatch.setenv(
            "PROCESS_VIEW_GRANTS_JSON",
            f'{{"{STAFF["email"]}":"all","{STAFF_B["email"]}":"all"}}',
        )
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def make_client(pool: asyncpg.Pool, user_email: str, name: str = "Synthetic Person") -> int:
    return await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to, created_by)"
        " VALUES ($1, 'synthetic.person@example.invalid', $2, $2) RETURNING id",
        name,
        user_email,
    )


async def make_company(
    pool: asyncpg.Pool, name: str, created_by: str | None = None, npwp: str | None = None
) -> int:
    return await pool.fetchval(
        "INSERT INTO companies (company_name, npwp_company, created_by) VALUES ($1, $2, $3)"
        " RETURNING id",
        name,
        npwp,
        created_by,
    )


def _route_client(pool: asyncpg.Pool, user: dict) -> httpx.AsyncClient:
    from fastapi import FastAPI

    test_app = FastAPI()
    test_app.include_router(company_router)
    test_app.dependency_overrides[get_database_pool] = lambda: pool
    test_app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=test_app), base_url="http://test")


async def link_count(pool: asyncpg.Pool) -> int:
    return await pool.fetchval("SELECT count(*) FROM client_company_links")


async def post_link(tc: httpx.AsyncClient, company_id: int, client_id: int) -> httpx.Response:
    return await tc.post(
        f"/api/crm/companies/{company_id}/clients/{client_id}/link",
        json={"role": "shareholder"},
    )


async def create_practice(
    pool: asyncpg.Pool, client_id: int, user: dict, **extra
) -> crm_practices.PracticeResponse:
    body = PracticeCreate(
        client_id=client_id, practice_type_code="tax_annual_company", status="inquiry", **extra
    )
    return await crm_practices.create_practice(
        request=None,
        practice=body,
        background_tasks=BackgroundTasks(),
        db_pool=pool,
        current_user=user,
    )


# --- door 1: the link route ---------------------------------------------------


@pytest.mark.asyncio
async def test_pg_route_refused_leaves_links_unchanged(pool: asyncpg.Pool) -> None:
    client_id = await make_client(pool, STAFF["email"])
    company_id = await make_company(pool, "PT Synthetic Route Refused", created_by=OTHER)
    before = await link_count(pool)
    async with _route_client(pool, STAFF) as tc:
        resp = await post_link(tc, company_id, client_id)
    assert resp.status_code == 403
    assert resp.json()["detail"] == LINK_REFUSAL["company_link_route"]
    assert await link_count(pool) == before


@pytest.mark.asyncio
async def test_pg_route_creator_inserts_exactly_one_row(pool: asyncpg.Pool) -> None:
    client_id = await make_client(pool, STAFF["email"])
    company_id = await make_company(pool, "PT Synthetic Route Creator", created_by=STAFF["email"])
    before = await link_count(pool)
    async with _route_client(pool, STAFF) as tc:
        resp = await post_link(tc, company_id, client_id)
    assert resp.status_code == 200, resp.text
    assert await link_count(pool) == before + 1


@pytest.mark.asyncio
async def test_pg_route_first_link_on_free_company_then_second_caller_refused(
    pool: asyncpg.Pool,
) -> None:
    company_id = await make_company(pool, "PT Synthetic Route Free")  # no creator
    client_a = await make_client(pool, STAFF["email"], "Synthetic Person A")
    client_b = await make_client(pool, STAFF_B["email"], "Synthetic Person B")
    async with _route_client(pool, STAFF) as tc:
        first = await post_link(tc, company_id, client_a)
    assert first.status_code == 200, first.text
    before = await link_count(pool)
    async with _route_client(pool, STAFF_B) as tc:
        second = await post_link(tc, company_id, client_b)
    assert second.status_code == 403
    assert second.json()["detail"] == LINK_REFUSAL["company_link_route"]
    assert await link_count(pool) == before  # the first link made it owned


@pytest.mark.asyncio
async def test_pg_import_label_is_no_creator_until_a_client_is_linked(pool: asyncpg.Pool) -> None:
    """Both doors: an imported company without clients is free, then its first client owns it."""
    mine = await make_client(pool, STAFF["email"], "Synthetic Person A")
    theirs = await make_client(pool, STAFF_B["email"], "Synthetic Person B")
    by_route = await make_company(pool, "PT Synthetic Import A", created_by="synthetic_import")
    by_form = await make_company(pool, "PT Synthetic Import B", created_by="synthetic_import")
    async with _route_client(pool, STAFF) as tc:
        first = await post_link(tc, by_route, mine)
    assert first.status_code == 200, first.text
    created = await create_practice(pool, mine, STAFF, invoice_company_id=by_form)
    assert created.invoice_company_id == by_form
    assert await link_count(pool) == 2

    async with _route_client(pool, STAFF_B) as tc:
        second = await post_link(tc, by_route, theirs)
    assert second.status_code == 403
    assert second.json()["detail"] == LINK_REFUSAL["company_link_route"]
    with pytest.raises(HTTPException) as caught:
        await create_practice(pool, theirs, STAFF_B, invoice_company_id=by_form)
    assert caught.value.status_code == 403
    assert await link_count(pool) == 2


@pytest.mark.asyncio
async def test_pg_route_pool_peer_linking_gains_no_right_on_a_third_company(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        client_pools,
        "_VALIDATED",
        (frozenset({STAFF["email"], COLLEAGUE}),),
    )
    colleague_client = await make_client(pool, COLLEAGUE, "Synthetic Colleague Person")
    own_company = await make_company(pool, "PT Synthetic Own", created_by=STAFF["email"])
    third_company = await make_company(pool, "PT Synthetic Third", created_by=THIRD)
    outsider_client = await make_client(pool, "fourth.person@example.test", "Synthetic Fourth")
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id, role) VALUES ($1, $2, 'Director')",
        outsider_client,
        third_company,
    )
    async with _route_client(pool, STAFF) as tc:
        resp = await post_link(tc, own_company, colleague_client)
    assert resp.status_code == 200, resp.text
    # The new link admits the caller on the company they linked to, not on the
    # third company: its only ACTIVE-linked client belongs to no pool of the caller.
    owners = await pool.fetch(
        "SELECT c.assigned_to, c.created_by, c.tax_consultant FROM client_company_links l"
        " JOIN clients c ON c.id = l.client_id"
        " WHERE l.company_id = $1 AND c.deleted_at IS NULL"
        " AND (l.status IS NULL OR l.status = 'active') AND l.end_date IS NULL",
        third_company,
    )
    from backend.app.utils.client_pools import can_edit_company

    assert can_edit_company(STAFF, THIRD, owners) is False


# --- door 2: the practice form ------------------------------------------------


@pytest.mark.asyncio
async def test_pg_form_create_refused_by_id_rolls_back(pool: asyncpg.Pool) -> None:
    client_id = await make_client(pool, STAFF["email"])
    company_id = await make_company(pool, "PT Synthetic Form Refused", created_by=OTHER)
    with pytest.raises(HTTPException) as caught:
        await create_practice(pool, client_id, STAFF, invoice_company_id=company_id)
    assert caught.value.status_code == 403
    assert caught.value.detail == LINK_REFUSAL["practice_invoice_company"]
    assert await pool.fetchval("SELECT count(*) FROM practices") == 0
    assert await link_count(pool) == 0


@pytest.mark.asyncio
async def test_pg_form_create_refused_by_npwp_rolls_back(pool: asyncpg.Pool) -> None:
    client_id = await make_client(pool, STAFF["email"])
    await make_company(
        pool, "PT Synthetic Form NPWP", created_by=OTHER, npwp="02.345.678.9-012.000"
    )
    with pytest.raises(HTTPException) as caught:
        await create_practice(
            pool,
            client_id,
            STAFF,
            invoice_company_name="whatever",
            invoice_company_npwp="02.345.678.9-012.000",
        )
    assert caught.value.status_code == 403
    assert await pool.fetchval("SELECT count(*) FROM practices") == 0
    assert await link_count(pool) == 0


@pytest.mark.asyncio
async def test_pg_form_create_refused_by_typed_name_does_not_fill_npwp(
    pool: asyncpg.Pool,
) -> None:
    client_id = await make_client(pool, STAFF["email"])
    await make_company(pool, "PT Synthetic Typed Ada", created_by=OTHER)  # NPWP NULL
    with pytest.raises(HTTPException) as caught:
        await create_practice(
            pool,
            client_id,
            STAFF,
            invoice_company_name="  PT Synthetic Typed ADA ",
            invoice_company_npwp="03.456.789.0-123.000",
        )
    assert caught.value.status_code == 403
    assert await pool.fetchval("SELECT count(*) FROM practices") == 0
    assert await link_count(pool) == 0
    # The guard ran before the NPWP-completion UPDATE.
    assert (
        await pool.fetchval(
            "SELECT npwp_company FROM companies WHERE company_name = 'PT Synthetic Typed Ada'"
        )
        is None
    )


@pytest.mark.asyncio
async def test_pg_form_create_free_company_and_new_company_and_existing_link_succeed(
    pool: asyncpg.Pool,
) -> None:
    client_id = await make_client(pool, STAFF["email"])
    free_company = await make_company(pool, "PT Synthetic Form Free")  # no creator
    created = await create_practice(pool, client_id, STAFF, invoice_company_id=free_company)
    assert created.invoice_company_id == free_company

    fresh = await create_practice(
        pool, client_id, STAFF, invoice_company_name="PT Synthetic Baru Sekali"
    )
    assert fresh.invoice_company_id != free_company
    assert (
        await pool.fetchval(
            "SELECT created_by FROM companies WHERE id = $1", fresh.invoice_company_id
        )
        == STAFF["email"]
    )

    # A company the client is already linked to is never re-checked.
    owned = await make_company(pool, "PT Synthetic Already Linked", created_by=OTHER)
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id, role) VALUES ($1, $2, 'Director')",
        client_id,
        owned,
    )
    again = await create_practice(pool, client_id, STAFF, invoice_company_id=owned)
    assert again.invoice_company_id == owned


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "ended"), [("inactive", False), ("active", True)], ids=["inactive", "ended"]
)
async def test_pg_form_a_link_that_gives_no_right_still_needs_no_new_one(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture, status: str, ended: bool
) -> None:
    """The caller may not edit the company: only the old link row lets the form through."""
    client_id = await make_client(pool, STAFF["email"])
    company_id = await make_company(pool, "PT Synthetic Old Link", created_by=OTHER)
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, status, end_date)"
        " VALUES ($1, $2, 'Director', $3, CASE WHEN $4 THEN DATE '2020-01-31' END)",
        client_id,
        company_id,
        status,
        ended,
    )
    links = "SELECT * FROM client_company_links ORDER BY id"
    before = [dict(r) for r in await pool.fetch(links)]

    with caplog.at_level(logging.INFO):
        created = await create_practice(pool, client_id, STAFF, invoice_company_id=company_id)
        other = await create_practice(pool, client_id, STAFF)
        await crm_practices.update_practice(
            request=None,
            practice_id=other.id,
            updates=PracticeUpdate(invoice_company_id=company_id),
            db_pool=pool,
            current_user=STAFF,
        )

    assert created.invoice_company_id == company_id
    patched = "SELECT invoice_company_id FROM practices WHERE id = $1"
    assert await pool.fetchval(patched, other.id) == company_id
    assert [dict(r) for r in await pool.fetch(links)] == before  # not revived, not doubled
    assert not [r for r in caplog.records if r.getMessage() == "company_link_refused"]

    # The same caller with a client that has no link row is refused: the row is what counts.
    stranger = await make_client(pool, STAFF["email"], name="Synthetic Stranger")
    with pytest.raises(HTTPException) as caught:
        await create_practice(pool, stranger, STAFF, invoice_company_id=company_id)
    assert caught.value.status_code == 403


@pytest.mark.asyncio
async def test_pg_form_patch_refused_by_name_rolls_everything_back(
    pool: asyncpg.Pool,
) -> None:
    client_id = await make_client(pool, STAFF["email"])
    practice = await create_practice(pool, client_id, STAFF)
    await make_company(pool, "PT Synthetic Patch Ada", created_by=OTHER)
    before_links = await link_count(pool)
    with pytest.raises(HTTPException) as caught:
        await crm_practices.update_practice(
            request=None,
            practice_id=practice.id,
            updates=PracticeUpdate(invoice_company_name="PT Synthetic Patch Ada"),
            db_pool=pool,
            current_user=STAFF,
        )
    assert caught.value.status_code == 403
    assert caught.value.detail == LINK_REFUSAL["practice_invoice_company"]
    row = await pool.fetchrow("SELECT invoice_company_id FROM practices WHERE id = $1", practice.id)
    assert row["invoice_company_id"] is None
    assert await link_count(pool) == before_links


@pytest.mark.asyncio
async def test_pg_form_refusal_logs_one_record_with_form_door(
    pool: asyncpg.Pool, caplog: pytest.LogCaptureFixture
) -> None:
    client_id = await make_client(pool, STAFF["email"])
    company_id = await make_company(pool, "PT Synthetic Logged", created_by=OTHER)
    with caplog.at_level(logging.INFO, logger="backend.services.crm.company_link_access"):
        with pytest.raises(HTTPException):
            await create_practice(pool, client_id, STAFF, invoice_company_id=company_id)
    records = [
        r
        for r in caplog.records
        if r.name == "backend.services.crm.company_link_access"
        and r.__dict__.get("context", {}).get("event") == "company_link_refused"
    ]
    assert len(records) == 1
    context = records[0].__dict__["context"]
    assert context["door"] == "practice_invoice_company"
    assert context["company_id"] == company_id
    assert re.fullmatch(r"actor:[0-9a-f]{10}", context["actor"])


@pytest.mark.asyncio
async def test_pg_the_typed_npwp_is_written_only_after_the_guard_lets_the_caller_through(
    pool: asyncpg.Pool,
) -> None:
    """The order is the resolver's own, not a gift of the route's rollback."""
    client_id = await make_client(pool, OTHER)
    company_id = await make_company(pool, "PT Synthetic Order Ada", created_by=OTHER)
    stored = "SELECT npwp_company FROM companies WHERE id = $1"
    seen: list[str | None] = []

    async def resolve(guard) -> int:
        async with pool.acquire() as conn, conn.transaction():
            return await resolve_invoice_company(
                conn,
                client_id=client_id,
                company_id=None,
                name="PT Synthetic Order Ada",
                npwp="04.567.890.1-234.000",
                actor=OTHER,
                link_guard=guard,
            )

    async def looks(conn: asyncpg.Connection, existing_id: int) -> None:
        assert existing_id == company_id
        seen.append(await conn.fetchval(stored, existing_id))

    assert await resolve(looks) == company_id
    assert seen == [None]
    assert await pool.fetchval(stored, company_id) == "04.567.890.1-234.000"
