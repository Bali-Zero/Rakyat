"""The confidential price and split list: who may read it, who may save it, and what it derives. Every amount here is invented."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlsplit

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from httpx import ASGITransport

from backend.app.dependencies import get_database_pool
from backend.app.deps.auth import get_current_user
from backend.app.routers import accounting, accounting_splits
from backend.app.setup.exception_handlers import validation_exception_handler
from backend.db.migration_base import split_migration_sql
from backend.services.accounting.split_lists import SplitRow

URL = "/api/crm/accounting/splits"
OWNER = {"email": "zero@balizero.com", "role": "Founder"}
ACCOUNTANT = {"email": "asya@balizero.com", "role": "Accounting"}
#: roles that open Accounting or the CRM in full, and an address that only looks like the accountant's
OTHERS = [
    {"email": "board@example.invalid", "role": "Board Member"},
    {"email": "chief@example.invalid", "role": "CEO"},
    {"email": "lead@example.invalid", "role": "Supervisor"},
    {"email": "someone@example.invalid", "role": "admin"},
    {"email": "asya@balizero.com.example.invalid", "role": "founder"},
    {"email": None, "role": "ceo"},
    {"role": "admin"},
]
SQL = (
    Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "513_accounting_split_lists.sql"
).read_text(encoding="utf-8")


def _row(service: str = "Service A", **over) -> dict:
    return {
        "section": "Section",
        "service": service,
        "practice_codes": [],
        "price_idr": 100,
        "cost_idr": 40,
        "partner_share_idr": 25,
        **over,
    }


def _payload(*rows: dict, valid_from: str = "2031-01-01") -> dict:
    return {
        "valid_from": valid_from,
        "partner_label": "Partner Co",
        "reseller_label": "Reseller Co",
        "rows": list(rows) or [_row()],
    }


def _client(user: dict, pool) -> httpx.AsyncClient:
    app = FastAPI()
    app.include_router(accounting_splits.router)
    app.include_router(accounting.router)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[accounting.get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _no_db() -> MagicMock:
    """A pool that must not be touched."""
    return MagicMock(acquire=MagicMock(side_effect=AssertionError("the database was reached")))


def _a_db() -> MagicMock:
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=MagicMock())
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=None)
    return pool


# ── who ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("user", OTHERS, ids=lambda u: f"{u.get('email')}-{u['role']}")
async def test_another_admin_neither_reads_nor_saves(user) -> None:
    async with _client(user, _no_db()) as client:
        assert (await client.get(URL)).status_code == 403
        assert (await client.post(URL, json=_payload())).status_code == 403


@pytest.mark.asyncio
async def test_the_accountant_reads_and_does_not_save() -> None:
    read = AsyncMock(return_value={"versions": [], "list": None})
    with patch.object(accounting_splits, "read_split_list", read):
        async with _client({**ACCOUNTANT, "email": " Asya@BaliZero.com "}, _a_db()) as client:
            seen = await client.get(URL)
    assert seen.status_code == 200
    assert seen.headers["cache-control"] == "private, no-store"
    async with _client(ACCOUNTANT, _no_db()) as client:
        assert (await client.post(URL, json=_payload())).status_code == 403


# ── what ─────────────────────────────────────────────────────────────────────


def test_margins_are_derived_for_both_channels() -> None:
    row = SplitRow(**_row(reseller_price_idr=90))
    assert (row.margin_idr, row.reseller_margin_idr) == (35, 25)
    row = SplitRow(**_row(reseller_price_idr=90, reseller_partner_share_idr=20))
    assert (row.margin_idr, row.reseller_margin_idr) == (35, 30)


def test_a_share_that_is_not_in_the_list_is_not_a_zero() -> None:
    row = SplitRow(**_row(partner_share_idr=None, reseller_price_idr=90))
    assert (row.margin_idr, row.reseller_margin_idr) == (None, None)
    assert SplitRow(**_row(partner_share_idr=0)).margin_idr == 60


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rows",
    [
        [_row(partner_share_idr=61)],
        [_row(reseller_price_idr=64)],
        [_row(reseller_partner_share_idr=1)],
        [_row(price_idr=100.5)],
        [_row(price_idr="100")],
        [_row(cost_idr=-1)],
        [_row(surprise=1)],
        [_row("A"), _row("a")],
        [_row("A", practice_codes=["x"]), _row("B", practice_codes=["x"])],
    ],
)
async def test_a_list_that_does_not_add_up_is_refused_whole(rows) -> None:
    async with _client(OWNER, _no_db()) as client:
        answer = await client.post(URL, json=_payload(*rows))
    assert answer.status_code == 422, answer.text


# ── the cash book of an admin who may not see a margin ───────────────────────

CASH_ROW = {
    "id": 1, "amount_idr": 100, "final_price_idr": 100,
    "pnbp_idr": 40, "urgent_idr": 5, "rptka_imta_idr": 7, "margin_idr": 48,
}  # fmt: skip
SUMMARY = {"income_idr": 100, "margin_total_idr": 48, "pnbp_total_idr": 40, "row_count": 1}


async def _cash_book(user: dict) -> tuple[dict, dict]:
    service = accounting.cashout_service
    with (
        patch.object(accounting, "is_crm_admin", return_value=True),
        patch.object(service, "list_cashout", AsyncMock(return_value=[dict(CASH_ROW)])),
        patch.object(service, "cashbook_summary", AsyncMock(return_value=dict(SUMMARY))),
    ):
        async with _client(user, _a_db()) as client:
            rows = await client.get("/api/crm/accounting/cashout")
            summary = await client.get("/api/crm/accounting/summary")
    return rows.json()[0], summary.json()


@pytest.mark.asyncio
@pytest.mark.parametrize("user", [OWNER, ACCOUNTANT], ids=["owner", "accountant"])
async def test_the_cash_book_is_whole_for_who_may_see_margins(user) -> None:
    assert await _cash_book(user) == (CASH_ROW, SUMMARY)


@pytest.mark.asyncio
@pytest.mark.parametrize("user", OTHERS[:5], ids=lambda u: u["email"])
async def test_the_cash_book_of_another_admin_gives_no_way_to_the_margin(user) -> None:
    row, summary = await _cash_book(user)
    parts = ("pnbp_idr", "urgent_idr", "rptka_imta_idr", "margin_idr")
    assert {k: row[k] for k in parts} == dict.fromkeys(parts, 0)
    assert (row["amount_idr"], row["final_price_idr"]) == (100, 100)
    assert summary == {**SUMMARY, "margin_total_idr": 0, "pnbp_total_idr": 0}


_CASE = {"practice_id": 7, "case": {"client": "CONTOH KLIEN", "service": "C1"}}
OUTGOINGS = {
    "items": [
        {"id": 1, "amount_idr": 40, "state": "to_justify", "justification": None},
        {
            "id": 2, "amount_idr": 60, "state": "justified",
            "justification": {
                "category": "vendor_case", **_CASE, "recipient": "SOMEONE", "note": "for CONTOH KLIEN",
                "lines": [{"amount_idr": 60, "category": "vendor_case", "note": "KLIEN", **_CASE}],
                "by": "asya@balizero.com",
            },
        },
    ],
    "n": 1,
    "total_idr": 40,
}  # fmt: skip


async def _outgoings(user: dict) -> dict:
    with (
        patch.object(accounting, "is_crm_admin", return_value=True),
        patch.object(accounting, "load_outgoings", AsyncMock(return_value=OUTGOINGS)),
    ):
        async with _client(user, _a_db()) as client:
            return (await client.get("/api/crm/accounting/outgoings?state=all")).json()


@pytest.mark.asyncio
async def test_a_cost_is_tied_to_its_case_only_for_who_may_see_margins() -> None:
    for user in (OWNER, ACCOUNTANT):
        assert await _outgoings(user) == OUTGOINGS
    for user in OTHERS[:5]:
        seen = await _outgoings(user)
        assert [i["amount_idr"] for i in seen["items"]] == [40, 60]
        assert (seen["n"], seen["items"][1]["justification"]["category"]) == (1, "vendor_case")
        text = json.dumps(seen)
        assert "KLIEN" not in text and "SOMEONE" not in text and '"practice_id": 7' not in text


# ── on a real Postgres ───────────────────────────────────────────────────────


def _test_dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if not dsn or url.hostname not in {"localhost", "127.0.0.1", "::1"} or "test" not in url.path:
        pytest.skip("Requires a local test database, provided by the backend CI shard")
    return dsn


@pytest.fixture
async def migrated():
    """Migration 513 in a transaction that is rolled back, on a table with a greedy inherited grant."""
    conn = await asyncpg.connect(_test_dsn())
    outer = conn.transaction()
    await outer.start()
    role = f"split_reader_{uuid.uuid4().hex[:8]}"
    forward, rollback = split_migration_sql(SQL)
    try:
        await conn.execute("DROP TABLE IF EXISTS public.accounting_split_lists")
        await conn.execute(f"CREATE ROLE {role}")
        await conn.execute(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO {role}"
        )
        await conn.execute("CREATE TABLE public.split_control (id int)")
        await conn.execute(forward)
        await conn.execute("CREATE TEMP TABLE practice_types (code text)")
        await conn.execute("INSERT INTO practice_types VALUES ('known_code')")
        yield conn, role, forward, rollback
    finally:
        await outer.rollback()
        await conn.close()


class _OneConn:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return self

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return None


@pytest.mark.asyncio
async def test_no_inherited_role_reads_the_table(migrated) -> None:
    conn, role, forward, rollback = migrated
    can = "SELECT has_table_privilege($1, $2, 'SELECT')"
    assert await conn.fetchval(can, role, "public.split_control") is True
    assert await conn.fetchval(can, role, "public.accounting_split_lists") is False
    await conn.execute(forward)  # a second run changes nothing and passes its own check
    await conn.execute(f"GRANT SELECT ON public.accounting_split_lists TO {role}")
    await conn.execute(forward)  # and it takes back a grant made since
    assert await conn.fetchval(can, role, "public.accounting_split_lists") is False
    await conn.execute(rollback)
    assert await conn.fetchval("SELECT to_regclass('public.accounting_split_lists')") is None


@pytest.mark.asyncio
async def test_a_saved_list_comes_back_with_the_one_before_it(migrated) -> None:
    pool = _OneConn(migrated[0])
    async with _client(OWNER, pool) as client:
        assert (await client.get(URL)).json() == {"versions": [], "list": None}
        for body in (
            _payload(_row("A", partner_share_idr=50), valid_from="2030-01-01"),
            _payload(_row("A", practice_codes=["known_code"]), _row("B", partner_share_idr=None)),
            _payload(_row("A", partner_share_idr=20), _row("B", partner_share_idr=None)),
        ):
            assert (await client.post(URL, json=body)).status_code == 201
        refused = await client.post(URL, json=_payload(_row(practice_codes=["no_such_code"])))
        assert (refused.status_code, "no_such_code" in refused.text) == (422, True)

        newest = (await client.get(URL)).json()
        assert newest["versions"] == ["2031-01-01", "2030-01-01"]
        shown = newest["list"]
        assert (shown["valid_from"], shown["previous_valid_from"]) == ("2031-01-01", "2030-01-01")
        a, b = shown["rows"]
        # the correction saved last wins, beside the older date's figures
        assert (a["margin_idr"], a["previous"]["margin_idr"]) == (40, 10)
        assert (b["margin_idr"], b["previous"]) == (None, None)

        older = (await client.get(URL, params={"valid_from": "2030-01-01"})).json()["list"]
        assert (older["rows"][0]["margin_idr"], older["previous_valid_from"]) == (10, None)
        missing = (await client.get(URL, params={"valid_from": "2029-01-01"})).json()
        assert (missing["list"], missing["versions"]) == (None, newest["versions"])
    kept = await migrated[0].fetch("SELECT rows::text AS r FROM accounting_split_lists")
    assert len(kept) == 3  # nothing is overwritten
    assert all(isinstance(json.loads(r["r"]), list) for r in kept)


def test_the_migration_carries_no_row() -> None:
    forward, _ = split_migration_sql(SQL)
    assert "INSERT INTO" not in forward
