"""Migration 410 opens the October 2026 internal monthly practice in Final delivery (real Postgres).

Same disposable schema and helpers as the 403 and 404 test modules (imported, not copied). Expectations for the row
are written here as literals, not read from the SQL. Synthetic emails only.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import asyncpg
import pytest
from fastapi import BackgroundTasks

from backend.app.services.hr import delivery_bonus as bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.services.crm import practice_delivery as service
from backend.services.crm.delivery_progress import NEUTRAL, documents_pending, wording_of
from backend.services.crm.practice_status_listener import _milestone_content
from backend.tests.db.test_kita_document_delivery_pg import final_file, pool  # noqa: F401
from backend.tests.migrations.test_tax_october_npwp_closings_404_pg import (
    FILE_404,
    _seed4,
)
from backend.tests.migrations.test_tax_october_processes_403_pg import (
    CHILDREN,
    FILE_403,
    OPENED,
    _email,
    _forward,
    _prepare,
    _state,
)

pytestmark = pytest.mark.integration

FILE_410 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "410_tax_october_2026_internal_monthly.sql"
)
FILES = {"403": FILE_403, "404": FILE_404, "410": FILE_410}
KEY = "manual-tax:2026-10:internal:5912:1386"
CLIENT, COMPANY = 5912, 1386
CODE = "tax_monthly_basic_0_50"
MEMBER = "4db68732-1f66-420e-93f7-cedcad404779"
RATE = 150000


def _split(number: str) -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILES[number].read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _seed410(conn) -> None:
    """403's and 404's seeds, the rate of the monthly type at 150,000, and 410's client, company and link."""
    await _seed4(conn)
    await conn.execute(
        "UPDATE hr_bonus_rates SET amount_idr=$2, is_active=true WHERE practice_type_code=$1",
        CODE,
        RATE,
    )
    await conn.execute("INSERT INTO clients VALUES($1)", CLIENT)
    await conn.execute("INSERT INTO companies VALUES($1)", COMPANY)
    await conn.execute(
        "INSERT INTO client_company_links(company_id,client_id) VALUES($1,$2)", COMPANY, CLIENT
    )


async def _prepare410(conn) -> None:
    await _prepare(conn)
    await conn.execute(
        """CREATE TABLE practice_document_requests(
               id bigserial primary key,
               practice_id int NOT NULL REFERENCES practices(id) ON DELETE CASCADE);
           ALTER TABLE documents ADD FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE;
           ALTER TABLE invoices ADD FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE"""
    )


async def _row(conn) -> asyncpg.Record | None:
    return await conn.fetchrow(
        "SELECT p.*, pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.source_idempotency_key = $1",
        KEY,
    )


async def _count(conn, pattern: str = "manual-tax:2026-10:internal:%") -> int:
    return await conn.fetchval(
        "SELECT count(*) FROM practices WHERE source_idempotency_key LIKE $1", pattern
    )


async def _ready(conn) -> asyncpg.Record:
    await _prepare410(conn)
    await _seed410(conn)
    await _forward(conn, _split("410")[0])
    row = await _row(conn)
    assert row is not None
    return row


@pytest.mark.asyncio
async def test_1_an_empty_database_inserts_nothing_and_passes(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare410(conn)
        notices = await _forward(conn, _split("410")[0])
        assert await _row(conn) is None
        assert await conn.fetchval("SELECT count(*) FROM practices") == 2  # the fixture's own two
    assert any("the client does not exist here" in n for n in notices)


@pytest.mark.asyncio
async def test_2_the_row_has_the_literal_shape_and_a_second_run_adds_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        r = await _ready(conn)
        assert r["client_id"] == 5912 and r["invoice_company_id"] == 1386
        assert r["code"] == "tax_monthly_basic_0_50"
        assert (r["status"], r["payment_status"], r["priority"]) == ("on_process", "paid", "normal")
        assert float(r["quoted_price"]) == 0 and r["actual_price"] is None and r["paid_amount"] == 0
        assert r["client_visible"] is False
        assert r["created_at"] == datetime(2026, 11, 30, 10, 15, tzinfo=UTC) == OPENED
        assert r["inquiry_date"] == datetime(2026, 11, 30, 10, 15, tzinfo=UTC)
        assert r["start_date"] == date(2026, 11, 30) and r["created_by"] is None
        assert r["assigned_to"] == _email("4db68732-1f66-420e-93f7-cedcad404779")
        assert r["notes"] == "Monthly Tax Report October 2026 (internal)"
        assert r["source_idempotency_key"] == "manual-tax:2026-10:internal:5912:1386"
        meta = json.loads(r["metadata"]) if isinstance(r["metadata"], str) else r["metadata"]
        assert meta["manual_tax_process"]["migration"] == 410
        assert meta["manual_tax_process"]["period"] == "2026-10"
        assert meta["manual_tax_process"]["internal"] is True
        again = await _forward(conn, _split("410")[0])
        assert await _count(conn) == 1
        assert any("0 of 1 practices inserted" in n for n in again)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "broken",
    [
        "UPDATE clients SET deleted_at = now() WHERE id = 5912",
        "DELETE FROM client_company_links WHERE client_id = 5912",
        "UPDATE practice_types SET is_active = false WHERE code = 'tax_monthly_basic_0_50'",
        "DELETE FROM hr_bonus_rates WHERE practice_type_code = 'tax_monthly_basic_0_50'",
        "UPDATE hr_bonus_rates SET is_active = false WHERE practice_type_code = 'tax_monthly_basic_0_50'",
        "UPDATE team_members SET active = false WHERE id = '4db68732-1f66-420e-93f7-cedcad404779'",
        "UPDATE team_members SET department = 'setup' WHERE id = '4db68732-1f66-420e-93f7-cedcad404779'",
        "UPDATE team_members SET email = ' ' WHERE id = '4db68732-1f66-420e-93f7-cedcad404779'",
    ],
)
async def test_4_one_broken_precondition_raises_and_inserts_nothing(pool, broken) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare410(conn)
        await _seed410(conn)
        await conn.execute(broken)
        with pytest.raises(asyncpg.RaiseError, match="nothing inserted"):
            await _forward(conn, _split("410")[0])
        assert await _row(conn) is None


@pytest.mark.asyncio
async def test_4b_a_missing_company_raises_and_inserts_nothing(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare410(conn)
        await _seed410(conn)
        await conn.execute("DELETE FROM client_company_links WHERE company_id = 1386")
        await conn.execute("DELETE FROM companies WHERE id = 1386")
        with pytest.raises(asyncpg.RaiseError, match="company missing"):
            await _forward(conn, _split("410")[0])
        assert await _row(conn) is None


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
async def test_6_the_first_proof_completes_it_books_the_receipt_and_stays_internal(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = await _ready(conn)
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    assert opened["status"] == "on_process" and opened["proof_ready"] is False
    done = await service.upload(
        pool,
        row["id"],
        opened["slots"][0]["key"],
        user,
        final_file("monthly-report"),
        BackgroundTasks(),
    )
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        events = await conn.fetch(
            "SELECT event_kind FROM hr_delivery_bonus_events WHERE practice_id=$1", row["id"]
        )
        assert [e["event_kind"] for e in events] == ["service_delivered"]
        ledger = await conn.fetch(
            "SELECT amount_idr FROM hr_bonus_ledger WHERE practice_id=$1", row["id"]
        )
        assert [int(x["amount_idr"]) for x in ledger] == [150000]
        docs = await conn.fetch(
            "SELECT client_visible FROM documents WHERE practice_id=$1", row["id"]
        )
        assert len(docs) == 1 and docs[0]["client_visible"] is False
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0
        assert (
            await conn.fetchval(
                "SELECT count(*) FROM timeline_events WHERE practice_id=$1", row["id"]
            )
            == 0
        )
        assert wording_of(await documents_pending(conn, row["id"])) == NEUTRAL
        assert await service.completion_wording(conn, row["id"]) == NEUTRAL
        wording = await service.completion_wording(conn, row["id"])
    subject, _body = _milestone_content("Client", "Monthly tax", row["id"], "completed", wording)
    assert subject == "[CLIENT] Completed: Your Monthly tax"
    assert "Documents Are Ready" not in subject


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("instant", "month"),
    [
        (datetime(2026, 12, 2, 4, tzinfo=UTC), "2026-11"),
        (datetime(2026, 12, 6, 4, tzinfo=UTC), "2026-12"),
    ],
)
async def test_6b_the_receipt_is_booked_in_the_month_of_the_proof(pool, instant, month) -> None:  # noqa: F811
    """A proof on Dec 2 lands in November, on Dec 6 in December; both at the 150,000 rate."""
    async with pool.acquire() as conn:
        row = await _ready(conn)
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
        assert int(stored["amount"]) == 150000


@pytest.mark.asyncio
async def test_7a_the_rollback_deletes_the_untouched_row(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _ready(conn)
        await conn.execute(_split("410")[1])
        assert await _row(conn) is None


CHILDREN_410 = {
    **CHILDREN,
    "title": (
        "INSERT INTO practice_delivery_titles(practice_id,service_code,titles) VALUES($1,$2,ARRAY['t'])"
    ),
    "fingerprint": (
        "INSERT INTO practice_delivery_fingerprints(practice_id,service_code,slot_key,sha256)"
        " VALUES($1,$2,'k',repeat('a',64))"
    ),
    "document": "INSERT INTO documents(practice_id,client_id) VALUES($1,5912)",
    "invoice": "INSERT INTO invoices(practice_id,amount_idr) VALUES($1,1)",
    "document_request": "INSERT INTO practice_document_requests(practice_id) VALUES($1)",
}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(CHILDREN_410))
async def test_7b_a_row_with_one_child_record_survives_the_rollback(pool, kind) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = await _ready(conn)
        await conn.execute("ALTER TABLE hr_bonus_ledger DISABLE TRIGGER USER")
        args = (
            (row["id"],)
            if kind in {"document", "invoice", "document_request"}
            else (
                row["id"],
                row["code"],
            )
        )
        await conn.execute(CHILDREN_410[kind], *args)
        await conn.execute(_split("410")[1])
        assert (await _row(conn)) is not None, kind


@pytest.mark.asyncio
async def test_7c_a_row_that_differs_only_by_its_status_survives_the_rollback(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        row = await _ready(conn)
        await conn.execute("UPDATE practices SET status='cancelled' WHERE id=$1", row["id"])
        await conn.execute(_split("410")[1])
        assert (await _row(conn)) is not None


@pytest.mark.asyncio
async def test_7d_the_rollbacks_of_403_and_404_leave_it_and_it_leaves_theirs(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _prepare410(conn)
        await _seed410(conn)
        for number in ("403", "404", "410"):
            await _forward(conn, _split(number)[0])
        assert await _count(conn, "manual-tax:2026-10:%") == 23 + 2 + 1
        await conn.execute(_split("403")[1])
        await conn.execute(_split("404")[1])
        assert await _count(conn, "manual-tax:2026-10:%") == 1
        assert await _row(conn) is not None
        for number in ("403", "404"):
            await _forward(conn, _split(number)[0])
        await conn.execute(_split("410")[1])
        assert await _row(conn) is None
        assert await _count(conn, "manual-tax:2026-10:%") == 25


def test_8_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    assert extract_dependencies(FILE_410.read_text(encoding="utf-8")) == [403]
    forward, rollback = _split("410")
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" in rollback
