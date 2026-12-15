"""GET /api/crm/clients/{client_id}/summary interaction detail scope on real PostgreSQL (Q15).

Uses transaction-scoped temporary tables (rolled back by ``db_tx``) and the canonical
asyncpg JSONB codec so ``extracted_entities`` / ``action_items`` round-trip as real JSONB.
All identities and rows are synthetic.
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio

from backend.app.routers.crm_clients import get_client_summary
from backend.app.utils import client_pools
from backend.core.pg_json_codec import init_asyncpg_connection

OWNER = "owner@example.test"
PEER = "peer@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}

DETAIL_FIELDS = ("full_content", "extracted_entities", "action_items")

_PG_SCHEMA_SQL = """
CREATE TEMP TABLE clients (
    id SERIAL PRIMARY KEY,
    uuid UUID,
    full_name TEXT,
    email TEXT,
    phone TEXT,
    whatsapp TEXT,
    nationality TEXT,
    status TEXT,
    client_type TEXT,
    assigned_to TEXT,
    created_by TEXT,
    avatar_url TEXT,
    first_contact_date TIMESTAMPTZ,
    last_interaction_date TIMESTAMPTZ,
    tags TEXT[],
    created_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ
);
CREATE TEMP TABLE team_members (
    email TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TEMP TABLE practice_types (
    id SERIAL PRIMARY KEY,
    name TEXT,
    category TEXT
);
CREATE TEMP TABLE practices (
    id SERIAL PRIMARY KEY,
    client_id INTEGER REFERENCES clients(id),
    practice_type_id INTEGER REFERENCES practice_types(id),
    assigned_to TEXT,
    status TEXT,
    created_at TIMESTAMPTZ
);
CREATE TEMP TABLE interactions (
    id SERIAL PRIMARY KEY,
    client_id INTEGER REFERENCES clients(id),
    practice_id INTEGER REFERENCES practices(id),
    conversation_id INTEGER,
    interaction_type TEXT,
    channel TEXT,
    subject TEXT,
    summary TEXT,
    full_content TEXT,
    sentiment TEXT,
    team_member TEXT,
    direction TEXT,
    duration_minutes INTEGER,
    extracted_entities JSONB,
    action_items JSONB,
    interaction_date TIMESTAMPTZ,
    created_at TIMESTAMPTZ
);
CREATE TEMP TABLE renewal_alerts (
    id SERIAL PRIMARY KEY,
    client_id INTEGER REFERENCES clients(id),
    practice_id INTEGER REFERENCES practices(id),
    status TEXT,
    alert_date DATE
);
"""


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _user(email: str, role: str = "team") -> dict[str, str]:
    return {"email": email, "role": role}


@pytest_asyncio.fixture
async def pg_pool(db_tx, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL required for the real PostgreSQL summary proof")
    target = urlsplit(dsn)
    if target.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in target.path:
        pytest.skip("requires a local test database")
    monkeypatch.delenv("CRM_CLIENT_POOLS_JSON", raising=False)
    monkeypatch.delenv("CRM_EXTRA_ADMIN_EMAILS_JSON", raising=False)
    monkeypatch.delenv("PROCESS_VIEW_GRANTS_JSON", raising=False)
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)
    await init_asyncpg_connection(db_tx)
    await db_tx.execute(_PG_SCHEMA_SQL)
    return _Pool(db_tx)


async def _pg_insert_client(pool, assigned_to: str | None, created_by: str | None = None) -> int:
    async with pool.acquire() as conn:
        return await conn.fetchval(
            """
            INSERT INTO clients (
                uuid, full_name, email, status, client_type, assigned_to, created_by,
                tags, created_at, updated_at
            ) VALUES (
                gen_random_uuid(), 'Synthetic PG Client', 'client@example.test', 'active',
                'individual', $1, $2, ARRAY['synthetic'], NOW(), NOW()
            )
            RETURNING id
            """,
            assigned_to,
            created_by,
        )


async def _pg_insert_interaction(
    pool, client_id: int, *, team_member: str, day: int, tag: str
) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO interactions (
                client_id, practice_id, interaction_type, channel, subject, summary,
                full_content, sentiment, team_member, direction, extracted_entities,
                action_items, interaction_date, created_at
            ) VALUES ($1, NULL, 'email', 'gmail', $2, $3, $4, 'neutral', $5, 'inbound', $6, $7, $8, $8)
            """,
            client_id,
            f"Subject {tag}",
            f"Summary {tag}",
            f"Full content {tag}",
            team_member,
            {"tag": tag},
            [{"task": f"follow-up-{tag}", "done": False}],
            datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc),
        )


@pytest.mark.asyncio
async def test_pg_summary_interaction_detail_follows_q15(monkeypatch, pg_pool):
    cid = await _pg_insert_client(pg_pool, OWNER, OWNER)
    await _pg_insert_interaction(pg_pool, cid, team_member=OWNER, day=10, tag="older")
    await _pg_insert_interaction(pg_pool, cid, team_member=PEER, day=11, tag="newer")

    outsider = await get_client_summary(
        client_id=cid, db_pool=pg_pool, current_user=_user(OUTSIDER)
    )

    assert set(outsider) == {"client", "practices", "interactions", "renewals"}
    assert "created_by" not in outsider["client"]
    assert outsider["interactions"]["total"] == 2
    recent = outsider["interactions"]["recent"]
    assert [r["subject"] for r in recent] == ["Subject newer", "Subject older"]
    for row, tag in zip(recent, ("newer", "older"), strict=True):
        assert row["interaction_type"] == "email"
        assert row["channel"] == "gmail"
        assert row["summary"] == f"Summary {tag}"
        assert isinstance(row["interaction_date"], datetime)
        for key in DETAIL_FIELDS:
            assert key in row
            assert row[key] is None, key

    async with pg_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO team_members (email, role, active) VALUES ($1, 'team', TRUE), ($2, 'team', TRUE)",
            OWNER,
            PEER,
        )
    monkeypatch.setenv("CRM_CLIENT_POOLS_JSON", json.dumps([[OWNER, PEER]]))
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)

    for caller in (_user(OWNER), _user(PEER), dict(ADMIN)):
        result = await get_client_summary(client_id=cid, db_pool=pg_pool, current_user=caller)
        assert result["interactions"]["total"] == 2
        for row, tag in zip(result["interactions"]["recent"], ("newer", "older"), strict=True):
            assert row["full_content"] == f"Full content {tag}"
            assert row["extracted_entities"] == {"tag": tag}
            assert row["action_items"] == [{"task": f"follow-up-{tag}", "done": False}]

    foreign_cid = await _pg_insert_client(pg_pool, OUTSIDER, OUTSIDER)
    await _pg_insert_interaction(pg_pool, foreign_cid, team_member=PEER, day=11, tag="mine")
    await _pg_insert_interaction(pg_pool, foreign_cid, team_member=OUTSIDER, day=10, tag="theirs")

    authored = await get_client_summary(
        client_id=foreign_cid, db_pool=pg_pool, current_user=_user(PEER)
    )

    assert authored["interactions"]["total"] == 2
    mine, theirs = authored["interactions"]["recent"]
    assert mine["full_content"] == "Full content mine"
    assert mine["extracted_entities"] == {"tag": "mine"}
    assert mine["action_items"] == [{"task": "follow-up-mine", "done": False}]
    assert theirs["summary"] == "Summary theirs"
    for key in DETAIL_FIELDS:
        assert theirs[key] is None, key
