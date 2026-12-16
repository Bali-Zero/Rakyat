"""be-crm-h47g against Postgres: who reads the WhatsApp mirror rows of a client.

Synthetic data only (@example.test). The real route runs its real SQL on a disposable
schema: the owner lookup, the author door, and the practice filter that leaves out the
rows of another client.

Skips without a local disposable test database (TEST_DATABASE_URL), same gate as
``test_company_detail_scope_pg.py``.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers.wa_mirror_messages import ACCESS_REFUSED, router
from backend.app.utils import client_pools

_SCHEMA_SQL = """
CREATE TABLE team_members (email TEXT, department TEXT, active BOOLEAN, role TEXT);
CREATE TABLE clients (
    id SERIAL PRIMARY KEY, assigned_to TEXT, created_by TEXT, deleted_at TIMESTAMPTZ
);
CREATE TABLE practices (id SERIAL PRIMARY KEY, client_id INTEGER, assigned_to TEXT);
CREATE TABLE whatsapp_message_context (
    id SERIAL PRIMARY KEY,
    direction VARCHAR NOT NULL DEFAULT 'inbound',
    message_text TEXT,
    message_date TIMESTAMPTZ DEFAULT now(),
    team_member_email VARCHAR,
    source VARCHAR NOT NULL DEFAULT 'wa_mirror',
    client_id BIGINT,
    practice_id BIGINT,
    team_member_phone VARCHAR DEFAULT '+620000000001',
    counterpart_phone VARCHAR DEFAULT '+620000000002',
    body TEXT,
    media_type VARCHAR,
    media_mime TEXT,
    ocr_result JSONB,
    attention_priority TEXT,
    attention_reason TEXT[],
    attention_resolved_at TIMESTAMPTZ
);
"""

ADMIN = {"email": "director@example.test", "role": "admin"}
OWNER = {"email": "owner.person@example.test", "role": "Consultant"}
OUTSIDER = {"email": "outside.person@example.test", "role": "Consultant"}
AUTHOR = {"email": "author.person@example.test", "role": "Consultant"}


@pytest_asyncio.fixture
async def pool(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[asyncpg.Pool]:
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    monkeypatch.setattr(client_pools, "_VALIDATED", ())
    schema = "wa_mirror_scope_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    created = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.create_pool(
            dsn, min_size=1, max_size=2, server_settings={"search_path": schema}
        )
        await created.execute(_SCHEMA_SQL)
        yield created
    finally:
        if created:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _client(pool: asyncpg.Pool, owner: str | None, *, deleted: bool = False) -> int:
    return await pool.fetchval(
        "INSERT INTO clients (assigned_to, deleted_at)"
        " VALUES ($1, CASE WHEN $2 THEN now() END) RETURNING id",
        owner,
        deleted,
    )


async def _practice(pool: asyncpg.Pool, client_id: int | None, assignee: str) -> int:
    return await pool.fetchval(
        "INSERT INTO practices (client_id, assigned_to) VALUES ($1, $2) RETURNING id",
        client_id,
        assignee,
    )


async def _message(
    pool: asyncpg.Pool,
    body: str,
    *,
    client_id: int | None = None,
    practice_id: int | None = None,
    author: str | None = "+620000000001",
) -> None:
    # The column that names the author holds a phone number on every row of today.
    await pool.execute(
        "INSERT INTO whatsapp_message_context (body, client_id, practice_id, team_member_email)"
        " VALUES ($1, $2, $3, $4)",
        body,
        client_id,
        practice_id,
        author,
    )


async def _read(pool: asyncpg.Pool, user: dict, **params: int) -> httpx.Response:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: user
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as tc:
        return await tc.get("/api/wa/messages", params=params)


def _bodies(response: httpx.Response) -> set[str]:
    assert response.status_code == 200, response.text
    return {item["body"] for item in response.json()["items"]}


def _assert_refused(response: httpx.Response) -> None:
    assert response.status_code == 403, response.text
    assert response.json() == {"detail": ACCESS_REFUSED}


@pytest.mark.asyncio
async def test_pg_owner_and_admin_read_a_client_and_an_outsider_does_not(
    pool: asyncpg.Pool,
) -> None:
    client_id = await _client(pool, OWNER["email"])
    await _message(pool, "synthetic phone author", client_id=client_id)
    await _message(pool, "synthetic no author", client_id=client_id, author=None)
    everything = {"synthetic phone author", "synthetic no author"}

    assert _bodies(await _read(pool, OWNER, client_id=client_id)) == everything
    assert _bodies(await _read(pool, ADMIN, client_id=client_id)) == everything
    _assert_refused(await _read(pool, OUTSIDER, client_id=client_id))
    _assert_refused(await _read(pool, OUTSIDER, client_id=client_id, offset=50))


@pytest.mark.asyncio
async def test_pg_missing_and_deleted_clients_answer_like_a_forbidden_one(
    pool: asyncpg.Pool,
) -> None:
    deleted = await _client(pool, OWNER["email"], deleted=True)
    await _message(pool, "synthetic deleted", client_id=deleted)
    _assert_refused(await _read(pool, OWNER, client_id=deleted))
    _assert_refused(await _read(pool, OWNER, client_id=deleted + 1000))
    assert _bodies(await _read(pool, ADMIN, client_id=deleted)) == {"synthetic deleted"}


@pytest.mark.asyncio
async def test_pg_the_author_of_a_row_reads_that_row_only(pool: asyncpg.Pool) -> None:
    client_id = await _client(pool, OWNER["email"])
    await _message(pool, "synthetic mine", client_id=client_id, author=AUTHOR["email"].upper())
    await _message(pool, "synthetic not mine", client_id=client_id)

    assert _bodies(await _read(pool, AUTHOR, client_id=client_id)) == {"synthetic mine"}
    assert _bodies(await _read(pool, AUTHOR, client_id=client_id, offset=50)) == set()


@pytest.mark.asyncio
async def test_pg_a_practice_shows_the_rows_of_its_own_client_only(
    pool: asyncpg.Pool, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Who sees a practice at all is another rule, checked first: an admin needs its grant.
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", '{"director@example.test": "all"}')
    await pool.execute(
        "INSERT INTO team_members (email, active, role) VALUES ($1, true, 'consultant')",
        ADMIN["email"],
    )
    client_id = await _client(pool, OWNER["email"])
    other_client = await _client(pool, OUTSIDER["email"])
    practice_id = await _practice(pool, client_id, OWNER["email"])
    await _message(pool, "synthetic own", client_id=client_id, practice_id=practice_id)
    await _message(pool, "synthetic unlinked", practice_id=practice_id)
    await _message(pool, "synthetic stray", client_id=other_client, practice_id=practice_id)

    owner_rows = _bodies(await _read(pool, OWNER, practice_id=practice_id))
    assert owner_rows == {"synthetic own", "synthetic unlinked"}
    admin_rows = _bodies(await _read(pool, ADMIN, practice_id=practice_id))
    assert admin_rows == {"synthetic own", "synthetic unlinked", "synthetic stray"}


@pytest.mark.asyncio
async def test_pg_the_assignee_of_a_practice_outside_its_client_is_refused(
    pool: asyncpg.Pool,
) -> None:
    followed = await _client(pool, OUTSIDER["email"])
    client_id = await _client(pool, OWNER["email"])
    practice_id = await _practice(pool, client_id, OUTSIDER["email"])
    without_client = await _practice(pool, None, OUTSIDER["email"])
    await _message(pool, "synthetic own", client_id=client_id, practice_id=practice_id)
    await _message(pool, "synthetic no client", practice_id=without_client)

    _assert_refused(await _read(pool, OUTSIDER, practice_id=practice_id))
    _assert_refused(await _read(pool, OUTSIDER, practice_id=without_client))
    # Naming a client of one's own beside the practice does not open the practice.
    _assert_refused(await _read(pool, OUTSIDER, client_id=followed, practice_id=practice_id))
    assert (await _read(pool, OWNER, practice_id=practice_id)).status_code == 404
