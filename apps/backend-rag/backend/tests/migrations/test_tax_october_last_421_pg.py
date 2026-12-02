"""Migration 421 opens the last five October 2026 tax practices and the two missing client records (real Postgres).

Same disposable schema and helpers as the 403, 404, 410 and 420 test modules (imported, not copied). The two names the
migration reads from existing rows are SYNTHETIC here: the sources are seeded with invented values and the migration text
is run with its two digest constants replaced by the digests of those invented names (one helper, asserted to replace
exactly two constants). One test runs the unmodified text, with the real digests, and expects the digest guard to raise.
Expectations are literals, not read from the SQL. Ids, codes, amounts and digests only; invented names and
@example.test emails only.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import asyncpg
import pytest
from fastapi import BackgroundTasks

from backend.app.services.hr import delivery_bonus as bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.services.crm import practice_delivery as service
from backend.tests.db.test_kita_document_delivery_pg import final_file, pool  # noqa: F401
from backend.tests.migrations.test_tax_october_processes_403_pg import (
    CHILDREN,
    OPENED,
    _email,
    _forward,
    _state,
)
from backend.tests.migrations.test_tax_october_remaining_420_pg import (
    CHILDREN_420,
    _prepare420,
    _seed420,
)
from backend.tests.migrations.test_tax_october_remaining_420_pg import (
    FILES as FILES_420,
)
from backend.tests.migrations.test_tax_october_remaining_420_pg import (
    RATES as RATES_420,
)

pytestmark = pytest.mark.integration

FILE_421 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "421_tax_october_2026_last_rows.sql"
)
FILES = {**FILES_420, "421": FILE_421}
M_4D = "4db68732-1f66-420e-93f7-cedcad404779"
M_FA = "fa697daf-8d01-4e03-832a-a00626554a76"
REAL_DIGEST_P = (
    "c0229b9a0829d4f90061d382d87d2822fa96effd60fcd3ed4d9ef5abbe03a10b"  # pragma: allowlist secret
)
REAL_DIGEST_W = (
    "c09b02fbaeb57db95bdfda0935586ce7d5dac136b8fbc5ef12fcfbc404baf114"  # pragma: allowlist secret
)
NAME_P = "Alpha Tester"  # invented
NAME_W = "Beta Director"  # invented
BANK_ID, DOC_ID, COMPANY = 885, 26480, 2465
TOKEN_P, TOKEN_W = "bank-885", "company-2465"
CLIENT_NOTE = (
    "Created for the tax practices of October 2026 (owner order 2026-12-01). "
    "Name only: contact data to be completed by the team."
)
# [source token, company, code, team member, fee, notes, seq]: the literal list the migration must carry.
ROWS = [
    [TOKEN_P, None, "tax_npwp_personal_coretax", M_4D, 1000000,
     "NPWP Personal + Coretax Activation, done in October 2026", 1],
    [TOKEN_W, COMPANY, "tax_annual_company", M_FA, 3750000,
     "Annual Tax Company (SPT Badan) 2024, done in October 2026", 1],
    [TOKEN_W, COMPANY, "tax_annual_company", M_FA, 3750000,
     "Annual Tax Company (SPT Badan) 2025, done in October 2026", 2],
    [TOKEN_W, COMPANY, "tax_efin_application", M_FA, 1000000,
     "EFIN Application, done in October 2026", 1],
    [TOKEN_W, COMPANY, "tax_coretax_activation_company", M_FA, 1000000,
     "Coretax Activation Company, done in October 2026", 1],
]  # fmt: skip
KEYS = [f"manual-tax:2026-10:{t}:{code}:{seq}" for t, _c, code, _m, _f, _n, seq in ROWS]
PREFIX = "manual-tax:2026-10:%"
RATES = {**RATES_420, "tax_npwp_personal_coretax": 180000, "tax_efin_application": 190000}
NEW_TYPES = {"tax_npwp_personal_coretax": 111, "tax_efin_application": 112}


def _digest(name: str) -> str:
    return hashlib.sha256(name.encode("utf-8")).hexdigest()


def _text() -> str:
    return FILE_421.read_text(encoding="utf-8")


def _split(number: str) -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILES[number].read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


def _forward421(*, swap_p: bool = True, swap_w: bool = True) -> str:
    """The forward text with the digest constants of the invented names; asserted to replace what it swaps."""
    forward = _split("421")[0]
    if swap_p:
        assert forward.count(REAL_DIGEST_P) == 1
        forward = forward.replace(REAL_DIGEST_P, _digest(NAME_P))
    if swap_w:
        assert forward.count(REAL_DIGEST_W) == 1
        forward = forward.replace(REAL_DIGEST_W, _digest(NAME_W))
    return forward


async def _prepare421(conn) -> None:
    """420's disposable schema plus the columns and tables 421 reads or writes (real names, invented rows)."""
    await _prepare420(conn)
    await conn.execute(
        """
        CREATE SEQUENCE client_ids START 100000;
        ALTER TABLE clients ALTER COLUMN id SET DEFAULT nextval('client_ids'),
            ADD COLUMN IF NOT EXISTS deleted_at timestamptz,
            ADD COLUMN full_name text, ADD COLUMN status text, ADD COLUMN client_type text,
            ADD COLUMN assigned_to text, ADD COLUMN created_by text, ADD COLUMN notes text,
            ADD COLUMN metadata jsonb, ADD COLUMN email text, ADD COLUMN phone text;
        CREATE TABLE bank_transactions (id int primary key, description text, direction text);
        ALTER TABLE company_documents ADD COLUMN file_name text, ADD COLUMN deleted_at timestamptz;
        """
    )


async def _seed421(conn) -> None:
    """420's seeds, 421's two types, their rates and company 2465."""
    await _seed420(conn)
    for code, type_id in NEW_TYPES.items():
        await conn.execute(
            "INSERT INTO practice_types(id,code,name,category) VALUES($1,$2,'Tax service','tax')",
            type_id,
            code,
        )
    for code, amount in RATES.items():
        await conn.execute(
            "INSERT INTO hr_bonus_rates(practice_type_code,is_active,effective_from,amount_idr)"
            " VALUES($1,true,'2026-11-01',$2) ON CONFLICT (practice_type_code) DO UPDATE"
            " SET is_active=true, effective_from='2026-11-01', effective_to=NULL, amount_idr=$2",
            code,
            amount,
        )
    await conn.execute("INSERT INTO companies VALUES($1) ON CONFLICT DO NOTHING", COMPANY)


async def _sources(conn, *, bank: bool = True, doc: bool = True) -> None:
    if bank:
        await conn.execute(
            "INSERT INTO bank_transactions VALUES($1,$2,'credit')",
            BANK_ID,
            f"TRSF E-BANKING CR 0112 DARI {NAME_P.upper()} 123456789012 BCA",
        )
    if doc:
        await conn.execute(
            "INSERT INTO company_documents(id,company_id,google_drive_file_id,client_visible,file_name)"
            " VALUES($1,$2,'drive-1',false,$3)",
            DOC_ID,
            COMPANY,
            f"Passport - {NAME_W}.jpg",
        )


async def _full(conn) -> None:
    await _prepare421(conn)
    await _seed421(conn)
    await _sources(conn)


async def _rows421(conn) -> list[asyncpg.Record]:
    rows = await conn.fetch(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key = ANY($1::text[])",
        KEYS,
    )
    by_key = {r["source_idempotency_key"]: r for r in rows}
    return [by_key[k] for k in KEYS if k in by_key]


async def _count(conn, pattern: str = PREFIX) -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM practices WHERE source_idempotency_key LIKE $1", pattern
    )


async def _clients_named(conn, name: str) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT * FROM clients WHERE lower(btrim(full_name)) = lower($1) ORDER BY id", name
    )


async def _ready(conn) -> list[asyncpg.Record]:
    await _full(conn)
    await _forward(conn, _forward421())
    rows = await _rows421(conn)
    assert len(rows) == 5
    return rows


async def _nothing_written(conn, clients_before: int) -> None:
    assert await _rows421(conn) == []
    assert await conn.fetchval("SELECT count(*) FROM clients") == clients_before
    assert (
        await conn.fetchval(
            "SELECT count(*) FROM client_company_links WHERE company_id=$1", COMPANY
        )
        == 0
    )


async def _prove(pool, row: asyncpg.Record, name: str, company: int | None = None) -> dict:  # noqa: F811
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    assert opened["status"] == "on_process" and opened["proof_ready"] is False
    upload = final_file(name)
    if company is not None:
        upload = upload.model_copy(update={"company_id": company})
    return await service.upload(
        pool, row["id"], opened["slots"][0]["key"], user, upload, BackgroundTasks()
    )


# -- 1 -------------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_1a_no_source_rows_inserts_nothing_and_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare421(conn)
        await _seed421(conn)
        before = await conn.fetchval("SELECT count(*) FROM clients")
        notices = await _forward(conn, _forward421())
        await _nothing_written(conn, before)
    assert any("421: source rows not here; nothing inserted" in n for n in notices)


@pytest.mark.asyncio
async def test_1b_a_database_without_the_source_tables_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare420(conn)  # no bank_transactions table, no file_name column
        notices = await _forward(conn, _split("421")[0])
        assert await _count(conn) == 0
    assert any("source rows not here" in n for n in notices)


def test_2a_the_batch_in_the_sql_equals_the_literal_list_of_this_test() -> None:
    text = _text()
    sql_batch = json.loads(
        re.search(r"batch CONSTANT jsonb := '(\[.*?\])'::jsonb;", text, re.S).group(1)
    )
    assert sql_batch == ROWS
    assert re.search(r"expected CONSTANT integer := (\d+);", text).group(1) == "5"
    assert text.count(REAL_DIGEST_P) == 1 and text.count(REAL_DIGEST_W) == 1


# -- 2, 3 ----------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_2_two_clients_one_link_and_five_practices_with_the_literal_shape(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        before = await conn.fetchval("SELECT count(*) FROM clients")
        notices = await _forward(conn, _forward421())
        assert any(
            "421: 2 clients created, 1 link created, 5 of 5 practices inserted" in n
            for n in notices
        )
        assert await conn.fetchval("SELECT count(*) FROM clients") == before + 2
        person_p = await _clients_named(conn, NAME_P)
        person_w = await _clients_named(conn, NAME_W)
        assert len(person_p) == 1 and len(person_w) == 1
        for client, member, token in ((person_p[0], M_4D, TOKEN_P), (person_w[0], M_FA, TOKEN_W)):
            assert client["full_name"] == (NAME_P if token == TOKEN_P else NAME_W)
            assert (client["status"], client["client_type"]) == ("active", "individual")
            assert client["assigned_to"] == _email(member)
            assert client["created_by"] == "migration-421"
            assert client["notes"] == CLIENT_NOTE
            assert (
                client["email"] is None and client["phone"] is None and client["deleted_at"] is None
            )
            meta = (
                json.loads(client["metadata"])
                if isinstance(client["metadata"], str)
                else client["metadata"]
            )
            assert meta == {"manual_tax_client": {"migration": 421, "source": token}}
        links = await conn.fetch("SELECT * FROM client_company_links")
        assert [(x["client_id"], x["company_id"]) for x in links if x["company_id"] == COMPANY] == [
            (person_w[0]["id"], COMPANY)
        ]
        link = next(x for x in links if x["company_id"] == COMPANY)
        assert (link["role"], float(link["ownership_percentage"]), link["status"], link["notes"]) == (
            "director", 50.0, "active", "manual-tax:2026-10 migration 421",
        )  # fmt: skip
        rows = await _rows421(conn)
        assert len(rows) == 5 and await _count(conn, "manual-tax:2026-10:%") == 5
        for r, (token, company, code, member, fee, notes, seq) in zip(rows, ROWS, strict=True):
            owner = person_p[0] if token == TOKEN_P else person_w[0]
            assert r["client_id"] == owner["id"] and r["invoice_company_id"] == company
            assert r["code"] == code and float(r["quoted_price"]) == fee
            assert r["source_idempotency_key"] == f"manual-tax:2026-10:{token}:{code}:{seq}"
            assert (r["status"], r["payment_status"], r["priority"]) == (
                "on_process",
                "paid",
                "normal",
            )
            assert r["actual_price"] is None and r["paid_amount"] == 0 and r["created_by"] is None
            assert r["client_visible"] is True and r["notes"] == notes
            assert r["assigned_to"] == _email(member)
            assert r["start_date"] == date(2026, 11, 30)
            assert r["created_at"] == datetime(2026, 11, 30, 10, 15, tzinfo=UTC) == OPENED
            assert r["inquiry_date"] == OPENED
            meta = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
            assert meta["manual_tax_process"] == {
                "fiscal_month": "2026-10",
                "migration": 421,
                "ordered": "owner, 2026-11-30",
                "invoice": "none: paid outside Kita",
                "income": "to be recorded by accounting",
            }


@pytest.mark.asyncio
async def test_3_a_second_run_adds_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        clients = await conn.fetchval("SELECT count(*) FROM clients")
        links = await conn.fetchval("SELECT count(*) FROM client_company_links")
        again = await _forward(conn, _forward421())
        assert any(
            "0 clients created, 0 link created, 0 of 5 practices inserted" in n for n in again
        )
        assert await conn.fetchval("SELECT count(*) FROM clients") == clients
        assert await conn.fetchval("SELECT count(*) FROM client_company_links") == links
        assert len(await _rows421(conn)) == 5


# -- 4 reuse -------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [NAME_P, NAME_W])
async def test_4a_a_live_client_of_the_same_name_is_reused(pool, name) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        existing = await conn.fetchval(
            "INSERT INTO clients(full_name,status) VALUES($1,'active') RETURNING id",
            f"  {name.upper()} ",
        )
        before = await conn.fetchval("SELECT count(*) FROM clients")
        notices = await _forward(conn, _forward421())
        assert any("421: 1 clients created" in n for n in notices)
        assert await conn.fetchval("SELECT count(*) FROM clients") == before + 1
        rows = await _rows421(conn)
        reused = rows[0]["client_id"] if name == NAME_P else rows[1]["client_id"]
        assert reused == existing
        if name == NAME_W:
            assert (
                await conn.fetchval(
                    "SELECT client_id FROM client_company_links WHERE company_id=$1", COMPANY
                )
                == existing
            )


@pytest.mark.asyncio
@pytest.mark.parametrize("name", [NAME_P, NAME_W])
async def test_4b_two_live_clients_of_the_same_name_raise_and_write_nothing(pool, name) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        for spelling in (name, name.upper()):
            await conn.execute(
                "INSERT INTO clients(full_name,status) VALUES($1,'active')", spelling
            )
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match="live clients carry the name"):
            await _forward(conn, _forward421())
        await _nothing_written(conn, before)


@pytest.mark.asyncio
async def test_4c_a_soft_deleted_client_of_the_same_name_is_ignored(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        ghosts = [
            await conn.fetchval(
                "INSERT INTO clients(full_name,status,deleted_at) VALUES($1,'active',now()) RETURNING id",
                n,
            )
            for n in (NAME_P, NAME_W)
        ]
        await _forward(conn, _forward421())
        rows = await _rows421(conn)
        assert rows[0]["client_id"] not in ghosts and rows[1]["client_id"] not in ghosts
        assert len(await _clients_named(conn, NAME_P)) == 2  # the ghost and the new one


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["active", "inactive", "pending"])
async def test_4d_an_existing_link_of_any_status_is_kept_and_not_duplicated(pool, status) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        existing = await conn.fetchval(
            "INSERT INTO clients(full_name,status) VALUES($1,'active') RETURNING id", NAME_W
        )
        await conn.execute(
            "INSERT INTO client_company_links(company_id,client_id,role,ownership_percentage,status,notes)"
            " VALUES($1,$2,'shareholder',10,$3,'kept')",
            COMPANY,
            existing,
            status,
        )
        notices = await _forward(conn, _forward421())
        assert any("0 link created" in n for n in notices)
        links = await conn.fetch("SELECT * FROM client_company_links WHERE company_id=$1", COMPANY)
        assert len(links) == 1
        assert (links[0]["role"], links[0]["status"], links[0]["notes"]) == (
            "shareholder",
            status,
            "kept",
        )


@pytest.mark.asyncio
async def test_4e_two_clients_created_earlier_for_one_source_raise(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        for _ in range(2):
            await conn.execute(
                "INSERT INTO clients(full_name,status,metadata) VALUES('x','active',$1::jsonb)",
                json.dumps({"manual_tax_client": {"migration": 421, "source": TOKEN_P}}),
            )
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match="clients created earlier"):
            await _forward(conn, _forward421())
        await _nothing_written(conn, before)


@pytest.mark.asyncio
async def test_4f_a_client_created_earlier_is_found_before_any_name_lookup(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        earlier = await conn.fetchval(
            "INSERT INTO clients(full_name,status,metadata) VALUES('renamed','active',$1::jsonb) RETURNING id",
            json.dumps({"manual_tax_client": {"migration": 421, "source": TOKEN_P}}),
        )
        await _forward(conn, _forward421())
        assert (await _rows421(conn))[0]["client_id"] == earlier
        assert await _clients_named(conn, NAME_P) == []


# -- 5 guards ------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("swap_p", "swap_w", "source"),
    [(False, False, "bank-885"), (False, True, "bank-885"), (True, False, "company-2465")],
    ids=["unmodified_real_digests", "only_person_p_wrong", "only_person_w_wrong"],
)
async def test_5a_a_name_that_does_not_match_its_digest_raises(
    pool, swap_p, swap_w, source
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match="does not match its digest") as caught:
            await _forward(conn, _forward421(swap_p=swap_p, swap_w=swap_w))
        assert f"source {source} " in str(caught.value)
        await _nothing_written(conn, before)


SOURCE_BREAKS = [
    ("UPDATE company_documents SET deleted_at = now() WHERE id = 26480", "not a live document"),
    ("UPDATE company_documents SET company_id = 2466 WHERE id = 26480", "not a live document"),
    ("UPDATE bank_transactions SET direction = 'debit' WHERE id = 885", "not a credit"),
    (
        "UPDATE bank_transactions SET description = 'NO NAME HERE' WHERE id = 885",
        "does not match its digest",
    ),
    (
        "UPDATE company_documents SET file_name = 'scan.jpg' WHERE id = 26480",
        "does not match its digest",
    ),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("broken", "reason"), SOURCE_BREAKS)
async def test_5b_a_broken_source_row_raises_and_writes_nothing(pool, broken, reason) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        await conn.execute(broken)
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match=reason):
            await _forward(conn, _forward421())
        await _nothing_written(conn, before)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("present", "reason"),
    [("bank", "company document 26480 missing"), ("doc", "bank transaction 885 missing")],
)
async def test_5c_only_one_of_the_two_source_rows_raises(pool, present, reason) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare421(conn)
        await _seed421(conn)
        await _sources(conn, bank=present == "bank", doc=present == "doc")
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match=reason):
            await _forward(conn, _forward421())
        await _nothing_written(conn, before)


BREAKS = [("DELETE FROM companies WHERE id = 2465", "company missing", None)]
for _code in sorted({*NEW_TYPES, "tax_annual_company", "tax_coretax_activation_company"}):
    BREAKS += [
        (
            f"UPDATE practice_types SET is_active = false WHERE code = '{_code}'",
            "practice type",
            _code,
        ),
        (
            f"DELETE FROM hr_bonus_rates WHERE practice_type_code = '{_code}'",
            "no active bonus rate",
            _code,
        ),
        (
            f"UPDATE hr_bonus_rates SET is_active = false WHERE practice_type_code = '{_code}'",
            "no active bonus rate",
            _code,
        ),
    ]
for _member in (M_4D, M_FA):
    BREAKS += [
        (f"UPDATE team_members SET active = false WHERE id = '{_member}'", "team member", None),
        (
            f"UPDATE team_members SET department = 'setup' WHERE id = '{_member}'",
            "team member",
            None,
        ),
        (f"UPDATE team_members SET email = ' ' WHERE id = '{_member}'", "team member", None),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("broken", "reason", "code"), BREAKS)
async def test_5d_one_broken_precondition_raises_and_writes_nothing(
    pool, broken, reason, code
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        await conn.execute(broken)
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted") as caught:
            await _forward(conn, _forward421())
        assert reason in str(caught.value)
        if code:
            assert f"code {code}:" in str(caught.value)
        await _nothing_written(conn, before)


@pytest.mark.asyncio
async def test_5e_a_row_that_cannot_be_inserted_raises_and_leaves_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        await conn.execute(
            """CREATE FUNCTION skip_one() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.source_idempotency_key LIKE '%:tax_efin_application:1'
                THEN RETURN NULL; END IF; RETURN NEW; END $$;
                CREATE TRIGGER skip_one BEFORE INSERT ON practices
                    FOR EACH ROW EXECUTE FUNCTION skip_one()"""
        )
        before = await conn.fetchval("SELECT count(*) FROM clients")
        with pytest.raises(asyncpg.RaiseError, match="only 4 of 5"):
            await _forward(conn, _forward421())
        await _nothing_written(conn, before)


# -- 6 -------------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_6_the_forward_writes_no_invoice_cash_out_log_or_event(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        for table in (
            "invoices",
            "practice_status_log",
            "activity_log",
            "timeline_events",
            "hr_bonus_ledger",
            "hr_delivery_bonus_events",
            "practice_delivery_slots",
            "practice_delivery_completions",
            "practice_document_requests",
            "documents",
        ):
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table


# -- 7 first proof through the real delivery service ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_7a_the_personal_practice_without_a_company_completes_and_books_one_receipt(
    pool,
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = (await _ready(conn))[0]
    assert row["invoice_company_id"] is None and row["code"] == "tax_npwp_personal_coretax"
    done = await _prove(pool, row, "personal-npwp")
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        events = await conn.fetch(
            "SELECT event_kind FROM hr_delivery_bonus_events WHERE practice_id=$1", row["id"]
        )
        assert [e["event_kind"] for e in events] == ["service_delivered"]
        ledger = await conn.fetch(
            "SELECT amount_idr, practice_type_code FROM hr_bonus_ledger WHERE practice_id=$1",
            row["id"],
        )
        assert [(int(x["amount_idr"]), x["practice_type_code"]) for x in ledger] == [
            (180000, "tax_npwp_personal_coretax")
        ]
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practices WHERE source_idempotency_key = ANY($1::text[])"
                " AND status='on_process'",
                KEYS,
            )
            == 4
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "company", [None, COMPANY], ids=["no_company_on_the_file", "company_on_the_file"]
)
async def test_7b_the_two_annual_returns_complete_each_on_its_own_upload(pool, company) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
    first, second = rows[1], rows[2]
    assert (first["client_id"], first["invoice_company_id"], first["code"]) == (
        second["client_id"],
        second["invoice_company_id"],
        second["code"],
    )
    assert first["id"] != second["id"]
    assert (await _prove(pool, first, "annual-2024", company))["status"] == "completed"
    async with pool.acquire() as conn:
        status = {
            r["id"]: r["status"]
            for r in await conn.fetch(
                "SELECT id, status FROM practices WHERE id = ANY($1::int[])",
                [first["id"], second["id"]],
            )
        }
        assert status == {first["id"]: "completed", second["id"]: "on_process"}
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 1
    assert (await _prove(pool, second, "annual-2025", company))["status"] == "completed"
    async with pool.acquire() as conn:
        ledger = await conn.fetch(
            "SELECT practice_id, practice_type_code, amount_idr FROM hr_bonus_ledger ORDER BY practice_id"
        )
        assert [
            (x["practice_id"], x["practice_type_code"], int(x["amount_idr"])) for x in ledger
        ] == [
            (first["id"], "tax_annual_company", 160000),
            (second["id"], "tax_annual_company", 160000),
        ]
        events = await conn.fetch("SELECT practice_id FROM hr_delivery_bonus_events")
        assert sorted(e["practice_id"] for e in events) == sorted([first["id"], second["id"]])
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instant", "month"),
    [
        (datetime(2026, 12, 2, 4, tzinfo=UTC), "2026-11"),
        (datetime(2026, 12, 6, 4, tzinfo=UTC), "2026-12"),
    ],
)
async def test_7c_the_receipt_is_booked_in_the_month_of_the_proof(pool, instant, month) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = (await _ready(conn))[0]
        async with conn.transaction():
            await conn.execute("UPDATE practices SET status='completed' WHERE id=$1", row["id"])
            await conn.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", row["id"])
            await bonus.record_delivery_bonus(
                conn, row["id"], row["code"], row["assigned_to"], "service_delivered",
                earned_at=instant,
            )  # fmt: skip
        stored = await conn.fetchrow(
            """SELECT to_char(e.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS event_month,
                      to_char(l.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS ledger_month,
                      l.amount_idr AS amount
               FROM hr_delivery_bonus_events e LEFT JOIN hr_bonus_ledger l ON l.practice_id=e.practice_id
               WHERE e.practice_id=$1""",
            row["id"],
        )
        assert (stored["event_month"], stored["ledger_month"]) == (month, month)
        assert int(stored["amount"]) == 180000


# -- 8 rollback ----------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_8a_the_rollback_deletes_the_practices_and_keeps_the_clients_and_the_link(
    pool,
) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        clients = await conn.fetchval("SELECT count(*) FROM clients")
        await conn.execute(_split("421")[1])
        assert await _rows421(conn) == []
        assert await conn.fetchval("SELECT count(*) FROM clients") == clients
        assert (
            len(await _clients_named(conn, NAME_P)) == 1
            and len(await _clients_named(conn, NAME_W)) == 1
        )
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM client_company_links WHERE company_id=$1", COMPANY
            )
            == 1
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(CHILDREN_420))
async def test_8b_a_row_with_one_child_record_survives_the_rollback(pool, kind) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        guarded = (await _ready(conn))[1]
        await conn.execute("ALTER TABLE hr_bonus_ledger DISABLE TRIGGER USER")
        args = (
            (guarded["id"],)
            if kind in {"document", "invoice", "document_request", "situation", "required_document"}
            else (guarded["id"], guarded["code"])
        )
        await conn.execute(CHILDREN_420[kind].replace("5912", str(guarded["client_id"])), *args)
        await conn.execute(_split("421")[1])
        assert [r["id"] for r in await _rows421(conn)] == [guarded["id"]], kind


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "completed"])
async def test_8c_a_row_that_differs_only_by_its_status_survives_the_rollback(pool, status) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        await conn.execute("UPDATE practices SET status=$2 WHERE id=$1", rows[0]["id"], status)
        await conn.execute(_split("421")[1])
        assert [r["id"] for r in await _rows421(conn)] == [rows[0]["id"]]


@pytest.mark.asyncio
async def test_8d_the_rollbacks_of_the_other_four_leave_these_and_this_leaves_theirs(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _full(conn)
        for number in ("403", "404", "410", "420"):
            await _forward(conn, _split(number)[0])
        await _forward(conn, _forward421())
        assert await _count(conn) == 23 + 2 + 1 + 8 + 5
        for number in ("403", "404", "410", "420"):
            await conn.execute(_split(number)[1])
        assert await _count(conn) == 5 and len(await _rows421(conn)) == 5
        for number in ("403", "404", "410", "420"):
            await _forward(conn, _split(number)[0])
        await conn.execute(_split("421")[1])
        assert await _rows421(conn) == []
        assert await _count(conn) == 23 + 2 + 1 + 8


@pytest.mark.asyncio
async def test_8e_a_waiver_in_flight_survives_the_rollback(pool) -> None:  # noqa: F811
    """The writer holds the practice and inserts a slot; the rollback must wait for it and then keep the row."""
    async with pool.acquire() as setup_conn:
        rows = await _ready(setup_conn)
    target = rows[1]
    holder, rolling = await pool.acquire(), await pool.acquire()
    tx = holder.transaction()
    task = None
    try:
        await tx.start()
        await holder.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", target["id"])
        await holder.execute(CHILDREN["slot"], target["id"], target["code"])
        backend = await rolling.fetchval("SELECT pg_backend_pid()")
        task = asyncio.create_task(rolling.execute(_split("421")[1]))
        for _ in range(200):  # bounded: the rollback is blocked on the practice row lock
            waiting = await pool.fetchval(
                "SELECT wait_event_type FROM pg_stat_activity WHERE pid=$1", backend
            )
            if waiting == "Lock":
                break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("the rollback never waited on the practice lock")
        await tx.commit()
        await asyncio.wait_for(task, 10)
    finally:
        if task is not None and not task.done():
            task.cancel()
        await pool.release(holder)
        await pool.release(rolling)
    async with pool.acquire() as conn:
        assert [r["id"] for r in await _rows421(conn)] == [target["id"]]
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practice_delivery_slots WHERE practice_id=$1", target["id"]
            )
            == 1
        )


def test_9_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    assert extract_dependencies(_text()) == [420]
    forward, rollback = _split("421")
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" in rollback
    assert (
        "DELETE FROM clients" not in rollback and "DELETE FROM client_company_links" not in rollback
    )
