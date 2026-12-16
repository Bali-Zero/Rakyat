"""The delivery readers see the effective link review the way the admin page and the writer do.

`confirmed_passport_relations` reads the latest review of a client over the member set of a
survivor (the subject plus every row merged into it), as `record_review` does. Real Postgres,
per-test schema, tables from the forward halves of migrations 361, 365, 367, 371 and 372.
Synthetic people, example.test addresses and invented passport ids only.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio

from backend.db.migration_base import split_migration_sql
from backend.services.crm.related_birth_dates import confirmed_passport_relations
from backend.services.crm.related_link_reviews import record_review

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
FILES = (
    "361_related_subjects_registry.sql",
    "365_related_subject_names.sql",
    "367_related_subject_links.sql",
    "371_related_subject_birth_dates.sql",
    "372_related_subject_link_reviews.sql",
)
BORN = date(1990, 5, 17)
T0 = datetime(2026, 11, 1, 3, tzinfo=UTC)
C, D = 101, 202
PASSPORT = "TEST10001"


@pytest_asyncio.fixture
async def conn() -> AsyncIterator[asyncpg.Connection]:
    expected = os.environ.get("NUZ_UNIVERSAL_PG_SYSTEM_ID")
    dsn = os.environ.get("NUZ_UNIVERSAL_PG_DSN")
    if not expected or not dsn:
        pytest.skip("Requires mandate-owned disposable PostgreSQL")
    admin = await asyncpg.connect(dsn)
    schema = "confirmed_rel_" + uuid4().hex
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


async def _subject(
    conn: asyncpg.Connection, name: str, passport: str | None = None, *, born: bool = True
) -> int:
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
    if born:
        await conn.execute(
            "INSERT INTO related_subject_birth_dates"
            " (subject_id, birth_date, document_sha256, document_kind, basis, evidence, created_by)"
            " VALUES ($1, $2, $3, 'passport_data_page', 'identity_document', '{}'::jsonb,"
            " 'test@example.test')",
            sid,
            BORN,
            "a" * 64,
        )
    return sid


async def _link(conn: asyncpg.Connection, subject_id: int, client_id: int) -> None:
    await conn.execute(
        "INSERT INTO related_subject_links (subject_id, client_id, basis, evidence, created_by)"
        " VALUES ($1, $2, 'manual', '{}'::jsonb, 'test@example.test')",
        subject_id,
        client_id,
    )


async def _review(
    conn: asyncpg.Connection,
    subject_id: int,
    client_id: int,
    decision: str,
    relation: str | None,
    when: datetime,
) -> None:
    await conn.execute(
        "INSERT INTO related_subject_link_reviews"
        " (subject_id, client_id, decision, relation, decided_by, created_at)"
        " VALUES ($1, $2, $3, $4, 'admin@example.test', $5)",
        subject_id,
        client_id,
        decision,
        relation,
        when,
    )


async def _merge(conn: asyncpg.Connection, duplicate: int, survivor: int) -> None:
    await conn.execute(
        "UPDATE related_subjects SET merged_into=$1 WHERE id=$2", survivor, duplicate
    )


async def _merged_case(
    conn: asyncpg.Connection, rejection_at: datetime, *, rejection_client: int = C
) -> tuple[int, int]:
    """A survivor confirmed 'self' for C at T0, and a duplicate rejected at ``rejection_at``."""
    survivor = await _subject(conn, "Ayu Test", PASSPORT)
    await _link(conn, survivor, C)
    await _review(conn, survivor, C, "confirmed", "self", T0)
    duplicate = await _subject(conn, "Ayu Test Duplicate", None, born=False)
    await _link(conn, duplicate, C)
    await _review(conn, duplicate, rejection_client, "rejected", None, rejection_at)
    await _merge(conn, duplicate, survivor)
    return survivor, duplicate


async def _rows(conn: asyncpg.Connection, client_id: int = C, passport: str = PASSPORT):
    return await confirmed_passport_relations(conn, client_id, passport, BORN)


async def test_confirmed_self_without_merged_rows_is_returned(conn):
    survivor = await _subject(conn, "Ayu Test", PASSPORT)
    await _link(conn, survivor, C)
    await _review(conn, survivor, C, "confirmed", "self", T0)
    rows = await _rows(conn)
    assert [(r["display_name"], r["relation"]) for r in rows] == [("Ayu Test", "self")]


async def test_later_rejection_on_a_merged_in_row_wins(conn):
    await _merged_case(conn, T0 + timedelta(days=1))
    assert await _rows(conn) == []


async def test_earlier_rejection_on_a_merged_in_row_loses_to_the_confirmation(conn):
    await _merged_case(conn, T0 - timedelta(days=1))
    rows = await _rows(conn)
    assert [r["relation"] for r in rows] == ["self"]


async def test_confirmation_on_a_merged_in_row_counts_when_the_survivor_has_none(conn):
    survivor = await _subject(conn, "Budi Test", PASSPORT)
    duplicate = await _subject(conn, "Budi Test Duplicate", None, born=False)
    await _link(conn, duplicate, C)
    await _review(conn, duplicate, C, "confirmed", "child", T0)
    await _merge(conn, duplicate, survivor)
    rows = await _rows(conn)
    assert [r["relation"] for r in rows] == ["child"]


async def test_rejection_for_another_client_does_not_touch_this_client(conn):
    await _merged_case(conn, T0 + timedelta(days=1), rejection_client=D)
    rows = await _rows(conn)
    assert [r["relation"] for r in rows] == ["self"]


async def test_a_merged_away_row_asked_by_its_own_passport_gives_nothing(conn):
    survivor = await _subject(conn, "Citra Test", PASSPORT)
    duplicate = await _subject(conn, "Citra Test Duplicate", "TEST10002")
    await _link(conn, duplicate, C)
    await _review(conn, duplicate, C, "confirmed", "self", T0)
    await _merge(conn, duplicate, survivor)
    assert await _rows(conn, passport="TEST10002") == []


async def test_reader_and_writer_agree_on_the_effective_review(conn):
    survivor, _ = await _merged_case(conn, T0 + timedelta(days=1))
    answer = await record_review(
        conn,
        subject_id=survivor,
        client_id=C,
        decision="rejected",
        relation=None,
        decided_by="admin@example.test",
    )
    assert answer["outcome"] == "unchanged"
    assert await _rows(conn) == []
