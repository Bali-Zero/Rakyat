"""Agent margin, the bank side: what arrived beside what the sheet says was paid.

Real PostgreSQL on a scratch database with the accounting tables. All names, emails and amounts
are placeholders; every date sits in 2031 so nothing meets real data.
"""

from datetime import UTC, date, datetime

import pytest

from backend.migrations.migration_098a_owner_weekly_cashout import UP_SQL
from backend.services.accounting.bank_import_service import import_statement
from backend.services.accounting.bank_pdf_readers import (
    parse_and_preview_statement,
    parse_bni_pages,
)
from backend.services.hr.owner_cashout.repository import get_agent_margin
from backend.services.invoicing.entities import ENTITIES
from backend.tests.fixtures.bank_pdf_builder import bni_page
from backend.tests.services.hr.owner_cashout.test_agent_margin import OnePool
from backend.tests.services.test_accounting_agent_channel_integration import (
    _aside,
    _client,
    _invoice,
    _prepare,
)
from backend.tests.services.test_accounting_lights_actions_integration import (
    db,  # noqa: F401  (pytest fixture)
)

pytestmark = [pytest.mark.integration]

MARKER = "(AGENT)"
TEAM = frozenset({"agent-team@example.test"})
W1, W2 = date(2031, 3, 3), date(2031, 3, 10)  # Mondays
TODAY = date(2031, 4, 30)


async def seed_week(conn, week: date, income: int = 1_000_000) -> None:
    wid = await conn.fetchval(
        "INSERT INTO owner_weekly_cashout_weeks (week_start) VALUES ($1) RETURNING id", week
    )
    await conn.execute(
        """INSERT INTO owner_weekly_cashout_rows
           (week_id, entity, row_index, client_name, process, pnbp_idr, urgent_idr,
            rptka_imta_idr, total_income_idr, margin_bs_idr, margin_bz_idr)
           VALUES ($1, 'BZ', 1, 'CLIENT A (AGENT)', 'Visa X', 0, 0, 0, $2, 0, 0)""",
        wid,
        income,
    )


async def run(conn, *, frm=W1, to=W2, team=TEAM, today=TODAY):
    return await get_agent_margin(
        OnePool(conn),
        marker=MARKER,
        label="Agent",
        date_from=frm,
        date_to=to,
        team=team,
        today=today,
    )


@pytest.fixture
async def conn(db):  # noqa: F811
    c, _ = db
    await c.execute(UP_SQL)
    await _prepare(c)
    await seed_week(c, W1)
    await seed_week(c, W2)
    return c


def at_utc(y, m, d, h, mi=0) -> datetime:
    return datetime(y, m, d, h, mi, tzinfo=UTC)


async def covered_statements(conn, through: date = date(2031, 12, 31)) -> None:
    for entity in ENTITIES.values():
        await conn.execute(
            "INSERT INTO bank_statements (source_format, account_number, period_end)"
            " VALUES ('csv', $1, $2)",
            entity.bank_account_number,
            through,
        )


def week_of(out, start):
    return next(w for w in out["weeks"] if w["week_start"] == start)


async def test_week_received_from_set_aside_only(conn):
    await _aside(conn, 5_000_000, date(2031, 3, 3))
    await _aside(conn, 2_000_000, date(2031, 3, 9))  # last day of the first week
    await _aside(conn, 700_000, date(2031, 3, 10))  # first day of the second
    out = await run(conn)
    assert week_of(out, W1)["received_idr"] == 7_000_000
    assert week_of(out, W2)["received_idr"] == 700_000
    assert out["received"]["set_aside_count"] == 3
    assert out["received"]["set_aside_idr"] == 7_700_000
    assert out["received"]["invoices_paid_idr"] == 0


async def test_week_received_from_a_channel_invoice_with_the_wita_edge(conn):
    cid = await _client(conn, "Client P", created_by="agent-team@example.test")
    # 16:30 UTC on 9 March is 00:30 on 10 March in WITA: the second week
    await _invoice(
        conn,
        cid,
        "INV-P1",
        900_000,
        issued=at_utc(2031, 3, 1, 3),
        paid=900_000,
        paid_date=at_utc(2031, 3, 9, 16, 30),
    )
    out = await run(conn)
    assert week_of(out, W1)["received_idr"] == 0
    assert week_of(out, W2)["received_idr"] == 900_000
    assert out["received"]["invoices_paid_count"] == 1
    assert out["received"]["invoices_paid_idr"] == 900_000
    assert out["received"]["total_idr"] == 900_000
    assert out["channel_configured"] is True


async def test_a_debit_and_a_non_set_aside_credit_are_not_counted(conn):
    await _aside(conn, 1_000_000, date(2031, 3, 4), direction="debit")
    await _aside(conn, 2_000_000, date(2031, 3, 4), status="unmatched")
    await _aside(conn, 3_000_000, date(2031, 3, 4), status="manual")
    out = await run(conn)
    assert out["received"]["set_aside_count"] == 0
    assert week_of(out, W1)["received_idr"] == 0


async def test_an_invoice_of_a_client_outside_the_team_is_not_counted(conn):
    other = await _client(
        conn, "Client Q", created_by="other@example.test", assigned_to="x@example.test"
    )
    await _invoice(
        conn,
        other,
        "INV-Q1",
        500_000,
        issued=at_utc(2031, 3, 1, 3),
        paid=500_000,
        paid_date=at_utc(2031, 3, 4, 3),
    )
    out = await run(conn)
    assert out["received"]["invoices_paid_count"] == 0
    assert week_of(out, W1)["received_idr"] == 0


async def test_created_by_and_assigned_to_both_count(conn):
    by_creator = await _client(conn, "Client R", created_by="AGENT-TEAM@example.test")
    by_assignee = await _client(conn, "Client S", assigned_to="agent-team@example.test")
    for number, cid, amount in (("INV-R1", by_creator, 100_000), ("INV-S1", by_assignee, 200_000)):
        await _invoice(
            conn,
            cid,
            number,
            amount,
            issued=at_utc(2031, 3, 1, 3),
            paid=amount,
            paid_date=at_utc(2031, 3, 5, 3),
        )
    out = await run(conn)
    assert week_of(out, W1)["received_idr"] == 300_000
    assert out["received"]["invoices_paid_count"] == 2


async def test_the_period_total_counts_a_day_no_sheet_week_covers(conn):
    await _aside(conn, 1_000_000, date(2031, 3, 16))  # last day of the period (W2 + 6)
    await _aside(conn, 4_000_000, date(2031, 3, 20))  # beyond W2's seven days: in no sheet week
    await _aside(conn, 9_000_000, date(2031, 3, 17))  # one day past the first period: out of it
    out = await run(conn)
    assert out["received"]["days_from"] == W1 and out["received"]["days_to"] == date(2031, 3, 16)
    assert out["received"]["set_aside_idr"] == 1_000_000
    out = await run(conn, frm=W1, to=date(2031, 3, 14))
    assert out["received"]["days_to"] == date(2031, 3, 20)
    assert out["received"]["set_aside_idr"] == 14_000_000
    assert week_of(out, W2)["received_idr"] == 1_000_000
    assert sum(w["received_idr"] for w in out["weeks"]) == 1_000_000  # 17th and 20th: no week
    assert out["received"]["total_idr"] == 14_000_000


async def test_an_empty_team_leaves_the_invoice_part_at_zero_and_keeps_set_aside(conn):
    cid = await _client(conn, "Client T", created_by="agent-team@example.test")
    await _invoice(
        conn,
        cid,
        "INV-T1",
        100_000,
        issued=at_utc(2031, 3, 1, 3),
        paid=100_000,
        paid_date=at_utc(2031, 3, 4, 3),
    )
    await _aside(conn, 2_500_000, date(2031, 3, 4))
    out = await run(conn, team=frozenset())
    assert out["channel_configured"] is False
    assert out["received"]["invoices_paid_count"] == 0
    assert out["received"]["invoices_paid_idr"] == 0
    assert out["received"]["set_aside_idr"] == 2_500_000
    assert out["received"]["total_idr"] == 2_500_000


async def test_bank_gaps_name_an_account_with_no_statement_and_one_that_stops_early(conn):
    first, second, *rest = ENTITIES.values()
    # period end is 2031-03-16; every account must reach it (today is later)
    for entity in (first, *rest):
        await conn.execute(
            "INSERT INTO bank_statements (source_format, account_number, period_end)"
            " VALUES ('csv', $1, $2)",
            entity.bank_account_number,
            date(2031, 3, 16),
        )
    await conn.execute(
        "INSERT INTO bank_statements (source_format, account_number, period_end)"
        " VALUES ('csv', $1, $2)",
        second.bank_account_number,
        date(2031, 3, 10),
    )
    gaps = (await run(conn))["bank_gaps"]
    assert gaps == [{"company_name": second.company_name, "data_through": "2031-03-10"}]

    other = await get_agent_margin(
        OnePool(conn), marker=MARKER, label=None, date_from=W1, date_to=W2, team=TEAM, today=TODAY
    )
    assert other["bank_gaps"] == gaps


async def test_bank_gaps_list_an_account_with_no_statement_sorted_by_name(conn):
    gaps = (await run(conn))["bank_gaps"]
    assert [g["company_name"] for g in gaps] == sorted(e.company_name for e in ENTITIES.values())
    assert all(g["data_through"] is None for g in gaps)


async def test_bank_gaps_are_empty_when_coverage_is_complete(conn):
    await covered_statements(conn, date(2031, 3, 16))
    assert (await run(conn))["bank_gaps"] == []


async def test_partial_bni_export_cannot_extend_cashout_coverage(conn):
    bni = next(e for e in ENTITIES.values() if (e.bank_swift or "")[:8] == "BNINIDJA")
    end = date(2031, 3, 16)
    for entity in ENTITIES.values():
        if entity != bni:
            await conn.execute(
                "INSERT INTO bank_statements (source_format, account_number, period_end)"
                " VALUES ('csv', $1, $2)",
                entity.bank_account_number,
                end,
            )
    partial, _ = parse_and_preview_statement(
        b"Post Date,Value Date,Branch,Journal No.,Description,Debit,Credit,\n"
        b"16/03/31 09.11.12,16/03/31 09.11.12,0004,000101,Sample,.00,500.00,\n"
    )
    await import_statement(conn, partial, uploaded_by="test", source_filename="sample.csv")
    gap = {"company_name": bni.company_name, "data_through": None}
    assert (await run(conn))["bank_gaps"] == [gap]
    await conn.execute(
        "INSERT INTO bank_statements (bank_code, source_format, account_number, period_end)"
        " VALUES ('bni', 'pdf', $1, $2)",
        bni.bank_account_number,
        date(2031, 3, 10),
    )
    assert (await run(conn))["bank_gaps"] == [{**gap, "data_through": "2031-03-10"}]
    page = bni_page(
        [("16/03/2031", "09.11.12", "000101", "Sample", "500.00", "C", "1,500.00")],
        account=bni.bank_account_number,
        beginning="1,000.00",
        total_debit="0.00",
        total_credit="500.00",
    )
    result = await import_statement(
        conn, parse_bni_pages([page]), uploaded_by="test", source_filename="sample.pdf"
    )
    assert result.rows_inserted == 0 and result.rows_duplicate == 1
    assert (await run(conn))["bank_gaps"] == []


async def test_the_reach_is_capped_by_today(conn):
    await covered_statements(conn, date(2031, 3, 5))
    assert (await run(conn, today=date(2031, 3, 5)))["bank_gaps"] == []
    assert len((await run(conn, today=date(2031, 3, 6)))["bank_gaps"]) == len(ENTITIES)
