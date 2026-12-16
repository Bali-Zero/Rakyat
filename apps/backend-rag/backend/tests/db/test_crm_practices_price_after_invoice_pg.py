"""Q22 on the real table: from "sending invoice" onward a non-admin's price PATCH is
refused with nothing written; an admin's correction applies and lands exactly one
metadata.price_log row per changed field. Same fixtures as the completed-anchor PG test.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import HTTPException

from backend.app.core.database import init_asyncpg_connection
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeUpdate
from backend.db.migration_base import split_migration_sql
from backend.tests.db.test_invoice_company_production_shape_pg import _SCHEMA_SQL

MIGRATION_356 = (
    Path(__file__).resolve().parents[2] / "db/migrations_v2/356_practices_invoice_company.sql"
)
ADMIN = {"email": "synthetic.admin@example.invalid", "role": "admin"}
STAFF = {"email": "synthetic.consultant@example.invalid", "role": "consultant"}


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    """A per-test schema on TEST_DATABASE_URL: the CI shard's local database or,
    when present, the mandate-owned disposable cluster pgrun.sh provides."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_db = (
        bool(dsn) and url.hostname in {"localhost", "127.0.0.1", "::1"} and ("test" in url.path)
    )
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    disposable = bool(expected_system) and "universal_db_test" in url.path
    if not (local_test_db or disposable):
        pytest.skip("Requires a local test database or the mandate-owned disposable PostgreSQL")
    schema = "price_after_invoice_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    if disposable:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
            pytest.fail("Refusing a database outside this disposable test cluster")
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection,  # the production jsonb codec: a dict in, a dict out
        )
        await db.execute(_SCHEMA_SQL)
        up, _ = split_migration_sql(MIGRATION_356.read_text(encoding="utf-8"))
        await db.execute(up.replace("public", schema))
        await db.execute(
            "INSERT INTO practice_types (code, name, category, base_price)"
            " VALUES ('ext_b1_voa','Extension','visa_extension',1000000)"
        )
        for who in (STAFF, ADMIN):
            await db.execute(
                "INSERT INTO team_members (email, active, role) VALUES ($1, true, $2)",
                who["email"],
                who["role"],
            )
        monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
        monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest.fixture(autouse=True)
def quiet_background(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crm_practices, "spawn", MagicMock())


async def owned_on_process_practice(pool: asyncpg.Pool) -> int:
    person = await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to)"
        " VALUES ('Synthetic Person','p@example.invalid',$1) RETURNING id",
        STAFF["email"],
    )
    return await pool.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price)
           SELECT $1, id, code, 'on_process', $2, $2, 1000000 FROM practice_types
           WHERE code = 'ext_b1_voa'
           RETURNING id""",
        person,
        STAFF["email"],
    )


async def patch(pool: asyncpg.Pool, practice_id: int, *, user: dict = STAFF, **fields):
    return await crm_practices.update_practice(
        request=None,
        practice_id=practice_id,
        updates=PracticeUpdate(**fields),
        db_pool=pool,
        current_user=user,
    )


async def _metadata(pool: asyncpg.Pool, practice_id: int) -> dict:
    raw = await pool.fetchval("SELECT metadata FROM practices WHERE id = $1", practice_id)
    if isinstance(raw, str):
        return json.loads(raw)
    return raw or {}


@pytest.mark.asyncio
async def test_from_invoice_onward_only_admin_changes_a_price_and_every_change_is_logged(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_on_process_practice(pool)

    # the owner/assignee (not an admin) is refused; nothing on the row moves
    with pytest.raises(HTTPException) as caught:
        await patch(pool, practice_id, quoted_price=Decimal("1200000"))
    assert caught.value.status_code == 403
    assert "admin" in caught.value.detail
    assert await pool.fetchval("SELECT quoted_price FROM practices WHERE id = $1", practice_id) == (
        Decimal("1000000")
    )
    assert not (await _metadata(pool, practice_id)).get("price_log")

    # an admin corrects the price: one price_log row, with old value, actor and status
    await patch(pool, practice_id, user=ADMIN, quoted_price=Decimal("1200000"))
    assert await pool.fetchval("SELECT quoted_price FROM practices WHERE id = $1", practice_id) == (
        Decimal("1200000")
    )
    log = (await _metadata(pool, practice_id)).get("price_log")
    assert log is not None and len(log) == 1
    entry = log[0]
    assert entry["field"] == "quoted_price"
    # amounts are stored as strings, exactly like discount_log; NUMERIC may decode
    # with an exponent, so compare as Decimal
    assert Decimal(entry["previous"]) == Decimal("1000000")
    assert Decimal(entry["value"]) == Decimal("1200000")
    assert entry["changed_by"] == ADMIN["email"]
    assert entry["changed_at"]
    assert entry["status_at_change"] == "on_process"


@pytest.mark.asyncio
async def test_price_and_discount_together_keep_both_logs_and_a_second_change_appends(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_on_process_practice(pool)
    await pool.execute(
        "UPDATE practices SET metadata = $1 WHERE id = $2",
        {"source": "synthetic", "nested": {"keep": True}},
        practice_id,
    )

    out = await patch(
        pool,
        practice_id,
        user=ADMIN,
        quoted_price=Decimal("1200000"),
        discount_amount=Decimal("100000"),
        discount_reason="synthetic discount",
    )
    types = await pool.fetchrow(
        "SELECT jsonb_typeof(metadata) AS meta,"
        " jsonb_typeof(metadata->'price_log') AS price_log,"
        " jsonb_typeof(metadata->'discount_log') AS discount_log"
        " FROM practices WHERE id = $1",
        practice_id,
    )
    assert dict(types) == {"meta": "object", "price_log": "array", "discount_log": "array"}

    meta = await _metadata(pool, practice_id)
    assert meta["source"] == "synthetic"
    assert meta["nested"] == {"keep": True}
    assert isinstance(meta["price_log"], list) and len(meta["price_log"]) == 3
    assert all(isinstance(e, dict) for e in meta["price_log"])
    assert [e["field"] for e in meta["price_log"]] == [
        "quoted_price",
        "discount_amount",
        "discount_reason",
    ]
    assert isinstance(meta["discount_log"], list) and len(meta["discount_log"]) == 1
    assert isinstance(meta["discount_log"][0], dict)
    assert Decimal(meta["discount_log"][0]["amount"]) == Decimal("100000")
    assert out["metadata"]["price_log"] == meta["price_log"]
    assert out["metadata"]["discount_log"] == meta["discount_log"]

    await patch(pool, practice_id, user=ADMIN, quoted_price=Decimal("1300000"))
    again = await _metadata(pool, practice_id)
    assert again["source"] == "synthetic"
    assert again["nested"] == {"keep": True}
    assert isinstance(again["price_log"], list) and len(again["price_log"]) == 4
    assert again["price_log"][-1]["field"] == "quoted_price"
    assert Decimal(again["price_log"][-1]["previous"]) == Decimal("1200000")
    assert Decimal(again["price_log"][-1]["value"]) == Decimal("1300000")
    assert again["discount_log"] == meta["discount_log"]


@pytest.mark.asyncio
async def test_a_failing_price_log_append_rolls_back_the_price_change(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_on_process_practice(pool)
    await pool.execute(
        "ALTER TABLE practices ADD CONSTRAINT reject_price_log"
        " CHECK (metadata->'price_log' IS NULL)"
    )

    with pytest.raises(HTTPException) as caught:
        await patch(pool, practice_id, user=ADMIN, quoted_price=Decimal("1200000"))
    assert caught.value.status_code == 400
    assert await pool.fetchval("SELECT quoted_price FROM practices WHERE id = $1", practice_id) == (
        Decimal("1000000")
    )
    assert "price_log" not in (await _metadata(pool, practice_id))
    assert (
        await pool.fetchval("SELECT count(*) FROM activity_log WHERE entity_id = $1", practice_id)
        == 0
    )
