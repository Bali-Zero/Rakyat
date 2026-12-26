"""One small Claude Console call an hour, so that an outage is written down before a client meets it.

Born 2026-12-16: every Console seat of the server was failing and nothing said so. The credit sentinel ran from a
scheduled job outside the backend, one to three times a day, and the alarm that reads `llm_cost_events` sees only the
calls that somebody makes. This loop makes one call an hour in the sentinel's own lane, `hardening.credit_sentinel`.
The client writes its outcome in `llm_cost_events`, as for every call, and this loop writes it in
`console_probe_turns`. It alerts nobody and messages nobody.

The spending limit is a table, a fixed model and one seat a turn. An hour of the database's clock is taken by one
INSERT on a primary key, so it holds one call at most, however many processes run or restart: 745 in any 31 days. A
call is one attempt on one seat. The prompt and the model are written here, never taken from the configuration. They
are the ones of the credit sentinel, measured on these seats: 64 tokens in and 5 out, 29 times out of 29, so 745
answers cost 0.133 USD. A cheaper model that thinks before it answers is not cheaper here: `claude-haiku-4-5` spent
the 16 tokens allowed on thinking and the command line failed, which would read as an outage (measured 2026-12-16).

What a call took is known only after it. So the limit holds for calls of about that size, which the ledger of costs
counts, and the first sign of another size stops the calls for 31 days: an answer that took more tokens in is written as `too_dear`, and `MAX_UNWRITTEN` turns
with no outcome stop them too, because nobody knows what those took. The call that gives the sign is paid. Turns are
taken one at a time (`LOCK_SQL`), so that two processes on the two sides of an hour count each other's. No turn is
taken either when a Console call was answered in the last sixty minutes, or when the ledger says that the lane has
spent `STOP_AT_USD` in 31 days. With the database down there is no call.

The seats take turns: the number of the hour chooses one of those configured, also while it rests. With every seat
down each hour leaves a failure, and the row in the ledger follows the class of that seat. With one seat down the
others answer in their own hours. A seat that fails with a quota or a login failure rests for fifteen minutes in this
process, as after a client's call. A fault of one model alone is not found here.

Kill switch, read at the start: CONSOLE_PROBE_ENABLED=false.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

LANE = "hardening.credit_sentinel"
MODEL = "claude-sonnet-5-6"
MAX_ANSWER_TOKENS = 16
MAX_PROMPT_TOKENS = 100
TOO_DEAR = "too_dear"
MAX_UNWRITTEN = 5  # a process that stops during a call leaves one; more than a few is a fault
TICK_SECONDS = 600  # how often a process looks; the table decides who calls
DB_WAIT_SECONDS = 15.0
STOP_AT_USD = 0.14  # the approved limit is 0.15 a month
STOP_TRIES, STOP_TRY_SECONDS = 5, 1.0

# Its own statement, before the claim: the claim then counts every turn that was committed before it got the lock.
LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtext('console_probe_turns'))"
CLAIM_SQL = """
INSERT INTO console_probe_turns (turn)
SELECT floor(extract(epoch FROM now()) / 3600)::bigint
 WHERE NOT EXISTS (
         SELECT 1 FROM llm_cost_events
          WHERE provider = 'claude_console' AND success AND ts_utc > now() - interval '1 hour')
   AND NOT EXISTS (
         SELECT 1 FROM console_probe_turns
          WHERE outcome = 'too_dear' AND claimed_at > now() - interval '31 days')
   AND (SELECT count(*) FROM console_probe_turns
         WHERE outcome IS NULL AND claimed_at > now() - interval '31 days') < $3::int
   AND (SELECT coalesce(sum(cost_usd), 0)::float8 FROM llm_cost_events
         WHERE endpoint = $1 AND ts_utc > now() - interval '31 days') < $2::float8
ON CONFLICT (turn) DO NOTHING
RETURNING turn
"""
OUTCOME_SQL = "UPDATE console_probe_turns SET outcome = $2, tokens_in = $3 WHERE turn = $1"


async def _ask(only_seat: int | None = None) -> Any:
    """The smallest call there is, in the lane listed for it."""
    from backend.llm.claude_oauth_client import complete_async

    return await complete_async(
        "Reply with exactly: PONG",
        model=MODEL,
        endpoint=LANE,
        max_output_tokens=MAX_ANSWER_TOKENS,
        timeout_s=15.0,
        total_timeout_s=30.0,
        only_seat=only_seat,
    )


async def probe() -> str:
    """The same call on every seat until one answers, for the credit sentinel."""
    return ((await _ask()).text or "")[:120]


async def _claim(db_pool: Any) -> int | None:
    """The turn of this hour, or None when no call is due."""
    async with db_pool.acquire() as conn, conn.transaction():
        await conn.execute(LOCK_SQL)
        return await conn.fetchval(CLAIM_SQL, LANE, STOP_AT_USD, MAX_UNWRITTEN)


async def run_turn(db_pool: Any) -> str | None:
    """One look: None when no call is due or it cannot be claimed, else what the call found.

    Never raises, and never logs or writes the text of a failure.
    """
    from backend.llm.claude_oauth_client import failure_class

    try:
        turn = await asyncio.wait_for(_claim(db_pool), DB_WAIT_SECONDS)
    except Exception as exc:
        logger.warning("[console-probe] no turn taken (%s), no call", type(exc).__name__)
        return None
    if turn is None:
        return None
    tokens_in: int | None = None
    try:
        tokens_in = (await _ask(only_seat=turn)).prompt_tokens
        outcome = TOO_DEAR if (tokens_in or 0) > MAX_PROMPT_TOKENS else "answered"
        if outcome == TOO_DEAR:
            logger.warning(
                "[console-probe] %d tokens in, over the limit of %d", tokens_in, MAX_PROMPT_TOKENS
            )
        else:
            logger.info("[console-probe] answered")
    except Exception as exc:
        outcome = failure_class(exc)
        logger.warning("[console-probe] the seat of this turn did not answer (%s)", outcome)
    try:
        await asyncio.wait_for(
            db_pool.execute(OUTCOME_SQL, turn, outcome, tokens_in), DB_WAIT_SECONDS
        )
    except Exception as exc:
        logger.warning("[console-probe] outcome not written (%s)", type(exc).__name__)
    return outcome


async def _loop(db_pool: Any) -> None:
    await asyncio.sleep(60)  # let the app finish booting
    while True:
        try:
            await run_turn(db_pool)
        except Exception as exc:  # an import that fails must not end the loop
            logger.warning("[console-probe] turn failed (%s)", type(exc).__name__)
        await asyncio.sleep(TICK_SECONDS)


def start_console_probe_task(db_pool: Any) -> asyncio.Task | None:
    """Start the loop on the running event loop, unless it is switched off or there is no database."""
    switch = os.environ.get("CONSOLE_PROBE_ENABLED", "true").strip().lower()
    if db_pool is None or switch in {"false", "0", "no", "off"}:
        logger.info("[console-probe] not started")
        return None
    return asyncio.get_running_loop().create_task(_loop(db_pool), name="console_probe")


async def stop_console_probe_task(task: asyncio.Task | None) -> None:
    """Ask the loop to end before the pool closes, for a few seconds at most.

    One cancellation is not enough: the cost recorder takes the one that reaches it and answers its caller, and the
    loop would go back to its sleep. After the last one a loop that still runs is left to itself, with a line in the
    log, and the shutdown goes on.
    """
    if task is None:
        return
    for _ in range(STOP_TRIES):
        task.cancel()
        await asyncio.wait({task}, timeout=STOP_TRY_SECONDS)
        if task.done():
            return
    logger.warning("[console-probe] still running after %d cancellations", STOP_TRIES)
