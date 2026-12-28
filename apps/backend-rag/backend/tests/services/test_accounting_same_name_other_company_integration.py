"""A transfer's panel offers another company's invoice of the same payer first (real PostgreSQL).

The reconcile stubs plus migrations 238, 239, 355 and 363 (the pattern of
test_accounting_one_company_integration.py); skipped when no database is reachable. Every value is
invented. The route lists the invoice at the top, and the writer still refuses it until the
accountant's explicit word (other_company) is given.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from unittest.mock import patch

import pytest
from fastapi import BackgroundTasks

from backend.app.routers import accounting as accounting_module
from backend.services.accounting.reconcile_service import ReconcileError, confirm_payment
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.tests.services.test_accounting_reconcile_integration import _drop_db, _fresh_db

WHO = "accountant@example.test"
OTHER_KEY = next(k for k in ENTITIES if k != DEFAULT_ENTITY_KEY)
PAYER_LINE = "TRF FR Ana Putri 12345678901"


class _Pool:
    """The one connection of the test, handed out the way the app's pool hands out its own."""

    def __init__(self, conn) -> None:
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


@pytest.fixture
async def db():
    conn, dbname, user = await _fresh_db()
    try:
        yield conn
    finally:
        await _drop_db(conn, dbname, user)


async def _invoice(
    conn, *, issuer: str | None, number: str, client: str = "Ana Putri"
) -> tuple[int, int]:
    cid = await conn.fetchval("INSERT INTO clients (full_name) VALUES ($1) RETURNING id", client)
    pid = await conn.fetchval(
        "INSERT INTO practices (client_id, payment_status) VALUES ($1, 'unpaid') RETURNING id", cid
    )
    iid = await conn.fetchval(
        "INSERT INTO invoices (practice_id, invoice_number, amount_idr, issuer_entity_key, generated_at)"
        " VALUES ($1, $2, 4000000, $3, $4) RETURNING id",
        pid,
        number,
        issuer,
        date(2026, 11, 10),
    )
    return pid, iid


async def test_the_other_companys_invoice_of_the_payer_comes_first_and_needs_the_word(db) -> None:
    own_pid, own_iid = await _invoice(db, issuer=None, number="INV-000000-00010")
    other_pid, other_iid = await _invoice(db, issuer=OTHER_KEY, number="INV-000000-00011")
    sid = await db.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        ENTITIES[DEFAULT_ENTITY_KEY].bank_account_number,
    )
    txid = await db.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " VALUES ($1, $2, $3, 4000000, 'credit') RETURNING id",
        sid,
        date(2026, 11, 17),
        PAYER_LINE,
    )

    with patch.object(accounting_module, "_require_accounting_access"):
        body = await accounting_module.match_candidates(
            txid, BackgroundTasks(), db_pool=_Pool(db), current_user={"id": "acct-admin"}
        )
    rows = body["candidates"]
    assert [c["invoice_id"] for c in rows] == [other_iid, own_iid]
    assert rows[0]["other_company"] is True
    assert rows[0]["issuer_company_name"] == ENTITIES[OTHER_KEY].company_name
    assert rows[0]["receiver_company_name"] == ENTITIES[DEFAULT_ENTITY_KEY].company_name
    assert "other_company" not in rows[1]

    def confirm(**options):
        return confirm_payment(
            db,
            bank_txn_id=txid,
            practice_id=other_pid,
            invoice_id=other_iid,
            amount_applied_idr=4_000_000,
            new_status="paid",
            confirmed_by=WHO,
            movement_date=date(2026, 11, 17),
            **options,
        )

    with pytest.raises(ReconcileError, match="issued by another company"):
        await confirm(other_company=False)
    assert (
        await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id=$1", txid)
        == "unmatched"
    )
    await confirm(other_company=True)
    assert (
        await db.fetchval("SELECT reconciled_status FROM bank_transactions WHERE id=$1", txid)
        == "matched"
    )
    assert (
        await db.fetchval("SELECT payment_status FROM practices WHERE id=$1", other_pid) == "paid"
    )
    assert (
        await db.fetchval("SELECT payment_status FROM practices WHERE id=$1", own_pid) == "unpaid"
    )


async def test_a_payer_the_bank_cut_is_not_taken_for_another_clients_whole_name(db) -> None:
    # CIMB cuts the name at 14 characters: "I MADE SUDARMA" may be "I Made Sudarmawan".
    own_pid, own_iid = await _invoice(db, issuer=None, number="INV-000000-00020")
    _, other_iid = await _invoice(
        db, issuer=OTHER_KEY, number="INV-000000-00021", client="I Made Sudarma"
    )
    sid = await db.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        ENTITIES[DEFAULT_ENTITY_KEY].bank_account_number,
    )
    txid = await db.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " VALUES ($1, $2, $3, 4000000, 'credit') RETURNING id",
        sid,
        date(2026, 11, 17),
        "20261104CENAIDJA010O0000000001 BFS FR CENAIDJA UN I MADE SUDARMA",
    )
    with patch.object(accounting_module, "_require_accounting_access"):
        body = await accounting_module.match_candidates(
            txid, BackgroundTasks(), db_pool=_Pool(db), current_user={"id": "acct-admin"}
        )
    assert [c["invoice_id"] for c in body["candidates"]] == [own_iid]
    assert not any(c.get("other_company") for c in body["candidates"])
    assert other_iid not in [c["invoice_id"] for c in body["candidates"]]


async def test_a_mandiri_payer_cut_at_31_is_not_taken_for_another_clients_whole_name(db) -> None:
    whole = "AGUS SETIAWAN PUTRA WIDODO SARI"  # 31 characters: Bank Mandiri cuts there
    own_pid, own_iid = await _invoice(db, issuer=None, number="INV-000000-00030")
    _, other_iid = await _invoice(db, issuer=OTHER_KEY, number="INV-000000-00031", client=whole)
    sid = await db.fetchval(
        "INSERT INTO bank_statements (source_format, account_number) VALUES ('csv', $1) RETURNING id",
        ENTITIES[DEFAULT_ENTITY_KEY].bank_account_number,
    )
    txid = await db.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, description, amount_idr, direction)"
        " VALUES ($1, $2, $3, 4000000, 'credit') RETURNING id",
        sid,
        date(2026, 11, 17),
        f"20261118CENAIDJA010O0200000001 CENAIDJA/{whole} 770000000099102",
    )
    with patch.object(accounting_module, "_require_accounting_access"):
        body = await accounting_module.match_candidates(
            txid, BackgroundTasks(), db_pool=_Pool(db), current_user={"id": "acct-admin"}
        )
    assert [c["invoice_id"] for c in body["candidates"]] == [own_iid]
    assert other_iid not in [c["invoice_id"] for c in body["candidates"]]
