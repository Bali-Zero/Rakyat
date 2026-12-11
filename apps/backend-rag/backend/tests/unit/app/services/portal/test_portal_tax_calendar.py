"""B3-11: the pure parts of the portal tax calendar and what its three builders hand a client (no database)."""

from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.compliance.obligations_register import profile_inputs
from backend.services.crm.duty_reads import company_is_active, dates_for_period
from backend.services.portal._mixins import dashboard as dashboard_module
from backend.services.portal.portal_service import PortalService
from backend.services.portal.tax_calendar import (
    _LABELS,
    _carried_keys,
    date_row,
    personal_date,
    urgency_of,
)

TODAY = date(2026, 12, 9)
RULE_IDS = (
    "pph21_payment",
    "pph23_26_payment",
    "pph25_installment",
    "spt_masa_pph21",
    "spt_masa_pph23_26",
    "spt_masa_ppn",
    "lkpm_quarterly",
    "spt_tahunan_badan",
)


def _service() -> tuple[PortalService, AsyncMock]:
    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return PortalService(pool), conn


def _row(
    rule: str = "pph25_installment",
    key: str = "2026-11",
    days: int = 6,
    unit: str = "month",
    day: int = 15,
) -> dict[str, Any]:
    return date_row(
        company_id=7,
        company_name="Zz Test Company X",
        rule_id=rule,
        rule_name="catalog name (by the 15th)",
        condition=None,
        key=key,
        unit=unit,
        due=date(2026, 12, 9).replace(day=9 + days) if days >= 0 else date(2026, 12, 6),
        today=TODAY,
    )


def test_u1_the_personal_date_is_31_march_after_a_calendar_year():
    assert (
        personal_date(date(2026, 12, 9))["due_date"][:10],
        personal_date(date(2026, 12, 9))["period_key"],
    ) == ("2027-03-31", "FY2026")
    assert personal_date(date(2027, 3, 31))["days_until"] == 0
    row = personal_date(date(2027, 4, 1))
    assert (row["due_date"][:10], row["period_key"]) == ("2028-03-31", "FY2027")


@pytest.mark.parametrize(
    "days,expected",
    [(14, "urgent"), (15, "warning"), (30, "warning"), (31, "normal"), (-3, "urgent")],
)
def test_u2_urgency_thresholds(days, expected):
    assert urgency_of(days) == expected


def test_u3_every_seeded_rule_has_a_short_client_label():
    for rule in RULE_IDS:
        assert rule in _LABELS and len(_LABELS[rule]) <= 60 and "(by the" not in _LABELS[rule]


def test_u3b_a_null_company_status_counts_as_active():
    assert (
        company_is_active(None)
        and company_is_active(" Active ")
        and not company_is_active("inactive")
    )


def test_u4_ids_name_the_company_and_the_period():
    a = _row(key="2026-10")
    b = _row(key="2026-11")
    assert a["id"] != b["id"] and a["id"] == "deadline-7-pph25_installment-2026-10"
    assert personal_date(TODAY)["id"] == "deadline-personal-spt_personal-FY2026"


_KEYS = {"lkpm_quarterly": ("2026-Q4", "quarter"), "spt_tahunan_badan": ("FY2026", "year")}


def _engine_rows() -> list[dict[str, Any]]:
    inputs = profile_inputs(None, {"company_type": "PT PMA", "custom_fields": {}})
    rows = []
    for rule in RULE_IDS:
        key, unit = _KEYS.get(rule, ("2026-11", "month"))
        for d in dates_for_period([rule], inputs, key, TODAY):
            rows.append(
                date_row(
                    company_id=1,
                    company_name="Zz Test Company X",
                    rule_id=d["rule_id"],
                    rule_name=d["rule_name"],
                    condition=d["condition"],
                    key=key,
                    unit=unit,
                    due=date.fromisoformat(d["due_date"]),
                    today=TODAY,
                )
            )
    return rows


@pytest.mark.asyncio
async def test_u5_no_staff_note_reaches_the_client():
    inputs = profile_inputs(None, {"company_type": "PT PMA", "custom_fields": {}})
    assert any(
        d["needs_review_reason"] or not d["verified"]
        for rule in RULE_IDS
        for d in dates_for_period([rule], inputs, _KEYS.get(rule, ("2026-11",))[0], TODAY)
    )
    rows = _engine_rows()
    service, conn = _service()
    conn.fetch.return_value = []
    service._tax_deadlines = AsyncMock(return_value=rows)
    ctx = {"client_id": 1, "email": "person.one@example.test"}
    payloads = [
        rows,
        await service.get_tax_overview(1, current_user=ctx),
        await service.get_timeline(1, current_user=ctx),
    ]
    text = json.dumps(payloads, default=str).lower()
    for word in ("reject", "not modelled", "holiday calendar", "needs_review", "verified"):
        assert word not in text


@pytest.mark.asyncio
async def test_u6_the_deadlines_gate_and_degrade(monkeypatch, caplog):
    service, conn = _service()
    read = AsyncMock(return_value=[_row()])
    monkeypatch.setattr(dashboard_module, "portal_tax_dates", read)
    conn.fetchval.return_value = False
    assert await service._tax_deadlines(conn, 1, TODAY) == []
    read.assert_not_awaited()
    conn.fetchval.return_value = True
    assert len(await service._tax_deadlines(conn, 1, TODAY)) == 1
    read.side_effect = RuntimeError("boom")
    with caplog.at_level(logging.WARNING):
        assert await service._tax_deadlines(conn, 1, TODAY) == []
    assert any("tax dates" in r.getMessage() for r in caplog.records)
    conn.fetchval.side_effect = RuntimeError("footprint down")
    read.side_effect = None
    assert len(await service._tax_deadlines(conn, 1, TODAY)) == 1


@pytest.mark.asyncio
async def test_u7_the_overview_builds_obligations_from_the_rows():
    service, conn = _service()
    conn.fetch.return_value = []
    late = _row(key="2026-10", days=-3)
    soon = _row(rule="lkpm_quarterly", key="2026-Q4", days=6, unit="quarter")
    service._tax_deadlines = AsyncMock(return_value=[late, soon])
    out = await service.get_tax_overview(
        1, current_user={"client_id": 1, "email": "a@example.test"}
    )
    first, second = out["obligations"]
    assert set(first) == {"id", "name", "type", "period", "dueDate", "status", "amount"}
    assert (first["status"], second["status"]) == ("overdue", "pending")
    assert (first["type"], second["type"]) == ("Monthly Filing", "Quarterly Report")
    assert first["amount"] is None and first["id"] == late["id"] and first["name"] == late["name"]
    assert (
        out["summary"]["nextDeadline"] == late["due_date"] and out["summary"]["status"] == "overdue"
    )
    service._tax_deadlines = AsyncMock(return_value=[])
    empty = await service.get_tax_overview(
        1, current_user={"client_id": 1, "email": "a@example.test"}
    )
    assert empty["summary"]["status"] == "none" and empty["obligations"] == []


@pytest.mark.asyncio
async def test_u8_the_timeline_entries_name_the_company_and_say_overdue():
    service, conn = _service()
    conn.fetch.return_value = []
    rows = [
        _row(key="2026-10", days=-3),
        _row(days=6),
        _row(rule="pph23_26_payment"),
        _row(rule="spt_masa_ppn"),
    ]
    service._tax_deadlines = AsyncMock(return_value=rows)
    out = await service.get_timeline(1, current_user={"client_id": 1, "email": "a@example.test"})
    deadlines = [e for e in out["entries"] if e["type"] == "deadline"]
    assert len(deadlines) == 3
    by_id = {e["id"]: e for e in deadlines}
    assert by_id[rows[0]["id"]]["title"] == "Tax Deadline: Zz Test Company X · PPh 25 instalment"
    assert by_id[rows[0]["id"]]["description"] == "Overdue by 3 days"
    assert by_id[rows[1]["id"]]["description"] == "Due in 6 days"


@pytest.mark.asyncio
async def test_u9_the_dashboard_card_reads_the_first_row():
    service, conn = _service()
    conn.fetchrow.side_effect = [
        {"id": 1, "full_name": "Client One", "email": "a@example.test"},
        None,
        None,
    ]
    conn.fetch.return_value = []
    conn.fetchval.return_value = 0
    service._tax_deadlines = AsyncMock(return_value=[_row(days=6)])
    out = await service.get_dashboard(1, current_user={"client_id": 1, "email": "a@example.test"})
    assert out["taxes"]["nextDeadline"] == "2026-12-15"
    assert out["taxes"]["daysToDeadline"] == 6 and out["taxes"]["status"] == "attention"


def test_u10_another_clients_open_practice_never_gives_a_period_even_if_visible():
    mine = {
        "client_id": 1,
        "practice_id": 10,
        "claimer": True,
        "status": "in_progress",
        "period_key": "2026-11",
    }
    theirs = {**mine, "client_id": 2, "practice_id": 20, "period_key": "2026-12"}
    window = MagicMock(stopped_from=None, proposed=("2027-01",))
    keys = _carried_keys([mine, theirs], window, [], "month", 1, {10, 20})
    assert keys == ["2026-11", "2027-01"]
