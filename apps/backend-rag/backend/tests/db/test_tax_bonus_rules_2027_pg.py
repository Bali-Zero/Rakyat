"""Migration 498: the Tax Team bonus rules of the January 2027 bonus month (real Postgres).

The amount rule and the receipt writer run on the isolated schema of the delivery suite; the migrated
schema is read on the database where `apply-all` has run (`db_tx`). Synthetic data only.
"""

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg
import pytest

from backend.app.services.hr.delivery_bonus import announced_amount, record_delivery_bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.tests.db.test_kita_document_delivery_pg import STAFF, pool  # noqa: F401

pytestmark = pytest.mark.integration

FILE_498 = Path(__file__).resolve().parents[2] / "db/migrations_v2/498_tax_bonus_rules_2027.sql"
FORWARD, ROLLBACK = split_migration_sql(FILE_498.read_text(encoding="utf-8"))
WITA = ZoneInfo("Asia/Makassar")
DECEMBER, JANUARY = date(2026, 12, 31), date(2027, 1, 1)
MONTHLY = "tax_monthly_bundled_350_400"  # 850,000 in the agreed table
OLD_CLIENT, NEW_CLIENT = 501, 502


async def amount(conn, practice_id, code, table_amount, on):
    return await conn.fetchval(
        "SELECT hr_bonus_amount($1, $2, $3, $4)", practice_id, code, table_amount, on
    )


async def seed(conn):
    """Practice 20: a client with a monthly report since 2026. Practice 30: a client first seen in 2027."""
    await conn.execute(
        f"""INSERT INTO practice_types VALUES (10, '{MONTHLY}', 'Monthly', 'tax'),
                                              (11, 'tax_npwp_closing', 'Closing', 'tax');
            INSERT INTO hr_bonus_rates(practice_type_code, is_active, effective_from, amount_idr)
                VALUES ('{MONTHLY}', true, '2026-11-01', 850000), ('tax_npwp_closing', true, '2026-11-01', 1000000);"""
    )
    await conn.executemany(
        """INSERT INTO practices(id, client_id, assigned_to, client_visible, status, payment_status,
                                 practice_type_id, quoted_price, discount_amount, created_at)
           VALUES ($1, $2, $3, false, 'completed', 'paid', $4, $5, $6, $7)""",
        [
            (
                19,
                OLD_CLIENT,
                STAFF["email"],
                10,
                3_430_000,
                None,
                datetime(2026, 11, 23, tzinfo=WITA),
            ),
            (
                20,
                OLD_CLIENT,
                STAFF["email"],
                10,
                3_430_000,
                None,
                datetime(2027, 1, 20, tzinfo=WITA),
            ),
            (
                30,
                NEW_CLIENT,
                STAFF["email"],
                10,
                3_500_000,
                70_000,
                datetime(2027, 1, 1, tzinfo=WITA),
            ),
            (
                31,
                NEW_CLIENT,
                STAFF["email"],
                10,
                6_500_000,
                None,
                datetime(2027, 1, 5, tzinfo=WITA),
            ),
            (32, NEW_CLIENT, STAFF["email"], 10, 0, None, datetime(2027, 1, 5, tzinfo=WITA)),
            (
                40,
                OLD_CLIENT,
                STAFF["email"],
                11,
                6_000_000,
                None,
                datetime(2026, 12, 1, tzinfo=WITA),
            ),
            (50, 503, STAFF["email"], 10, 3_430_000, None, datetime(2026, 12, 31, 23, tzinfo=WITA)),
        ],
    )


def test_the_file_declares_its_dependencies_and_a_rollback() -> None:
    assert extract_dependencies(FILE_498.read_text(encoding="utf-8")) == [398, 407]
    assert FORWARD.strip() and ROLLBACK.strip()


@pytest.mark.asyncio
async def test_the_migrated_schema_has_the_rule_and_the_rollback_removes_it(db_tx) -> None:
    assert await amount(db_tx, None, "tax_npwp_closing", 1_000_000, DECEMBER) == 1_500_000
    await db_tx.execute(ROLLBACK)
    with pytest.raises(asyncpg.UndefinedFunctionError):
        async with db_tx.transaction():
            await amount(db_tx, None, "tax_npwp_closing", 1_000_000, DECEMBER)
    await db_tx.execute(FORWARD)
    assert await amount(db_tx, None, "tax_npwp_closing", 1_000_000, JANUARY) == 1_000_000


def test_the_file_changes_no_rate() -> None:
    # The two new amounts are a later migration, applied once the code that calls the rule is live.
    assert "hr_bonus_rates SET" not in FORWARD and "INSERT INTO hr_bonus_rates" not in FORWARD


@pytest.mark.asyncio
async def test_december_2026_is_paid_as_agreed(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await seed(conn)
        # No fee ceiling, and the two amounts that change keep their December value.
        assert await amount(conn, 20, MONTHLY, 850_000, DECEMBER) == 850_000
        assert await amount(conn, 40, "tax_npwp_closing", 1_000_000, DECEMBER) == 1_500_000
        assert await amount(conn, None, "tax_lkpm_yearly", 400_000, DECEMBER) == 100_000
        assert await amount(conn, None, "visa_c1_tourism", 100_000, DECEMBER) == 100_000


@pytest.mark.asyncio
async def test_from_january_a_monthly_report_is_the_lower_of_the_table_and_a_share_of_the_fee(
    pool,
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await seed(conn)
        # A client with a monthly report before 2027: 20% of 3,430,000.
        assert await amount(conn, 20, MONTHLY, 850_000, JANUARY) == 686_000
        # A client's first monthly practice, opened in 2026 and delivered late, is itself what makes the client
        # an existing one.
        assert await amount(conn, 19, MONTHLY, 850_000, date(2027, 2, 10)) == 686_000
        assert await amount(conn, 50, MONTHLY, 850_000, JANUARY) == 686_000
        # A client acquired from 2027-01-01: 15% of the fee net of discount (3,430,000).
        assert await amount(conn, 30, MONTHLY, 850_000, JANUARY) == 514_500
        # At list price the table amount stands: 15% of 6,500,000 is above it.
        assert await amount(conn, 31, MONTHLY, 850_000, JANUARY) == 850_000
        # Internal work with no fee keeps the table amount.
        assert await amount(conn, 32, MONTHLY, 850_000, JANUARY) == 850_000


@pytest.mark.asyncio
async def test_from_january_nothing_but_a_monthly_report_has_a_ceiling(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await seed(conn)
        assert await amount(conn, 40, "tax_npwp_closing", 1_000_000, JANUARY) == 1_000_000
        assert await amount(conn, None, "tax_lkpm_yearly", 400_000, JANUARY) == 400_000
        assert await amount(conn, 40, "tax_annual_company", 1_000_000, JANUARY) == 1_000_000
        # No rate and a rate of 0 stay what they are.
        assert await amount(conn, 20, MONTHLY, None, JANUARY) is None
        assert await amount(conn, 20, MONTHLY, 0, JANUARY) == 0


@pytest.mark.asyncio
async def test_the_receipt_is_booked_at_the_amount_of_its_bonus_month(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await seed(conn)
        # Delivered in January: the ceiling applies.
        january = await record_delivery_bonus(
            conn, 20, MONTHLY, STAFF["email"], "service_delivered",
            earned_at=datetime(2027, 1, 25, 10, tzinfo=WITA),
        )  # fmt: skip
        assert january["amount_idr"] == 686_000 and january["status"] == "pending"
        # Opened in November, proved on 3 January: the proof window books it in December, at December's amount.
        december = await record_delivery_bonus(
            conn, 19, MONTHLY, STAFF["email"], "service_delivered",
            earned_at=datetime(2027, 1, 3, 10, tzinfo=WITA),
        )  # fmt: skip
        assert december["amount_idr"] == 850_000
        ledger = await conn.fetch(
            "SELECT practice_id, amount_idr FROM hr_bonus_ledger WHERE practice_id IN (19, 20) ORDER BY 1"
        )
        assert [tuple(r.values()) for r in ledger] == [(19, 850_000), (20, 686_000)]


@pytest.mark.asyncio
async def test_the_announced_amount_is_the_one_a_proof_uploaded_now_would_book(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await seed(conn)
        opened = datetime(2026, 11, 23, tzinfo=WITA)
        # On 3 January a practice opened in November still books in December: no ceiling is announced.
        in_window = datetime(2027, 1, 3, 10, tzinfo=WITA)
        assert await announced_amount(conn, 19, MONTHLY, 850_000, opened, in_window) == 850_000
        # On 6 January it books in January.
        after = datetime(2027, 1, 6, 10, tzinfo=WITA)
        assert await announced_amount(conn, 19, MONTHLY, 850_000, opened, after) == 686_000
        assert await announced_amount(conn, 19, MONTHLY, None, opened, after) is None
