"""POST /api/crm/clients keeps the birthplace staff typed or confirmed on the new-client form.

The body runs through the real ClientCreate, ClientService, ClientValidator and
ClientRepository; only the connection is fake, so each test reads the value the
INSERT receives for its own column.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_clients
from backend.services.crm.client_core import ClientValidator

STAFF = {"email": "staff@example.test", "role": "admin"}
NAME = "Zz Synthetic Person"
PLACE = "Synthetic Town"


def _row(birthplace: str | None) -> dict[str, Any]:
    now = datetime.now(tz=timezone.utc)
    return {
        "id": 4242,
        "uuid": "00000000-0000-0000-0000-000000004242",
        "full_name": NAME,
        "birthplace": birthplace,
        "status": "active",
        "client_type": "individual",
        "created_at": now,
        "updated_at": now,
    }


@pytest.fixture
def conn() -> AsyncMock:
    connection = AsyncMock()

    @asynccontextmanager
    async def transaction():
        yield None

    connection.transaction = transaction
    return connection


@pytest.fixture
def client(conn: AsyncMock):
    pool = MagicMock()

    @asynccontextmanager
    async def acquire():
        yield conn

    pool.acquire = acquire
    app = FastAPI()
    app.include_router(crm_clients.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: STAFF
    with (
        patch.object(crm_clients, "invalidate_cache", new=AsyncMock()),
        patch(
            "backend.services.integrations.service_account_drive_service.ServiceAccountDriveService",
            side_effect=RuntimeError("no drive in tests"),
        ),
        patch.object(crm_clients, "_report_drive_folder_failure"),
        patch(
            "backend.services.crm.welcome.welcome_whatsapp_service.send_client_welcome",
            new=AsyncMock(),
        ),
        patch(
            "backend.services.crm.welcome.welcome_email_service.schedule_client_welcome_email",
            new=AsyncMock(),
        ),
        patch("backend.services.portal.portal_profile_service.PortalProfileService"),
    ):
        yield TestClient(app)


def _insert(conn: AsyncMock) -> tuple[list[str], tuple[Any, ...]]:
    calls = [c for c in conn.fetchrow.await_args_list if "INSERT INTO clients" in c.args[0]]
    assert len(calls) == 1
    sql, *values = calls[0].args
    columns = [
        c.strip() for c in sql.split("INSERT INTO clients (", 1)[1].split(")", 1)[0].split(",")
    ]
    columns = [c for c in columns if c not in {"created_at", "updated_at"}]
    assert len(columns) == len(values) == sql.count("$")
    return columns, tuple(values)


def _created_with(client: TestClient, conn: AsyncMock, body: dict[str, Any], stored: str | None):
    conn.fetchrow.return_value = _row(stored)
    response = client.post("/api/crm/clients/", json={"full_name": NAME, **body})
    assert response.status_code == 200, response.text
    columns, values = _insert(conn)
    return response, values[columns.index("birthplace")]


def test_the_birthplace_in_the_body_reaches_its_insert_column(client, conn):
    response, inserted = _created_with(client, conn, {"birthplace": f"  {PLACE} "}, PLACE)

    assert inserted == PLACE
    assert response.json()["birthplace"] == PLACE


def test_a_client_created_without_a_birthplace_inserts_null(client, conn):
    _, inserted = _created_with(client, conn, {}, None)

    assert inserted is None


def test_a_blank_birthplace_inserts_null(client, conn):
    _, inserted = _created_with(client, conn, {"birthplace": "   "}, None)

    assert inserted is None


def test_an_over_long_birthplace_is_refused_before_the_database(client, conn):
    response = client.post("/api/crm/clients/", json={"full_name": NAME, "birthplace": "x" * 256})

    assert response.status_code == 422
    assert not [c for c in conn.fetchrow.await_args_list if "INSERT INTO clients" in c.args[0]]


@pytest.mark.parametrize(
    ("raw", "kept"),
    [(f" {PLACE} ", PLACE), ("", None), ("  ", None), (None, None), ("x" * 255, "x" * 255)],
)
def test_the_service_validator_keeps_a_trimmed_birthplace(raw, kept):
    assert ClientValidator(full_name=NAME, birthplace=raw).birthplace == kept


def test_the_service_validator_refuses_a_birthplace_longer_than_the_column():
    with pytest.raises(ValidationError):
        ClientValidator(full_name=NAME, birthplace="x" * 256)
