"""Reading the payment proofs against a disposable PostgreSQL schema (synthetic data only)."""

import hashlib
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.services.accounting import payment_proofs as proofs
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

MIGRATIONS = Path(__file__).parents[2] / "db" / "migrations_v2"
SHAPE = """
CREATE TABLE clients (id BIGSERIAL PRIMARY KEY, full_name TEXT);
CREATE TABLE practices (id BIGSERIAL PRIMARY KEY, client_id BIGINT);
CREATE TABLE invoices (id BIGSERIAL PRIMARY KEY, invoice_number TEXT, practice_id BIGINT);
CREATE TABLE bank_statements (id BIGSERIAL PRIMARY KEY, account_number TEXT);
CREATE TABLE bank_transactions (id BIGSERIAL PRIMARY KEY, statement_id BIGINT, txn_date DATE, amount_idr BIGINT);
CREATE TABLE team_members (email TEXT, whatsapp TEXT, full_name TEXT, name TEXT, active BOOLEAN);
"""
INSERT = (
    "INSERT INTO payment_proofs (source_sha256, source_message_id, group_key, posted_at, poster_name,"
    " poster_phone, poster_email, caption, file_mime, file_size, file_md5, drive_file_id, capture_section)"
    " VALUES ($1, 1, $2, $3::timestamptz, $4, $5, $6, $7::jsonb, 'image/png', 1, $8, $9, $10) RETURNING id"
)


def sha(n: int) -> str:
    return hashlib.sha256(str(n).encode()).hexdigest()


async def add(pool, n, *, group="tax", at="2026-12-01T10:00:00+08:00", name="Sender A", phone=None,
              email=None, caption=None, file="f1", section="proof"):  # fmt: skip
    return await pool.fetchval(
        INSERT, sha(n), group, datetime.fromisoformat(at), name, phone, email, [] if caption is None else caption, "b" * 32, file, section
    )


@pytest.fixture
async def pool():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "payment_proofs_read_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    p = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        p = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=4,
            init=init_prod_shaped_connection,
            statement_cache_size=0,
            server_settings={"search_path": schema},
        )
        await p.execute(SHAPE)
        for name in ("471_payment_proofs.sql", "476_payment_proof_suggestion.sql"):
            await p.execute((MIGRATIONS / name).read_text().split("-- === ROLLBACK ===")[0])
        yield p
    finally:
        if p:
            await p.close()
        await admin.close()


@pytest.mark.asyncio
async def test_to_link_lists_every_unattached_proof_newest_first_and_only_proofs(pool):
    old = await add(pool, 1, at="2026-12-01T10:00:00+08:00", group="tax")
    new = await add(pool, 2, at="2026-12-02T10:00:00+08:00", group="bni", file=None)
    await add(pool, 3, section="not_a_proof")
    attached = await add(pool, 4)
    await pool.execute("UPDATE payment_proofs SET link_invoice_id = 9 WHERE id = $1", attached)
    async with pool.acquire() as conn:
        to_link = await proofs.list_proofs(conn, "to_link")
        linked = await proofs.list_proofs(conn, "linked")
    assert [r["id"] for r in to_link] == [new, old]
    assert [r["group"] for r in to_link] == ["BNI payments group", "Tax payments group"]
    assert [r["has_file"] for r in to_link] == [False, True]
    assert [r["id"] for r in linked] == [attached]
    assert to_link[0]["link"] is None and linked[0]["link"]["invoice"]["number"] is None


@pytest.mark.asyncio
async def test_the_other_posts_are_listed_apart_and_never_in_the_proof_lists(pool):
    proof = await add(pool, 1)
    other = await add(pool, 2, section="not_a_proof", caption=[{"seconds": 3, "text": "synthetic note", "attached": True}], at="2026-12-03T10:00:00+08:00")
    older = await add(pool, 3, section="not_a_proof", group="bni", file=None)
    async with pool.acquire() as conn:
        rows = await proofs.list_proofs(conn, "other")
        assert [r["id"] for r in await proofs.list_proofs(conn, "to_link")] == [proof]
        assert [r["id"] for r in await proofs.list_proofs(conn, "linked")] == []
    assert [r["id"] for r in rows] == [other, older]
    assert rows[0]["caption"] == [{"text": "synthetic note", "with_file": True, "seconds": 3}]
    assert rows[1]["has_file"] is False and rows[0]["link"] is None


@pytest.mark.asyncio
async def test_a_proof_whose_transfer_is_deleted_goes_back_to_to_link(pool):
    await pool.execute("INSERT INTO bank_transactions (id, txn_date, amount_idr) VALUES (5, '2026-12-01', 1000)")
    pid = await add(pool, 1)
    await pool.execute("UPDATE payment_proofs SET link_bank_txn_id = 5 WHERE id = $1", pid)
    async with pool.acquire() as conn:
        assert await proofs.list_proofs(conn, "to_link") == []
        row = (await proofs.list_proofs(conn, "linked"))[0]
    assert row["link"]["transfer"]["day"] == "2026-12-01" and row["link"]["invoice"] is None
    await pool.execute("DELETE FROM bank_transactions WHERE id = 5")
    async with pool.acquire() as conn:
        assert [r["id"] for r in await proofs.list_proofs(conn, "to_link")] == [pid]


@pytest.mark.asyncio
async def test_sender_is_the_team_member_on_a_phone_or_email_match_else_the_whatsapp_name(pool):
    await pool.execute(
        "INSERT INTO team_members VALUES ('member-a@example.invalid', '+62 000 000 0002', 'Member A', NULL, true),"
        " ('gone@example.invalid', '+620000000003', 'Gone', NULL, false)"
    )
    await add(pool, 1, name="push name", phone="+620000000002")
    await add(pool, 2, name="push name 2", email="MEMBER-A@example.invalid")
    await add(pool, 3, name="Stranger", phone="+620000000009")
    await add(pool, 4, name="Left", phone="+620000000003")
    async with pool.acquire() as conn:
        senders = {r["sender"] for r in await proofs.list_proofs(conn, "to_link")}
    assert senders == {"Member A", "Stranger", "Left"}


@pytest.mark.asyncio
async def test_no_phone_and_no_stored_reference_reach_the_list(pool):
    await add(pool, 1, phone="+620000000001", caption=[{"seconds": 3, "text": "synthetic caption 1", "attached": True}])
    async with pool.acquire() as conn:
        row = (await proofs.list_proofs(conn, "to_link"))[0]
    assert "+62" not in repr(row) and "drive" not in repr(row).lower()
    assert row["caption"] == [{"text": "synthetic caption 1", "with_file": True, "seconds": 3}]
