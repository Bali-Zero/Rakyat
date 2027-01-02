"""A person's request about their own data: recorded, given to somebody, with a deadline (PP 33/2026, Art. 20-25).

Nothing here sends a message, and nothing changes or deletes the person's data: a request is work for a person of
the team, who answers it. Every step is a row of `privacy_request_events`.
"""

from __future__ import annotations

import secrets
import string
from typing import Any, Literal

import asyncpg

from backend.app.core.config import settings
from backend.app.utils.service_accounts import TEAM_ROLES
from backend.phone_lock import phone_core

Kind = Literal[
    "access", "copy", "correct", "delete", "withdraw_consent", "restrict", "object", "other"
]
OnBehalfOf = Literal["self", "child", "represented"]
Status = Literal["in_progress", "done", "refused"]

#: "3 x 24 hours" from the moment the request enters the system (Art. 22, 71, 77, 78, 92, 99).
ANSWER_WITHIN_HOURS = 72
PAGE = 100
#: no 0/O, 1/I/L: a reference is read aloud on the phone
_ALPHABET = "".join(c for c in string.digits + string.ascii_uppercase if c not in "01ILO")


class RequestRefused(Exception):
    """A step that the state of the request does not allow. The text is for the person of the team."""


def _core_sql(column: str) -> str:
    """`phone_core` of a clients column, written as the indexes of migration 308 are."""
    digits = f"regexp_replace(COALESCE({column}, ''), '[^0-9]', '', 'g')"
    return (
        f"CASE WHEN {digits} LIKE '62%' THEN substr({digits}, 3) "
        f"WHEN {digits} LIKE '0%' THEN substr({digits}, 2) ELSE {digits} END"
    )


_CLIENT = (
    "SELECT id, full_name, email, phone, assigned_to FROM clients WHERE deleted_at IS NULL AND "
)
_CLIENT_BY_ID = _CLIENT + "id = $1"
_CLIENT_BY_CONTACT = (
    _CLIENT
    + "((BTRIM(email) <> '' AND LOWER(BTRIM(email)) = LOWER(BTRIM($1::text))) OR "
    + " OR ".join(
        f"{_core_sql(column)} = $2::text" for column in ("phone_normalized", "phone", "whatsapp")
    )
    + ") LIMIT 2"
)


async def _team_member(conn: asyncpg.Connection, email: str | None) -> str | None:
    """The address, when it is an active person of the team."""
    return await conn.fetchval(
        """SELECT LOWER(BTRIM(email)) FROM team_members
           WHERE active AND LOWER(BTRIM(email)) = LOWER(BTRIM($1::text))
             AND LOWER(BTRIM(role)) = ANY($2::text[]) LIMIT 1""",
        email,
        sorted(TEAM_ROLES),
    )


async def _event(
    conn: asyncpg.Connection, request_id: int, actor: str, what: str, note: str | None = None
) -> None:
    await conn.execute(
        "INSERT INTO privacy_request_events (request_id, actor, what, note) VALUES ($1, $2, $3, $4)",
        request_id,
        actor,
        what,
        note,
    )


async def create_request(
    conn: asyncpg.Connection,
    *,
    kind: Kind,
    details: str,
    language: str,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    on_behalf_of: OnBehalfOf = "self",
    portal_client_id: int | None = None,
) -> dict[str, Any]:
    """Record a request and give it to somebody. From the portal the login is the proof of identity.

    From the website the client is only suggested, when exactly one has that e-mail or phone.
    """
    source = "website" if portal_client_id is None else "portal"
    async with conn.transaction():
        if portal_client_id is not None:
            found = await conn.fetch(_CLIENT_BY_ID, portal_client_id)
        else:
            found = await conn.fetch(_CLIENT_BY_CONTACT, email, phone_core(phone))
        client = found[0] if len(found) == 1 else None
        if portal_client_id is not None:
            if client is None:
                raise LookupError("client not found")
            name, email, phone = client["full_name"], client["email"], client["phone"]
        holder = await _team_member(conn, client["assigned_to"] if client else None)
        row = await conn.fetchrow(
            """INSERT INTO privacy_requests
                   (reference, source, kind, name, email, phone, language, on_behalf_of, details,
                    client_id, assigned_to, due_at, identity_checked_at)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, now() + make_interval(hours => $12),
                       CASE WHEN $2 = 'portal' THEN now() END)
               RETURNING id, reference, kind, status, received_at, due_at""",
            "DR-" + "".join(secrets.choice(_ALPHABET) for _ in range(8)),
            source,
            kind,
            name or "Client",
            email,
            phone,
            language,
            on_behalf_of,
            details,
            client["id"] if client else None,
            holder or settings.privacy_requests_email.strip().lower(),
            ANSWER_WITHIN_HOURS,
        )
        await _event(conn, row["id"], source, "received")
    return {k: v for k, v in row.items() if k != "id"}


async def own_requests(conn: asyncpg.Connection, client_id: int) -> list[dict[str, Any]]:
    """What the client asked from the portal. A website request may be somebody else's, so it is not listed."""
    rows = await conn.fetch(
        """SELECT reference, kind, status, received_at, due_at, closed_at FROM privacy_requests
           WHERE client_id = $1 AND source = 'portal' ORDER BY id DESC LIMIT 50""",
        client_id,
    )
    return [dict(r) for r in rows]


async def count_open(conn: asyncpg.Connection, holder: str | None) -> dict[str, int]:
    """Open requests and, of those, the late ones. `holder` None reads everybody's."""
    row = await conn.fetchrow(
        """SELECT COUNT(*) AS open, COUNT(*) FILTER (WHERE due_at < now()) AS late
           FROM privacy_requests
           WHERE closed_at IS NULL AND ($1::text IS NULL OR assigned_to = $1)""",
        holder,
    )
    return dict(row)


_LIST = """SELECT r.*, c.full_name AS client_name
           FROM privacy_requests r
           LEFT JOIN clients c ON c.id = r.client_id AND c.deleted_at IS NULL
           WHERE """


async def _with_steps(conn: asyncpg.Connection, rows: list[asyncpg.Record]) -> list[dict[str, Any]]:
    steps: dict[int, list[dict[str, Any]]] = {r["id"]: [] for r in rows}
    for e in await conn.fetch(
        """SELECT request_id, at, actor, what, note FROM privacy_request_events
           WHERE request_id = ANY($1::bigint[]) ORDER BY id""",
        list(steps),
    ):
        steps[e["request_id"]].append({k: v for k, v in e.items() if k != "request_id"})
    return [{**{k: v for k, v in r.items() if k != "id"}, "events": steps[r["id"]]} for r in rows]


async def list_requests(
    conn: asyncpg.Connection, holder: str | None, *, is_open: bool = True, offset: int = 0
) -> dict[str, Any]:
    """A page of requests with their steps: the open ones by deadline, the closed ones newest first.

    `more` says that others follow: a flood of requests must never hide the ones after it.
    """
    state = (
        "r.closed_at IS NULL AND ($1::text IS NULL OR r.assigned_to = $1) ORDER BY r.due_at, r.id"
        if is_open
        else "r.closed_at IS NOT NULL AND ($1::text IS NULL OR r.assigned_to = $1) ORDER BY r.id DESC"
    )
    rows = await conn.fetch(f"{_LIST}{state} LIMIT $2 OFFSET $3", holder, PAGE + 1, offset)
    return {"items": await _with_steps(conn, rows[:PAGE]), "more": len(rows) > PAGE}


async def update_request(
    conn: asyncpg.Connection,
    reference: str,
    *,
    actor: str,
    holder: str | None,
    status: Status | None = None,
    identity_confirmed: bool = False,
    assigned_to: str | None = None,
    note: str | None = None,
) -> dict[str, Any] | None:
    """One step of a request by a person of the team. None when the caller may not see it."""
    async with conn.transaction():
        row = await conn.fetchrow(
            """SELECT id, status, closed_at, identity_checked_at FROM privacy_requests
               WHERE reference = $1 AND ($2::text IS NULL OR assigned_to = $2) FOR UPDATE""",
            reference,
            holder,
        )
        if row is None:
            return None
        if row["closed_at"] is not None:
            raise RequestRefused("This request is closed.")
        if status == "done" and not (identity_confirmed or row["identity_checked_at"]):
            raise RequestRefused("Confirm who is asking before you close the request as done.")
        if status in ("done", "refused") and not note:
            raise RequestRefused(
                "Write what was answered to the person before you close the request."
            )
        new_holder = None
        if assigned_to is not None:
            new_holder = await _team_member(conn, assigned_to)
            if new_holder is None:
                raise RequestRefused("That address is not an active person of the team.")
        await conn.execute(
            """UPDATE privacy_requests SET
                   status = COALESCE($2::text, status),
                   assigned_to = COALESCE($3::text, assigned_to),
                   identity_checked_at = CASE WHEN $4 THEN COALESCE(identity_checked_at, now())
                                              ELSE identity_checked_at END,
                   closed_at = CASE WHEN $2::text IN ('done', 'refused') THEN now() END
               WHERE id = $1""",
            row["id"],
            status,
            new_holder,
            identity_confirmed,
        )
        if identity_confirmed and not row["identity_checked_at"]:
            await _event(conn, row["id"], actor, "identity_confirmed")
        if new_holder:
            await _event(conn, row["id"], actor, "assigned", new_holder)
        if status or note:
            await _event(conn, row["id"], actor, status or "note", note)
        return (await _with_steps(conn, await conn.fetch(_LIST + "r.id = $1", row["id"])))[0]
