"""What was opened from a link of a practice (D5b-B): the queries of the one-click opening.

The opening itself (locks, refusals, the creation, the case, the subject) is run by the router in one
transaction, because the creation lives there. This module holds what both the opening and the read
of ``leads-to`` need: the scope of a practice (its case), the openings that count, the visibility rule
applied to an entry, the row that records an opening, and ``opened_by_link`` for the read.

An opening is OPENED when its practice is not cancelled (``_state``, both spellings). The visibility
rule is the one of the case read: the caller must be able to see the opened practice AND the practice
it was opened from.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

import asyncpg

from backend.services.crm.practice_cases import Viewer, _state, _visible_ids

_SCOPE_SQL = """
SELECT m2.practice_id FROM practice_case_members m
JOIN practice_case_members m2 ON m2.case_id = m.case_id
WHERE m.practice_id = $1
"""

_OPENINGS_SQL = """
SELECT o.id, o.link_id, o.practice_id AS from_practice_id, o.opened_practice_id, o.opened_at,
       p.status, pt.code, pt.name
FROM practice_link_openings o
JOIN practices p ON p.id = o.opened_practice_id
LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
WHERE o.link_id = ANY($1::bigint[]) AND o.practice_id = ANY($2::int[])
ORDER BY o.opened_at, o.id
"""

_REPLAY_SQL = """
SELECT practice_id, link_id, opened_practice_id FROM practice_link_openings WHERE request_id = $1
"""

_RECORD_SQL = """
INSERT INTO practice_link_openings
    (practice_id, link_id, request_id, opened_practice_id, acknowledged_early, notify_requested,
     opened_by)
VALUES ($1, $2, $3, $4, $5, $6, $7)
"""


async def scope_of(
    conn: asyncpg.Connection, practice_id: int
) -> tuple[int | None, int | None, set[int]]:
    """The client of the practice, its case id and the ids of the practices of that case (the
    practice itself included), read without a lock: ``(None, None, set())`` when there is none."""
    client_id = await conn.fetchval("SELECT client_id FROM practices WHERE id = $1", practice_id)
    members = {row["practice_id"] for row in await conn.fetch(_SCOPE_SQL, practice_id)}
    case_id = await conn.fetchval(
        "SELECT case_id FROM practice_case_members WHERE practice_id = $1", practice_id
    )
    return client_id, case_id, members


async def replay_of(conn: asyncpg.Connection, request_id: UUID) -> asyncpg.Record | None:
    """The opening this ``request_id`` already made, or None."""
    return await conn.fetchrow(_REPLAY_SQL, request_id)


async def _entries(
    conn: asyncpg.Connection, link_ids: list[int], practice_id: int, scope: Iterable[int]
) -> list[asyncpg.Record]:
    """The openings of these links made from the practice or from the practices of ``scope``,
    whose opened practice is not cancelled, oldest first (the read's order)."""
    rows = await conn.fetch(_OPENINGS_SQL, link_ids, sorted({practice_id, *scope}))
    return [row for row in rows if _state(row["status"]) != "cancelled"]


async def _seen(conn: asyncpg.Connection, rows: list[asyncpg.Record], viewer: Viewer) -> set[int]:
    ids = sorted({r["opened_practice_id"] for r in rows} | {r["from_practice_id"] for r in rows})
    return await _visible_ids(conn, ids, viewer) if ids else set()


async def sees_both(conn: asyncpg.Connection, viewer: Viewer, opened_id: int, from_id: int) -> bool:
    """Whether the viewer may see the opened practice and the practice it was opened from."""
    return {opened_id, from_id} <= await _visible_ids(conn, [opened_id, from_id], viewer)


def may_see(row: asyncpg.Record, seen: set[int]) -> bool:
    """Both the opened practice and the one it was opened from are in ``seen``."""
    return row["opened_practice_id"] in seen and row["from_practice_id"] in seen


async def counting_openings(
    conn: asyncpg.Connection, link_id: int, practice_id: int, scope: Iterable[int], viewer: Viewer
) -> tuple[asyncpg.Record | None, bool]:
    """The oldest opening of this link that counts for the one-per-case rule (from the practice or
    from any practice of ``scope``, not cancelled; counted whether the caller may see it or not) and
    whether the caller may see it. ``(None, False)`` when none counts."""
    rows = await _entries(conn, [link_id], practice_id, scope)
    if not rows:
        return None, False
    return rows[0], may_see(rows[0], await _seen(conn, rows[:1], viewer))


async def placement_of(
    conn: asyncpg.Connection, opened_id: int, case_id: int | None
) -> tuple[bool, bool]:
    """Whether the practice is in the case ``case_id`` today and whether it has a subject company."""
    in_case = case_id is not None and bool(
        await conn.fetchval(
            "SELECT 1 FROM practice_case_members WHERE practice_id = $1 AND case_id = $2",
            opened_id,
            case_id,
        )
    )
    has_subject = bool(
        await conn.fetchval(
            "SELECT 1 FROM practice_subject_company WHERE practice_id = $1", opened_id
        )
    )
    return in_case, has_subject


async def record_opening(
    conn: asyncpg.Connection,
    source_id: int,
    link_id: int,
    request_id: UUID,
    opened_id: int,
    acknowledged_early: bool,
    notify_requested: bool,
    opened_by: str,
) -> None:
    """Write the row of an opening and take back the decision on this source and link, if any. A
    ``request_id`` already used raises ``asyncpg.UniqueViolationError`` for the caller to name."""
    await conn.execute(
        _RECORD_SQL,
        source_id,
        link_id,
        request_id,
        opened_id,
        acknowledged_early,
        notify_requested,
        opened_by,
    )
    await conn.execute(
        "DELETE FROM practice_link_decisions WHERE practice_id = $1 AND link_id = $2",
        source_id,
        link_id,
    )


async def opened_by_link(
    conn: asyncpg.Connection, practice_id: int, links: list[dict[str, Any]], viewer: Viewer | None
) -> dict[int, list[dict[str, Any]]]:
    """For the read: what was opened from each link, by link id. A link that is one per case also
    shows what was opened from the other practices of the practice's case. An entry the viewer may
    not see (the opened practice or the one it was opened from) is not listed; no viewer, no entry.
    One query for the openings, one for the case, one for visibility."""
    if viewer is None or not links:
        return {}
    scope = {row["practice_id"] for row in await conn.fetch(_SCOPE_SQL, practice_id)}
    rows = await _entries(conn, [link["id"] for link in links], practice_id, scope)
    seen = await _seen(conn, rows, viewer)
    one_per = {link["id"]: link["one_per"] for link in links}
    shown: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        if row["from_practice_id"] != practice_id and one_per[row["link_id"]] != "case":
            continue
        if not may_see(row, seen):
            continue
        shown.setdefault(row["link_id"], []).append(
            {
                "practice_id": row["opened_practice_id"],
                "from_practice_id": row["from_practice_id"],
                "code": row["code"],
                "name": row["name"],
                "status": row["status"],
                "opened_at": row["opened_at"].isoformat(),
            }
        )
    return shown
