"""Which company mailboxes belong to a closed account.

Closed = at least one ``team_members`` row for the address is inactive and none is active.
An address that is not in the table (a shared mailbox) is not closed.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable

import asyncpg

logger = logging.getLogger(__name__)

# A slow database never holds a mail: on any failure nothing is closed and the mail leaves as
# before, because a bounce is better than a lost mail.
_LOOKUP_TIMEOUT_SECONDS = 3.0

_CLOSED_SQL = """
    SELECT lower(email) AS email,
           max(full_name) FILTER (WHERE active IS FALSE) AS full_name
    FROM team_members
    WHERE lower(email) = ANY($1::text[])
    GROUP BY lower(email)
    HAVING bool_or(active IS FALSE) AND NOT bool_or(active IS TRUE)
"""


async def closed_mailboxes(
    pool: asyncpg.Pool | None, addresses: Iterable[object]
) -> dict[str, str]:
    """``{lower-case address: name}`` of the closed accounts among ``addresses``.

    Only company addresses are looked up: a client's address never reaches the query.
    """
    normalised = {a.strip().lower() for a in addresses if isinstance(a, str)}
    wanted = sorted(a for a in normalised if a.endswith("@balizero.com"))
    if pool is None or not wanted:
        return {}

    async def read() -> list:
        async with pool.acquire() as conn:
            return await conn.fetch(_CLOSED_SQL, wanted)

    try:
        rows = await asyncio.wait_for(read(), _LOOKUP_TIMEOUT_SECONDS)
        return {
            r["email"]: " ".join((r["full_name"] or "").split()) or r["email"].partition("@")[0]
            for r in rows
        }
    except Exception as exc:
        logger.warning("closed account lookup failed: %s", type(exc).__name__)
        return {}
