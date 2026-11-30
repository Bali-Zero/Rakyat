"""Reply obligations are independent of message read receipts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import asyncpg

_PENDING_QUERY = """
    SELECT c.id AS client_id, c.full_name AS client_name,{assignee}
           COUNT(pm.id) AS pending_count, COUNT(*) OVER () AS total_pending
    FROM clients c
    JOIN portal_messages pm ON pm.client_id = c.id
    WHERE c.deleted_at IS NULL AND pm.direction = 'client_to_team'
      AND pm.is_system_generated = FALSE
      -- The historical profile-update writer used this non-email sentinel.
      AND COALESCE(pm.sent_by, '') <> 'portal'
      {assignment}
      AND NOT EXISTS (
          SELECT 1 FROM portal_messages reply
          WHERE reply.client_id = pm.client_id
            AND reply.direction = 'team_to_client'
            AND reply.is_system_generated = FALSE
            AND (reply.created_at, reply.id) > (pm.created_at, pm.id)
      )
    GROUP BY c.id, c.full_name{assignee_group}
    ORDER BY MIN(pm.created_at), c.id
    LIMIT 10
"""

#: Everything outside the caller's own book, unassigned clients included.
_NOT_OWN = "AND NOT (LOWER(COALESCE(c.assigned_to, '')) = ANY($1::text[]))"

#: Who holds the client: the staff name, else the stored address; NULL when unassigned.
_ASSIGNEE = """
           COALESCE(
               (SELECT COALESCE(NULLIF(tm.full_name, ''), NULLIF(tm.name, ''))
                FROM team_members tm
                WHERE LOWER(tm.email) = LOWER(c.assigned_to)
                ORDER BY tm.active DESC
                LIMIT 1),
               NULLIF(c.assigned_to, '')
           ) AS assigned_to_name,"""


def pending_reply_query(assigned_filter: list[str] | None) -> tuple[str, tuple[list[str], ...]]:
    """Keep the total and visible rows under the same assignment restriction."""
    assignment = "AND LOWER(c.assigned_to) = ANY($1::text[])" if assigned_filter is not None else ""
    return _PENDING_QUERY.format(assignment=assignment, assignee="", assignee_group=""), (
        () if assigned_filter is None else (assigned_filter,)
    )


async def get_pending_replies(
    conn: asyncpg.Connection, assigned_filter: list[str] | None
) -> dict[str, Any]:
    query, params = pending_reply_query(assigned_filter)
    rows = await conn.fetch(query, *params)
    return {
        "total_pending": int(rows[0]["total_pending"]) if rows else 0,
        "pending_by_client": [
            {
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "pending_count": row["pending_count"],
            }
            for row in rows
        ],
    }


def team_pending_reply_query(own: list[str]) -> tuple[str, tuple[list[str]]]:
    """Conversations whose assignee is outside ``own``, each with that assignee's name."""
    return (
        _PENDING_QUERY.format(
            assignment=_NOT_OWN, assignee=_ASSIGNEE, assignee_group=", c.assigned_to"
        ),
        (own,),
    )


async def get_team_pending_replies(conn: asyncpg.Connection, own: list[str]) -> dict[str, Any]:
    """The rest of the book, for a caller who sees all of it: oversight, not their reminder."""
    query, params = team_pending_reply_query(own)
    rows = await conn.fetch(query, *params)
    return {
        "team_total_pending": int(rows[0]["total_pending"]) if rows else 0,
        "team_pending_by_client": [
            {
                "client_id": row["client_id"],
                "client_name": row["client_name"],
                "pending_count": row["pending_count"],
                "assigned_to_name": row["assigned_to_name"],
            }
            for row in rows
        ],
    }
