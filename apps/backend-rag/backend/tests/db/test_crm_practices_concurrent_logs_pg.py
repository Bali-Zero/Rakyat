"""be-crm-3b on the real table: a practice PATCH must not erase another PATCH's log rows.

update_practice used to read metadata before its transaction and write the WHOLE
column from that read (PPh, discount_log): a second PATCH committing in between
lost its price_log/discount_log/pph rows. Here the second PATCH runs to commit on
a second real connection, fired by a hook on the first PATCH's early (unlocked)
read. Same fixtures as test_crm_practices_price_after_invoice_pg. Synthetic data
only; per-test schema dropped at teardown.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.core.database import init_asyncpg_connection
from backend.app.routers import crm_practices
from backend.app.routers.crm_practices import PracticeUpdate
from backend.db.migration_base import split_migration_sql
from backend.tests.db.query_counter import CountingConnection
from backend.tests.db.test_invoice_company_production_shape_pg import _SCHEMA_SQL

MIGRATION_356 = (
    Path(__file__).resolve().parents[2] / "db/migrations_v2/356_practices_invoice_company.sql"
)
ADMIN = {"email": "synthetic.admin@example.invalid", "role": "admin"}
STAFF = {"email": "synthetic.consultant@example.invalid", "role": "consultant"}
TAX = {"email": "synthetic.taxlead@example.invalid", "role": "tax lead"}
PPH_23 = {"type": "PPH23", "rate_percent": 2.0}


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch):
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    local_test_db = (
        bool(dsn) and url.hostname in {"localhost", "127.0.0.1", "::1"} and ("test" in url.path)
    )
    if not local_test_db:
        pytest.skip("Requires a local test database")
    schema = "concurrent_logs_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn,
            min_size=2,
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
        for who in (STAFF, ADMIN, TAX):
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


async def owned_waiting_practice(pool: asyncpg.Pool, owner: dict = STAFF) -> int:
    person = await pool.fetchval(
        "INSERT INTO clients (full_name, email, assigned_to)"
        " VALUES ('Synthetic Person','p@example.invalid',$1) RETURNING id",
        owner["email"],
    )
    return await pool.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, practice_type_code, status,
               assigned_to, created_by, quoted_price)
           SELECT $1, id, code, 'waiting_documents', $2, $2, 1000000 FROM practice_types
           WHERE code = 'ext_b1_voa'
           RETURNING id""",
        person,
        owner["email"],
    )


async def patch(pool: Any, practice_id: int, *, user: dict = STAFF, **fields: Any):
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


class _HookedPool:
    """Pool facade: the acquired connection runs ``effect`` (a second PATCH that
    commits on a second real connection) right after the route's early read and
    before its transaction starts, or after the first read that contains ``after``."""

    def __init__(self, real_pool: asyncpg.Pool, effect: Any, after: str = "client_lead") -> None:
        self._real_pool = real_pool
        self._effect = effect
        self._after = after

    def acquire(self) -> Any:
        return _HookedAcquire(self._real_pool, self._effect, self._after)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real_pool, name)


class _HookedAcquire:
    def __init__(self, real_pool: asyncpg.Pool, effect: Any, after: str) -> None:
        self._real_pool = real_pool
        self._effect = effect
        self._after = after

    async def __aenter__(self) -> Any:
        self._cm = self._real_pool.acquire()
        conn = await self._cm.__aenter__()
        return _HookedConn(conn, self._real_pool, self._effect, self._after)

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        return await self._cm.__aexit__(exc_type, exc, tb)


class _HookedConn:
    def __init__(self, conn: Any, real_pool: asyncpg.Pool, effect: Any, after: str) -> None:
        self._conn = conn
        self._real_pool = real_pool
        self._effect = effect
        self._after = after
        self._fired = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    async def fetchrow(self, sql: str, *args: Any, **kwargs: Any):
        row = await self._conn.fetchrow(sql, *args, **kwargs)
        if not self._fired and "FROM practices" in sql and self._after in sql:
            self._fired = True
            await self._effect(self._real_pool)
        return row


class _CountingPool:
    """Pool facade counting every statement the route issues on the connection."""

    def __init__(self, real_pool: asyncpg.Pool) -> None:
        self._real_pool = real_pool
        self.queries: list[str] = []

    def acquire(self) -> Any:
        return _CountingAcquire(self)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real_pool, name)


class _CountingAcquire:
    def __init__(self, facade: _CountingPool) -> None:
        self._facade = facade

    async def __aenter__(self) -> CountingConnection:
        self._cm = self._facade._real_pool.acquire()
        conn = await self._cm.__aenter__()
        self._counting = CountingConnection(conn)
        return self._counting

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
        self._facade.queries.extend(sql for _kind, sql in self._counting.queries)
        return await self._cm.__aexit__(exc_type, exc, tb)


# (a) a discount PATCH over a committed price_log row keeps both logs.


@pytest.mark.asyncio
async def test_discount_patch_keeps_the_price_log_committed_in_between(pool: asyncpg.Pool) -> None:
    practice_id = await owned_waiting_practice(pool)

    async def second_patch(real_pool: asyncpg.Pool) -> None:
        await patch(real_pool, practice_id, quoted_price=Decimal("1200000"))

    out = await patch(
        _HookedPool(pool, second_patch),
        practice_id,
        discount_amount=Decimal("100000"),
        discount_reason="synthetic discount",
    )

    meta = await _metadata(pool, practice_id)
    assert [entry["field"] for entry in meta["price_log"]] == [
        "quoted_price",  # the second PATCH's row, not erased
        "discount_amount",
        "discount_reason",
    ]
    assert len(meta["discount_log"]) == 1
    assert Decimal(meta["discount_log"][0]["amount"]) == Decimal("100000")
    assert out["metadata"] == meta


# (b) a PPh PATCH over a committed discount_log row keeps both, and does not
# bring back the pph the other PATCH cleared.


@pytest.mark.asyncio
async def test_pph_patch_keeps_the_discount_log_and_the_other_patchs_clear(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_waiting_practice(pool, owner=TAX)
    await pool.execute(
        "UPDATE practices SET metadata = $1 WHERE id = $2",
        {"pph": PPH_23},
        practice_id,
    )

    async def second_patch(real_pool: asyncpg.Pool) -> None:
        # the tax lead clears the PPh and logs a discount; this commits first
        await patch(
            real_pool,
            practice_id,
            user=TAX,
            pph=None,
            discount_amount=Decimal("50000"),
            discount_reason="synthetic other discount",
        )

    out = await patch(_HookedPool(pool, second_patch), practice_id, user=ADMIN, pph=None)

    meta = await _metadata(pool, practice_id)
    assert len(meta["discount_log"]) == 1  # the other PATCH's row survived
    assert "pph" not in meta  # the other PATCH's clear is not brought back
    (entry,) = meta["pph_log"]  # only the other PATCH's clear, no phantom duplicate
    assert entry["event"] == "clear"
    assert entry["changed_by"] == TAX["email"]
    assert out["metadata"] == meta


# (c) discount over discount: two entries, the second with the first one's
# amount as previous_amount.


@pytest.mark.asyncio
async def test_discount_over_discount_reads_the_previous_amount_from_the_locked_row(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_waiting_practice(pool)

    async def second_patch(real_pool: asyncpg.Pool) -> None:
        await patch(
            real_pool,
            practice_id,
            discount_amount=Decimal("150000"),
            discount_reason="synthetic first discount",
        )

    await patch(
        _HookedPool(pool, second_patch),
        practice_id,
        discount_amount=Decimal("200000"),
        discount_reason="synthetic second discount",
    )

    meta = await _metadata(pool, practice_id)
    log = meta["discount_log"]
    assert len(log) == 2
    assert Decimal(log[0]["amount"]) == Decimal("150000")
    assert Decimal(log[1]["amount"]) == Decimal("200000")
    assert Decimal(log[1]["previous_amount"]) == Decimal("150000")
    assert await pool.fetchval(
        "SELECT discount_amount FROM practices WHERE id = $1", practice_id
    ) == Decimal("200000")


# (d) PPh and discount in the same PATCH write both logs.


@pytest.mark.asyncio
async def test_pph_and_discount_in_the_same_patch_write_both_logs(pool: asyncpg.Pool) -> None:
    practice_id = await owned_waiting_practice(pool)

    out = await patch(
        pool,
        practice_id,
        user=ADMIN,
        pph={"type": "PPH23", "rate_percent": 2},
        discount_amount=Decimal("100000"),
        discount_reason="synthetic discount",
    )

    meta = await _metadata(pool, practice_id)
    assert meta["pph"] == PPH_23
    (pph_entry,) = meta["pph_log"]
    assert pph_entry["previous"] is None
    assert pph_entry["value"] == PPH_23
    (discount_entry,) = meta["discount_log"]
    assert Decimal(discount_entry["amount"]) == Decimal("100000")
    assert [entry["field"] for entry in meta["price_log"]] == [
        "discount_amount",
        "discount_reason",
    ]
    assert out["metadata"] == meta


# The row stays locked from that read to the write: nobody can commit in between.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fields",
    [
        {"pph": {"type": "PPH23", "rate_percent": 2}},
        {"discount_amount": Decimal("100000"), "discount_reason": "synthetic discount"},
    ],
    ids=["pph", "discount"],
)
async def test_the_row_is_locked_between_the_metadata_read_and_the_write(
    pool: asyncpg.Pool, fields: dict[str, Any]
) -> None:
    practice_id = await owned_waiting_practice(pool, owner=TAX)
    refused: list[bool] = []

    async def try_to_take_the_row(real_pool: asyncpg.Pool) -> None:
        async with real_pool.acquire() as other, other.transaction():
            with pytest.raises(asyncpg.LockNotAvailableError):
                await other.fetchval(
                    "SELECT id FROM practices WHERE id = $1 FOR UPDATE NOWAIT", practice_id
                )
            refused.append(True)

    await patch(
        _HookedPool(pool, try_to_take_the_row, after="SELECT metadata, discount_amount"),
        practice_id,
        user=TAX,
        **fields,
    )
    assert refused == [True]


# (e) innocence: a PATCH that touches none of them issues no extra lock.


@pytest.mark.asyncio
async def test_a_patch_that_touches_none_of_the_logs_takes_no_row_lock(
    pool: asyncpg.Pool,
) -> None:
    practice_id = await owned_waiting_practice(pool)
    counting = _CountingPool(pool)

    await patch(counting, practice_id, notes="synthetic note")

    assert not any("FOR UPDATE" in sql for sql in counting.queries)
    assert not any("metadata" in sql for sql in counting.queries if "UPDATE practices" in sql)
    # early read, set_config, the UPDATE ... RETURNING, the status history, activity_log
    assert len(counting.queries) == 5
