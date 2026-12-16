"""The turn of the hourly Console probe, on a real Postgres: one call an hour at most, and only when it is due."""

from __future__ import annotations

import asyncio
import contextlib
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
        await created.execute(_parts("496_console_probe_turns.sql")[0])
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _claim(pool: asyncpg.Pool) -> int | None:
    return await cp._claim(pool)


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


async def test_forty_claims_at_once_take_one_turn(pool: asyncpg.Pool) -> None:
    """Over eight connections: what one statement on one key does for processes, it does for connections."""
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


async def test_a_turn_taken_and_never_handed_over_is_lost_and_not_called_twice(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database commits the claim, then the wait for its answer runs out."""
    await _within_one_hour(pool)
    made = []

    async def complete(*_a, **_k):
        made.append(1)

    class AnswersTooLate:
        execute = pool.execute

        @contextlib.asynccontextmanager
        async def acquire(self):
            async with pool.acquire() as conn:
                yield conn
            await asyncio.Event().wait()

    monkeypatch.setattr(client, "complete_async", complete)
    monkeypatch.setattr(cp, "DB_WAIT_SECONDS", 2.0)
    assert await cp.run_turn(AnswersTooLate()) is None
    assert await cp.run_turn(pool) is None and made == []
    assert [
        tuple(r) for r in await pool.fetch("SELECT count(*), max(outcome) FROM console_probe_turns")
    ] == [(1, None)]


async def test_the_next_hour_has_a_turn_and_an_outcome_of_its_own(pool: asyncpg.Pool) -> None:
    await _within_one_hour(pool)
    await pool.execute(
        "INSERT INTO console_probe_turns (turn, outcome) "
        "VALUES (extract(epoch FROM now())::bigint / 3600 - 1, 'cli_exit_1')"
    )
    turn = await _claim(pool)
    assert turn is not None and await _claim(pool) is None
    await pool.execute(cp.OUTCOME_SQL, turn, "answered", 64)
    rows = await pool.fetch("SELECT turn, outcome FROM console_probe_turns ORDER BY turn")
    assert [tuple(r) for r in rows] == [(turn - 1, "cli_exit_1"), (turn, "answered")]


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


@pytest.mark.parametrize(
    ("outcome", "ago", "due"),
    [
        ("too_dear", "1 hour", False),
        ("too_dear", "30 days 23 hours", False),
        ("too_dear", "31 days 1 hour", True),
        ("answered", "1 hour", True),
        ("cli_exit_1", "1 hour", True),
    ],
)
async def test_an_answer_that_was_too_dear_stops_the_calls_for_31_days(
    pool: asyncpg.Pool, outcome: str, ago: str, due: bool
) -> None:
    await _within_one_hour(pool)
    await pool.execute(
        "INSERT INTO console_probe_turns (turn, claimed_at, outcome) "
        "VALUES (1, now() - $1::text::interval, $2)",
        ago,
        outcome,
    )
    assert (await _claim(pool) is not None) is due


@pytest.mark.parametrize(
    ("rows", "outcome", "ago", "due"),
    [
        (4, None, "1 day", True),
        (5, None, "1 day", False),
        (5, None, "30 days", False),
        (5, None, "32 days", True),
        (9, "cli_exit_1", "1 day", True),
    ],
)
async def test_five_turns_that_nobody_wrote_the_end_of_stop_the_calls(
    pool: asyncpg.Pool, rows: int, outcome: str | None, ago: str, due: bool
) -> None:
    await pool.execute(
        "INSERT INTO console_probe_turns (turn, claimed_at, outcome) "
        "SELECT n, now() - $1::text::interval, $2 FROM generate_series(1, $3::int) n",
        ago,
        outcome,
        rows,
    )
    assert (await _claim(pool) is not None) is due


async def test_two_processes_on_the_two_sides_of_an_hour_count_each_others_turn(
    pool: asyncpg.Pool,
) -> None:
    """Found by the first reviewer: with different keys both saw four unwritten turns, and there were six."""
    await pool.execute("INSERT INTO console_probe_turns (turn) SELECT generate_series(1, 4)")
    async with pool.acquire() as other, other.transaction():
        await other.execute(cp.LOCK_SQL)
        await other.execute("INSERT INTO console_probe_turns (turn) VALUES (5)")
        waiting = asyncio.create_task(_claim(pool))
        done, _ = await asyncio.wait({waiting}, timeout=1.0)
        assert not done
    assert await waiting is None
    assert await pool.fetchval("SELECT count(*) FROM console_probe_turns") == 5


async def test_the_fifth_turn_holds_the_next_one_only_until_its_outcome_is_written(
    pool: asyncpg.Pool,
) -> None:
    await pool.execute("INSERT INTO console_probe_turns (turn) SELECT generate_series(1, 4)")
    assert (turn := await _claim(pool)) is not None
    await pool.execute("UPDATE console_probe_turns SET turn = 5 WHERE turn = $1", turn)
    assert await _claim(pool) is None  # an hour later the fifth is still under way
    await pool.execute(cp.OUTCOME_SQL, 5, "answered", 64)
    assert await _claim(pool) is not None


async def test_a_dear_answer_whose_row_is_never_written_is_asked_five_times_and_no_more(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = []

    async def dear(*_a, **_k):
        made.append(1)
        return client.ClaudeOAuthResponse("PONG", "console_1", 0.1, 1, prompt_tokens=200_000)

    class WritesNothing:
        acquire = pool.acquire

        async def execute(self, *_args):
            raise ConnectionError

    monkeypatch.setattr(client, "complete_async", dear)
    for _hour in range(8):
        await cp.run_turn(WritesNothing())
        await pool.execute("UPDATE console_probe_turns SET turn = turn - 1000")  # an hour goes by
    assert len(made) == 5


async def test_the_tokens_of_an_answer_are_in_its_row(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def dear(*_a, **_k):
        return client.ClaudeOAuthResponse("PONG", "console_1", 0.1, 1, prompt_tokens=4000)

    monkeypatch.setattr(client, "complete_async", dear)
    assert await cp.run_turn(pool) == "too_dear"
    row = await pool.fetchrow("SELECT outcome, tokens_in FROM console_probe_turns")
    assert tuple(row) == ("too_dear", 4000)


async def test_the_reading_role_reads_and_does_not_write(pool: asyncpg.Pool) -> None:
    """In a transaction that is undone: the role exists in production and not on every test server."""
    async with pool.acquire() as conn:
        undone = conn.transaction()
        await undone.start()
        try:
            if not await conn.fetchval(
                "SELECT 1 FROM pg_roles WHERE rolname = 'nuzantara_readonly'"
            ):
                await conn.execute("CREATE ROLE nuzantara_readonly")
            await conn.execute("DROP TABLE console_probe_turns")
            await conn.execute(_parts("496_console_probe_turns.sql")[0])
            rights = [
                await conn.fetchval(
                    "SELECT has_table_privilege('nuzantara_readonly', 'console_probe_turns', $1)", p
                )
                for p in ("SELECT", "INSERT", "UPDATE", "DELETE")
            ]
        finally:
            await undone.rollback()
    assert rights == [True, False, False, False]


async def test_an_outcome_is_a_word_and_the_undo_leaves_no_table(pool: asyncpg.Pool) -> None:
    turn = await _claim(pool)
    for word in (
        "answered",
        "cli_exit_-9",
        "not_available",
        cp.TOO_DEAR,
        *client._RECORDED_CLASSES,
    ):
        await pool.execute(cp.OUTCOME_SQL, turn, word, None)
    for text in ("", "Two Words", "host=db", "x" * 41):
        with pytest.raises(asyncpg.CheckViolationError):
            await pool.execute(cp.OUTCOME_SQL, turn, text, None)
    await pool.execute(_parts("496_console_probe_turns.sql")[1])
    assert await pool.fetchval("SELECT to_regclass('console_probe_turns')") is None
    with pytest.raises(asyncpg.UndefinedTableError):
        await _claim(pool)
