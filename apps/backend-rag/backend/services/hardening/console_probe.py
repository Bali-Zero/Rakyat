"""One small Claude Console call an hour, so that an outage is written down before a client meets it.

Born 2026-12-16: every Console seat of the server was failing and nothing said so. The credit sentinel ran from a
scheduled job outside the backend, one to three times a day, and the alarm that reads `llm_cost_events` sees only the
calls that somebody makes. This loop makes one call an hour in the sentinel's own lane, `hardening.credit_sentinel`.
The client writes its outcome in `llm_cost_events`, as for every call, and this loop writes it in
`console_probe_turns`. It alerts nobody and messages nobody.

The spending limit is a table and a fixed model. An hour of the database's clock is taken by one INSERT on a primary
key, so it holds one call at most, however many processes run or restart: 745 in any 31 days. The model is named here,
never taken from the configuration: at its list price, 100 tokens in (the same prompt took 64 on `claude-sonnet-5-5`)
and the 16 allowed out make 745 answers cost 0.134 USD. The hour is not taken when a Console call was answered in the
last sixty minutes, or when the ledger says that the lane has spent `STOP_AT_USD` in 31 days. What cannot be taken is
not spent: with the database down there is no call.

It asks the same seats as the clients, on purpose. A seat that answers with a quota or a login failure rests for
fifteen minutes in this process, as after a client's call. A fault of one model alone is not found here.

Kill switch, read at the start: CONSOLE_PROBE_ENABLED=false.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

LANE = "hardening.credit_sentinel"
MODEL = "claude-haiku-4-5"
MAX_ANSWER_TOKENS = 16
TICK_SECONDS = 600  # how often a process looks; the table decides who calls
DB_WAIT_SECONDS = 15.0
STOP_AT_USD = 0.14  # the approved limit is 0.15 a month
STOP_TRIES, STOP_TRY_SECONDS = 5, 1.0

CLAIM_SQL = """
INSERT INTO console_probe_turns (turn)
SELECT floor(extract(epoch FROM now()) / 3600)::bigint
 WHERE NOT EXISTS (
         SELECT 1 FROM llm_cost_events
          WHERE provider = 'claude_console' AND success AND ts_utc > now() - interval '1 hour')
   AND (SELECT coalesce(sum(cost_usd), 0)::float8 FROM llm_cost_events
         WHERE endpoint = $1 AND ts_utc > now() - interval '31 days') < $2::float8
ON CONFLICT (turn) DO NOTHING
RETURNING turn
"""
OUTCOME_SQL = "UPDATE console_probe_turns SET outcome = $2 WHERE turn = $1"


async def probe() -> str:
    """The smallest call there is, in the lane listed for it."""
    from backend.llm.claude_oauth_client import complete_async

    resp = await complete_async(
        "Reply with exactly: PONG",
        model=MODEL,
        endpoint=LANE,
        max_output_tokens=MAX_ANSWER_TOKENS,
        timeout_s=15.0,
        total_timeout_s=30.0,
    )
    return (resp.text or "")[:120]


async def run_turn(db_pool: Any) -> str | None:
    """One look: None when no call is due or it cannot be claimed, else what the call found.

    Never raises, and never logs or writes the text of a failure.
    """
    from backend.llm.claude_oauth_client import failure_class

    try:
        turn = await asyncio.wait_for(
            db_pool.fetchval(CLAIM_SQL, LANE, STOP_AT_USD), DB_WAIT_SECONDS
        )
    except Exception as exc:
        logger.warning("[console-probe] no turn taken (%s), no call", type(exc).__name__)
        return None
    if turn is None:
        return None
    try:
        await probe()
        outcome = "answered"
        logger.info("[console-probe] answered")
    except Exception as exc:
        outcome = failure_class(exc)
        logger.warning("[console-probe] no seat answered (%s)", outcome)
    try:
        await asyncio.wait_for(db_pool.execute(OUTCOME_SQL, turn, outcome), DB_WAIT_SECONDS)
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
    """End the loop before the pool closes, in a few seconds at most.

    One cancellation is not enough: the cost recorder takes the one that reaches it and answers its caller, and the
    loop would go back to its sleep with the shutdown waiting for it.
    """
    if task is None:
        return
    for _ in range(STOP_TRIES):
        task.cancel()
        await asyncio.wait({task}, timeout=STOP_TRY_SECONDS)
        if task.done():
            return
    logger.warning("[console-probe] still running after %d cancellations", STOP_TRIES)
