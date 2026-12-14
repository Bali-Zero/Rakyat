"""Paid markers with no booked amount are a read-only review, never a collection list."""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import asyncpg
import httpx
import pytest
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting_proofs as routes

URL = "/api/crm/accounting/paid-invoice-review"
NOTICES = "/api/crm/accounting/in-process-payment-review"
DDL = """
CREATE TEMP TABLE invoices (id int PRIMARY KEY, practice_id int, client_id int, invoice_number text,
  amount_idr numeric, paid_amount_idr numeric, paid_date timestamptz, created_at timestamptz, pph_expected_idr numeric);
CREATE TEMP TABLE practices (id int PRIMARY KEY, client_id int, status text,
  payment_status text, paid_amount numeric);
CREATE TEMP TABLE bank_transactions (direction text, matched_invoice_id int, matched_practice_id int);
CREATE TEMP TABLE weekly_cashout (direction text, linked_practice_id int, linked_invoice_id int, reversed_by_id int);
CREATE TEMP TABLE payment_proofs (link_invoice_id int);
CREATE TEMP TABLE email_send_log (practice_id int, email_type text, status text, sent_at timestamptz);
INSERT INTO practices SELECT n, n, 'sending_invoice', 'paid', 0 FROM generate_series(1,12) AS n;
INSERT INTO invoices SELECT id, id, client_id, 'EX-'||id, 61000, 0, NULL, '2026-02-01 22:00Z', NULL FROM practices;
UPDATE invoices SET paid_amount_idr=NULL WHERE id=1;
UPDATE practices SET paid_amount=NULL WHERE id=1;
UPDATE practices SET status='completed' WHERE id=3;
UPDATE practices SET status='cancelled' WHERE id=4;
UPDATE practices SET status='on_process' WHERE id=5;
UPDATE practices SET payment_status='unpaid' WHERE id=6;
UPDATE practices SET payment_status='partial' WHERE id=7;
UPDATE practices SET paid_amount=1000 WHERE id=8;
UPDATE invoices SET paid_amount_idr=1000 WHERE id=9;
UPDATE invoices SET paid_date=now() WHERE id=10;
UPDATE invoices SET client_id=19 WHERE id=11;
UPDATE invoices SET pph_expected_idr=amount_idr WHERE id=12;
INSERT INTO payment_proofs VALUES (1),(1),(3);
INSERT INTO bank_transactions VALUES ('credit',NULL,1),('debit',2,2);
INSERT INTO weekly_cashout VALUES ('in',1,NULL,NULL),('in',NULL,2,3);
INSERT INTO email_send_log VALUES
 (1,'payment_client','sent','2026-02-02 22:00Z'),(1,'payment_client','sent','2026-02-03 23:00Z'),
 (1,'payment_team','sent','2026-02-03 12:00Z'),(2,'payment_client','failed','2026-02-03 00:00Z'),
 (2,'invoice_client','sent','2026-02-03 00:00Z'),(3,'payment_team','sent','2026-02-03 00:00Z');
ALTER TABLE invoices ADD COLUMN payment_method text, ADD COLUMN payment_reference text;
ALTER TABLE email_send_log ADD COLUMN client_id int, ADD COLUMN provider text;
CREATE TEMP TABLE reconciliation_log (practice_id int, invoice_ids jsonb);
"""

IN_PROGRESS = """
INSERT INTO practices SELECT n, n, 'on_process', 'paid', NULL FROM generate_series(20,45) AS n;
INSERT INTO invoices (id, practice_id, client_id, invoice_number, amount_idr, created_at)
SELECT n+100, n, n, 'EX-'||n, 120000, '2026-02-01 22:00Z' FROM generate_series(20,45) AS n;
INSERT INTO email_send_log
SELECT id, 'payment_client', 'sent', '2026-02-01 22:01Z', client_id, 'brevo' FROM practices WHERE id>=20;
UPDATE practices SET paid_amount=0 WHERE id=22;
UPDATE invoices SET paid_amount_idr=0 WHERE practice_id=22;
UPDATE email_send_log SET email_type='payment_team' WHERE practice_id=21;
INSERT INTO email_send_log VALUES
 (20,'payment_client','sent','2026-02-02 23:00Z',20,'brevo'),
 (20,'payment_team','sent','2026-02-01 21:59Z',20,'zoho'),
 (22,'payment_team','sent','2026-02-02 12:00Z',22,'zoho');
UPDATE email_send_log SET sent_at='2026-02-01 21:59Z' WHERE practice_id=23;
UPDATE email_send_log SET sent_at=NULL WHERE practice_id=24;
UPDATE email_send_log SET status='failed' WHERE practice_id=25;
UPDATE email_send_log SET email_type='invoice_client' WHERE practice_id=26;
UPDATE email_send_log SET client_id=20 WHERE practice_id=27;
UPDATE email_send_log SET provider='skipped' WHERE practice_id=28;
UPDATE invoices SET payment_method='cash' WHERE practice_id=29;
UPDATE invoices SET payment_reference='ref' WHERE practice_id=30;
INSERT INTO payment_proofs VALUES (131);
INSERT INTO bank_transactions VALUES ('credit',132,NULL),('credit',NULL,33),('debit',120,20);
INSERT INTO weekly_cashout VALUES ('in',NULL,134,NULL),('in',35,NULL,NULL),('in',20,NULL,1);
INSERT INTO reconciliation_log VALUES (36,NULL),(NULL,'[137]'),(NULL,'["138"]');
UPDATE practices SET payment_status='partial' WHERE id=39;
UPDATE practices SET status='completed' WHERE id=40;
UPDATE practices SET paid_amount=1 WHERE id=41;
UPDATE invoices SET paid_date=now() WHERE practice_id=42;
UPDATE invoices SET paid_amount_idr=1 WHERE practice_id=43;
UPDATE invoices SET pph_expected_idr=amount_idr WHERE practice_id=44;
UPDATE invoices SET client_id=20 WHERE practice_id=45;
"""


def client(pool, role):
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "test@example.invalid",
        "role": role,
    }
    app.dependency_overrides[get_database_pool] = lambda: pool
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", [URL, NOTICES])
async def test_consultant_refused_before_any_read(path):
    async with client(object(), "consultant") as api:
        assert (await api.get(path)).status_code == 403


@pytest.mark.asyncio
async def test_mixed_cases_on_disposable_postgres():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    db = await asyncpg.connect(dsn)

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield db

    try:
        await db.execute(DDL)
        async with client(Pool(), "admin") as api:
            response = await api.get(URL)
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
            a, b = response.json()
            assert a == {
                "invoice_id": 1,
                "practice_id": 1,
                "number": "EX-1",
                "issued": "2026-02-02",
                "gross": 61000,
                "client_notice": "2026-02-04",
                "team_notice": "2026-02-03",
                "has_proof": True,
                "has_credit": True,
                "has_cashbook": True,
            }
            assert b["invoice_id"] == 2
            assert b["client_notice"] is None and b["team_notice"] is None
            assert not b["has_proof"] and not b["has_credit"] and not b["has_cashbook"]
            await db.execute(IN_PROGRESS)
            notices = await api.get(NOTICES)
            assert notices.status_code == 200
            assert "no-store" in notices.headers["cache-control"]
            assert [
                (r["invoice_id"], r["practice_id"], r["client_notice"], r["team_notice"])
                for r in notices.json()
            ] == [
                (120, 20, "2026-02-03", None),
                (121, 21, None, "2026-02-02"),
                (122, 22, "2026-02-02", "2026-02-02"),
            ]
            assert (await api.get(URL)).json() == [a, b]
            await db.execute("UPDATE practices SET status='completed' WHERE id BETWEEN 20 AND 22")
            assert (await api.get(NOTICES)).json() == []
            await db.execute("UPDATE practices SET paid_amount=61000 WHERE id IN (1,2)")
            assert (await api.get(URL)).json() == []
    finally:
        await db.close()
