"""Two first requests with one Idempotency-Key never reach the primary key (real PostgreSQL).

A row lock on a key never seen locks nothing, so both requests used to miss and the
second INSERT raised UniqueViolationError. Now the second waits for the first and takes
the replay branch. Same tables, policy seeding and DSN as the one-connection create test.
Synthetic requests only.
"""

from __future__ import annotations

import asyncio

import pytest

from backend.services.garuda_flow.check_store import PostgresCheckStore
from backend.tests.services.garuda_flow.test_check_store_create_uses_one_connection import (
    _DEADLINE_SECONDS,
    _dispose,
    _key,
    _outcome,
    _pool,
    _request,
)


async def _create(store: PostgresCheckStore, key: str):
    return await asyncio.wait_for(
        store.create(idempotency_key=key, canonical_request=_request(), outcome=_outcome()),
        timeout=_DEADLINE_SECONDS,
    )


class _MeetAfterTheLookup:
    """A pool whose connections make both requests finish the idempotency lookup before
    either goes on, so the race is fixed in place, not left to timing. With the per-key
    lock the second request is still waiting for it and the meeting times out."""

    def __init__(self, pool) -> None:
        self._pool = pool
        self._arrived = 0
        self._both = asyncio.Event()

    def acquire(self):
        outer = self

        class _Ctx:
            async def __aenter__(self_inner):
                self_inner._cm = outer._pool.acquire()
                conn = await self_inner._cm.__aenter__()
                return _Conn(conn, outer)

            async def __aexit__(self_inner, *exc):
                return await self_inner._cm.__aexit__(*exc)

        return _Ctx()

    def __getattr__(self, name):
        return getattr(self._pool, name)


class _Conn:
    def __init__(self, conn, meeting: _MeetAfterTheLookup) -> None:
        self._conn = conn
        self._meeting = meeting

    def __getattr__(self, name):
        return getattr(self._conn, name)

    async def fetchrow(self, query, *args):
        row = await self._conn.fetchrow(query, *args)
        if "garuda_voa_check_idempotency" in query:
            self._meeting._arrived += 1
            if self._meeting._arrived >= 2:
                self._meeting._both.set()
            try:
                await asyncio.wait_for(self._meeting._both.wait(), timeout=1.0)
            except TimeoutError:
                pass
        return row


async def _count(pool, sql: str, *args) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(sql, *args)


@pytest.mark.asyncio
async def test_two_concurrent_creates_with_one_key_are_one_fresh_and_one_replay() -> None:
    pool = await _pool(max_size=4)
    try:
        store = PostgresCheckStore(_MeetAfterTheLookup(pool), environment="TEST")
        key = _key()
        results = await asyncio.gather(_create(store, key), _create(store, key))
        assert sorted(r.idempotency_replayed for r in results) == [False, True]
        assert results[0].result_id == results[1].result_id
        assert (
            await _count(
                pool,
                "SELECT count(*) FROM garuda_voa_check_results WHERE result_id = $1",
                results[0].result_id,
            )
            == 1
        )
    finally:
        await _dispose(pool)


@pytest.mark.asyncio
async def test_two_concurrent_deletes_with_one_key_do_not_raise() -> None:
    pool = await _pool(max_size=4)
    try:
        created = await _create(PostgresCheckStore(pool, environment="TEST"), _key())
        store = PostgresCheckStore(_MeetAfterTheLookup(pool), environment="TEST")
        key = _key()

        async def delete() -> bool:
            return await asyncio.wait_for(
                store.delete(
                    result_id=created.result_id,
                    session_secret=created.session_secret,
                    idempotency_key=key,
                ),
                timeout=_DEADLINE_SECONDS,
            )

        outcomes = await asyncio.gather(delete(), delete())
        assert sorted(outcomes) == [False, True]
        assert (
            await _count(
                pool,
                "SELECT count(*) FROM garuda_voa_check_results WHERE result_id = $1",
                created.result_id,
            )
            == 0
        )
    finally:
        await _dispose(pool)


@pytest.mark.asyncio
async def test_different_keys_do_not_block_each_other_and_a_sequential_replay_is_unchanged() -> (
    None
):
    pool = await _pool(max_size=4)
    try:
        store = PostgresCheckStore(pool, environment="TEST")
        first, second = await asyncio.gather(_create(store, _key()), _create(store, _key()))
        assert first.idempotency_replayed is False and second.idempotency_replayed is False
        assert first.result_id != second.result_id
        key = _key()
        fresh = await _create(store, key)
        again = await _create(store, key)
        assert (fresh.idempotency_replayed, again.idempotency_replayed) == (False, True)
        assert again.result_id == fresh.result_id
    finally:
        await _dispose(pool)
