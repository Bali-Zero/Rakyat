"""The read-only invoice panel uses a real, isolated, synthetic database."""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import asyncpg
import httpx
import pytest
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting_proofs as routes

RESOURCE = "/api/crm/accounting/invoice-evidence"
DDL = """
CREATE TEMP TABLE client_family_members (id int PRIMARY KEY, client_id int);
INSERT INTO client_family_members VALUES (9,7),(10,7);
CREATE TEMP TABLE invoices (id int PRIMARY KEY, practice_id int, client_id int, invoice_number text,
    amount_idr numeric, created_at timestamptz, pph_expected_idr numeric, issuer_entity_key text);
CREATE TEMP TABLE practices (id int PRIMARY KEY, client_id int, family_member_id int,
    status text, payment_status text);
CREATE TEMP TABLE reconciliation_log (id int PRIMARY KEY, practice_id int, reversal_of_id int,
    confirmed_at timestamptz, note text);
CREATE TEMP TABLE invoice_payment_reminders (invoice_id int PRIMARY KEY, reminded_at timestamptz);
CREATE TEMP TABLE payment_proofs (id int PRIMARY KEY, link_invoice_id int, posted_at timestamptz,
    file_mime text);
CREATE TEMP TABLE bank_statements (account_number text, period_start date, period_end date);
INSERT INTO practices VALUES
    (1,7,9,'sending_invoice','paid'), (2,7,10,'sending_invoice','partial'),
    (3,8,11,'sending_invoice','unpaid'), (4,7,9,'cancelled','unpaid'),
    (5,7,9,'completed','paid'), (6,7,9,'sending_invoice','unpaid');
INSERT INTO invoices
SELECT id, id, client_id, 'EX-'||id, 50000, '2025-08-01 20:00Z', 1000, NULL FROM practices;
INSERT INTO invoice_payment_reminders VALUES(1, '2025-08-04 18:00Z');
INSERT INTO reconciliation_log VALUES
    (1,1,NULL,'2025-08-01 15:00Z',NULL), (2,1,NULL,'2025-08-02 15:00Z',NULL),
    (3,NULL,2,'2025-08-03 18:00Z','undo'), (4,2,NULL,'2025-08-05 15:00Z',NULL),
    (5,1,NULL,'2025-08-06 15:00Z','link');
INSERT INTO payment_proofs VALUES
    (1,1,'2025-08-01 20:00Z','application/pdf'), (2,2,now(),'image/png');
"""


@pytest.mark.asyncio
async def test_non_admin_cannot_read_evidence():
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "staff@example.invalid",
        "role": "consultant",
    }
    app.dependency_overrides[get_database_pool] = object
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        assert (await c.get(f"{RESOURCE}/1")).status_code == 403


@pytest.mark.asyncio
async def test_real_panel_read_only():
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
        app = FastAPI()
        app.include_router(routes.router)
        app.dependency_overrides[get_current_user] = lambda: {
            "email": "admin@example.invalid",
            "role": "admin",
        }
        app.dependency_overrides[get_database_pool] = Pool
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            assert (await c.get(f"{RESOURCE}/99")).status_code == 404
            assert (await c.get(f"{RESOURCE}/0")).status_code == 422
            response = await c.get(f"{RESOURCE}/1")
            assert response.status_code == 200
            assert "no-store" in response.headers["cache-control"]
            data = response.json()
            assert data["issued"] == "2025-08-02"
            assert data["reminded"] == "2025-08-05"
            assert data["withholding"] == 1000
            assert data["paid_waiting"] is True
            assert data["confirmations"] == 2
            assert data["undone"] == 1
            assert data["last_undo"] == "2025-08-04"
            assert data["proofs"] == [{"id": 1, "pdf": True, "day": "2025-08-02"}]
            assert {i["number"]: i["holder"] for i in data["related"]} == {
                "EX-2": "different",
                "EX-6": "same",
            }
            assert data["bank"]["last_day"] is None
            assert data["more"] is False
            assert all(i["gross"] == 50000 for i in data["related"])
            await db.execute("UPDATE invoices SET client_id=8 WHERE id=1")
            conflict = (await c.get(f"{RESOURCE}/1")).json()
            assert conflict["related"] == [] and conflict["owner_conflict"] is True
    finally:
        await db.close()
