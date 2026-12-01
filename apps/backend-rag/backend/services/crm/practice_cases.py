"""The case of a practice (D3a): the practices that serve one goal of one party, grouped by staff.

A case is PROPOSED and CONFIRMED by a person, never automatic. A practice is in one case at most; a
case is not a history. "Closed" is the one rule of the card documents (``_is_closed``): a practice is
done when its status is ``completed``, cancelled when it is ``cancelled``/``canceled``, open otherwise.

Two rules belong to the caller and arrive through ``Viewer``: who may SEE a practice (the
process-visibility rule: ``owners`` is what ``process_assignees`` answered, applied here with
``assignment_clause``) and who may CHANGE it (``can_change``, the router's ownership decision). The
service writes neither rule a second time and imports nothing from a router.

Every write runs in one transaction that first locks the practices it touches in ascending id order,
then decides on the locked rows, then writes; at most one case row is locked, always after them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

import asyncpg

from backend.app.deps.process_access import assignment_clause
from backend.services.crm.card_documents import _is_closed

MAX_OTHERS = 20


class CaseRefused(Exception):
    """The write is refused; ``code`` is what the API client switches on. Nothing was written."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Viewer:
    """What the caller decided about the person asking: ``owners`` is the visibility scope (None means
    unrestricted, a list is matched against ``assigned_to``); ``can_change(created_by, assigned_to)``
    says whether that person is admin, creator or assignee of a practice."""

    owners: list[str] | None
    can_change: Callable[[str | None, str | None], bool]


def _state(status: str | None) -> str:
    if not _is_closed(status):
        return "open"
    return "done" if (status or "").strip().lower() == "completed" else "cancelled"


def _refuse_not_available() -> CaseRefused:
    return CaseRefused("not_available", "These practices cannot be put in one case.")


async def lock_practices(conn: asyncpg.Connection, ids: Iterable[int]) -> dict[int, asyncpg.Record]:
    """Lock the practices in ascending id order and return their current rows by id."""
    rows = await conn.fetch(
        """
        SELECT p.id, p.status, p.client_id, p.created_by, p.assigned_to
        FROM practices p
        WHERE p.id = ANY($1::int[])
        ORDER BY p.id
        FOR UPDATE
        """,
        sorted(set(ids)),
    )
    return {row["id"]: row for row in rows}


async def _visible_ids(conn: asyncpg.Connection, ids: list[int], viewer: Viewer) -> set[int]:
    params: list[Any] = [ids]
    clause = assignment_clause(viewer.owners, params)
    rows = await conn.fetch(
        "SELECT p.id FROM practices p WHERE p.id = ANY($1::int[])" + clause, *params
    )
    return {row["id"] for row in rows}


async def _memberships(conn: asyncpg.Connection, ids: list[int]) -> set[int]:
    rows = await conn.fetch(
        "SELECT practice_id FROM practice_case_members WHERE practice_id = ANY($1::int[])", ids
    )
    return {row["practice_id"] for row in rows}


async def _open_locked_practice(
    conn: asyncpg.Connection, practice_id: int, *, needs_open: bool = True
) -> asyncpg.Record:
    locked = await lock_practices(conn, [practice_id])
    practice = locked.get(practice_id)
    if practice is None:
        raise CaseRefused("practice_not_found", "Practice not found")
    if needs_open and _is_closed(practice["status"]):
        raise CaseRefused("practice_closed", "This practice is closed: it cannot be put in a case.")
    return practice


def _member_dict(row: asyncpg.Record, this: int) -> dict[str, Any]:
    return {
        "practice_id": row["id"],
        "practice_type_name": row["practice_type_name"],
        "status": row["status"],
        "state": _state(row["status"]),
        "for": row["for_name"],
        "is_this": row["id"] == this,
    }


async def _case_read(
    conn: asyncpg.Connection, case_id: int, practice_id: int, viewer: Viewer
) -> dict[str, Any] | None:
    title = await conn.fetchval("SELECT title FROM practice_cases WHERE id = $1", case_id)
    if title is None:
        return None
    params: list[Any] = [case_id]
    clause = assignment_clause(viewer.owners, params, "p.assigned_to")
    rows = await conn.fetch(
        f"""
        SELECT p.id, p.status, pt.name AS practice_type_name, fm.full_name AS for_name
        FROM practice_case_members m
        JOIN practices p ON p.id = m.practice_id
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN client_family_members fm ON fm.id = p.family_member_id
        WHERE m.case_id = $1{clause}
        ORDER BY p.id
        """,
        *params,
    )
    members = [_member_dict(row, practice_id) for row in rows]
    return {
        "id": case_id,
        "title": title,
        "done": sum(1 for m in members if m["state"] == "done"),
        "total": sum(1 for m in members if m["state"] != "cancelled"),
        "members": members,
    }


async def _candidates(
    conn: asyncpg.Connection, practice: asyncpg.Record, viewer: Viewer
) -> list[dict[str, Any]]:
    params: list[Any] = [practice["client_id"], practice["id"]]
    clause = assignment_clause(viewer.owners, params, "p.assigned_to")
    rows = await conn.fetch(
        f"""
        SELECT p.id, p.status, p.created_by, p.assigned_to,
               pt.name AS practice_type_name, fm.full_name AS for_name
        FROM practices p
        LEFT JOIN practice_types pt ON pt.id = p.practice_type_id
        LEFT JOIN client_family_members fm ON fm.id = p.family_member_id
        WHERE p.client_id = $1 AND p.id <> $2
          AND NOT EXISTS (SELECT 1 FROM practice_case_members m WHERE m.practice_id = p.id){clause}
        ORDER BY p.id
        """,
        *params,
    )
    return [
        {
            "practice_id": row["id"],
            "practice_type_name": row["practice_type_name"],
            "status": row["status"],
            "for": row["for_name"],
        }
        for row in rows
        if _state(row["status"]) == "open"
        and viewer.can_change(row["created_by"], row["assigned_to"])
    ]


async def _joinable_cases(
    conn: asyncpg.Connection, client_id: int, viewer: Viewer
) -> list[dict[str, Any]]:
    params: list[Any] = [client_id]
    inner = assignment_clause(viewer.owners, params, "q.assigned_to")
    outer = assignment_clause(viewer.owners, params, "p.assigned_to")
    rows = await conn.fetch(
        f"""
        SELECT c.id AS case_id, c.title, p.client_id, p.status
        FROM practice_cases c
        JOIN practice_case_members m ON m.case_id = c.id
        JOIN practices p ON p.id = m.practice_id
        WHERE c.id IN (
            SELECT n.case_id FROM practice_case_members n
            JOIN practices q ON q.id = n.practice_id
            WHERE q.client_id = $1{inner}
        ){outer}
        ORDER BY c.id, p.id
        """,
        *params,
    )
    cases: dict[int, dict[str, Any]] = {}
    for row in rows:
        entry = cases.setdefault(
            row["case_id"],
            {"id": row["case_id"], "title": row["title"], "total": 0, "joinable": False},
        )
        state = _state(row["status"])
        if state != "cancelled":
            entry["total"] += 1
        if state == "open" and row["client_id"] == client_id:
            entry["joinable"] = True
    return [
        {"id": c["id"], "title": c["title"], "total": c["total"]}
        for c in cases.values()
        if c["joinable"]
    ]


async def case_of_practice(
    conn: asyncpg.Connection, practice_id: int, viewer: Viewer
) -> dict[str, Any] | None:
    """The case of the practice, or what could be proposed for it, as the viewer may see it.

    None when the practice does not exist. Writes nothing.
    """
    practice = await conn.fetchrow(
        "SELECT id, status, client_id, created_by, assigned_to FROM practices WHERE id = $1",
        practice_id,
    )
    if practice is None:
        return None
    case_id = await conn.fetchval(
        "SELECT case_id FROM practice_case_members WHERE practice_id = $1", practice_id
    )
    if case_id is not None:
        return {"case": await _case_read(conn, case_id, practice_id, viewer), "proposal": None}
    result: dict[str, Any] = {"case": None, "proposal": None}
    if _state(practice["status"]) != "open" or practice["client_id"] is None:
        return result
    if not viewer.can_change(practice["created_by"], practice["assigned_to"]):
        return result
    candidates = await _candidates(conn, practice, viewer)
    cases = await _joinable_cases(conn, practice["client_id"], viewer)
    if not candidates and not cases:
        return result
    declined = await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM practice_case_declines WHERE practice_id = $1)", practice_id
    )
    result["proposal"] = {"declined": bool(declined), "cases": cases, "candidates": candidates}
    return result


async def create_case(
    conn: asyncpg.Connection,
    practice_id: int,
    title: str,
    others: list[int],
    actor: str,
    viewer: Viewer,
) -> dict[str, Any]:
    """Make a case of the practice and 1 to 20 others of the same client; return the read.

    A refusal on ``others`` is always ``not_available``, whichever rule or id it was: it must not
    tell a caller that a practice he cannot see exists.
    """
    async with conn.transaction():
        ids = sorted({practice_id, *others})
        locked = await lock_practices(conn, ids)
        practice = locked.get(practice_id)
        if practice is None:
            raise CaseRefused("practice_not_found", "Practice not found")
        if _is_closed(practice["status"]):
            raise CaseRefused(
                "practice_closed", "This practice is closed: it cannot be put in a case."
            )
        grouped = await _memberships(conn, ids)
        if practice_id in grouped:
            raise CaseRefused("already_in_a_case", "This practice is already in a case.")
        if not 1 <= len(others) <= MAX_OTHERS or len(set(others)) != len(others):
            raise _refuse_not_available()
        if practice_id in others:
            raise _refuse_not_available()
        visible = await _visible_ids(conn, list(others), viewer)
        for other in others:
            row = locked.get(other)
            if (
                row is None
                or other not in visible
                or not viewer.can_change(row["created_by"], row["assigned_to"])
                or practice["client_id"] is None
                or row["client_id"] != practice["client_id"]
                or _is_closed(row["status"])
                or other in grouped
            ):
                raise _refuse_not_available()
        case_id = await conn.fetchval(
            "INSERT INTO practice_cases (title, created_by) VALUES ($1, $2) RETURNING id",
            title.strip(),
            actor,
        )
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) "
            "SELECT $1, unnest($2::int[]), $3",
            case_id,
            ids,
            actor,
        )
        await conn.execute(
            "DELETE FROM practice_case_declines WHERE practice_id = ANY($1::int[])", ids
        )
        return await _after_write(conn, practice_id, viewer)


async def join_case(
    conn: asyncpg.Connection, practice_id: int, case_id: int, actor: str, viewer: Viewer
) -> dict[str, Any]:
    """Put the practice in an existing case that has an open member of the same client the caller
    may see; return the read."""
    async with conn.transaction():
        practice = await _open_locked_practice(conn, practice_id)
        if await _memberships(conn, [practice_id]):
            raise CaseRefused("already_in_a_case", "This practice is already in a case.")
        refused = CaseRefused("case_not_available", "This case is not available.")
        if (
            await conn.fetchval("SELECT id FROM practice_cases WHERE id = $1 FOR UPDATE", case_id)
            is None
        ):
            raise refused
        if practice["client_id"] is None or not any(
            c["id"] == case_id for c in await _joinable_cases(conn, practice["client_id"], viewer)
        ):
            raise refused
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            case_id,
            practice_id,
            actor,
        )
        await conn.execute("DELETE FROM practice_case_declines WHERE practice_id = $1", practice_id)
        return await _after_write(conn, practice_id, viewer)


async def leave_case(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any]:
    """Take the practice out of its case (a closed practice may leave); the case goes with its last
    member. Nobody else's membership is touched."""
    async with conn.transaction():
        await _open_locked_practice(conn, practice_id, needs_open=False)
        case_id = await conn.fetchval(
            "SELECT case_id FROM practice_case_members WHERE practice_id = $1", practice_id
        )
        if case_id is None:
            raise CaseRefused("not_in_a_case", "This practice is not in a case.")
        await conn.execute("SELECT id FROM practice_cases WHERE id = $1 FOR UPDATE", case_id)
        await conn.execute("DELETE FROM practice_case_members WHERE practice_id = $1", practice_id)
        left = await conn.fetchval(
            "SELECT count(*) FROM practice_case_members WHERE case_id = $1", case_id
        )
        if left == 0:
            await conn.execute("DELETE FROM practice_cases WHERE id = $1", case_id)
        return {"left": True, "case_deleted": left == 0}


async def decline_case(conn: asyncpg.Connection, practice_id: int, actor: str) -> dict[str, Any]:
    """Remember that this practice stays on its own; the same call twice changes nothing."""
    async with conn.transaction():
        await _open_locked_practice(conn, practice_id)
        if await _memberships(conn, [practice_id]):
            raise CaseRefused("already_in_a_case", "This practice is already in a case.")
        await conn.execute(
            "INSERT INTO practice_case_declines (practice_id, declined_by) VALUES ($1, $2) "
            "ON CONFLICT (practice_id) DO NOTHING",
            practice_id,
            actor,
        )
        return {"declined": True}


async def _after_write(
    conn: asyncpg.Connection, practice_id: int, viewer: Viewer
) -> dict[str, Any]:
    result = await case_of_practice(conn, practice_id, viewer)
    if result is None:
        raise CaseRefused("practice_not_found", "Practice not found")
    return result
