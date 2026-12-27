"""Exercise the real migration, concurrent claims, analytics and rollback on test Postgres."""

import asyncio
import os
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app import main_api
from backend.app.deps.database import get_database_pool
from backend.app.routers import funnel, workspace_analytics
from backend.migrations import migration_109_funnel_sessions
from backend.services.lead_capture.attribution import claim_session, purge_old_sessions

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


async def _visit(pool, days: float, funnel: str = "visa") -> str:
    """A visit of `days` ago, with the expiry that the table itself gives, touched again today."""
    sid = str(uuid4())
    await pool.execute(
        """INSERT INTO funnel_sessions(session_id, funnel, step_state, first_touched_at, expires_at)
           VALUES ($1, $2::text::funnel_type_enum, jsonb_build_object('first_funnel', $2::text), now() - $3::float8 * interval '1 day',
                   now() + (90 - $3::float8) * interval '1 day')""",
        sid,
        funnel,
        float(days),
    )
    return sid


async def _visits(pool) -> set[str]:
    return {r["session_id"] for r in await pool.fetch("SELECT session_id FROM funnel_sessions")}


async def test_the_table_gives_every_visit_ninety_days(pool):
    await pool.execute("INSERT INTO funnel_sessions(session_id,funnel) VALUES($1,'tax')", "a" * 36)
    days = "SELECT extract(epoch FROM expires_at - first_touched_at) / 86400 FROM funnel_sessions"
    assert round(float(await pool.fetchval(days)), 3) == 90


async def test_a_visit_goes_at_ninety_days_at_the_latest_and_not_before_the_last_one(pool):
    old = [await _visit(pool, days) for days in (400, 90, 89.1)]
    young = [await _visit(pool, days) for days in (88.9, 30, 0)]
    assert await purge_old_sessions(pool, limit=2) == 2
    assert await purge_old_sessions(pool, limit=2) == 1
    assert await _visits(pool) == set(young) and not set(old) & set(young)
    assert await purge_old_sessions(pool, limit=2) == 0


async def test_the_link_with_a_client_outlives_the_visit_and_counts_once(pool):
    sid = await _visit(pool, 88)
    assert await claim_session(pool, sid, "1") == {"ok": True, "already_linked": False}
    await pool.execute("UPDATE funnel_sessions SET expires_at = now()")
    assert await purge_old_sessions(pool) == 1
    assert await pool.fetchval("SELECT count(*) FROM funnel_attributions") == 1

    # the same browser comes back: a new visit with the same id, and the same client signs in
    await pool.execute("INSERT INTO funnel_sessions(session_id,funnel) VALUES($1,'tax')", sid)
    assert await claim_session(pool, sid, "1") == {"ok": True, "already_linked": True}
    assert await claim_session(pool, sid, "2") == {"ok": False}
    assert await pool.fetchval("SELECT count(*) FROM funnel_attributions") == 1


async def test_the_screen_counts_visits_and_conversions_of_the_same_days(pool):
    recent, late, old = [await _visit(pool, days) for days in (10, 89.5, 95)]
    client = await pool.fetchval("SELECT uuid FROM clients WHERE id=1")
    for sid, days in ((recent, 10), (late, 89.5), (old, 95)):
        await pool.execute(
            """INSERT INTO funnel_attributions(session_id, client_id, first_funnel, first_touch_at)
               VALUES ($1, $2, 'visa', now() - $3::float8 * interval '1 day')""",
            sid,
            client,
            float(days),
        )
    # before the purge of the hour and after it
    for gone in (2, 0):
        view = await workspace_analytics.funnel_view(user={"role": "admin"}, pool=pool)
        assert view["sessions"] == view["conversions"] == [{"funnel": "visa", "count": 1}]
        assert await purge_old_sessions(pool) == gone


async def test_the_hourly_turn_deletes_old_visits_even_when_the_other_purge_fails(
    pool, monkeypatch, caplog
):
    for _ in range(5):
        await _visit(pool, 91)
    young = await _visit(pool, 1)
    failing = AsyncMock(side_effect=RuntimeError("private detail"))
    monkeypatch.setattr(
        "backend.services.lead_capture.repository.LeadIntentRepository.purge_expired", failing
    )
    monkeypatch.setattr(main_api, "_LEAD_INTENTS_PURGE_LIMIT", 2)
    monkeypatch.setattr(
        main_api.asyncio, "sleep", AsyncMock(side_effect=[None, asyncio.CancelledError])
    )
    with pytest.raises(asyncio.CancelledError):
        await main_api._run_lead_intents_purge_scheduler(
            SimpleNamespace(state=SimpleNamespace(db_pool=pool))
        )
    assert await _visits(pool) == {young}
    assert "lead-intents purge tick failed: RuntimeError" in caplog.text
    assert "private detail" not in caplog.text
