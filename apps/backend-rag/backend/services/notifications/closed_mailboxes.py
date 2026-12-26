"""Which company mailboxes no mail may start towards: those of the closed accounts, and those
declared here because nobody can read them although the account is open.

Closed account = at least one ``team_members`` row for the address is inactive and none is active.
An address that is not in the table (a shared mailbox) is not closed. Neither is the HR card of
a group company's staff: it is created inactive and says nothing about whether the person left.

A closed mailbox is closed for everybody: a client's mail changes only when the client's own
address is one of them.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable

import asyncpg

from backend.app.utils.service_accounts import GROUP_STAFF_ROLES

logger = logging.getLogger(__name__)

# A slow database never holds a mail: on any failure no account counts as closed and the mail leaves
# as before, because a bounce is better than a lost mail. The declared mailboxes stay closed.
_LOOKUP_TIMEOUT_SECONDS = 3.0

# Address -> why it is closed although its account is open. For mail only: the account, its access
# and its clients stay as they are. It is not read from the database, so it holds without one.
UNREADABLE_MAILBOXES = {
    "zainal@balizero.com": "the mailbox does not exist, every mail to it comes back (2026-12-26)",
}

_CLOSED_SQL = """
    SELECT lower(email) AS email,
           max(full_name) FILTER (WHERE active IS FALSE) AS full_name
    FROM team_members
    WHERE lower(email) = ANY($1::text[])
      AND lower(btrim(coalesce(role, ''))) <> ALL($2::text[])
    GROUP BY lower(email)
    HAVING bool_or(active IS FALSE) AND NOT bool_or(active IS TRUE)
"""


def _normalised(addresses: Iterable[object]) -> set[str]:
    return {a.strip().lower() for a in addresses if isinstance(a, str)}


async def closed_mailboxes(
    pool: asyncpg.Pool | None, addresses: Iterable[object]
) -> dict[str, str]:
    """``{lower-case address: name}`` of the mailboxes among ``addresses`` that get no mail."""
    normalised = _normalised(addresses)
    declared = {a: a.partition("@")[0] for a in normalised if a in UNREADABLE_MAILBOXES}
    return declared | await closed_accounts(pool, normalised)


async def closed_accounts(pool: asyncpg.Pool | None, addresses: Iterable[object]) -> dict[str, str]:
    """``{lower-case address: name}`` of the closed accounts among ``addresses``.

    Only company addresses are looked up: any other address never reaches the query.
    """
    normalised = _normalised(addresses)
    wanted = sorted(a for a in normalised if a.endswith("@balizero.com"))
    if pool is None or not wanted:
        return {}

    async def read() -> list:
        async with pool.acquire() as conn:
            return await conn.fetch(_CLOSED_SQL, wanted, sorted(GROUP_STAFF_ROLES))

    try:
        # Not wait_for: it waits for the cancelled reading, and a server that has gone mute holds
        # that one too.
        task = asyncio.ensure_future(read())
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        done, _ = await asyncio.wait({task}, timeout=_LOOKUP_TIMEOUT_SECONDS)
        if not done:
            task.cancel()
            raise TimeoutError
        rows = task.result()
        return {
            r["email"]: " ".join((r["full_name"] or "").split()) or r["email"].partition("@")[0]
            for r in rows
        }
    except Exception as exc:
        logger.warning("closed account lookup failed: %s", type(exc).__name__)
        return {}
