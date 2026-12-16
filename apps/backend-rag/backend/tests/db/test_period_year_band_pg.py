"""The 1900-9997 period-year band (be-crm-h64b/h64c) on a real Postgres.

The claim door refuses a key outside the band with the same refusal a malformed key gets, and
one legacy claim of FY9998 stored before the band loses only its own duty in the company read:
the closed-form warning names the company id and every other duty still renders. Scratch
schemas only, inside the rolled-back transaction. Invented names only; nothing public is touched.
"""

from __future__ import annotations

import logging

import pytest

from backend.services.crm.practice_periods import PeriodRefused, claim_period
from backend.tests.db.test_duty_reads_pg import (
    ANNUAL,
    LKPM,
    MONTHLY,
    claim,
    co,
    history,
    prac,
    world,
)

ME = "me@example.test"


@pytest.mark.asyncio
async def test_the_claim_door_refuses_a_key_outside_the_band(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    annual = await prac(db_tx, ANNUAL, subject=company)
    lkpm = await prac(db_tx, LKPM, subject=company)
    monthly = await prac(db_tx, MONTHLY, subject=company)
    for practice, duty, key in (
        (annual, "annual_company_tax", "FY9998"),
        (lkpm, "investment_report", "9998-Q4"),
        (lkpm, "investment_report", "0202-Q1"),
        (monthly, "monthly_tax", "0000-01"),
    ):
        with pytest.raises(PeriodRefused) as info:
            await claim_period(db_tx, practice, duty, key, ME)
        assert info.value.code == "period_unit_mismatch"
        assert key in info.value.message
    # the band edges and the ordinary keys still open
    read = await claim_period(db_tx, annual, "annual_company_tax", "FY9997", ME)
    assert [c["period_key"] for c in read["claims"] if c["live"]] == ["FY9997"]
    read = await claim_period(db_tx, monthly, "monthly_tax", "1900-01", ME)
    assert [c["period_key"] for c in read["claims"] if c["live"]] == ["1900-01"]


@pytest.mark.asyncio
async def test_company_duties_skips_a_legacy_fy9998_duty_and_renders_the_other(
    db_tx, caplog
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    annual = await prac(db_tx, ANNUAL, subject=company)
    monthly = await prac(db_tx, subject=company)
    # stored before the band existed: written straight into the table, as a legacy row is
    await claim(db_tx, annual, company, "FY9998", "annual_company_tax")
    await claim(db_tx, monthly, company, "2026-11")
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        read = await history(db_tx)
    (entry,) = read["companies"]
    assert entry["company_id"] == company
    assert [d["duty_key"] for d in entry["duties"]] == ["monthly_tax"]
    warnings = [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert str(company) in message
    assert "Test Company" not in message and "FY9998" not in message
