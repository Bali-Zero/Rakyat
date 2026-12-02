"""Migration 420 opens the remaining eight tax practices of October 2026 in Final delivery (real Postgres).

Same disposable schema and helpers as the 403, 404 and 410 test modules (imported, not copied). The expectations are
written here as literals, not read from the SQL; one test compares the SQL batch with that literal list. Synthetic
emails only, ids, codes and amounts only.
"""

from __future__ import annotations

import asyncio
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
from backend.tests.migrations.test_tax_october_internal_410_pg import (
    CHILDREN_410,
    FILE_410,
    _prepare410,
    _seed410,
)
from backend.tests.migrations.test_tax_october_npwp_closings_404_pg import FILE_404
from backend.tests.migrations.test_tax_october_processes_403_pg import (
    CHILDREN,
    FILE_403,
    OPENED,
    _email,
    _forward,
    _state,
)

pytestmark = pytest.mark.integration

FILE_420 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "420_tax_october_2026_remaining_rows.sql"
)
FILES = {"403": FILE_403, "404": FILE_404, "410": FILE_410, "420": FILE_420}
M_5D = "5d63fe86-4b88-4ee0-be9b-18bf5996ee91"
M_4D = "4db68732-1f66-420e-93f7-cedcad404779"
M_FA = "fa697daf-8d01-4e03-832a-a00626554a76"
MONTHLY = "Monthly Tax Report October 2026"
ANNUAL = "Annual Tax Company (SPT Badan) 2025, done in October 2026"
CORETAX = "Coretax Activation Company, done in October 2026"
# [client, company, code, team member, fee, notes]: the literal list the migration must carry.
ROWS = [
    [11432, 4059, "tax_monthly_bundled_100_150", M_5D, 2500000, MONTHLY],
    [12760, 2808, "tax_monthly_bundled_100_150", M_5D, 2500000, MONTHLY],
    [7640, 3243, "tax_monthly_basic_200_250", M_5D, 3500000, MONTHLY],
    [12758, 4206, "tax_monthly_bundled_200_250", M_5D, 3500000, MONTHLY],
    [10597, 2060, "tax_monthly_basic_0_50", M_4D, 1000000, MONTHLY],
    [5471, 4073, "tax_monthly_basic_0_50", M_4D, 1500000, MONTHLY],
    [11483, 4065, "tax_annual_company", M_FA, 4000000, ANNUAL],
    [11483, 4065, "tax_coretax_activation_company", M_FA, 1000000, CORETAX],
]
KEYS = [f"manual-tax:2026-10:{c}:{k}:{code}" for c, k, code, *_ in ROWS]
PREFIX = "manual-tax:2026-10:%"
# The bonus rate each code carries in the test database (distinct, so a receipt names its own code).
RATES = {
    "tax_monthly_bundled_100_150": 120000,
    "tax_monthly_basic_200_250": 130000,
    "tax_monthly_bundled_200_250": 140000,
    "tax_monthly_basic_0_50": 150000,
    "tax_annual_company": 160000,
    "tax_coretax_activation_company": 170000,
}
NEW_TYPES = {  # codes that no earlier seed creates, with the ids this module gives them
    "tax_monthly_bundled_100_150": 101,
    "tax_monthly_basic_200_250": 102,
    "tax_monthly_bundled_200_250": 103,
    "tax_annual_company": 104,
    "tax_coretax_activation_company": 105,
}


def _split(number: str) -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILES[number].read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _seed420(conn) -> None:
    """The seeds of 403, 404 and 410, then 420's types, rates, clients, companies and links."""
    await _seed410(conn)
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
    for client_id, company_id, *_ in ROWS:
        await conn.execute("INSERT INTO clients VALUES($1) ON CONFLICT DO NOTHING", client_id)
        await conn.execute("INSERT INTO companies VALUES($1) ON CONFLICT DO NOTHING", company_id)
        await conn.execute(
            "INSERT INTO client_company_links(company_id,client_id) VALUES($1,$2)"
            " ON CONFLICT DO NOTHING",
            company_id,
            client_id,
        )


async def _prepare420(conn) -> None:
    await _prepare410(conn)
    # production's default: a normal client practice is visible to the client
    await conn.execute("ALTER TABLE practices ALTER COLUMN client_visible SET DEFAULT true")
    # the children 420's rollback also guards: 413's situation tables (real columns) and the legacy required documents
    await conn.execute(
        """CREATE TABLE situation_questions (key varchar(40) PRIMARY KEY, question text NOT NULL);
        INSERT INTO situation_questions VALUES ('applicant_age', 'Is the applicant 18 or older?');
        CREATE TABLE practice_situation (
            practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
            key varchar(40) NOT NULL REFERENCES situation_questions(key),
            value text NOT NULL,
            source text NOT NULL CHECK (source IN ('proposed', 'confirmed')),
            answered_by text,
            answered_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (practice_id, key));
        CREATE TABLE practice_required_documents (
            id serial PRIMARY KEY,
            practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
            document_type varchar(100) NOT NULL,
            document_label varchar(200) NOT NULL)"""
    )


async def _rows420(conn) -> list[asyncpg.Record]:
    return await conn.fetch(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key = ANY($1::text[]) ORDER BY p.source_idempotency_key",
        KEYS,
    )


async def _row(conn, index: int) -> asyncpg.Record | None:
    return await conn.fetchrow(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key = $1",
        KEYS[index],
    )


async def _count(conn, pattern: str = PREFIX) -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM practices WHERE source_idempotency_key LIKE $1", pattern
    )


async def _ready(conn) -> list[asyncpg.Record]:
    await _prepare420(conn)
    await _seed420(conn)
    await _forward(conn, _split("420")[0])
    rows = [await _row(conn, i) for i in range(len(ROWS))]
    assert all(r is not None for r in rows)
    return rows


async def _prove(pool, row: asyncpg.Record, name: str) -> dict:  # noqa: F811
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    assert opened["status"] == "on_process" and opened["proof_ready"] is False
    return await service.upload(
        pool, row["id"], opened["slots"][0]["key"], user, final_file(name), BackgroundTasks()
    )


@pytest.mark.asyncio
async def test_1_an_empty_database_inserts_nothing_and_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare420(conn)
        notices = await _forward(conn, _split("420")[0])
        assert await _rows420(conn) == []
        assert await conn.fetchval("SELECT count(*) FROM practices") == 2  # the fixture's own two
    assert any("none of the clients exists here" in n for n in notices)


def test_2a_the_batch_in_the_sql_equals_the_literal_list_of_this_test() -> None:
    text = FILE_420.read_text(encoding="utf-8")
    sql_batch = json.loads(
        re.search(r"batch CONSTANT jsonb := '(\[.*?\])'::jsonb;", text, re.S).group(1)
    )
    assert sql_batch == ROWS
    assert re.search(r"expected CONSTANT integer := (\d+);", text).group(1) == str(len(ROWS))


@pytest.mark.asyncio
async def test_2_the_eight_rows_have_the_literal_shape_and_a_second_run_adds_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        assert await _count(conn, "manual-tax:2026-10:%") == 8
        for r, (client_id, company_id, code, member, fee, notes) in zip(rows, ROWS, strict=True):
            assert (r["client_id"], r["invoice_company_id"], r["code"]) == (
                client_id, company_id, code,
            )  # fmt: skip
            assert float(r["quoted_price"]) == fee and r["actual_price"] is None
            assert (r["status"], r["payment_status"], r["priority"]) == (
                "on_process", "paid", "normal",
            )  # fmt: skip
            assert r["paid_amount"] == 0 and r["created_by"] is None
            assert r["client_visible"] is True
            assert r["assigned_to"] == _email(member)
            assert r["notes"] == notes
            assert r["start_date"] == date(2026, 11, 30)
            assert r["created_at"] == datetime(2026, 11, 30, 10, 15, tzinfo=UTC) == OPENED
            assert r["inquiry_date"] == OPENED
            assert (
                r["source_idempotency_key"] == f"manual-tax:2026-10:{client_id}:{company_id}:{code}"
            )
            meta = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
            assert meta["manual_tax_process"] == {
                "fiscal_month": "2026-10",
                "migration": 420,
                "ordered": "owner, 2026-11-30",
                "invoice": "none: paid outside Kita",
                "income": "to be recorded by accounting",
            }
        again = await _forward(conn, _split("420")[0])
        assert len(await _rows420(conn)) == 8
        assert any("0 of 8 practices inserted" in n for n in again)


@pytest.mark.asyncio
async def test_3_a_row_that_cannot_be_inserted_raises_and_leaves_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare420(conn)
        await _seed420(conn)
        await conn.execute(
            f"""CREATE FUNCTION skip_one() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.client_id = {ROWS[-1][0]} AND NEW.source_idempotency_key LIKE '%:{ROWS[-1][2]}'
                THEN RETURN NULL; END IF; RETURN NEW; END $$;
                CREATE TRIGGER skip_one BEFORE INSERT ON practices
                    FOR EACH ROW EXECUTE FUNCTION skip_one()"""
        )
        with pytest.raises(asyncpg.RaiseError, match="only 7 of 8"):
            await _forward(conn, _split("420")[0])
        assert await _rows420(conn) == []


BREAKS = [
    ("DELETE FROM clients WHERE id = {c}", "client missing or deleted"),
    ("UPDATE clients SET deleted_at = now() WHERE id = {c}", "client missing or deleted"),
    (
        "DELETE FROM client_company_links WHERE company_id = {k};"
        " DELETE FROM companies WHERE id = {k}",
        "company missing",
    ),
    ("DELETE FROM client_company_links WHERE client_id = {c}", "not linked"),
    ("UPDATE practice_types SET is_active = false WHERE code = '{t}'", "practice type"),
    ("DELETE FROM hr_bonus_rates WHERE practice_type_code = '{t}'", "no active bonus rate"),
    (
        "UPDATE hr_bonus_rates SET is_active = false WHERE practice_type_code = '{t}'",
        "no active bonus rate",
    ),
    ("UPDATE team_members SET active = false WHERE id = '{m}'", "team member"),
    ("UPDATE team_members SET department = 'setup' WHERE id = '{m}'", "team member"),
    ("UPDATE team_members SET email = ' ' WHERE id = '{m}'", "team member"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 7], ids=["monthly_row", "row_8"])
@pytest.mark.parametrize(("broken", "reason"), BREAKS)
async def test_4_one_broken_precondition_raises_and_inserts_nothing(
    pool, broken, reason, index
) -> None:  # noqa: F811
    c, k, t, m, _fee, _notes = ROWS[index]
    async with pool.acquire() as conn:
        await _prepare420(conn)
        await _seed420(conn)
        await conn.execute(broken.format(c=c, k=k, t=t, m=m))
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted") as caught:
            await _forward(conn, _split("420")[0])
        assert reason in str(caught.value)
        # rows 7 and 8 share client, company and member: the first of them names a shared break
        assert f"client {c} company {k} code " in str(caught.value)
        if "{t}" in broken:
            assert f"client {c} company {k} code {t}:" in str(caught.value)
        assert await _rows420(conn) == []


@pytest.mark.asyncio
async def test_4b_a_missing_client_while_another_exists_raises(pool) -> None:  # noqa: F811
    """Only some clients exist: the NOTICE branch must not fire, the missing one must raise."""
    async with pool.acquire() as conn:
        await _prepare420(conn)
        await _seed420(conn)
        for client_id, *_ in ROWS[:6]:
            await conn.execute("DELETE FROM client_company_links WHERE client_id = $1", client_id)
            await conn.execute("DELETE FROM clients WHERE id = $1", client_id)
        with pytest.raises(asyncpg.RaiseError, match="client missing or deleted"):
            await _forward(conn, _split("420")[0])
        assert await _rows420(conn) == []


@pytest.mark.asyncio
async def test_5_the_insert_writes_no_invoice_cash_out_log_or_event(pool) -> None:  # noqa: F811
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


@pytest.mark.asyncio
@pytest.mark.parametrize("index", [0, 1, 2, 3, 4, 5])
async def test_6a_a_monthly_first_proof_completes_and_books_one_receipt(pool, index) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = (await _ready(conn))[index]
    done = await _prove(pool, row, "monthly-report")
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
        code = ROWS[index][2]
        assert [(int(x["amount_idr"]), x["practice_type_code"]) for x in ledger] == [
            (RATES[code], code)
        ]
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0
        others = await conn.fetchval(
            "SELECT count(*) FROM practices WHERE source_idempotency_key = ANY($1::text[])"
            " AND status='on_process'",
            KEYS,
        )
        assert others == 7


@pytest.mark.asyncio
async def test_6b_the_two_services_of_one_client_complete_each_on_its_own_upload(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
    annual, coretax = rows[6], rows[7]
    assert (annual["client_id"], annual["invoice_company_id"]) == (
        coretax["client_id"],
        coretax["invoice_company_id"],
    )
    assert annual["id"] != coretax["id"] and annual["code"] != coretax["code"]
    done = await _prove(pool, annual, "annual-return")
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        statuses = {
            r["code"]: r["status"]
            for r in await conn.fetch(
                "SELECT pt.code, p.status FROM practices p JOIN practice_types pt"
                " ON pt.id=p.practice_type_id WHERE p.id = ANY($1::int[])",
                [annual["id"], coretax["id"]],
            )
        }
        assert statuses == {
            "tax_annual_company": "completed",
            "tax_coretax_activation_company": "on_process",
        }
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 1
        assert await conn.fetchval("SELECT count(*) FROM hr_delivery_bonus_events") == 1
    done = await _prove(pool, coretax, "coretax-activation")
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        ledger = await conn.fetch(
            "SELECT practice_id, practice_type_code, amount_idr FROM hr_bonus_ledger"
            " ORDER BY practice_type_code"
        )
        assert [
            (x["practice_id"], x["practice_type_code"], int(x["amount_idr"])) for x in ledger
        ] == [
            (annual["id"], "tax_annual_company", 160000),
            (coretax["id"], "tax_coretax_activation_company", 170000),
        ]
        events = await conn.fetch(
            "SELECT practice_id, event_kind FROM hr_delivery_bonus_events ORDER BY practice_id"
        )
        assert sorted(e["practice_id"] for e in events) == sorted([annual["id"], coretax["id"]])
        assert {e["event_kind"] for e in events} == {"service_delivered"}
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instant", "month"),
    [
        (datetime(2026, 12, 2, 4, tzinfo=UTC), "2026-11"),
        (datetime(2026, 12, 6, 4, tzinfo=UTC), "2026-12"),
    ],
)
async def test_6c_the_receipt_is_booked_in_the_month_of_the_proof(pool, instant, month) -> None:  # noqa: F811
    """A proof on Dec 2 lands in November, on Dec 6 in December: the real receipt writer, rows born by 420."""
    async with pool.acquire() as conn:
        row = (await _ready(conn))[2]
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
        assert int(stored["amount"]) == 130000


@pytest.mark.asyncio
async def test_7a_the_rollback_deletes_the_untouched_rows(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        await conn.execute(_split("420")[1])
        assert await _rows420(conn) == []


CHILDREN_420 = {
    **CHILDREN_410,
    "situation": (
        "INSERT INTO practice_situation(practice_id,key,value,source)"
        " VALUES($1,'applicant_age','adult','proposed')"
    ),
    "required_document": (
        "INSERT INTO practice_required_documents(practice_id,document_type,document_label)"
        " VALUES($1,'passport','Passport')"
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(CHILDREN_420))
async def test_7b_a_row_with_one_child_record_survives_the_rollback(pool, kind) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        guarded = rows[6]
        await conn.execute("ALTER TABLE hr_bonus_ledger DISABLE TRIGGER USER")
        args = (
            (guarded["id"],)
            if kind in {"document", "invoice", "document_request", "situation", "required_document"}
            else (guarded["id"], guarded["code"])
        )
        statement = CHILDREN_420[kind].replace("5912", str(guarded["client_id"]))
        await conn.execute(statement, *args)
        await conn.execute(_split("420")[1])
        left = [r["id"] for r in await _rows420(conn)]
        assert left == [guarded["id"]], kind


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "completed"])
async def test_7c_a_row_that_differs_only_by_its_status_survives_the_rollback(pool, status) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows = await _ready(conn)
        await conn.execute("UPDATE practices SET status=$2 WHERE id=$1", rows[0]["id"], status)
        await conn.execute(_split("420")[1])
        left = [r["id"] for r in await _rows420(conn)]
        assert left == [rows[0]["id"]]


@pytest.mark.asyncio
async def test_7d_the_rollbacks_of_403_404_410_leave_these_and_this_leaves_theirs(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare420(conn)
        await _seed420(conn)
        for number in ("403", "404", "410", "420"):
            await _forward(conn, _split(number)[0])
        assert await _count(conn) == 23 + 2 + 1 + 8
        for number in ("403", "404", "410"):
            await conn.execute(_split(number)[1])
        assert await _count(conn) == 8
        assert len(await _rows420(conn)) == 8
        for number in ("403", "404", "410"):
            await _forward(conn, _split(number)[0])
        await conn.execute(_split("420")[1])
        assert await _rows420(conn) == []
        assert await _count(conn) == 23 + 2 + 1


@pytest.mark.asyncio
async def test_8_a_waiver_in_flight_survives_the_rollback(pool) -> None:  # noqa: F811
    """The writer holds the practice and inserts a slot; the rollback must wait for it and then keep the row."""
    async with pool.acquire() as setup_conn:
        rows = await _ready(setup_conn)
    target = rows[0]
    holder, rolling = await pool.acquire(), await pool.acquire()
    tx = holder.transaction()
    task = None
    try:
        await tx.start()
        await holder.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", target["id"])
        await holder.execute(CHILDREN["slot"], target["id"], target["code"])
        backend = await rolling.fetchval("SELECT pg_backend_pid()")
        task = asyncio.create_task(rolling.execute(_split("420")[1]))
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
        left = [r["id"] for r in await _rows420(conn)]
        assert left == [target["id"]]
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM practice_delivery_slots WHERE practice_id=$1", target["id"]
            )
            == 1
        )


def test_9_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    assert extract_dependencies(FILE_420.read_text(encoding="utf-8")) == [410]
    forward, rollback = _split("420")
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" in rollback
