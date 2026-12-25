"""The 1900-9997 period-year band (be-crm-h64b/h64c), without a database (B3-2/B3-3/5.12).

A stored period key at either edge of the year range used to take a whole read down: below
the band the obligations register keys never matched the stored key (``due_date_for`` raised
ValueError inside the due desk's proposal loop), above it the next period's due dates fall in
year 10000 (``date`` raises ValueError in ``_next_due``). The write doors now refuse a key
outside 1900-9997 like a malformed one, the register pads its keys to the stored shape, and
each read skips one poisoned duty with a closed-form warning instead of answering 500.
The day is fixed at 2026-12-09 (WITA). Invented data only.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock

import pytest

from backend.services.compliance.obligations_register import (
    _periods,
    due_date_for,
    load_catalog,
    profile_inputs,
)
from backend.services.crm import duty_reads
from backend.services.crm.duty_reads import company_duties, due_desk
from backend.services.crm.practice_periods import write_unit_of
from backend.services.portal import tax_calendar

TODAY = date(2026, 12, 9)
LONG_AGO = datetime(2026, 1, 1, tzinfo=timezone.utc)

QUARTER_DUTY = {
    "key": "investment_report",
    "label": "Investment activity report (LKPM)",
    "unit": "quarter",
    "opens": "period_start",
    "look_back": 3,
    "rule_ids": ["lkpm_quarterly"],
    "open_types": [],
    "claimer_ids": set(),
}

HISTORY_DUTIES = {
    "annual_company_tax": {
        "key": "annual_company_tax",
        "label": "Annual company tax",
        "unit": "year",
        "opens": "period_start",
        "look_back": 3,
        "rule_ids": ["spt_tahunan_badan"],
        "open_types": [],
        "claimer_ids": set(),
    },
    "monthly_tax": {
        "key": "monthly_tax",
        "label": "Monthly tax",
        "unit": "month",
        "opens": "period_start",
        "look_back": 3,
        "rule_ids": ["pph21_payment"],
        "open_types": [],
        "claimer_ids": set(),
    },
}


def _claim_row(
    claim_id: int,
    company_id: int,
    practice_id: int,
    duty_key: str,
    period_key: str,
    *,
    company_name: str,
) -> dict:
    return {
        "claim_id": claim_id,
        "company_id": company_id,
        "duty_key": duty_key,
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
        "type_code": "tax_lkpm_yearly",
        "claimer": True,
        "company_name": company_name,
        "company_type": "PT PMA",
        "company_status": "active",
        "custom_fields": {},
    }


# -- the write door: the band ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["1899-12", "1899-Q4", "FY1899", "0202-Q1", "0000-01", "9998-01", "9998-Q1", "FY9998"],
)
def test_the_write_door_refuses_a_key_outside_the_band(key: str) -> None:
    assert write_unit_of(key) is None, key


@pytest.mark.parametrize(
    "key,unit",
    [
        ("1900-01", "month"),
        ("1900-Q1", "quarter"),
        ("FY1900", "year"),
        ("2026-12", "month"),
        ("2026-Q4", "quarter"),
        ("FY2026", "year"),
        ("9997-12", "month"),
        ("9997-Q4", "quarter"),
        ("FY9997", "year"),
    ],
)
def test_the_write_door_accepts_a_key_inside_the_band(key: str, unit: str) -> None:
    assert write_unit_of(key) == unit, key


# -- the register: padded keys, the same shape as stored keys ----------------------------------------------------


def _catalog_rule(rule_id: str):
    return next(r for r in load_catalog() if r.id == rule_id)


def _profile():
    return profile_inputs(None, {"company_type": "PT PMA", "custom_fields": {}}).profile


def test_register_keys_for_a_year_from_1000_are_byte_identical_to_the_unpadded_form() -> None:
    profile = _profile()
    quarter = _catalog_rule("lkpm_quarterly")
    for y in (1000, 1900, 2026, 9997):
        keys = [k for k, _ in _periods(quarter, profile, range(y, y + 1))]
        assert keys == [f"{y}-Q{q}" for q in range(1, 5)], y
    annual = _catalog_rule("spt_tahunan_badan")
    for y in (1000, 1900, 2026, 9997):
        keys = [k for k, _ in _periods(annual, profile, range(y, y + 1))]
        assert keys == [f"FY{y}"], y


def test_register_keys_for_a_year_below_1000_are_now_four_digit() -> None:
    profile = _profile()
    quarter = _catalog_rule("lkpm_quarterly")
    keys = [k for k, _ in _periods(quarter, profile, range(501, 502))]
    assert keys == ["0501-Q1", "0501-Q2", "0501-Q3", "0501-Q4"]
    annual = _catalog_rule("spt_tahunan_badan")
    keys = [k for k, _ in _periods(annual, profile, range(501, 502))]
    assert keys == ["FY0501"]


def test_due_date_for_now_dates_a_key_below_1000() -> None:
    profile = _profile()
    quarter = _catalog_rule("lkpm_quarterly")
    annual = _catalog_rule("spt_tahunan_badan")
    assert due_date_for(quarter, "0501-Q4", profile.fiscal_year_end).isoformat() == "0502-01-15"
    assert due_date_for(annual, "FY0501", profile.fiscal_year_end).isoformat() == "0502-05-01"


# -- the due desk: an ancient quarterly group no longer takes the desk down ---------------------------------------


@pytest.fixture
def desk_rows(monkeypatch) -> list[dict]:
    """The due desk over canned rows: no database, only the fetch helpers are replaced."""
    live: list[dict] = []

    async def fake_duties(conn):
        return {"investment_report": dict(QUARTER_DUTY)}

    async def fetch(conn, *args):
        return list(live)

    async def empty(conn, *args):
        return {}

    monkeypatch.setattr(duty_reads, "_duties", fake_duties)
    monkeypatch.setattr(duty_reads, "_live_claims", fetch)
    monkeypatch.setattr(duty_reads, "_decisions", empty)
    monkeypatch.setattr(duty_reads, "_links", empty)
    monkeypatch.setattr(duty_reads, "_closures", empty)
    monkeypatch.setattr(duty_reads, "_team", empty)
    monkeypatch.setattr(duty_reads, "_unlabelled_practices", empty)
    return live


@pytest.mark.asyncio
async def test_an_ancient_quarterly_group_no_longer_takes_the_due_desk_down(
    desk_rows, caplog
) -> None:
    desk_rows.append(
        _claim_row(11, 1, 101, "investment_report", "0202-Q1", company_name="Zz Test Ancient")
    )
    desk_rows.append(
        _claim_row(21, 2, 201, "investment_report", "2026-Q3", company_name="Zz Test Fine")
    )
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        read = await due_desk(None, owners=None, grant="all", today=TODAY)
    # the fine group still renders
    assert [
        (p["company_id"], p["period_key"]) for p in read["proposals"] if p["company_id"] == 2
    ] == [(2, "2026-Q4")]
    # the ancient group is dated now that the register pads its keys (before the fix the desk
    # answered 500 on this group: ValueError from dates_for_period outside any containment)
    ancient = [p for p in read["proposals"] if p["company_id"] == 1]
    assert len(ancient) == QUARTER_DUTY["look_back"]
    assert [p["period_key"] for p in ancient] == ["0501-Q3", "0501-Q4", "0502-Q1"]
    # and it raises no warning: nothing of it is uncomputable anymore
    assert not [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]


# -- company duties: one duty of FY9998 is skipped, the others render ---------------------------------------------


@pytest.fixture
def history_rows(monkeypatch) -> list[dict]:
    live: list[dict] = []

    async def fake_duties(conn):
        return {k: dict(v) for k, v in HISTORY_DUTIES.items()}

    async def fetch(conn, *args):
        return list(live)

    async def empty(conn, *args):
        return {}

    monkeypatch.setattr(duty_reads, "_duties", fake_duties)
    monkeypatch.setattr(duty_reads, "_live_claims", fetch)
    monkeypatch.setattr(duty_reads, "_decisions", empty)
    return live


def _linked_conn() -> AsyncMock:
    conn = AsyncMock()
    conn.fetch.return_value = [
        {
            "company_id": 1,
            "company_name": "Zz Test Company A",
            "company_type": "PT PMA",
            "status": "active",
            "custom_fields": {},
        }
    ]
    return conn


@pytest.mark.asyncio
async def test_a_company_holding_fy9998_loses_only_that_duty(history_rows, caplog) -> None:
    history_rows.append(
        _claim_row(11, 1, 101, "annual_company_tax", "FY9998", company_name="Zz Test Company A")
    )
    history_rows.append(
        _claim_row(12, 1, 102, "monthly_tax", "2026-11", company_name="Zz Test Company A")
    )
    with caplog.at_level(logging.WARNING, logger="backend.services.crm.duty_reads"):
        out = await company_duties(_linked_conn(), 1, owners=None, today=TODAY)
    (company,) = out["companies"]
    assert company["company_id"] == 1
    assert [d["duty_key"] for d in company["duties"]] == ["monthly_tax"]
    warnings = [r for r in caplog.records if r.name == "backend.services.crm.duty_reads"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "1" in message  # the closed-form line names the company id, nothing of the client
    assert "Zz Test Company A" not in message and "FY9998" not in message


# -- the portal tax calendar: one poisoned duty is skipped, the client's other duties render -----------------------


def test_a_poisoned_duty_is_skipped_and_the_clients_other_duties_render(caplog) -> None:
    company = {
        "company_id": 7,
        "company_name": "Zz Test Company B",
        "company_type": "PT PMA",
        "status": "active",
        "custom_fields": {},
    }
    claims = [
        _claim_row(11, 7, 101, "monthly_tax", "9999-12", company_name="Zz Test Company B"),
        _claim_row(12, 7, 102, "annual_company_tax", "FY2026", company_name="Zz Test Company B"),
    ]
    not_read: set[str] = set()
    with caplog.at_level(logging.WARNING, logger="backend.services.portal.tax_calendar"):
        rows = tax_calendar._rows_for_company(
            company,
            {k: dict(v) for k, v in HISTORY_DUTIES.items()},
            claims,
            {},
            {101, 102},
            1,
            TODAY,
            not_read,
        )
    assert not_read == {"taxes"}  # the dates of the others stay, and it is said
    assert rows and all(r["rule_id"] == "spt_tahunan_badan" for r in rows)
    assert all(r["period_key"] == "FY2026" for r in rows)
    warnings = [r for r in caplog.records if r.name == "backend.services.portal.tax_calendar"]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert "7" in message
    assert "Zz Test Company B" not in message and "9999-12" not in message
