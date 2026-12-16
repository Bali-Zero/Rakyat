"""The period identity of a practice (B3-2): which tax or reporting period a practice discharges, for which
company and which duty. A claim is one row of ``practice_periods``; the partial unique index on (company, duty,
period) among live claims is the dedup, whoever writes. ``claim_period`` is the one function that inserts a claim
(a test greps the package for any other INSERT).

A write locks the practice row first, then decides on the locked row, then writes. None of the functions opens a
transaction of its own: the route does, so that the lock, the decision and the write are one unit (the insert alone
runs in a savepoint, so a lost race is a refusal and not a broken transaction). Reads are never refused.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import asyncpg

from backend.services.compliance.obligations_register import profile_inputs
from backend.services.crm.practice_cases import Viewer, _state, _visible_ids, lock_practices
from backend.services.crm.practice_subject_company import SubjectRefused, set_subject

_UNITS = (
    ("month", re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")),
    ("quarter", re.compile(r"^[0-9]{4}-Q[1-4]$")),
    ("year", re.compile(r"^FY[0-9]{4}$")),
)
_YEAR_END = re.compile(r"[0-9]{2}-[0-9]{2}")


class PeriodRefused(Exception):
    """The write is refused; ``code`` is what the API client switches on. The refused claim itself was not written.

    One exception for a direct caller: when ``claim_period`` was given a ``company_id`` for a practice with no
    subject, the subject is written before the later steps, so a refusal at one of them leaves that subject written
    until the caller rolls back its transaction (the route does).

    ``holder`` is set only on ``period_already_claimed``, and only when the viewer may see the practice that
    holds the period."""

    def __init__(self, code: str, message: str, holder: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.holder = holder


def unit_of(period_key: str) -> str | None:
    """`YYYY-MM` is a month, `YYYY-Qn` a quarter, `FYyyyy` a year; anything else is None."""
    for unit, pattern in _UNITS:
        if pattern.match(period_key or ""):
            return unit
    return None


# The write band: the period arithmetic and the obligations register work on four-digit
# years from 1900 on (a stored key below 1000 used to miss every register key and raise on
# a read), and the next period and its due dates must stay inside year 9999 (``next_key``
# of a last period of year 9998 reaches due dates in year 10000, which ``date`` refuses).
_MIN_WRITABLE_YEAR = 1900
_MAX_WRITABLE_YEAR = 9997


def write_unit_of(period_key: str) -> str | None:
    """``unit_of``'s answer at a write door: None also for a key of year outside 1900-9997.
    Below the band the obligations register keys would not match the stored key and a read
    would raise ValueError; above it the next period's due dates fall in year 10000, which
    ``date`` refuses with ValueError, and one stored claim of that kind takes a whole duty
    read down. The write doors refuse such a key instead, with the same refusal a malformed
    key already gets."""
    unit = unit_of(period_key)
    if unit is None:
        return None
    year = int(period_key[:4]) if unit != "year" else int(period_key[2:])
    return unit if _MIN_WRITABLE_YEAR <= year <= _MAX_WRITABLE_YEAR else None


async def _year_end_of(conn: asyncpg.Connection, company_id: int) -> str | None:
    """The company's fiscal year end as the engine reads it (custom_fields.fiscal_year_end when valid, else 12-31),
    recorded on a new claim. None when that value is not ASCII MM-DD: the column's CHECK refuses it, and a NULL is
    never flagged by the reads."""
    raw = await conn.fetchval("SELECT custom_fields FROM companies WHERE id = $1", company_id)
    value = profile_inputs(None, {"custom_fields": raw}).profile.fiscal_year_end
    return value if _YEAR_END.fullmatch(value) else None


async def periods_of_practice(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any] | None:
    """Every claim of the practice (released ones too: history stays) and the duties its type can claim;
    None when there is no such practice."""
    practice = await conn.fetchrow(
        "SELECT id, practice_type_id FROM practices WHERE id = $1", practice_id
    )
    if practice is None:
        return None
    rows = await conn.fetch(
        """
        SELECT pp.id, pp.company_id, c.company_name, pp.duty_key, g.label AS duty_label, k.unit,
               pp.period_key, pp.discharged_on, pp.discharge_references, pp.discharged_by,
               pp.released_at, pp.recorded_by, pp.recorded_at, pp.fiscal_year_end_at_claim
        FROM practice_periods pp
        JOIN duty_kinds k ON k.key = pp.duty_key
        JOIN service_groups g ON g.key = pp.duty_key
        JOIN companies c ON c.id = pp.company_id
        WHERE pp.practice_id = $1
        ORDER BY pp.recorded_at, pp.id
        """,
        practice_id,
    )
    duties = await conn.fetch(
        """
        SELECT k.key, g.label, k.unit
        FROM duty_claimers dc
        JOIN duty_kinds k ON k.key = dc.duty_key
        JOIN service_groups g ON g.key = k.key
        WHERE dc.practice_type_id = $1
        ORDER BY k.key
        """,
        practice["practice_type_id"],
    )
    return {
        "claims": [
            {
                "id": r["id"],
                "company_id": r["company_id"],
                "company_name": r["company_name"],
                "duty_key": r["duty_key"],
                "duty_label": r["duty_label"],
                "unit": r["unit"],
                "period_key": r["period_key"],
                "live": r["released_at"] is None,
                "discharged_on": r["discharged_on"].isoformat() if r["discharged_on"] else None,
                "discharge_references": (
                    list(r["discharge_references"])
                    if r["discharge_references"] is not None
                    else None
                ),
                "discharged_by": r["discharged_by"],
                "released_at": r["released_at"].isoformat() if r["released_at"] else None,
                "recorded_by": r["recorded_by"],
                "recorded_at": r["recorded_at"].isoformat(),
                "fiscal_year_end_at_claim": r["fiscal_year_end_at_claim"],
            }
            for r in rows
        ],
        "duties": [{"key": d["key"], "label": d["label"], "unit": d["unit"]} for d in duties],
    }


async def _read(conn: asyncpg.Connection, practice_id: int) -> dict[str, Any]:
    result = await periods_of_practice(conn, practice_id)
    if result is None:
        raise PeriodRefused("practice_not_found", "Practice not found")
    return result


async def _locked(conn: asyncpg.Connection, practice_id: int) -> asyncpg.Record:
    practice = (await lock_practices(conn, [practice_id])).get(practice_id)
    if practice is None:
        raise PeriodRefused("practice_not_found", "Practice not found")
    return practice


async def _holder(
    conn: asyncpg.Connection, holder_id: int | None, viewer: Viewer | None
) -> dict[str, Any] | None:
    """The practice that holds the period, when the viewer may see it (the rule of an opened practice)."""
    if holder_id is None or viewer is None:
        return None
    if holder_id in await _visible_ids(conn, [holder_id], viewer):
        return {"practice_id": holder_id}
    return None


async def _live_claim(
    conn: asyncpg.Connection, company_id: int, duty_key: str, period_key: str, *, lock: bool
) -> asyncpg.Record | None:
    return await conn.fetchrow(
        f"""
        SELECT pp.id, pp.practice_id, p.status
        FROM practice_periods pp
        JOIN practices p ON p.id = pp.practice_id
        WHERE pp.company_id = $1 AND pp.duty_key = $2 AND pp.period_key = $3 AND pp.released_at IS NULL
        {"FOR UPDATE OF pp" if lock else ""}
        """,
        company_id,
        duty_key,
        period_key,
    )


async def claim_period(
    conn: asyncpg.Connection,
    practice_id: int,
    duty_key: str,
    period_key: str,
    actor: str,
    *,
    company_id: int | None = None,
    viewer: Viewer | None = None,
) -> dict[str, Any]:
    """Make the practice the holder of one company's duty for one period; return the read.

    Claiming what the practice already holds is a replay: nothing is written. A period held by another practice
    is refused with that practice as the holder (when the viewer may see it), unless that practice is cancelled:
    then its claim is released and this one is made.
    The company is the practice's subject; a practice without one gets ``company_id`` as its subject. That
    subject write is not undone by a later refusal: the caller rolls back its transaction (the route does)."""
    practice = await _locked(conn, practice_id)
    if _state(practice["status"]) != "open":
        raise PeriodRefused(
            "practice_closed", "This practice is closed: its periods cannot be changed."
        )
    duty = await conn.fetchrow("SELECT key, unit FROM duty_kinds WHERE key = $1", duty_key)
    if duty is None:
        raise PeriodRefused("duty_not_found", "Duty not found")
    if write_unit_of(period_key) != duty["unit"]:
        raise PeriodRefused(
            "period_unit_mismatch",
            f"This duty is kept by the {duty['unit']}: {period_key!r} is not one.",
        )
    claimer = await conn.fetchval(
        """
        SELECT 1 FROM duty_claimers dc JOIN practices p ON p.practice_type_id = dc.practice_type_id
        WHERE dc.duty_key = $1 AND p.id = $2
        """,
        duty_key,
        practice_id,
    )
    if claimer is None:
        raise PeriodRefused(
            "type_not_claimer", "A practice of this type cannot hold a period of this duty."
        )

    subject = await conn.fetchval(
        "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", practice_id
    )
    if subject is not None:
        if company_id is not None and company_id != subject:
            raise PeriodRefused(
                "company_mismatch",
                "This practice is about another company: its period is that company's.",
            )
        company = subject
    elif company_id is None:
        raise PeriodRefused("company_required", "Say which company this period is for.")
    else:
        try:
            await set_subject(conn, practice_id, company_id, actor)
        except SubjectRefused as refused:
            raise PeriodRefused(refused.code, refused.message) from refused
        company = company_id

    live = await _live_claim(conn, company, duty_key, period_key, lock=True)
    if live is not None:
        if live["practice_id"] == practice_id:
            return await _read(conn, practice_id)
        if _state(live["status"]) != "cancelled":
            raise PeriodRefused(
                "period_already_claimed",
                "Another practice already holds this period.",
                await _holder(conn, live["practice_id"], viewer),
            )
        await conn.execute(
            "UPDATE practice_periods SET released_at = now() WHERE id = $1", live["id"]
        )

    year_end = await _year_end_of(conn, company)
    try:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO practice_periods
                    (practice_id, company_id, duty_key, period_key, recorded_by, fiscal_year_end_at_claim)
                VALUES ($1, $2, $3, $4, $5, $6)
                """,
                practice_id,
                company,
                duty_key,
                period_key,
                actor,
                year_end,
            )
    except asyncpg.UniqueViolationError as lost:
        winner = await _live_claim(conn, company, duty_key, period_key, lock=False)
        raise PeriodRefused(
            "period_already_claimed",
            "Another practice already holds this period.",
            await _holder(conn, winner["practice_id"] if winner else None, viewer),
        ) from lost
    return await _read(conn, practice_id)


async def _claim_of(conn: asyncpg.Connection, practice_id: int, claim_id: int) -> asyncpg.Record:
    claim = await conn.fetchrow(
        "SELECT id, released_at FROM practice_periods WHERE id = $1 AND practice_id = $2 FOR UPDATE",
        claim_id,
        practice_id,
    )
    if claim is None:
        raise PeriodRefused("claim_not_found", "Claim not found")
    return claim


async def release_period(
    conn: asyncpg.Connection, practice_id: int, claim_id: int
) -> dict[str, Any]:
    """Give the period up (the row stays, released); releasing twice is not an error; return the read."""
    practice = await _locked(conn, practice_id)
    if _state(practice["status"]) != "open":
        raise PeriodRefused(
            "practice_closed", "This practice is closed: its periods cannot be changed."
        )
    claim = await _claim_of(conn, practice_id, claim_id)
    if claim["released_at"] is None:
        await conn.execute(
            "UPDATE practice_periods SET released_at = now() WHERE id = $1", claim_id
        )
    return await _read(conn, practice_id)


async def discharge_period(
    conn: asyncpg.Connection,
    practice_id: int,
    claim_id: int,
    discharged_on: date,
    references: list[str] | None,
    actor: str,
) -> dict[str, Any]:
    """Mark the round filed on a date, with the receipts (writing again is a correction); return the read.

    A completed practice may still be marked (a receipt can arrive after the work is closed); a cancelled one
    may not, and neither may a released claim. Blank receipts are dropped; none left means none."""
    practice = await _locked(conn, practice_id)
    if _state(practice["status"]) == "cancelled":
        raise PeriodRefused(
            "practice_cancelled", "This practice is cancelled: nothing can be filed on it."
        )
    claim = await _claim_of(conn, practice_id, claim_id)
    if claim["released_at"] is not None:
        raise PeriodRefused(
            "claim_released", "This period was given up: it cannot be marked as filed."
        )
    cleaned = [r.strip() for r in references or [] if isinstance(r, str) and r.strip()]
    await conn.execute(
        """
        UPDATE practice_periods
        SET discharged_on = $2, discharge_references = $3, discharged_by = $4
        WHERE id = $1
        """,
        claim_id,
        discharged_on,
        cleaned or None,
        actor,
    )
    return await _read(conn, practice_id)
