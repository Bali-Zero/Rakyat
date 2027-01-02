"""A person's request about their own data: who may ask, who receives it, by when, and what each step needs.

Every person here is invented.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport

from backend.app.auth.public_endpoints import PUBLIC_ENDPOINTS
from backend.app.dependencies import get_database_pool
from backend.app.deps.process_access import process_session
from backend.app.routers import portal, privacy_requests
from backend.app.routers.portal import get_current_client
from backend.db.migration_base import split_migration_sql
from backend.middleware.rate_limiter import RateLimitMiddleware
from backend.services.privacy import requests as privacy

WEBSITE = "/api/public/privacy-requests"
PORTAL = "/api/portal/privacy-requests"
KITA = "/api/crm/privacy-requests"
OWNER = {"email": "zero@balizero.com", "role": "Founder"}
DEWI = {"email": "dewi@example.com", "role": "consultant"}
BUDI = {"email": "budi@example.com", "role": "consultant"}
ASK = {
    "kind": "access",
    "name": "Contoh Orang",
    "email": "Orang@Example.com",
    "details": "Which data do you keep about me?",
}
SQL = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "515_privacy_requests.sql"
).read_text(encoding="utf-8")


def _app(pool, *, user: dict | None = None, client_id: int | None = None) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(privacy_requests.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    if user is not None:
        app.dependency_overrides[process_session] = lambda: user
    if client_id is not None:
        app.dependency_overrides[get_current_client] = lambda: {"client_id": client_id}
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _no_db() -> MagicMock:
    return MagicMock(acquire=MagicMock(side_effect=AssertionError("the database was reached")))


# ── the doors ────────────────────────────────────────────────────────────────


def test_only_the_website_post_is_public() -> None:
    def public(path: str, method: str) -> bool:
        return any(e.matches(path, method) for e in PUBLIC_ENDPOINTS)

    assert public(WEBSITE, "POST")
    for path, method in [
        (WEBSITE, "GET"),
        (f"{WEBSITE}/DR-22222222", "POST"),
        (PORTAL, "GET"),
        (PORTAL, "POST"),
        (KITA, "GET"),
        (f"{KITA}/count", "GET"),
        (f"{KITA}/DR-22222222", "PATCH"),
    ]:
        assert not public(path, method), (path, method)
    assert RateLimitMiddleware.EXACT_RATE_LIMITS[WEBSITE] == (10, 60)
    assert RateLimitMiddleware.EXACT_RATE_LIMITS[PORTAL] == (20, 60)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "who",
    [
        *({"role": role} for role in ("client", "partner", "monitoring", "user", "")),
        *(
            {"role": "admin", "auth_method": key}
            for key in ("api_key", "admin_key", "internal_key")
        ),
    ],
    ids=str,
)
async def test_who_is_not_on_the_team_reads_and_changes_nothing(who) -> None:
    async with _app(_no_db(), user={"email": "someone@example.com", **who}) as app:
        assert (await app.get(KITA)).status_code == 403
        assert (await app.get(f"{KITA}/count")).status_code == 403
        step = await app.patch(f"{KITA}/DR-22222222", json={"status": "in_progress"})
        assert step.status_code == 403


@pytest.mark.asyncio
async def test_looking_at_the_portal_as_a_client_cannot_ask_in_their_name(monkeypatch) -> None:
    """The real door of the portal, not a stand-in: a colleague looks as client 42 and posts."""
    monkeypatch.setattr(portal, "_superuser_emails", lambda: frozenset({OWNER["email"]}))
    conn = MagicMock(
        fetchrow=AsyncMock(return_value={"id": 42, "full_name": "Contoh", "email": None}),
        fetchval=AsyncMock(return_value=42),
        execute=AsyncMock(),
    )
    async with _app(_Db(conn, "")) as app:

        @app._transport.app.middleware("http")
        async def signed_in(request, call_next):
            request.state.user = {**OWNER, "user_id": "u-1"}
            return await call_next(request)

        answer = await app.post(f"{PORTAL}?as_client=42", json={"kind": "delete", "details": "All"})
    assert (answer.status_code, answer.json()["detail"]) == (403, portal.VIEW_AS_READ_ONLY_DETAIL)
    assert not any("privacy_requests" in str(call) for call in conn.mock_calls)


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", ["DR-2222%002222", "DR-short", "anything", "DR-22222222x"])
async def test_a_reference_that_cannot_exist_never_reaches_the_database(reference) -> None:
    async with _app(_no_db(), user=DEWI) as app:
        step = await app.patch(f"{KITA}/{reference}", json={"status": "in_progress"})
    assert step.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    [
        {"email": None},
        {"email": None, "phone": "((((((("},
        {"email": "not an address"},
        {"phone": "call me"},
        {"kind": "everything"},
        {"details": "  "},
        {"details": "x" * 4001},
        {"details": "secret\x00text"},
        {"details": "secret\ud800text"},
        {"name": "A"},
        {"language": "de"},
        {"client_id": 1},
        {"assigned_to": "someone@example.com"},
    ],
    ids=str,
)
async def test_a_form_we_cannot_answer_is_refused_without_repeating_it(change) -> None:
    body = json.dumps({**ASK, **change}).encode("ascii")
    async with _app(_no_db()) as app:
        answer = await app.post(WEBSITE, content=body, headers={"content-type": "application/json"})
    assert answer.status_code == 422, answer.text
    assert "secret" not in answer.text and "not an address" not in answer.text


# ── on a real Postgres ───────────────────────────────────────────────────────


def _test_dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    return dsn


class _Db:
    """A pool of one connection, whose work is rolled back at the end."""

    def __init__(self, conn, reader: str) -> None:
        self.conn, self.reader = conn, reader

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return None


FORWARD, ROLLBACK = split_migration_sql(SQL)
TABLES = ("public.privacy_requests", "public.privacy_request_events")


@pytest.fixture
async def db():
    """Migration 515 with a few invented clients and colleagues, on tables with a greedy inherited grant."""
    conn = await asyncpg.connect(_test_dsn())
    outer = conn.transaction()
    await outer.start()
    reader = f"privacy_reader_{uuid.uuid4().hex[:8]}"
    try:
        await conn.execute(ROLLBACK)
        await conn.execute(
            """INSERT INTO team_members (id, name, email, pin_hash, role, active) VALUES
                   ('00000000-0000-4000-8000-000000000001', 'Dewi', 'Dewi@Example.com', 'x', 'Consultant', true),
                   ('00000000-0000-4000-8000-000000000002', 'Budi', 'budi@example.com', 'x', 'Consultant', true),
                   ('00000000-0000-4000-8000-000000000003', 'Gone', 'gone@example.com', 'x', 'Consultant', false),
                   ('00000000-0000-4000-8000-000000000004', 'Guest', 'guest@example.com', 'x', 'client', true);
               INSERT INTO clients (id, full_name, email, phone, assigned_to, deleted_at) VALUES
                   (900001, 'Contoh Orang', ' orang@example.com', '+62 812-0000-0001', 'dewi@example.com', NULL),
                   (900002, 'Contoh Lain', NULL, '+62 812 0000 0002', 'gone@example.com', NULL),
                   (900003, 'Contoh Kembar', NULL, '+62 812 0000 0003', 'dewi@example.com', NULL),
                   (900004, 'Contoh Kembar', NULL, '+62 812 0000 0003', 'budi@example.com', NULL),
                   (900005, 'Contoh Lama', 'old@example.com', NULL, 'dewi@example.com', now()),
                   (900006, 'Contoh Lokal', NULL, '0812-0000-0006', 'dewi@example.com', NULL);"""
        )
        await conn.execute(f"CREATE ROLE {reader}")
        await conn.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO {reader}"
        )
        await conn.execute(FORWARD)
        yield _Db(conn, reader)
    finally:
        await outer.rollback()
        await conn.close()


async def _ask(db, **change) -> dict:
    async with _app(db) as app:
        answer = await app.post(WEBSITE, json={**ASK, **change})
    assert answer.status_code == 201, answer.text
    return answer.json()


async def _step(db, user: dict, reference: str, **step) -> httpx.Response:
    async with _app(db, user=user) as app:
        return await app.patch(f"{KITA}/{reference}", json=step)


async def _seen(db, user: dict, state: str = "open") -> list[dict]:
    async with _app(db, user=user) as app:
        answer = await app.get(KITA, params={"state": state})
    assert answer.headers["cache-control"] == "private, no-store"
    return answer.json()["items"]


@pytest.mark.asyncio
async def test_no_inherited_role_reads_the_requests(db) -> None:
    can = "SELECT has_table_privilege($1, $2, 'SELECT')"
    for table in TABLES:
        assert await db.conn.fetchval(can, db.reader, table) is False
    await db.conn.execute(f"GRANT SELECT ON {TABLES[0]} TO {db.reader}")
    await db.conn.execute(FORWARD)  # a second run passes, and takes back a grant made since
    assert await db.conn.fetchval(can, db.reader, TABLES[0]) is False
    await db.conn.execute(ROLLBACK)
    assert await db.conn.fetchval("SELECT to_regclass($1)", TABLES[0]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE privacy_request_events SET what = 'done'",
        "DELETE FROM privacy_request_events",
        "DELETE FROM privacy_requests",
        "TRUNCATE privacy_requests, privacy_request_events",
    ],
)
async def test_not_even_the_owner_of_the_tables_rewrites_what_happened(db, statement) -> None:
    await _ask(db)
    with pytest.raises(asyncpg.RaiseError, match="is kept"):
        async with db.conn.transaction():
            await db.conn.execute(statement)
    # a client file that goes away leaves the request, without the link
    await db.conn.execute("DELETE FROM clients WHERE id = 900001")
    (row,) = await _seen(db, OWNER)
    assert (row["client_id"], len(row["events"])) == (None, 1)


@pytest.mark.asyncio
async def test_a_flood_never_hides_the_requests_after_it(db, monkeypatch) -> None:
    monkeypatch.setattr(privacy, "PAGE", 2)
    asked = [(await _ask(db))["reference"] for _ in range(5)]
    seen: list[str] = []
    async with _app(db, user=OWNER) as app:
        more = True
        while more:
            page = (await app.get(KITA, params={"offset": len(seen)})).json()
            seen += [r["reference"] for r in page["items"]]
            more = page["more"]
    assert seen == asked


@pytest.mark.asyncio
async def test_a_website_request_gets_a_reference_a_deadline_and_a_person(db, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        made = await _ask(db)
    assert set(made) == {"reference", "kind", "status", "received_at", "due_at"}
    assert made["reference"].startswith("DR-") and len(made["reference"]) == 11
    asked, due = (datetime.fromisoformat(made[k]) for k in ("received_at", "due_at"))
    assert due - asked == timedelta(hours=72)
    assert made["reference"] in caplog.text
    for personal in ("orang", "Contoh", "Which data"):
        assert personal not in caplog.text

    (row,) = await _seen(db, DEWI)
    assert (row["client_id"], row["client_name"]) == (900001, "Contoh Orang")
    assert (row["assigned_to"], row["identity_checked_at"]) == ("dewi@example.com", None)
    assert [(e["actor"], e["what"]) for e in row["events"]] == [("website", "received")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("contact", "client_id", "holder"),
    [
        ({"email": None, "phone": "0812 0000 0001"}, 900001, "dewi@example.com"),
        # the file keeps the number as people write it here, with a 0
        ({"email": None, "phone": "0812-0000-0006"}, 900006, "dewi@example.com"),
        ({"email": None, "phone": "+62 812 0000 0006"}, 900006, "dewi@example.com"),
        # followed by somebody who left the team
        ({"email": None, "phone": "+62 812 0000 0002"}, 900002, "zero@balizero.com"),
        # two clients with the same phone: nobody is guessed
        ({"email": None, "phone": "+62 812 0000 0003"}, None, "zero@balizero.com"),
        ({"email": "old@example.com"}, None, "zero@balizero.com"),
        ({"email": "stranger@example.com"}, None, "zero@balizero.com"),
    ],
)
async def test_a_request_always_has_somebody(db, contact, client_id, holder) -> None:
    known, unknown = await _ask(db, **contact), await _ask(db, email="nobody@example.com")
    assert set(known) == set(unknown)  # the answer does not tell who is a client
    rows = {r["reference"]: r for r in await _seen(db, OWNER)}
    row = rows[known["reference"]]
    assert (row["client_id"], row["assigned_to"]) == (client_id, holder)


@pytest.mark.asyncio
async def test_a_person_of_the_team_sees_only_their_own(db) -> None:
    hers = (await _ask(db))["reference"]
    other = (await _ask(db, email="stranger@example.com"))["reference"]
    assert [r["reference"] for r in await _seen(db, DEWI)] == [hers]
    assert await _seen(db, BUDI) == []
    assert {r["reference"] for r in await _seen(db, OWNER)} == {hers, other}
    assert (await _step(db, BUDI, hers, status="in_progress")).status_code == 404
    await db.conn.execute(
        "UPDATE privacy_requests SET due_at = now() - interval '1 hour' WHERE reference = $1", hers
    )
    for user, counted in ((DEWI, (1, 1)), (BUDI, (0, 0)), (OWNER, (2, 1))):
        async with _app(db, user=user) as app:
            count = (await app.get(f"{KITA}/count")).json()
        assert (count["open"], count["late"]) == counted
    assert [r["reference"] for r in await _seen(db, OWNER)] == [hers, other]  # the late one first


@pytest.mark.asyncio
async def test_a_website_request_is_not_done_before_somebody_checks_who_asked(db) -> None:
    ref = (await _ask(db, kind="copy"))["reference"]
    refused = await _step(db, DEWI, ref, status="done", note="Sent the copy")
    assert (refused.status_code, "who is asking" in refused.json()["detail"]) == (409, True)
    with pytest.raises(asyncpg.CheckViolationError):
        async with db.conn.transaction():
            await db.conn.execute("UPDATE privacy_requests SET status='done', closed_at=now()")

    assert (await _step(db, DEWI, ref, status="in_progress")).json()["status"] == "in_progress"
    assert (await _step(db, DEWI, ref, identity_confirmed=True)).json()["identity_checked_at"]
    assert (await _step(db, DEWI, ref, status="done")).status_code == 409  # what was answered?
    done = (await _step(db, DEWI, ref, status="done", note="Sent the copy")).json()
    assert (done["status"], bool(done["closed_at"])) == ("done", True)
    steps = [(e["actor"], e["what"], e["note"]) for e in done["events"]]
    assert steps == [
        ("website", "received", None),
        ("dewi@example.com", "in_progress", None),
        ("dewi@example.com", "identity_confirmed", None),
        ("dewi@example.com", "done", "Sent the copy"),
    ]
    assert (await _step(db, DEWI, ref, note="One more thing")).status_code == 409
    assert await _seen(db, DEWI) == []
    assert [r["reference"] for r in await _seen(db, DEWI, "closed")] == [ref]


@pytest.mark.asyncio
async def test_a_request_passes_only_to_an_active_person_of_the_team(db) -> None:
    ref = (await _ask(db))["reference"]
    for address in ("gone@example.com", "guest@example.com", "stranger@example.com"):
        assert (await _step(db, DEWI, ref, assigned_to=address)).status_code == 409
    passed = await _step(db, DEWI, ref, assigned_to="Budi@Example.com")
    assert passed.json()["assigned_to"] == "budi@example.com"
    assert await _seen(db, DEWI) == []
    assert [r["reference"] for r in await _seen(db, BUDI)] == [ref]


@pytest.mark.asyncio
async def test_the_portal_login_proves_who_asks(db) -> None:
    from_website = (await _ask(db))["reference"]
    async with _app(db, client_id=900001) as app:
        made = (await app.post(PORTAL, json={"kind": "delete", "details": "My old file"})).json()
        mine = (await app.get(PORTAL)).json()["items"]
        named = await app.post(
            PORTAL, json={"kind": "delete", "details": "My old file", "name": "Someone else"}
        )
    assert named.status_code == 422
    assert [r["reference"] for r in mine] == [made["reference"]]  # not the anonymous one
    assert "assigned_to" not in mine[0] and "details" not in mine[0]
    row = {r["reference"]: r for r in await _seen(db, DEWI)}[made["reference"]]
    assert (row["name"], row["client_id"], row["source"]) == ("Contoh Orang", 900001, "portal")
    assert row["identity_checked_at"] is not None
    assert {from_website, made["reference"]} == {r["reference"] for r in await _seen(db, DEWI)}
    async with _app(db, client_id=900005) as app:
        gone = await app.post(PORTAL, json={"kind": "delete", "details": "My old file"})
    assert gone.status_code == 404
    # asking never touches the client's own data
    kept = "SELECT full_name FROM clients WHERE id = 900001 AND deleted_at IS NULL"
    assert await db.conn.fetchval(kept) == "Contoh Orang"
