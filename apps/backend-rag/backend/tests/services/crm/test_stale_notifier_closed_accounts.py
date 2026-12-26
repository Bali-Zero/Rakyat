"""The stale-practice run writes no personal mail to a closed account."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.app.core.config import settings
from backend.services.crm import stale_practice_notifier as stale_mod

CLOSED = "closed.one@balizero.com"
OPEN = "open.one@balizero.com"
#: a closed account whose mail an open colleague reads (recipient_redirects.py)
REDIRECTED = "tax@balizero.com"


class _Pool:
    @asynccontextmanager
    async def acquire(self):
        yield self

    async def fetch(self, _sql: str, wanted: list[str], *_roles) -> list[dict]:
        closed = (CLOSED, REDIRECTED)
        return [{"email": a, "full_name": "Closed One"} for a in wanted if a in closed]


@pytest.mark.asyncio
async def test_closed_leader_gets_no_mail_and_is_named_in_the_owner_summary(monkeypatch) -> None:
    mails: list[dict] = []
    real = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        mails.append(json.loads(request.content))
        return httpx.Response(200, json={"success": True})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    notifier = stale_mod.StalePracticeNotifier(_Pool())
    practice = {
        "id": 1,
        "client_name": "Synthetic Client",
        "practice_type_name": "Visa",
        "status": "inquiry",
        "days_stale": 9,
        "updated_at": None,
    }
    notifier._get_stale_practices = AsyncMock(
        return_value=[
            {**practice, "assigned_to": CLOSED.title()},
            {**practice, "id": 2, "assigned_to": f"{OPEN}, {CLOSED}"},
            {**practice, "id": 3, "assigned_to": REDIRECTED},
        ]
    )

    result = await notifier.check_and_notify()

    assert [m["to"] for m in mails] == [settings.admin_notification_email, OPEN, REDIRECTED]
    assert (result["leaders_notified"], result["errors"]) == (2, [])
    summary = mails[0]["body"]
    assert f"Team Leader: {CLOSED.title()} (closed account)<" in summary
    assert f"Team Leader: {OPEN}, {CLOSED} (closed account)<" in summary
    assert f"Team Leader: {REDIRECTED}<" in summary
