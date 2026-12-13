"""The first and last bank movement day per account, on a disposable PostgreSQL schema (synthetic data only)."""

import os
from datetime import date
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.services.accounting import payment_proofs as proofs

COMPANIES = [
    "PT BAYU BALI NOL",
    "PT BALI NOL KONSULTAN",
    "PT BALI NOL IMPRESARIAT",
    "CV BAYU SANTERO",
]
OUTSIDE = "Unassigned bank account"


@pytest.fixture
async def conn():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "payment_proofs_span_" + uuid4().hex
    c = await asyncpg.connect(dsn)
    try:
        await c.execute(f'CREATE SCHEMA "{schema}"')
        await c.execute(f'SET search_path TO "{schema}"')
        await c.execute(
            "CREATE TABLE bank_statements (id BIGSERIAL PRIMARY KEY, account_number TEXT,"
            " period_start DATE, period_end DATE)"
        )
        yield c
    finally:
        await c.close()


async def statements(conn, *rows) -> None:
    await conn.executemany(
        "INSERT INTO bank_statements (account_number, period_start, period_end) VALUES ($1, $2, $3)",
        rows,
    )


def day(month: int, d: int) -> date:
    return date(2026, month, d)


def spans(rows) -> list[tuple]:
    return [(r["account"], r["first_day"], r["last_day"]) for r in rows]


@pytest.mark.asyncio
async def test_no_statement_gives_every_company_with_nulls_and_no_outside_row(conn):
    assert spans(await proofs.movement_span(conn)) == [(name, None, None) for name in COMPANIES]


@pytest.mark.asyncio
async def test_first_and_last_day_over_the_statements_of_each_company(conn):
    await statements(
        conn,
        ("800198149700", day(11, 3), day(11, 28)),
        ("800198149700", day(10, 5), day(10, 30)),
        ("800198149700", None, None),
        ("1750002424074-IDR", day(12, 1), day(12, 9)),
        ("1750002424074", day(9, 2), day(9, 4)),
        ("01237845699", day(8, 1), None),
        ("0123-7845-699", None, day(8, 20)),
    )
    out = await proofs.movement_span(conn)
    assert spans(out) == [
        ("PT BAYU BALI NOL", "2026-10-05", "2026-11-28"),
        ("PT BALI NOL KONSULTAN", "2026-08-01", "2026-08-20"),
        ("PT BALI NOL IMPRESARIAT", "2026-09-02", "2026-12-09"),
        ("CV BAYU SANTERO", None, None),
    ]
    assert all(set(r) == {"account", "first_day", "last_day"} for r in out)


@pytest.mark.asyncio
async def test_each_account_outside_the_registry_has_its_own_row_in_account_order(conn):
    await statements(
        conn,
        ("0000000002", day(12, 16), day(12, 30)),
        ("0000000001", day(12, 1), day(12, 15)),
        ("0000000001-IDR", day(11, 20), day(11, 21)),
        ("0000000003", None, None),
    )
    assert spans(await proofs.movement_span(conn))[4:] == [
        (OUTSIDE, "2026-11-20", "2026-12-15"),
        (OUTSIDE, "2026-12-16", "2026-12-30"),
        (OUTSIDE, None, None),
    ]
