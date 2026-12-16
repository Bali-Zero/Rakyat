"""Post a verified monthly amount atomically with an explicit owner signature."""

from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta
from typing import Any

import asyncpg
from pydantic import BaseModel, ConfigDict, Field

from backend.app.services.hr.hr_service import (
    BONUS_RUN_FIRST_MONTH,
    BonusPeriodLockedError,
    _lock_bonus_allocations,
    _lock_bonus_month,
    _refuse_if_bonus_month_closed,
    payroll_set_sql,
)
from backend.app.services.hr.impact import BALI, Viewer, fail
from backend.app.services.hr.impact_rules import MONTHLY_CAP


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    month: str = Field(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
    amount_idr: int = Field(gt=0, le=10**12)


def enabled(who: Viewer) -> bool:
    from backend.app.services.hr.impact_records import pilot

    return not who.view_only and os.getenv("KITA_IMPACT_BONUS_PILOT") == pilot(who)


async def _open_month(conn: asyncpg.Connection, period: date, now: date) -> date:
    # Closed runs never reopen. The owner sees and confirms any later target.
    target = await conn.fetchval(
        """SELECT min(m::date) FROM generate_series($1::date::timestamp, $2::date::timestamp,
                   interval '1 month') AS m WHERE NOT hr_bonus_month_closed(m::date)""",
        period,
        now,
        timeout=3,
    )
    if not target or period < BONUS_RUN_FIRST_MONTH:
        raise fail(409, "No eligible bonus month is open.")
    return target


async def describe(
    conn: asyncpg.Connection,
    who: Viewer,
    period: date,
    now: date,
    rows: list[dict[str, Any]],
    data: dict[str, Any],
) -> None:
    """Read payout state from the original ledger row. Never rebuild a signed posting."""
    if data["signed_at"] and not data["amount"] and enabled(who) and not rows[-1]["facts"]:
        data["bonus_enabled"] = True
        return
    if who.observer:
        # Visible totals are in the statement. Keep the payment record private.
        data["bonus_enabled"] = (
            "bonus_id" in rows[-1]["facts"] if data["signed_at"] else enabled(who)
        )
        return
    if data["signed_at"]:
        posted = rows[-1]["facts"].get("bonus_id")
        if posted is None:
            return
        row = await conn.fetchrow(
            """SELECT b.status, b.amount_idr, b.awarded_at, b.bonus_run_id
               FROM hr_bonus_ledger b JOIN hr_employees e ON e.id=b.employee_id
               WHERE b.id=$1 AND b.source='impact' AND b.impact_period=$2
                 AND e.team_member_id=$3""",
            posted,
            period,
            who.member,
            timeout=3,
        )
        if (
            not row
            or row["amount_idr"] != data["amount"]
            or row["amount_idr"] != rows[-1]["facts"].get("amount_idr")
            or row["awarded_at"].astimezone(BALI).strftime("%Y-%m")
            != rows[-1]["facts"].get("month")
        ):
            raise fail(409, "Check the original bonus entry with HR.")
        data["bonus"] = {
            "month": row["awarded_at"].astimezone(BALI).strftime("%Y-%m"),
            "run": row["bonus_run_id"].strftime("%Y-%m") if row["bonus_run_id"] else None,
            "status": row["status"],
            "amount_idr": row["amount_idr"],
        }
    elif enabled(who):
        data["bonus_enabled"] = True
        if data["can_sign"] and data["amount"]:
            target = await _open_month(conn, period, now)
            data["bonus"] = {
                "month": target.strftime("%Y-%m"),
                "amount_idr": data["amount"],
                "status": "ready",
            }


async def book(
    conn: asyncpg.Connection,
    who: Viewer,
    period: date,
    stop: date,
    now: date,
    amount: int,
    consent: Approval | None,
) -> dict[str, Any] | None:
    # The client only confirms a quote. It cannot supply an employee or set the amount.
    if not enabled(who) or not amount:
        if consent is not None:
            raise fail(409, "Bonus settings changed. Reload before signing.")
        return None
    if not who.is_owner or not 0 < amount <= who.unit * MONTHLY_CAP:
        raise fail(409, "Check the verified monthly total.")
    await conn.execute("SET LOCAL lock_timeout = '5s'")
    await _lock_bonus_allocations(conn, exclusive=False)
    staff = await conn.fetch(
        f"""SELECT e.id, {payroll_set_sql()} AS eligible
            FROM hr_employees e JOIN team_members tm ON tm.id=e.team_member_id
            WHERE e.team_member_id=$1 FOR SHARE OF e,tm""",
        who.member,
        timeout=3,
    )
    if len(staff) != 1 or not staff[0]["eligible"]:
        raise fail(409, "Check the member's active payroll card before signing.")
    target = await _open_month(conn, period, now)
    if not consent or (consent.month, consent.amount_idr) != (target.strftime("%Y-%m"), amount):
        raise fail(409, "Confirm the current amount and bonus month before signing.")
    await _lock_bonus_month(conn, target.month, target.year, exclusive=False)
    try:
        await _refuse_if_bonus_month_closed(conn, target.month, target.year)
    except BonusPeriodLockedError:
        raise fail(409, "The bonus run closed. Reload to review the next open month.") from None
    day = stop - timedelta(days=1) if target == period else target
    bonus_id = await conn.fetchval(
        """INSERT INTO hr_bonus_ledger
          (employee_id,practice_type_code,amount_idr,status,awarded_at,awarded_by,
           approved_by,approved_at,source,reason,created_by,impact_period)
          VALUES ($1,'my_impact',$2,'approved',$3,$4::text,$4::text,now(),'impact',$5,$4::text,$6)
          ON CONFLICT (employee_id,impact_period) WHERE source='impact' DO NOTHING RETURNING id""",
        staff[0]["id"],
        amount,
        datetime.combine(day, time(12), tzinfo=BALI),
        who.owner,
        f"My impact · {period:%Y-%m}",
        period,
        timeout=4,
    )
    if not bonus_id:
        raise fail(409, "A bonus for this result already exists. Check the original entry.")
    return {"bonus_id": bonus_id, "month": consent.month, "amount_idr": amount}
