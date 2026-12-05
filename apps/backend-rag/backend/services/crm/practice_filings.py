"""A practice at the authority (V4): its filing, the follow-ups and the answer.

Staff record the filing once the practice is filed with the authority. The usual window of the
service is copied on the filing day: the active card's visa code names a window of Indonesian
working days in the committed processing-time snapshot (``visa_engine.processing_times``), and the
answer is expected by the last day of that window, counted in working days after the filing day. A
card with no code, a code with no window, or a count that reaches a year whose national holidays are
not decreed gives no expected day. A practice has at most one filing without an answer; an answer
closes it and leaves the practice's status to staff.

Writes take the practice as Final delivery does (``practice_delivery.practice``): visible to the
caller, and the caller an admin or an operator of the practice's pool. The read names no person.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException

from backend.app.services.hr.hr_service import business_today
from backend.services.compliance.business_days import holiday_years_loaded, is_business_day
from backend.services.crm.practice_delivery import practice as writable_practice
from backend.services.crm.practice_state_machine import normalize_state
from backend.services.visa_engine.processing_times import estimate, typical_window

ANSWERS = ("issued", "refused", "more_documents")

_LATEST = """SELECT id, filed_on, authority_reference, usual_days_min, usual_days_max, expected_by,
                    answered_on, answer
             FROM practice_filings WHERE practice_id = $1
             ORDER BY (answer IS NULL) DESC, filed_on DESC, id DESC LIMIT 1"""
_OPEN = "SELECT id, filed_on FROM practice_filings WHERE practice_id = $1 AND answer IS NULL"


def working_days_after(start: date, end: date) -> int | None:
    """Working days after ``start`` up to ``end`` included; None when a year between them is not
    decreed (its holidays are unknown)."""
    loaded = holiday_years_loaded()
    if any(year not in loaded for year in range(start.year, max(start, end).year + 1)):
        return None
    day, count = start, 0
    while day < end:
        day += timedelta(days=1)
        if is_business_day(day):
            count += 1
    return count


async def filing_of(conn: Any, practice_id: int) -> dict[str, Any] | None:
    """The filing without an answer, else the latest answered one, with its follow-ups."""
    row = await conn.fetchrow(_LATEST, practice_id)
    if row is None:
        return None
    notes = await conn.fetch(
        "SELECT noted_on, note FROM practice_filing_followups WHERE filing_id = $1"
        " ORDER BY noted_on, id",
        row["id"],
    )
    waiting = row["answer"] is None
    usual = row["usual_days_min"], row["usual_days_max"]
    return {
        "filed_on": row["filed_on"].isoformat(),
        "authority_reference": row["authority_reference"],
        "usual_days": None if usual[0] is None else {"min": usual[0], "max": usual[1]},
        "expected_by": row["expected_by"].isoformat() if row["expected_by"] else None,
        "working_days_since": (
            working_days_after(row["filed_on"], business_today()) if waiting else None
        ),
        "answered_on": row["answered_on"].isoformat() if row["answered_on"] else None,
        "answer": row["answer"],
        "followups": [{"noted_on": n["noted_on"].isoformat(), "note": n["note"]} for n in notes],
    }


def _not_after_today(day: date, what: str) -> None:
    if day > business_today():
        raise HTTPException(422, f"The {what} cannot be later than today")


async def _open_filing(conn: Any, practice_id: int) -> Any:
    filing = await conn.fetchrow(_OPEN, practice_id)
    if filing is None:
        raise HTTPException(409, "This practice has no filing waiting for an answer")
    return filing


async def record_filing(
    pool: Any, practice_id: int, user: dict, filed_on: date, reference: str | None
) -> dict[str, Any]:
    async with pool.acquire() as conn, conn.transaction():
        p = await writable_practice(conn, practice_id, user, lock=True)
        if normalize_state(p["status"] or "") != "on_process":
            raise HTTPException(409, "A filing is recorded on a practice that is On Process")
        _not_after_today(filed_on, "filing day")
        if await conn.fetchrow(_OPEN, practice_id):
            raise HTTPException(409, "This practice already has a filing waiting for an answer")
        code = await conn.fetchval(
            """SELECT sc.visa_type_code FROM practices p
               JOIN service_cards sc ON sc.practice_type_id = p.practice_type_id AND sc.active
               WHERE p.id = $1""",
            practice_id,
        )
        window = typical_window(code) if code else None
        expected = estimate(filed_on, window) if window else None
        await conn.execute(
            """INSERT INTO practice_filings (practice_id, filed_on, authority_reference,
                   usual_days_min, usual_days_max, expected_by, recorded_by)
               VALUES ($1, $2, $3, $4, $5, $6, $7)""",
            practice_id,
            filed_on,
            reference,
            window[0] if window else None,
            window[1] if window else None,
            expected[1] if expected else None,
            user["email"],
        )
        return {"filing": await filing_of(conn, practice_id)}


async def add_followup(
    pool: Any, practice_id: int, user: dict, noted_on: date, note: str
) -> dict[str, Any]:
    async with pool.acquire() as conn, conn.transaction():
        await writable_practice(conn, practice_id, user, lock=True)
        filing = await _open_filing(conn, practice_id)
        _not_after_today(noted_on, "follow-up day")
        if noted_on < filing["filed_on"]:
            raise HTTPException(422, "A follow-up cannot be earlier than the filing day")
        await conn.execute(
            "INSERT INTO practice_filing_followups (filing_id, noted_on, note, noted_by)"
            " VALUES ($1, $2, $3, $4)",
            filing["id"],
            noted_on,
            note,
            user["email"],
        )
        return {"filing": await filing_of(conn, practice_id)}


async def record_answer(
    pool: Any, practice_id: int, user: dict, answered_on: date, answer: str
) -> dict[str, Any]:
    if answer not in ANSWERS:
        raise HTTPException(422, "Unknown answer")
    async with pool.acquire() as conn, conn.transaction():
        await writable_practice(conn, practice_id, user, lock=True)
        filing = await _open_filing(conn, practice_id)
        _not_after_today(answered_on, "answer day")
        if answered_on < filing["filed_on"]:
            raise HTTPException(422, "An answer cannot be earlier than the filing day")
        await conn.execute(
            "UPDATE practice_filings SET answered_on = $2, answer = $3, answered_by = $4"
            " WHERE id = $1",
            filing["id"],
            answered_on,
            answer,
            user["email"],
        )
        return {"filing": await filing_of(conn, practice_id)}
