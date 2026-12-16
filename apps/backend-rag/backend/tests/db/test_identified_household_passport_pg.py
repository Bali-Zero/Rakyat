"""A review that a later one superseded no longer disputes the family-invoice identity.

`identified_household_passport` computes `disputed` over the effective review of each client
(latest (created_at, id)) on the member set of the subject, never over the whole history. Real
Postgres, per-test schema, tables from the forward halves of migrations 361, 362, 367 and 372.
Synthetic people, example.test addresses and invented passport ids only.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.services.crm.related_registry_read import identified_household_passport

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
FILES = (
    "361_related_subjects_registry.sql",
    "362_related_documents.sql",
    "367_related_subject_links.sql",
    "372_related_subject_link_reviews.sql",
)
T0 = datetime(2026, 11, 1, 3, tzinfo=UTC)
DAY = timedelta(days=1)
C, D = 101, 202
PASSPORT = "TEST10001"
SHA = "b" * 64


@pytest_asyncio.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    if not expected or not dsn:
        pytest.skip("Requires mandate-owned disposable PostgreSQL")
    admin = await asyncpg.connect(dsn)
    schema = "identified_hh_" + uuid4().hex
    created = None
    try:
        identity = await admin.fetchrow(
            "SELECT current_database() AS db, system_identifier::text AS system_id "
            "FROM pg_control_system()"
        )
        if dict(identity) != {"db": "universal_db_test", "system_id": expected}:
            pytest.fail("Refusing a database outside this disposable test cluster")
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        created = await asyncpg.connect(dsn, server_settings={"search_path": schema})
        for name in FILES:
            up, _ = split_migration_sql((MIGRATIONS / name).read_text(encoding="utf-8"))
            await created.execute(up)
        yield created
    finally:
        if created is not None:
            await created.close()
        await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await admin.close()


async def _subject(conn: asyncpg.Connection, name: str, passport: str | None = None) -> int:
    sid = await conn.fetchval(
        "INSERT INTO related_subjects (kind, display_name, evidence, created_by)"
        " VALUES ('person', $1, '{}'::jsonb, 'test@example.test') RETURNING id",
        name,
    )
    if passport:
        await conn.execute(
            "INSERT INTO related_subject_identifiers"
            " (id_type, id_norm, id_raw, norm_version, subject_id)"
            " VALUES ('passport', $1, $1, 1, $2)",
            passport,
            sid,
        )
    return sid


async def _review(
    conn: asyncpg.Connection, subject_id: int, client_id: int, decision: str, when: datetime
) -> None:
    await conn.execute(
        "INSERT INTO related_subject_link_reviews"
        " (subject_id, client_id, decision, relation, decided_by, created_at)"
        " VALUES ($1, $2, $3, $4, 'admin@example.test', $5)",
        subject_id,
        client_id,
        decision,
        "self" if decision == "confirmed" else None,
        when,
    )


async def _disputed(conn: asyncpg.Connection, client_id: int = C) -> bool:
    rows = await identified_household_passport(conn, client_id, PASSPORT, SHA)
    assert len(rows) == 1
    return rows[0]["disputed"]


async def test_no_review_does_not_dispute(conn):
    await _subject(conn, "Ayu Test", PASSPORT)
    assert await _disputed(conn) is False


async def test_one_confirmed_review_does_not_dispute(conn):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "confirmed", T0)
    assert await _disputed(conn) is False


async def test_one_rejected_review_disputes(conn):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "rejected", T0)
    assert await _disputed(conn) is True


async def test_rejection_superseded_by_a_confirmation_does_not_dispute(conn):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "rejected", T0)
    await _review(conn, sid, C, "confirmed", T0 + DAY)
    assert await _disputed(conn) is False


async def test_confirmation_superseded_by_a_rejection_disputes(conn):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "confirmed", T0)
    await _review(conn, sid, C, "rejected", T0 + DAY)
    assert await _disputed(conn) is True


@pytest.mark.parametrize("decision", ["confirmed", "rejected"])
async def test_a_review_for_another_client_disputes(conn, decision):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "confirmed", T0)
    await _review(conn, sid, D, decision, T0)
    assert await _disputed(conn) is True


@pytest.mark.parametrize(
    ("rejection_at", "expected"), [(T0 + DAY, True), (T0 - DAY, False)], ids=["after", "before"]
)
async def test_a_review_on_a_merged_in_row_is_part_of_the_member_set(conn, rejection_at, expected):
    survivor = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, survivor, C, "confirmed", T0)
    duplicate = await _subject(conn, "Ayu Test Duplicate")
    await _review(conn, duplicate, C, "rejected", rejection_at)
    await conn.execute(
        "UPDATE related_subjects SET merged_into=$1 WHERE id=$2", survivor, duplicate
    )
    assert await _disputed(conn) is expected


async def test_same_created_at_the_higher_id_wins(conn):
    sid = await _subject(conn, "Ayu Test", PASSPORT)
    await _review(conn, sid, C, "rejected", T0)
    await _review(conn, sid, C, "confirmed", T0)
    assert await _disputed(conn) is False
    await _review(conn, sid, C, "rejected", T0)
    assert await _disputed(conn) is True
