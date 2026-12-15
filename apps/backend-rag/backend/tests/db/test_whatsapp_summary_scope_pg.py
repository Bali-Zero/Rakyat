"""Q35 whatsapp_message summary scope on real PostgreSQL.

Uses transaction-scoped temporary tables (rolled back by ``db_tx``) and the canonical
asyncpg JSONB codec, in the style of test_client_summary_interaction_scope_pg.py.
The client summary route and the client timeline route replace summary (and content,
on the timeline) of a whatsapp_message row with the neutral placeholder for a caller
outside the Q15 rule; the stored rows are never modified. All identities and rows
are synthetic.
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
from backend.app.routers.crm_interactions import get_client_timeline
from backend.app.utils import client_pools
from backend.app.utils.client_pools import WHATSAPP_SUMMARY_PLACEHOLDER
from backend.core.pg_json_codec import init_asyncpg_connection

OWNER = "owner@example.test"
PEER = "peer@example.test"
OUTSIDER = "outsider@example.test"
ADMIN = {"email": "director@example.test", "role": "admin"}

WA_TEXT = "Synthetic WhatsApp body: the visa photo is attached"
EMAIL_TEXT = "Synthetic email summary"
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
    code TEXT,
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
    type TEXT,
    interaction_type TEXT,
    channel TEXT,
    subject TEXT,
    content TEXT,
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
        pytest.skip("TEST_DATABASE_URL required for the real PostgreSQL WhatsApp scope proof")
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
                gen_random_uuid(), 'Synthetic PG Client', 'pg.client@example.com', 'active',
                'individual', $1, $2, ARRAY['synthetic'], NOW(), NOW()
            )
            RETURNING id
            """,
            assigned_to,
            created_by,
        )


async def _pg_insert_whatsapp(pool, client_id: int, *, team_member: str, day: int) -> None:
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO interactions (
                client_id, practice_id, type, interaction_type, channel, subject,
                content, summary, full_content, sentiment, team_member, direction,
                extracted_entities, action_items, interaction_date, created_at
            ) VALUES (
                $1, NULL, 'message', 'whatsapp_message', 'whatsapp',
                'WhatsApp inbound message', $2, $2, $3, 'neutral', $4, 'inbound',
                $5, $6, $7, $7
            )
            """,
            client_id,
            WA_TEXT,
            WA_TEXT,
            team_member,
            {"source": "wa_mirror"},
            [{"task": "synthetic-follow-up", "done": False}],
            datetime(2026, 12, day, 12, 0, tzinfo=timezone.utc),
        )


async def _pg_insert_email(pool, client_id: int, *, team_member: str, day: int, tag: str) -> None:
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


async def _pg_stored_texts(pool, client_id: int) -> list[dict]:
    async with pool.acquire() as conn:
        return await conn.fetch(
            """
            SELECT interaction_type, summary, content, full_content
            FROM interactions
            WHERE client_id = $1
            ORDER BY interaction_date DESC
            """,
            client_id,
        )


@pytest.mark.asyncio
async def test_pg_summary_route_whatsapp_summary_is_neutral_for_outsider(pg_pool):
    cid = await _pg_insert_client(pg_pool, OWNER, OWNER)
    await _pg_insert_whatsapp(pg_pool, cid, team_member=OWNER, day=11)
    await _pg_insert_email(pg_pool, cid, team_member=OWNER, day=10, tag="older")

    result = await get_client_summary(client_id=cid, db_pool=pg_pool, current_user=_user(OUTSIDER))

    assert result["interactions"]["total"] == 2
    wa, email = result["interactions"]["recent"]
    assert wa["interaction_type"] == "whatsapp_message"
    assert wa["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert wa["full_content"] is None
    for key in DETAIL_FIELDS:
        assert wa[key] is None, key
    assert email["interaction_type"] == "email"
    assert email["summary"] == "Summary older"
    assert email["full_content"] is None

    # The stored rows are untouched: response-only replacement.
    stored = await _pg_stored_texts(pg_pool, cid)
    assert [(r["interaction_type"], r["summary"]) for r in stored] == [
        ("whatsapp_message", WA_TEXT),
        ("email", "Summary older"),
    ]
    assert all(
        r["content"] == WA_TEXT for r in stored if r["interaction_type"] == "whatsapp_message"
    )


@pytest.mark.asyncio
async def test_pg_timeline_route_whatsapp_summary_and_content_are_neutral(pg_pool):
    cid = await _pg_insert_client(pg_pool, OWNER, OWNER)
    await _pg_insert_whatsapp(pg_pool, cid, team_member=OWNER, day=11)
    await _pg_insert_email(pg_pool, cid, team_member=OWNER, day=10, tag="older")

    result = await get_client_timeline(
        client_id=cid, limit=50, current_user=_user(OUTSIDER), db_pool=pg_pool
    )

    assert result["total_interactions"] == 2
    wa, email = result["timeline"]
    assert wa["interaction_type"] == "whatsapp_message"
    assert wa["summary"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert wa["content"] == WHATSAPP_SUMMARY_PLACEHOLDER
    assert wa["subject"] == "WhatsApp inbound message"
    assert wa["direction"] == "inbound"
    assert isinstance(wa["interaction_date"], datetime)
    for key in DETAIL_FIELDS:
        assert wa[key] is None, key
    assert email["summary"] == "Summary older"
    assert email["content"] is None  # email rows store no content

    stored = await _pg_stored_texts(pg_pool, cid)
    assert all(
        r["summary"] == WA_TEXT for r in stored if r["interaction_type"] == "whatsapp_message"
    )
    assert all(
        r["content"] == WA_TEXT for r in stored if r["interaction_type"] == "whatsapp_message"
    )


@pytest.mark.asyncio
async def test_pg_owner_peer_admin_and_author_keep_whatsapp_text(monkeypatch, pg_pool):
    async with pg_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO team_members (email, role, active) VALUES ($1, 'team', TRUE), ($2, 'team', TRUE)",
            OWNER,
            PEER,
        )
    monkeypatch.setenv("CRM_CLIENT_POOLS_JSON", json.dumps([[OWNER, PEER]]))
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    monkeypatch.setattr(client_pools, "_LAST_ATTEMPT", None)

    cid = await _pg_insert_client(pg_pool, OWNER, None)
    await _pg_insert_whatsapp(pg_pool, cid, team_member=PEER, day=11)

    for caller in (_user(OWNER), _user(PEER), dict(ADMIN)):
        summary = await get_client_summary(client_id=cid, db_pool=pg_pool, current_user=caller)
        assert summary["interactions"]["recent"][0]["summary"] == WA_TEXT

        timeline = await get_client_timeline(
            client_id=cid, limit=50, current_user=caller, db_pool=pg_pool
        )
        assert timeline["timeline"][0]["summary"] == WA_TEXT
        assert timeline["timeline"][0]["content"] == WA_TEXT

    # The author of the row keeps the text even without owning the client.
    foreign_cid = await _pg_insert_client(pg_pool, OUTSIDER, OUTSIDER)
    await _pg_insert_whatsapp(pg_pool, foreign_cid, team_member=PEER, day=12)

    author_summary = await get_client_summary(
        client_id=foreign_cid, db_pool=pg_pool, current_user=_user(PEER)
    )
    assert author_summary["interactions"]["recent"][0]["summary"] == WA_TEXT
