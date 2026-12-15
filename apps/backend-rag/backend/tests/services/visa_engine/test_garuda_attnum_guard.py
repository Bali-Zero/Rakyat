"""be-visa-18: the retention fixtures must not silently burn ``garuda_voa_checks``
columns.

``unwind_garuda_voa_retention_fk`` / ``restore_garuda_voa_retention_fk`` (conftest.py)
roll migration 281 back and forward, and PostgreSQL never reuses the attnum of a
dropped column (hard cap: 1600). On main every ``evaluate_schema`` / ``shadow_schema`` /
``shadow_evidence_schema`` lifecycle adds five columns twice (setup + teardown): +10
attnums, so a persistent test database dies after ~157 setups. CI never notices (fresh
database per worker). The guard below turns that into a clear failure well before the cap.
"""

from __future__ import annotations

import asyncio

import pytest
from _pytest.outcomes import Failed

from backend.tests.services.visa_engine.conftest import (
    _GARUDA_281_POLICY_FKS,
    _GARUDA_VOA_281_CHECK_COLUMNS,
    _garuda_281_policy_fk_present,
    _garuda_voa_281_check_state,
    require_garuda_voa_checks_attnum_budget,
    restore_garuda_voa_retention_fk,
)


class _FakeConn:
    """Answers the single ``pg_attribute`` probe the guard issues."""

    def __init__(self, max_attnum: int, dropped: int) -> None:
        self._row = {"max_attnum": max_attnum, "dropped": dropped}
        self.queries: list[str] = []

    async def fetchrow(self, query: str, *args):
        self.queries.append(query)
        return self._row


def test_guard_fails_loudly_above_the_budget() -> None:
    conn = _FakeConn(max_attnum=1550, dropped=1530)
    with pytest.raises(Failed) as excinfo:
        asyncio.run(require_garuda_voa_checks_attnum_budget(conn))
    message = str(excinfo.value)
    assert "garuda_voa_checks" in message
    assert "1550" in message
    assert "Recreate the TEST database" in message
    assert "do not drop the shared table" in message
    assert len(conn.queries) == 1
    assert "pg_attribute" in conn.queries[0]


def test_guard_passes_a_healthy_table() -> None:
    asyncio.run(require_garuda_voa_checks_attnum_budget(_FakeConn(max_attnum=100, dropped=0)))


def test_guard_boundary_is_exclusive_and_absent_table_passes() -> None:
    asyncio.run(require_garuda_voa_checks_attnum_budget(_FakeConn(max_attnum=1500, dropped=0)))
    with pytest.raises(Failed):
        asyncio.run(require_garuda_voa_checks_attnum_budget(_FakeConn(max_attnum=1501, dropped=0)))

    class _NoRow(_FakeConn):
        async def fetchrow(self, query: str, *args):
            return None

    asyncio.run(require_garuda_voa_checks_attnum_budget(_NoRow(0, 0)))


async def _max_attnum(conn) -> int:
    return int(
        await conn.fetchval(
            "SELECT COALESCE(max(attnum), 0) FROM pg_attribute "
            "WHERE attrelid = to_regclass('public.garuda_voa_checks') AND attnum > 0"
        )
    )


@pytest.mark.integration
@pytest.mark.database
async def test_restore_is_a_no_op_that_burns_no_attnum_when_281_is_complete(db_pool) -> None:
    """Rule 3: with the five columns and the FK already in place, restore replays
    nothing, so the attnum high-water mark does not move. (On main the restore
    keyed on the ``retention_policy_id`` marker alone; the replay path is the
    only one that burns.)"""
    async with db_pool.acquire() as conn:
        state = await _garuda_voa_281_check_state(conn)
        if state == "absent":
            pytest.skip("migration 281 is not applied on this test database")
        assert state == "complete", (
            f"migration 281 is only partly applied on the test database; "
            f"expected {_GARUDA_VOA_281_CHECK_COLUMNS} plus the retention_policy_id FK"
        )
        before = await _max_attnum(conn)
        await restore_garuda_voa_retention_fk(conn)
        assert await _max_attnum(conn) - before == 0


async def _garuda_281_catalog_snapshot(conn) -> dict[str, list]:
    """Everything of 281 that a detach/reattach cycle could lose or alter, read from
    the catalog: triggers, function bodies, the purge index, policy_scope and the
    constraints (name, validity, definition) of the three tables, FKs included."""
    tables = (
        "public.garuda_voa_checks",
        "public.garuda_voa_check_legal_hold_events",
        "public.visa_decision_retention_policies",
    )
    triggers = await conn.fetch(
        "SELECT tgrelid::regclass::text AS tbl, tgname, tgenabled, pg_get_triggerdef(oid) AS def "
        "FROM pg_trigger WHERE NOT tgisinternal AND tgrelid = ANY ($1::regclass[]) "
        "ORDER BY 1, 2",
        list(tables),
    )
    functions = await conn.fetch(
        "SELECT p.oid::regprocedure::text AS sig, md5(p.prosrc) AS body FROM pg_proc p "
        "JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' "
        "AND (p.proname LIKE '%garuda%' "
        "OR p.proname = 'guard_visa_decision_retention_policy_mutation') ORDER BY 1"
    )
    indexes = await conn.fetch(
        "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
        "AND tablename = ANY ($1::text[]) ORDER BY 1",
        [t.split(".")[1] for t in tables],
    )
    constraints = await conn.fetch(
        "SELECT conrelid::regclass::text AS tbl, conname, convalidated, "
        "pg_get_constraintdef(oid) AS def FROM pg_constraint "
        "WHERE conrelid = ANY ($1::regclass[]) ORDER BY 1, 2",
        list(tables),
    )
    columns = await conn.fetch(
        "SELECT table_name, column_name, data_type, is_nullable, column_default "
        "FROM information_schema.columns WHERE table_schema = 'public' "
        "AND table_name = ANY ($1::text[]) ORDER BY 1, 2",
        [t.split(".")[1] for t in tables],
    )
    return {
        name: [tuple(row) for row in rows]
        for name, rows in (
            ("triggers", triggers),
            ("functions", functions),
            ("indexes", indexes),
            ("constraints", constraints),
            ("columns", columns),
        )
    }


@pytest.mark.integration
@pytest.mark.database
async def test_one_evaluate_schema_lifecycle_burns_no_attnum_and_keeps_281_whole(
    db_pool, visa_schema
) -> None:
    """be-visa-18: setup + teardown of ``evaluate_schema`` used to roll 281 back and
    forward twice (+10 attnums on garuda_voa_checks, never reclaimed). The fixture now
    detaches 281 without dropping its columns: the high-water mark must not move and
    the catalog of 281 must come back identical.

    ``visa_schema`` is requested as a real fixture (``evaluate_schema`` depends on it,
    and its teardown drops visa_rule_packs AFTER this body), then ``evaluate_schema``'s
    own generator is driven through one full setup + teardown with its real dependencies."""
    from backend.tests.services.visa_engine import test_evaluate_endpoint as module

    async with db_pool.acquire() as conn:
        if await _garuda_voa_281_check_state(conn) == "absent":
            pytest.skip("migration 281 is not applied on this test database")
        before = await _max_attnum(conn)
        snapshot_before = await _garuda_281_catalog_snapshot(conn)
    fixture = getattr(module.evaluate_schema, "__wrapped__", module.evaluate_schema)
    gen = fixture(db_pool, visa_schema)
    await gen.__anext__()
    with pytest.raises(StopAsyncIteration):
        await gen.__anext__()
    async with db_pool.acquire() as conn:
        assert await _max_attnum(conn) - before == 0
        assert await _garuda_281_catalog_snapshot(conn) == snapshot_before
        for table, _name in _GARUDA_281_POLICY_FKS:
            assert await _garuda_281_policy_fk_present(conn, table)
