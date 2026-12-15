"""The company dossier scope, body and edit rule count only ACTIVE client-company links (synthetic data only).

Q28 (be-crm-h55 F2, 2026-12-15): for a scoped collaborator, ended links must not open a
company's dossier, must not list its people, and must not admit an editor; admins and active
tax-department members keep full dossier access with every link. ``ACTIVE_LINK_SQL`` from
``services/crm/practice_subject_company.py`` is the one definition of an active link; every
assertion here exercises the real SQL against a disposable local schema.

Skips without a local disposable test database (TEST_DATABASE_URL), same gate as
``test_payment_proofs_attach_pg.py``.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.modules.crm import company_router
from backend.app.utils import client_pools
from backend.services.crm import evidence_dossier
from backend.services.crm.evidence_dossier import _COMPANY_SQL, build_evidence_dossiers
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL

_SCHEMA_SQL = """
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    google_drive_folder_id TEXT,
    assigned_to TEXT,
    tax_consultant TEXT,
    created_by TEXT,
    deleted_at TIMESTAMPTZ
);
CREATE TABLE companies (
    id SERIAL PRIMARY KEY,
    company_name TEXT NOT NULL,
    company_type TEXT,
    nib TEXT,
    npwp_company TEXT,
    kbli_code TEXT,
    status TEXT,
    created_by TEXT
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    role TEXT,
    is_primary BOOLEAN DEFAULT false,
    status TEXT DEFAULT 'active',
    end_date DATE
);
CREATE TABLE team_members (
    email TEXT, department TEXT, active BOOLEAN, role TEXT
);
CREATE TABLE documents (
    id SERIAL PRIMARY KEY,
    client_id INTEGER,
    file_name TEXT, document_type TEXT, document_category TEXT,
    file_id TEXT, google_drive_file_url TEXT, file_url TEXT,
    status TEXT, client_visible BOOLEAN, ocr_status TEXT, expiry_date DATE,
    is_archived BOOLEAN DEFAULT false, deleted_at TIMESTAMPTZ
);
CREATE TABLE crm_kg_nodes (
    id SERIAL PRIMARY KEY,
    entity_id TEXT, entity_type TEXT, client_id INTEGER,
    file_id TEXT, name TEXT, deleted_at TIMESTAMPTZ
);
CREATE TABLE crm_kg_edges (
    id SERIAL PRIMARY KEY,
    source_entity_id TEXT, target_entity_id TEXT,
    relationship_type TEXT, edge_tier TEXT, confidence DOUBLE PRECISION,
    deleted_at TIMESTAMPTZ
);
"""

_ADMIN = {"email": "admin@example.test", "role": "admin"}


@pytest_asyncio.fixture
async def pool(monkeypatch) -> AsyncIterator[asyncpg.Pool]:
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    # No pool registry, no lazy validation query: the caller's peer set is exactly their email.
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    schema = "evidence_dossier_scope_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    p = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        p = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await p.execute(_SCHEMA_SQL)
        yield p
    finally:
        if p:
            await p.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _client(
    pool: asyncpg.Pool,
    full_name: str,
    assigned_to: str | None,
    *,
    deleted: bool = False,
    tax_consultant: str | None = "tax-owner@example.test",
) -> int:
    return await pool.fetchval(
        "INSERT INTO clients (full_name, assigned_to, tax_consultant, deleted_at)"
        " VALUES ($1, $2, $3, $4) RETURNING id",
        full_name,
        assigned_to,
        tax_consultant,
        datetime(2026, 12, 1, tzinfo=timezone.utc) if deleted else None,
    )


async def _company(pool: asyncpg.Pool, name: str, *, created_by: str | None = None) -> int:
    return await pool.fetchval(
        "INSERT INTO companies (company_name, company_type, status, created_by)"
        " VALUES ($1, 'PT PMA', 'active', $2) RETURNING id",
        name,
        created_by,
    )


async def _link(
    pool: asyncpg.Pool,
    client_id: int,
    company_id: int,
    *,
    status: str | None,
    end_date: str | None = None,
) -> None:
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, is_primary, status, end_date)"
        " VALUES ($1, $2, 'Director', true, $3, $4)",
        client_id,
        company_id,
        status,
        date.fromisoformat(end_date) if end_date else None,
    )


async def _scope(
    pool: asyncpg.Pool, full_access: bool, assignees: list[str]
) -> list[asyncpg.Record]:
    async with pool.acquire() as conn:
        return await conn.fetch(_COMPANY_SQL, [], 25, full_access, assignees)


async def _seed_scope_case(pool: asyncpg.Pool) -> int:
    company = await _company(pool, "PT SCOPE SYNTHETIC")
    active = await _client(pool, "Active Collab", "active-collab@example.test")
    await _link(pool, active, company, status=None)
    status_active = await _client(pool, "Status Active Collab", "status-collab@example.test")
    await _link(pool, status_active, company, status="active")
    inactive = await _client(pool, "Inactive Collab", "inactive-collab@example.test")
    await _link(pool, inactive, company, status="inactive")
    dated = await _client(pool, "Dated Collab", "dated-collab@example.test")
    await _link(pool, dated, company, status="active", end_date="2026-01-01")
    deleted = await _client(pool, "Deleted Collab", "deleted-collab@example.test", deleted=True)
    await _link(pool, deleted, company, status=None)
    return company


@pytest.mark.asyncio
async def test_collaborator_with_active_link_sees_the_company(pool: asyncpg.Pool) -> None:
    company = await _seed_scope_case(pool)
    for assignee in ("active-collab@example.test", "status-collab@example.test"):
        rows = await _scope(pool, False, [assignee])
        assert company in [r["company_id"] for r in rows]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "assignee",
    [
        "inactive-collab@example.test",  # status 'inactive', no end_date
        "dated-collab@example.test",  # status 'active' but end_date set
    ],
)
async def test_collaborator_with_only_ended_links_is_out_of_scope(
    pool: asyncpg.Pool, assignee: str
) -> None:
    await _seed_scope_case(pool)
    assert await _scope(pool, False, [assignee]) == []


@pytest.mark.asyncio
async def test_deleted_client_never_grants_scope(pool: asyncpg.Pool) -> None:
    await _seed_scope_case(pool)
    assert await _scope(pool, False, ["deleted-collab@example.test"]) == []


@pytest.mark.asyncio
async def test_full_access_sees_every_company(pool: asyncpg.Pool) -> None:
    company = await _seed_scope_case(pool)
    rows = await _scope(pool, True, [])
    assert company in [r["company_id"] for r in rows]


@pytest.mark.asyncio
async def test_dossier_scope_resolver_keeps_admin_and_tax_full_access(
    pool: asyncpg.Pool,
) -> None:
    await pool.execute(
        "INSERT INTO team_members (email, department, active, role)"
        " VALUES ('tax@example.test', 'tax', true, 'Tax Manager')"
    )
    async with pool.acquire() as conn:
        assert await evidence_dossier._resolve_dossier_scope(_ADMIN, conn) == (True, [])
        full_access, _ = await evidence_dossier._resolve_dossier_scope(
            {"email": "tax@example.test", "role": "team"}, conn
        )
        assert full_access is True
        full_access, assignees = await evidence_dossier._resolve_dossier_scope(
            {"email": "collab@example.test", "role": "team"}, conn
        )
        assert full_access is False
        assert assignees == ["collab@example.test"]


@pytest.mark.asyncio
async def test_dossier_body_lists_only_people_with_an_active_link(
    pool: asyncpg.Pool,
) -> None:
    company = await _company(pool, "PT BODY SYNTHETIC")
    active = await _client(pool, "Active Person", "active@example.test")
    await _link(pool, active, company, status=None)
    other_active = await _client(pool, "Other Active Person", "other@example.test")
    await _link(pool, other_active, company, status="active")
    ended = await _client(pool, "Ended Person", "ended@example.test")
    await _link(pool, ended, company, status="inactive")

    rows = await _scope(pool, False, ["active@example.test"])
    assert [r["company_id"] for r in rows] == [company, company]
    assert [r["client_name"] for r in rows] == ["Active Person", "Other Active Person"]
    dossiers = await build_evidence_dossiers(
        pool, current_user={"email": "active@example.test", "role": "team"}, limit=5
    )
    assert [d.company.name for d in dossiers] == ["PT BODY SYNTHETIC"]
    assert [person.name for person in dossiers[0].persons] == [
        "Active Person",
        "Other Active Person",
    ]


@pytest.mark.asyncio
async def test_full_access_still_sees_a_company_whose_links_have_all_ended(
    pool: asyncpg.Pool,
) -> None:
    await pool.execute(
        "INSERT INTO team_members (email, department, active, role)"
        " VALUES ('tax@example.test', 'tax', true, 'Tax Manager')"
    )
    company = await _company(pool, "PT ENDED ONLY SYNTHETIC")
    inactive = await _client(pool, "Inactive Person", "inactive@example.test")
    await _link(pool, inactive, company, status="inactive")
    dated = await _client(pool, "Dated Person", "dated@example.test")
    await _link(pool, dated, company, status="active", end_date="2026-01-01")

    rows = await _scope(pool, True, [])
    assert [r["company_id"] for r in rows] == [company, company]
    assert [r["client_name"] for r in rows] == ["Dated Person", "Inactive Person"]

    for caller in (_ADMIN, {"email": "tax@example.test", "role": "team"}):
        dossiers = await build_evidence_dossiers(pool, current_user=caller, limit=5)
        assert [d.company.name for d in dossiers] == ["PT ENDED ONLY SYNTHETIC"]
        assert [person.name for person in dossiers[0].persons] == [
            "Dated Person",
            "Inactive Person",
        ]


async def _editor_check(
    pool: asyncpg.Pool, company_id: int, user: dict, action: str = "edit"
) -> None:
    async with pool.acquire() as conn:
        await company_router._require_company_editor(conn, company_id, user, action)


@pytest.mark.asyncio
async def test_company_editor_with_active_link_is_admitted(pool: asyncpg.Pool) -> None:
    company = await _company(pool, "PT EDIT SYNTHETIC", created_by="owner@example.test")
    editor = await _client(pool, "Editor Active", "editor-active@example.test")
    await _link(pool, editor, company, status=None)
    await _editor_check(pool, company, {"email": "editor-active@example.test", "role": "team"})


@pytest.mark.asyncio
async def test_company_editor_with_only_ended_link_is_refused(pool: asyncpg.Pool) -> None:
    company = await _company(pool, "PT EDIT SYNTHETIC", created_by="owner@example.test")
    ended = await _client(pool, "Editor Ended", "editor-ended@example.test")
    await _link(pool, ended, company, status="active", end_date="2026-01-01")
    with pytest.raises(HTTPException) as excinfo:
        await _editor_check(pool, company, {"email": "editor-ended@example.test", "role": "team"})
    assert excinfo.value.status_code == 403
    assert excinfo.value.detail == "Not allowed to edit this company"


@pytest.mark.asyncio
async def test_company_editor_error_is_identical_for_non_linked_collaborator(
    pool: asyncpg.Pool,
) -> None:
    company = await _company(pool, "PT EDIT SYNTHETIC", created_by="owner@example.test")
    with pytest.raises(HTTPException) as excinfo:
        await _editor_check(pool, company, {"email": "stranger@example.test", "role": "team"})
    assert excinfo.value.status_code == 403
    assert excinfo.value.detail == "Not allowed to edit this company"


@pytest.mark.asyncio
async def test_company_editor_admin_and_creator_are_admitted(pool: asyncpg.Pool) -> None:
    company = await _company(pool, "PT EDIT SYNTHETIC", created_by="owner@example.test")
    await _editor_check(pool, company, _ADMIN)
    await _editor_check(pool, company, {"email": "owner@example.test", "role": "team"})


def test_scope_sql_reuses_the_one_active_link_predicate() -> None:
    # Outer people list and the scope EXISTS, both from the same imported constant.
    assert _COMPANY_SQL.count(ACTIVE_LINK_SQL) == 2


def test_editor_owners_sql_reuses_the_one_active_link_predicate() -> None:
    assert ACTIVE_LINK_SQL in company_router._COMPANY_OWNERS_SQL
