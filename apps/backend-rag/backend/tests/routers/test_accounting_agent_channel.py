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
    "invoices_count": 2,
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
                "invoices_count": 0,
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


# ── The list is cut at CAP, the totals are not (the service runs on a fake connection) ──


def _invoice_row(n: int, amount, paid=0) -> dict:
    """One invoice row as asyncpg would return it (newest first)."""
    return {
        "invoice_id": n,
        "invoice_number": f"INV-{n:05d}",
        "practice_id": 1000 + n,
        "client_id": 100 + n,
        "client_name": f"Client {n}",
        "issued_on": date(2026, 12, 1),
        "amount_idr": amount,
        "paid_amount_idr": paid,
        "paid_date": None,
        "recorded_status": None,
    }


def _fake_channel_db(mock_db_pool, rows: list[dict], clients: int = 1) -> None:
    """The real load_agent_channel reads the fake connection: fetch is the invoices query."""
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(return_value=rows)
    conn.fetchval = AsyncMock(return_value=clients)
    conn.fetchrow = AsyncMock(return_value={"n": 0, "total": 0})


def test_beyond_the_cap_the_list_is_cut_but_the_totals_cover_every_invoice(mock_db_pool) -> None:
    rows = [_invoice_row(n, 1000, 400) for n in range(1, 501)]
    rows.append(_invoice_row(501, 7000, 3000))  # the oldest, beyond the cap
    _fake_channel_db(mock_db_pool, rows)
    for params in ({"month": "2026-12-01"}, {"since": "2026-11-01"}, None):
        resp = _get(mock_db_pool, params=params)
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["invoices"]) == 500
        assert body["truncated"] is True
        assert body["invoices_count"] == 501
        assert body["totals"]["invoiced_idr"] == 500 * 1000 + 7000
        assert body["totals"]["paid_idr"] == 500 * 400 + 3000
        assert all(i["invoice_id"] != 501 for i in body["invoices"])


def test_exactly_the_cap_is_not_truncated(mock_db_pool) -> None:
    rows = [_invoice_row(n, 1000, 1000) for n in range(1, 501)]
    _fake_channel_db(mock_db_pool, rows, clients=3)
    resp = _get(mock_db_pool, params={"month": "2026-12-01"})
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["invoices"]) == 500
    assert body["truncated"] is False
    assert body["invoices_count"] == 500
    assert body["clients_count"] == 3
    assert body["totals"]["invoiced_idr"] == 500_000
    assert body["totals"]["paid_idr"] == 500_000


def test_a_non_finite_amount_beyond_the_cap_adds_zero_to_the_totals(mock_db_pool) -> None:
    rows = [_invoice_row(n, 1000, 400) for n in range(1, 501)]
    rows.append(_invoice_row(501, float("nan"), float("inf")))
    _fake_channel_db(mock_db_pool, rows)
    resp = _get(mock_db_pool, params={"month": "2026-12-01"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["invoices_count"] == 501
    assert body["truncated"] is True
    assert body["totals"]["invoiced_idr"] == 500_000
    assert body["totals"]["paid_idr"] == 200_000
