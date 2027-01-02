"""B3-11: the tax dates a portal client is shown, per company, on a CI-built database (the real tables, constraints
and seeds). Every name is invented; the day is pinned to 2026-12-09 (WITA)."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock

import asyncpg
import pytest
import pytest_asyncio

from backend.services.portal import tax_calendar
from backend.services.portal._mixins import dashboard as dashboard_module
from backend.services.portal.portal_service import PortalService
from backend.services.portal.tax_calendar import TAX_CATEGORIES, portal_tax_dates
from backend.tests.db.conftest import _DEFAULT_DB_URL as _DB_URL

TODAY = date(2026, 12, 9)
MONTHLY = "tax_monthly_bundled_0_50"
CTX = {"email": "person.one@example.test"}


class Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *args):
        pass


class Savepointed:
    """Each read in its own savepoint: a timeline read that fails on the CI schema must not abort the shared
    transaction the date read runs in (the mixin's own try/except expects a pool, not one open transaction)."""

    def __init__(self, conn):
        self.conn = conn

    def __getattr__(self, name):
        method = getattr(self.conn, name)
        if name not in ("fetch", "fetchrow", "fetchval"):
            return method

        async def run(*args):
            async with self.conn.transaction():
                return await method(*args)

        return run


def svc(conn) -> PortalService:
    return PortalService(Pool(conn))


async def _ensure_practices_client_visible() -> None:
    """Production has practices.client_visible (migration 410 writes it); the CI-built schema lacks it, so the
    column the portal reads is added to the throwaway test database, outside the rolled-back transaction."""
    admin = await asyncpg.connect(_DB_URL)
    try:
        await admin.execute(
            "ALTER TABLE practices ADD COLUMN IF NOT EXISTS client_visible BOOLEAN DEFAULT TRUE"
        )
    finally:
        await admin.close()


@pytest_asyncio.fixture
async def world(db_tx, monkeypatch):
    await _ensure_practices_client_visible()
    monkeypatch.setattr(dashboard_module, "today_wita", lambda: TODAY)
    return db_tx


async def client(c, name="Test Client A", npwp=None) -> int:
    return await c.fetchval(
        "INSERT INTO clients (full_name, npwp) VALUES ($1, $2) RETURNING id", name, npwp
    )


async def company(c, name, ctype="PT PMA", status="active", custom=None) -> int:
    return await c.fetchval(
        "INSERT INTO companies (company_name, company_type, status, custom_fields) "
        "VALUES ($1, $2, $3, $4::jsonb) RETURNING id",
        name,
        ctype,
        status,
        json.dumps(custom or {}),
    )


async def link(c, client_id, company_id, status="active", end_date=None) -> None:
    await c.execute(
        "INSERT INTO client_company_links (client_id, company_id, status, end_date, is_primary) "
        "VALUES ($1, $2, $3, $4, false)",
        client_id,
        company_id,
        status,
        end_date,
    )


async def practice(c, client_id, code=MONTHLY, status="in_progress", visible=True) -> int:
    return await c.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, client_visible) "
        "VALUES ($1, (SELECT id FROM practice_types WHERE code = $2), $3, $4) RETURNING id",
        client_id,
        code,
        status,
        visible,
    )


async def claim(c, practice_id, company_id, key, duty="monthly_tax") -> None:
    await c.execute(
        "INSERT INTO practice_periods (practice_id, company_id, duty_key, period_key, recorded_by) "
        "VALUES ($1, $2, $3, $4, 'zz@example.test')",
        practice_id,
        company_id,
        duty,
        key,
    )


async def decide(c, company_id, key, decision, minutes=0, duty="monthly_tax") -> None:
    await c.execute(
        "INSERT INTO company_duty_decisions (company_id, duty_key, period_key, decision, reason, decided_by, decided_at) "
        "VALUES ($1, $2, $3, $4, 'zz reason', 'zz@example.test', $5)",
        company_id,
        duty,
        key,
        decision,
        datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes),
    )


async def dates(c, client_id) -> list[dict]:
    return await portal_tax_dates(c, client_id, TODAY)


def monthly(rows, company_id=None):
    return [r for r in rows if r["unit"] == "month" and company_id in (None, r["company_id"])]


def periods(rows, company_id, rule_id=None):
    return sorted(
        {r["period_key"] for r in monthly(rows, company_id) if rule_id in (None, r["rule_id"])}
    )


async def a_carried_company(c, claimed="2026-11"):
    """Test Client A, company X, A's own open visible practice claiming one month of the monthly duty."""
    a = await client(c)
    x = await company(c, "Zz Test Company X")
    await link(c, a, x)
    pr = await practice(c, a)
    await claim(c, pr, x, claimed)
    return a, x, pr


async def overview(w, client_id) -> dict:
    return await svc(w).get_tax_overview(client_id, current_user={"client_id": client_id, **CTX})


def due_of(rows, company_id, rule_id, key) -> str:
    (row,) = [
        r
        for r in rows
        if r["company_id"] == company_id and r["rule_id"] == rule_id and r["period_key"] == key
    ]
    return row["due_date"][:10]


@pytest.mark.asyncio
async def test_p1_a_company_the_firm_does_not_file_for_shows_the_laws_dates(world):
    # client_company_links.status is NOT NULL on the CI database: the NULL-status link is pinned in the
    # scratch-table file of the footprint (test_a_company_the_client_left_gives_them_no_tax_calendar_pg).
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    await link(world, a, x)
    rows = await dates(world, a)
    assert rows and {r["company_id"] for r in rows} == {x}
    assert all(r["name"].startswith("Zz Test Company X · ") for r in rows)


@pytest.mark.asyncio
async def test_p2_an_inactive_company_shows_nothing(world):
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    w = await company(world, "Zz Test Company W", status="inactive")
    await link(world, a, x)
    await link(world, a, w)
    rows = await dates(world, a)
    assert {r["company_id"] for r in rows} == {x}
    assert "Zz Test Company W" not in json.dumps(await overview(world, a))


@pytest.mark.asyncio
async def test_p3_the_carried_monthly_dates_with_the_15th_and_the_20th(world):
    a, x, _ = await a_carried_company(world)
    rows = await dates(world, a)
    assert periods(rows, x) == ["2026-11", "2026-12"]
    assert due_of(rows, x, "pph23_26_payment", "2026-12") == "2027-01-15"
    assert due_of(rows, x, "pph25_installment", "2026-12") == "2027-01-15"
    assert due_of(rows, x, "spt_masa_pph23_26", "2026-12") == "2027-01-20"
    assert due_of(rows, x, "spt_masa_ppn", "2026-12") == "2027-02-01"
    ppn = [r for r in rows if r["rule_id"] == "spt_masa_ppn" and r["period_key"] == "2026-12"]
    assert ppn[0]["type"].endswith("(if PKP)")
    pph21 = [r for r in rows if r["rule_id"] == "pph21_payment"]
    assert all(r["type"].endswith("(if the company has employees)") for r in pph21)
    # The 10th is no tax date any more; only the LKPM that OSS moved falls on it.
    on_the_10th = {(r["rule_id"], r["period_key"]) for r in rows if r["due_date"][8:10] == "10"}
    assert on_the_10th == {("lkpm_quarterly", "2026-Q4")}
    out = await overview(world, a)
    first = out["obligations"][0]
    assert out["summary"]["nextDeadline"] == first["dueDate"]
    due = date.fromisoformat(first["dueDate"][:10])
    assert out["summary"]["daysToDeadline"] == (due - TODAY).days
    assert out["obligations"] == sorted(out["obligations"], key=lambda o: o["dueDate"])


@pytest.mark.asyncio
async def test_p4_another_clients_claim_hides_its_period_and_is_never_named(world):
    a, x, pr_a = await a_carried_company(world)
    b = await client(world, "Test Client B")
    await link(world, b, x)
    pr_b = await practice(world, b)
    await claim(world, pr_b, x, "2027-01")
    rows = await dates(world, a)
    assert "2027-01" not in periods(rows, x)
    assert "2026-11" in periods(rows, x)  # A's own open period stays
    assert "2026-12" not in periods(
        rows, x
    )  # the lower bound is the desk's: B's claim ahead lifts it
    text = json.dumps(await overview(world, a))
    assert "Test Client B" not in text and '"practice' not in text
    assert not [k for r in rows for k in r if "practice" in k]


@pytest.mark.asyncio
async def test_p5_a_period_another_client_holds_is_hidden_by_default(world):
    a, x, _ = await a_carried_company(world)
    b = await client(world, "Test Client B")
    await link(world, b, x)
    await claim(world, await practice(world, b), x, "2026-12")
    rows = await dates(world, a)
    assert "2026-12" not in periods(rows, x)
    assert periods(rows, x) == ["2026-11"]


@pytest.mark.asyncio
async def test_p6_an_own_open_practice_shows_and_a_done_one_does_not(world):
    a, x, pr = await a_carried_company(world)
    assert "2026-11" in periods(await dates(world, a), x)
    await world.execute("UPDATE practices SET status = 'completed' WHERE id = $1", pr)
    assert "2026-11" not in periods(await dates(world, a), x)
    assert "2026-12" in periods(await dates(world, a), x)


@pytest.mark.asyncio
async def test_p7_a_practice_hidden_from_the_client_shows_nothing_for_its_period(world):
    a, x, pr = await a_carried_company(world)
    await world.execute("UPDATE practices SET client_visible = false WHERE id = $1", pr)
    rows = await dates(world, a)
    assert "2026-11" not in periods(rows, x)  # held by the claim, hidden from the client
    assert "2026-12" in periods(rows, x)


@pytest.mark.asyncio
async def test_p8_a_stop_removes_the_duty_from_that_period_on(world):
    a, x, _ = await a_carried_company(world)
    await decide(world, x, "2026-12", "stop_from")
    rows = await dates(world, a)
    assert periods(rows, x) == ["2026-11"]  # the own-open one precedes the stop


@pytest.mark.asyncio
async def test_p8b_a_stop_on_an_uncarried_duty_shows_the_first_date_only(world):
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    await link(world, a, x)
    assert periods(await dates(world, a), x) == ["2026-11"]
    await decide(world, x, "2026-12", "stop_from")
    assert periods(await dates(world, a), x) == ["2026-11"]
    await decide(world, x, "2026-11", "stop_from", minutes=5)
    assert periods(await dates(world, a), x) == []


@pytest.mark.asyncio
async def test_p9_a_resume_restarts_the_proposals(world):
    a, x, _ = await a_carried_company(world, claimed="2026-09")
    await decide(world, x, "2026-10", "stop_from", minutes=0)
    await decide(world, x, "2026-12", "resume", minutes=1)
    ps = periods(await dates(world, a), x)
    assert "2026-12" in ps and "2026-10" not in ps and "2026-11" not in ps


@pytest.mark.asyncio
async def test_p10_a_period_not_needed_is_not_shown(world):
    a, x, _ = await a_carried_company(world)
    await decide(world, x, "2026-12", "not_needed")
    assert periods(await dates(world, a), x) == ["2026-11"]
    a2 = await client(world, "Test Client B")
    y = await company(world, "Zz Test Company Y")
    await link(world, a2, y)
    await decide(world, y, "2026-11", "not_needed")
    assert periods(await dates(world, a2), y) == ["2026-12"]


@pytest.mark.asyncio
async def test_p11_a_company_with_no_claim_shows_one_date_per_applicable_rule(world):
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    y = await company(world, "Zz Test Company Y")
    z = await company(world, "Zz Test Company Z", ctype="PMA")
    for c in (x, y, z):
        await link(world, a, c)
    rows = await dates(world, a)
    y_rows = [r for r in rows if r["company_id"] == y]
    assert len(y_rows) == 8
    assert all(r["name"].startswith("Zz Test Company Y · ") for r in y_rows)
    expected = {
        ("pph21_payment", "2026-11"): "2026-12-15",
        ("pph23_26_payment", "2026-11"): "2026-12-15",
        ("pph25_installment", "2026-11"): "2026-12-15",
        ("spt_masa_pph21", "2026-11"): "2026-12-21",
        ("spt_masa_pph23_26", "2026-11"): "2026-12-21",
        ("spt_masa_ppn", "2026-11"): "2026-12-31",
        ("lkpm_quarterly", "2026-Q4"): "2027-01-10",
        ("spt_tahunan_badan", "FY2026"): "2027-04-30",
    }
    assert {(r["rule_id"], r["period_key"]): r["due_date"][:10] for r in y_rows} == expected
    assert any(r["rule_id"] == "lkpm_quarterly" for r in rows if r["company_id"] == z)


@pytest.mark.asyncio
async def test_p12_a_known_profile_fact_is_tested_and_an_unknown_one_marks_the_date(world):
    a = await client(world)
    yes = await company(world, "Zz Test Company Y", custom={"pkp": True})
    no = await company(world, "Zz Test Company Z", custom={"pkp": False})
    unknown = await company(world, "Zz Test Company X")
    for c in (yes, no, unknown):
        await link(world, a, c)
    rows = await dates(world, a)
    ppn = {r["company_id"]: r for r in rows if r["rule_id"] == "spt_masa_ppn"}
    assert ppn[yes]["type"] == "PPN (VAT) return and payment"
    assert no not in ppn
    assert ppn[unknown]["type"].endswith("(if PKP)")


@pytest.mark.asyncio
async def test_p13_active_links_that_all_lead_to_inactive_companies_give_nothing(world):
    c = await client(world, "Test Client C")
    w = await company(world, "Zz Test Company W", status="inactive")
    await link(world, c, w)
    assert await dates(world, c) == []
    out = await overview(world, c)
    assert out["obligations"] == [] and out["summary"]["status"] == "none"
    assert out["summary"]["nextDeadline"] is None
    dash = await svc(world).get_dashboard(c, current_user={"client_id": c, **CTX})
    assert dash["taxes"]["nextDeadline"] is None


@pytest.mark.asyncio
async def test_p14_no_active_link_but_a_footprint_gives_the_personal_date_only(world):
    d = await client(world, "Test Client D")
    await practice(world, d, code="tax_annual_company")
    e = await client(world, "Test Client E", npwp="00.000.000.0-000.000")
    x = await company(world, "Zz Test Company X")
    await link(world, e, x, end_date=date(2026, 6, 30))
    for cid in (d, e):
        (row,) = await dates(world, cid)
        assert row["type"] == "Annual SPT (personal)" and row["name"] == "Annual SPT (personal)"
        assert row["due_date"][:10] == "2027-03-31" and row["period"] == "2026"
        assert row["days_until"] == 112
        assert row["id"] == "deadline-personal-spt_personal-FY2026"


@pytest.mark.asyncio
async def test_p15_two_overdue_periods_stay_two_entries_with_distinct_ids(world):
    a, x, _ = await a_carried_company(world, claimed="2026-09")
    rows = await dates(world, a)
    assert len({r["id"] for r in rows}) == len(rows)
    overdue = [r for r in rows if r["days_until"] < 0]
    assert {r["period_key"] for r in overdue} >= {"2026-10"} and len(overdue) >= 2
    timeline = PortalService(Pool(Savepointed(world)))
    entries = (await timeline.get_timeline(a, current_user={"client_id": a, **CTX}))["entries"]
    ids = [e["id"] for e in entries if e["type"] == "deadline"]
    assert len(ids) == 3 and len(set(ids)) == 3
    first = sorted((e for e in entries if e["type"] == "deadline"), key=lambda e: e["occurredAt"])[
        0
    ]
    assert first["description"].startswith("Overdue by ")


@pytest.mark.asyncio
async def test_p16_an_inactive_company_does_not_block_the_active_one(world):
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    w = await company(world, "Zz Test Company W", status="inactive")
    await link(world, a, x)
    await link(world, a, w)
    rows = await dates(world, a)
    assert rows and not [r for r in rows if "Zz Test Company W" in (r["name"], r["company_name"])]


@pytest.mark.asyncio
async def test_p17_the_duty_is_the_companys_not_the_clients(world):
    a = await client(world)
    b = await client(world, "Test Client B")
    x = await company(world, "Zz Test Company X")
    await link(world, a, x)
    await link(world, b, x)
    await claim(world, await practice(world, b), x, "2026-11")
    rows = await dates(world, a)
    pph25 = [r for r in rows if r["rule_id"] == "pph25_installment"]
    assert [r["period_key"] for r in pph25] == ["2026-12"]  # carried: the window, minus B's period
    assert len({r["period_key"] for r in monthly(rows, x)}) == 1


@pytest.mark.asyncio
async def test_f1_no_footprint_gives_nothing(world):
    a = await client(world, npwp="  ")
    other = await client(world, "Test Client B")
    x = await company(world, "Zz Test Company X")
    await link(world, other, x)
    await world.execute(
        "INSERT INTO practice_types (code, name, category, currency, active) "
        "VALUES ('zz_visa', 'Zz Visa', 'visa', 'IDR', true)"
    )
    await practice(world, a, code="zz_visa")
    assert await svc(world)._has_tax_footprint(world, a) is False
    assert await svc(world)._tax_deadlines(world, a, TODAY) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("spelling", ["cancelled", "canceled"])
async def test_f3_a_cancelled_practice_alone_is_no_footprint(world, spelling):
    a = await client(world)
    await practice(world, a, status=spelling)
    assert await svc(world)._has_tax_footprint(world, a) is False
    await practice(world, a, status="completed")  # a completed tax practice is still a footprint
    assert await svc(world)._has_tax_footprint(world, a) is True


@pytest.mark.asyncio
async def test_f4_a_practice_hidden_from_the_client_is_no_footprint(world):
    a = await client(world)
    await practice(world, a, visible=False)
    assert await svc(world)._has_tax_footprint(world, a) is False
    b = await client(world, "Test Client B")
    await world.execute(
        "INSERT INTO practices (client_id, practice_type_id, status) "
        "VALUES ($1, (SELECT id FROM practice_types WHERE code = $2), 'in_progress')",
        b,
        MONTHLY,
    )
    await world.execute("UPDATE practices SET client_visible = NULL WHERE client_id = $1", b)
    assert await svc(world)._has_tax_footprint(world, b) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("category", TAX_CATEGORIES)
async def test_f5_each_of_the_five_tax_categories_is_a_footprint(world, category):
    a = await client(world)
    await world.execute(
        "INSERT INTO practice_types (code, name, category, currency, active) "
        "VALUES ('zz_cat', 'Zz Type', $1, 'IDR', true)",
        category,
    )
    await practice(world, a, code="zz_cat")
    assert await svc(world)._has_tax_footprint(world, a) is True


@pytest.mark.asyncio
async def test_f6_the_footprint_fails_open(world, caplog):
    class Broken:
        async def fetchval(self, *args):
            raise RuntimeError("clients table unavailable")

    with caplog.at_level(logging.WARNING):
        assert await svc(world)._has_tax_footprint(Broken(), 1) is True
    assert any("tax footprint" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_f7_a_failing_date_read_degrades_to_an_empty_list(world, monkeypatch):
    a = await client(world, npwp="00.000.000.0-000.000")
    monkeypatch.setattr(
        dashboard_module, "portal_tax_dates", AsyncMock(side_effect=RuntimeError("x"))
    )
    out = await overview(world, a)
    assert out["obligations"] == [] and out["summary"]["status"] == "none"


@pytest.mark.asyncio
@pytest.mark.parametrize("undated", [set(), {"month"}, {"month", "quarter", "year"}])
async def test_f8_a_duty_that_cannot_be_dated_is_said(world, monkeypatch, undated):
    """No date left is not "nothing due", and the dates that can be read stay."""
    a = await client(world)
    x = await company(world, "Zz Test Company X")
    await link(world, a, x)
    whole = await dates(world, a)
    assert {r["unit"] for r in whole} == {"month", "quarter", "year"}
    dated = tax_calendar.dates_for_period

    def refuse(rule_ids, inputs, key, today):
        if tax_calendar.unit_of(key) in undated:
            raise ValueError("a period that cannot be dated")
        return dated(rule_ids, inputs, key, today)

    monkeypatch.setattr(tax_calendar, "dates_for_period", refuse)
    not_read: set[str] = set()
    left = await svc(world)._tax_deadlines(world, a, TODAY, not_read)
    assert left == [r for r in whole if r["unit"] not in undated]
    assert not_read == ({"taxes"} if undated else set())


async def _uncarried_company(world, name="Zz Test Company Y"):
    a = await client(world)
    y = await company(world, name)
    await link(world, a, y)
    return a, y


def _annual(rows, company_id):
    return sorted(
        r["period_key"] for r in rows if r["company_id"] == company_id and r["unit"] == "year"
    )


@pytest.mark.asyncio
async def test_p10c_an_excluded_annual_period_gives_the_next_one(world):
    a, y = await _uncarried_company(world)
    assert _annual(await dates(world, a), y) == ["FY2026"]
    await decide(world, y, "FY2026", "not_needed", duty="annual_company_tax")
    rows = await dates(world, a)
    assert _annual(rows, y) == ["FY2027"]
    assert due_of(rows, y, "spt_tahunan_badan", "FY2027")[:4] == "2028"


@pytest.mark.asyncio
async def test_p10d_two_consecutive_excluded_periods_are_both_skipped(world):
    a, y = await _uncarried_company(world)
    await decide(world, y, "2026-11", "not_needed")
    await decide(world, y, "2026-12", "not_needed", minutes=1)
    await decide(world, y, "FY2026", "not_needed", duty="annual_company_tax")
    await decide(world, y, "FY2027", "not_needed", minutes=1, duty="annual_company_tax")
    rows = await dates(world, a)
    assert periods(rows, y, "pph25_installment") == ["2027-01"]
    assert _annual(rows, y) == ["FY2028"]


@pytest.mark.asyncio
async def test_p10e_an_exclusion_followed_by_a_stop_shows_nothing(world):
    a, y = await _uncarried_company(world)
    await decide(world, y, "2026-11", "not_needed")
    await decide(world, y, "2026-12", "stop_from", minutes=1)
    await decide(world, y, "FY2026", "not_needed", duty="annual_company_tax")
    await decide(world, y, "FY2027", "stop_from", minutes=1, duty="annual_company_tax")
    rows = await dates(world, a)
    assert periods(rows, y, "pph25_installment") == []
    assert _annual(rows, y) == []
