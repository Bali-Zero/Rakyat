"""Who may read the renewals list, and what each row carries."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_renewals as mod
from backend.app.setup.router_manifest import routers_for_group

LEAD = "synthetic-lead"
TODAY = date(2027, 1, 2)


class _Pool:
    @asynccontextmanager
    async def acquire(self):
        yield object()


def _row(**over: Any) -> dict[str, Any]:
    return {
        "client_id": 1,
        "client_name": "Sample Person",
        "relative_id": None,
        "relative_name": None,
        "owner": LEAD,
        "action": "contact",
        "date": date(2027, 2, 14),
        "days_left": 43,
        "old_date": None,
        "permit": "KITAS",
        "document_id": 7,
        "suggested_date": None,
        "document_name": None,
        "document_url": None,
        "case": None,
        **over,
    }


async def _read(rows: list[dict[str, Any]], **user: Any) -> tuple[mod.RenewalsOut, AsyncMock]:
    fetch = AsyncMock(return_value=rows)
    with (
        patch.object(mod, "fetch_renewals", fetch),
        patch.object(mod, "active_staff", AsyncMock(return_value={LEAD: "Staff One"})),
        patch.object(mod, "ensure_client_pools_validated", AsyncMock()),
        patch.object(mod, "today_wita", return_value=TODAY),
    ):
        out = await mod.list_renewals(
            db_pool=_Pool(), current_user={"email": LEAD, "role": "consultant", **user}
        )
    return out, fetch


def test_the_list_is_mounted_in_both_groups() -> None:
    for group in ("api", "rag"):
        assert "crm_renewals" in {entry.name for entry in routers_for_group(group)}


@pytest.mark.asyncio
async def test_a_lead_reads_only_their_own_clients() -> None:
    _, fetch = await _read([])
    assert fetch.await_args.args[1] == [LEAD]


@pytest.mark.asyncio
async def test_only_who_has_to_be_written_gets_a_draft() -> None:
    late = _row(client_id=2, action="confirm", owner="synthetic-departed")
    missing_stamp = _row(
        client_id=3,
        action="file_stamp",
        date=None,
        days_left=None,
        old_date=date(2027, 2, 20),
        permit="Visit visa",
    )
    out, _ = await _read([_row(), late, missing_stamp])
    first, second, third = out.rows
    assert first.owner_name == "Staff One"
    assert first.message and "14 February 2027" in first.message.body
    assert first.message.body.endswith("Staff One\nBali Zero")
    assert (second.owner_name, second.message) == (None, None)
    assert (third.action, third.date, third.message) == ("file_stamp", None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("user", [{"auth_method": "api_key"}, {"role": "client"}, {"email": ""}])
async def test_a_machine_or_a_client_is_refused(user: dict[str, str]) -> None:
    with pytest.raises(HTTPException) as refused:
        await _read([_row()], **user)
    assert refused.value.status_code == 403
