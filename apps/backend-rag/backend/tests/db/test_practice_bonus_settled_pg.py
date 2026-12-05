"""A practice a manual bonus already paid (migration 460) records its delivery at 0 and never books a bonus.

The real delivery service on the isolated schema of the delivery suite: the proof upload, the receipt writer and
reader, HR's valuation and the card view. Synthetic data only.
"""

from datetime import date

import pytest
from fastapi import BackgroundTasks

from backend.app.services.hr.delivery_bonus import (
    get_delivery_bonus,
    record_delivery_bonus,
    resolve_delivery_bonus,
)
from backend.services.crm import practice_delivery as service
from backend.tests.db.test_kita_document_delivery_pg import STAFF, final_file, pool  # noqa: F401
from backend.tests.db.test_legacy_proof_earn_pg import events, practice, types, upload, view

EMAIL = STAFF["email"]
PAID_BY = 9  # a completed practice whose ledger row stands for the manual bonus that paid the work


async def settle(conn, pid):
    if not await conn.fetchval("SELECT EXISTS (SELECT 1 FROM practices WHERE id=$1)", PAID_BY):
        await conn.execute(
            "INSERT INTO practices VALUES($1,31,null,$2,true,'completed','paid',1,null,now())",
            PAID_BY,
            EMAIL,
        )
        await conn.execute(
            """INSERT INTO hr_bonus_ledger(practice_id,employee_id,practice_type_code,amount_idr,awarded_at,status)
               VALUES($1,1,'visa_c1_tourism',100000,'2026-11-30 04:00+00','paid')""",
            PAID_BY,
        )
    bonus = await conn.fetchval("SELECT id FROM hr_bonus_ledger WHERE practice_id=$1", PAID_BY)
    await conn.execute(
        "INSERT INTO hr_practice_bonus_settlements(practice_id,bonus_id,reason) VALUES($1,$2,'paid')",
        pid,
        bonus,
    )


async def ledger(conn, pid):
    return await conn.fetchval("SELECT count(*) FROM hr_bonus_ledger WHERE practice_id=$1", pid)


@pytest.mark.asyncio
async def test_a_settled_visa_delivers_records_its_receipt_at_zero_and_books_nothing(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await settle(conn, 7)
        before = await view(conn, 7)
        assert before["bonus_status"] == "settled" and before["bonus_event"] is None
    await service.upload(
        pool, 7, "electronic_visa", STAFF, final_file("electronic-visa"), BackgroundTasks()
    )
    async with pool.acquire() as conn:
        # Delivery itself is unchanged: the practice completes on its proof.
        assert await conn.fetchval("SELECT status FROM practices WHERE id=7") == "completed"
        receipt = await events(conn, 7)
        assert [tuple(r.values()) for r in receipt] == [("electronic_visa_issued", 0, False)]
        assert await ledger(conn, 7) == 0
        assert (await get_delivery_bonus(conn, 7))["status"] == "settled"
        after = await view(conn, 7)
        assert (
            after["bonus_status"] == "settled" and after["bonus_event"] == "electronic_visa_issued"
        )
        # A replay returns the same receipt and still books nothing.
        replay = await record_delivery_bonus(
            conn, 7, "visa_c1_tourism", EMAIL, "electronic_visa_issued", issued_on=date(2026, 1, 28)
        )
        assert replay["status"] == "settled" and replay["amount_idr"] == 0
        assert await ledger(conn, 7) == 0


@pytest.mark.asyncio
async def test_an_unsettled_twin_still_earns_its_bonus(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await settle(conn, 8)  # another practice is settled; 7 is not
        assert await get_delivery_bonus(conn, 7) is None
    await service.upload(
        pool, 7, "electronic_visa", STAFF, final_file("electronic-visa"), BackgroundTasks()
    )
    async with pool.acquire() as conn:
        assert (await get_delivery_bonus(conn, 7))["status"] == "pending"
        assert await ledger(conn, 7) == 1


@pytest.mark.asyncio
async def test_a_settled_legacy_practice_s_proof_records_zero_and_offers_no_bonus_instruction(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await types(conn)
        await practice(conn, 40, 7)  # bridging, completed in November before Final delivery
        await practice(conn, 41, 7)
        await practice(conn, 44, 3)  # a visa whose proof slot carries the bonus instruction
        await practice(conn, 45, 3)
        await settle(conn, 40)
        await settle(conn, 44)
        settled, open_ = await view(conn, 40), await view(conn, 41)
        assert settled["legacy_proof"] and open_["legacy_proof"]
        assert settled["bonus_status"] == "settled" and open_["bonus_status"] is None
        assert (await view(conn, 45))["bonus_instruction"] is not None
        assert (await view(conn, 44))["bonus_instruction"] is None
    await upload(pool, 40, "document_1")
    await upload(pool, 41, "document_1")
    async with pool.acquire() as conn:
        assert [tuple(r.values()) for r in await events(conn, 40)] == [
            ("service_delivered", 0, False)
        ]
        assert await ledger(conn, 40) == 0
        assert [tuple(r.values()) for r in await events(conn, 41)] == [
            ("service_delivered", 100000, False)
        ]
        assert await ledger(conn, 41) == 1


@pytest.mark.asyncio
async def test_a_settlement_wins_over_a_payment_below_price(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await types(conn)
        # An extension paid below its price would forfeit; settled, it records 0 and is not forfeited.
        await practice(conn, 42, 4, total=800000)
        await settle(conn, 42)
    await upload(pool, 42, "document_1")
    async with pool.acquire() as conn:
        assert [tuple(r.values()) for r in await events(conn, 42)] == [
            ("service_delivered", 0, False)
        ]
        assert (await get_delivery_bonus(conn, 42))["status"] == "settled"


@pytest.mark.asyncio
async def test_hr_cannot_value_a_settled_receipt_into_money(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await types(conn)
        await practice(
            conn, 43, 6
        )  # a service whose rate is missing: its receipt awaits HR's valuation
        await conn.execute(
            "DELETE FROM hr_bonus_rates WHERE practice_type_code='other_mutation_passport'"
        )
    await upload(pool, 43, "document_1")
    async with pool.acquire() as conn:
        assert (await get_delivery_bonus(conn, 43))["status"] == "awaiting_rate"
        await settle(conn, 43)
        assert (await get_delivery_bonus(conn, 43))["status"] == "settled"
        with pytest.raises(ValueError, match="manual bonus already paid"):
            async with conn.transaction():
                await resolve_delivery_bonus(conn, 43, 50000, "hr-reviewer", employee_id=1)
        assert await ledger(conn, 43) == 0
