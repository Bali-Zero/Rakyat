"""Concurrency regression for the per-email issue throttle
(be-garuda-finance-19): count-then-INSERT without serialisation let N parallel
issues for one email all read the same count and all mint a token.

Reuses the sibling integration file's pool/store fixtures and DSN so the
real-Postgres posture (CI fails loud, local skips) stays identical.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

from backend.services.garuda_portal import magic_link_store as _store_module
from backend.services.garuda_portal.magic_link import RateLimited
from backend.services.garuda_portal.magic_link_store import _MAX_ISSUES_PER_EMAIL_PER_WINDOW
from backend.tests.services.garuda_portal.test_magic_link_store_integration import (  # noqa: F401
    _RESULT_ID,
    pool,
    store,
)

# The store does not judge this cookie on issue; any opaque value works.
_RESULT_COOKIE = uuid.uuid4().hex
# getattr: measured against a module without the lock (main's), the file still collects.
_ISSUE_LOCK_SEED = getattr(_store_module, "_ISSUE_LOCK_SEED", 0)
_PARALLEL = 8
_ROUNDS = 10


async def _issue(store, email: str, key: str):
    return await store.issue(
        idempotency_key=key,
        result_id=_RESULT_ID,
        email=email,
        result_session_secret=_RESULT_COOKIE,
    )


async def _count(pool, email: str) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            "SELECT count(*) FROM garuda_magic_link_tokens WHERE lower(email) = lower($1)", email
        )


@pytest.mark.asyncio
async def test_parallel_issues_for_one_email_never_exceed_the_window_limit(pool, store):
    assert _PARALLEL > _MAX_ISSUES_PER_EMAIL_PER_WINDOW
    # Several rounds on fresh emails: the unserialised race is timing-dependent
    # (a single round can get lucky), so the red-on-main signal needs repetition.
    for _ in range(_ROUNDS):
        email = f"race-{uuid.uuid4().hex[:8]}@example.test"
        results = await asyncio.gather(
            *(_issue(store, email, f"race-key-{uuid.uuid4().hex}") for _ in range(_PARALLEL)),
            return_exceptions=True,
        )

        refused = [r for r in results if isinstance(r, RateLimited)]
        others = [
            r for r in results if isinstance(r, BaseException) and not isinstance(r, RateLimited)
        ]
        assert not others, f"unexpected failures: {others!r}"
        assert await _count(pool, email) <= _MAX_ISSUES_PER_EMAIL_PER_WINDOW
        assert len(refused) == _PARALLEL - _MAX_ISSUES_PER_EMAIL_PER_WINDOW


@pytest.mark.asyncio
async def test_parallel_issues_serialise_across_email_case_variants(pool, store):
    # Repeated like the first test: one round of the unserialised race can get lucky.
    for _ in range(_ROUNDS):
        base = f"mixed-{uuid.uuid4().hex[:8]}@example.test"
        variants = [base if i % 2 == 0 else base.upper() for i in range(_PARALLEL)]

        results = await asyncio.gather(
            *(_issue(store, v, f"case-key-{uuid.uuid4().hex}") for v in variants),
            return_exceptions=True,
        )

        assert all(not isinstance(r, BaseException) or isinstance(r, RateLimited) for r in results)
        assert await _count(pool, base) <= _MAX_ISSUES_PER_EMAIL_PER_WINDOW


@pytest.mark.asyncio
async def test_a_held_mailbox_lock_does_not_block_another_mailbox(pool, store):
    # Hold mailbox A's issue lock on a side connection (same key expression as the store):
    # an issue for A must wait, an issue for B must complete while A's lock is held.
    a = f"iso-a-{uuid.uuid4().hex[:8]}@example.test"
    b = f"iso-b-{uuid.uuid4().hex[:8]}@example.test"

    async with pool.acquire() as side:
        tx = side.transaction()
        await tx.start()
        try:
            await side.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(lower($1), $2))",
                a.upper(),
                _ISSUE_LOCK_SEED,
            )
            waiting_a = asyncio.ensure_future(_issue(store, a, f"iso-a-{uuid.uuid4().hex}"))
            await asyncio.wait_for(_issue(store, b, f"iso-b-{uuid.uuid4().hex}"), timeout=10)
            assert await _count(pool, b) == 1
            await asyncio.sleep(0.5)
            assert not waiting_a.done(), "an issue for the held mailbox did not wait"
        finally:
            await tx.rollback()
        await asyncio.wait_for(waiting_a, timeout=10)
    assert await _count(pool, a) == 1
