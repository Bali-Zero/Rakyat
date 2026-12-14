"""PATCH /clients/{id}/profile stores date_of_birth and passport_expiry as real Postgres DATEs."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_enhanced import ClientProfileUpdate, update_client_profile

STAFF = "staff.one@example.test"


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.mark.asyncio
async def test_update_client_profile_persists_dates_as_dates(db_tx) -> None:
    client_id = await db_tx.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Profile Dates Client') RETURNING id"
    )

    with (
        patch("backend.app.routers.crm_enhanced.verify_client_access", new=AsyncMock()),
        patch("backend.app.routers.crm_enhanced.invalidate_cache", new=AsyncMock()),
    ):
        result = await update_client_profile(
            client_id=client_id,
            data=ClientProfileUpdate(date_of_birth="1990-05-01", passport_expiry="2030-05-01"),
            pool=_Pool(db_tx),
            current_user={"email": STAFF, "role": "admin"},
        )

        assert result["success"] is True
        row = await db_tx.fetchrow(
            "SELECT date_of_birth, passport_expiry FROM clients WHERE id = $1", client_id
        )
        assert row["date_of_birth"] == date(1990, 5, 1)
        assert type(row["date_of_birth"]) is date
        assert row["passport_expiry"] == date(2030, 5, 1)
        assert type(row["passport_expiry"]) is date

        with pytest.raises(HTTPException) as exc_info:
            await update_client_profile(
                client_id=client_id,
                data=ClientProfileUpdate(passport_expiry="31/12/2030"),
                pool=_Pool(db_tx),
                current_user={"email": STAFF, "role": "admin"},
            )
        assert exc_info.value.status_code == 422

    unchanged = await db_tx.fetchval("SELECT passport_expiry FROM clients WHERE id = $1", client_id)
    assert unchanged == date(2030, 5, 1)
