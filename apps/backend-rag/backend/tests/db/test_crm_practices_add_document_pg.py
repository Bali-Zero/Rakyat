"""Real PostgreSQL: adding a document to a practice (be-crm-5) and the documents guard of PATCH.

Synthetic data only. One pool has the production jsonb codec (init_asyncpg_connection), one has
none: the stored value must be a jsonb ARRAY on both, never a jsonb string scalar.
"""

import asyncio
import json
import os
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
STAFF = {"email": " Synthetic.Consultant@Example.INVALID", "role": "consultant"}
STAFF_ADDRESS = "synthetic.consultant@example.invalid"
COLLEAGUE = "synthetic.colleague@example.invalid"
INVOICE_OBJECT = {"invoice": {"number": "INV-SYNTH-0001", "total_idr": 1000000, "lines": [1, 2]}}


async def _make_pool(monkeypatch: pytest.MonkeyPatch, *, codec: bool):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_db = (
        bool(dsn) and url.hostname in {"localhost", "127.0.0.1", "::1"} and ("test" in url.path)
    )
    expected_system = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    disposable = bool(expected_system) and "universal_db_test" in url.path
    if not (local_test_db or disposable):
        pytest.skip("Requires a local test database or the mandate-owned disposable PostgreSQL")
    schema = "add_document_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    if disposable:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected_system}:
            pytest.fail("Refusing a database outside this disposable test cluster")
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = await asyncpg.create_pool(
        dsn,
        min_size=1,
        max_size=4,
        server_settings={"search_path": schema},
        init=init_asyncpg_connection if codec else None,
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
            who["email"].strip().lower(),
            who["role"],
        )
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
    monkeypatch.setattr(crm_practices, "invalidate_cache", AsyncMock(return_value=0))
    monkeypatch.setattr(crm_practices, "spawn", MagicMock())
    return db, admin, schema


async def _drop(db, admin, schema) -> None:
    await db.close()
    await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
    await admin.close()


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    """The production pool: jsonb codec on."""
    db, admin, schema = await _make_pool(monkeypatch, codec=True)
    try:
        yield db
    finally:
        await _drop(db, admin, schema)


@pytest_asyncio.fixture(params=["codec", "no_codec"])
async def either_pool(request, monkeypatch: pytest.MonkeyPatch):
    """The same test on the production pool and on a pool WITHOUT the jsonb codec."""
    db, admin, schema = await _make_pool(monkeypatch, codec=request.param == "codec")
    try:
        yield db
    finally:
        await _drop(db, admin, schema)


async def new_practice(db: asyncpg.Pool, documents_sql: str = "'[]'::jsonb") -> int:
    person = await db.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to)"
        " VALUES ('Synthetic Person','p@example.invalid',$1) RETURNING id",
        STAFF_ADDRESS,
    )
    return await db.fetchval(
        f"""INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price, documents)
           SELECT $1, id, code, 'on_process', $2, $2, 1000000, {documents_sql}
           FROM practice_types WHERE code = 'ext_b1_voa'
           RETURNING id""",
        person,
        STAFF_ADDRESS,
    )


async def add(db, practice_id, n: int = 1, user=STAFF, uploaded_by=COLLEAGUE):
    return await crm_practices.add_document_to_practice(
        request=None,
        practice_id=practice_id,
        document_name=f"Synthetic file {n}",
        drive_file_id=f"drive-file-id-{n:04d}",
        uploaded_by=uploaded_by,
        db_pool=db,
        current_user=user,
    )


async def snapshot(db, practice_id):
    row = await db.fetchrow(
        "SELECT documents::text AS text, jsonb_typeof(documents) AS kind, updated_at"
        " FROM practices WHERE id = $1",
        practice_id,
    )
    return row["text"], row["kind"], row["updated_at"]


async def patch(db, practice_id, user=STAFF, **fields):
    return await crm_practices.update_practice(
        request=None,
        practice_id=practice_id,
        updates=PracticeUpdate(**fields),
        db_pool=db,
        current_user=user,
    )


@pytest.mark.asyncio
async def test_two_concurrent_adds_both_survive_as_a_jsonb_array(either_pool) -> None:
    db = either_pool
    practice_id = await new_practice(db)
    await asyncio.gather(add(db, practice_id, 1), add(db, practice_id, 2))
    row = await db.fetchrow(
        "SELECT jsonb_typeof(documents) AS kind, jsonb_array_length(documents) AS n,"
        " (SELECT array_agg(e->>'drive_file_id' ORDER BY e->>'drive_file_id')"
        "  FROM jsonb_array_elements(documents) e) AS ids FROM practices WHERE id = $1",
        practice_id,
    )
    assert row["kind"] == "array"  # never a jsonb string scalar (the double-encoding trap)
    assert row["n"] == 2
    assert row["ids"] == ["drive-file-id-0001", "drive-file-id-0002"]


@pytest.mark.asyncio
async def test_the_stored_uploaded_by_is_the_session_address(either_pool) -> None:
    db = either_pool
    practice_id = await new_practice(db)
    out = await add(db, practice_id, 1, uploaded_by=COLLEAGUE)
    assert out["document"]["uploaded_by"] == STAFF_ADDRESS
    stored = await db.fetchval(
        "SELECT documents->0->>'uploaded_by' FROM practices WHERE id = $1", practice_id
    )
    assert stored == STAFF_ADDRESS
    await add(db, practice_id, 2)
    assert (
        await db.fetchval(
            "SELECT jsonb_array_length(documents) FROM practices WHERE id = $1", practice_id
        )
        == 2
    )


@pytest.mark.asyncio
async def test_adding_to_the_invoice_object_is_409_and_leaves_the_row_byte_identical(
    either_pool,
) -> None:
    db = either_pool
    practice_id = await new_practice(db, f"'{json.dumps(INVOICE_OBJECT)}'::jsonb")
    before = await snapshot(db, practice_id)
    assert before[1] == "object"
    with pytest.raises(HTTPException) as caught:
        await add(db, practice_id)
    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "documents_hold_invoice_record"
    assert await snapshot(db, practice_id) == before  # text, kind and updated_at


@pytest.mark.asyncio
async def test_a_non_owner_is_403_and_the_row_is_untouched(pool) -> None:
    practice_id = await new_practice(pool)
    before = await snapshot(pool, practice_id)
    stranger = {"email": "synthetic.stranger@example.invalid", "role": "consultant"}
    with pytest.raises(HTTPException) as caught:
        await add(pool, practice_id, user=stranger)
    assert caught.value.status_code == 403
    assert await snapshot(pool, practice_id) == before


@pytest.mark.asyncio
async def test_patch_with_documents_on_the_invoice_object_is_409_and_byte_identical(pool) -> None:
    practice_id = await new_practice(pool, f"'{json.dumps(INVOICE_OBJECT)}'::jsonb")
    before = await snapshot(pool, practice_id)
    with pytest.raises(HTTPException) as caught:
        await patch(pool, practice_id, documents=[{"name": "Synthetic", "status": "received"}])
    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "documents_hold_invoice_record"
    assert await snapshot(pool, practice_id) == before


@pytest.mark.asyncio
async def test_patch_with_documents_on_a_list_is_as_today(pool) -> None:
    practice_id = await new_practice(pool)
    new_list = [{"name": "Synthetic", "drive_file_id": "drive-file-id-0009"}]
    await patch(pool, practice_id, documents=new_list)
    text, kind, _ = await snapshot(pool, practice_id)
    assert kind == "array" and json.loads(text) == new_list


@pytest.mark.asyncio
async def test_a_patch_without_documents_on_an_invoiced_practice_is_as_today(pool) -> None:
    practice_id = await new_practice(pool, f"'{json.dumps(INVOICE_OBJECT)}'::jsonb")
    before_text, before_kind, _ = await snapshot(pool, practice_id)
    await patch(pool, practice_id, priority="high", notes="synthetic note")
    after_text, after_kind, _ = await snapshot(pool, practice_id)
    assert (after_text, after_kind) == (before_text, before_kind)
    assert await pool.fetchval("SELECT priority FROM practices WHERE id = $1", practice_id) == (
        "high"
    )


@pytest.mark.asyncio
async def test_an_add_waits_for_the_row_lock_and_then_appends_to_what_the_holder_wrote(
    pool,
) -> None:
    """The add reads the row FOR UPDATE: a concurrent writer that holds the row is waited for."""
    practice_id = await new_practice(pool)
    async with pool.acquire() as holder:
        async with holder.transaction():
            await holder.fetchval("SELECT 1 FROM practices WHERE id = $1 FOR UPDATE", practice_id)
            adding = asyncio.ensure_future(add(pool, practice_id, 2))
            await asyncio.sleep(0.5)
            assert not adding.done(), "the add did not wait for the row lock"
            await holder.execute(
                "UPDATE practices SET documents = $1::text::jsonb WHERE id = $2",
                json.dumps([{"name": "Held", "drive_file_id": "drive-file-id-0001"}]),
                practice_id,
            )
        out = await asyncio.wait_for(adding, timeout=10)
    assert out["total_documents"] == 2
    ids = await pool.fetchval(
        "SELECT array_agg(e->>'drive_file_id' ORDER BY ord)"
        " FROM practices, jsonb_array_elements(documents) WITH ORDINALITY AS t(e, ord)"
        " WHERE id = $1",
        practice_id,
    )
    assert ids == ["drive-file-id-0001", "drive-file-id-0002"]
