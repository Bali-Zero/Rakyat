"""Q30 (be-crm-h55 F4, narrowed 2026-12-15) against Postgres: only tax follows Q1.

Synthetic data only (@example.test). Exercises the real scope SQL shared with
``evidence_dossier._COMPANY_SQL`` and the Pydantic serialization of
``GET /api/crm/companies/{id}`` in a disposable schema: Drive file ids stay visible
to every staff caller, while ``tax_record`` and ``/{id}/tax`` follow the Q1 rule.

Skips without a local disposable test database (TEST_DATABASE_URL), same gate as
``test_evidence_dossier_scope_pg.py``.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import date, datetime, timezone
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.crm.company_router import router
from backend.app.utils import client_pools

_SCHEMA_SQL = """
CREATE TABLE companies (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    company_name TEXT NOT NULL,
    company_type TEXT,
    brand_name TEXT,
    kbli_code TEXT,
    kbli_description TEXT,
    nib TEXT,
    npwp_company TEXT,
    akta_pendirian_no TEXT,
    akta_pendirian_date DATE,
    akta_perubahan_no TEXT,
    akta_perubahan_date DATE,
    sk_menhumkam_no TEXT,
    sk_menhumkam_date DATE,
    registered_address TEXT,
    office_address TEXT,
    city TEXT,
    province TEXT,
    postal_code TEXT,
    company_phone TEXT,
    company_email TEXT,
    status TEXT,
    setup_progress INTEGER,
    google_drive_folder_id TEXT,
    custom_fields JSONB,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ,
    created_by TEXT
);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    assigned_to TEXT,
    deleted_at TIMESTAMPTZ
);
CREATE TABLE client_company_links (
    id SERIAL PRIMARY KEY,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    role TEXT,
    is_primary BOOLEAN DEFAULT false,
    ownership_percentage NUMERIC(5, 2),
    shares_count INTEGER,
    start_date DATE,
    status TEXT DEFAULT 'active',
    end_date DATE
);
CREATE TABLE team_members (
    email TEXT, department TEXT, active BOOLEAN, role TEXT
);
CREATE TABLE company_documents (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    company_id INTEGER NOT NULL REFERENCES companies(id),
    document_type TEXT,
    document_subtype TEXT,
    document_number TEXT,
    document_title TEXT,
    issue_date DATE,
    expiry_date DATE,
    status TEXT,
    google_drive_file_id TEXT,
    google_drive_file_url TEXT,
    file_name TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE tax_records (
    id SERIAL PRIMARY KEY,
    uuid UUID DEFAULT gen_random_uuid(),
    entity_type TEXT,
    entity_id INTEGER,
    npwp TEXT,
    npwp_status TEXT,
    tax_center TEXT,
    is_pph21_registered BOOLEAN DEFAULT false,
    is_pph23_registered BOOLEAN DEFAULT false,
    is_pph25_registered BOOLEAN DEFAULT false,
    is_ppn_registered BOOLEAN DEFAULT false,
    is_pph29_registered BOOLEAN DEFAULT false,
    tax_year INTEGER,
    reporting_period TEXT,
    last_filing_date DATE,
    next_filing_date DATE,
    compliance_status TEXT,
    custom_fields JSONB
);
CREATE TABLE tax_documents (
    id SERIAL PRIMARY KEY,
    entity_type TEXT,
    entity_id INTEGER,
    document_type TEXT,
    tax_type TEXT,
    tax_year INTEGER,
    tax_period TEXT,
    document_number TEXT,
    filing_date DATE,
    reported_amount NUMERIC,
    paid_amount NUMERIC,
    status TEXT,
    file_name TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
"""

_ADMIN = {"email": "admin@example.test", "role": "admin"}
_TAX = {"email": "tax@example.test", "role": "Tax Consultant"}
_ASSIGNEE = {"email": "assignee@example.test", "role": "Consultant"}
_OUTSIDER = {"email": "reception@example.test", "role": "Reception"}
_ENDED_STATUS = {"email": "ended.status@example.test", "role": "Consultant"}
_ENDED_DATE = {"email": "ended.date@example.test", "role": "Consultant"}


@pytest_asyncio.fixture
async def pool(monkeypatch) -> AsyncIterator[asyncpg.Pool]:
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    schema = "company_detail_scope_" + uuid4().hex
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


@pytest_asyncio.fixture
async def company_id(pool: asyncpg.Pool) -> int:
    cid = await pool.fetchval(
        "INSERT INTO companies (company_name, company_type, status, nib, created_by)"
        " VALUES ('PT PG DETAIL SYNTHETIC', 'PT PMA', 'active', '9900000000042', 'owner@example.test')"
        " RETURNING id"
    )
    await pool.execute(
        "INSERT INTO team_members (email, department, active, role) VALUES"
        " ('tax@example.test', 'tax', true, 'Tax Manager'),"
        " ('former.tax@example.test', 'tax', false, 'Tax Manager'),"
        " ('reception@example.test', 'office', true, 'Reception')"
    )
    people = [
        ("Assignee Person", "assignee@example.test", None, "active", None),
        ("Ended Status Person", "ended.status@example.test", None, "inactive", None),
        ("Ended Date Person", "ended.date@example.test", None, "active", "2026-06-01"),
        ("Deleted Person", "deleted.person@example.test", "2026-11-01", "active", None),
        ("Other Person", "other@example.test", None, "active", None),
    ]
    for name, assignee, deleted, status, end_date in people:
        client_id = await pool.fetchval(
            "INSERT INTO clients (full_name, assigned_to, deleted_at) VALUES ($1, $2, $3) RETURNING id",
            name,
            assignee,
            datetime.fromisoformat(deleted).replace(tzinfo=timezone.utc) if deleted else None,
        )
        await pool.execute(
            "INSERT INTO client_company_links"
            " (client_id, company_id, role, is_primary, status, end_date)"
            " VALUES ($1, $2, 'Director', true, $3, $4::date)",
            client_id,
            cid,
            status,
            date.fromisoformat(end_date) if end_date else None,
        )
    await pool.execute(
        "INSERT INTO company_documents"
        " (company_id, document_type, document_title, status, google_drive_file_id, file_name)"
        " VALUES ($1, 'npwp', 'Synthetic NPWP', 'active', 'drive-pg-synthetic-42', 'npwp-42.pdf'),"
        " ($1, 'nib', 'Synthetic NIB pending', 'pending', NULL, NULL)",
        cid,
    )
    await pool.execute(
        "INSERT INTO tax_records"
        " (entity_type, entity_id, npwp, npwp_status, tax_center, compliance_status, next_filing_date)"
        " VALUES ('company', $1, '00.000.000.0-000.042', 'active', 'KPP Synthetic', 'compliant', '2026-12-10')",
        cid,
    )
    return cid


def _client_for(pool: asyncpg.Pool, user: dict) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def _without_gated_fields(body: dict) -> dict:
    return {k: v for k, v in body.items() if k != "tax_record"}


@pytest.mark.asyncio
@pytest.mark.parametrize("caller", [_ADMIN, _TAX, _ASSIGNEE], ids=["admin", "tax", "assignee"])
async def test_pg_q1_callers_get_drive_ids_tax_record_and_has_file(
    pool: asyncpg.Pool, company_id: int, caller: dict
) -> None:
    async with _client_for(pool, caller) as tc:
        resp = await tc.get(f"/api/crm/companies/{company_id}")
        tax_resp = await tc.get(f"/api/crm/companies/{company_id}/tax")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["company_name"] == "PT PG DETAIL SYNTHETIC"
    assert len(body["associates"]) == 4
    by_type = {d["document_type"]: d for d in body["documents"]}
    assert by_type["npwp"]["google_drive_file_id"] == "drive-pg-synthetic-42"
    assert by_type["npwp"]["has_file"] is True
    assert by_type["nib"]["google_drive_file_id"] is None
    assert by_type["nib"]["has_file"] is False
    assert body["tax_record"]["npwp"] == "00.000.000.0-000.042"
    assert tax_resp.status_code == 200, tax_resp.text
    assert tax_resp.json()["npwp"] == "00.000.000.0-000.042"


@pytest.mark.asyncio
async def test_pg_pool_peer_of_active_assignee_gets_drive_ids_and_tax_record(
    pool: asyncpg.Pool, company_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        client_pools,
        "_VALIDATED",
        (frozenset({"assignee@example.test", "peer@example.test"}),),
    )
    async with _client_for(pool, {"email": "peer@example.test", "role": "Consultant"}) as tc:
        resp = await tc.get(f"/api/crm/companies/{company_id}")
        tax_resp = await tc.get(f"/api/crm/companies/{company_id}/tax")
    assert resp.status_code == 200, resp.text
    assert resp.json()["tax_record"]["npwp"] == "00.000.000.0-000.042"
    assert {d["google_drive_file_id"] for d in resp.json()["documents"]} == {
        "drive-pg-synthetic-42",
        None,
    }
    assert tax_resp.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "caller",
    [
        _OUTSIDER,
        _ENDED_STATUS,
        _ENDED_DATE,
        {"email": "former.tax@example.test", "role": "Tax Consultant"},
        {"email": "deleted.person@example.test", "role": "Consultant"},
    ],
    ids=["unrelated", "ended-status", "ended-date", "inactive-tax", "deleted-client-assignee"],
)
async def test_pg_callers_outside_q1_get_drive_ids_null_tax_and_accurate_has_file(
    pool: asyncpg.Pool, company_id: int, caller: dict
) -> None:
    async with _client_for(pool, _ADMIN) as tc:
        insider = (await tc.get(f"/api/crm/companies/{company_id}")).json()
    async with _client_for(pool, caller) as tc:
        resp = await tc.get(f"/api/crm/companies/{company_id}")
        tax_resp = await tc.get(f"/api/crm/companies/{company_id}/tax")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_type = {d["document_type"]: d for d in body["documents"]}
    assert by_type["npwp"]["google_drive_file_id"] == "drive-pg-synthetic-42"
    assert by_type["nib"]["google_drive_file_id"] is None
    assert {d["document_type"]: d["has_file"] for d in body["documents"]} == {
        "npwp": True,
        "nib": False,
    }
    assert body["tax_record"] is None
    assert _without_gated_fields(body) == _without_gated_fields(insider)
    assert tax_resp.status_code == 403
    assert tax_resp.json() == {"detail": "Not allowed to view this company's tax record"}


@pytest.mark.asyncio
async def test_pg_assignee_of_another_company_only_cannot_read_this_tax_record(
    pool: asyncpg.Pool, company_id: int
) -> None:
    """The Q1 scope correlates the ACTIVE link to THIS company, not just any company."""
    other_company_id = await pool.fetchval(
        "INSERT INTO companies (company_name, company_type, status, nib, created_by)"
        " VALUES ('PT PG OTHER SYNTHETIC', 'PT PMA', 'active', '9900000000044', 'owner@example.test')"
        " RETURNING id"
    )
    await pool.execute(
        "INSERT INTO tax_records (entity_type, entity_id, npwp, npwp_status)"
        " VALUES ('company', $1, '00.000.000.0-000.044', 'active')",
        other_company_id,
    )
    await pool.execute(
        "INSERT INTO team_members (email, department, active, role)"
        " VALUES ('other.company@example.test', 'operations', true, 'Consultant')"
    )
    other_client_id = await pool.fetchval(
        "INSERT INTO clients (full_name, assigned_to)"
        " VALUES ('Other Company Person', 'other.company@example.test') RETURNING id"
    )
    await pool.execute(
        "INSERT INTO client_company_links (client_id, company_id, role, is_primary, status)"
        " VALUES ($1, $2, 'Director', true, 'active')",
        other_client_id,
        other_company_id,
    )

    caller = {"email": "other.company@example.test", "role": "Consultant"}
    async with _client_for(pool, caller) as tc:
        own_resp = await tc.get(f"/api/crm/companies/{other_company_id}")
        resp = await tc.get(f"/api/crm/companies/{company_id}")
        tax_resp = await tc.get(f"/api/crm/companies/{company_id}/tax")

    assert own_resp.status_code == 200, own_resp.text
    assert own_resp.json()["tax_record"]["npwp"] == "00.000.000.0-000.044"
    assert resp.status_code == 200, resp.text
    assert resp.json()["tax_record"] is None
    assert tax_resp.status_code == 403
    assert tax_resp.json() == {"detail": "Not allowed to view this company's tax record"}


_URL_MATRIX = [
    ("npwp", "drive-pg-url-1", None),
    ("nib", None, "https://drive.example.test/pg-url-2"),
    ("akta_pendirian", "", "https://drive.example.test/pg-url-3"),
    ("sk_decree", None, None),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("caller", [_ADMIN, _OUTSIDER], ids=["insider", "outsider"])
async def test_pg_has_file_counts_a_document_known_by_its_drive_url(
    pool: asyncpg.Pool, caller: dict
) -> None:
    cid = await pool.fetchval(
        "INSERT INTO companies (company_name, company_type, status, nib, created_by)"
        " VALUES ('PT PG URL SYNTHETIC', 'PT PMA', 'active', '9900000000043', 'owner@example.test')"
        " RETURNING id"
    )
    for doc_type, file_id, file_url in _URL_MATRIX:
        await pool.execute(
            "INSERT INTO company_documents"
            " (company_id, document_type, document_title, status,"
            "  google_drive_file_id, google_drive_file_url)"
            " VALUES ($1, $2, $3, 'active', $4, $5)",
            cid,
            doc_type,
            f"Synthetic {doc_type}",
            file_id,
            file_url,
        )
    async with _client_for(pool, caller) as tc:
        resp = await tc.get(f"/api/crm/companies/{cid}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_type = {d["document_type"]: d for d in body["documents"]}
    assert [by_type[t]["has_file"] for t, _, _ in _URL_MATRIX] == [True, True, True, False]
    assert [by_type[t]["google_drive_file_id"] for t, _, _ in _URL_MATRIX] == [
        "drive-pg-url-1",
        None,
        "",
        None,
    ]
    assert all("google_drive_file_url" not in d for d in body["documents"])
