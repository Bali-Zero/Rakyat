"""The turn of the hourly Console probe, on a real Postgres: one call an hour at most, and only when it is due."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.llm import claude_oauth_client as client
from backend.services.hardening import console_probe as cp

TEST_DSN = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = [
    pytest.mark.skipif(not TEST_DSN, reason="isolated PG required"),
    pytest.mark.asyncio,
]
MIGRATIONS = Path(__file__).resolve().parents[2] / "db" / "migrations_v2"


def _parts(name: str) -> tuple[str, str]:
    forward, rollback = split_migration_sql((MIGRATIONS / name).read_text())[:2]
    return forward, rollback


@pytest_asyncio.fixture
async def pool() -> AsyncIterator[asyncpg.Pool]:
    admin = await asyncpg.connect(TEST_DSN)
    schema, created = "consoleprobe_" + uuid4().hex, None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            TEST_DSN, min_size=1, max_size=8, server_settings={"search_path": schema}
        )
        await created.execute(_parts("117_llm_cost_events.sql")[0])
        await created.execute(_parts("495_console_probe_turns.sql")[0])
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _claim(pool: asyncpg.Pool) -> int | None:
    return await pool.fetchval(cp.CLAIM_SQL, cp.LANE, cp.STOP_AT_USD)


async def _event(
    pool: asyncpg.Pool, ago: str, *, success=False, cost=0.0, endpoint=None, provider=None
) -> None:
    await pool.execute(
        "INSERT INTO llm_cost_events (provider, model, success, cost_usd, endpoint, ts_utc) "
        "VALUES ($1, 'm', $2, $3::float8::numeric, $4, now() - $5::text::interval)",
        provider or "claude_console",
        success,
        cost,
        endpoint or cp.LANE,
        ago,
    )


async def _within_one_hour(pool: asyncpg.Pool) -> None:
    """A test about one hour must not start in its last seconds."""
    left = await pool.fetchval("SELECT 3600 - extract(epoch FROM now())::bigint % 3600")
    if left < 20:
        await asyncio.sleep(left + 1)


async def test_forty_processes_at_once_take_one_turn(pool: asyncpg.Pool) -> None:
    await _within_one_hour(pool)
    taken = await asyncio.gather(*(_claim(pool) for _ in range(40)))
    turns = [t for t in taken if t is not None]
    assert turns == [await pool.fetchval("SELECT extract(epoch FROM now())::bigint / 3600")]
    assert await pool.fetchval("SELECT count(*) FROM console_probe_turns") == 1


async def test_a_call_that_left_no_cost_row_still_used_the_hour(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _within_one_hour(pool)
    made = []

    async def no_seat(*_a, **_k):
        made.append(1)
        raise client.ClaudeOAuthNotAvailable("no Console seat configured")

    monkeypatch.setattr(client, "complete_async", no_seat)
    assert [await cp.run_turn(pool) for _ in range(5)] == ["not_available", None, None, None, None]
    assert len(made) == 1
    assert await pool.fetchval("SELECT outcome FROM console_probe_turns") == "not_available"


async def test_the_next_hour_has_a_turn_of_its_own(pool: asyncpg.Pool) -> None:
    await _within_one_hour(pool)
    await pool.execute(
        "INSERT INTO console_probe_turns (turn) VALUES (extract(epoch FROM now())::bigint / 3600 - 1)"
    )
    assert await _claim(pool) is not None and await _claim(pool) is None


@pytest.mark.parametrize(
    ("event", "due"),
    [
        ({"ago": "59 minutes", "success": True, "endpoint": "oracle"}, False),
        ({"ago": "61 minutes", "success": True, "endpoint": "oracle"}, True),
        ({"ago": "1 minute", "success": False, "endpoint": "oracle"}, True),
        ({"ago": "1 minute", "success": True, "provider": "other"}, True),
        ({"ago": "1 day", "cost": 0.14}, False),
        ({"ago": "1 day", "cost": 0.1399}, True),
        ({"ago": "30 days 23 hours", "cost": 0.14}, False),
        ({"ago": "31 days 1 hour", "cost": 9}, True),
        ({"ago": "1 day", "cost": 9, "endpoint": "oracle"}, True),
    ],
)
async def test_when_a_turn_is_due(pool: asyncpg.Pool, event: dict, due: bool) -> None:
    await _event(pool, **event)
    assert (await _claim(pool) is not None) is due


async def test_the_spend_of_the_lane_is_summed(pool: asyncpg.Pool) -> None:
    for _ in range(2):
        await _event(pool, "2 days", cost=0.07)
    assert await _claim(pool) is None


async def test_an_outcome_is_a_word_and_the_undo_leaves_no_table(pool: asyncpg.Pool) -> None:
    turn = await _claim(pool)
    for word in ("answered", "cli_exit_-9", "not_available", *client._RECORDED_CLASSES):
        await pool.execute(cp.OUTCOME_SQL, turn, word)
    for text in ("", "Two Words", "host=db", "x" * 41):
        with pytest.raises(asyncpg.CheckViolationError):
            await pool.execute(cp.OUTCOME_SQL, turn, text)
    await pool.execute(_parts("495_console_probe_turns.sql")[1])
    assert await pool.fetchval("SELECT to_regclass('console_probe_turns')") is None
    with pytest.raises(asyncpg.UndefinedTableError):
        await _claim(pool)
