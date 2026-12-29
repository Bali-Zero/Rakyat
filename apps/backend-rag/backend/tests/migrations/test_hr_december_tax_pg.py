"""The December 2026 salary (real Postgres): no employee BPJS, and a PPh21 the tax team enters.

Two synthetic employees at 4,500,000 (exactly the TK/0 threshold), so any PPh21 is an entered one.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

from backend.app.services.hr.hr_december_tax import (
    PPH21_ESTIMATE_LABEL,
    PPH21_FINAL_LABEL,
    PayslipNotEditableError,
    Pph21FinalMissingError,
)
from backend.tests.migrations.test_hr_bonus_payroll_locks import Env, env  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

SALARY = 4_500_000


@pytest_asyncio.fixture(autouse=True)
async def _untaxed_salary(env: Env) -> None:  # noqa: F811
    await env.pool.execute("UPDATE hr_employees SET base_salary_idr=$1", SALARY)


async def _calculate(env: Env, month: int = 12, year: int = 2026) -> tuple[int, dict[int, int]]:  # noqa: F811
    period = (await env.svc.calculate_payroll(month, year, env.admin))["period_id"]
    rows = await env.pool.fetch(
        "SELECT employee_id, id FROM hr_payslips WHERE payroll_period_id=$1", period
    )
    return period, {r["employee_id"]: r["id"] for r in rows}


def _staff_share(slip: dict) -> dict[str, int]:
    return {
        d["deduction_type"]: d["amount_idr"] for d in slip["deductions"] if not d["is_employer"]
    }


@pytest.mark.parametrize(
    "month,year,bpjs", [(11, 2026, 180_000), (12, 2026, 0), (1, 2027, 180_000), (12, 2027, 180_000)]
)
async def test_only_december_2026_leaves_the_employee_bpjs_out(env: Env, month, year, bpjs) -> None:  # noqa: F811
    _, slips = await _calculate(env, month, year)
    slip = await env.svc.get_payslip_detail(slips[env.emp_id])
    assert sum(v for k, v in _staff_share(slip).items() if k.startswith("bpjs")) == bpjs
    assert slip["net_salary_idr"] == SALARY - bpjs
    employer = {d["deduction_type"] for d in slip["deductions"] if d["is_employer"]}
    assert {"bpjs_kes_employer", "bpjs_jht_employer", "bpjs_jp_employer"} <= employer


async def test_an_estimate_is_labelled_until_the_figure_is_entered(env: Env) -> None:  # noqa: F811
    await env.pool.execute("UPDATE hr_employees SET base_salary_idr=6000000")
    _, slips = await _calculate(env)
    slip = await env.svc.get_payslip_detail(slips[env.emp_id])
    assert [d["label"] for d in slip["deductions"] if d["deduction_type"] == "pph21"] == [
        PPH21_ESTIMATE_LABEL
    ]
    slip = await env.svc.set_december_pph21(slips[env.emp_id], 225_000)
    lines = [d for d in slip["deductions"] if d["deduction_type"] == "pph21"]
    assert [(d["label"], d["amount_idr"]) for d in lines] == [(PPH21_FINAL_LABEL, 225_000)]
    assert (slip["deduction_total_idr"], slip["net_salary_idr"]) == (225_000, 5_775_000)


async def test_a_refund_is_paid_out_and_a_new_figure_replaces_it(env: Env) -> None:  # noqa: F811
    _, slips = await _calculate(env)
    slip = await env.svc.set_december_pph21(slips[env.emp_id], -37_500)
    assert (slip["allowance_total_idr"], slip["deduction_total_idr"]) == (37_500, 0)
    assert slip["net_salary_idr"] == SALARY + 37_500
    slip = await env.svc.set_december_pph21(slips[env.emp_id], 10_000)
    assert (slip["allowance_total_idr"], slip["deduction_total_idr"]) == (0, 10_000)
    assert slip["net_salary_idr"] == SALARY - 10_000


@pytest.mark.parametrize("amount", [40_000, 0, -37_500])
async def test_the_figure_survives_a_recalculation_at_the_same_salary_only(
    env: Env,  # noqa: F811
    amount: int,
) -> None:
    _, slips = await _calculate(env)
    await env.svc.set_december_pph21(slips[env.emp_id], amount)
    result = await env.svc.calculate_payroll(12, 2026, env.admin)
    _, slips = await _calculate(env)
    slip = await env.svc.get_payslip_detail(slips[env.emp_id])
    assert slip["net_salary_idr"] == SALARY - amount
    assert SALARY - amount in {p["net_salary"] for p in result["payslips"]}
    assert PPH21_FINAL_LABEL in {d["label"] for d in slip["deductions"]}

    await env.pool.execute(
        "UPDATE hr_employees SET base_salary_idr=4400000 WHERE id=$1", env.emp_id
    )
    _, slips = await _calculate(env)
    slip = await env.svc.get_payslip_detail(slips[env.emp_id])
    assert slip["net_salary_idr"] == 4_400_000
    assert PPH21_FINAL_LABEL not in {d["label"] for d in slip["deductions"]}


async def test_the_list_tells_an_entered_figure_from_a_missing_one(env: Env) -> None:  # noqa: F811
    period, slips = await _calculate(env)
    first, second = slips.values()
    await env.svc.set_december_pph21(first, -5_000)
    listed = {p["id"]: p["december_pph21_idr"] for p in await env.svc.get_payslips(None, period)}
    assert listed == {first: -5_000, second: None}
    await env.svc.set_december_pph21(first, 0)
    mine = await env.svc.get_payslips(env.emp_id, period)
    assert [p["december_pph21_idr"] for p in mine] == [0 if slips[env.emp_id] == first else None]


async def test_approval_waits_for_every_figure_and_then_closes_the_slips(env: Env) -> None:  # noqa: F811
    period, slips = await _calculate(env)
    first, second = slips.values()
    await env.svc.set_december_pph21(first, 0)
    with pytest.raises(Pph21FinalMissingError, match="^1 December"):
        await env.svc.approve_payroll(period, env.admin, require_final_pph21=True)
    await env.svc.set_december_pph21(second, 15_000)
    row = await env.svc.approve_payroll(period, env.admin, require_final_pph21=True)
    assert row["status"] == "approved"
    with pytest.raises(PayslipNotEditableError, match="approved"):
        await env.svc.set_december_pph21(first, 1)


async def test_other_months_take_no_figure_and_need_none(env: Env) -> None:  # noqa: F811
    period, slips = await _calculate(env, 11)
    with pytest.raises(PayslipNotEditableError, match="Only a December"):
        await env.svc.set_december_pph21(slips[env.emp_id], 1)
    row = await env.svc.approve_payroll(period, env.admin, require_final_pph21=True)
    assert row["status"] == "approved"
    assert await env.svc.set_december_pph21(999_999, 1) is None
