"""authenticate_user on real Postgres: the closed-client rule of the main login.

A team_members login whose linked CRM client row is soft-deleted must not sign
in (same 401-shaped None as an unknown user); a login linked to a live client
and a staff login (no client link) must. Runs the service's own query against
real tables, so a column the query does not select is a KeyError and not a
faked value. Invented rows only.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncGenerator
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.app.modules.identity.service import IdentityService

_DB_URL = os.environ.get("TEST_DATABASE_URL")

PIN = "1234"
STAFF_EMAIL = "synthetic.staff@example.com"
LIVE_CLIENT_EMAIL = "synthetic.live@example.com"
DELETED_CLIENT_EMAIL = "synthetic.deleted@example.com"


def _is_safe_test_database(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    name = re.sub(r"_gw\d+$", "", parsed.path.lstrip("/"))
    return parsed.hostname in {"localhost", "127.0.0.1"} and (
        name == "test" or name.endswith("_test")
    )


pytestmark = pytest.mark.skipif(
    not _is_safe_test_database(_DB_URL),
    reason="needs a local test database",
)

# The columns authenticate_user reads, as far as the real tables have them.
# DDL runs without parameters (asyncpg refuses multi-command prepared
# statements); the seeded rows carry the bcrypt hash as a bound parameter.
_DDL = """
CREATE TABLE clients (
    id integer PRIMARY KEY,
    full_name text,
    email text,
    deleted_at timestamptz
);
CREATE TABLE team_members (
    id serial PRIMARY KEY,
    full_name text,
    email text,
    pin_hash text,
    role text,
    department text,
    language text,
    personalized_response boolean DEFAULT false,
    active boolean DEFAULT true,
    last_login timestamptz,
    failed_attempts integer DEFAULT 0,
    locked_until timestamptz,
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now(),
    linked_client_id integer REFERENCES clients(id)
);
INSERT INTO clients (id, full_name, email, deleted_at) VALUES
    (900001, 'Synthetic Live', 'synthetic.live@example.com', NULL),
    (900002, 'Synthetic Deleted', 'synthetic.deleted@example.com', now());
"""

_ROWS = """
INSERT INTO team_members
    (id, full_name, email, pin_hash, role, department, linked_client_id) VALUES
    (900001, 'Synthetic Staff', 'synthetic.staff@example.com', $1, 'Tax Care', 'tax', NULL),
    (900002, 'Synthetic Live Client', 'synthetic.live@example.com', $1, 'client', 'client',
     900001),
    (900003, 'Synthetic Deleted Client', 'synthetic.deleted@example.com', $1, 'client',
     'client', 900002);
"""

# A deployment whose team_members predates the client link: the column the
# query joins on is absent. A missing column is an infrastructure error, not a
# refusal, so the service must raise rather than return the None-shaped 401.
_DDL_WITHOUT_LINK = """
CREATE TABLE clients (
    id integer PRIMARY KEY,
    full_name text,
    email text,
    deleted_at timestamptz
);
CREATE TABLE team_members (
    id serial PRIMARY KEY,
    full_name text,
    email text,
    pin_hash text,
    role text,
    department text,
    language text,
    personalized_response boolean DEFAULT false,
    active boolean DEFAULT true,
    last_login timestamptz,
    failed_attempts integer DEFAULT 0,
    locked_until timestamptz,
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now()
);
"""

_ROWS_WITHOUT_LINK = """
INSERT INTO team_members
    (id, full_name, email, pin_hash, role, department) VALUES
    (900001, 'Synthetic Staff', 'synthetic.staff@example.com', $1, 'Tax Care', 'tax');
"""


async def _service_for_schema(
    admin: asyncpg.Connection, ddl: str, rows: str | None = None
) -> IdentityService:
    """Seed a throwaway schema and bind a service to connections pinned to it."""
    pin_hash = IdentityService().get_password_hash(PIN)
    schema = "identity_auth_" + uuid4().hex
    await admin.execute(f'CREATE SCHEMA "{schema}"')
    created = await asyncpg.create_pool(
        _DB_URL, min_size=1, max_size=2, server_settings={"search_path": schema}
    )
    async with created.acquire() as c:
        await c.execute(ddl)
        if rows:
            await c.execute(rows, pin_hash)

    service = IdentityService()

    async def _connect() -> asyncpg.Connection:
        return await asyncpg.connect(_DB_URL, server_settings={"search_path": schema})

    service.get_db_connection = _connect  # type: ignore[method-assign]
    service._test_schema = schema  # type: ignore[attr-defined]
    service._test_pool = created  # type: ignore[attr-defined]
    return service


async def _drop_service_schema(service: IdentityService, admin: asyncpg.Connection) -> None:
    await service._test_pool.close()  # type: ignore[attr-defined]
    await admin.execute(f'DROP SCHEMA "{service._test_schema}" CASCADE')  # type: ignore[attr-defined]


@pytest_asyncio.fixture
async def identity_service() -> AsyncGenerator[IdentityService, None]:
    admin = await asyncpg.connect(_DB_URL)
    service = await _service_for_schema(admin, _DDL, _ROWS)
    try:
        yield service
    finally:
        await _drop_service_schema(service, admin)
        await admin.close()


@pytest_asyncio.fixture
async def identity_service_without_link_column() -> AsyncGenerator[IdentityService, None]:
    admin = await asyncpg.connect(_DB_URL)
    service = await _service_for_schema(admin, _DDL_WITHOUT_LINK, _ROWS_WITHOUT_LINK)
    try:
        yield service
    finally:
        await _drop_service_schema(service, admin)
        await admin.close()


@pytest.mark.integration
async def test_login_linked_to_a_soft_deleted_client_gets_nothing(
    identity_service: IdentityService,
) -> None:
    assert await identity_service.authenticate_user(DELETED_CLIENT_EMAIL, PIN) is None


@pytest.mark.integration
async def test_login_linked_to_a_live_client_signs_in(
    identity_service: IdentityService,
) -> None:
    user = await identity_service.authenticate_user(LIVE_CLIENT_EMAIL, PIN)
    assert user is not None
    assert user.role == "client"
    assert user.email == LIVE_CLIENT_EMAIL


@pytest.mark.integration
async def test_staff_login_without_a_client_link_signs_in(
    identity_service: IdentityService,
) -> None:
    user = await identity_service.authenticate_user(STAFF_EMAIL, PIN)
    assert user is not None
    assert user.failed_attempts == 0
    assert user.locked_until is None


@pytest.mark.integration
async def test_a_missing_link_column_raises_instead_of_a_refusal(
    identity_service_without_link_column: IdentityService,
) -> None:
    with pytest.raises(asyncpg.PostgresError):
        await identity_service_without_link_column.authenticate_user(STAFF_EMAIL, PIN)
