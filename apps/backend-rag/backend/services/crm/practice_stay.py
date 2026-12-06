"""The clock after delivery (V5): the day the client enters Indonesia, the end of stay and the
extension.

A practice has a clock once Final delivery has recorded it (``practice_delivery_completions``) and
it is completed, when its active service card is of stage ``new`` (an extension keeps its own clock,
counted from the stay it extends, which is later work). The entry day is stored, proposed or
confirmed; nothing else is. The end of stay is the entry day plus the visa's first stay in days,
less one, and is known only when the card's visa row gives that number under the guards of
``practice_summary.visa_facts`` (verified, in force, not superseded); a stay counted in months or
years gives none. The extension is offered when that visa row says the stay is extendable AND
exactly one active card of stage ``extension`` exists for the same visa code: a visa whose
extension Bali Zero does not sell has no such card and is never offered one, whatever the visa row
says; and only when the first stay is counted in days, so that its end can be known (a permit
counted in years is renewed against its own expiry, which is later work). Kita proposes it from
fourteen days before the end of stay, the earliest filing day.

Staff writes take the practice as Final delivery does (``practice_delivery.practice``): visible to
the caller, and the caller an admin or an operator of the practice's pool; client proposals require
the portal client scope. Opening the extension
creates a practice in Inquiry for the same client, person and assignee; it joins no case and sends
nothing to the client. The read names no person.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException

from backend.app.services.hr.hr_service import business_today
from backend.services.crm.practice_delivery import practice as writable_practice
from backend.services.crm.practice_state_machine import normalize_state

EXTENSION_LEAD_DAYS = 14
ENTRY_AHEAD_DAYS = 365

CLOCK_SQL = """
    SELECT p.id, p.client_id, p.family_member_id, p.assigned_to, p.status,
           (p.created_at AT TIME ZONE 'Asia/Makassar')::date AS created_day,
           EXISTS (
               SELECT 1 FROM practice_delivery_completions c WHERE c.practice_id = p.id
           ) AS delivered,
           sc.stage AS card_stage,
           vt.code AS vt_code, vt.initial_stay_days AS stay_days, vt.extendable,
           ext.n AS ext_count, ext.code AS ext_code, ext.name AS ext_name,
           st.entry_date, st.entry_source, st.extension, st.extension_practice_id
    FROM practices p
    LEFT JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id AND sc.active
    LEFT JOIN visa_types vt ON vt.code = sc.visa_type_code
        AND vt.verification_status = 'VERIFIED' AND vt.superseded_by IS NULL
        AND (vt.valid_until IS NULL OR vt.valid_until >= CURRENT_DATE)
        AND (vt.valid_from IS NULL OR vt.valid_from <= CURRENT_DATE)
    LEFT JOIN LATERAL (
        SELECT count(*) AS n, min(t.code) AS code, min(t.name) AS name
        FROM service_cards x
        JOIN practice_types t ON t.id = x.practice_type_id AND t.is_active
        WHERE x.active AND x.stage = 'extension' AND x.visa_type_code = vt.code
    ) ext ON TRUE
    LEFT JOIN practice_stay_dates st ON st.practice_id = p.id
    WHERE p.id = $1
"""


def end_of_stay(entry: date, stay_days: int | None) -> date | None:
    """The last day of a stay of ``stay_days`` days that starts on ``entry`` (the entry day counts)."""
    if stay_days is None or stay_days < 1:
        return None
    return entry + timedelta(days=stay_days - 1)


def extension_from(end: date) -> date:
    """The first day the extension may be filed: fourteen days before the end of stay."""
    return end - timedelta(days=EXTENSION_LEAD_DAYS)


def has_clock(row: Any) -> bool:
    return (
        row["delivered"] is True
        and normalize_state(row["status"] or "") == "completed"
        and row["card_stage"] == "new"
    )


def shape(row: Any) -> dict[str, Any] | None:
    """The clock of one ``CLOCK_SQL`` row, or None when the practice has none. Pure."""
    if not has_clock(row):
        return None
    entry = row["entry_date"]
    stay_days = row["stay_days"] if row["vt_code"] is not None else None
    end = end_of_stay(entry, stay_days) if entry is not None else None
    extension = None
    if stay_days is not None and row["extendable"] is True and row["ext_count"] == 1:
        extension = {
            "from": extension_from(end).isoformat() if end is not None else None,
            "service": {"code": row["ext_code"], "name": row["ext_name"]},
            "answer": row["extension"],
            "practice_id": row["extension_practice_id"],
        }
    return {
        "entry_date": entry.isoformat() if entry is not None else None,
        "entry_source": row["entry_source"],
        "stay_days": stay_days,
        "end_of_stay": end.isoformat() if end is not None else None,
        "extension": extension,
    }


async def stay_of(conn: Any, practice_id: int) -> dict[str, Any] | None:
    row = await conn.fetchrow(CLOCK_SQL, practice_id)
    return None if row is None else shape(row)


async def _locked_clock(conn: Any, practice_id: int, user: dict) -> Any:
    await writable_practice(conn, practice_id, user, lock=True)
    row = await conn.fetchrow(CLOCK_SQL, practice_id)
    if row is None or not has_clock(row):
        raise HTTPException(409, "The clock starts after Final delivery")
    return row


def _entry_in_bounds(row: Any, entry: date) -> None:
    if row["created_day"] is not None and entry < row["created_day"]:
        raise HTTPException(422, "The entry day cannot be earlier than the practice")
    if entry > business_today() + timedelta(days=ENTRY_AHEAD_DAYS):
        raise HTTPException(422, "The entry day cannot be more than a year ahead")


async def record_entry(pool: Any, practice_id: int, user: dict, entry: date) -> dict[str, Any]:
    """Staff write the entry day; it is confirmed, and it replaces any earlier day."""
    async with pool.acquire() as conn, conn.transaction():
        row = await _locked_clock(conn, practice_id, user)
        _entry_in_bounds(row, entry)
        await conn.execute(
            """INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by,
                   confirmed_by, confirmed_at)
               VALUES ($1, $2, 'confirmed', $3, $3, now())
               ON CONFLICT (practice_id) DO UPDATE SET entry_date = EXCLUDED.entry_date,
                   entry_source = 'confirmed', written_by = EXCLUDED.written_by,
                   written_at = now(), confirmed_by = EXCLUDED.confirmed_by, confirmed_at = now()""",
            practice_id,
            entry,
            user["email"],
        )
        return {"stay": await stay_of(conn, practice_id)}


async def propose_entry(
    pool: Any,
    practice_id: int,
    written_by: str,
    entry: date,
    in_scope: Callable[[Any], Awaitable[Any]],
) -> dict[str, Any]:
    """The client proposes the entry day; a later proposal replaces an earlier one, and a day staff
    confirmed is never touched. ``in_scope(conn)`` answers a row when the practice is still the
    client's; it runs on the transaction's own connection once the practice row is locked, so the
    right to write holds at the write."""
    async with pool.acquire() as conn, conn.transaction():
        await conn.fetchrow("SELECT id FROM practices WHERE id = $1 FOR UPDATE", practice_id)
        if await in_scope(conn) is None:
            raise HTTPException(404, "Matter not found")
        row = await conn.fetchrow(CLOCK_SQL, practice_id)
        if row is None or not has_clock(row):
            raise HTTPException(409, "The clock starts after Final delivery")
        if row["entry_source"] == "confirmed":
            raise HTTPException(409, "The entry day is already confirmed")
        _entry_in_bounds(row, entry)
        written = await conn.fetchval(
            """INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by)
               VALUES ($1, $2, 'proposed', $3)
               ON CONFLICT (practice_id) DO UPDATE SET entry_date = EXCLUDED.entry_date,
                   written_by = EXCLUDED.written_by, written_at = now()
               WHERE practice_stay_dates.entry_source = 'proposed'
               RETURNING practice_id""",
            practice_id,
            entry,
            written_by,
        )
        if written is None:
            raise HTTPException(409, "The entry day is already confirmed")
        return {"stay": await stay_of(conn, practice_id)}


async def confirm_entry(pool: Any, practice_id: int, user: dict) -> dict[str, Any]:
    """A proposed entry day becomes confirmed."""
    async with pool.acquire() as conn, conn.transaction():
        row = await _locked_clock(conn, practice_id, user)
        if row["entry_date"] is None:
            raise HTTPException(409, "No entry day is proposed")
        if row["entry_source"] != "proposed":
            raise HTTPException(409, "The entry day is already confirmed")
        _entry_in_bounds(row, row["entry_date"])
        await conn.execute(
            """UPDATE practice_stay_dates SET entry_source = 'confirmed', confirmed_by = $2,
                   confirmed_at = now() WHERE practice_id = $1""",
            practice_id,
            user["email"],
        )
        return {"stay": await stay_of(conn, practice_id)}


async def answer_extension(pool: Any, practice_id: int, user: dict, answer: str) -> dict[str, Any]:
    """Open the extension in Inquiry, or record that it is not needed. Asked again with the answer
    already recorded, it returns the record (``created`` false); another answer is refused."""
    if answer not in ("open", "not_needed"):
        raise HTTPException(422, "Unknown answer")
    recorded = "opened" if answer == "open" else "not_needed"
    async with pool.acquire() as conn, conn.transaction():
        row = await _locked_clock(conn, practice_id, user)
        clock = shape(row)
        extension = clock["extension"] if clock else None
        if extension is None:
            raise HTTPException(409, "Kita offers no extension for this visa")
        if row["entry_date"] is None:
            raise HTTPException(409, "Record the entry day first")
        if row["extension"] is not None:
            if row["extension"] != recorded:
                raise HTTPException(409, "The extension is already answered")
            return {"stay": clock, "created": None}
        created = None
        if answer == "open":
            if row["client_id"] is None:
                raise HTTPException(409, "This practice has no client: nothing can be opened")
            # Lazy: the creation core lives with the practices router, which imports this package.
            from backend.app.routers.crm_practices import PracticeCreate, create_practice_on

            new = await create_practice_on(
                conn,
                PracticeCreate(
                    client_id=row["client_id"],
                    practice_type_code=extension["service"]["code"],
                    assigned_to=row["assigned_to"],
                    family_member_id=row["family_member_id"],
                ),
                user,
            )
            created = new["id"]
        await conn.execute(
            """UPDATE practice_stay_dates SET extension = $2, extension_practice_id = $3,
                   extension_by = $4, extension_at = now() WHERE practice_id = $1""",
            practice_id,
            recorded,
            created,
            user["email"],
        )
        return {"stay": await stay_of(conn, practice_id), "created": created}
