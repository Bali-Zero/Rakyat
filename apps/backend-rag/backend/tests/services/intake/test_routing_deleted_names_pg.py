"""A deleted client is never proposed by name (real PostgreSQL, invented names)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio

from backend.services.intake import routing


@pytest_asyncio.fixture
async def book() -> AsyncIterator[asyncpg.Connection]:
    try:
        conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"test database not reachable: {type(exc).__name__}")
    # Temporary tables hide the ones of the schema and go away with the connection.
    await conn.execute(
        """
        CREATE EXTENSION IF NOT EXISTS pg_trgm;
        CREATE TEMP TABLE clients (id int, full_name text, deleted_at timestamptz);
        CREATE TEMP TABLE companies (id int, company_name text);
        INSERT INTO clients VALUES
            (1, 'Testa Mariana', now()), (2, 'TESTA MARIANA', now()),
            (3, 'Testa Mariana', NULL), (4, 'Gone Person', now()),
            (5, 'Alpha Twin', NULL), (6, 'ALPHA TWIN', NULL);
        INSERT INTO companies VALUES (1, 'PT Invented Works');
        """
    )
    yield conn
    await conn.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("TESTA MARIANA", {3}),  # two deleted ones took both places
        ("Gone Person", set()),
        ("Alpha Twin", {5, 6}),  # two live ones are still a doubt
    ],
)
async def test_only_live_clients_are_proposed(
    book: asyncpg.Connection, name: str, expected: set[int]
) -> None:
    found = await routing._match_fuzzy_name(book, "clients", "full_name", name)
    assert {c["id"] for c in found} == expected
    by_folder = await routing._match_folder_name(book, f"{name}/scan.pdf")
    assert {c["id"] for c in by_folder} == expected


@pytest.mark.asyncio
async def test_companies_have_no_deletion_mark(book: asyncpg.Connection) -> None:
    found = await routing._match_fuzzy_name(book, "companies", "company_name", "PT Invented Works")
    assert [c["id"] for c in found] == [1]
