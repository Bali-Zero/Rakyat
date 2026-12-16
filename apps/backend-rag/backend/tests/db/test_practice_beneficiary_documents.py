"""Company payments remain invoice-level evidence for a reviewed beneficiary."""

import asyncio
import os
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
from fastapi import HTTPException

from backend.db.migration_base import split_migration_sql
from backend.services.accounting.matcher import confirmed_company, statement_sender
from backend.services.accounting.practice_payer import corporate_payments
from backend.services.crm.practice_supporting_documents import (
    available,
    link_personal_document,
    personal_documents,
    withdraw_link,
)


def test_sender_must_be_in_the_statement_header():
    assert (
        statement_sender("ATM Prima TRF FR EXAMPLE HOLDINGS 00000000 BANK TEST")
        == "EXAMPLE HOLDINGS"
    )
    assert not statement_sender("memo ATM Prima TRF FR EXAMPLE HOLDINGS 00000000 BANK TEST")
    assert not statement_sender("ATM Prima wrong TRF FR EXAMPLE HOLDINGS 00000000 BANK TEST")
    assert confirmed_company("EXAMPLE HOLDINGS", ["PT. Example Holdings"])
    assert not confirmed_company("CV EXAMPLE HOLDINGS", ["PT Example Holdings"])
    assert not confirmed_company("EXAMPLE", ["PT Example Holdings"])
    assert not confirmed_company("EXAMPLE", ["PT Example"])
    assert confirmed_company("PT EXAMPLE", ["PT Example"])
    assert not confirmed_company("EXAMPLE HOLDINGS", ["PT Example Holdings", "CV Example Holdings"])


@pytest.mark.asyncio
async def test_link_exact_reviewed_file_without_changing_billing_or_workflow():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires disposable local PostgreSQL")
    schema = "permit_support_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    pool = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        pool = await asyncpg.create_pool(
            dsn, server_settings={"search_path": schema}, min_size=1, max_size=3
        )
        await pool.execute("""
            CREATE TABLE clients(id int PRIMARY KEY,full_name text,deleted_at timestamptz,client_type text);
            CREATE TABLE documents(id int PRIMARY KEY,client_id int,file_name text,file_id text,deleted_at timestamptz,
              is_archived bool,status text,family_member_id int,document_category text);
            CREATE TABLE practices(id int PRIMARY KEY,status text,payment_status text,documents jsonb);
            INSERT INTO practices VALUES(3,'on_process','partial','{"invoice":{"ref":"TEST"}}');
            INSERT INTO clients VALUES(2,'TEST HOLDER',NULL,'individual'),(9,'OTHER HOLDER',NULL,'individual');
            INSERT INTO documents VALUES(4,2,'Permit','private-file',NULL,FALSE,'received',NULL,'immigration');
        """)
        migration = (
            Path(__file__).parents[2] / "db/migrations_v2/455_practice_beneficiary_documents.sql"
        )
        forward, rollback = split_migration_sql(migration.read_text())
        assert rollback
        await pool.execute(forward)
        await pool.execute(rollback)
        assert not await available(pool)
        await pool.execute(forward)
        assert await available(pool)

        async def attach(client_id):
            async with pool.acquire() as conn:
                await link_personal_document(conn, 3, client_id, 4, "synthetic reviewer")

        with pytest.raises(HTTPException) as refused:
            await attach(9)
        assert refused.value.status_code == 409
        await asyncio.gather(attach(2), attach(2))
        assert await pool.fetchval("SELECT count(*) FROM practice_beneficiary_documents") == 1
        with pytest.raises(asyncpg.RaiseError, match="Reviewed document links exist"):
            await pool.execute(rollback)
        (linked,) = await personal_documents(pool, 3)
        assert (linked["document_id"], linked["client_id"]) == (4, 2)
        before = await pool.fetchrow(
            "SELECT status,payment_status,documents->'invoice'->>'ref' FROM practices"
        )
        assert tuple(before) == ("on_process", "partial", "TEST")
        await pool.execute("UPDATE documents SET client_id=9")
        assert not await personal_documents(pool, 3)
        with pytest.raises(HTTPException):
            await attach(9)
        await pool.execute("UPDATE documents SET client_id=2,file_id='other-file'")
        assert not await personal_documents(pool, 3)
        with pytest.raises(HTTPException):
            await attach(2)
        await pool.execute("UPDATE documents SET file_id='private-file'")
        assert len(await personal_documents(pool, 3)) == 1
        await pool.execute("UPDATE clients SET client_type='company' WHERE id=2")
        assert not await personal_documents(pool, 3)
        await pool.execute("UPDATE clients SET client_type='individual' WHERE id=2")
        await withdraw_link(pool, 3, 4, "test admin")
        await withdraw_link(pool, 3, 4, "later caller")
        assert not await personal_documents(pool, 3)
        assert (
            await pool.fetchval("SELECT withdrawn_by FROM practice_beneficiary_documents")
            == "test admin"
        )
        with pytest.raises(HTTPException):
            await attach(2)
    finally:
        if pool:
            await pool.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest.mark.asyncio
async def test_company_payment_requires_a_live_unambiguous_invoice_allocation():
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires disposable local PostgreSQL")
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("""
            CREATE TEMP TABLE bank_statements(id int);
            CREATE TEMP TABLE clients(id int, full_name text, client_type text);
            CREATE TEMP TABLE companies(id int, company_name text);
            CREATE TEMP TABLE practices(id int, invoice_company_id int, client_id int);
            CREATE TEMP TABLE invoices(id int,practice_id int,client_id int,invoice_number text);
            CREATE TEMP TABLE bank_transactions(id int,statement_id int,txn_date date,description text,direction text,amount_idr bigint);
            CREATE TEMP TABLE reconciliation_log(id int,bank_txn_id int,practice_id int,invoice_ids jsonb,amount_applied_idr bigint,reversal_of_id int,note text);
            INSERT INTO clients VALUES(1,'PT EXAMPLE HOLDINGS','individual');
            INSERT INTO practices VALUES(2,NULL,1);
            INSERT INTO bank_statements VALUES(1);
            INSERT INTO invoices VALUES(3,2,1,'INV-TEST');
            INSERT INTO bank_transactions VALUES(4,1,'2025-01-02','ATM Prima   TRF FR EXAMPLE HOLDINGS 000000000 BANK TEST','credit',110);
            INSERT INTO reconciliation_log VALUES(5,4,2,'[3]',90,NULL,NULL);
        """)
        case = {"id": 2, "client_id": 1, "client_name": "PT EXAMPLE HOLDINGS"}
        assert not await corporate_payments(conn, case, set())
        assert not await corporate_payments(conn, case, {1})
        (payment,) = await corporate_payments(conn, case, {6})
        assert payment == {
            "confirmation_id": 5,
            "payer_name": "EXAMPLE HOLDINGS",
            "invoice_number": "INV-TEST",
            "amount_idr": 90,
            "txn_date": date(2025, 1, 2),
        }
        await conn.execute("UPDATE reconciliation_log SET invoice_ids='[3,7]'")
        assert not await corporate_payments(conn, case, {6})
        await conn.execute(
            "UPDATE reconciliation_log SET invoice_ids='[3]'; INSERT INTO reconciliation_log (id,reversal_of_id) VALUES (8,5)"
        )
        assert not await corporate_payments(conn, case, {6})
    finally:
        await conn.close()
