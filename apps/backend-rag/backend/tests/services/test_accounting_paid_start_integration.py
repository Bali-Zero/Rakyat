"""Accounting may start a settled case without recording the receipt twice."""

import asyncio
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import asyncpg
import httpx
import pytest
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting
from backend.services.accounting import reconcile_service as service
from backend.tests.services.test_accounting_confirm_starts_case_integration import (
    WHO,
    _case,
    _confirm,
    _side_rows,
    _state,
)
from backend.tests.services.test_accounting_reconcile_integration import (
    _connect,
    _drop_db,
    _fresh_db,
)


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        await conn.execute("ALTER TABLE invoices ADD COLUMN IF NOT EXISTS client_id INTEGER")
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _settled(db, *, visible=True, start=None):
    pid, iid, tid = await _case(db, "sending_invoice", visible=visible, start=start)
    await db.execute(
        "UPDATE invoices SET client_id=(SELECT client_id FROM practices WHERE id=$1) WHERE id=$2",
        pid,
        iid,
    )
    await _confirm(db, pid, iid, tid, historical=True)
    return pid


async def _money(db):
    return [
        await db.fetch(
            "SELECT payment_status, paid_amount, actual_price FROM practices ORDER BY id"
        ),
        await db.fetch("SELECT * FROM invoices ORDER BY id"),
        await db.fetch("SELECT * FROM weekly_cashout ORDER BY id"),
        await db.fetch("SELECT * FROM bank_transactions ORDER BY id"),
        await db.fetch("SELECT * FROM reconciliation_log ORDER BY id"),
    ]


@pytest.mark.parametrize("visible", [True, False])
async def test_start_without_rebooking(db, visible):
    original = date(2026, 3, 2)
    pid = await _settled(db, visible=visible, start=original)
    before = await _money(db)
    review = await service.paid_start_review(db, pid)
    assert review["practice_id"] == pid and review["invoice_number"] == "INV-S"
    assert await _side_rows(db) == ([], [])
    await service.start_paid_case(db, pid, review["review_key"], WHO)
    assert tuple(await _state(db, pid)) == ("on_process", original, "paid")
    assert await _money(db) == before
    timeline, activity = await _side_rows(db)
    assert len(timeline) == int(visible)
    assert len(activity) == 1
    assert activity[0]["performed_by"] == WHO
    assert activity[0]["changes"]["status"] == "on_process"
    assert await service.paid_start_review(db, pid) is None
    with pytest.raises(service.ReconcileError):
        await service.start_paid_case(db, pid, review["review_key"], WHO)
    assert await _side_rows(db) == (timeline, activity)


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE practices SET payment_status='partial'",
        "UPDATE practices SET status='completed'",
        "UPDATE invoices SET client_id=client_id+1",
        "UPDATE invoices SET amount_idr=amount_idr*2",
        "UPDATE invoices SET amount_idr=0",
        "UPDATE weekly_cashout SET linked_invoice_id=NULL",
        "UPDATE weekly_cashout SET reversed_by_id=id",
        "UPDATE reconciliation_log SET note='undo'",
        "UPDATE practices SET status='waiting_documents'",
    ],
)
async def test_refuse_missing_or_changed_proof(db, change):
    pid = await _settled(db)
    review = await service.paid_start_review(db, pid)
    await db.execute(change)
    assert await service.paid_start_review(db, pid) is None
    with pytest.raises(service.ReconcileError):
        await service.start_paid_case(db, pid, review["review_key"], WHO)
    assert await _side_rows(db) == ([], [])


async def test_paid_flag_and_recorded_amount_alone_are_insufficient(db):
    pid, _, _ = await _case(db, "sending_invoice")
    await db.execute("UPDATE practices SET payment_status='paid', paid_amount=4000000")
    await db.execute("UPDATE invoices SET client_id=1, paid_amount_idr=4000000")
    assert await service.paid_start_review(db, pid) is None


@pytest.mark.parametrize(
    ("amount", "withheld", "can_start"),
    [
        (3_997_100, 0, True),  # A confirmed bank difference in the matcher band.
        (3_800_000, 200_000, True),
        (3_780_000, 200_000, False),  # No second allowance on the net amount.
        (1_000_000, 0, False),
    ],
)
async def test_bank_proof_is_measured_against_the_invoice(db, amount, withheld, can_start):
    pid, iid, tid = await _case(db, "sending_invoice")
    await db.execute(
        "UPDATE invoices SET client_id=(SELECT client_id FROM practices WHERE id=$1),"
        " pph_expected_idr=$2",
        pid,
        withheld,
    )
    await db.execute("UPDATE bank_transactions SET amount_idr=$1", amount)
    await _confirm(db, pid, iid, tid, amount=amount, historical=True)
    assert (await service.paid_start_review(db, pid) is not None) == can_start


async def test_accounting_http_round_trip_with_a_real_settlement(db):
    pid = await _settled(db)
    before = await _money(db)

    @asynccontextmanager
    async def acquire():
        yield db

    app = FastAPI()
    app.include_router(accounting.router)
    app.dependency_overrides[get_database_pool] = lambda: SimpleNamespace(acquire=acquire)
    app.dependency_overrides[get_current_user] = lambda: {"email": WHO, "role": "admin"}
    url = f"/api/crm/accounting/practices/{pid}/start"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(url + "-review")
        assert "no-store" in response.headers["cache-control"]
        body = {"review_key": response.json()["review_key"]}
        assert (await _state(db, pid))["status"] == "sending_invoice"
        with patch.object(accounting, "_invalidate_payment_caches") as refresh:
            assert (await client.post(url, json=body)).json() == {
                "practice_id": pid,
                "status": "on_process",
            }
            assert (await client.post(url, json=body)).status_code == 409
            refresh.assert_awaited_once()
        assert (await client.get(url + "-review")).json() is None
    assert (await _state(db, pid))["status"] == "on_process"
    assert await _money(db) == before


async def test_undo_then_same_reconfirmation_requires_another_review(db):
    pid = await _settled(db)
    tid = await db.fetchval("SELECT id FROM bank_transactions")
    iid = await db.fetchval("SELECT id FROM invoices")
    old = await service.paid_start_review(db, pid)
    await service.undo_confirmation(db, bank_txn_id=tid, undone_by=WHO)
    assert await service.paid_start_review(db, pid) is None
    await _confirm(db, pid, iid, tid, historical=True)
    assert await service.paid_start_review(db, pid)
    with pytest.raises(service.ReconcileError):
        await service.start_paid_case(db, pid, old["review_key"], WHO)
    assert (await _state(db, pid))["status"] == "sending_invoice"


async def test_later_start_of_a_link_without_email(db):
    pid, iid, tid = await _case(db, "sending_invoice")
    await db.execute("UPDATE practices SET payment_status='paid', paid_amount=4000000")
    await db.execute(
        "UPDATE invoices SET client_id=(SELECT client_id FROM practices WHERE id=$1)", pid
    )
    await service.link_recorded(
        db, bank_txn_id=tid, practice_id=pid, invoice_id=iid, linked_by=WHO, send_emails=False
    )
    review = await service.paid_start_review(db, pid)
    assert review
    await service.reopen_transaction(db, bank_txn_id=tid, reopened_by=WHO)
    assert await service.paid_start_review(db, pid) is None
    with pytest.raises(service.ReconcileError):
        await service.start_paid_case(db, pid, review["review_key"], WHO)


async def test_a_failed_audit_rolls_back_the_entire_start(db):
    pid = await _settled(db)
    review = await service.paid_start_review(db, pid)
    await db.execute("ALTER TABLE activity_log ADD CONSTRAINT block_write CHECK (false)")
    with pytest.raises(asyncpg.CheckViolationError):
        await service.start_paid_case(db, pid, review["review_key"], WHO)
    assert tuple(await _state(db, pid)) == ("sending_invoice", None, "paid")
    assert await _side_rows(db) == ([], [])


async def test_stale_review_and_simultaneous_starts(db):
    pid = await _settled(db)
    first = await service.paid_start_review(db, pid)
    await db.execute("UPDATE invoices SET invoice_number='INV-NEW'")
    with pytest.raises(service.ReconcileError):
        await service.start_paid_case(db, pid, first["review_key"], WHO)
    current = await service.paid_start_review(db, pid)
    other = await _connect(await db.fetchval("SELECT current_database()"))
    try:
        results = await asyncio.gather(
            *(service.start_paid_case(c, pid, current["review_key"], WHO) for c in (db, other)),
            return_exceptions=True,
        )
    finally:
        await other.close()
    assert sum(isinstance(r, service.ReconcileError) for r in results) == 1
    assert (await _state(db, pid))["start_date"] == await db.fetchval("SELECT CURRENT_DATE")
    assert [len(rows) for rows in await _side_rows(db)] == [1, 1]
