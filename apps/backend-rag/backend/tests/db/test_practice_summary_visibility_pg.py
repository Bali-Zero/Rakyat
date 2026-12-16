"""The summary route against PostgreSQL: the workspace's assignment policy with real rows.

The unit test of the route proves the visibility check runs before the summary; here the check's
own statement runs on a real connection, so who may read the summary of a practice is decided by
the same rows that decide it for the other staff reads.
"""

from contextlib import asynccontextmanager

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps import process_access
from backend.app.routers import crm_practice_summary

pytestmark = pytest.mark.asyncio

KEYS = {"practice_id", "status", "stage", "turn", "counts", "facts", "filing"}


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest_asyncio.fixture
async def db(db_tx, monkeypatch):
    monkeypatch.setattr(process_access, "OWNER_EMAILS", {"owner@example.test"})
    monkeypatch.setenv(
        "PROCESS_VIEW_GRANTS_JSON",
        '{"book@example.test":"all","lead@example.test":"setup","head@example.test":"tax",'
        '"former@example.test":"setup"}',
    )
    await db_tx.execute("""
        CREATE TEMP TABLE team_members(id int, email text, full_name text, name text, active bool,
            department text, role text, created_at timestamptz default now());
        INSERT INTO team_members VALUES
            (1,'lead@example.test','Lead',NULL,TRUE,'setup','direktur'),
            (2,'head@example.test','Head',NULL,TRUE,'tax','tax supervisor'),
            (3,'book@example.test','Book',NULL,TRUE,'accounting','accounting'),
            (4,'alpha@example.test','Alpha',NULL,TRUE,'setup','consultant'),
            (5,'beta@example.test','Beta',NULL,TRUE,'tax','tax consultant'),
            (6,'former@example.test','Former',NULL,FALSE,'setup','consultant'),
            (7,'service@example.test',NULL,NULL,TRUE,'tax','monitoring');
        CREATE TEMP TABLE clients(id int, full_name text, email text, phone text, assigned_to text);
        INSERT INTO clients VALUES (20,'Fixture','fixture@example.test',NULL,'outsider@example.test');
        CREATE TEMP TABLE practice_types(id int, name text, code text, category text,
            required_documents jsonb);
        INSERT INTO practice_types VALUES (30,'Fixture','fixture','tax','[]');
        CREATE TEMP TABLE client_family_members(id int, client_id int, full_name text,
            relationship text);
        CREATE TEMP TABLE practices(id int, client_id int default 20,
            practice_type_id int default 30, assigned_to text,
            created_by text default 'outsider@example.test', family_member_id int,
            status text default 'waiting_documents', created_at timestamptz default NOW(),
            payment_status text, client_visible boolean, metadata jsonb default '{}');
        INSERT INTO practices(id, assigned_to) VALUES
            (101,'alpha@example.test'),(102,'beta@example.test');
        CREATE TEMP TABLE practice_required_documents(id int, practice_id int, document_type text,
            is_required bool, status text);
        INSERT INTO practice_required_documents VALUES
            (1,102,'passport',TRUE,'pending'),
            (2,101,'passport',TRUE,'pending'),
            (3,101,'photo',TRUE,'uploaded');
        CREATE TEMP TABLE service_card_documents(practice_type_id int, document_type text,
            provider text);
        CREATE TEMP TABLE practice_document_requests(required_document_id int, practice_id int);
        CREATE TEMP TABLE practice_status_log(practice_id int, new_status text,
            changed_at timestamptz);
    """)
    return Pool(db_tx)


def http(db, email, role):
    app = FastAPI()
    app.include_router(crm_practice_summary.router)
    app.dependency_overrides[get_current_user] = lambda: {"email": email, "role": role}
    app.dependency_overrides[get_database_pool] = lambda: db
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize(
    ("caller", "role"),
    [
        ("owner", "admin"),
        ("book", "accounting"),
        ("head", "tax supervisor"),
        ("beta", "tax consultant"),
    ],
)
async def test_who_may_see_the_practice_reads_its_summary(db, caller, role):
    async with http(db, caller + "@example.test", role) as client:
        response = await client.get("/api/crm/practices/102/summary")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == KEYS
    assert body["practice_id"] == 102 and body["status"] == "waiting_documents"
    # One pending slot of its own; the two slots of practice 101 are not counted.
    assert body["counts"] == {"total": 1, "ready": 0, "to_check": 0, "to_send": 1, "to_prepare": 0}
    assert body["turn"] == {
        "who": "client",
        "label": "Client's turn",
        "detail": "1 document missing",
    }
    assert "@" not in response.text


@pytest.mark.parametrize(
    ("caller", "role"),
    [
        ("alpha", "consultant"),  # a consultant, on someone else's practice
        ("lead", "direktur"),  # a delegate of another department
        ("outsider", "admin"),  # its creator and the client's lead, not its assignee
        ("former", "consultant"),  # a member who left
        ("service", "monitoring"),
        ("head", "client"),
    ],
)
async def test_who_may_not_see_the_practice_gets_the_answer_of_a_missing_one(db, caller, role):
    async with http(db, caller + "@example.test", role) as client:
        hidden = await client.get("/api/crm/practices/102/summary")
        missing = await client.get("/api/crm/practices/999/summary")
    assert hidden.status_code == 404, hidden.text
    assert hidden.json()["detail"] == "Practice not found"
    assert (missing.status_code, missing.json()["detail"]) == (404, "Practice not found")


async def test_a_consultant_reads_the_summary_of_their_own_practice_only(db):
    async with http(db, "alpha@example.test", "consultant") as client:
        own = await client.get("/api/crm/practices/101/summary")
        other = await client.get("/api/crm/practices/102/summary")
    assert own.status_code == 200, own.text
    assert own.json()["counts"] == {
        "total": 2,
        "ready": 1,
        "to_check": 1,
        "to_send": 1,
        "to_prepare": 0,
    }
    # In Documents a missing client document comes before our check (the approved screen).
    assert own.json()["turn"]["who"] == "client"
    assert other.status_code == 404
