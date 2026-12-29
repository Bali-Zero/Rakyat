"""
HR/Payroll Service — Business logic for employees, bonuses, payroll, leave.

Pattern: asyncpg pool, same as CRM services.
"""

from __future__ import annotations

import calendar
import logging
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import asyncpg

from backend.app.services.hr import hr_december_tax as december_tax
from backend.app.services.hr.hr_leave_routing import SETUP_TEAM_EMAILS, TAX_TEAM_EMAILS
from backend.app.services.hr.hr_overview_logic import aggregate_attendance, unambiguous_email
from backend.app.services.hr.hr_payslip_status import PAYSLIP_VISIBLE_STATUSES
from backend.app.utils.hr_utils import (
    calculate_bpjs,
    calculate_pph21_monthly,
)
from backend.app.utils.service_accounts import GROUP_STAFF_ROLES_SQL

logger = logging.getLogger(__name__)

# Bali Zero runs on WITA (UTC+8). `awarded_at` is a timestamptz and the Fly
# Postgres session is UTC, so extracting the month straight off the column cuts
# it at 08:00 WITA — a bonus awarded at 00:30 on the 1st is billed to the
# PREVIOUS month. Every month/year bucket over `awarded_at` must therefore pass
# through `AT TIME ZONE 'Asia/Makassar'` first, so payroll, the bonus summary,
# the dashboard and the /hr/bonuses page all agree on which month a bonus
# belongs to. The conversion is written out literally at every call site (never
# interpolated) so a static scan can see it — see
# test_bonus_month_bucketing_is_wita.py.
BUSINESS_TZ = "Asia/Makassar"


def business_today() -> date:
    """Today's date in WITA — the server clock is UTC, the business is not."""
    return (datetime.now(timezone.utc) + timedelta(hours=8)).date()


def _next_month(month: date) -> date:
    return date(month.year + month.month // 12, month.month % 12 + 1, 1)


def bonus_run_opens_on(month: date) -> date:
    """Approval of a month's run opens on the 6th of the next month: proofs count until the 5th."""
    return _next_month(month).replace(day=6)


def _prev(month: date) -> date:
    return date(month.year - (month.month == 1), (month.month - 2) % 12 + 1, 1)


#: What a manual bonus stores in practice_type_code when no service is named
#: (the column is NOT NULL and has no foreign key).
MANUAL_BONUS_CODE = "manual"


class BonusPeriodLockedError(Exception):
    """The bonus month is closed: its payroll is approved or paid, or its bonus run is closed."""


class BonusClientRequestReuseError(Exception):
    """A client_request_id already names a DIFFERENT manual bonus (the router maps this to 409)."""


class PayrollBonusesChangedError(Exception):
    """Approved bonuses no longer match the payslips the period was calculated with."""


class PayrollRosterChangedError(Exception):
    """The payroll set no longer matches the owners of the period's payslips."""


class OffPayrollError(Exception):
    """The employee's card says `on_payroll = false`: no payroll item may be created for them."""


class BonusRunRefusedError(Exception):
    """Closing or paying a bonus month refused. `code`: bonus_run_not_due|out_of_order|editorial_pending|closed|changed|not_approved."""

    def __init__(self, code: str, msg: str) -> None:
        super().__init__(msg)
        self.code = f"bonus_run_{code}"


class SelfApprovalError(ValueError):
    """The approver is the person the bonus is for: a bonus needs a second pair of eyes."""


#: SQL predicate over `hr_employees AS e`: true unless the card holds the JSON boolean
#: `false` at `profile.on_payroll` (STAFF_CARD.md C12). Works on a non-object profile too.
ON_PAYROLL_SQL = "((e.profile -> 'on_payroll') IS DISTINCT FROM 'false'::jsonb)"


def payroll_set_sql() -> str:
    """SQL predicate over `hr_employees e JOIN team_members tm`: who is on the monthly payroll.

    Exactly: an active card, a login that is active and not a client/monitoring/partner (the
    People rule, `VISIBLE_PERSON_PREDICATE`, whose card clause is already true on this join),
    and a card that does not say `on_payroll = false`. Imported at call time: hr_people_service
    imports this module.
    """
    from backend.app.services.hr.hr_people_service import VISIBLE_PERSON_PREDICATE

    # Group staff hold an HR card but are never paid through this payroll, whatever
    # `on_payroll` says (their rows are inactive and only the People predicate opts them in).
    return (
        f"(e.is_active = TRUE AND {ON_PAYROLL_SQL} AND ({VISIBLE_PERSON_PREDICATE})"
        f" AND lower(trim(COALESCE(tm.role, ''))) NOT IN ({GROUP_STAFF_ROLES_SQL}))"
    )


async def _lock_bonus_allocations(conn: Any, *, exclusive: bool) -> None:
    """Take before any period or ledger lock. Opening an earlier payroll can move carry between months."""
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    await conn.execute(f"SELECT {fn}(hashtext('hr_bonus_payout_allocation'))")


def payroll_month_lock_key(month: int, year: int) -> str:
    """The advisory-lock key of a payroll month (also what the tests lock on)."""
    return f"hr_payroll_month:{year:04d}-{month:02d}"


async def _lock_payroll_month(conn: Any, month: int, year: int, *, exclusive: bool) -> None:
    """Take the transaction-scoped advisory lock of a payroll month.

    It exists before any period row does, which a row lock cannot: whoever ADDS money to
    a month (bonus insert, bonus approval) holds it SHARED, whoever FIXES the month's
    money (calculate, approve, mark paid) holds it EXCLUSIVE, so the two never interleave
    even when no hr_payroll_periods row exists yet. Must run inside a transaction (it is
    released at commit/rollback). Lock order everywhere: bonus row, month lock, period row.
    """
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    await conn.execute(f"SELECT {fn}(hashtext($1))", payroll_month_lock_key(month, year))


#: Owner rule 2026-11-27: from this Bali calendar month on, bonuses run in their own monthly cycle,
#: separate from the salary payroll and paid after it. Mirrors hr_bonus_run_first_month() (393).
BONUS_RUN_FIRST_MONTH = date(2026, 11, 1)


def bonus_month_lock_key(month: int, year: int) -> str:
    """Before the bonus cycle a bonus month IS its salary month: same key, so salary work still serialises."""
    if date(year, month, 1) < BONUS_RUN_FIRST_MONTH:
        return payroll_month_lock_key(month, year)
    return f"hr_bonus_month:{year:04d}-{month:02d}"


async def _lock_bonus_month(conn: Any, month: int, year: int, *, exclusive: bool) -> None:
    """Adders hold it SHARED; whoever closes the month (salary before the cycle, the run from it) EXCLUSIVE.

    Order: allocation lock, bonus row, this lock, then the period or run row.
    """
    fn = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
    await conn.execute(f"SELECT {fn}(hashtext($1))", bonus_month_lock_key(month, year))


async def _refuse_if_bonus_month_closed(conn: Any, month: int, year: int) -> None:
    """Under _lock_bonus_month only. Raises BonusPeriodLockedError when the month takes no more bonus money."""
    first_day = date(year, month, 1)
    if await conn.fetchval("SELECT hr_bonus_month_closed($1::date)", first_day):
        msg = (
            "That month's payroll is already approved"
            if first_day < BONUS_RUN_FIRST_MONTH
            else "That month's bonus run is already closed"
        )
        raise BonusPeriodLockedError(msg)


def _run_set_sql() -> str:
    """Rows (id, in_set) of the payroll set, to join a run's inputs to who is on payroll."""
    return (
        f"(SELECT e.id, {payroll_set_sql()} AS in_set FROM hr_employees e "
        "JOIN team_members tm ON tm.id = e.team_member_id)"
    )


async def _run_figures(conn: Any, month: date, as_of: date) -> dict[str, int]:
    """What approving run `month` would do now: the screen figures the stale-screen guard compares."""
    row = await conn.fetchrow(
        f"""SELECT
              count(*) FILTER (WHERE i.status = 'approved' AND NOT i.held AND s.in_set IS TRUE) AS approved_count,
              COALESCE(sum(i.amount_idr) FILTER (WHERE i.status = 'approved' AND NOT i.held
                       AND s.in_set IS TRUE), 0)::bigint AS approved_idr,
              count(*) FILTER (WHERE i.status = 'pending' AND NOT i.held) AS pending_count,
              COALESCE(sum(i.amount_idr) FILTER (WHERE i.status = 'pending' AND NOT i.held), 0)::bigint AS pending_idr,
              count(*) FILTER (WHERE i.held) AS held_count,
              COALESCE(sum(i.amount_idr) FILTER (WHERE i.held), 0)::bigint AS held_idr,
              count(*) FILTER (WHERE i.status = 'approved' AND NOT i.held AND s.in_set IS NOT TRUE) AS carried_count
            FROM hr_bonus_run_inputs($1::date, $2::date) i
            LEFT JOIN {_run_set_sql()} s ON s.id = i.employee_id""",
        month,
        as_of,
    )
    return dict(row)


async def bonus_run_ledger_totals(conn: Any, month: date) -> dict[str, int]:
    """Ledger totals of a run: `reserved_*` is what the run pays (rows with bonus_run_id = month);
    `ever_deferred_*` is HISTORICAL: every row that was ever deferred out of `month` (deferred_from = month),
    whether it is still held, reserved by a later run or already paid by it. The deferral mark is never
    cleared, so this count does not shrink when a later run pays the row.
    """
    row = await conn.fetchrow(
        """SELECT count(*) FILTER (WHERE bonus_run_id = $1) AS reserved_count,
                  COALESCE(sum(amount_idr) FILTER (WHERE bonus_run_id = $1), 0)::bigint AS reserved_idr,
                  count(*) FILTER (WHERE deferred_from = $1) AS ever_deferred_count,
                  COALESCE(sum(amount_idr) FILTER (WHERE deferred_from = $1), 0)::bigint AS ever_deferred_idr
           FROM hr_bonus_ledger WHERE bonus_run_id = $1 OR deferred_from = $1""",
        month,
    )
    return dict(row)


_WITA = timezone(timedelta(hours=8))


def bonus_payday(month: date, periods: Any) -> tuple[date | None, date]:
    """R13, display only: (expected payday of bonus `month`, the salary month it waits on).

    The payday is the WITA paid date of the first salary paid after `month` ends, plus 7 days; None while
    that salary is unpaid, and then the salary month is the earliest one from `month` on with no paid period.
    """
    paid = [p for p in periods if p["status"] == "paid" and p["paid_at"] is not None]
    after = [
        d for d in (p["paid_at"].astimezone(_WITA).date() for p in paid) if d >= _next_month(month)
    ]
    paid_months = {(p["payroll_year"], p["payroll_month"]) for p in paid}
    waits_on = month
    while (waits_on.year, waits_on.month) in paid_months:
        waits_on = _next_month(waits_on)
    return (min(after) + timedelta(days=7) if after else None), waits_on


async def paid_salary_periods(conn: Any) -> list[Any]:
    return await conn.fetch(
        "SELECT payroll_month, payroll_year, status, paid_at FROM hr_payroll_periods WHERE status = 'paid'"
    )


async def list_bonus_runs(conn: Any, today: date) -> list[dict[str, Any]]:
    """One entry per bonus month, Nov 2026 to the current WITA month (oldest first)."""
    runs = {r["bonus_month"]: r for r in await conn.fetch("SELECT * FROM hr_bonus_runs")}
    periods = await paid_salary_periods(conn)
    entries, month = [], BONUS_RUN_FIRST_MONTH
    while month <= today.replace(day=1):
        run, ended = runs.get(month), today >= _next_month(month)
        if run is None:
            f = await _run_figures(conn, month, today)
            figures = {
                "approved_count": f["approved_count"],
                "approved_total_idr": f["approved_idr"],
                "pending_count": f["pending_count"],
                "pending_total_idr": f["pending_idr"],
                "held_count": f["held_count"],
                "held_total_idr": f["held_idr"],
            }
        else:
            t = await bonus_run_ledger_totals(conn, month)
            pending = await conn.fetchrow(
                """SELECT count(*) AS n, COALESCE(sum(amount_idr), 0)::bigint AS idr FROM hr_bonus_ledger
                   WHERE status = 'pending' AND bonus_run_id IS NULL AND deferred_from IS NULL
                     AND date_trunc('month', awarded_at AT TIME ZONE 'Asia/Makassar')::date = $1""",
                month,
            )
            figures = {
                "approved_count": t["reserved_count"],
                "approved_total_idr": t["reserved_idr"],
                "pending_count": pending["n"],
                "pending_total_idr": pending["idr"],
                "held_count": t["ever_deferred_count"],
                "held_total_idr": t["ever_deferred_idr"],
            }
        payday, waits_on = bonus_payday(month, periods)
        entries.append(
            {
                "bonus_month": month,
                "status": run["status"] if run else "open",
                "ended": ended,
                "opens_on": bonus_run_opens_on(month),
                "due": today >= bonus_run_opens_on(month),
                "proofs_until": bonus_run_opens_on(month) - timedelta(days=1),
                "can_approve": run is None
                and today >= bonus_run_opens_on(month)
                and (month == BONUS_RUN_FIRST_MONTH or _prev(month) in runs),
                "approved_at": run["approved_at"] if run else None,
                "approved_by": run["approved_by"] if run else None,
                "paid_at": run["paid_at"] if run else None,
                **figures,
                "expected_payday": payday,
                "payday_salary_month": waits_on,
            }
        )
        month = _next_month(month)
    return entries


ANNUAL_LEAVE_CODE = "annual"


async def _carry_annual_remainder(
    conn: Any,
    year: int,
    employee_id: int | None = None,
    employee_ids: list[int] | None = None,
) -> None:
    """Set each annual balance of `year` to carry what the year before left, plus or minus.

    The remainder is allocated + carried_over - used of the year before; a year that ended
    in debt carries a negative number. Pending days are left out: a pending request moves
    the remainder only once approved, and approve_leave carries that forward again.
    """
    query = """
        UPDATE hr_leave_balances AS cur
        SET carried_over = prev.allocated_days + prev.carried_over - prev.used_days
        FROM hr_leave_balances AS prev, hr_leave_types AS lt
        WHERE cur.balance_year = $1::int
          AND prev.balance_year = $1::int - 1
          AND prev.employee_id = cur.employee_id
          AND prev.leave_type_id = cur.leave_type_id
          AND lt.id = cur.leave_type_id
          AND lt.code = $2
          AND cur.carried_over
              <> prev.allocated_days + prev.carried_over - prev.used_days
    """
    params: list[Any] = [year, ANNUAL_LEAVE_CODE]
    if employee_id is not None:
        query += " AND cur.employee_id = $3::int"
        params.append(employee_id)
    elif employee_ids is not None:
        query += " AND cur.employee_id = ANY($3::int[])"
        params.append(employee_ids)
    await conn.execute(query, *params)


# The two-key advisory-lock namespace of leave balances: (HR_LEAVE_LOCK_NS, employee_id).
# Two-key locks never share keys with one-key locks such as pg_advisory_xact_lock(hashtext(..)),
# and no other two-key lock in the repository uses this first key.
HR_LEAVE_LOCK_NS = 742030


async def _lock_leave_balances(conn: Any, employee_id: int) -> None:
    """Hold one employee's leave balances until the transaction ends.

    Every leave request, approval and rejection, and every opening of a year, takes it before
    reading a balance. A check then sees what the write before it left, and no year is carried
    from a year another transaction is still changing. The database no longer stops a balance
    below zero, so this is what keeps two requests from both spending the same days.
    """
    await conn.execute(
        "SELECT pg_advisory_xact_lock($1::int, $2::int)", HR_LEAVE_LOCK_NS, employee_id
    )


async def _lock_leave_balances_a_year_opens_from(conn: Any, year: int) -> list[int]:
    """Take _lock_leave_balances for every employee `year` opens from, in id order.

    Returns the ids it locked. The caller must open `year` for exactly those employees: an
    employee whose prior-year row appears after this statement is not locked here.
    """
    rows = await conn.fetch(
        """
        SELECT prior.employee_id, pg_advisory_xact_lock($2::int, prior.employee_id)
        FROM (
            SELECT DISTINCT employee_id FROM hr_leave_balances
            WHERE balance_year = $1::int - 1
            ORDER BY employee_id
        ) AS prior
        """,
        year,
        HR_LEAVE_LOCK_NS,
    )
    return sorted(int(row["employee_id"]) for row in rows)


async def _carry_forward(conn: Any, employee_id: int, from_year: int) -> None:
    """Re-carry every later year already opened for one employee, oldest first."""
    last_year = await conn.fetchval(
        "SELECT MAX(balance_year) FROM hr_leave_balances WHERE employee_id = $1",
        employee_id,
    )
    if last_year is None:
        return
    for year in range(from_year + 1, int(last_year) + 1):
        await _carry_annual_remainder(conn, year, employee_id)


async def _open_year_balances(
    conn: Any,
    year: int,
    employee_id: int | None = None,
    employee_ids: list[int] | None = None,
) -> None:
    """Open a year's balances from the prior year's tracked leave types.

    Annual leave carries the signed remainder of the year before; every other type carries 0.
    A year opened earlier (a December request for January leave) is re-carried here too.
    `employee_ids` limits every insert and re-carry to the employees whose lock the caller
    holds; an employee outside it is left for its own next access to open under its own lock.
    """
    query = """
        INSERT INTO hr_leave_balances
            (employee_id, leave_type_id, balance_year, allocated_days,
             carried_over, used_days, pending_days)
        SELECT employee_id, leave_type_id, $1::int, allocated_days, 0, 0, 0
        FROM hr_leave_balances
        WHERE balance_year = $1::int - 1
    """
    params: list[int] = [year]
    if employee_id is not None:
        query += " AND employee_id = $2::int"
        params.append(employee_id)
    elif employee_ids is not None:
        query += " AND employee_id = ANY($2::int[])"
        params.append(employee_ids)
    query += """
        ON CONFLICT (employee_id, leave_type_id, balance_year) DO NOTHING
    """
    await conn.execute(query, *params)
    await _carry_annual_remainder(conn, year, employee_id, employee_ids)


def department_of(email: str | None, stored: str | None = None) -> str:
    """The department chip of a person: 'tax', 'setup' or 'office'.

    The org chart in hr_leave_routing is authoritative (the stored column is free
    text); the stored value is only a fallback for addresses outside both sets.
    """
    mail = (email or "").lower().strip()
    if mail in TAX_TEAM_EMAILS:
        return "tax"
    if mail in SETUP_TEAM_EMAILS:
        return "setup"
    guess = (stored or "").lower().strip()
    return guess if guess in ("tax", "setup") else "office"


def practice_group(code: str, category: str | None = None) -> str:
    """Settings dropdown group of a practice type: visa | company | tax | other."""
    low = (code or "").lower()
    cat = (category or "").lower()
    if low.startswith("tax") or cat == "tax":
        return "tax"
    if low.startswith("company") or cat in ("company", "business"):
        return "company"
    if low.startswith(("visa", "kitas", "kitap", "voa", "extension")) or cat in (
        "visa",
        "kitas",
        "kitap",
    ):
        return "visa"
    return "other"


_LOCK_ERRORS = (
    asyncpg.exceptions.LockNotAvailableError,
    asyncpg.exceptions.DeadlockDetectedError,
)


def _lock_visible_person_sql() -> str:
    # Imported at call time: hr_people_service imports this module (business_today).
    from backend.app.services.hr.hr_people_service import VISIBLE_PERSON_PREDICATE

    return f"""
        SELECT tm.id
        FROM team_members tm
        LEFT JOIN hr_employees e ON e.team_member_id = tm.id
        WHERE tm.id = $1 AND tm.email = $2 AND {VISIBLE_PERSON_PREDICATE}
        FOR SHARE OF tm
    """


CARD_EDIT_LOCK_TIMEOUT_MS = 5000  # the import's bound (C8): wait at most this for a member lock


class HRCardCode(str, Enum):
    """The closed set of card failure codes (STAFF_CARD.md)."""

    HIRE_DATE_REQUIRED = "hire_date_required"
    INVALID_INPUT = "invalid_input"
    PROFILE_NOT_OBJECT = "profile_not_object"
    DB_ERROR = "db_error"
    LOCK_TIMEOUT = "lock_timeout"


class HRCardError(Exception):
    """A card operation failed. Carries a code from HRCardCode only: a driver or
    pydantic message can quote the personal value being handled, so none propagates."""

    def __init__(self, code: HRCardCode) -> None:
        super().__init__(code.value)
        self.code = code


class HRService:
    """HR/Payroll business logic service."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool

    # ─── EMPLOYEES ───────────────────────────────────────────────────

    async def list_employees(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        """List HR employees with team member info (active only unless asked)."""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch(
                f"""
                SELECT e.*, {payroll_set_sql()} AS on_payroll,
                       tm.full_name, tm.email, tm.role, tm.department
                FROM hr_employees e
                JOIN team_members tm ON tm.id = e.team_member_id
                WHERE ($1::bool OR e.is_active = TRUE)
                ORDER BY tm.full_name
            """,
                include_inactive,
            )
            out = []
            for r in rows:
                row = self._legacy_row(r)
                row["department"] = department_of(row.get("email"), row.get("department"))
                out.append(row)
            return out

    @staticmethod
    def _legacy_row(row: Any) -> dict[str, Any]:
        """Legacy employee shape: the card `profile` is served only by the card route."""
        data = dict(row)
        data.pop("profile", None)
        return data

    async def is_on_payroll(self, employee_id: int) -> bool:
        """False only when the employee's card says `profile.on_payroll = false` (C12)."""
        async with self.db_pool.acquire() as conn:
            value = await conn.fetchval(
                f"SELECT {ON_PAYROLL_SQL} FROM hr_employees e WHERE e.id = $1", employee_id
            )
        return value is not False

    async def get_employee(self, employee_id: int) -> dict[str, Any] | None:
        """Get employee by HR employee ID."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT e.*, tm.full_name, tm.email, tm.role
                FROM hr_employees e
                JOIN team_members tm ON tm.id = e.team_member_id
                WHERE e.id = $1
            """,
                employee_id,
            )
            return self._legacy_row(row) if row else None

    async def get_employee_by_email(self, email: str) -> dict[str, Any] | None:
        """Get employee by team member email."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT e.*, tm.full_name, tm.email, tm.role
                FROM hr_employees e
                JOIN team_members tm ON tm.id = e.team_member_id
                WHERE tm.email = $1
            """,
                email,
            )
            return self._legacy_row(row) if row else None

    async def upsert_employee(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create or update HR employee record."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO hr_employees (
                    team_member_id, hire_date, base_salary_idr,
                    bank_name, bank_account, bank_account_holder,
                    npwp, ptkp_status,
                    bpjs_kesehatan_number, bpjs_ketenagakerjaan_number,
                    notes
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                ON CONFLICT (team_member_id) DO UPDATE SET
                    hire_date = EXCLUDED.hire_date,
                    base_salary_idr = EXCLUDED.base_salary_idr,
                    bank_name = EXCLUDED.bank_name,
                    bank_account = EXCLUDED.bank_account,
                    bank_account_holder = EXCLUDED.bank_account_holder,
                    npwp = EXCLUDED.npwp,
                    ptkp_status = EXCLUDED.ptkp_status,
                    bpjs_kesehatan_number = EXCLUDED.bpjs_kesehatan_number,
                    bpjs_ketenagakerjaan_number = EXCLUDED.bpjs_ketenagakerjaan_number,
                    notes = EXCLUDED.notes,
                    updated_at = NOW()
                RETURNING *
            """,
                data["team_member_id"],
                data["hire_date"],
                data["base_salary_idr"],
                data.get("bank_name"),
                data.get("bank_account"),
                data.get("bank_account_holder"),
                data.get("npwp"),
                data.get("ptkp_status", "TK/0"),
                data.get("bpjs_kesehatan_number"),
                data.get("bpjs_ketenagakerjaan_number"),
                data.get("notes"),
            )
            logger.info(f"HR employee upserted: employee_id={row['id']}")
            return self._legacy_row(row)

    # ─── STAFF CARD (contract: STAFF_CARD.md) ───────────────────────

    # Explicit column list (no `e.*`, and no `notes`: HR free text is never on the card).
    _CARD_SELECT = f"""
        SELECT e.id, e.team_member_id, e.hire_date, e.is_active, e.ptkp_status,
               e.npwp, e.bpjs_kesehatan_number, e.bpjs_ketenagakerjaan_number,
               e.bank_name, e.bank_account, e.bank_account_holder, e.profile,
               e.base_salary_idr,
               tm.full_name, tm.role, tm.department, tm.avatar
        FROM hr_employees e
        JOIN team_members tm ON tm.id = e.team_member_id
        WHERE tm.id = $1 AND COALESCE(tm.role, '') <> 'client'
          AND (tm.active = true OR lower(trim(COALESCE(tm.role, ''))) IN ({GROUP_STAFF_ROLES_SQL}))
    """

    # $11 is a Python dict bound to jsonb: the pool codec encodes it exactly once. $12 is the
    # text[] of cleared keys (C11): a cleared column becomes NULL, a cleared profile key is
    # removed, `contract_number` removes `profile.contract.number`; empty for the import.
    _CARD_UPDATE_SQL = """
        UPDATE hr_employees SET
            hire_date = COALESCE($2, hire_date),
            npwp = CASE WHEN 'npwp' = ANY($12::text[]) THEN NULL ELSE COALESCE($3, npwp) END,
            ptkp_status = COALESCE($4, ptkp_status),
            bpjs_kesehatan_number = CASE WHEN 'bpjs_kesehatan_number' = ANY($12::text[]) THEN NULL ELSE COALESCE($5, bpjs_kesehatan_number) END,
            bpjs_ketenagakerjaan_number = CASE WHEN 'bpjs_ketenagakerjaan_number' = ANY($12::text[]) THEN NULL ELSE COALESCE($6, bpjs_ketenagakerjaan_number) END,
            bank_name = CASE WHEN 'bank_name' = ANY($12::text[]) THEN NULL ELSE COALESCE($7, bank_name) END,
            bank_account = CASE WHEN 'bank_account' = ANY($12::text[]) THEN NULL ELSE COALESCE($8, bank_account) END,
            bank_account_holder = CASE WHEN 'bank_account_holder' = ANY($12::text[]) THEN NULL ELSE COALESCE($9, bank_account_holder) END,
            is_active = COALESCE($10, is_active),
            profile = ((CASE WHEN jsonb_typeof(profile) = 'object' THEN profile ELSE '{}'::jsonb END)
                    - $12::text[])
                || $11::jsonb
                || CASE WHEN $11::jsonb ? 'docs' THEN jsonb_build_object(
                    'docs',
                    (CASE WHEN jsonb_typeof(profile->'docs') = 'object' THEN profile->'docs'
                          ELSE '{}'::jsonb END) || ($11::jsonb->'docs'))
                    ELSE '{}'::jsonb END
                || CASE WHEN $11::jsonb ? 'contract' OR ('contract_number' = ANY($12::text[])
                                          AND jsonb_typeof(profile->'contract') = 'object')
                    THEN jsonb_build_object(
                    'contract',
                    ((CASE WHEN jsonb_typeof(profile->'contract') = 'object' THEN profile->'contract'
                           ELSE '{}'::jsonb END)
                        - ARRAY(SELECT 'number' WHERE 'contract_number' = ANY($12::text[])))
                    || COALESCE($11::jsonb->'contract', '{}'::jsonb))
                    ELSE '{}'::jsonb END,
            updated_at = NOW()
        WHERE team_member_id = $1
        RETURNING id, jsonb_typeof(profile) AS profile_type
    """

    _CARD_INSERT_SQL = """
        INSERT INTO hr_employees (
            team_member_id, hire_date, base_salary_idr, npwp, ptkp_status,
            bpjs_kesehatan_number, bpjs_ketenagakerjaan_number,
            bank_name, bank_account, bank_account_holder, is_active, profile
        )
        SELECT tm.id, $2, 0, $3, COALESCE($4, 'TK/0'), $5, $6, $7, $8, $9,
               COALESCE($10, TRUE), $11::jsonb
        FROM team_members tm
        WHERE tm.id = $1
          AND NOT EXISTS (SELECT 1 FROM hr_employees x WHERE x.team_member_id = $1)
        ON CONFLICT (team_member_id) DO NOTHING
        RETURNING id, jsonb_typeof(profile) AS profile_type
    """

    async def get_card_for_member(self, team_member_id: str) -> dict[str, Any] | None:
        """The staff member's HR card, keyed by the team_members PRIMARY KEY (never an email).

        None when there is no hr_employees row (or the key is not a staff row).
        """
        try:
            async with self.db_pool.acquire() as conn:
                row = await conn.fetchrow(self._CARD_SELECT, team_member_id)
        except Exception:
            raise HRCardError(HRCardCode.DB_ERROR) from None
        return dict(row) if row else None

    @staticmethod
    def _checked_patch(
        fields: dict[str, Any], profile_patch: Any
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Input checks that never put a value in an error: a non-object is rejected as is."""
        if not isinstance(fields, dict) or not isinstance(profile_patch, dict):
            raise HRCardError(HRCardCode.PROFILE_NOT_OBJECT)
        for key in ("docs", "contract"):
            if key in profile_patch and not isinstance(profile_patch[key], dict):
                raise HRCardError(HRCardCode.PROFILE_NOT_OBJECT)
        hire = fields.get("hire_date")
        if isinstance(hire, str):  # DATE parameters take date objects only
            try:
                fields = {**fields, "hire_date": date.fromisoformat(hire)}
            except ValueError:
                raise HRCardError(HRCardCode.INVALID_INPUT) from None
        elif hire is not None and not isinstance(hire, date):
            raise HRCardError(HRCardCode.INVALID_INPUT)
        return fields, profile_patch

    async def lock_staff_member(self, conn: Any, team_member_id: str, email: str) -> bool:
        """Lock the team_members row FOR SHARE, re-checking exact email and staff in the same
        statement. False when the row no longer matches; a lock timeout or deadlock is
        HRCardError(LOCK_TIMEOUT). Runs in a savepoint so a failed lock aborts nothing else."""
        try:
            async with conn.transaction():
                found = await conn.fetchval(
                    "SELECT id FROM team_members WHERE id = $1 AND email = $2 "
                    "AND COALESCE(role, '') <> 'client' FOR SHARE",
                    team_member_id,
                    email,
                )
        except _LOCK_ERRORS:
            raise HRCardError(HRCardCode.LOCK_TIMEOUT) from None
        except Exception:
            raise HRCardError(HRCardCode.DB_ERROR) from None
        return found is not None

    async def merge_card_on(
        self,
        conn: Any,
        team_member_id: str,
        fields: dict[str, Any],
        profile_patch: dict[str, Any],
        clear: Sequence[str] = (),
    ) -> int | None:
        """Non-clobbering card write on a caller-owned connection (the import batches many).

        `clear` (C11, the HTTP edit only) names columns to set NULL and profile keys to remove
        in the same statement; an insert has nothing to clear and ignores it.

        Returns the row id, or None when no row was written (no such member). A
        concurrent insert falls through to the update; a stored profile that is not
        an object after the merge fails and rolls this write back.
        """
        fields, profile_patch = self._checked_patch(fields, profile_patch)
        cleared = sorted({str(k) for k in clear})
        args = (
            team_member_id,
            fields.get("hire_date"),
            fields.get("npwp"),
            fields.get("ptkp_status"),
            fields.get("bpjs_kesehatan_number"),
            fields.get("bpjs_ketenagakerjaan_number"),
            fields.get("bank_name"),
            fields.get("bank_account"),
            fields.get("bank_account_holder"),
            fields.get("is_active"),
            profile_patch,  # a dict: the pool codec encodes it once
        )
        try:
            async with conn.transaction():
                row = await conn.fetchrow(self._CARD_UPDATE_SQL, *args, cleared)
                if row is None:
                    if fields.get("hire_date") is None:
                        raise HRCardError(HRCardCode.HIRE_DATE_REQUIRED)
                    row = await conn.fetchrow(self._CARD_INSERT_SQL, *args)
                    if row is None:  # a concurrent writer inserted the row: update it
                        row = await conn.fetchrow(self._CARD_UPDATE_SQL, *args, cleared)
                if row is not None and row["profile_type"] != "object":
                    raise HRCardError(HRCardCode.PROFILE_NOT_OBJECT)
        except HRCardError:
            raise
        except _LOCK_ERRORS:
            raise HRCardError(HRCardCode.LOCK_TIMEOUT) from None
        except Exception:
            raise HRCardError(HRCardCode.DB_ERROR) from None
        if row is None:
            return None
        logger.info(f"HR card merged: employee_id={row['id']}")
        return row["id"]

    async def lock_visible_person(self, conn: Any, team_member_id: str, email: str) -> bool:
        """Lock the team_members row FOR SHARE, re-checking in the SAME statement that the
        member is still a person the People console shows (the full `VISIBLE_PERSON_PREDICATE`:
        active, not client/monitoring/partner, with an HR row or a named staff role) and that the
        stored email is the one the route looked up. False when the row no longer qualifies.
        A savepoint keeps a failed lock from aborting the caller's transaction."""
        try:
            async with conn.transaction():
                found = await conn.fetchval(_lock_visible_person_sql(), team_member_id, email)
        except _LOCK_ERRORS:
            raise HRCardError(HRCardCode.LOCK_TIMEOUT) from None
        except Exception:
            raise HRCardError(HRCardCode.DB_ERROR) from None
        return found is not None

    _EMPLOYEE_ID_SQL = "SELECT id FROM hr_employees WHERE team_member_id = $1"
    # Staff only, in the statement itself: team_members also holds the portal client rows.
    _WHATSAPP_UPDATE_SQL = """
        UPDATE team_members SET whatsapp = $2, updated_at = NOW()
        WHERE id = $1 AND lower(trim(COALESCE(role, ''))) <> 'client'
        RETURNING id
    """

    async def edit_card(
        self,
        team_member_id: str,
        email: str,
        fields: dict[str, Any],
        profile_patch: dict[str, Any],
        clear: Sequence[str],
        *,
        whatsapp: str | None = None,
    ) -> int | None:
        """One HR admin edit of one card (C11): lock the member, merge and clear, one transaction.

        Same `lock_timeout` as the import (C8), same merge as C5. The member lock re-checks the
        People visibility predicate, so a member deactivated or turned monitoring/partner after
        the route's lookup is not written. Returns the row id, or None when the person no longer
        qualifies. Failures are HRCardError codes; no value reaches any message or log.

        `whatsapp` (DAI-153), already normalised by the route's body model, is written to
        `team_members.whatsapp` in the same transaction, on a staff row only (`role <> 'client'`
        in the UPDATE itself, beside the visibility lock). A WhatsApp-only edit needs an existing
        HR row and leaves hr_employees untouched.
        """
        try:
            async with self.db_pool.acquire() as conn, conn.transaction():
                await conn.execute(f"SET LOCAL lock_timeout = {int(CARD_EDIT_LOCK_TIMEOUT_MS)}")
                # One lock order with the HR document door (STAFF_CARD.md C13): the per-member
                # advisory lock first, then the row lock, so a unit change cannot land between the
                # door's unit read and its folder move.
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext('hr_docs_folder:'||$1))", team_member_id
                )
                if not await self.lock_visible_person(conn, team_member_id, email):
                    return None
                if whatsapp is None:
                    return await self.merge_card_on(
                        conn, team_member_id, fields, profile_patch, clear
                    )
                if fields or profile_patch or clear:
                    row_id = await self.merge_card_on(
                        conn, team_member_id, fields, profile_patch, clear
                    )
                else:
                    row_id = await conn.fetchval(self._EMPLOYEE_ID_SQL, team_member_id)
                if row_id is None:
                    return None
                written = await conn.fetchval(self._WHATSAPP_UPDATE_SQL, team_member_id, whatsapp)
                if written is None:  # a client row, or gone: undo the card write too
                    raise HRCardError(HRCardCode.DB_ERROR)
                return row_id
        except HRCardError:
            raise
        except _LOCK_ERRORS:
            raise HRCardError(HRCardCode.LOCK_TIMEOUT) from None
        except Exception:
            raise HRCardError(HRCardCode.DB_ERROR) from None

    # ─── BONUS RATES ─────────────────────────────────────────────────

    async def list_bonus_rates(self) -> list[dict[str, Any]]:
        """List all bonus rates."""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT br.*, pt.name as practice_type_name
                FROM hr_bonus_rates br
                LEFT JOIN practice_types pt ON pt.code = br.practice_type_code
                ORDER BY br.practice_type_code
            """)
            return [dict(r) for r in rows]

    async def upsert_bonus_rate(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create or update a bonus rate."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO hr_bonus_rates (
                    practice_type_code, amount_idr, effective_from,
                    effective_to, is_active, notes
                ) VALUES ($1, $2, $3, $4, $5, $6)
                ON CONFLICT (practice_type_code) DO UPDATE SET
                    amount_idr = EXCLUDED.amount_idr,
                    effective_from = EXCLUDED.effective_from,
                    effective_to = EXCLUDED.effective_to,
                    is_active = EXCLUDED.is_active,
                    notes = EXCLUDED.notes,
                    updated_at = NOW()
                RETURNING *
            """,
                data["practice_type_code"],
                data["amount_idr"],
                data.get("effective_from") or business_today(),
                data.get("effective_to"),
                data.get("is_active", True),
                data.get("notes"),
            )
            logger.info(
                "Bonus rate upserted: rate_id=%s",
                row["id"],
            )
            return dict(row)

    # ─── BONUSES ─────────────────────────────────────────────────────

    async def list_bonuses(
        self,
        employee_id: int | None = None,
        status: str | None = None,
        month: int | None = None,
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        """List bonus ledger entries with filters."""
        async with self.db_pool.acquire() as conn:
            query = """
                SELECT bl.*, tm.full_name as employee_name, tm.email as employee_email,
                       tm.department as employee_department,
                       p.status as practice_status, c.full_name as client_name
                FROM hr_bonus_ledger bl
                JOIN hr_employees e ON e.id = bl.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                LEFT JOIN practices p ON p.id = bl.practice_id
                LEFT JOIN clients c ON c.id = p.client_id
                WHERE 1=1
            """
            params: list[Any] = []
            idx = 1

            if employee_id is not None:
                query += f" AND bl.employee_id = ${idx}"
                params.append(employee_id)
                idx += 1

            if status is not None:
                query += f" AND bl.status = ${idx}"
                params.append(status)
                idx += 1

            if month is not None and year is not None:
                query += (
                    " AND EXTRACT(MONTH FROM"
                    f" (bl.awarded_at AT TIME ZONE 'Asia/Makassar')) = ${idx}"
                )
                params.append(month)
                idx += 1
                query += (
                    f" AND EXTRACT(YEAR FROM (bl.awarded_at AT TIME ZONE 'Asia/Makassar')) = ${idx}"
                )
                params.append(year)
                idx += 1

            query += " ORDER BY bl.awarded_at DESC"
            rows = await conn.fetch(query, *params)
            out = []
            for r in rows:
                row = dict(r)
                row.pop("client_request_id", None)  # idempotency key: never served
                row["employee_department"] = department_of(
                    row.get("employee_email"), row.get("employee_department")
                )
                out.append(row)
            return out

    async def list_bonus_historical(
        self,
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        """List the pre-system bonus recaps imported from PDF (migration 099).

        These rows are an accounting record of what was paid BEFORE the bonus
        ledger existed. They are a SEPARATE source from ``hr_bonus_ledger`` and
        the two overlap on some months with different totals — callers must
        present them side by side for reconciliation and must NEVER sum them.
        """
        async with self.db_pool.acquire() as conn:
            query = """
                SELECT h.id, h.employee_name, h.employee_id,
                       h.bonus_month, h.bonus_year, h.total_amount_idr,
                       h.task_count, h.source_pdf, h.accounting_total_data,
                       h.accounting_not_paid, h.accounting_paid,
                       h.imported_at, h.notes
                FROM hr_bonus_historical h
            """
            params: list[Any] = []
            if year is not None:
                query += " WHERE h.bonus_year = $1"
                params.append(year)

            query += " ORDER BY h.bonus_year DESC, h.bonus_month DESC, h.employee_name"
            rows = await conn.fetch(query, *params)
            return [dict(r) for r in rows]

    async def approve_bonus(self, bonus_id: int, approved_by: str) -> dict[str, Any]:
        """Approve a pending bonus, unless its payroll month is already approved or paid, its
        employee is outside the payroll set (OffPayrollError) or the approver is the employee
        it is for (SelfApprovalError, a ValueError)."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                cur = await conn.fetchrow(
                    """
                    SELECT status, employee_id, deferred_from,
                           (SELECT b.team_member_id FROM hr_employees b
                             WHERE b.id = hr_bonus_ledger.employee_id) AS beneficiary,
                           EXTRACT(MONTH FROM (awarded_at AT TIME ZONE 'Asia/Makassar'))::int AS m,
                           EXTRACT(YEAR FROM (awarded_at AT TIME ZONE 'Asia/Makassar'))::int AS y
                    FROM hr_bonus_ledger WHERE id = $1 FOR UPDATE
                    """,
                    bonus_id,
                )
                if not cur or cur["status"] != "pending":
                    msg = f"Bonus {bonus_id} not found or not pending"
                    raise ValueError(msg)
                await _lock_bonus_month(conn, cur["m"], cur["y"], exclusive=False)
                if not cur.get("deferred_from"):
                    await _refuse_if_bonus_month_closed(conn, cur["m"], cur["y"])
                in_set = await conn.fetchval(
                    f"SELECT {payroll_set_sql()} FROM hr_employees e "
                    "JOIN team_members tm ON tm.id = e.team_member_id "
                    "WHERE e.id = $1 FOR SHARE OF e, tm",
                    cur["employee_id"],
                )
                if in_set is not True:
                    msg = "This person is not on payroll"
                    raise OffPayrollError(msg)
                beneficiary = cur.get("beneficiary")  # the login the bonus is for, if it has a card
                if beneficiary is not None and str(beneficiary) == str(approved_by):
                    msg = "A bonus needs an approver other than the person it is for"
                    raise SelfApprovalError(msg)
                row = await conn.fetchrow(
                    """
                    UPDATE hr_bonus_ledger
                    SET status = 'approved', approved_by = $2, approved_at = NOW()
                    WHERE id = $1 AND status = 'pending'
                    RETURNING *
                    """,
                    bonus_id,
                    approved_by,
                )
            logger.info("Bonus %s approved", bonus_id)
            out = dict(row)
            out.pop("client_request_id", None)  # idempotency key: never served
            return out

    # ─── MANUAL BONUSES ──────────────────────────────────────────────

    async def list_bonus_practice_types(self) -> list[dict[str, Any]]:
        """Active practice types for the rate / manual-bonus dropdowns, tax included."""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT code, name, category
                FROM practice_types
                WHERE is_active = TRUE
                ORDER BY code
            """)
        out = [
            {
                "code": r["code"],
                "name": r["name"],
                "category": r["category"],
                "group": practice_group(r["code"], r["category"]),
            }
            for r in rows
        ]
        order = {"visa": 0, "company": 1, "tax": 2, "other": 3}
        out.sort(key=lambda t: (order[t["group"]], str(t["name"] or "").lower()))
        return out

    async def create_manual_bonus(
        self,
        *,
        employee_id: int,
        amount_idr: int,
        reason: str,
        practice_type_code: str | None,
        awarded_on: date,
        created_by: str,
        client_request_id: UUID | None = None,
    ) -> dict[str, Any] | None:
        """Insert a pending manual bonus. None when the employee is unknown or inactive.

        Raises ValueError for an unknown service code, OffPayrollError when the employee's
        card says they are not on payroll, and BonusPeriodLockedError when the payroll month
        of `awarded_on` is already approved or paid.

        `client_request_id` (migration 480) is the idempotency key of one submit attempt:
        the kita dialog keeps it across retries of the SAME payload. A retry that finds the
        row the first attempt committed returns that row instead of inserting a twin, with
        no second period/payroll check; the key reused for a DIFFERENT bonus raises
        BonusClientRequestReuseError. Old clients send no key and behave exactly as before.
        The key is never part of the returned bonus.
        """
        awarded_at = datetime.combine(awarded_on, time(12, 0), tzinfo=ZoneInfo(BUSINESS_TZ))
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                if client_request_id is not None:
                    seen = await self._bonus_for_client_request(conn, client_request_id)
                    if seen is not None:
                        logger.info("Manual bonus %s replayed for the same request", seen["id"])
                        return self._reuse_client_request_bonus(
                            seen,
                            employee_id=employee_id,
                            amount_idr=amount_idr,
                            reason=reason,
                            awarded_on=awarded_on,
                        )
                emp = await conn.fetchrow(
                    f"SELECT e.id, {payroll_set_sql()} AS on_payroll "
                    "FROM hr_employees e JOIN team_members tm ON tm.id = e.team_member_id "
                    "WHERE e.id = $1 AND e.is_active = TRUE",
                    employee_id,
                )
                if not emp:
                    return None
                if not emp["on_payroll"]:
                    msg = "This person is not on payroll"
                    raise OffPayrollError(msg)
                if practice_type_code:
                    known = await conn.fetchval(
                        "SELECT 1 FROM practice_types WHERE code = $1 AND is_active = TRUE",
                        practice_type_code,
                    )
                    if not known:
                        msg = "Unknown or inactive service"
                        raise ValueError(msg)
                await _lock_bonus_month(conn, awarded_on.month, awarded_on.year, exclusive=False)
                await _refuse_if_bonus_month_closed(conn, awarded_on.month, awarded_on.year)
                if client_request_id is None:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO hr_bonus_ledger (
                            employee_id, practice_type_code, amount_idr, status,
                            awarded_at, source, reason, created_by
                        ) VALUES ($1, $2, $3, 'pending', $4, 'manual', $5, $6)
                        RETURNING *
                        """,
                        employee_id,
                        practice_type_code or MANUAL_BONUS_CODE,
                        amount_idr,
                        awarded_at,
                        reason.strip(),
                        created_by,
                    )
                else:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO hr_bonus_ledger (
                            employee_id, practice_type_code, amount_idr, status,
                            awarded_at, source, reason, created_by, client_request_id
                        ) VALUES ($1, $2, $3, 'pending', $4, 'manual', $5, $6, $7)
                        ON CONFLICT (client_request_id) WHERE client_request_id IS NOT NULL
                        DO NOTHING
                        RETURNING *
                        """,
                        employee_id,
                        practice_type_code or MANUAL_BONUS_CODE,
                        amount_idr,
                        awarded_at,
                        reason.strip(),
                        created_by,
                        client_request_id,
                    )
                    if row is None:
                        # Two identical requests raced; the other one inserted. Its row
                        # decides, with the same rule as the read at the top.
                        winner = await self._bonus_for_client_request(conn, client_request_id)
                        return self._reuse_client_request_bonus(
                            winner,
                            employee_id=employee_id,
                            amount_idr=amount_idr,
                            reason=reason,
                            awarded_on=awarded_on,
                        )
        logger.info("Manual bonus %s created for employee %s", row["id"], employee_id)
        out = dict(row)
        out.pop("client_request_id", None)  # the key is a write detail, never served
        return out

    @staticmethod
    async def _bonus_for_client_request(
        conn: Any, client_request_id: UUID
    ) -> dict[str, Any] | None:
        """The manual bonus a client_request_id already names, or None. The WITA calendar
        day of awarded_at comes along so the caller can compare it with the request date."""
        row = await conn.fetchrow(
            """SELECT *, (awarded_at AT TIME ZONE 'Asia/Makassar')::date AS awarded_on
               FROM hr_bonus_ledger WHERE client_request_id = $1""",
            client_request_id,
        )
        return dict(row) if row else None

    @staticmethod
    def _reuse_client_request_bonus(
        seen: dict[str, Any] | None,
        *,
        employee_id: int,
        amount_idr: int,
        reason: str,
        awarded_on: date,
    ) -> dict[str, Any]:
        """Decide what a repeated client_request_id means.

        Same employee, amount, reason and awarded day: the first submit committed and its
        answer was lost, so return THAT bonus (same shape a fresh create returns). Any
        difference is a key reused for a different bonus, a client bug:
        BonusClientRequestReuseError. `seen` None cannot happen (the unique index and the
        race read guarantee a row), but it is the same refusal rather than a crash.
        """
        same = (
            seen is not None
            and seen["employee_id"] == employee_id
            and seen["amount_idr"] == amount_idr
            and (seen["reason"] or "") == reason.strip()
            and seen["awarded_on"] == awarded_on
        )
        if not same:
            msg = "This request was already used for a different bonus"
            raise BonusClientRequestReuseError(msg)
        out = dict(seen)
        out.pop("client_request_id", None)  # the key is a write detail, never served
        out.pop("awarded_on", None)  # comparison helper, not a column of the ledger
        return out

    async def reject_bonus(
        self, bonus_id: int, rejected_by: str, note: str | None = None
    ) -> dict[str, Any]:
        """Reject a pending bonus (practice or manual).

        One statement decides: LookupError when no bonus has that id, ValueError when it
        exists but is not pending. The existence probe shares the UPDATE's snapshot.
        """
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                row = await conn.fetchrow(
                    """
                    WITH upd AS (
                        UPDATE hr_bonus_ledger
                        SET status = 'rejected', approved_by = $2, approved_at = NOW(),
                            notes = COALESCE($3, notes)
                        WHERE id = $1 AND status = 'pending'
                        RETURNING *
                    )
                    SELECT upd.*, EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE id = $1) AS _existed
                    FROM (SELECT 1) AS one LEFT JOIN upd ON TRUE
                    """,
                    bonus_id,
                    rejected_by,
                    note,
                )
            if row is None or row["id"] is None:
                if row is not None and row["_existed"]:
                    msg = f"Bonus {bonus_id} is not pending"
                    raise ValueError(msg)
                msg = f"Bonus {bonus_id} not found"
                raise LookupError(msg)
            logger.info("Bonus %s rejected", bonus_id)
            out = dict(row)
            out.pop("_existed", None)
            out.pop("client_request_id", None)  # idempotency key: never served
            return out

    async def delete_manual_bonus(self, bonus_id: int) -> str:
        """Delete a pending manual bonus: 'deleted', 'missing' (no such id) or 'conflict'
        (exists but is not a pending manual bonus). One statement, one snapshot."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=False)
                row = await conn.fetchrow(
                    """
                    WITH del AS (
                        DELETE FROM hr_bonus_ledger
                        WHERE id = $1 AND source = 'manual' AND status = 'pending'
                        RETURNING id
                    )
                    SELECT (SELECT id FROM del) AS deleted_id,
                           EXISTS (SELECT 1 FROM hr_bonus_ledger WHERE id = $1) AS existed
                    """,
                    bonus_id,
                )
        if row["deleted_id"] is not None:
            return "deleted"
        return "conflict" if row["existed"] else "missing"

    async def get_bonus_summary(
        self,
        employee_id: int,
        month: int,
        year: int,
    ) -> dict[str, Any]:
        """Get bonus summary for an employee in a given month."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    COUNT(*) as bonus_count,
                    COALESCE(SUM(amount_idr) FILTER (WHERE status IN ('approved','paid')), 0) as approved_total,
                    COALESCE(SUM(amount_idr) FILTER (WHERE status = 'pending'), 0) as pending_total,
                    COALESCE(SUM(amount_idr), 0) as grand_total
                FROM hr_bonus_ledger
                WHERE employee_id = $1
                  AND status NOT IN ('rejected', 'reversed', 'cancelled')
                  AND EXTRACT(MONTH FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $2
                  AND EXTRACT(YEAR FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $3
            """,
                employee_id,
                month,
                year,
            )
            return dict(row)

    # ─── PAYROLL ─────────────────────────────────────────────────────

    async def calculate_payroll(
        self,
        month: int,
        year: int,
        created_by: str,
    ) -> dict[str, Any]:
        """
        Calculate payroll for a given month.
        Creates period + payslips + deductions for all active employees that are on payroll
        (card `profile.on_payroll` is not false). Payslips of this period that belong to
        anyone outside that set (inactive login, client/monitoring/partner role, inactive card or
        off-payroll card) are deleted in the same transaction, unless the period was
        already approved or paid when this call found it.
        """
        period_start = date(year, month, 1)
        as_of = business_today()
        last_day = calendar.monthrange(year, month)[1]
        period_end = date(year, month, last_day)

        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=True)
                await _lock_payroll_month(conn, month, year, exclusive=True)
                prior_status = await conn.fetchval(
                    "SELECT status FROM hr_payroll_periods "
                    "WHERE payroll_month = $1 AND payroll_year = $2",
                    month,
                    year,
                )
                # Create or get period
                period = await conn.fetchrow(
                    """
                    INSERT INTO hr_payroll_periods (
                        payroll_month, payroll_year, period_start, period_end,
                        status, created_by
                    ) VALUES ($1, $2, $3, $4, 'calculated', $5)
                    ON CONFLICT (payroll_month, payroll_year) DO UPDATE SET
                        status = 'calculated', updated_at = NOW()
                    RETURNING *
                """,
                    month,
                    year,
                    period_start,
                    period_end,
                    created_by,
                )
                period_id = period["id"]

                # Get all active employees that are on payroll
                employees = await conn.fetch(f"""
                    SELECT e.*, tm.full_name, tm.email
                    FROM hr_employees e
                    JOIN team_members tm ON tm.id = e.team_member_id
                    WHERE {payroll_set_sql()}
                    FOR SHARE OF e, tm
                """)  # share locks: a concurrent card or login edit waits for this commit

                payslips = []
                for emp in employees:
                    salary = emp["base_salary_idr"]
                    emp_id = emp["id"]
                    ptkp = emp["ptkp_status"]

                    bonus_row = await conn.fetchrow(
                        """SELECT COALESCE(SUM(amount_idr), 0) AS total
                           FROM hr_payroll_bonus_inputs($2, $3, $4)
                           WHERE employee_id=$1 AND status='approved' AND NOT held""",
                        emp_id,
                        period_start,
                        period_id,
                        as_of,
                    )
                    # SUM(bigint) is numeric: asyncpg returns Decimal, which the float tax maths rejects.
                    bonus_total = int(bonus_row["total"])

                    # Calculate BPJS
                    bpjs = calculate_bpjs(salary)

                    # Employee deductions
                    ded_kes = bpjs["kesehatan"]["employee"]
                    ded_jht = bpjs["jht"]["employee"]
                    ded_jp = bpjs["jp"]["employee"]
                    pph21 = calculate_pph21_monthly(salary + bonus_total, ptkp)
                    deduction_total = ded_kes + ded_jht + ded_jp + pph21

                    # Net salary
                    net = salary + bonus_total - deduction_total

                    pph21_label = "PPh21"
                    entered = None
                    if december_tax.needs_final_pph21(month, year):
                        pph21_label = december_tax.PPH21_ESTIMATE_LABEL
                        if prior_status == "calculated":  # only such a period has figures
                            entered = await december_tax.entered_pph21(
                                conn, emp_id, period_id, salary
                            )

                    # Delete existing payslip for recalculation
                    await conn.execute(
                        """
                        DELETE FROM hr_deductions WHERE payslip_id IN (
                            SELECT id FROM hr_payslips
                            WHERE employee_id = $1 AND payroll_period_id = $2
                        )
                    """,
                        emp_id,
                        period_id,
                    )
                    await conn.execute(
                        """
                        DELETE FROM hr_payslips
                        WHERE employee_id = $1 AND payroll_period_id = $2
                    """,
                        emp_id,
                        period_id,
                    )

                    # Insert payslip
                    payslip = await conn.fetchrow(
                        """
                        INSERT INTO hr_payslips (
                            payroll_period_id, employee_id, base_salary_idr,
                            bonus_total_idr, deduction_total_idr, net_salary_idr
                        ) VALUES ($1, $2, $3, $4, $5, $6)
                        RETURNING *
                    """,
                        period_id,
                        emp_id,
                        salary,
                        bonus_total,
                        deduction_total,
                        net,
                    )
                    payslip_id = payslip["id"]

                    # Insert deduction items
                    deduction_items = [
                        ("bpjs_kes_employee", "BPJS Kesehatan (1%)", ded_kes, False),
                        (
                            "bpjs_kes_employer",
                            "BPJS Kesehatan (4%)",
                            bpjs["kesehatan"]["employer"],
                            True,
                        ),
                        ("bpjs_jht_employee", "BPJS JHT (2%)", ded_jht, False),
                        ("bpjs_jht_employer", "BPJS JHT (3.7%)", bpjs["jht"]["employer"], True),
                        ("bpjs_jkk", "BPJS JKK (0.24%)", bpjs["jkk"]["employer"], True),
                        ("bpjs_jkm", "BPJS JKM (0.30%)", bpjs["jkm"]["employer"], True),
                        ("bpjs_jp_employee", "BPJS JP (1%)", ded_jp, False),
                        ("bpjs_jp_employer", "BPJS JP (2%)", bpjs["jp"]["employer"], True),
                        ("pph21", pph21_label, pph21, False),
                    ]
                    for dtype, label, amount, is_employer in deduction_items:
                        if amount > 0:
                            await conn.execute(
                                """
                                INSERT INTO hr_deductions (
                                    payslip_id, deduction_type, label, amount_idr, is_employer
                                ) VALUES ($1, $2, $3, $4, $5)
                            """,
                                payslip_id,
                                dtype,
                                label,
                                amount,
                                is_employer,
                            )
                    if entered is not None:
                        await december_tax.write_final_pph21(conn, payslip_id, entered)
                        deduction_total += max(entered, 0) - pph21
                        net += pph21 - entered

                    payslips.append(
                        {
                            "employee_name": emp["full_name"],
                            "base_salary": salary,
                            "bonus_total": bonus_total,
                            "deduction_total": deduction_total,
                            "net_salary": net,
                        }
                    )

                if prior_status not in ("approved", "paid"):
                    kept = [emp["id"] for emp in employees]
                    await conn.execute(
                        """
                        DELETE FROM hr_deductions WHERE payslip_id IN (
                            SELECT id FROM hr_payslips
                            WHERE payroll_period_id = $1 AND employee_id <> ALL($2::int[])
                        )
                    """,
                        period_id,
                        kept,
                    )
                    await conn.execute(
                        """
                        DELETE FROM hr_payslips
                        WHERE payroll_period_id = $1 AND employee_id <> ALL($2::int[])
                    """,
                        period_id,
                        kept,
                    )

                logger.info(f"Payroll calculated: {month}/{year}, {len(payslips)} employees")
                return {
                    "period_id": period_id,
                    "month": month,
                    "year": year,
                    "employee_count": len(payslips),
                    "payslips": payslips,
                }

    async def list_payroll_periods(self) -> list[dict[str, Any]]:
        """List all payroll periods."""
        async with self.db_pool.acquire() as conn:
            rows = await conn.fetch("""
                SELECT pp.*,
                    COUNT(ps.id) as payslip_count,
                    COALESCE(SUM(ps.net_salary_idr), 0) as total_net
                FROM hr_payroll_periods pp
                LEFT JOIN hr_payslips ps ON ps.payroll_period_id = pp.id
                GROUP BY pp.id
                ORDER BY pp.payroll_year DESC, pp.payroll_month DESC
            """)
            return [dict(r) for r in rows]

    async def get_payslips(
        self,
        employee_id: int | None = None,
        period_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """Get payslips with filters."""
        async with self.db_pool.acquire() as conn:
            query = """
                SELECT ps.*, tm.full_name as employee_name, tm.email as employee_email,
                       pp.payroll_month, pp.payroll_year, pp.status as period_status,
                       (SELECT d.amount_idr - ps.allowance_total_idr FROM hr_deductions d
                        WHERE d.payslip_id = ps.id AND d.deduction_type = 'pph21'
                          AND d.label = $1) AS december_pph21_idr
                FROM hr_payslips ps
                JOIN hr_employees e ON e.id = ps.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                JOIN hr_payroll_periods pp ON pp.id = ps.payroll_period_id
                WHERE 1=1
            """
            params: list[Any] = [december_tax.PPH21_FINAL_LABEL]
            idx = 2

            if employee_id is not None:
                query += f" AND ps.employee_id = ${idx}"
                params.append(employee_id)
                idx += 1
            if period_id is not None:
                query += f" AND ps.payroll_period_id = ${idx}"
                params.append(period_id)
                idx += 1

            query += " ORDER BY pp.payroll_year DESC, pp.payroll_month DESC"
            rows = await conn.fetch(query, *params)
            return [dict(r) for r in rows]

    async def get_payslip_detail(self, payslip_id: int) -> dict[str, Any] | None:
        """Get full payslip with deductions."""
        async with self.db_pool.acquire() as conn:
            payslip = await conn.fetchrow(
                """
                SELECT ps.*, tm.full_name, tm.email,
                       pp.payroll_month, pp.payroll_year, pp.status as period_status
                FROM hr_payslips ps
                JOIN hr_employees e ON e.id = ps.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                JOIN hr_payroll_periods pp ON pp.id = ps.payroll_period_id
                WHERE ps.id = $1
            """,
                payslip_id,
            )
            if not payslip:
                return None

            deductions = await conn.fetch(
                """
                SELECT * FROM hr_deductions WHERE payslip_id = $1
                ORDER BY is_employer, deduction_type
            """,
                payslip_id,
            )

            result = dict(payslip)
            result["deductions"] = [dict(d) for d in deductions]
            return result

    async def set_december_pph21(self, payslip_id: int, amount: int) -> dict[str, Any] | None:
        """Enter the tax team's December PPh21 on one slip (negative = refund). None: no such slip."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                seen = await conn.fetchrow(
                    """SELECT pp.payroll_month, pp.payroll_year FROM hr_payslips ps
                       JOIN hr_payroll_periods pp ON pp.id = ps.payroll_period_id
                       WHERE ps.id = $1""",
                    payslip_id,
                )
                if not seen:
                    return None
                month, year = seen["payroll_month"], seen["payroll_year"]
                if not december_tax.needs_final_pph21(month, year):
                    msg = "Only a December payslip takes a PPh21 figure by hand"
                    raise december_tax.PayslipNotEditableError(msg)
                await _lock_payroll_month(conn, month, year, exclusive=True)
                # Read under the lock: a recalculation replaces the slip, an approval closes it.
                status = await conn.fetchval(
                    """SELECT pp.status FROM hr_payslips ps
                       JOIN hr_payroll_periods pp ON pp.id = ps.payroll_period_id
                       WHERE ps.id = $1""",
                    payslip_id,
                )
                if status is None:
                    return None
                if status != "calculated":
                    msg = f"This payroll period is {status}: its payslips cannot change"
                    raise december_tax.PayslipNotEditableError(msg)
                await december_tax.write_final_pph21(conn, payslip_id, amount)
        return await self.get_payslip_detail(payslip_id)

    async def approve_payroll(
        self, period_id: int, approved_by: str, *, require_final_pph21: bool = False
    ) -> dict[str, Any]:
        """Approve a payroll period (locks it).

        `require_final_pph21` (the route sets it) refuses a December whose PPh21 is an estimate.

        Reserve payable bonuses and date each deferral on approval. If a rate, hold or
        roster changed since calculation, the operator recalculates the open period.
        """
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                # Lock order: carry allocation, due obligations in practice-id order, month,
                # then period. Archiving a permit can reopen a previously fulfilled obligation,
                # so protect both directions through the drift check and payout allocation.
                as_of = business_today()
                await _lock_bonus_allocations(conn, exclusive=True)
                await conn.execute(
                    """SELECT f.practice_id FROM practice_visa_followups f
                       JOIN hr_delivery_bonus_events e ON e.practice_id=f.practice_id
                       WHERE f.due_on <= $1 OR EXISTS (
                           SELECT 1 FROM hr_visa_bonus_hold_periods h WHERE h.practice_id=f.practice_id
                       )
                       ORDER BY f.practice_id FOR SHARE OF f, e""",
                    as_of,
                )
                seen = await conn.fetchrow(
                    "SELECT payroll_month, payroll_year FROM hr_payroll_periods WHERE id = $1",
                    period_id,
                )
                if not seen:
                    msg = f"Period {period_id} not found or not in 'calculated' status"
                    raise ValueError(msg)
                await _lock_payroll_month(
                    conn, seen["payroll_month"], seen["payroll_year"], exclusive=True
                )
                period = await conn.fetchrow(
                    "SELECT * FROM hr_payroll_periods WHERE id = $1 FOR UPDATE", period_id
                )
                if (
                    not period
                    or period["status"] != "calculated"
                    or (period["payroll_month"], period["payroll_year"])
                    != (seen["payroll_month"], seen["payroll_year"])
                ):
                    msg = f"Period {period_id} not found or not in 'calculated' status"
                    raise ValueError(msg)
                if require_final_pph21 and december_tax.needs_final_pph21(
                    period["payroll_month"], period["payroll_year"]
                ):
                    await december_tax.refuse_estimated_pph21(conn, period_id)
                target_month = date(period["payroll_year"], period["payroll_month"], 1)
                drift = await conn.fetchval(
                    f"""
                    SELECT e.id FROM hr_employees e
                    JOIN team_members tm ON tm.id = e.team_member_id
                    LEFT JOIN hr_payslips ps
                           ON ps.employee_id = e.id AND ps.payroll_period_id = $1
                    WHERE {payroll_set_sql()}
                      AND COALESCE(ps.bonus_total_idr, 0) <> COALESCE((
                            SELECT SUM(b.amount_idr) FROM hr_payroll_bonus_inputs($2,$1,$3) b
                            WHERE b.employee_id=e.id AND b.status='approved' AND NOT b.held
                          ), 0)
                    LIMIT 1
                    """,
                    period_id,
                    target_month,
                    as_of,
                )
                if drift is not None:
                    msg = (
                        "Bonuses changed since this payroll was calculated; "
                        "recalculate before approving"
                    )
                    raise PayrollBonusesChangedError(msg)
                roster = await conn.fetch(
                    f"""
                    SELECT e.id, {payroll_set_sql()} AS in_set
                    FROM hr_employees e JOIN team_members tm ON tm.id = e.team_member_id
                    FOR SHARE OF e, tm
                    """
                )
                owners = await conn.fetch(
                    "SELECT employee_id FROM hr_payslips WHERE payroll_period_id = $1", period_id
                )
                if {r["id"] for r in roster if r["in_set"]} != {r["employee_id"] for r in owners}:
                    msg = "The team changed since this payroll was calculated: calculate again"
                    raise PayrollRosterChangedError(msg)
                await conn.execute(
                    """INSERT INTO hr_visa_bonus_hold_periods(practice_id,payroll_period_id)
                       SELECT h.practice_id,$1 FROM hr_visa_holds_for_period($2,$1,$3) h
                       JOIN hr_payslips ps ON ps.payroll_period_id=$1 AND ps.employee_id=h.employee_id
                       ON CONFLICT (practice_id) DO NOTHING""",
                    period_id,
                    target_month,
                    as_of,
                )
                await conn.execute(
                    """INSERT INTO hr_bonus_deferral_causes(bonus_id,practice_id)
                       SELECT i.bonus_id,h.practice_id
                       FROM hr_payroll_bonus_inputs($2,$1,$3) i
                       JOIN hr_visa_holds_for_period($2,$1,$3) h USING(employee_id)
                       JOIN hr_payslips ps ON ps.payroll_period_id=$1 AND ps.employee_id=i.employee_id
                       WHERE NOT EXISTS (
                           SELECT 1 FROM hr_bonus_deferral_causes c
                           JOIN hr_visa_bonus_obligations o USING(practice_id)
                           WHERE c.bonus_id=i.bonus_id AND o.bound_period_id <> $1
                       ) ON CONFLICT DO NOTHING""",
                    period_id,
                    target_month,
                    as_of,
                )
                # Reserve exactly the approved rows behind the slip. A held pending/approved
                # row has no payout period and retains its original award date for HR reporting.
                await conn.execute(
                    """UPDATE hr_bonus_ledger b
                       SET payroll_period_id=CASE WHEN i.held THEN NULL ELSE $1 END,
                           deferred_from=CASE WHEN i.held THEN COALESCE(b.deferred_from,$2)
                                              ELSE b.deferred_from END
                       FROM hr_payroll_bonus_inputs($2,$1,$3) i
                       JOIN hr_payslips ps ON ps.payroll_period_id=$1 AND ps.employee_id=i.employee_id
                       WHERE b.id=i.bonus_id AND (i.held OR i.status='approved')""",
                    period_id,
                    target_month,
                    as_of,
                )
                row = await conn.fetchrow(
                    """
                    UPDATE hr_payroll_periods
                    SET status = 'approved', approved_by = $2
                    WHERE id = $1 AND status = 'calculated'
                    RETURNING *
                    """,
                    period_id,
                    approved_by,
                )
            logger.info("Payroll period %s approved", period_id)
            return dict(row)

    async def mark_payroll_paid(self, period_id: int) -> dict[str, Any]:
        """Mark payroll as paid."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=True)
                seen = await conn.fetchrow(
                    "SELECT payroll_month, payroll_year FROM hr_payroll_periods WHERE id = $1",
                    period_id,
                )
                if seen:
                    await _lock_payroll_month(
                        conn, seen["payroll_month"], seen["payroll_year"], exclusive=True
                    )
                row = await conn.fetchrow(
                    """
                    UPDATE hr_payroll_periods
                    SET status = 'paid'
                    WHERE id = $1 AND status = 'approved'
                    RETURNING *
                """,
                    period_id,
                )
                if not row:
                    msg = f"Period {period_id} not found or not approved"
                    raise ValueError(msg)

                # Mark all bonuses in this period as paid
                await conn.execute(
                    """
                    UPDATE hr_bonus_ledger
                    SET status = 'paid'
                    WHERE payroll_period_id = $1 AND status = 'approved'
                """,
                    period_id,
                )

                logger.info("Payroll period %s marked as paid", period_id)
                return dict(row)

    # ─── BONUS RUNS (a closed bonus month is approved and paid by its own run) ───

    async def approve_bonus_run(
        self, month: date, approved_by: str, *, expected_approved_idr: int, expected_pending: int
    ) -> dict[str, Any]:
        """Close bonus month `month`: reserve its approved, unheld, on-payroll rows to the run, bind its
        holds, defer the held and off-payroll ones. Unheld pending rows stay unpayable (strict close)."""
        as_of = business_today()
        if month < BONUS_RUN_FIRST_MONTH or month.day != 1 or as_of < bonus_run_opens_on(month):
            msg = "That bonus month is not closed yet"
            if month >= BONUS_RUN_FIRST_MONTH and month.day == 1:
                msg = f"Proofs count until {bonus_run_opens_on(month) - timedelta(days=1):%d %b %Y}: approval opens on {bonus_run_opens_on(month):%d %b %Y}"
            raise BonusRunRefusedError("not_due", msg)
        async with self.db_pool.acquire() as conn:
            try:
                async with conn.transaction():
                    return await self._approve_bonus_run_tx(
                        conn, month, as_of, approved_by, expected_approved_idr, expected_pending
                    )
            except asyncpg.UniqueViolationError:
                msg = "That bonus month is already closed"
                raise BonusRunRefusedError("closed", msg) from None

    async def _approve_bonus_run_tx(
        self,
        conn: Any,
        month: date,
        as_of: date,
        approved_by: str,
        expected_approved_idr: int,
        expected_pending: int,
    ) -> dict[str, Any]:
        await _lock_bonus_allocations(conn, exclusive=True)
        await conn.execute(
            """SELECT f.practice_id FROM practice_visa_followups f
               JOIN hr_delivery_bonus_events e ON e.practice_id=f.practice_id
               WHERE f.due_on <= $1 OR EXISTS (
                   SELECT 1 FROM hr_visa_bonus_hold_periods h WHERE h.practice_id=f.practice_id
               )
               ORDER BY f.practice_id FOR SHARE OF f, e""",
            as_of,
        )
        # EVERY employee row, not only the payroll set (as the salary roster check does): a concurrent card
        # or login edit that puts someone on payroll after the figures compare would otherwise be reserved
        # unconfirmed. The edit's row lock then waits for this commit.
        await conn.execute(
            "SELECT e.id FROM hr_employees e JOIN team_members tm ON tm.id = e.team_member_id "
            "ORDER BY e.id FOR SHARE OF e, tm"
        )
        await _lock_bonus_month(conn, month.month, month.year, exclusive=True)
        if await conn.fetchval("SELECT 1 FROM hr_bonus_runs WHERE bonus_month = $1", month):
            msg = "That bonus month is already closed"
            raise BonusRunRefusedError("closed", msg)
        missing = await conn.fetchval(
            """SELECT d::date FROM generate_series($1::timestamp, $2::timestamp - interval '1 month',
                      interval '1 month') d
               WHERE NOT EXISTS (SELECT 1 FROM hr_bonus_runs r WHERE r.bonus_month = d::date)
               ORDER BY d LIMIT 1""",
            BONUS_RUN_FIRST_MONTH,
            month,
        )
        if missing is not None:
            msg = f"Close {missing:%B %Y} first"
            raise BonusRunRefusedError("out_of_order", msg)
        # Under the exclusive month lock, so no submitter (shared) can add one behind this count.
        undecided = await conn.fetchval(
            """SELECT count(*) FROM hr_editorial_entries WHERE decision IS NULL
               AND published_on >= $1::date AND published_on < $1::date + interval '1 month'""",
            month,
        )
        if undecided > 0:
            msg = f"{undecided} editorial entries for {month:%B %Y} still need a decision"
            raise BonusRunRefusedError("editorial_pending", msg)
        figures = await _run_figures(conn, month, as_of)
        if (figures["approved_idr"], figures["pending_count"]) != (
            expected_approved_idr,
            expected_pending,
        ):
            msg = "The month changed since this screen was loaded: review it again"
            raise BonusRunRefusedError("changed", msg)
        run = await conn.fetchrow(
            "INSERT INTO hr_bonus_runs (bonus_month, status, approved_by) "
            "VALUES ($1, 'approved', $2) RETURNING *",
            month,
            approved_by,
        )
        # Every hold binds (not only in-set employees'), so each cause below has its FK parent.
        await conn.execute(
            """INSERT INTO hr_visa_bonus_hold_periods (practice_id, bonus_run_id)
               SELECT DISTINCT practice_id, $1::date FROM hr_bonus_run_holds($1::date, $2::date)
               ON CONFLICT (practice_id) DO NOTHING""",
            month,
            as_of,
        )
        await conn.execute(
            """INSERT INTO hr_bonus_deferral_causes (bonus_id, practice_id)
               SELECT i.bonus_id, h.practice_id
               FROM hr_bonus_run_inputs($1::date, $2::date) i
               JOIN hr_bonus_run_holds($1::date, $2::date) h USING (employee_id)
               WHERE NOT EXISTS (
                   SELECT 1 FROM hr_bonus_deferral_causes c
                   JOIN hr_visa_bonus_obligations o USING (practice_id)
                   WHERE c.bonus_id = i.bonus_id AND o.bound_run_month IS DISTINCT FROM $1::date
               ) ON CONFLICT DO NOTHING""",
            month,
            as_of,
        )
        # Reserve the payable rows; defer the held and the off-payroll ones. No SET of practice_id or
        # employee_id, so the ledger's validation triggers do not fire.
        await conn.execute(
            f"""UPDATE hr_bonus_ledger b
                SET bonus_run_id = CASE WHEN i.held OR s.in_set IS NOT TRUE THEN NULL ELSE $1::date END,
                    deferred_from = CASE WHEN i.held OR s.in_set IS NOT TRUE
                                         THEN COALESCE(b.deferred_from, $1::date) ELSE b.deferred_from END
                FROM hr_bonus_run_inputs($1::date, $2::date) i
                JOIN {_run_set_sql()} s ON s.id = i.employee_id
                WHERE b.id = i.bonus_id AND (i.held OR i.status = 'approved')""",
            month,
            as_of,
        )
        totals = await bonus_run_ledger_totals(conn, month)
        logger.info("Bonus run %s approved: %s rows reserved", month, totals["reserved_count"])
        return {
            "run": dict(run),
            **totals,
            "unpayable_pending_count": figures["pending_count"],
            "unpayable_pending_idr": figures["pending_idr"],
        }

    async def mark_bonus_run_paid(self, month: date, paid_by: str) -> dict[str, Any]:
        """Mark an approved run paid, and exactly the rows reserved to it. No date or order gate."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_bonus_allocations(conn, exclusive=True)
                await _lock_bonus_month(conn, month.month, month.year, exclusive=True)
                status = await conn.fetchval(
                    "SELECT status FROM hr_bonus_runs WHERE bonus_month = $1 FOR UPDATE", month
                )
                if status is None:
                    msg = f"No bonus run for {month:%Y-%m}"
                    raise LookupError(msg)
                if status != "approved":
                    msg = "That bonus run is not waiting for payment"
                    raise BonusRunRefusedError("not_approved", msg)
                run = await conn.fetchrow(
                    "UPDATE hr_bonus_runs SET status = 'paid', paid_by = $2 "
                    "WHERE bonus_month = $1 RETURNING *",
                    month,
                    paid_by,
                )
                paid = await conn.fetchrow(
                    """WITH p AS (UPDATE hr_bonus_ledger SET status = 'paid'
                                  WHERE bonus_run_id = $1 AND status = 'approved' RETURNING amount_idr)
                       SELECT count(*) AS paid_count, COALESCE(sum(amount_idr), 0)::bigint AS paid_idr FROM p""",
                    month,
                )
                logger.info("Bonus run %s marked paid", month)
                return {"run": dict(run), **dict(paid)}

    # ─── LEAVE ───────────────────────────────────────────────────────

    @staticmethod
    async def _lock_requesters_balances(conn: Any, request_id: int) -> None:
        """Take _lock_leave_balances for the employee a leave request belongs to, if it exists."""
        employee_id = await conn.fetchval(
            "SELECT employee_id FROM hr_leave_requests WHERE id = $1", request_id
        )
        if employee_id is not None:
            await _lock_leave_balances(conn, employee_id)

    async def request_leave(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a leave request."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await _lock_leave_balances(conn, data["employee_id"])
                # Validate leave_type_id exists and is active (server-side guard
                # against clients bypassing the dropdown filter).
                leave_type = await conn.fetchrow(
                    """
                    SELECT id, code FROM hr_leave_types
                    WHERE id = $1 AND is_active = TRUE
                """,
                    data["leave_type_id"],
                )
                if not leave_type:
                    msg = f"Leave type {data['leave_type_id']} not found or inactive"
                    raise ValueError(msg)

                await _open_year_balances(conn, data["start_date"].year, data["employee_id"])

                # Check balance
                balance = await conn.fetchrow(
                    """
                    SELECT * FROM hr_leave_balances
                    WHERE employee_id = $1
                      AND leave_type_id = $2
                      AND balance_year = $3
                """,
                    data["employee_id"],
                    data["leave_type_id"],
                    data["start_date"].year,
                )

                if balance:
                    # Annual leave may go below zero: leave taken ahead of the allowance is
                    # a debt the next year opens with, and approval is the control. Every
                    # other tracked type keeps its allowance as a limit.
                    available = (
                        balance["allocated_days"]
                        + balance["carried_over"]
                        - balance["used_days"]
                        - balance["pending_days"]
                    )
                    if leave_type["code"] != ANNUAL_LEAVE_CODE and data["total_days"] > available:
                        msg = f"Insufficient leave balance: {available} days available, {data['total_days']} requested"
                        raise ValueError(msg)

                    # Reserve pending days
                    await conn.execute(
                        """
                        UPDATE hr_leave_balances
                        SET pending_days = pending_days + $1
                        WHERE id = $2
                    """,
                        data["total_days"],
                        balance["id"],
                    )

                row = await conn.fetchrow(
                    """
                    INSERT INTO hr_leave_requests (
                        employee_id, leave_type_id, start_date, end_date,
                        total_days, reason
                    ) VALUES ($1, $2, $3, $4, $5, $6)
                    RETURNING *
                """,
                    data["employee_id"],
                    data["leave_type_id"],
                    data["start_date"],
                    data["end_date"],
                    data["total_days"],
                    data.get("reason"),
                )
                logger.info(
                    f"Leave request created: employee={data['employee_id']}, days={data['total_days']}"
                )
                return dict(row)

    async def approve_leave(self, request_id: int, reviewed_by: str) -> dict[str, Any]:
        """Approve a leave request."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await self._lock_requesters_balances(conn, request_id)
                req = await conn.fetchrow(
                    """
                    UPDATE hr_leave_requests
                    SET status = 'approved', reviewed_by = $2, reviewed_at = NOW()
                    WHERE id = $1 AND status = 'pending'
                    RETURNING *
                """,
                    request_id,
                    reviewed_by,
                )
                if not req:
                    msg = f"Leave request {request_id} not found or not pending"
                    raise ValueError(msg)

                # Move from pending to used
                await conn.execute(
                    """
                    UPDATE hr_leave_balances
                    SET pending_days = pending_days - $1,
                        used_days = used_days + $1
                    WHERE employee_id = $2
                      AND leave_type_id = $3
                      AND balance_year = $4
                """,
                    req["total_days"],
                    req["employee_id"],
                    req["leave_type_id"],
                    req["start_date"].year,
                )
                # Days used in a year change what it leaves to the years already opened after it.
                await _carry_forward(conn, req["employee_id"], req["start_date"].year)

                logger.info("Leave request %s approved", request_id)
                return dict(req)

    async def reject_leave(
        self,
        request_id: int,
        reviewed_by: str,
        reason: str,
    ) -> dict[str, Any]:
        """Reject a leave request."""
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await self._lock_requesters_balances(conn, request_id)
                req = await conn.fetchrow(
                    """
                    UPDATE hr_leave_requests
                    SET status = 'rejected', reviewed_by = $2,
                        reviewed_at = NOW(), rejection_reason = $3
                    WHERE id = $1 AND status = 'pending'
                    RETURNING *
                """,
                    request_id,
                    reviewed_by,
                    reason,
                )
                if not req:
                    msg = f"Leave request {request_id} not found or not pending"
                    raise ValueError(msg)

                # Release pending days
                await conn.execute(
                    """
                    UPDATE hr_leave_balances
                    SET pending_days = GREATEST(0, pending_days - $1)
                    WHERE employee_id = $2
                      AND leave_type_id = $3
                      AND balance_year = $4
                """,
                    req["total_days"],
                    req["employee_id"],
                    req["leave_type_id"],
                    req["start_date"].year,
                )

                logger.info("Leave request %s rejected", request_id)
                return dict(req)

    async def get_leave_request(
        self,
        request_id: int,
    ) -> dict[str, Any] | None:
        """Fetch a single leave request with requester email + leave type.

        Returns None if the request does not exist. Used by the router to
        perform delegated RBAC checks before approve/reject.
        """
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT lr.*,
                       tm.email AS requester_email,
                       tm.full_name AS requester_name,
                       lt.name AS leave_type_name
                FROM hr_leave_requests lr
                JOIN hr_employees e ON e.id = lr.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                JOIN hr_leave_types lt ON lt.id = lr.leave_type_id
                WHERE lr.id = $1
            """,
                request_id,
            )
        return dict(row) if row else None

    async def get_leave_type_name(self, type_id: int) -> str:
        """Return the human-readable name of a leave type.

        Falls back to "Leave type #N" if the id is not found (defensive:
        should not happen given FK constraints, but keeps the notifier
        independent of strict row presence).
        """
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT name FROM hr_leave_types WHERE id = $1",
                type_id,
            )
        return row["name"] if row else f"Leave type #{type_id}"

    async def get_leave_balance(
        self,
        employee_id: int,
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        """Get leave balances for an employee."""
        if year is None:
            year = date.today().year
        async with self.db_pool.acquire() as conn, conn.transaction():
            await _lock_leave_balances(conn, employee_id)
            await _open_year_balances(conn, year, employee_id)
            rows = await conn.fetch(
                """
                SELECT lb.*, lt.code, lt.name as leave_type_name, lt.is_paid
                FROM hr_leave_balances lb
                JOIN hr_leave_types lt ON lt.id = lb.leave_type_id
                WHERE lb.employee_id = $1 AND lb.balance_year = $2
                ORDER BY lt.code
            """,
                employee_id,
                year,
            )
            return [dict(r) for r in rows]

    async def get_team_leave_summary(
        self,
        year: int | None = None,
    ) -> list[dict[str, Any]]:
        """Get leave balance summary for all active employees.

        The year is opened only for the employees locked at the start of the call. One that
        gains a prior-year row mid-call may be missing from this summary; its own next access
        opens the year under its own lock.
        """
        if year is None:
            year = date.today().year
        async with self.db_pool.acquire() as conn, conn.transaction():
            locked = await _lock_leave_balances_a_year_opens_from(conn, year)
            await _open_year_balances(conn, year, employee_ids=locked)
            rows = await conn.fetch(
                """
                SELECT tm.full_name as employee_name, tm.email,
                       he.id as employee_id,
                       lt.code as leave_type, lt.name as leave_type_name,
                       lb.allocated_days, lb.used_days, lb.pending_days,
                       lb.carried_over,
                       (lb.allocated_days + COALESCE(lb.carried_over, 0)
                        - lb.used_days - lb.pending_days) AS remaining_days
                FROM hr_leave_balances lb
                JOIN hr_employees he ON he.id = lb.employee_id
                JOIN team_members tm ON tm.id = he.team_member_id
                JOIN hr_leave_types lt ON lt.id = lb.leave_type_id
                WHERE he.is_active = TRUE AND lb.balance_year = $1
                ORDER BY tm.full_name, lt.code
            """,
                year,
            )
            return [dict(r) for r in rows]

    async def list_leave_requests(
        self,
        employee_id: int | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """List leave requests with filters."""
        async with self.db_pool.acquire() as conn:
            query = """
                SELECT lr.*, tm.full_name as employee_name, tm.email as employee_email,
                       lt.name as leave_type_name
                FROM hr_leave_requests lr
                JOIN hr_employees e ON e.id = lr.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                JOIN hr_leave_types lt ON lt.id = lr.leave_type_id
                WHERE 1=1
            """
            params: list[Any] = []
            idx = 1

            if employee_id is not None:
                query += f" AND lr.employee_id = ${idx}"
                params.append(employee_id)
                idx += 1
            if status is not None:
                query += f" AND lr.status = ${idx}"
                params.append(status)
                idx += 1

            query += " ORDER BY lr.requested_at DESC"
            rows = await conn.fetch(query, *params)
            return [dict(r) for r in rows]

    async def list_leave_requests_scoped(
        self,
        own_employee_id: int | None,
        requester_emails: list[str],
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """Leave requests of one employee plus those of the given requester emails (an approver's view).

        Same leave-only columns as `list_leave_requests`; no payroll or employee-finance column is joined.
        """
        async with self.db_pool.acquire() as conn:
            query = """
                SELECT lr.*, tm.full_name as employee_name, tm.email as employee_email,
                       lt.name as leave_type_name
                FROM hr_leave_requests lr
                JOIN hr_employees e ON e.id = lr.employee_id
                JOIN team_members tm ON tm.id = e.team_member_id
                JOIN hr_leave_types lt ON lt.id = lr.leave_type_id
                WHERE (lr.employee_id = $1 OR lower(tm.email) = ANY($2::text[]))
            """
            params: list[Any] = [own_employee_id, [e.lower() for e in requester_emails]]
            if status is not None:
                query += " AND lr.status = $3"
                params.append(status)
            query += " ORDER BY lr.requested_at DESC"
            rows = await conn.fetch(query, *params)
            return [dict(r) for r in rows]

    # ─── MY OVERVIEW (GET /api/hr/me/overview) ───────────────────────

    # Every row of the current WITA year ($2), plus every row (all statuses, so the month block's
    # totals stay right) of any WITA month of the PREVIOUS year that still holds a pending or approved
    # row: on 1 January last December's bonuses are still owed (paid by the December run in early
    # January) and must not vanish. bonus_totals still counts the current month / year only.
    _MY_BONUSES_SQL = """
        SELECT id, practice_type_code, awarded_at, status, amount_idr
        FROM hr_bonus_ledger
        WHERE employee_id = $1
          AND (
            EXTRACT(YEAR FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $2
            OR (
              EXTRACT(YEAR FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $2 - 1
              AND date_trunc('month', awarded_at AT TIME ZONE 'Asia/Makassar') IN (
                SELECT date_trunc('month', o.awarded_at AT TIME ZONE 'Asia/Makassar')
                FROM hr_bonus_ledger o
                WHERE o.employee_id = $1
                  AND o.status IN ('pending', 'approved')
                  AND EXTRACT(YEAR FROM (o.awarded_at AT TIME ZONE 'Asia/Makassar')) = $2 - 1
              )
            )
          )
        ORDER BY awarded_at DESC
    """

    # team_timesheet.user_id is str(team_members.id) = the token's `sub`
    # (team_activity._resolve_actor_identity), so the attendance read is keyed by it.
    _MY_CLOCKINS_SQL = """
        SELECT work_date, clock_in_bali, hours_worked
        FROM daily_work_hours
        WHERE user_id = $1 AND work_date >= $2 AND work_date < $3
    """

    # attendance_late_incidents has NO member id column (092): it is keyed by email only, and
    # team_members.email is unique case-SENSITIVELY, so two members could differ only by case.
    # The member's own email is read by primary key together with how many team_members rows
    # share it case-insensitively; the incident read happens only when that is exactly one.
    _MY_EMAIL_SQL = """
        SELECT tm.email,
               (SELECT COUNT(*) FROM team_members o
                 WHERE LOWER(o.email) = LOWER(tm.email)) AS same_email_members
        FROM team_members tm
        WHERE tm.id = $1
    """

    _MY_LATE_SQL = """
        SELECT late_date
        FROM attendance_late_incidents
        WHERE LOWER(email) = LOWER($1) AND late_date >= $2 AND late_date < $3
    """

    async def get_my_overview_rows(self, employee_id: int, team_member_id: str) -> dict[str, Any]:
        """The raw rows behind the "My HR" page, for ONE employee / team member.

        The caller passes the employee row resolved from the token's `sub`; nothing here
        reads another member. Payslips, leave balances and leave requests reuse the very
        methods the existing own-data routes call, so the visibility rule is one rule.
        """
        today = business_today()
        payslips = (await self.get_payslips(employee_id))[:12]
        balances = await self.get_leave_balance(employee_id, today.year)
        requests = (await self.list_leave_requests(employee_id))[:20]
        async with self.db_pool.acquire() as conn:
            bonuses = [
                dict(r) for r in await conn.fetch(self._MY_BONUSES_SQL, employee_id, today.year)
            ]
        return {
            "payslips": payslips,
            "bonuses": bonuses,
            "balances": balances,
            "requests": requests,
            "attendance": await self._my_attendance(team_member_id, today),
        }

    async def _my_attendance(self, team_member_id: str, today: date) -> list[dict[str, Any]]:
        """Last three Bali calendar months (current first), aggregated from the clock-in view.

        Each source degrades on its own: an unreadable clock-in view gives no months
        (the page shows its empty state), an unreadable incident table gives
        `late_incidents = None`. Neither takes the payslips down with it.
        """
        months: list[tuple[int, int]] = []
        y, m = today.year, today.month
        for _ in range(3):
            months.append((y, m))
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        start = date(months[-1][0], months[-1][1], 1)
        end = date(today.year + (today.month == 12), today.month % 12 + 1, 1)

        try:
            async with self.db_pool.acquire() as conn:
                clock_rows = [
                    dict(r)
                    for r in await conn.fetch(self._MY_CLOCKINS_SQL, team_member_id, start, end)
                ]
        except Exception as exc:
            logger.warning("my overview: clock-in view unreadable (%s)", type(exc).__name__)
            return []
        late_rows: list[dict[str, Any]] | None
        try:
            async with self.db_pool.acquire() as conn:
                owner = await conn.fetchrow(self._MY_EMAIL_SQL, team_member_id)
                email = unambiguous_email(dict(owner) if owner else None)
                # Ambiguous or unknown email: never attribute someone else's incidents.
                late_rows = (
                    None
                    if email is None
                    else [dict(r) for r in await conn.fetch(self._MY_LATE_SQL, email, start, end)]
                )
        except Exception as exc:
            logger.warning("my overview: late-incident table unreadable (%s)", type(exc).__name__)
            late_rows = None
        return aggregate_attendance(months, clock_rows, late_rows)

    # ─── DASHBOARD ───────────────────────────────────────────────────

    async def get_admin_dashboard(self) -> dict[str, Any]:
        """Admin dashboard summary."""
        today = business_today()
        async with self.db_pool.acquire() as conn:
            emp_count = await conn.fetchval(
                "SELECT COUNT(*) FROM hr_employees WHERE is_active = TRUE"
            )
            pending_bonuses = await conn.fetchrow("""
                SELECT COUNT(*) as count, COALESCE(SUM(amount_idr), 0) as total
                FROM hr_bonus_ledger WHERE status = 'pending'
            """)
            pending_leave = await conn.fetchval(
                "SELECT COUNT(*) FROM hr_leave_requests WHERE status = 'pending'"
            )
            current_period = await conn.fetchrow(
                """
                SELECT * FROM hr_payroll_periods
                WHERE payroll_month = $1 AND payroll_year = $2
            """,
                today.month,
                today.year,
            )

            return {
                "employee_count": emp_count,
                "pending_bonuses": dict(pending_bonuses),
                "pending_leave_requests": pending_leave,
                "current_period": dict(current_period) if current_period else None,
                "month": today.month,
                "year": today.year,
            }

    async def get_my_dashboard(self, employee_id: int) -> dict[str, Any]:
        """Personal dashboard for a team member.

        A person whose card says `on_payroll = false` gets `on_payroll: false` and no payroll
        data at all (no payslip, no bonus totals); their leave balances stay. `latest_payslip` is
        the newest payslip of a period that is approved or paid, or None while there is none.
        """
        today = business_today()
        async with self.db_pool.acquire() as conn:
            on_payroll = await conn.fetchval(
                f"SELECT {ON_PAYROLL_SQL} FROM hr_employees e WHERE e.id = $1", employee_id
            )
            # Current month bonuses
            bonuses = await conn.fetchrow(
                """
                SELECT COUNT(*) as count, COALESCE(SUM(amount_idr), 0) as total
                FROM hr_bonus_ledger
                WHERE employee_id = $1
                  AND status NOT IN ('rejected', 'reversed', 'cancelled')
                  AND EXTRACT(MONTH FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $2
                  AND EXTRACT(YEAR FROM (awarded_at AT TIME ZONE 'Asia/Makassar')) = $3
            """,
                employee_id,
                today.month,
                today.year,
            )

            # Latest FINAL payslip: a period still in draft or calculated can be recalculated,
            # so its payslip is not the member's take-home yet.
            latest_payslip = await conn.fetchrow(
                """
                SELECT ps.*, pp.payroll_month, pp.payroll_year
                FROM hr_payslips ps
                JOIN hr_payroll_periods pp ON pp.id = ps.payroll_period_id
                WHERE ps.employee_id = $1
                  AND pp.status = ANY($2::text[])
                ORDER BY pp.payroll_year DESC, pp.payroll_month DESC
                LIMIT 1
            """,
                employee_id,
                list(PAYSLIP_VISIBLE_STATUSES),
            )

            # Leave balance
            # NOTE: shape must match get_leave_balance() above —
            # both endpoints feed the same LeaveBalance type on the frontend.
            leave_balance = await conn.fetch(
                """
                SELECT lb.*, lt.code, lt.name AS leave_type_name, lt.is_paid
                FROM hr_leave_balances lb
                JOIN hr_leave_types lt ON lt.id = lb.leave_type_id
                WHERE lb.employee_id = $1 AND lb.balance_year = $2
                ORDER BY lt.code
            """,
                employee_id,
                today.year,
            )

            if on_payroll is False:
                return {
                    "on_payroll": False,
                    "leave_balances": [dict(r) for r in leave_balance],
                }
            return {
                "on_payroll": True,
                "month_bonuses": dict(bonuses),
                "latest_payslip": dict(latest_payslip) if latest_payslip else None,
                "leave_balances": [dict(r) for r in leave_balance],
            }
