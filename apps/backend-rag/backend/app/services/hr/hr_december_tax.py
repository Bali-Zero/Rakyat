"""The December salary: what its slips deduct, and the PPh21 figure the tax team supplies.

PMK 168/2023 art. 15: from January to November a permanent employee is withheld at the monthly TER
rate; the last tax period (December) is the tax of the whole year at the Pasal 17 rates minus what
January to November already withheld. Kita does not hold those earlier withholdings, so it cannot
compute the figure: it is entered per slip, and until then the slip carries an estimate that is
labelled as one and that the payroll route refuses to approve.
"""

from __future__ import annotations

from typing import Any

PPH21_FINAL_LABEL = "PPh21 Desember (setahun, Pasal 17)"
PPH21_ESTIMATE_LABEL = "PPh21 (perkiraan, menunggu Tax Team)"

#: Salary months whose slips do not deduct the employee's BPJS share (owner decision 2026-12-29).
#: The employer's items are still listed. From January 2027 the salary is the contract gross.
BPJS_NOT_DEDUCTED_MONTHS = frozenset({(2026, 12)})


class Pph21FinalMissingError(ValueError):
    """A December payroll still has slips whose PPh21 is only an estimate."""


class PayslipNotEditableError(Exception):
    """The slip is not a December slip of a period that is still 'calculated'."""


def deducts_employee_bpjs(month: int, year: int) -> bool:
    return (year, month) not in BPJS_NOT_DEDUCTED_MONTHS


def needs_final_pph21(month: int, year: int) -> bool:
    """Every December from 2026 on; the months before this rule keep the slips they have."""
    return month == 12 and year >= 2026


async def entered_pph21(conn: Any, employee_id: int, period_id: int, salary: int) -> int | None:
    """The figure already entered on this slip, negative for a refund; None when there is none.

    It survives a recalculation only while the base salary is the one it was worked out on.
    """
    row = await conn.fetchrow(
        """SELECT d.amount_idr, ps.allowance_total_idr
           FROM hr_payslips ps JOIN hr_deductions d ON d.payslip_id = ps.id
           WHERE ps.employee_id = $1 AND ps.payroll_period_id = $2 AND ps.base_salary_idr = $3
             AND d.deduction_type = 'pph21' AND d.label = $4""",
        employee_id,
        period_id,
        salary,
        PPH21_FINAL_LABEL,
    )
    return None if row is None else row["amount_idr"] - row["allowance_total_idr"]


async def write_final_pph21(conn: Any, payslip_id: int, amount: int) -> None:
    """Replace the slip's PPh21 line and its totals. A refund is paid out as an allowance."""
    await conn.execute(
        "DELETE FROM hr_deductions WHERE payslip_id = $1 AND deduction_type = 'pph21'", payslip_id
    )
    # A zero line is kept on purpose: it is what says that zero was entered, not missing.
    await conn.execute(
        """INSERT INTO hr_deductions (payslip_id, deduction_type, label, amount_idr, is_employer)
           VALUES ($1, 'pph21', $2, $3, FALSE)""",
        payslip_id,
        PPH21_FINAL_LABEL,
        max(amount, 0),
    )
    await conn.execute(
        """UPDATE hr_payslips ps
           SET allowance_total_idr = $2, deduction_total_idr = d.total,
               net_salary_idr = ps.base_salary_idr + ps.bonus_total_idr + ps.thr_idr + $2 - d.total
           FROM (SELECT COALESCE(SUM(amount_idr), 0)::bigint AS total FROM hr_deductions
                 WHERE payslip_id = $1 AND NOT is_employer) d
           WHERE ps.id = $1""",
        payslip_id,
        max(-amount, 0),
    )


async def refuse_estimated_pph21(conn: Any, period_id: int) -> None:
    missing = await conn.fetchval(
        """SELECT COUNT(*) FROM hr_payslips ps
           WHERE ps.payroll_period_id = $1 AND NOT EXISTS (
               SELECT 1 FROM hr_deductions d WHERE d.payslip_id = ps.id
                 AND d.deduction_type = 'pph21' AND d.label = $2)""",
        period_id,
        PPH21_FINAL_LABEL,
    )
    if missing:
        msg = f"{missing} December payslip(s) still need the PPh21 figure from the tax team"
        raise Pph21FinalMissingError(msg)
