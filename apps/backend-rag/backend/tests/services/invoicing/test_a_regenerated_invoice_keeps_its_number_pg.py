"""A regenerated invoice keeps its stored number, against a real Postgres.

The real ``_resolve_issuer`` reads ``invoices.invoice_number`` and the real
``_persist_invoice`` upserts it, in a throwaway database with a synthetic, prod-shaped schema.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import pytest

from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY
from backend.services.invoicing.invoice_service import InvoiceAutomationService

pytestmark = pytest.mark.integration

STORED = "INV-202611-00123"
SCHEMA = """
CREATE TABLE practice_types (id SERIAL PRIMARY KEY, code TEXT, name TEXT);
CREATE TABLE practices (
    id SERIAL PRIMARY KEY, client_id INT, quoted_price NUMERIC, discount_amount NUMERIC,
    metadata JSONB, documents JSONB, updated_at TIMESTAMPTZ);
CREATE TABLE invoices (
    id SERIAL PRIMARY KEY, practice_id INT UNIQUE, client_id INT, invoice_number TEXT,
    invoice_source TEXT, amount_idr NUMERIC, discount_amount_idr NUMERIC,
    drive_file_id TEXT, drive_web_link TEXT, email_sent_to_client BOOLEAN,
    accounting_notified BOOLEAN, generated_at TIMESTAMPTZ, issuer_entity_key TEXT,
    issuer_routed_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ);
CREATE TABLE activity_log (
    id SERIAL PRIMARY KEY, entity_type TEXT, entity_id INT, action TEXT,
    performed_by TEXT, description TEXT);
"""


def _base_dsn() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL",
        f"postgresql://{os.environ.get('USER', 'postgres')}@localhost:5432/postgres",
    )


class _Pool:
    def __init__(self, conn: asyncpg.Connection) -> None:
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


@pytest.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    try:
        admin = await asyncpg.connect(_base_dsn(), database="postgres")
    except Exception:
        if os.environ.get("TEST_DATABASE_URL"):
            raise
        pytest.skip("no Postgres reachable for the invoice number test")
    dbname = f"keepnum_{uuid.uuid4().hex[:10]}"
    await admin.execute(f'CREATE DATABASE "{dbname}"')
    await admin.close()
    c = await asyncpg.connect(_base_dsn(), database=dbname)
    try:
        await c.execute(SCHEMA)
        await c.set_type_codec(  # as the api pool does: a dict in, a dict out
            "jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
        )
        await c.execute(
            "INSERT INTO practices (id, client_id, quoted_price, discount_amount, documents)"
            " VALUES (123, 42, 5000000, 0, '{}')"
        )
        yield c
    finally:
        await c.close()
        admin = await asyncpg.connect(_base_dsn(), database="postgres")
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)')
        finally:
            await admin.close()


def _service(conn: asyncpg.Connection) -> InvoiceAutomationService:
    with (
        patch("backend.services.invoicing.invoice_service.ServiceAccountDriveService"),
        patch("backend.services.invoicing.invoice_service.InvoiceGenerator", MagicMock()),
    ):
        return InvoiceAutomationService(_Pool(conn))  # type: ignore[arg-type]


async def _regenerate(service: InvoiceAutomationService, number_this_run: str) -> str:
    """The number-relevant part of a run: resolve, decide ONE number, persist it."""
    decision = await service._resolve_issuer(123, None)
    number = decision.existing_invoice_number or number_this_run
    info = {
        "invoice_number": number,
        "invoice_generated_at": datetime(2026, 12, 1, 9, tzinfo=timezone.utc).isoformat(),
        "email_attempted": False,
        "email_sent": False,
        "accounting_notified": False,
    }
    with patch("backend.services.invoicing.invoice_service.invalidate_crm_stats", AsyncMock()):
        await service._persist_invoice(
            123,
            info,
            "agent@example.test",
            issuer_decision=decision,
            invoice_attempt_id="attempt-1",
            run_amounts=(5_000_000.0, 0.0, 0),
        )
    return number


async def _seed_row(conn, number: str | None) -> None:
    await conn.execute(
        "INSERT INTO invoices (practice_id, client_id, invoice_number, invoice_source,"
        " amount_idr, generated_at) VALUES (123, 42, $1, 'local_pdf', 5000000, $2)",
        number,
        datetime(2026, 11, 28, tzinfo=timezone.utc),
    )


async def test_a_later_regeneration_keeps_the_stored_number_and_moves_generated_at(conn):
    await _seed_row(conn, STORED)
    number = await _regenerate(_service(conn), "INV-202612-00123")
    row = await conn.fetchrow(
        "SELECT invoice_number, generated_at, issuer_entity_key FROM invoices"
    )
    assert number == STORED
    assert row["invoice_number"] == STORED
    assert row["generated_at"].month == 12
    assert row["issuer_entity_key"] == DEFAULT_ENTITY_KEY
    log = await conn.fetchval("SELECT description FROM activity_log")
    assert STORED in log


@pytest.mark.parametrize("stored", [None, "", "  "])
async def test_a_null_or_blank_stored_number_is_replaced_by_the_minted_one(conn, stored):
    await _seed_row(conn, stored)
    number = await _regenerate(_service(conn), "INV-202612-00123")
    assert number == "INV-202612-00123"
    assert await conn.fetchval("SELECT invoice_number FROM invoices") == "INV-202612-00123"


async def test_a_stored_number_of_another_shape_is_kept(conn):
    await _seed_row(conn, "OLD/2026/77")
    number = await _regenerate(_service(conn), "INV-202612-00123")
    assert number == "OLD/2026/77"
    assert await conn.fetchval("SELECT invoice_number FROM invoices") == "OLD/2026/77"


async def _set_documents(conn, documents) -> None:
    await conn.execute("UPDATE practices SET documents = $1::jsonb WHERE id = 123", documents)


async def test_a_number_only_in_documents_is_kept_and_written_to_invoices(conn):
    await _set_documents(conn, {"invoice": {"invoice_number": STORED}})
    number = await _regenerate(_service(conn), "INV-202612-00123")
    assert number == STORED
    assert await conn.fetchval("SELECT invoice_number FROM invoices") == STORED


async def test_a_number_only_in_a_json_string_documents_is_kept(conn):
    await _set_documents(conn, json.dumps({"invoice": {"invoice_number": STORED}}))
    number = await _regenerate(_service(conn), "INV-202612-00123")
    assert number == STORED


async def test_the_invoices_number_wins_over_the_documents_number(conn):
    await _seed_row(conn, STORED)
    await _set_documents(conn, {"invoice": {"invoice_number": "INV-202610-00009"}})
    assert await _regenerate(_service(conn), "INV-202612-00123") == STORED


@pytest.mark.parametrize("bad", ["", "  ", None, 12345, ["INV-1"]])
async def test_an_unusable_documents_number_is_minted(conn, bad):
    await _set_documents(conn, {"invoice": {"invoice_number": bad}})
    assert await _regenerate(_service(conn), "INV-202612-00123") == "INV-202612-00123"
