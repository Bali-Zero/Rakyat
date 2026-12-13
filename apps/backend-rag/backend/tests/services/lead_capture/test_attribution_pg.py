"""Exercise the real migration, concurrent claims, analytics and rollback on test Postgres."""

import asyncio
import os
import re
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.database import get_database_pool
from backend.app.routers import funnel, workspace_analytics
from backend.migrations import migration_109_funnel_sessions
from backend.services.lead_capture.attribution import claim_session

_DSN = os.environ.get("TEST_DATABASE_URL", "")
_TARGET = urlparse(_DSN)
pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(
        _TARGET.hostname not in {"localhost", "127.0.0.1"}
        or not re.fullmatch(r"/(?:test|\w+_test)(?:_gw\d+)?", _TARGET.path)
        or bool(_TARGET.query),
        reason="requires an isolated local test database",
    ),
]


@pytest_asyncio.fixture
async def pool():
    schema = f"funnel_{uuid4().hex}"
    admin = await asyncpg.connect(_DSN)
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        async with asyncpg.create_pool(
            _DSN, min_size=1, max_size=4, server_settings={"search_path": schema}
        ) as db:
            await migration_109_funnel_sessions.apply(db)
            await db.execute("""
                CREATE TABLE clients(id int PRIMARY KEY, uuid uuid DEFAULT gen_random_uuid(),
                                     deleted_at timestamptz);
                INSERT INTO clients(id, deleted_at) VALUES (1, NULL), (2, NULL), (3, now());
            """)
            yield db
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def test_first_source_and_login_are_recorded_once(pool):
    app = FastAPI()
    app.include_router(funnel.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[funnel.require_convert_caller] = lambda: {
        "role": "client",
        "client_id": 1,
    }
    sid = str(uuid4())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for slug in ("home", "visa"):
            res = await client.post(
                "/api/funnel/session/touch",
                json={
                    "session_id": sid,
                    "funnel": slug,
                    "step_state": {
                        "first_funnel": "tax",
                        "first_touch": {
                            "utm_source": slug,
                            "utm_medium": "redirect/private",
                            "utm_term": "private",
                        },
                    },
                },
            )
            assert res.status_code == 200
        outcomes = await asyncio.gather(*(claim_session(pool, sid, "1") for _ in range(6)))
        assert sum(v == {"ok": True, "already_linked": False} for v in outcomes) == 1
        assert sum(v == {"ok": True, "already_linked": True} for v in outcomes) == 5
        res = await client.post(
            "/api/funnel/session/convert", json={"session_id": sid, "client_id": "1"}
        )
        assert res.json() == {"ok": True, "already_linked": True}

    assert await claim_session(pool, sid, "2") == {"ok": False}
    rows = await pool.fetch("""
        SELECT a.first_funnel, s.step_state->'first_touch'->>'utm_source' AS source, c.id,
               s.first_touched_at = a.first_touch_at AS aligned
        FROM funnel_attributions a JOIN funnel_sessions s USING(session_id)
        JOIN clients c ON c.uuid=a.client_id AND c.uuid=s.converted_to_client_id
    """)
    assert [tuple(r) for r in rows] == [("home", "home", 1, True)]
    assert "private" not in await pool.fetchval("SELECT step_state::text FROM funnel_sessions")
    view = await workspace_analytics.funnel_view(user={"role": "admin"}, pool=pool)
    assert view["sessions"] == view["conversions"] == [{"funnel": "home", "count": 1}]


async def test_expired_deleted_and_missing_are_not_conversions(pool):
    sid = str(uuid4())
    await pool.execute("INSERT INTO funnel_sessions(session_id,funnel) VALUES($1,'tax')", sid)
    for cid in ("3", "9999", "invalid"):
        assert await claim_session(pool, sid, cid) == {"ok": False}
    await pool.execute("UPDATE funnel_sessions SET last_touched_at=now()+interval '1 second'")
    assert await claim_session(pool, sid, "1") == {"ok": False}
    await pool.execute(
        "UPDATE funnel_sessions SET expires_at=now(),last_touched_at=first_touched_at"
    )
    assert await claim_session(pool, sid, "1") == {"ok": False}
    assert not await pool.fetchval("SELECT count(*) FROM funnel_attributions")
    assert not await pool.fetchval("SELECT count(converted_to_client_id) FROM funnel_sessions")


async def test_failed_event_cannot_leave_a_partial_link(pool):
    sid = str(uuid4())
    target = str(await pool.fetchval("SELECT uuid FROM clients WHERE id=1"))
    await pool.execute("INSERT INTO funnel_sessions(session_id,funnel) VALUES($1,'kbli')", sid)
    await pool.execute("ALTER TABLE funnel_attributions ADD CONSTRAINT deny CHECK (false)")
    with pytest.raises(asyncpg.CheckViolationError):
        await claim_session(pool, sid, target)
    assert not await pool.fetchval("SELECT count(converted_to_client_id) FROM funnel_sessions")
    await pool.execute("ALTER TABLE funnel_attributions DROP CONSTRAINT deny")
    assert await claim_session(pool, sid, target) == {"ok": True, "already_linked": False}
