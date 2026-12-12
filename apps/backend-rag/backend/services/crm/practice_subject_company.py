"""The subject company of a practice (D3c-a): the company the practice is ABOUT.

It is chosen by staff among the companies that are actively linked to the practice's client. It is not
the company the invoice is addressed to (``practices.invoice_company_id``): nothing here reads or writes
that column. A practice has at most one subject, and no practice has one until a person sets it.

A write locks the practice row first, then decides on the locked row, then writes. None of the
functions opens a transaction of its own: the route does, so that the lock, the decision and the
write are one unit. Reads are never refused.

A practice that holds a live period (``practice_periods``, B3-2) cannot change or lose its company: both writes
refuse ``period_claimed`` until the period is released.

Both writes end, as their last step, the company-file confirmations of any company but the new
subject (``practice_company_withdrawal``), in the same transaction.
"""

from __future__ import annotations

from typing import Any

import asyncpg

from backend.services.crm.practice_cases import _state, lock_practices
from backend.services.crm.practice_company_withdrawal import withdraw_other_company

# The one definition of an ACTIVE link between a client and a company, as the invoice-company code
# decides it (``search_companies`` in services/invoicing/invoice_company.py, and the Python test in
# ``suggest``): no status or the status 'active', and no end date. The link table is always aliased
# ``l`` in the statements below.
ACTIVE_LINK_SQL = "(l.status IS NULL OR l.status = 'active') AND l.end_date IS NULL"


class SubjectRefused(Exception):
    """The write is refused; ``code`` is what the API client switches on. Nothing was written."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


async def _candidates(conn: asyncpg.Connection, client_id: int | None, subject: int | None) -> list:
    if client_id is None:
        return []
    rows = await conn.fetch(
        f"""
        SELECT l.company_id, c.company_name, l.role
        FROM client_company_links l
        JOIN companies c ON c.id = l.company_id
        WHERE l.client_id = $1 AND {ACTIVE_LINK_SQL}
        ORDER BY c.company_name, l.company_id, l.id
        """,
        client_id,
    )
    seen: set[int] = set()
    candidates: list[dict[str, Any]] = []
    for row in rows:
        if row["company_id"] in seen:
            continue
        seen.add(row["company_id"])
        candidates.append(
            {
                "company_id": row["company_id"],
                "company_name": row["company_name"],
                "role": row["role"],
                "is_subject": row["company_id"] == subject,
            }
        )
    return candidates


async def subject_of_practice(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any] | None:
    """The subject of the practice and the companies it could be; None when there is no such practice.

    A stored subject whose link is no longer active is kept and shown with ``linked`` false.
    """
    practice = await conn.fetchrow("SELECT id, client_id FROM practices WHERE id = $1", practice_id)
    if practice is None:
        return None
    row = await conn.fetchrow(
        f"""
        SELECT s.company_id, c.company_name, s.set_by, s.set_at,
               EXISTS (
                   SELECT 1 FROM client_company_links l
                   WHERE l.client_id = $2 AND l.company_id = s.company_id AND {ACTIVE_LINK_SQL}
               ) AS linked
        FROM practice_subject_company s
        JOIN companies c ON c.id = s.company_id
        WHERE s.practice_id = $1
        """,
        practice_id,
        practice["client_id"],
    )
    subject = None
    if row is not None:
        subject = {
            "company_id": row["company_id"],
            "company_name": row["company_name"],
            "linked": bool(row["linked"]),
            "set_by": row["set_by"],
            "set_at": row["set_at"].isoformat(),
        }
    return {
        "subject": subject,
        "candidates": await _candidates(
            conn, practice["client_id"], subject["company_id"] if subject else None
        ),
    }


async def _open_locked_practice(conn: asyncpg.Connection, practice_id: int) -> asyncpg.Record:
    practice = (await lock_practices(conn, [practice_id])).get(practice_id)
    if practice is None:
        raise SubjectRefused("practice_not_found", "Practice not found")
    if _state(practice["status"]) != "open":
        raise SubjectRefused(
            "practice_closed", "This practice is closed: its subject company cannot be changed."
        )
    return practice


_PERIOD_CLAIMED = "This practice holds a period for its company: release the period first."


async def _holds_live_period(
    conn: asyncpg.Connection, practice_id: int, other_than: int | None = None
) -> bool:
    """A live claim of the practice, on any company but ``other_than`` (None: any company at all)."""
    return bool(
        await conn.fetchval(
            """
            SELECT 1 FROM practice_periods
            WHERE practice_id = $1 AND released_at IS NULL AND ($2::int IS NULL OR company_id <> $2)
            LIMIT 1
            """,
            practice_id,
            other_than,
        )
    )


async def _read(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any]:
    result = await subject_of_practice(conn, practice_id)
    if result is None:
        raise SubjectRefused("practice_not_found", "Practice not found")
    return result


async def set_subject(
    conn: asyncpg.Connection, practice_id: int, company_id: int, actor: str
) -> dict[str, Any]:
    """Make the company the subject of the practice, replacing the one there; return the read.

    The company must exist and be actively linked to the practice's client. Setting the company that
    already is the subject is not an error: it refreshes ``set_by`` and ``set_at``.
    """
    practice = await _open_locked_practice(conn, practice_id)
    if await _holds_live_period(conn, practice_id, company_id):
        raise SubjectRefused("period_claimed", _PERIOD_CLAIMED)
    if await conn.fetchval("SELECT id FROM companies WHERE id = $1", company_id) is None:
        raise SubjectRefused("company_not_found", "Company not found")
    linked = await conn.fetchval(
        f"""
        SELECT 1 FROM client_company_links l
        WHERE l.client_id = $1 AND l.company_id = $2 AND {ACTIVE_LINK_SQL}
        LIMIT 1
        """,
        practice["client_id"],
        company_id,
    )
    if linked is None:
        raise SubjectRefused(
            "company_not_linked", "This company is not linked to the client of this practice."
        )
    await conn.execute(
        """
        INSERT INTO practice_subject_company (practice_id, company_id, set_by)
        VALUES ($1, $2, $3)
        ON CONFLICT (practice_id) DO UPDATE
        SET company_id = EXCLUDED.company_id, set_by = EXCLUDED.set_by, set_at = now()
        """,
        practice_id,
        company_id,
        actor,
    )
    await withdraw_other_company(conn, practice_id, company_id)
    return await _read(conn, practice_id)


async def clear_subject(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any]:
    """Take the subject company off the practice (clearing twice is not an error); return the read."""
    await _open_locked_practice(conn, practice_id)
    if await _holds_live_period(conn, practice_id):
        raise SubjectRefused("period_claimed", _PERIOD_CLAIMED)
    await conn.execute("DELETE FROM practice_subject_company WHERE practice_id = $1", practice_id)
    await withdraw_other_company(conn, practice_id, None)
    return await _read(conn, practice_id)
