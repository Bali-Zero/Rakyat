"""The suggested amount of a payment proof against a disposable PostgreSQL schema (synthetic data only)."""

import asyncio
import hashlib
import os
from datetime import datetime
from itertools import product
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import pytest

from backend.services.accounting import payment_proofs as proofs
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

MIGRATIONS = Path(__file__).parents[2] / "db" / "migrations_v2"
OLD = (MIGRATIONS / "471_payment_proofs.sql").read_text()
NEW = (MIGRATIONS / "476_payment_proof_suggestion.sql").read_text()
COLUMNS = ("suggested_amount_idr", "suggested_reader", "suggested_at")
SHAPE = """
CREATE TABLE clients (id BIGSERIAL PRIMARY KEY, full_name TEXT);
CREATE TABLE practices (id BIGSERIAL PRIMARY KEY, client_id BIGINT);
CREATE TABLE invoices (id BIGSERIAL PRIMARY KEY, invoice_number TEXT, practice_id BIGINT);
CREATE TABLE bank_statements (id BIGSERIAL PRIMARY KEY, account_number TEXT);
CREATE TABLE bank_transactions (id BIGSERIAL PRIMARY KEY, statement_id BIGINT, txn_date DATE, amount_idr BIGINT);
CREATE TABLE team_members (email TEXT, whatsapp TEXT, full_name TEXT, name TEXT, active BOOLEAN);
"""
WRITE_LOG = """
CREATE TABLE write_log (id bigserial PRIMARY KEY, tbl text NOT NULL, op text NOT NULL);
CREATE FUNCTION log_write() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN INSERT INTO write_log (tbl, op) VALUES (TG_TABLE_NAME, TG_OP); RETURN NULL; END $f$;
DO $do$
DECLARE t text;
BEGIN
    FOR t IN SELECT table_name FROM information_schema.tables
             WHERE table_schema = current_schema() AND table_name <> 'write_log'
    LOOP
        EXECUTE format('CREATE TRIGGER log_write AFTER INSERT OR UPDATE OR DELETE ON %I '
                       'FOR EACH ROW EXECUTE FUNCTION log_write()', t);
    END LOOP;
END $do$;
"""


def up(sql: str) -> str:
    return sql.split("-- === ROLLBACK ===")[0]


@pytest.fixture
async def bare():
    """A pool on a fresh schema holding 471 and not yet 476."""
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "payment_proofs_suggestion_" + uuid4().hex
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
        await p.execute(up(OLD))
        yield p
    finally:
        if p:
            await p.close()
        await admin.close()


@pytest.fixture
async def pool(bare):
    await bare.execute(up(NEW))
    await bare.execute(WRITE_LOG)
    return bare


def sha(n: int) -> str:
    return hashlib.sha256(str(n).encode()).hexdigest()


async def add(pool, n, *, file="f1", section="proof") -> int:
    return await pool.fetchval(
        "INSERT INTO payment_proofs (source_sha256, source_message_id, group_key, posted_at, file_mime,"
        " file_size, file_md5, drive_file_id, capture_section)"
        " VALUES ($1, $2, 'tax', $3, 'image/png', 1, $4, $5, $6) RETURNING id",
        sha(n), n, datetime.fromisoformat("2026-12-01T10:00:00+08:00"), "b" * 32, file, section,
    )  # fmt: skip


def suggestion(n, amount, *, message_id=None, reader="u4-known-1") -> proofs.Suggestion:
    return proofs.Suggestion(
        source_sha256=sha(n),
        source_message_id=n if message_id is None else message_id,
        amount_idr=amount,
        reader=reader,
    )


async def suggest(pool, n, amount, **kw):
    async with pool.acquire() as conn:
        return await proofs.suggest_amount(conn, suggestion(n, amount, **kw))


async def refused(pool, code, n, amount, **kw):
    with pytest.raises(proofs.SuggestionRefused) as err:
        await suggest(pool, n, amount, **kw)
    assert err.value.code == code


async def row(pool, proof_id) -> dict:
    return dict(await pool.fetchrow("SELECT * FROM payment_proofs WHERE id = $1", proof_id))


async def columns(pool) -> set:
    rows = await pool.fetch(
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_schema = current_schema() AND table_name = 'payment_proofs'"
    )
    return {r["column_name"] for r in rows}


async def constraints(pool) -> set:
    rows = await pool.fetch(
        "SELECT conname FROM pg_constraint WHERE conrelid = 'payment_proofs'::regclass"
    )
    return {r["conname"] for r in rows}


@pytest.mark.asyncio
async def test_the_migration_leaves_an_existing_row_unchanged_and_rolls_back_to_the_old_shape(bare):
    pid = await add(bare, 1)
    before, shape, checks = await row(bare, pid), await columns(bare), await constraints(bare)
    await bare.execute(up(NEW))
    after = await row(bare, pid)
    assert after == before | dict.fromkeys(COLUMNS)
    await bare.execute(NEW.split("-- === ROLLBACK ===")[1])
    assert await columns(bare) == shape and await constraints(bare) == checks
    assert await row(bare, pid) == before


@pytest.mark.asyncio
async def test_a_half_filled_suggestion_and_a_non_positive_amount_are_refused(pool):
    pid = await add(pool, 1)
    values = ("5", "'r'", "now()")
    halves = [m for m in product((False, True), repeat=3) if any(m) and not all(m)]
    assert len(halves) == 6
    statements = [
        ", ".join(f"{c} = {v}" for c, v, on in zip(COLUMNS, values, mask, strict=True) if on)
        for mask in halves
    ]
    statements += [
        f"suggested_amount_idr = {n}, suggested_reader = 'r', suggested_at = now()" for n in (0, -1)
    ]
    for sets in statements:
        with pytest.raises(asyncpg.CheckViolationError):
            await pool.execute(f"UPDATE payment_proofs SET {sets} WHERE id = $1", pid)  # noqa: S608


@pytest.mark.asyncio
async def test_store_resend_conflict_withdraw_and_a_new_amount(pool):
    pid = await add(pool, 1)
    assert await suggest(pool, 1, 1500000) == {"outcome": "stored", "proof_id": pid}
    first = await row(pool, pid)
    assert first["suggested_amount_idr"] == 1500000 and first["suggested_reader"] == "u4-known-1"
    assert first["suggested_at"] is not None
    again = await suggest(pool, 1, 1500000, reader="u4-known-2")
    assert again["outcome"] == "already_stored" and await row(pool, pid) == first
    await refused(pool, "suggestion_conflict", 1, 1600000)
    assert await row(pool, pid) == first
    assert (await suggest(pool, 1, None))["outcome"] == "withdrawn"
    withdrawn = await row(pool, pid)
    assert all(withdrawn[c] is None for c in COLUMNS)
    assert (await suggest(pool, 1, None))["outcome"] == "nothing_to_withdraw"
    assert (await suggest(pool, 1, 1600000, reader="u4-known-2"))["outcome"] == "stored"
    assert (await row(pool, pid))["suggested_amount_idr"] == 1600000


@pytest.mark.asyncio
async def test_unknown_unstored_mismatched_and_other_section_proofs_write_nothing(pool):
    await add(pool, 1)
    await add(pool, 2, file=None)
    await add(pool, 3, section="not_a_proof")
    since = await pool.fetchval("SELECT coalesce(max(id), 0) FROM write_log")
    await refused(pool, "proof_not_stored", 99, 5)
    await refused(pool, "proof_not_stored", 2, 5)
    await refused(pool, "proof_mismatch", 1, 5, message_id=55)
    await refused(pool, "not_a_proof", 3, 5)
    assert await pool.fetchval("SELECT count(*) FROM write_log WHERE id > $1", since) == 0


@pytest.mark.asyncio
async def test_an_attached_proof_takes_a_suggestion_and_nothing_else_changes(pool):
    await pool.execute(
        "INSERT INTO bank_transactions (id, txn_date, amount_idr) VALUES (5, '2026-12-01', 9)"
    )
    pid = await add(pool, 1)
    await pool.execute(
        "UPDATE payment_proofs SET link_invoice_id = 9, link_bank_txn_id = 5, linked_by = 'a@example.invalid',"
        " linked_at = now(), link_version = 3 WHERE id = $1",
        pid,
    )
    before = await row(pool, pid)
    since = await pool.fetchval("SELECT coalesce(max(id), 0) FROM write_log")
    assert (await suggest(pool, 1, 1500000))["outcome"] == "stored"
    assert (await suggest(pool, 1, None))["outcome"] == "withdrawn"
    assert await row(pool, pid) == before
    assert (await suggest(pool, 1, 1500000))["outcome"] == "stored"
    after = await row(pool, pid)
    assert {k: v for k, v in after.items() if k not in COLUMNS} == {
        k: v for k, v in before.items() if k not in COLUMNS
    }
    assert await pool.fetchval("SELECT count(*) FROM payment_proof_link_events") == 0
    written = await pool.fetch("SELECT DISTINCT tbl, op FROM write_log WHERE id > $1", since)
    assert {(r["tbl"], r["op"]) for r in written} == {("payment_proofs", "UPDATE")}


@pytest.mark.asyncio
async def test_two_different_amounts_at_the_same_time_give_one_stored_and_one_conflict(pool):
    pid = await add(pool, 1)
    async with pool.acquire() as first, pool.acquire() as second:
        outer = first.transaction()
        await outer.start()
        assert (await proofs.suggest_amount(first, suggestion(1, 100)))["outcome"] == "stored"
        late = asyncio.create_task(proofs.suggest_amount(second, suggestion(1, 200)))
        for _ in range(200):
            waiting = await pool.fetchval(
                "SELECT wait_event_type FROM pg_stat_activity WHERE pid = $1",
                second.get_server_pid(),
            )
            if waiting == "Lock" or late.done():
                break
            await asyncio.sleep(0.02)
        assert waiting == "Lock"
        await outer.commit()
        with pytest.raises(proofs.SuggestionRefused) as err:
            await late
        assert err.value.code == "suggestion_conflict"
    assert (await row(pool, pid))["suggested_amount_idr"] == 100


@pytest.mark.asyncio
async def test_the_list_gives_the_amount_only_with_a_stored_file(pool):
    stored, unstored, plain = await add(pool, 1), await add(pool, 2, file=None), await add(pool, 3)
    await suggest(pool, 1, 1500000)
    await pool.execute(
        "UPDATE payment_proofs SET suggested_amount_idr = 5, suggested_reader = 'r', suggested_at = now()"
        " WHERE id = $1",
        unstored,
    )
    async with pool.acquire() as conn:
        cards = await proofs.list_proofs(conn, "to_link")
    assert {c["id"]: c["suggested_amount_idr"] for c in cards} == {
        stored: 1500000,
        unstored: None,
        plain: None,
    }
    assert type(next(c for c in cards if c["id"] == stored)["suggested_amount_idr"]) is int
