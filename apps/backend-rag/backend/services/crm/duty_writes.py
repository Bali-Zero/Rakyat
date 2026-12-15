"""The duty writes (B3-4): open a period of a company's duty from the desk, and decide on a company's duty.

open_duty creates a practice, its subject company and its claim in the caller's transaction, through
create_practice_on (passed in by the route) and claim_period (the one function that inserts a claim). decide_duty
appends one row to company_duty_decisions. Both lock the company row first (FOR NO KEY UPDATE: two writes on one
company run one after the other, and the key-share locks of foreign keys are not blocked), answer a replayed
request_id with the first answer, then check, then write. Neither opens a transaction: the route does. The scope is
the desk's (spec 5.7): a person may write what the desk would show them.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

import asyncpg

from backend.app.utils.service_accounts import TEAM_ROLES
from backend.services.crm.duty_reads import (
    _iso,
    _proposal_visible,
    company_is_active,
    routed_consultant,
)
from backend.services.crm.practice_cases import Viewer, _state, _visible_ids
from backend.services.crm.practice_periods import PeriodRefused, claim_period, write_unit_of
from backend.services.crm.practice_subject_company import ACTIVE_LINK_SQL


class DutyRefused(Exception):
    """The write is refused; ``code`` is what the API client switches on, and nothing was written once the route rolls
    back. ``holder`` only on period_already_claimed, only when the viewer may see that practice. The code
    ``not_found`` is the scope's 404."""

    def __init__(self, code: str, message: str, holder: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.holder = code, message, holder


Creator = Callable[[asyncpg.Connection, int, str, str | None], Awaitable[int]]
"""(conn, client_id, practice_type_code, assigned_to) -> the new practice's id."""


def _no_change(_created_by: str | None, _assigned_to: str | None) -> bool:
    return False  # Viewer.can_change: neither claim_period nor _visible_ids reads it


async def _lock_company(conn: asyncpg.Connection, company_id: int) -> asyncpg.Record:
    company = await conn.fetchrow(
        "SELECT id, status FROM companies WHERE id = $1 FOR NO KEY UPDATE", company_id
    )
    if company is None:
        raise DutyRefused("company_not_found", "Company not found")
    return company


async def _check_duty(conn: asyncpg.Connection, duty_key: str, period_key: str) -> None:
    duty = await conn.fetchrow("SELECT key, unit FROM duty_kinds WHERE key = $1", duty_key)
    if duty is None:
        raise DutyRefused("duty_not_found", "Duty not found")
    if write_unit_of(period_key) != duty["unit"]:
        raise DutyRefused(
            "period_unit_mismatch",
            f"This duty is kept by the {duty['unit']}: {period_key!r} is not one.",
        )


async def _check_scope(
    conn: asyncpg.Connection,
    owners: list[str] | None,
    grant: str,
    company_id: int,
    duty_key: str,
) -> dict[str, Any] | None:
    """The desk's scope of this company and duty (5.7); returns the routed consultant."""
    routed = await routed_consultant(conn, company_id, duty_key)
    if not _proposal_visible(owners, grant, routed):
        raise DutyRefused("not_found", "Not found")
    return routed


async def _claim_view(
    conn: asyncpg.Connection, practice_id: int, company_id: int, duty_key: str, period_key: str
) -> dict[str, Any] | None:
    claim = await conn.fetchrow(
        """
        SELECT id, released_at, fiscal_year_end_at_claim FROM practice_periods
        WHERE practice_id = $1 AND company_id = $2 AND duty_key = $3 AND period_key = $4
        ORDER BY id DESC LIMIT 1
        """,
        practice_id,
        company_id,
        duty_key,
        period_key,
    )
    if claim is None:
        return None
    return {
        "claim_id": claim["id"],
        "live": claim["released_at"] is None,
        "fiscal_year_end_at_claim": claim["fiscal_year_end_at_claim"],
    }


async def _opening_answer(
    conn: asyncpg.Connection,
    practice_id: int,
    company_id: int,
    duty_key: str,
    period_key: str,
    *,
    already: bool,
) -> dict[str, Any] | None:
    practice = await conn.fetchrow(
        "SELECT client_id, practice_type_id, assigned_to FROM practices WHERE id = $1", practice_id
    )
    claim = await _claim_view(conn, practice_id, company_id, duty_key, period_key)
    if practice is None or claim is None:
        return None
    return {
        "practice_id": practice_id,
        "already": already,
        "client_id": practice["client_id"],
        "company_id": company_id,
        "duty_key": duty_key,
        "period_key": period_key,
        "practice_type_id": practice["practice_type_id"],
        "assigned_to": practice["assigned_to"],
        "claim": claim,
    }


async def _resolve_assignee(
    conn: asyncpg.Connection, routed: dict[str, Any] | None, given: str | None
) -> str | None:
    """5.5: absent or null is the routed consultant, else no one; a given address must be the routed consultant or
    an active member of the tax team."""
    if given is None:
        return routed["email"] if routed else None
    email = given.strip().lower()
    if routed is not None and routed["email"] == email:
        return email
    member = await conn.fetchval(
        """
        SELECT 1 FROM team_members
        WHERE active AND LOWER(BTRIM(role)) = ANY($2::text[]) AND LOWER(BTRIM(department)) = 'tax'
          AND LOWER(BTRIM(email)) = $1
        """,
        email,
        sorted(TEAM_ROLES),
    )
    if member is None:
        raise DutyRefused(
            "assignee_not_allowed",
            "Assign the proposal's consultant or an active member of the tax team.",
        )
    return email


async def open_duty(
    conn: asyncpg.Connection,
    *,
    owners: list[str] | None,
    grant: str,
    actor: str,
    client_id: int,
    company_id: int,
    duty_key: str,
    period_key: str,
    practice_type_id: int,
    assigned_to: str | None,
    request_id: UUID,
    create: Creator,
) -> tuple[dict[str, Any], bool]:
    """Open one period of one company's duty: a new practice of the chosen type for the chosen client, its subject
    company and its claim. Returns the answer and whether this request created it (False: a replay)."""
    viewer = Viewer(owners, _no_change)
    company = await _lock_company(conn, company_id)

    replayed = await conn.fetchval(
        "SELECT practice_id FROM duty_open_requests WHERE request_id = $1", request_id
    )
    if replayed is not None:
        first = await _opening_answer(
            conn, replayed, company_id, duty_key, period_key, already=True
        )
        if first is None or first["client_id"] != client_id:
            raise DutyRefused("request_id_reused", "This request id opened another period.")
        if replayed not in await _visible_ids(conn, [replayed], viewer):
            raise DutyRefused(
                "period_already_claimed", "Another practice already holds this period."
            )
        return first, False

    await _check_duty(conn, duty_key, period_key)
    routed = await _check_scope(conn, owners, grant, company_id, duty_key)
    if not company_is_active(company["status"]):
        raise DutyRefused(
            "company_inactive", "This company is inactive: nothing can be opened for it."
        )
    linked = await conn.fetchval(
        f"""
        SELECT 1 FROM client_company_links l
        WHERE l.client_id = $1 AND l.company_id = $2 AND {ACTIVE_LINK_SQL}
        LIMIT 1
        """,
        client_id,
        company_id,
    )
    if linked is None:
        raise DutyRefused("company_not_linked", "This company is not linked to this client.")
    claimer = await conn.fetchrow(
        """
        SELECT pt.code, pt.is_active FROM duty_claimers dc
        JOIN practice_types pt ON pt.id = dc.practice_type_id
        WHERE dc.duty_key = $1 AND dc.practice_type_id = $2
        """,
        duty_key,
        practice_type_id,
    )
    if claimer is None:
        raise DutyRefused(
            "type_not_claimer", "A practice of this type cannot hold a period of this duty."
        )
    if not claimer["is_active"]:
        raise DutyRefused("type_retired", "This service is retired: open one of the active ones.")
    assignee = await _resolve_assignee(conn, routed, assigned_to)

    holder = await conn.fetchrow(
        """
        SELECT pp.practice_id, p.status FROM practice_periods pp
        JOIN practices p ON p.id = pp.practice_id
        WHERE pp.company_id = $1 AND pp.duty_key = $2 AND pp.period_key = $3 AND pp.released_at IS NULL
        """,
        company_id,
        duty_key,
        period_key,
    )
    if holder is not None and _state(holder["status"]) != "cancelled":
        visible = holder["practice_id"] in await _visible_ids(conn, [holder["practice_id"]], viewer)
        raise DutyRefused(
            "period_already_claimed",
            "Another practice already holds this period.",
            {"practice_id": holder["practice_id"]} if visible else None,
        )

    practice_id = await create(conn, client_id, claimer["code"], assignee)
    try:
        await claim_period(
            conn, practice_id, duty_key, period_key, actor, company_id=company_id, viewer=viewer
        )
    except PeriodRefused as refused:
        raise DutyRefused(refused.code, refused.message, refused.holder) from refused
    try:
        async with conn.transaction():
            await conn.execute(
                "INSERT INTO duty_open_requests (request_id, practice_id, requested_by) VALUES ($1, $2, $3)",
                request_id,
                practice_id,
                actor,
            )
    except asyncpg.UniqueViolationError as reused:
        raise DutyRefused("request_id_reused", "This request id opened another period.") from reused
    answer = await _opening_answer(
        conn, practice_id, company_id, duty_key, period_key, already=False
    )
    assert answer is not None
    return answer, True


_DECISION_COLUMNS = "id, company_id, duty_key, period_key, decision, reason, decided_by, decided_at"


def _decision_view(row: asyncpg.Record, *, already: bool) -> dict[str, Any]:
    return {
        "id": row["id"],
        "already": already,
        "company_id": row["company_id"],
        "duty_key": row["duty_key"],
        "period_key": row["period_key"],
        "decision": row["decision"],
        "reason": row["reason"],
        "decided_by": row["decided_by"],
        "decided_at": _iso(row["decided_at"]),
    }


async def _decision_replay(
    conn: asyncpg.Connection,
    request_id: UUID,
    company_id: int,
    duty_key: str,
    period_key: str,
    decision: str,
) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        f"SELECT {_DECISION_COLUMNS} FROM company_duty_decisions WHERE request_id = $1", request_id
    )
    if row is None:
        return None
    if (row["company_id"], row["duty_key"], row["period_key"], row["decision"]) != (
        company_id,
        duty_key,
        period_key,
        decision,
    ):
        raise DutyRefused("request_id_reused", "This request id recorded another decision.")
    return _decision_view(row, already=True)


async def decide_duty(
    conn: asyncpg.Connection,
    *,
    owners: list[str] | None,
    grant: str,
    actor: str,
    company_id: int,
    duty_key: str,
    period_key: str,
    decision: str,
    reason: str,
    request_id: UUID,
) -> tuple[dict[str, Any], bool]:
    """Record one decision on a company's duty (not_needed, stop_from or resume) with its reason. Returns the decision
    and whether this request recorded it (False: a replay). Decisions are never edited or deleted."""
    await _lock_company(conn, company_id)
    first = await _decision_replay(conn, request_id, company_id, duty_key, period_key, decision)
    if first is not None:
        return first, False
    await _check_duty(conn, duty_key, period_key)
    await _check_scope(conn, owners, grant, company_id, duty_key)
    try:
        async with conn.transaction():
            row = await conn.fetchrow(
                f"""
                INSERT INTO company_duty_decisions
                    (company_id, duty_key, period_key, decision, reason, request_id, decided_by)
                VALUES ($1, $2, $3, $4, $5, $6, $7)
                RETURNING {_DECISION_COLUMNS}
                """,
                company_id,
                duty_key,
                period_key,
                decision,
                reason.strip(),
                request_id,
                actor,
            )
    except asyncpg.UniqueViolationError:
        first = await _decision_replay(conn, request_id, company_id, duty_key, period_key, decision)
        if first is None:
            raise
        return first, False
    return _decision_view(row, already=False), True
