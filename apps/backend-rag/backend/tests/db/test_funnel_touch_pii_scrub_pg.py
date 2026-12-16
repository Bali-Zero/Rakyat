"""Session/touch PII scrub keeps the readers' data identical (real Postgres).

Posts the exact P3 shape the site sends today through the real route, then reads the row
back the way the readers do: `claim_session` (attribution) and the workspace analytics
funnel counts. The first_touch tags — including the date-like campaign label
"2026-12-16-launch", which matches the phone pattern — must reach both readers unchanged,
and a lead_profile carrying an address must land in the table as "[redacted]".
"""

import json
import os
import re
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.database import get_database_pool as get_database_pool_dep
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

# P3, exactly as packages/core/auth/session-bridge.ts builds it on a first touch.
P3 = {
    "session_id": str(uuid4()),
    "funnel": "visa",
    "step_state": {
        "first_touch": {
            "utm_source": "newsletter",
            "utm_medium": "email",
            "utm_campaign": "2026-12-16-launch",
            "referrer_host": "m.example.test",
        }
    },
}


@pytest_asyncio.fixture
async def pool():
    schema = f"funnel_touch_scrub_{uuid4().hex}"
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
                INSERT INTO clients(id, deleted_at) VALUES (1, NULL);
            """)
            yield db
    finally:
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


async def _app(pool: asyncpg.Pool) -> FastAPI:
    app = FastAPI()
    app.include_router(funnel.router)
    app.include_router(workspace_analytics.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_database_pool_dep] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: {"role": "admin"}
    return app


async def test_the_readers_see_the_first_touch_tags_and_the_guilty_profile_is_redacted(
    pool: asyncpg.Pool,
) -> None:
    app = await _app(pool)
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.post("/api/funnel/session/touch", json=P3)
        assert response.status_code == 200
        assert response.json() == {"ok": True}

        # A guilty post on the same session: the address must land redacted.
        guilty = {
            "session_id": P3["session_id"],
            "funnel": "visa",
            "lead_profile": {"email": "jane.doe@example.test"},
        }
        response = await client.post("/api/funnel/session/touch", json=guilty)
        assert response.status_code == 200

        # The workspace analytics funnel counts read step_state->>'first_funnel'.
        response = await client.get("/api/workspace/analytics/funnel")
        assert response.status_code == 200
        body = response.json()
        assert {"funnel": "visa", "count": 1} in body["sessions"]
        assert body["conversions"] == []

    row = await pool.fetchrow(
        "SELECT step_state, lead_profile FROM funnel_sessions WHERE session_id = $1",
        P3["session_id"],
    )
    step_state = json.loads(row["step_state"])
    lead_profile = json.loads(row["lead_profile"])
    assert step_state["first_funnel"] == "visa"
    assert step_state["first_touch"]["utm_campaign"] == "2026-12-16-launch"
    assert step_state["first_touch"]["utm_source"] == "newsletter"
    assert lead_profile == {"email": "[redacted]"}

    # claim_session reads step_state ? 'first_funnel' and copies it to the attribution row.
    claimed = await claim_session(pool, P3["session_id"], "1")
    assert claimed == {"ok": True, "already_linked": False}
    attribution = await pool.fetchrow("SELECT * FROM funnel_attributions")
    assert attribution["first_funnel"] == "visa"
    assert attribution["client_id"] is not None

    # And the workspace conversions bucket now counts the attributed first funnel.
    app = await _app(pool)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/workspace/analytics/funnel")
        assert response.status_code == 200
        assert {"funnel": "visa", "count": 1} in response.json()["conversions"]
