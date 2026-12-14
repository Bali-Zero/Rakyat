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

from backend.services.garuda_portal.magic_link import RateLimited
from backend.services.garuda_portal.magic_link_store import _MAX_ISSUES_PER_EMAIL_PER_WINDOW
from backend.tests.services.garuda_portal.test_magic_link_store_integration import (  # noqa: F401
    _RESULT_ID,
    pool,
    store,
)

# The store does not judge this cookie on issue; any opaque value works.
_RESULT_COOKIE = uuid.uuid4().hex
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
    base = f"mixed-{uuid.uuid4().hex[:8]}@example.test"
    variants = [base if i % 2 == 0 else base.upper() for i in range(_PARALLEL)]

    results = await asyncio.gather(
        *(_issue(store, v, f"case-key-{uuid.uuid4().hex}") for v in variants),
        return_exceptions=True,
    )

    assert all(not isinstance(r, BaseException) or isinstance(r, RateLimited) for r in results)
    assert await _count(pool, base) <= _MAX_ISSUES_PER_EMAIL_PER_WINDOW


@pytest.mark.asyncio
async def test_two_different_emails_do_not_block_each_other(pool, store):
    a = f"iso-a-{uuid.uuid4().hex[:8]}@example.test"
    b = f"iso-b-{uuid.uuid4().hex[:8]}@example.test"

    results = await asyncio.gather(
        *(_issue(store, a, f"iso-a-{uuid.uuid4().hex}") for _ in range(3)),
        *(_issue(store, b, f"iso-b-{uuid.uuid4().hex}") for _ in range(3)),
        return_exceptions=True,
    )

    assert not [r for r in results if isinstance(r, BaseException)]
    assert await _count(pool, a) == 3
    assert await _count(pool, b) == 3
