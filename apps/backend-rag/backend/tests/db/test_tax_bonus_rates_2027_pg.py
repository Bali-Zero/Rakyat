"""Migration 499: the two Tax Team bonus amounts of the January 2027 bonus month (real Postgres).

`db_tx` is a rolled-back transaction on a database where `apply-all` has run; the receipt writer runs on the
isolated schema of the delivery suite. Synthetic data only.
"""

from datetime import date, datetime
from pathlib import Path

import asyncpg
import pytest

from backend.app.services.hr.delivery_bonus import record_delivery_bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.tests.db.test_tax_bonus_rules_2027_pg import STAFF, WITA, pool, seed  # noqa: F401

pytestmark = pytest.mark.integration

FILE_499 = Path(__file__).resolve().parents[2] / "db/migrations_v2/499_tax_bonus_rates_2027.sql"
FORWARD, ROLLBACK = split_migration_sql(FILE_499.read_text(encoding="utf-8"))
RATES = {"tax_npwp_closing": 1_000_000, "tax_lkpm_yearly": 400_000}
DECEMBER = {"tax_npwp_closing": 1_500_000, "tax_lkpm_yearly": 100_000}


async def rates(conn: asyncpg.Connection) -> dict[str, int]:
    rows = await conn.fetch(
        "SELECT practice_type_code, amount_idr FROM hr_bonus_rates"
        " WHERE practice_type_code = ANY($1::text[]) AND is_active",
        list(RATES),
    )
    return {r["practice_type_code"]: int(r["amount_idr"]) for r in rows}


def test_the_file_declares_its_dependency_and_a_rollback() -> None:
    assert extract_dependencies(FILE_499.read_text(encoding="utf-8")) == [498]
    assert FORWARD.strip() and ROLLBACK.strip()


@pytest.mark.asyncio
async def test_the_two_rates_are_as_ruled_and_december_keeps_its_amounts(db_tx) -> None:
    assert await rates(db_tx) == RATES
    for code, table_amount in RATES.items():
        paid = "SELECT hr_bonus_amount(NULL, $1, $2, $3)"
        assert await db_tx.fetchval(paid, code, table_amount, date(2026, 12, 31)) == DECEMBER[code]
        assert await db_tx.fetchval(paid, code, table_amount, date(2027, 1, 1)) == table_amount


@pytest.mark.asyncio
async def test_the_postcondition_refuses_a_rate_that_is_not_as_ruled(db_tx) -> None:
    forward = FORWARD.replace("SET amount_idr = 1000000", "SET amount_idr = 1000001")
    assert forward != FORWARD
    with pytest.raises(asyncpg.RaiseError, match="migration 499"):
        async with db_tx.transaction():
            await db_tx.execute(forward)


@pytest.mark.asyncio
async def test_the_rollback_restores_december_s_table_and_a_second_forward_the_ruled_one(
    db_tx,
) -> None:
    await db_tx.execute(ROLLBACK)
    assert await rates(db_tx) == DECEMBER
    await db_tx.execute(FORWARD)
    assert await rates(db_tx) == RATES


@pytest.mark.asyncio
async def test_a_december_proof_keeps_december_s_amount_on_the_new_table(pool) -> None:  # noqa: F811
    """The receipt writer on the isolated delivery schema, with the table already at the January amounts."""
    async with pool.acquire() as conn:
        await seed(
            conn
        )  # tax_npwp_closing at 1,000,000; practice 40 is a closing opened on 1 December
        await conn.execute(
            """INSERT INTO practice_types VALUES (12, 'tax_lkpm_yearly', 'LKPM yearly', 'tax');
               INSERT INTO hr_bonus_rates(practice_type_code, is_active, effective_from, amount_idr)
                   VALUES ('tax_lkpm_yearly', true, '2026-11-01', 400000);"""
        )
        await conn.executemany(
            """INSERT INTO practices(id, client_id, assigned_to, client_visible, status, payment_status,
                                     practice_type_id, quoted_price, discount_amount, created_at)
               VALUES ($1, 501, $2, false, 'completed', 'paid', $3, 4000000, NULL, $4)""",
            [
                (41, STAFF["email"], 11, datetime(2026, 12, 5, tzinfo=WITA)),
                (42, STAFF["email"], 12, datetime(2026, 12, 5, tzinfo=WITA)),
                (43, STAFF["email"], 12, datetime(2027, 1, 8, tzinfo=WITA)),
            ],
        )
        proofs = [
            (40, "tax_npwp_closing", datetime(2026, 12, 20, 10, tzinfo=WITA), 1_500_000),
            (41, "tax_npwp_closing", datetime(2027, 1, 10, 10, tzinfo=WITA), 1_000_000),
            # Proved on 4 January for a practice opened in December: booked in December.
            (42, "tax_lkpm_yearly", datetime(2027, 1, 4, 10, tzinfo=WITA), 100_000),
            (43, "tax_lkpm_yearly", datetime(2027, 1, 20, 10, tzinfo=WITA), 400_000),
        ]
        for practice_id, code, earned_at, expected in proofs:
            receipt = await record_delivery_bonus(
                conn, practice_id, code, STAFF["email"], "service_delivered", earned_at=earned_at
            )
            assert receipt["amount_idr"] == expected, practice_id
