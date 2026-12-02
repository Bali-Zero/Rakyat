"""Agent margin read side: the owner's rule on the BZ rows that carry the agent's marker.

Real PostgreSQL. All names are placeholders; the weeks sit in 2031 so they never meet real data.
"""

from contextlib import asynccontextmanager
from datetime import date

import pytest

from backend.migrations.migration_098a_owner_weekly_cashout import UP_SQL
from backend.services.hr.owner_cashout.repository import get_agent_margin
from backend.tests.services.test_accounting_lights_actions_integration import (
    db,  # noqa: F401  (pytest fixture)
)

pytestmark = [pytest.mark.integration]

MARKER = "(AGENT)"
W1, W2, W3 = date(2031, 3, 3), date(2031, 3, 10), date(2031, 3, 17)
FAR = date(2030, 1, 7)  # outside any window below


class OnePool:
    """The one connection of a scratch database, shaped like the pool the repository takes."""

    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.fixture
async def pool(db):  # noqa: F811
    conn, _ = db  # a scratch database with the accounting tables the bank side reads
    await conn.execute(UP_SQL)
    return OnePool(conn)


async def seed(pool, week: date, rows: list[dict]) -> None:
    async with pool.acquire() as c:
        wid = await c.fetchval(
            "INSERT INTO owner_weekly_cashout_weeks (week_start) VALUES ($1) RETURNING id", week
        )
        for i, r in enumerate(rows, start=1):
            await c.execute(
                """INSERT INTO owner_weekly_cashout_rows
                   (week_id, entity, row_index, client_name, process, pnbp_idr, urgent_idr,
                    rptka_imta_idr, total_income_idr, margin_bs_idr, margin_bz_idr)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)""",
                wid,
                r.get("entity", "BZ"),
                i,
                r["name"],
                r.get("process", "Visa X"),
                r.get("pnbp", 0),
                r.get("urgent", 0),
                r.get("rptka", 0),
                r.get("income", 0),
                r.get("bs", 0),
                r.get("sheet", 0),
            )


async def margin(pool, frm=W1, to=W3, marker=MARKER):
    return await get_agent_margin(pool, marker=marker, label="Agent", date_from=frm, date_to=to)


async def test_totals_and_margin_are_exact_week_by_week_newest_first(pool):
    await seed(
        pool,
        W1,
        [
            {
                "name": "CLIENT A (AGENT)",
                "income": 10_000_000,
                "pnbp": 3_000_000,
                "urgent": 500_000,
                "rptka": 200_000,
                "bs": 1_000_000,
                "sheet": 5_300_000,
            },
            {
                "name": "CLIENT B (agent)",
                "income": 4_000_000,
                "pnbp": 1_000_000,
                "bs": 600_000,
                "sheet": 2_400_000,
            },
        ],
    )
    await seed(
        pool,
        W2,
        [
            {"name": "CLIENT C (AGENT)", "income": 2_000_000, "pnbp": 500_000, "sheet": 1_500_000},
        ],
    )
    out = await margin(pool)
    assert out["label"] == "Agent"
    assert [w["week_start"] for w in out["weeks"]] == [W2, W1]
    first = out["weeks"][1]
    assert [r["client_name"] for r in first["rows"]] == ["CLIENT A", "CLIENT B"]  # marker removed
    assert first["rows"][0]["margin_idr"] == 10_000_000 - 3_000_000 - 500_000 - 200_000 - 1_000_000
    assert first["totals"] == {
        "count": 2,
        "total_income_idr": 14_000_000,
        "pnbp_idr": 4_000_000,
        "urgent_idr": 500_000,
        "rptka_imta_idr": 200_000,
        "margin_bs_idr": 1_600_000,
        "margin_idr": 7_700_000,
    }
    assert out["totals"]["count"] == 3
    assert out["totals"]["margin_idr"] == 7_700_000 + 1_500_000
    assert out["totals"]["total_income_idr"] == 16_000_000


async def test_only_bz_rows_of_the_marker_inside_the_dates(pool):
    await seed(
        pool,
        W1,
        [
            {"name": "CLIENT A (AGENT)", "income": 1_000_000},
            {"name": "CLIENT A (AGENT)", "income": 9_000_000, "entity": "BS"},
            {"name": "CLIENT Z (OTHER)", "income": 8_000_000},
        ],
    )
    await seed(pool, FAR, [{"name": "CLIENT OLD (AGENT)", "income": 7_000_000}])
    out = await margin(pool)
    assert out["totals"]["count"] == 1 and out["totals"]["total_income_idr"] == 1_000_000


@pytest.mark.parametrize(
    ("income", "pnbp", "bs", "sheet", "negative", "differs"),
    [
        (1_000_000, 1_200_000, 0, -200_000, True, False),  # below zero, sheet agrees
        (1_000_000, 1_000_000, 0, 0, False, False),  # exactly zero is not negative
        (1_000_000, 200_000, 0, 700_000, False, True),  # the sheet says 700k, numbers give 800k
        (1_000_000, 200_000, 0, 800_000, False, False),  # agrees
    ],
)
async def test_negative_and_sheet_flags(pool, income, pnbp, bs, sheet, negative, differs):
    await seed(
        pool,
        W1,
        [{"name": "CLIENT A (AGENT)", "income": income, "pnbp": pnbp, "bs": bs, "sheet": sheet}],
    )
    row = (await margin(pool))["weeks"][0]["rows"][0]
    assert row["negative_margin"] is negative
    assert row["sheet_differs"] is differs
    assert row["sheet_margin_idr"] == sheet


async def test_unusual_pnbp_is_judged_against_the_agents_own_history_of_the_same_service(pool):
    usual = {"process": "Visa 2 Years", "pnbp": 1_000_000}
    await seed(
        pool,
        W1,
        [
            {"name": "CLIENT A (AGENT)", **usual},
            {"name": "CLIENT B (AGENT)", **usual},
            {"name": "CLIENT C (AGENT)", **usual},
            {
                "name": "CLIENT D (AGENT)",
                "process": "visa 2 year - urgent",
                "pnbp": 1_500_000,
            },  # same service
            {"name": "CLIENT E (AGENT)", "process": "Other Service", "pnbp": 5},  # one row only
            {"name": "CLIENT F (AGENT)", "process": "Pair", "pnbp": 1},
            {"name": "CLIENT G (AGENT)", "process": "Pair", "pnbp": 2},  # two rows: no judgement
        ],
    )
    rows = {r["client_name"]: r for r in (await margin(pool))["weeks"][0]["rows"]}
    for name in "ABC":
        assert rows[f"CLIENT {name}"]["pnbp_unusual"] is False
        assert rows[f"CLIENT {name}"]["usual_pnbp_idr"] == 1_000_000
    assert rows["CLIENT D"]["pnbp_unusual"] is True
    assert rows["CLIENT D"]["usual_pnbp_idr"] == 1_000_000
    for name in "EFG":
        assert rows[f"CLIENT {name}"]["pnbp_unusual"] is False
        assert rows[f"CLIENT {name}"]["usual_pnbp_idr"] is None


async def test_the_history_window_reaches_26_weeks_back_from_date_to_but_shows_only_the_period(
    pool,
):
    old = date(2030, 12, 30)  # inside the 26 weeks before W3 (2031-03-17)
    await seed(
        pool,
        old,
        [
            {"name": f"CLIENT H{i} (AGENT)", "process": "Visa 1", "pnbp": 2_000_000}
            for i in range(3)
        ],
    )
    await seed(pool, W3, [{"name": "CLIENT A (AGENT)", "process": "Visa 1", "pnbp": 3_000_000}])
    out = await margin(pool, frm=W3, to=W3)
    assert out["totals"]["count"] == 1  # the history is not shown
    row = out["weeks"][0]["rows"][0]
    assert row["pnbp_unusual"] is True and row["usual_pnbp_idr"] == 2_000_000


async def test_a_pnbp_tie_takes_the_smaller_amount(pool):
    await seed(
        pool,
        W1,
        [
            {"name": "CLIENT A (AGENT)", "process": "Visa 3", "pnbp": 900},
            {"name": "CLIENT B (AGENT)", "process": "Visa 3", "pnbp": 100},
            {"name": "CLIENT C (AGENT)", "process": "Visa 3", "pnbp": 100},
            {"name": "CLIENT D (AGENT)", "process": "Visa 3", "pnbp": 900},
        ],
    )
    assert (await margin(pool))["weeks"][0]["rows"][0]["usual_pnbp_idr"] == 100


@pytest.mark.parametrize(
    ("marker", "matching", "not_matching"),
    [
        ("(A_ENT)", "CLIENT A (A_ENT)", "CLIENT B (AXENT)"),  # underscore is a literal
        ("(A%)", "CLIENT A (A%)", "CLIENT B (AGENT)"),  # percent is a literal
        ("(A\\)", "CLIENT A (A\\)", "CLIENT B (A)"),  # backslash is a literal
    ],
)
async def test_the_marker_is_matched_literally(pool, marker, matching, not_matching):
    await seed(pool, W1, [{"name": matching, "income": 1}, {"name": not_matching, "income": 1}])
    out = await margin(pool, marker=marker)
    assert out["totals"]["count"] == 1
    assert out["weeks"][0]["rows"][0]["client_name"] == "CLIENT A"
