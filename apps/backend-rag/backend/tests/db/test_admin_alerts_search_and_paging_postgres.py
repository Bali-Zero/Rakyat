"""Real-Postgres tests: GET /alerts reaches every alert, by search and by page.

The staff page used to read the latest 50 alerts of the dashboard and filter
those; a client outside them was "not found". `/alerts` now searches on the
server (literal text, case-insensitive), orders by time then id so that rows
written in the same instant page without loss or repeat, and counts the rows
it can reach.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.modules.notifications import admin_router
from backend.migrations.migration_071_notification_alerts import UPGRADE_SQL

pytestmark = pytest.mark.integration

ADMIN = {"email": "admin@example.com", "role": "admin"}


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    def acquire(self) -> Any:
        conn = self._conn

        class _Ctx:
            async def __aenter__(self_inner):
                return conn

            async def __aexit__(self_inner, *exc):
                return False

        return _Ctx()


@pytest_asyncio.fixture
async def conn(db_tx: asyncpg.Connection) -> asyncpg.Connection:
    # A no-op where the schema already has the table (CI); a bare cluster gets the columns used here.
    await db_tx.execute(
        "CREATE TABLE IF NOT EXISTS clients (id serial PRIMARY KEY, full_name text, email text)"
    )
    await db_tx.execute(UPGRADE_SQL)
    return db_tx


async def _client(conn: asyncpg.Connection, name: str, email: str | None) -> int:
    row = await conn.fetchrow(
        "INSERT INTO clients (full_name, email) VALUES ($1, $2) RETURNING id", name, email
    )
    return row["id"]


async def _alert(
    conn: asyncpg.Connection,
    client_id: int,
    *,
    subject: str = "s",
    alert_type: str = "visa_warning",
    status: str = "sent",
    created: datetime | None = None,
) -> int:
    created = created or datetime.now(timezone.utc) - timedelta(minutes=1)
    row = await conn.fetchrow(
        """
        INSERT INTO notification_alerts
            (client_id, alert_type, status, message, email_subject, email_body, created_at)
        VALUES ($1, $2, $3, 'm', $4, '<p>b</p>', $5)
        RETURNING id
        """,
        client_id,
        alert_type,
        status,
        subject,
        created,
    )
    return row["id"]


async def _get(conn: asyncpg.Connection, user: dict = ADMIN, **params: Any) -> httpx.Response:
    """GET /alerts through the real route, on the test connection's own loop."""
    app = FastAPI()
    app.include_router(admin_router.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: _Pool(conn)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get("/api/admin/notifications/alerts", params=params)


async def _list(conn: asyncpg.Connection, **params: Any) -> dict:
    resp = await _get(conn, **params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _ids(body: dict) -> list[int]:
    return [a["id"] for a in body["alerts"]]


@pytest.mark.asyncio
async def test_search_finds_name_email_and_subject_case_insensitively(conn) -> None:
    a = await _client(conn, "Zxq Alpha", "alpha-zxq@example.com")
    b = await _client(conn, "Plain Beta", "beta-mail@example.com")
    c = await _client(conn, "Plain Gamma", None)
    ia = await _alert(conn, a, subject="one")
    ib = await _alert(conn, b, subject="two")
    ic = await _alert(conn, c, subject="Renewal NOTICE qqz")

    assert _ids(await _list(conn, search="zXQ aLPHA")) == [ia]
    assert _ids(await _list(conn, search="BETA-MAIL@example")) == [ib]
    body = await _list(conn, search="notice QQZ")
    assert _ids(body) == [ic]
    assert body["total"] == 1
    assert body["alerts"][0]["client_email"] is None


@pytest.mark.asyncio
async def test_blank_search_is_no_filter_and_is_stripped(conn) -> None:
    a = await _client(conn, "Zxq Alpha", "a@example.com")
    b = await _client(conn, "Plain Beta", "b@example.com")
    ia = await _alert(conn, a)
    ib = await _alert(conn, b)

    assert sorted(_ids(await _list(conn, search="   "))) == sorted([ia, ib])
    assert _ids(await _list(conn, search="  zxq  ")) == [ia]


@pytest.mark.asyncio
async def test_a_search_over_100_characters_is_refused(conn) -> None:
    resp = await _get(conn, search="x" * 101)
    assert resp.status_code == 422
    assert (await _get(conn, search=" " + "x" * 100 + " ")).status_code == 200


@pytest.mark.asyncio
async def test_a_nul_character_is_refused_not_an_error(conn) -> None:
    """PostgreSQL cannot hold it in text: without the check the query fails."""
    for text in ("\x00", "Aa\x00Bb"):
        assert (await _get(conn, search=text)).status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "needle,literal,decoy",
    [
        ("%", "Rate 100% Fixture", "Rate 100 Fixture"),
        ("_", "Aa_Bb Fixture", "AaXBb Fixture"),
        ("\\", "Aa\\Bb Fixture", "AaBb Fixture"),
    ],
)
async def test_percent_underscore_and_backslash_are_literal(
    conn, needle: str, literal: str, decoy: str
) -> None:
    cid = await _client(conn, "Plain Delta", "d@example.com")
    hit = await _alert(conn, cid, subject=literal)
    await _alert(conn, await _client(conn, "Plain Eps", "e@example.com"), subject=decoy)

    body = await _list(conn, search=needle)

    assert _ids(body) == [hit]
    assert body["total"] == 1


@pytest.mark.asyncio
async def test_150_rows_with_the_same_time_page_without_loss_or_repeat(conn) -> None:
    same = datetime.now(timezone.utc) - timedelta(hours=1)
    expected = []
    for i in range(150):
        cid = await _client(conn, f"Paged Client {i}", f"paged-{i}@example.com")
        expected.append(await _alert(conn, cid, created=same))

    seen: list[int] = []
    offset = 0
    while True:
        body = await _list(conn, search="paged client", limit=40, offset=offset)
        assert body["total"] == 150
        seen += _ids(body)
        if not body["has_more"]:
            break
        offset += 40

    assert len(seen) == 150
    assert len(set(seen)) == 150
    assert seen == sorted(expected, reverse=True)


@pytest.mark.asyncio
async def test_page_boundary_survives_delivery_deletion_and_insertions(conn) -> None:
    same = datetime.now(timezone.utc).replace(microsecond=123456) - timedelta(hours=1)
    ids = []
    for i in range(5):
        cid = await _client(conn, f"Seek Fixture {i}", None)
        ids.append(await _alert(conn, cid, created=same, status="pending"))
    # Higher id, but older by one microsecond. Both parts of the key matter.
    older = await _alert(
        conn,
        await _client(conn, "Seek Fixture Old", None),
        created=same - timedelta(microseconds=1),
        status="pending",
    )
    filters = {"limit": 2, "search": "seek fixture", "status": "pending"}
    first = await _list(conn, **filters)
    assert _ids(first) == [ids[4], ids[3]]
    assert first["total"] == 6 and first["has_more"]
    await conn.execute("UPDATE notification_alerts SET status='sent' WHERE id=$1", ids[4])
    await conn.execute("DELETE FROM notification_alerts WHERE id=$1", ids[3])
    newer = await _alert(
        conn, await _client(conn, "Seek Fixture New", None), created=same, status="pending"
    )
    await _alert(
        conn,
        await _client(conn, "Different Filter", None),
        created=same - timedelta(microseconds=1),
        status="pending",
    )

    async def after(body: dict) -> dict:
        end = body["alerts"][-1]
        return await _list(
            conn, before_created_at=end["created_at"], before_id=end["id"], **filters
        )

    second = await after(first)
    assert _ids(second) == [ids[2], ids[1]]
    assert second["total"] == 5 and second["has_more"]
    last = await after(second)
    assert _ids(last) == [ids[0], older]
    assert last["total"] == 5 and not last["has_more"]
    empty = await after(last)
    assert _ids(empty) == [] and empty["total"] == 5 and not empty["has_more"]
    assert _ids(await _list(conn, **filters)) == [newer, ids[2]]


@pytest.mark.asyncio
async def test_total_is_the_number_of_rows_the_list_can_reach(conn) -> None:
    ok = await _client(conn, "Reach Client", "reach@example.com")
    await _alert(conn, ok)
    # The count joins clients as the list does, so the two agree.
    body = await _list(conn)
    assert body["total"] == len(body["alerts"])
    paged = await _list(conn, limit=1)
    assert paged["total"] == len(
        await conn.fetch(
            "SELECT na.id FROM notification_alerts na JOIN clients c ON c.id = na.client_id"
            " WHERE na.created_at > NOW() - INTERVAL '30 days'"
        )
    )


@pytest.mark.asyncio
async def test_filters_combine(conn) -> None:
    a = await _client(conn, "Combo Alpha", "combo-a@example.com")
    b = await _client(conn, "Combo Beta", "combo-b@example.com")
    now = datetime.now(timezone.utc)
    hit = await _alert(conn, a, status="failed", alert_type="visa_critical")
    # Each decoy fails only one condition. Use different dates for the same
    # client and type to respect the daily uniqueness constraint.
    await _alert(
        conn, a, status="sent", alert_type="visa_critical", created=now - timedelta(days=2)
    )
    await _alert(conn, a, status="failed", alert_type="passport_warning")
    await _alert(conn, b, status="failed", alert_type="visa_critical")
    earlier = await _alert(
        conn, a, status="failed", alert_type="visa_critical", created=now - timedelta(days=3)
    )
    await _alert(
        conn, a, status="failed", alert_type="visa_critical", created=now - timedelta(days=8)
    )

    filters = {
        "status": "failed",
        "alert_type": "visa_critical",
        "client_id": a,
        "days": 7,
        "limit": 1,
    }
    first = await _list(conn, search="combo", **filters)
    second = await _list(conn, search="combo", offset=1, **filters)
    assert _ids(first) == [hit]
    assert _ids(second) == [earlier]
    assert first["total"] == second["total"] == 2
    assert first["has_more"] is True
    assert second["has_more"] is False
    assert (await _list(conn, search="beta", **filters))["total"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("client_id", [0, -1])
async def test_invalid_client_id_never_broadens_the_list(conn, client_id: int) -> None:
    assert (await _get(conn, client_id=client_id)).status_code == 422


@pytest.mark.asyncio
async def test_the_list_no_longer_carries_the_mail_body(conn) -> None:
    cid = await _client(conn, "Body Client", "body@example.com")
    await _alert(conn, cid)
    body = await _list(conn)
    assert body["alerts"]
    assert all("email_body" not in a for a in body["alerts"])


@pytest.mark.asyncio
async def test_a_non_admin_is_refused(conn) -> None:
    resp = await _get(conn, {"email": "staff@example.com", "role": "staff"}, search="x")
    assert resp.status_code == 403
