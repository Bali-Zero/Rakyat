"""Attaching a payment proof by hand against a disposable PostgreSQL schema (synthetic data only).

The attach is evidence only: the only rows written are the proof's own link columns and its append-only
history. A write log (a trigger on every table of the schema) and an md5 snapshot of every money table prove it.
"""

import asyncio
import hashlib
import os
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import httpx
import pytest
from fastapi import FastAPI

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting_proofs as routes
from backend.services.accounting import payment_proofs as proofs
from backend.tests.fixtures.prod_shaped_pool import init_prod_shaped_connection

MIGRATIONS = Path(__file__).parents[2] / "db" / "migrations_v2"
SHAPE = """
CREATE TABLE clients (id BIGSERIAL PRIMARY KEY, full_name TEXT);
CREATE TABLE practices (id BIGSERIAL PRIMARY KEY, client_id BIGINT);
CREATE TABLE cases (id BIGSERIAL PRIMARY KEY, status TEXT);
CREATE TABLE invoices (id BIGSERIAL PRIMARY KEY, invoice_number TEXT, practice_id BIGINT, amount_idr NUMERIC,
    paid_date TIMESTAMPTZ, paid_amount_idr BIGINT, generated_at TIMESTAMPTZ, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE bank_statements (id BIGSERIAL PRIMARY KEY, account_number TEXT);
CREATE TABLE bank_transactions (id BIGSERIAL PRIMARY KEY, statement_id BIGINT, txn_date DATE, amount_idr BIGINT,
    direction TEXT NOT NULL DEFAULT 'credit', reconciled_status TEXT NOT NULL DEFAULT 'unmatched',
    matched_invoice_id BIGINT, matched_practice_id BIGINT);
CREATE TABLE reconciliation_log (id BIGSERIAL PRIMARY KEY, bank_txn_id BIGINT, invoice_ids JSONB, note TEXT);
CREATE TABLE weekly_cashout (id BIGSERIAL PRIMARY KEY, linked_invoice_id BIGINT, linked_bank_txn_id BIGINT, amount_idr BIGINT);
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
MONEY = (
    "invoices", "bank_transactions", "bank_statements", "reconciliation_log", "weekly_cashout",
    "practices", "clients", "cases", "team_members",
)  # fmt: skip


@pytest.fixture
async def pool():
    dsn = os.getenv("TEST_DATABASE_URL", "")
    url = urlsplit(dsn)
    if url.hostname not in ("localhost", "127.0.0.1", "::1") or "test" not in url.path:
        pytest.skip("Requires a local disposable test database")
    schema = "payment_proofs_attach_" + uuid4().hex
    admin = await asyncpg.connect(dsn)
    p = None
    try:
        await admin.execute(f'CREATE SCHEMA "{schema}"')
        # Built the production way: the same init hook (the jsonb codec) every production pool registers.
        p = await asyncpg.create_pool(
            dsn,
            min_size=1,
            max_size=6,
            server_settings={"search_path": schema},
            init=init_prod_shaped_connection,
            statement_cache_size=0,
            max_inactive_connection_lifetime=30.0,
        )
        await p.execute(SHAPE)
        for name in ("471_payment_proofs.sql", "476_payment_proof_suggestion.sql"):
            await p.execute((MIGRATIONS / name).read_text().split("-- === ROLLBACK ===")[0])
        await p.execute(WRITE_LOG)
        yield p
    finally:
        if p:
            await p.close()
        await admin.close()


def sha(n: int) -> str:
    return hashlib.sha256(str(n).encode()).hexdigest()


async def seed(pool) -> dict:
    """Two proofs, two invoices (one paid), credits on two accounts, one debit; ids returned."""
    await pool.execute(
        "INSERT INTO clients (id, full_name) VALUES (1, 'Client A'), (2, 'Client 100%_B')"
    )
    await pool.execute("INSERT INTO practices (id, client_id) VALUES (1, 1), (2, 2)")
    await pool.execute("INSERT INTO cases (id, status) VALUES (1, 'waiting')")
    await pool.execute(
        "INSERT INTO invoices (id, invoice_number, practice_id, amount_idr, paid_date, generated_at) VALUES"
        " (1, 'INV-SYN-1', 1, 1000000, NULL, '2026-12-01'), (2, 'INV-SYN-2', 2, 2000000, now(), '2026-11-20')"
    )
    await pool.execute(
        "INSERT INTO bank_statements (id, account_number) VALUES (1, '0000000001'), (2, '0000000002')"
    )
    await pool.execute(
        "INSERT INTO bank_transactions (id, statement_id, txn_date, amount_idr, direction, reconciled_status) VALUES"
        " (1, 1, '2026-12-01', 1000000, 'credit', 'unmatched'),"
        " (2, 2, '2026-12-02', 2000000, 'credit', 'matched'),"
        " (3, 1, '2026-12-02', 500000, 'debit', 'unmatched')"
    )
    await pool.execute(
        "INSERT INTO reconciliation_log (id, bank_txn_id, note) VALUES (1, 2, 'synthetic')"
    )
    await pool.execute(
        "INSERT INTO weekly_cashout (id, linked_invoice_id, linked_bank_txn_id, amount_idr) VALUES (1, 2, 2, 2000000)"
    )
    ids = []
    for n in (1, 2):
        ids.append(
            await pool.fetchval(
                "INSERT INTO payment_proofs (source_sha256, source_message_id, group_key, posted_at, file_mime,"
                " file_size, file_md5) VALUES ($1, $2, 'tax', $3, 'image/png', 1, $4) RETURNING id",
                sha(n), n, datetime.fromisoformat("2026-12-01T10:00:00+08:00"), "b" * 32,
            )
        )  # fmt: skip
    return {"p1": ids[0], "p2": ids[1]}


async def snapshot(pool) -> dict:
    out = {}
    for t in MONEY:
        out[t] = await pool.fetchrow(
            f"SELECT count(*) AS n, md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) AS h FROM {t} x"  # noqa: S608
        )
    return {k: tuple(v) for k, v in out.items()}


async def mark(pool) -> int:
    return await pool.fetchval("SELECT coalesce(max(id), 0) FROM write_log")


async def writes_since(pool, since: int) -> set:
    rows = await pool.fetch("SELECT DISTINCT tbl, op FROM write_log WHERE id > $1", since)
    return {(r["tbl"], r["op"]) for r in rows}


async def version(pool, pid) -> int:
    return await pool.fetchval("SELECT link_version FROM payment_proofs WHERE id = $1", pid)


async def link(pool, pid, **kw):
    async with pool.acquire() as c:
        return await proofs.link_proof(
            c,
            pid,
            kw.get("invoice"),
            kw.get("txn"),
            await version(pool, pid),
            "asya@example.invalid",
        )


async def unlink(pool, pid, what):
    async with pool.acquire() as c:
        return await proofs.unlink_proof(
            c, pid, what, await version(pool, pid), "asya@example.invalid"
        )


@pytest.mark.asyncio
async def test_money_tables_are_identical_before_and_after_attach_and_detach(pool):
    ids = await seed(pool)
    before, since = await snapshot(pool), await mark(pool)
    p1, p2 = ids["p1"], ids["p2"]
    await link(pool, p1, invoice=1)
    await link(pool, p1, txn=1)
    await unlink(pool, p1, "invoice")
    await unlink(pool, p1, "bank_txn")
    await link(
        pool, p2, invoice=2, txn=2
    )  # the paid invoice and the reconciled credit of another account
    await unlink(pool, p2, "bank_txn")
    await unlink(pool, p2, "invoice")
    assert await snapshot(pool) == before
    # Nothing but the proof's own columns and its append-only history was written, by any statement.
    assert await writes_since(pool, since) == {
        ("payment_proofs", "UPDATE"),
        ("payment_proof_link_events", "INSERT"),
    }


@pytest.mark.asyncio
async def test_attach_to_an_invoice_and_to_a_credit_then_undo_puts_the_proof_back_under_to_link(
    pool,
):
    ids = await seed(pool)
    async with pool.acquire() as c:
        card = await proofs.link_proof(c, ids["p1"], 1, None, 0, "asya@example.invalid")
    assert card["version"] == 1 and card["link"]["invoice"] == {
        "number": "INV-SYN-1",
        "client": "Client A",
    }
    assert card["link"]["transfer"] is None
    async with pool.acquire() as c:
        assert [r["id"] for r in await proofs.list_proofs(c, "to_link")] == [ids["p2"]]
        assert [r["id"] for r in await proofs.list_proofs(c, "linked")] == [ids["p1"]]
    card = await link(pool, ids["p1"], txn=2)
    assert (
        card["link"]["transfer"]["day"] == "2026-12-02"
        and card["link"]["invoice"]["number"] == "INV-SYN-1"
    )
    card = await unlink(pool, ids["p1"], "invoice")
    assert card["link"]["invoice"] is None and card["link"]["transfer"] is not None
    card = await unlink(pool, ids["p1"], "bank_txn")
    assert card["link"] is None and card["version"] == 4
    row = await pool.fetchrow(
        "SELECT linked_by, linked_at FROM payment_proofs WHERE id = $1", ids["p1"]
    )
    assert row["linked_by"] is None and row["linked_at"] is None
    async with pool.acquire() as c:
        assert {r["id"] for r in await proofs.list_proofs(c, "to_link")} == {ids["p1"], ids["p2"]}
    events = await pool.fetch(
        "SELECT action, invoice_id, bank_txn_id, actor FROM payment_proof_link_events WHERE proof_id = $1 ORDER BY id",
        ids["p1"],
    )
    assert [(e["action"], e["invoice_id"], e["bank_txn_id"]) for e in events] == [
        ("link", 1, None), ("link", None, 2), ("unlink", 1, None), ("unlink", None, 2)
    ]  # fmt: skip
    assert {e["actor"] for e in events} == {"asya@example.invalid"}


@pytest.mark.asyncio
async def test_refusals_write_nothing(pool):
    ids = await seed(pool)
    since = await mark(pool)
    async with pool.acquire() as c:
        with pytest.raises(proofs.AttachRefused):
            await proofs.link_proof(c, ids["p1"], None, 3, 0, "a@example.invalid")  # a debit
        with pytest.raises(proofs.AttachRefused):
            await proofs.link_proof(c, ids["p1"], None, None, 0, "a@example.invalid")
        for args in ((999, 1, None), (ids["p1"], 999, None), (ids["p1"], None, 999)):
            with pytest.raises(proofs.ProofNotFound):
                await proofs.link_proof(c, args[0], args[1], args[2], 0, "a@example.invalid")
        with pytest.raises(proofs.ProofNotFound):
            await proofs.unlink_proof(c, 999, "invoice", 0, "a@example.invalid")
        with pytest.raises(proofs.ProofChanged):
            await proofs.link_proof(c, ids["p1"], 1, None, 7, "a@example.invalid")  # stale version
        with pytest.raises(proofs.ProofChanged):
            await proofs.unlink_proof(
                c, ids["p1"], "invoice", 0, "a@example.invalid"
            )  # nothing attached
    assert await writes_since(pool, since) == set()
    assert await version(pool, ids["p1"]) == 0


@pytest.mark.asyncio
async def test_a_place_already_taken_is_refused_and_the_second_of_two_attaches_loses(pool):
    ids = await seed(pool)
    await link(pool, ids["p1"], invoice=1)
    async with pool.acquire() as c:
        with pytest.raises(proofs.ProofChanged):
            await proofs.link_proof(c, ids["p1"], 2, None, 1, "a@example.invalid")

    # Two attaches of the same fresh proof at the same moment: one wins, the other is refused.
    async def attempt(txn):
        async with pool.acquire() as c:
            try:
                return await proofs.link_proof(c, ids["p2"], None, txn, 0, "a@example.invalid")
            except proofs.ProofChanged:
                return "refused"

    results = await asyncio.gather(attempt(1), attempt(2))
    assert sorted(r if isinstance(r, str) else "ok" for r in results) == ["ok", "refused"]
    assert (
        await pool.fetchval(
            "SELECT count(*) FROM payment_proof_link_events WHERE proof_id = $1", ids["p2"]
        )
        == 1
    )
    assert await version(pool, ids["p2"]) == 1


@pytest.mark.asyncio
async def test_the_pickers_find_what_she_types_and_the_proof_shows_on_its_transfer(pool):
    ids = await seed(pool)
    async with pool.acquire() as c:
        found = await proofs.search_invoices(c, "inv-syn")
        assert {(i["number"], i["paid"]) for i in found} == {
            ("INV-SYN-1", False),
            ("INV-SYN-2", True),
        }
        assert [i["number"] for i in await proofs.search_invoices(c, "Client A")] == ["INV-SYN-1"]
        assert [i["number"] for i in await proofs.search_invoices(c, "100%_")] == [
            "INV-SYN-2"
        ]  # wildcards are plain text
        assert await proofs.search_invoices(c, "%%") == []
        credits = await proofs.search_credits(c, date(2026, 12, 1), date(2026, 12, 3), None)
        assert [(x["id"], x["account"]) for x in credits] == [
            (2, "Another account"),
            (1, "Another account"),
        ]  # the debit is not offered
        assert [
            x["id"]
            for x in await proofs.search_credits(c, date(2026, 12, 1), date(2026, 12, 3), 2000000)
        ] == [2]
        assert await proofs.search_credits(c, date(2026, 12, 5), date(2026, 12, 9), None) == []
    await link(pool, ids["p1"], txn=2)
    async with pool.acquire() as c:
        assert [(r["id"], r["sender"]) for r in await proofs.proofs_for_transfer(c, 2)] == [
            (ids["p1"], None)
        ]
        assert await proofs.proofs_for_transfer(c, 1) == []


@pytest.mark.asyncio
async def test_end_to_end_through_the_routes_attach_both_see_it_undo_and_a_second_attach_is_refused(
    pool,
):
    ids = await seed(pool)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: {
        "email": "asya@example.invalid",
        "role": "admin",
    }
    base = "/api/crm/accounting/payment-proofs"
    before = await snapshot(pool)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as api:
        to_link = (await api.get(base + "?state=to_link")).json()
        assert {r["id"] for r in to_link} == {ids["p1"], ids["p2"]}
        pid, v = ids["p1"], next(r["version"] for r in to_link if r["id"] == ids["p1"])
        picked = (
            await api.get(
                base + "/credits?day_from=2026-11-29&day_to=2026-12-05&amount_idr=1000000"
            )
        ).json()
        assert [c["id"] for c in picked] == [1]
        resp = await api.post(
            f"{base}/{pid}/link", json={"invoice_id": 1, "bank_txn_id": 1, "version": v}
        )
        assert resp.status_code == 200 and resp.json()["link"]["invoice"]["number"] == "INV-SYN-1"
        stale = await api.post(f"{base}/{pid}/link", json={"bank_txn_id": 2, "version": v})
        assert stale.status_code == 409 and "just changed" in stale.json()["detail"]
        assert [r["id"] for r in (await api.get(base + "?state=linked")).json()] == [pid]
        assert (await api.get(base + "/for-transfer/1")).json()[0]["id"] == pid
        v = resp.json()["version"]
        for what in ("invoice", "bank_txn"):
            out = await api.post(f"{base}/{pid}/unlink", json={"what": what, "version": v})
            assert out.status_code == 200
            v = out.json()["version"]
        assert pid in {r["id"] for r in (await api.get(base + "?state=to_link")).json()}
        assert (await api.get(base + "/for-transfer/1")).json() == []
        debit = await api.post(f"{base}/{pid}/link", json={"bank_txn_id": 3, "version": v})
        assert debit.status_code == 422
    assert await snapshot(pool) == before
