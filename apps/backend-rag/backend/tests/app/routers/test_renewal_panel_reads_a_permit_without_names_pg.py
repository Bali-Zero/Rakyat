"""The renewal panel accepts a permit reading that carries no name, by its passport number.

Real statement on real tables with invented rows; legacy readings keep their name and
sponsor checks.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch
from urllib.parse import urlparse
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.services.crm.renewal_conflicts import renewal_document_checks

_DB_URL = os.environ.get("TEST_DATABASE_URL")


def _is_safe_test_database(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    name = re.sub(r"_gw\\d+$", "", parsed.path.lstrip("/"))
    return parsed.hostname in {"localhost", "127.0.0.1"} and (
        name == "test" or name.endswith("_test")
    )


pytestmark = pytest.mark.skipif(
    not _is_safe_test_database(_DB_URL), reason="needs a local test database"
)

_TABLES = """
CREATE TABLE clients (id integer PRIMARY KEY, full_name text, passport_number text,
    visa_expiry_date date, current_visa_sponsor text, status text, deleted_at timestamptz,
    assigned_to text);
CREATE TABLE practice_types (id integer PRIMARY KEY, category text);
CREATE TABLE practices (id integer PRIMARY KEY, client_id integer, practice_type_id integer,
    family_member_id integer, status text, assigned_to text);
CREATE TABLE documents (id integer PRIMARY KEY, client_id integer, practice_id integer,
    family_member_id integer, document_type text, document_category text, status text,
    is_archived boolean, deleted_at timestamptz, ocr_status text, ocr_extracted_data jsonb,
    issue_date date, expiry_date date, file_id text, content_hash text,
    created_at timestamptz DEFAULT now());
INSERT INTO clients VALUES
    (1, 'Synthetic Holder', 'x-123 4567', '2027-03-22', 'PT Synthetic', 'active', NULL, NULL);
INSERT INTO practice_types VALUES (1, 'visa');
INSERT INTO practices VALUES (1, 1, 1, NULL, 'completed', NULL);
"""
_NAMES = {"full_name": "Synthetic Holder", "sponsor": "PT Synthetic"}


@pytest_asyncio.fixture
async def conn() -> AsyncGenerator[asyncpg.Connection, None]:
    schema = "renewal_panel_" + uuid4().hex
    db = await asyncpg.connect(_DB_URL)
    await db.execute(f'CREATE SCHEMA "{schema}"')
    await db.execute(f'SET search_path TO "{schema}"')
    try:
        await db.execute(_TABLES)
        yield db
    finally:
        await db.execute(f'DROP SCHEMA "{schema}" CASCADE')
        await db.close()


async def _add(
    conn: asyncpg.Connection, doc_id: int, kind: str, issue: str, expiry: str, extra: dict[str, Any]
) -> None:
    raw = {"visa_type": kind, "issue_date": issue, "expiry_date": expiry, **extra}
    await conn.execute(
        """INSERT INTO documents (id, client_id, practice_id, document_type, document_category,
               status, ocr_status, ocr_extracted_data, issue_date, expiry_date, file_id, content_hash)
           VALUES ($1, 1, 1, 'visa', 'immigration', 'active', 'completed', $2::text::jsonb, $3, $4,
               $5, $5)""",
        doc_id,
        json.dumps({"file_id": f"f{doc_id}", "raw_response": raw}),
        date.fromisoformat(issue),
        date.fromisoformat(expiry),
        f"f{doc_id}",
    )


async def _pairs(conn: asyncpg.Connection, permit: dict[str, Any]) -> list[tuple[int, int]]:
    await _add(conn, 1, "VISIT VISA", "2026-09-22", "2027-03-22", _NAMES)
    await _add(conn, 2, "VISIT STAY PERMIT", "2026-12-01", "2027-01-20", permit)
    with patch(
        "backend.services.crm.renewal_conflicts.ensure_client_pools_validated", new=AsyncMock()
    ):
        pairs, _ = await renewal_document_checks(
            conn, {"role": "admin"}, None, date(2026, 12, 15), date(2027, 2, 15)
        )
    return [(p["permit_id"], p["visa_id"]) for p in pairs]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("permit", "shown"),
    [
        ({"passport_number": "X1234567"}, True),
        ({"passport_number": "X1234568"}, False),
        ({"passport_number": None}, False),
        ({}, False),
        (_NAMES, True),
        ({**_NAMES, "full_name": "Someone Else"}, False),
        ({"full_name": "Synthetic Holder", "passport_number": "X1234567"}, False),
    ],
)
async def test_a_permit_is_matched_by_passport_or_by_the_legacy_names(
    conn: asyncpg.Connection, permit: dict[str, Any], shown: bool
) -> None:
    assert await _pairs(conn, permit) == ([(2, 1)] if shown else [])
