"""The year-9999 guard of the duty desk (be-crm-h64), without a database (B3-3/B3-4).

``next_key`` of a last period of year 9999 builds a 5-digit year key, which the period
arithmetic refuses with ValueError; one stored claim of that kind used to take the whole due
desk down for every user. The write doors refuse the key instead (the same refusal a malformed
key already gets), and the desk skips one poisoned group while every other group renders.
The day is fixed at 2026-12-09 (WITA). Invented data only.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from backend.app.routers.crm_duties import DutyDecision, DutyOpening
from backend.services.crm import duty_reads
from backend.services.crm.duty_reads import ClaimFact, duty_window
from backend.services.crm.practice_periods import write_unit_of

TODAY = date(2026, 12, 9)
LONG_AGO = datetime(2026, 1, 1, tzinfo=timezone.utc)
DUTY = {
    "key": "monthly_tax",
    "label": "Monthly tax",
    "unit": "month",
    "opens": "period_start",
    "look_back": 3,
    "rule_ids": ["pph21_payment"],
    "open_types": [],
    "claimer_ids": set(),
}


def _claim_row(
    claim_id: int,
    company_id: int,
    practice_id: int,
    period_key: str,
    *,
    company_name: str,
) -> dict:
    return {
        "claim_id": claim_id,
        "company_id": company_id,
        "duty_key": "monthly_tax",
        "period_key": period_key,
        "discharged_on": None,
        "discharge_references": None,
        "recorded_at": LONG_AGO,
        "fiscal_year_end_at_claim": None,
        "practice_id": practice_id,
        "status": "in_progress",
        "client_id": 1,
        "assigned_to": None,
        "practice_type_id": 1,
        "type_code": "tax_monthly_bundled_0_50",
        "claimer": True,
        "company_name": company_name,
        "company_type": "PT PMA",
        "company_status": "active",
        "custom_fields": {},
    }


@pytest.fixture
def rows(monkeypatch) -> list[dict]:
    """The due desk over canned rows: no database, only the fetch helpers are replaced."""
    live: list[dict] = []

    async def fake_duties(conn):
        return {"monthly_tax": dict(DUTY)}

    async def fake_live_claims(conn, company_ids):
        return list(live)

    async def fake_decisions(conn, company_ids):
        return {}

    async def fake_links(conn, company_ids):
        return {}

    async def fake_closures(conn, company_ids):
        return {}

    async def fake_team(conn):
        return {}

    async def fake_unlabelled(conn):
        return []

    monkeypatch.setattr(duty_reads, "_duties", fake_duties)
    monkeypatch.setattr(duty_reads, "_live_claims", fake_live_claims)
    monkeypatch.setattr(duty_reads, "_decisions", fake_decisions)
    monkeypatch.setattr(duty_reads, "_links", fake_links)
    monkeypatch.setattr(duty_reads, "_closures", fake_closures)
    monkeypatch.setattr(duty_reads, "_team", fake_team)
    monkeypatch.setattr(duty_reads, "_unlabelled_practices", fake_unlabelled)
    return live


# -- the read: one poisoned group no longer takes the desk down -----------------------------------------------


@pytest.mark.asyncio
async def test_a_counted_claim_in_year_9999_skips_its_group_and_not_the_desk(rows, caplog) -> None:
    rows.append(_claim_row(11, 1, 101, "9999-12", company_name="Test Company Poisoned"))
    rows.append(_claim_row(21, 2, 201, "2026-11", company_name="Test Company Fine"))
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        read = await duty_reads.due_desk(None, owners=None, grant="all", today=TODAY)
    assert [(p["company_id"], p["period_key"]) for p in read["proposals"]] == [(2, "2026-12")]
    warnings = [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "1" in message  # the closed-form line names the company id, nothing of the client
    assert "Test Company Poisoned" not in message and "Test Company Fine" not in message


@pytest.mark.asyncio
async def test_a_counted_claim_at_the_last_writable_year_is_walked_normally(rows, caplog) -> None:
    rows.append(_claim_row(11, 1, 101, "9997-12", company_name="Test Company Far"))
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        read = await duty_reads.due_desk(None, owners=None, grant="all", today=TODAY)
    assert read["proposals"] == []
    assert not [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]


@pytest.mark.parametrize("key", ["9999-12", "9999-Q4", "FY9999"])
def test_the_window_itself_still_refuses_to_walk_past_year_9999(key: str) -> None:
    unit = {"9999-12": "month", "9999-Q4": "quarter", "FY9999": "year"}[key]
    with pytest.raises(ValueError):
        duty_window(
            unit=unit,
            opens="period_start",
            look_back=3,
            fiscal_year_end="12-31",
            claims=[ClaimFact(key, False, True, LONG_AGO)],
            decisions=[],
            today=TODAY,
        )


# -- the write: the doors refuse a period of year 9999 like a malformed key -----------------------------------


def test_the_write_doors_shape_check_also_refuses_a_period_outside_the_band() -> None:
    assert write_unit_of("2026-12") == "month"
    assert write_unit_of("2026-Q4") == "quarter"
    assert write_unit_of("FY2026") == "year"
    assert write_unit_of("1900-12") == "month"
    assert write_unit_of("9997-12") == "month"
    for too_late in ("9998-12", "9998-Q4", "FY9998", "9999-12", "9999-Q4", "FY9999"):
        assert write_unit_of(too_late) is None, too_late
    for too_early in ("1899-12", "1899-Q4", "FY1899", "0202-Q1", "0000-01"):
        assert write_unit_of(too_early) is None, too_early
    for malformed in ("2026-13", "2026-Q5", "FY26", ""):
        assert write_unit_of(malformed) is None, malformed


def _opening(period_key: str) -> DutyOpening:
    return DutyOpening(
        client_id=1,
        company_id=1,
        duty_key="monthly_tax",
        period_key=period_key,
        practice_type_id=1,
        request_id=UUID(int=1),
    )


def _decision(period_key: str) -> DutyDecision:
    return DutyDecision(
        company_id=1,
        duty_key="monthly_tax",
        period_key=period_key,
        decision="not_needed",
        reason="no activity this period",
        request_id=UUID(int=1),
    )


@pytest.mark.parametrize("key", ["9999-12", "9999-Q4", "FY9999"])
def test_the_duty_opening_and_decision_refuse_a_period_of_year_9999(key: str) -> None:
    with pytest.raises(ValidationError):
        _opening(key)
    with pytest.raises(ValidationError):
        _decision(key)


@pytest.mark.parametrize("key", ["2026-12", "2026-Q4", "FY2026", "9997-12", "9997-Q4", "FY9997"])
def test_the_duty_opening_and_decision_still_accept_a_writable_period(key: str) -> None:
    _opening(key)
    _decision(key)
