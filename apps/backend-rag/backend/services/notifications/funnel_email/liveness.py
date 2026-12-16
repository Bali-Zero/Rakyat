"""Is the job that sends the reminders alive? The pages promise reminders only then.

Every run of ``fire_due`` through its route leaves a time in ``system_settings``. No run
in the last ``ALIVE_FOR`` means that nobody is sending: the job was never started, or it
died. Unknown counts as not alive.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from backend.app.utils.logging_utils import get_logger

logger = get_logger(__name__)

LAST_RUN_KEY = "funnel_email_reminders_last_run"
#: One run a day, plus two hours for a late one.
ALIVE_FOR = timedelta(hours=26)


async def record_run(pool: Any, stats: dict[str, int]) -> None:
    """Note a run that worked.

    Two runs are not a sign of life: one in which every mail failed, and one that mailed
    nothing and only retired late rows (``missed`` > 0, ``sent`` = 0) -- the job ran, but
    nobody got a reminder. A run with nothing due at all still counts.
    """
    if not stats["sent"] and (stats["failed"] or stats.get("missed")):
        return
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO system_settings (key, value, updated_at)
                VALUES ($1, 'ok', NOW())
                ON CONFLICT (key) DO UPDATE
                  SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
                """,
                LAST_RUN_KEY,
            )
    except Exception as exc:  # the mails have left: the run must not look failed
        logger.warning("funnel_email: last run not recorded (%s)", type(exc).__name__)


async def reminders_active(pool: Any) -> bool:
    """True only when a run was recorded in the last ``ALIVE_FOR``, on the database clock."""
    try:
        async with pool.acquire() as conn:
            alive = await conn.fetchval(
                "SELECT updated_at > NOW() - $2::interval FROM system_settings WHERE key = $1",
                LAST_RUN_KEY,
                ALIVE_FOR,
            )
    except Exception as exc:  # the page must still open
        logger.warning("funnel_email: last run not readable (%s)", type(exc).__name__)
        return False
    return alive is True
