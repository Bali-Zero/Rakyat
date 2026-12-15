"""Route tests of GET /api/crm/accounting/agent-channel with a fake connection.

The SQL is judged by services/test_accounting_agent_channel_integration.py. All data invented.
"""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import backend.app.routers.accounting as accounting_module
from backend.tests.routers.test_accounting import _build_app

URL = "/api/crm/accounting/agent-channel"
ADMIN = {"id": "acct-admin", "email": "Admin@Example.Test", "role": "user"}
OUTSIDER = {"id": "x", "email": "random@example.test", "role": "user"}
ZERO_TOTALS = {"invoiced_idr": 0, "paid_idr": 0, "set_aside_count": 0, "set_aside_idr": 0}
BODY = {
    "clients_count": 2,
    "invoices": [],
    "totals": {"invoiced_idr": 5, "paid_idr": 1, "set_aside_count": 3, "set_aside_idr": 9},
}


def _get(mock_db_pool, user=ADMIN, params=None, *, label="Agent", team="team-a@example.test"):
    client = TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)
    with (
        patch.object(accounting_module.settings, "owner_agent_label", label),
        patch.object(accounting_module.settings, "owner_agent_team_emails", team),
    ):
        return client.get(URL, params=params)


def test_outsider_gets_403_and_nothing_is_read(mock_db_pool) -> None:
    pool, _conn = mock_db_pool
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        resp = _get(mock_db_pool, OUTSIDER)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Accounting access denied"}
    pool.acquire.assert_not_called()
    assert not svc.called


def test_only_the_month_can_be_passed() -> None:
    route = next(r for r in accounting_module.router.routes if r.path.endswith("/agent-channel"))
    assert route.methods == {"GET"}
    assert [p.name for p in route.dependant.query_params] == ["month", "since"]


def test_without_a_team_it_is_not_configured_and_the_database_is_not_touched(mock_db_pool) -> None:
    pool, _conn = mock_db_pool
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        for team in (None, "", " , "):
            resp = _get(mock_db_pool, team=team)
            assert resp.status_code == 200
            assert resp.json() == {
                "label": "Agent",
                "configured": False,
                "clients_count": 0,
                "invoices": [],
                "truncated": False,
                "totals": ZERO_TOTALS,
            }
    pool.acquire.assert_not_called()
    assert not svc.called


def test_without_a_label_it_is_not_configured_and_the_database_is_not_touched(mock_db_pool) -> None:
    pool, _conn = mock_db_pool
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        for label in (None, "", "   "):
            resp = _get(mock_db_pool, label=label)
            assert resp.status_code == 200
            assert resp.json()["configured"] is False
            assert resp.json()["label"] is None
    pool.acquire.assert_not_called()
    assert not svc.called


def test_configured_returns_the_service_body_with_the_stripped_label(mock_db_pool) -> None:
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        resp = _get(mock_db_pool, label="  Agent ", team="Team-A@Example.Test, team-b@example.test")
    assert resp.status_code == 200
    assert resp.json() == {"label": "Agent", "configured": True, **BODY}
    kw = svc.await_args.kwargs
    assert kw["team"] == frozenset({"team-a@example.test", "team-b@example.test"})
    assert kw["month"] is None


def test_since_is_passed_through(mock_db_pool) -> None:
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        resp = _get(mock_db_pool, params={"since": "2026-11-01"})
    assert resp.status_code == 200
    kwargs = svc.await_args.kwargs
    assert kwargs["since"] == date(2026, 11, 1) and kwargs["month"] is None


def test_the_month_is_passed_through(mock_db_pool) -> None:
    svc = AsyncMock(return_value=BODY)
    with patch.object(accounting_module, "load_agent_channel", svc):
        resp = _get(mock_db_pool, params={"month": "2026-12-01"})
    assert resp.status_code == 200
    assert svc.await_args.kwargs["month"] == date(2026, 12, 1)
