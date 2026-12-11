"""The client profile carries each practice subject once from the real CI schema."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
import pytest_asyncio

from backend.app.routers.crm_enhanced import get_client_profile
from backend.tests.db.conftest import _DEFAULT_DB_URL as _DB_URL

STAFF = "staff.one@example.test"


class _ProfileConnection:
    """Run the production practice SELECT while isolating CI-missing profile columns."""

    def __init__(self, conn, client_id: int):
        self.conn = conn
        self.client_id = client_id

    async def fetchrow(self, _query, *_args):
        return {
            "id": self.client_id,
            "full_name": "Zz Client One",
            "assigned_to": STAFF,
            "created_by": STAFF,
        }

    async def fetch(self, query, *args):
        if "FROM practices p" in query:
            return await self.conn.fetch(query, *args)
        return []


class _Pool:
    def __init__(self, conn, client_id: int):
        self.conn = _ProfileConnection(conn, client_id)

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest_asyncio.fixture
async def profile_db(db_tx):
    """Production has practices.expected_completion_date; the CI-built schema lacks it, so it is added to the
    throwaway database outside the rolled-back transaction."""
    admin = await asyncpg.connect(_DB_URL)
    try:
        await admin.execute(
            "ALTER TABLE practices ADD COLUMN IF NOT EXISTS expected_completion_date DATE"
        )
    finally:
        await admin.close()
    return db_tx


async def _client(conn, name: str) -> int:
    return await conn.fetchval("INSERT INTO clients (full_name) VALUES ($1) RETURNING id", name)


async def _company(conn, name: str) -> int:
    return await conn.fetchval(
        "INSERT INTO companies (company_name) VALUES ($1) RETURNING id", name
    )


async def _type(conn, code: str, name: str, category: str) -> int:
    return await conn.fetchval(
        "INSERT INTO practice_types (code, name, category, currency, active) "
        "VALUES ($1, $2, $3, 'IDR', true) RETURNING id",
        code,
        name,
        category,
    )


async def _practice(conn, client_id: int, type_id: int | None, title: str) -> int:
    return await conn.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, title) "
        "VALUES ($1, $2, 'in_progress', $3) RETURNING id",
        client_id,
        type_id,
        title,
    )


@pytest.mark.asyncio
async def test_guilt_profile_practices_carry_one_subject_without_cross_client_leak(profile_db):
    one = await _client(profile_db, "Zz Client One")
    two = await _client(profile_db, "Zz Client Two")
    company_a = await _company(profile_db, "Zz Company A")
    company_b = await _company(profile_db, "Zz Company B")
    await profile_db.execute(
        "INSERT INTO client_company_links "
        "(client_id, company_id, status, end_date, is_primary) "
        "VALUES ($1, $2, 'active', NULL, true), "
        "($1, $3, 'inactive', $4, false)",
        one,
        company_a,
        company_b,
        date(2026, 11, 30),
    )
    company_type = await _type(profile_db, "zz_profile_company", "Zz Company Work", "company")
    tax_type = await _type(profile_db, "zz_profile_tax", "Zz Tax Work", "tax")
    p1 = await _practice(profile_db, one, company_type, "Zz Practice One")
    p2 = await _practice(profile_db, one, tax_type, "Zz Practice Two")
    p3 = await _practice(profile_db, one, company_type, "Zz Practice Three")
    p4 = await _practice(profile_db, one, None, "Zz Practice Four")
    other = await _practice(profile_db, two, company_type, "Zz Other Client Practice")
    await profile_db.executemany(
        "INSERT INTO practice_subject_company (practice_id, company_id, set_by) "
        "VALUES ($1, $2, $3)",
        [
            (p1, company_a, STAFF),
            (p2, company_b, STAFF),
            (other, company_a, STAFF),
        ],
    )
    before = await profile_db.fetchval("SELECT count(*) FROM practices WHERE client_id = $1", one)

    with patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()):
        profile = await get_client_profile(
            client_id=one,
            pool=_Pool(profile_db, one),
            current_user={"email": STAFF, "role": "admin"},
        )

    rows = {row["id"]: row for row in profile["practices"]}
    assert before == 4 and len(profile["practices"]) == before
    assert set(rows) == {p1, p2, p3, p4}
    assert (
        rows[p1]["subject_company_id"],
        rows[p1]["subject_company_name"],
        rows[p1]["practice_category"],
    ) == (company_a, "Zz Company A", "company")
    assert (
        rows[p2]["subject_company_id"],
        rows[p2]["subject_company_name"],
        rows[p2]["practice_category"],
    ) == (company_b, "Zz Company B", "tax")
    assert rows[p3]["subject_company_id"] is None
    assert rows[p3]["practice_category"] == "company"
    assert rows[p4]["subject_company_id"] is None
    assert rows[p4]["subject_company_name"] is None
    assert rows[p4]["practice_category"] is None
