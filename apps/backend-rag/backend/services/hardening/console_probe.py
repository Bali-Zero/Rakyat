"""One small Claude Console call an hour, so that an outage is written down before a client meets it.

Born 2026-12-16: every Console seat of the server was failing and nothing said so. The credit sentinel ran from a
scheduled job outside the backend, one to three times a day, and the alarm that reads `llm_cost_events` sees only the
calls that somebody makes. This loop makes one call an hour in the sentinel's own lane, `hardening.credit_sentinel`. The
client writes its outcome in `llm_cost_events`, as for every call, and the alarm reads it there. The loop itself alerts
nobody and messages nobody.

It costs next to nothing, and the limit is in the code. It stays silent when a Console call was answered in the last
hour, when it already tried in the last fifty minutes, when the lane has spent `STOP_AT_USD` in thirty days, and when the
table cannot be read. One probe cost 0.000178 USD in the thirty days before 2026-12-16, so one an hour is about 0.13 a
month.

Kill switch: CONSOLE_PROBE_ENABLED=false.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

LANE = "hardening.credit_sentinel"
TICK_SECONDS = 600  # how often a worker looks; the lock and the table decide whether it calls
LOCK_SECONDS = 3300
STOP_AT_USD = 0.14  # thirty days of this lane: the approved limit is 0.15

_DUE_SQL = """
SELECT coalesce(bool_or(success AND ts_utc > now() - interval '1 hour'), false) AS answered,
       coalesce(bool_or(endpoint = $1 AND ts_utc > now() - interval '50 minutes'), false) AS tried,
       coalesce(sum(cost_usd) FILTER (WHERE endpoint = $1), 0)::float8 AS spent
  FROM llm_cost_events
 WHERE provider = 'claude_console'
   AND ts_utc > now() - interval '30 days'
"""


async def probe() -> str:
    """The smallest call there is, in the lane listed for it."""
    from backend.llm.claude_oauth_client import complete_async

    resp = await complete_async(
        "Reply with exactly: PONG",
        endpoint=LANE,
        max_output_tokens=16,
        timeout_s=15.0,
        total_timeout_s=30.0,
    )
    return (resp.text or "")[:120]


async def why_not_now(db_pool: Any) -> str | None:
    """The reason to stay silent in this hour, or None when a probe is due."""
    if db_pool is None:
        return "no_table"
    row = await db_pool.fetchrow(_DUE_SQL, LANE)
    if row["answered"]:
        return "answered_this_hour"
    if row["tried"]:
        return "tried_this_hour"
    if row["spent"] >= STOP_AT_USD:
        logger.warning("[console-probe] the lane reached its monthly limit, no probe")
        return "monthly_limit"
    return None


async def run_once(db_pool: Any) -> str:
    """One turn: the reason for silence, "answered", or the type of the failure. Never raises, never logs a text."""
    try:
        reason = await why_not_now(db_pool)
    except Exception as exc:  # what cannot be counted is not spent
        logger.warning("[console-probe] cost table not readable (%s), no probe", type(exc).__name__)
        return "table_unreadable"
    if reason:
        return reason
    try:
        await probe()
    except Exception as exc:  # the client has written the failure and its class
        logger.warning("[console-probe] no seat answered (%s)", type(exc).__name__)
        return type(exc).__name__
    logger.info("[console-probe] answered")
    return "answered"


async def _loop(db_pool: Any) -> None:
    from backend.services.misc.autonomous_scheduler import _acquire_task_lock

    await asyncio.sleep(60)  # let the app finish booting
    while True:
        try:
            if await why_not_now(db_pool) is None and await _acquire_task_lock(
                "console_probe", LOCK_SECONDS
            ):
                await run_once(db_pool)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the loop must survive anything
            logger.warning("[console-probe] turn failed (%s)", type(exc).__name__)
        await asyncio.sleep(TICK_SECONDS)


def start_console_probe_task(db_pool: Any = None) -> asyncio.Task | None:
    """Start the loop on the running event loop, unless it is switched off."""
    if os.environ.get("CONSOLE_PROBE_ENABLED", "true").strip().lower() in {
        "false",
        "0",
        "no",
        "off",
    }:
        logger.info("[console-probe] disabled via CONSOLE_PROBE_ENABLED")
        return None
    return asyncio.get_running_loop().create_task(_loop(db_pool), name="console_probe")
