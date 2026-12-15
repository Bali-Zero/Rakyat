"""The year-9999 guard of the duty desk (be-crm-h64) on a real Postgres.

One claim counted at a last period of year 9999 makes the window walk into a 5-digit year
key and raise; the due desk skips that one company-duty group, warns in a closed form, and
still renders every other group. The claim write door refuses the key with the same refusal
a malformed key already gets. Scratch schemas only, inside the rolled-back transaction.
Invented names only; nothing public is touched.
"""

from __future__ import annotations

import logging

import pytest

from backend.services.crm.practice_periods import claim_period
from backend.tests.db.test_duty_reads_pg import ANNUAL, LKPM, MONTHLY, claim, co, desk, prac, world
from backend.tests.db.test_practice_periods_pg import (
    build,
    refusal,
)
from backend.tests.db.test_practice_periods_pg import (
    co as linked_co,
)
from backend.tests.db.test_practice_periods_pg import (
    p as linked_practice,
)

SCHEMA = "zz_duty_year_9999"
ME = "me@example.test"

CASES = [
    ("9999-12", MONTHLY, "monthly_tax"),
    ("9999-Q4", LKPM, "investment_report"),
    ("FY9999", ANNUAL, "annual_company_tax"),
]


async def _world(conn) -> None:
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await build(conn)
    await conn.execute(
        "INSERT INTO service_group_members (group_key, practice_type_id) "
        "SELECT 'investment_report', id FROM practice_types WHERE code = 'tax_annual_company'"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("key", "code", "duty"), CASES)
async def test_a_counted_claim_in_year_9999_skips_its_group_and_not_the_desk(
    db_tx, caplog, key: str, code: str, duty: str
) -> None:
    await world(db_tx)
    poisoned = await co(db_tx, "Test Company Poisoned")
    fine = await co(db_tx, "Test Company Fine")
    await claim(db_tx, await prac(db_tx, code, subject=poisoned), poisoned, key, duty)
    await claim(db_tx, await prac(db_tx, subject=fine), fine, "2026-11")
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        read = await desk(db_tx)
    assert [(p["company_id"], p["period_key"]) for p in read["proposals"]] == [(fine, "2026-12")]
    warnings = [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert str(poisoned) in message
    assert "Test Company Poisoned" not in message and "Test Company Fine" not in message


@pytest.mark.asyncio
async def test_the_claim_door_refuses_a_period_of_year_9999_and_later(db_tx) -> None:
    await _world(db_tx)
    company = await linked_co(db_tx)
    annual = await linked_practice(db_tx, "tax_annual_company", subject=company)
    for key, _code, duty in CASES:
        refused = await refusal(db_tx, claim_period, annual, duty, key, ME)
        assert refused.code == "period_unit_mismatch"
        assert key in refused.message
    # the last writable year and the ordinary keys still open
    read = await claim_period(db_tx, annual, "annual_company_tax", "FY9998", ME)
    assert [c["period_key"] for c in read["claims"] if c["live"]] == ["FY9998"]
    read = await claim_period(db_tx, annual, "annual_company_tax", "FY2026", ME)
    assert [c["period_key"] for c in read["claims"] if c["live"]] == ["FY9998", "FY2026"]
