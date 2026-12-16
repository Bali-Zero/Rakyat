"""The public funnel routes refuse unstorable JSON with 422 instead of failing with 500 (real Postgres).

The unit tests prove the routes never reach the pool; this test proves the boundary is right
where SQL decides: a valid event updates ``step_state.last_event``, every unstorable body is
refused with 422 and leaves the seeded row byte-identical, and a valid touch upserts.
On the untouched code the unstorable bodies reach ``$3::text::jsonb`` / ``::text`` and fail
with 500 (InvalidTextRepresentation / UntranslatableCharacter).
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.database import get_database_pool
from backend.app.routers import analytics, funnel

_SCHEMA_SQL = """
CREATE TYPE funnel_type_enum AS ENUM ('visa', 'kbli', 'tax', 'property', 'home');
CREATE TABLE funnel_sessions (
    session_id              VARCHAR(64) PRIMARY KEY,
    funnel                  funnel_type_enum NOT NULL,
    step_state              JSONB DEFAULT '{}'::jsonb,
    lead_profile            JSONB DEFAULT '{}'::jsonb,
    first_touched_at        TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    last_touched_at         TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    converted_to_client_id  UUID NULL,
    ip_hash                 VARCHAR(64),
    expires_at              TIMESTAMP WITH TIME ZONE DEFAULT (NOW() + INTERVAL '90 days')
);
"""

SESSION_ID = "88888888-8888-4888-8888-888888888888"

# Raw literals a crafted client sends; a JSON encoder would refuse to build them.
UNSTORABLE_EVENT_BODIES = {
    "NaN in a payload value": b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": NaN}}'
    % SESSION_ID.encode(),
    "NUL in a payload value": b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": "a\\u0000b"}}'
    % SESSION_ID.encode(),
    "NUL in a payload key": b'{"session_id": "%s", "event": "kbli_search", "payload": {"a\\u0000b": 1}}'
    % SESSION_ID.encode(),
    "lone surrogate in a payload value": b'{"session_id": "%s", "event": "kbli_search", "payload": {"k": "a\\ud800b"}}'
    % SESSION_ID.encode(),
    "NUL in hostname": b'{"session_id": "%s", "event": "kbli_search", "payload": {}, "hostname": "a\\u0000b"}'
    % SESSION_ID.encode(),
}


def _touch_raw(step_state: bytes | None = None, lead_profile: bytes | None = None) -> bytes:
    body = b'{"session_id": "%s", "funnel": "visa"' % SESSION_ID.encode()
    if step_state is not None:
        body += b', "step_state": ' + step_state
    if lead_profile is not None:
        body += b', "lead_profile": ' + lead_profile
    return body + b"}"


UNSTORABLE_TOUCH_BODIES = {
    "NaN in step_state": _touch_raw(step_state=b'{"k": NaN}'),
    "NUL in a step_state value": _touch_raw(step_state=b'{"k": "a\\u0000b"}'),
    "NUL in a step_state key": _touch_raw(step_state=b'{"a\\u0000b": 1}'),
    "lone surrogate in step_state": _touch_raw(step_state=b'{"k": "a\\ud800b"}'),
    "NaN in lead_profile": _touch_raw(lead_profile=b'{"k": NaN}'),
    "NUL in a lead_profile value": _touch_raw(lead_profile=b'{"k": "a\\u0000b"}'),
}


@pytest_asyncio.fixture
async def pool():
    """A per-test schema on TEST_DATABASE_URL (the one the CI shard provides)."""
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    schema = "funnel_unstorable_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    await admin.execute(f"CREATE SCHEMA {schema}")
    db = None
    try:
        db = await asyncpg.create_pool(
            dsn, min_size=1, max_size=4, server_settings={"search_path": schema}
        )
        await db.execute(_SCHEMA_SQL)
        yield db
    finally:
        if db is not None:
            await db.close()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _row(pool: asyncpg.Pool) -> asyncpg.Record:
    return await pool.fetchrow(
        "SELECT session_id, funnel, step_state::text AS step_state, lead_profile::text AS lead_profile FROM funnel_sessions"
    )


@pytest.mark.asyncio
async def test_unstorable_bodies_get_422_and_leave_the_row_byte_identical(
    pool: asyncpg.Pool,
) -> None:
    app = FastAPI()
    app.include_router(analytics.router)
    app.include_router(funnel.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    await pool.execute(
        "INSERT INTO funnel_sessions (session_id, funnel) VALUES ($1, 'visa')", SESSION_ID
    )
    before = await _row(pool)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for label, raw in UNSTORABLE_EVENT_BODIES.items():
            response = await client.post(
                "/api/analytics/funnel-event",
                content=raw,
                headers={"content-type": "application/json"},
            )
            assert response.status_code == 422, label
            assert await _row(pool) == before, label

        for label, raw in UNSTORABLE_TOUCH_BODIES.items():
            response = await client.post(
                "/api/funnel/session/touch",
                content=raw,
                headers={"content-type": "application/json"},
            )
            assert response.status_code == 422, label
            assert await _row(pool) == before, label


@pytest.mark.asyncio
async def test_a_valid_event_updates_last_event_and_a_valid_touch_upserts(
    pool: asyncpg.Pool,
) -> None:
    app = FastAPI()
    app.include_router(analytics.router)
    app.include_router(funnel.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    await pool.execute(
        "INSERT INTO funnel_sessions (session_id, funnel) VALUES ($1, 'visa')", SESSION_ID
    )

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/analytics/funnel-event",
            content=b'{"session_id": "%s", "event": "kbli_search", "payload": {"query_length": 12}, "hostname": "www.example.test"}'
            % SESSION_ID.encode(),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 200
        assert response.json() == {"ok": True}
        row = await _row(pool)
        assert row["step_state"] is not None
        assert '"last_event": "kbli_search"' in row["step_state"]
        assert '"last_hostname": "www.example.test"' in row["step_state"]

        response = await client.post(
            "/api/funnel/session/touch",
            content=_touch_raw(step_state=b'{"step": 1}'),
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 200
        assert response.json() == {"ok": True}
        row = await _row(pool)
        assert row["funnel"] == "visa"
        assert '"step": 1' in row["step_state"]
        assert row["lead_profile"] == "{}"
