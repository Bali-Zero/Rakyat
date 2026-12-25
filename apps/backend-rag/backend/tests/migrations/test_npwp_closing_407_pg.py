"""Migration 407: the NPWP Closing service, and the two October closings moved to it (real Postgres).

Same disposable schema and helpers as the 403/404 test modules (imported, not copied); 407's own columns are added on
top. Synthetic emails only. The two practices are read from migration 404 itself.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

import asyncpg
import pytest
from fastapi import BackgroundTasks, HTTPException

from backend.app.services.hr import delivery_bonus as bonus
from backend.db.migration_base import extract_dependencies, split_migration_sql
from backend.services.crm import practice_delivery as service
from backend.services.crm.automation import _fetch_practice_data
from backend.services.crm.delivery_catalog import delivery_policy
from backend.services.crm.delivery_progress import FULL, documents_pending, wording_of
from backend.services.crm.practice_status_listener import PracticeStatusListener
from backend.services.invoicing.entities import PRACTICE_TYPE_ENTITY_KEYS
from backend.tests.db.test_delivery_progress_pg import install_trigger
from backend.tests.db.test_kita_document_delivery_pg import final_file, pool  # noqa: F401
from backend.tests.migrations.test_tax_october_npwp_closings_404_pg import (
    CODE,
    KEY4,
    _rows,
    _seed4,
    _split,
)
from backend.tests.migrations.test_tax_october_processes_403_pg import (
    CHILDREN,
    _forward,
    _prepare,
    _state,
)

pytestmark = pytest.mark.integration

FILE_407 = (
    Path(__file__).resolve().parents[2]
    / "db"
    / "migrations_v2"
    / "407_tax_npwp_closing_service.sql"
)
NEW = "tax_npwp_closing"
GOLDEN = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "invoicing"
    / ("invoice_code_entity_golden.json")
)
EVIDENCE = {
    **CHILDREN,
    "title": (
        "INSERT INTO practice_delivery_titles(practice_id,service_code,titles)"
        " VALUES($1,$2,ARRAY['t'])"
    ),
    "fingerprint": (
        "INSERT INTO practice_delivery_fingerprints(practice_id,sha256,service_code,slot_key)"
        " VALUES($1,repeat('a',64),$2,'k')"
    ),
}


def _split5() -> tuple[str, str]:
    forward, rollback = split_migration_sql(FILE_407.read_text(encoding="utf-8"))
    assert rollback
    return forward, rollback


async def _extend(conn) -> None:
    """The columns and the unique code that 407 reads or writes, on top of 403/404's schema."""
    await conn.execute(
        """
        ALTER TABLE practices ADD COLUMN practice_type_code text;
        ALTER TABLE practice_types ADD COLUMN description text, ADD COLUMN base_price numeric,
            ADD COLUMN typical_duration_days int, ADD COLUMN updated_at timestamptz;
        CREATE UNIQUE INDEX uq_practice_types_code ON practice_types (code);
        CREATE SEQUENCE practice_type_ids START 500;
        ALTER TABLE practice_types ALTER COLUMN id SET DEFAULT nextval('practice_type_ids');
        """
    )


async def _after_404(conn) -> list[asyncpg.Record]:
    await _prepare(conn)
    await _seed4(conn)
    await _extend(conn)
    await _forward(conn, _split("404")[0])
    return await _rows(conn)


async def _after_407(conn) -> tuple[list[asyncpg.Record], list[str]]:
    await _after_404(conn)
    notices = await _forward(conn, _split5()[0])
    return await _rows(conn), notices


async def _type_code(conn, practice_id: int) -> str:
    return await conn.fetchval(
        "SELECT pt.code FROM practices p JOIN practice_types pt ON pt.id=p.practice_type_id"
        " WHERE p.id=$1",
        practice_id,
    )


def _meta(row) -> dict:
    meta = row["metadata"]
    return json.loads(meta) if isinstance(meta, str) else meta


async def _snapshot(conn) -> list:
    return await conn.fetch(
        "SELECT to_jsonb(t) - 'updated_at' AS j FROM practice_types t WHERE code=$1"
        " UNION ALL SELECT to_jsonb(r) - 'updated_at' FROM hr_bonus_rates r"
        " WHERE practice_type_code=$1",
        NEW,
    )


# ── the catalogue ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_1_the_type_and_the_rate_are_as_ruled_and_a_second_run_changes_nothing(
    pool,  # noqa: F811
) -> None:
    async with pool.acquire() as conn:
        await _after_407(conn)
        kind = await conn.fetchrow("SELECT * FROM practice_types WHERE code=$1", NEW)
        assert (kind["name"], kind["category"], kind["is_active"]) == ("NPWP Closing", "tax", True)
        assert kind["base_price"] is None and kind["typical_duration_days"] is None
        assert kind["description"] == "Closing of a taxpayer number (NPWP) at the tax office"
        rate = await conn.fetchrow("SELECT * FROM hr_bonus_rates WHERE practice_type_code=$1", NEW)
        assert int(rate["amount_idr"]) == 1_500_000 and rate["forfeit_below_idr"] is None
        assert (str(rate["effective_from"]), rate["effective_to"], rate["is_active"]) == (
            "2026-11-01", None, True,
        )  # fmt: skip
        assert rate["notes"] == "NPWP closing, owner 2026-11-30"
        before = await _snapshot(conn)
        again = await _forward(conn, _split5()[0])
        assert await _snapshot(conn) == before
        assert await conn.fetchval("SELECT count(*) FROM practice_types WHERE code=$1", NEW) == 1
        assert any("0 practices moved" in n for n in again)


@pytest.mark.asyncio
async def test_1b_a_schema_without_the_404_columns_gets_the_catalogue_and_moves_nothing(
    pool,  # noqa: F811
) -> None:
    """A fresh or CI database: practices has no metadata or idempotency key, 404 inserted nothing."""
    async with pool.acquire() as conn:
        await conn.execute(
            """
            ALTER TABLE practice_types ADD COLUMN description text, ADD COLUMN base_price numeric,
                ADD COLUMN typical_duration_days int, ADD COLUMN updated_at timestamptz,
                ADD COLUMN is_active boolean DEFAULT true;
            CREATE UNIQUE INDEX uq_practice_types_code ON practice_types (code);
            CREATE SEQUENCE practice_type_ids START 500;
            ALTER TABLE practice_types ALTER COLUMN id SET DEFAULT nextval('practice_type_ids');
            """
        )
        notices = await _forward(conn, _split5()[0])
        assert any("no practices to move" in n for n in notices)
        assert await conn.fetchval("SELECT count(*) FROM practice_types WHERE code=$1", NEW) == 1
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code=$1", NEW) == 1  # fmt: skip
        await conn.execute(_split5()[1])  # the rollback survives the same schema
        assert await conn.fetchval("SELECT count(*) FROM practice_types WHERE code=$1", NEW) == 0


def test_2_the_head_readers_load_the_new_code_and_the_public_service_stays() -> None:
    """At this head the invoice map, the golden and the delivery catalogue know the code.

    It does not prove release order: it cannot see what the machines serving during the migration run.
    """
    assert PRACTICE_TYPE_ENTITY_KEYS[NEW] == "permata_bali_nol_konsultan"
    assert PRACTICE_TYPE_ENTITY_KEYS["tax_close_pma_company"] == "mandiri_bali_nol_impresariat"
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert golden[NEW] == "permata_bali_nol_konsultan"
    policy = delivery_policy(NEW)
    assert policy is not None and policy["bonus_trigger"] == "service_delivered"
    assert [s["label"] for s in policy["slots"]] == ["NPWP deregistration confirmation"]
    assert policy["followup_slot"] is None and policy["bonus_slot"] is None
    # the public service stays, with its own proof
    assert [slot["label"] for slot in delivery_policy("tax_close_pma_company")["slots"]] == [
        "Tax deregistration confirmation"
    ]


def test_3_the_service_is_not_on_the_public_price_lists() -> None:
    root = Path(__file__).resolve().parents[5]
    for relative in (
        "apps/backend-rag/backend/data/bali_zero_official_prices_2026.json",
        "apps/mouth/data/bali-zero-prices.json",
    ):
        text = (root / relative).read_text(encoding="utf-8")
        assert NEW not in text and "NPWP Closing" not in text, relative
        assert "Close PMA Company" in text, relative  # the public item is untouched


# ── the two practices ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_4_both_practices_are_retyped_and_nothing_else_moves(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        opened = await _after_404(conn)
        before = {r["id"]: dict(r) for r in opened}
        rows, notices = await _after_407_from(conn)
        assert len(rows) == 2 and any("2 practices moved" in n for n in notices)
        for r in rows:
            assert (r["code"], r["status"], r["payment_status"]) == (NEW, "on_process", "paid")
            meta = _meta(r)["manual_tax_process"]
            assert meta["retyped_by_migration"] == 407 and meta["migration"] == 404
            old = before[r["id"]]
            for column in (
                "client_id", "assigned_to", "quoted_price", "notes", "created_at", "inquiry_date",
                "invoice_company_id", "source_idempotency_key", "start_date", "priority",
            ):  # fmt: skip
                assert r[column] == old[column], column
        for table in ("invoices", "practice_status_log", "activity_log", "hr_bonus_ledger"):
            assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 0, table
        again = await _forward(conn, _split5()[0])
        assert any("0 practices moved" in n for n in again)
        assert [r["code"] for r in await _rows(conn)] == [NEW, NEW]


async def _after_407_from(conn) -> tuple[list[asyncpg.Record], list[str]]:
    notices = await _forward(conn, _split5()[0])
    return await _rows(conn), notices


@pytest.mark.asyncio
async def test_5_the_practice_type_code_follows_only_where_it_is_set(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        first, second = await _after_404(conn)
        await conn.execute(
            "UPDATE practices SET practice_type_code=$2 WHERE id=$1", first["id"], CODE
        )
        await _forward(conn, _split5()[0])
        codes = {
            r["id"]: r["practice_type_code"]
            for r in await conn.fetch("SELECT id, practice_type_code FROM practices WHERE id=ANY($1)", [first["id"], second["id"]])
        }  # fmt: skip
        assert codes == {first["id"]: NEW, second["id"]: None}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", sorted(EVIDENCE))
async def test_6_a_row_with_delivery_evidence_is_left_with_a_notice_and_no_error(
    pool,  # noqa: F811
    kind,
) -> None:
    async with pool.acquire() as conn:
        guarded, plain = await _after_404(conn)
        await conn.execute("ALTER TABLE hr_bonus_ledger DISABLE TRIGGER USER")
        await conn.execute(EVIDENCE[kind], guarded["id"], guarded["code"])
        notices = await _forward(conn, _split5()[0])  # must not raise
        assert await _type_code(conn, guarded["id"]) == CODE, kind
        assert await _type_code(conn, plain["id"]) == NEW
        assert (
            "retyped_by_migration"
            not in _meta(await conn.fetchrow("SELECT * FROM practices WHERE id=$1", guarded["id"]))[
                "manual_tax_process"
            ]
        )
        assert any(f"practice {guarded['id']} is not untouched" in n for n in notices), kind
        assert any("1 practices moved" in n for n in notices)


@pytest.mark.asyncio
async def test_7_a_completed_row_is_left_with_a_notice(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        done, plain = await _after_404(conn)
        await conn.execute("UPDATE practices SET status='completed' WHERE id=$1", done["id"])
        notices = await _forward(conn, _split5()[0])
        assert await _type_code(conn, done["id"]) == CODE
        assert await _type_code(conn, plain["id"]) == NEW
        assert any(f"practice {done['id']} is not untouched" in n for n in notices)


@pytest.mark.asyncio
async def test_8_a_close_row_of_another_migration_and_a_403_row_stay_where_they_are(
    pool,  # noqa: F811
) -> None:
    async with pool.acquire() as conn:
        await _after_404(conn)
        type_id = await conn.fetchval("SELECT id FROM practice_types WHERE code=$1", CODE)

        async def foreign(key: str, migration: int) -> int:
            return await conn.fetchval(
                "INSERT INTO practices(client_id, practice_type_id, status, payment_status,"
                " source_idempotency_key, metadata) VALUES (999, $1, 'on_process', 'paid', $2,"
                " jsonb_build_object('manual_tax_process', jsonb_build_object('migration', $3::int)))"
                " RETURNING id",
                type_id,
                key,
                migration,
            )

        close_403 = await foreign("manual-tax:2026-10:close:999:999", 403)
        monthly_403 = await foreign("manual-tax:2026-10:999:999", 403)
        await _forward(conn, _split5()[0])
        assert await _type_code(conn, close_403) == CODE
        assert await _type_code(conn, monthly_403) == CODE
        assert [r["code"] for r in await _rows(conn, KEY4) if r["id"] not in (close_403,)] == [
            NEW,
            NEW,
        ]


# ── the first proof, through the real delivery service and the real listener ───


async def _proof(pool, row) -> dict:  # noqa: F811
    user = {"email": row["assigned_to"], "role": "consultant"}
    opened = await _state(pool, row["id"], user)
    assert opened["status"] == "on_process"
    return await service.upload(
        pool, row["id"], opened["slots"][0]["key"], user, final_file("closing"), BackgroundTasks()
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("which", [0, 1])
async def test_9_the_first_proof_completes_books_1_500_000_and_the_mail_names_the_closing(
    pool,  # noqa: F811
    which,
) -> None:
    async with pool.acquire() as conn:
        await _after_404(conn)
        await install_trigger(conn)
        rows, _ = await _after_407_from(conn)
        row = rows[which]
        # the retyping itself emitted no practice_changed event: no mail, no payment mail
        assert await conn.fetchval("SELECT count(*) FROM events_outbox") == 0
    done = await _proof(pool, row)
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        ledger = await conn.fetch(
            "SELECT amount_idr, practice_type_code FROM hr_bonus_ledger WHERE practice_id=$1",
            row["id"],
        )
        assert [(int(r["amount_idr"]), r["practice_type_code"]) for r in ledger] == [
            (1_500_000, NEW)
        ]
        events = await conn.fetch(
            "SELECT event_kind FROM hr_delivery_bonus_events WHERE practice_id=$1", row["id"]
        )
        assert [e["event_kind"] for e in events] == ["service_delivered"]
        assert await conn.fetchval("SELECT count(*) FROM invoices") == 0
        found = await documents_pending(conn, row["id"])
        assert wording_of(found) == FULL, f"the completion wording is {wording_of(found)}, not full"
        assert found is not None and found.pending is False
        payload = await conn.fetchval(
            "SELECT payload::text FROM events_outbox WHERE channel='practice_changed'"
            " ORDER BY id DESC LIMIT 1"
        )
    with patch("backend.services.crm.practice_status_listener.ProcessAutomationService") as pas:
        svc = pas.return_value

        async def practice_with_type(pid: int) -> dict | None:
            return await _fetch_practice_data(pool, pid)

        svc._fetch_practice_data = AsyncMock(side_effect=practice_with_type)
        svc._fetch_client_data = AsyncMock(
            return_value={"full_name": "CLIENT", "email": "client-mailbox-token"}
        )
        listener = PracticeStatusListener("postgres://unused", pool)
    listener._send_logged = AsyncMock()
    listener._recorded_without_notifications = AsyncMock(return_value=False)
    await listener._handle_notification(payload)
    listener._send_logged.assert_awaited_once()
    subject, body = listener._send_logged.await_args.args[4:6]
    assert "NPWP Closing" in subject and "Close PMA Company" not in subject
    assert subject.startswith("[CLIENT]") and "Documents Are Ready" in subject
    assert "first documents delivered" not in subject and "remaining documents" not in body
    assert "Close PMA Company" not in body and "fully complete" in body


@pytest.mark.asyncio
async def test_10_the_award_month_follows_the_opening_date(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
        cases = [
            (rows[0], datetime(2026, 12, 2, 4, tzinfo=UTC), "2026-11"),
            (rows[1], datetime(2026, 12, 6, 4, tzinfo=UTC), "2026-12"),
        ]
        for row, instant, month in cases:
            async with conn.transaction():
                await conn.execute("UPDATE practices SET status='completed' WHERE id=$1", row["id"])
                await conn.fetchrow("SELECT id FROM practices WHERE id=$1 FOR UPDATE", row["id"])
                await bonus.record_delivery_bonus(
                    conn, row["id"], row["code"], row["assigned_to"], "service_delivered",
                    earned_at=instant,
                )  # fmt: skip
            stored = await conn.fetchrow(
                """SELECT l.amount_idr,
                          to_char(e.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS event_month,
                          to_char(l.awarded_at AT TIME ZONE 'Asia/Makassar','YYYY-MM') AS ledger_month
                   FROM hr_delivery_bonus_events e JOIN hr_bonus_ledger l ON l.practice_id=e.practice_id
                   WHERE e.practice_id=$1""",
                row["id"],
            )
            assert int(stored["amount_idr"]) == 1_500_000
            assert (stored["event_month"], stored["ledger_month"]) == (month, month)


# ── the rollback ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_11_the_rollback_returns_the_untouched_rows_and_removes_the_unused_type(
    pool,  # noqa: F811
) -> None:
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
        await conn.execute(_split5()[1])
        back = await _rows(conn)
        assert [r["code"] for r in back] == [CODE, CODE]
        for r in back:
            assert "retyped_by_migration" not in _meta(r)["manual_tax_process"]
            assert _meta(r)["manual_tax_process"]["migration"] == 404
        assert await conn.fetchval("SELECT count(*) FROM practice_types WHERE code=$1", NEW) == 0
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code=$1", NEW) == 0  # fmt: skip
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code=$1", CODE) == 1  # fmt: skip
        again = await _forward(conn, _split5()[0])  # forward, rollback, forward
        assert [r["code"] for r in await _rows(conn)] == [NEW, NEW] and any(
            "2 practices moved" in n for n in again
        )


@pytest.mark.asyncio
async def test_12_a_row_that_moved_on_stays_and_keeps_the_type_and_the_rate(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
    proven, plain = rows
    await _proof(pool, proven)
    async with pool.acquire() as conn:
        notices: list[str] = []
        conn.add_log_listener(lambda _c, m: notices.append(m.message))
        await conn.execute(_split5()[1])
        assert await _type_code(conn, proven["id"]) == NEW  # completed, with a receipt
        assert await _type_code(conn, plain["id"]) == CODE
        row = await conn.fetchrow("SELECT * FROM practices WHERE id=$1", proven["id"])
        assert _meta(row)["manual_tax_process"]["retyped_by_migration"] == 407
        kind = await conn.fetchrow("SELECT is_active FROM practice_types WHERE code=$1", NEW)
        assert kind["is_active"] is False  # in use: never deleted
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code=$1", NEW) == 1  # fmt: skip
        assert any("stays, inactive" in n for n in notices)


@pytest.mark.asyncio
async def test_13_a_practice_that_stays_on_the_type_keeps_the_rate_and_its_proof_books_it(
    pool,  # noqa: F811
) -> None:
    """Rollback with a practice still on the type: type inactive, rate untouched, the next proof is paid."""
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
        later = await conn.fetchrow("SELECT * FROM practices WHERE id=$1", rows[0]["id"])
        # a practice opened on the new type after the move (no evidence, so the move-back also takes it,
        # unless it carries no 404 key): it has no 404 key, so only the type guard decides.
        new_id = await conn.fetchval("SELECT id FROM practice_types WHERE code=$1", NEW)
        stays = await conn.fetchval(
            "INSERT INTO practices(client_id, practice_type_id, status, payment_status, assigned_to)"
            " VALUES ($1, $2, 'on_process', 'paid', $3) RETURNING id",
            later["client_id"],
            new_id,
            later["assigned_to"],
        )
        notices: list[str] = []
        conn.add_log_listener(lambda _c, m: notices.append(m.message))
        await conn.execute(_split5()[1])
        assert await _type_code(conn, rows[0]["id"]) == CODE  # the two 404 rows went back
        assert await _type_code(conn, stays) == NEW
        assert await conn.fetchval("SELECT is_active FROM practice_types WHERE code=$1", NEW) is False  # fmt: skip
        rate = await conn.fetchrow("SELECT * FROM hr_bonus_rates WHERE practice_type_code=$1", NEW)
        assert (
            rate is not None and rate["is_active"] is True and int(rate["amount_idr"]) == 1_500_000
        )
        assert any("its rate stays, active" in n for n in notices)
        row = await conn.fetchrow("SELECT * FROM practices WHERE id=$1", stays)
    done = await _proof(pool, row)  # the inactive type does not block delivery
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        ledger = await conn.fetch(
            "SELECT amount_idr, status FROM hr_bonus_ledger WHERE practice_id=$1", stays
        )
        assert [int(r["amount_idr"]) for r in ledger] == [1_500_000]


@pytest.mark.asyncio
async def test_13b_a_row_with_evidence_that_stays_also_keeps_the_rate(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
        await conn.execute(EVIDENCE["slot"], rows[0]["id"], NEW)
        await conn.execute(_split5()[1])
        assert await _type_code(conn, rows[0]["id"]) == NEW
        assert await _type_code(conn, rows[1]["id"]) == CODE
        assert await conn.fetchval("SELECT is_active FROM practice_types WHERE code=$1", NEW) is False  # fmt: skip
        assert await conn.fetchval("SELECT count(*) FROM hr_bonus_rates WHERE practice_type_code=$1", NEW) == 1  # fmt: skip


# ── an upload that crosses the move ────────────────────────────────────────────

MARKER = "case-delivery:{pid}:0:{key}:{digest}"


async def _stray(conn, practice_id: int, key: str | None) -> None:
    key = None if key is None else f"{key}:{practice_id}"  # the column is unique
    await conn.execute(
        "INSERT INTO documents(practice_id, client_id, intake_idempotency_key, file_id, status)"
        " SELECT id, client_id, $2, 'f', 'active' FROM practices WHERE id=$1",
        practice_id,
        key,
    )


@pytest.mark.asyncio
async def test_15_a_practice_with_a_staged_delivery_file_is_not_moved(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        guarded, plain = await _after_404(conn)
        await _stray(
            conn, guarded["id"], MARKER.format(pid=guarded["id"], key="document_1", digest="d")
        )
        notices = await _forward(conn, _split5()[0])
        assert await _type_code(conn, guarded["id"]) == CODE
        assert await _type_code(conn, plain["id"]) == NEW
        assert any(f"practice {guarded['id']} is not untouched" in n for n in notices)


@pytest.mark.asyncio
@pytest.mark.parametrize("key", [None, "intake:attachment", "case-delivery:999:0:document_1:d"])
async def test_16_a_document_without_this_practices_marker_does_not_block_the_move(
    pool,  # noqa: F811
    key,
) -> None:
    async with pool.acquire() as conn:
        first, second = await _after_404(conn)
        for row in (first, second):
            await _stray(conn, row["id"], key)
        await _forward(conn, _split5()[0])
        assert [r["code"] for r in await _rows(conn)] == [NEW, NEW]


@pytest.mark.asyncio
async def test_17_the_move_back_leaves_a_practice_with_a_staged_delivery_file(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        rows, _ = await _after_407(conn)
        await _stray(
            conn, rows[0]["id"], MARKER.format(pid=rows[0]["id"], key="document_1", digest="d")
        )
        await conn.execute(_split5()[1])
        assert await _type_code(conn, rows[0]["id"]) == NEW
        assert await _type_code(conn, rows[1]["id"]) == CODE


async def _move_in_pool(pool) -> None:  # noqa: F811
    async with pool.acquire() as conn:
        await _forward(conn, _split5()[0])


@pytest.mark.asyncio
async def test_18_a_stage_that_commits_before_the_move_completes_on_the_old_type(
    pool,  # noqa: F811
    monkeypatch,
) -> None:
    async with pool.acquire() as conn:
        row = (await _after_404(conn))[0]
    real_stage = service.stage

    async def stage_then_move(*args, **kwargs):
        await real_stage(*args, **kwargs)
        await _move_in_pool(pool)

    monkeypatch.setattr(service, "stage", stage_then_move)
    done = await _proof(pool, row)
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        assert await _type_code(conn, row["id"]) == CODE  # the guard saw the staged file
        assert await conn.fetchval("SELECT count(*) FROM practice_delivery_completions WHERE practice_id=$1", row["id"]) == 1  # fmt: skip


@pytest.mark.asyncio
async def test_19_a_stage_that_commits_after_the_move_is_refused_and_the_retry_needs_the_stray_row_archived(
    pool,  # noqa: F811
    monkeypatch,
) -> None:
    """Interleaving (b): the snapshot predates the move, the staged row lands after it.

    The tax closing keeps its proof in box 3, which the new type does not have: the upload is refused there (400).
    Measured here: the retry of the same file is REFUSED (409, the stray row has the old type's slot key in
    its marker, so the retry stages a new row and the uploader sees the same content), writes nothing, and
    passes once the stray row is archived the way the product's own route does.
    """
    async with pool.acquire() as conn:
        await _after_404(conn)
        row = (await _rows(conn))[0]
    real_stage = service.stage

    async def move_then_stage(*args, **kwargs):
        await _move_in_pool(pool)
        await real_stage(*args, **kwargs)

    monkeypatch.setattr(service, "stage", move_then_stage)
    with pytest.raises(HTTPException) as crossed:
        await _proof(pool, row)
    assert crossed.value.status_code == 400
    assert crossed.value.detail == "This slot is not part of the practice's delivery"
    monkeypatch.setattr(service, "stage", real_stage)

    async def nothing_written(conn) -> None:
        for table in (
            "practice_delivery_slots",
            "practice_delivery_fingerprints",
            "practice_delivery_completions",
            "hr_delivery_bonus_events",
            "hr_bonus_ledger",
        ):
            n = await conn.fetchval(f"SELECT count(*) FROM {table} WHERE practice_id=$1", row["id"])
            assert n == 0, table

    async with pool.acquire() as conn:
        assert await _type_code(conn, row["id"]) == NEW
        await nothing_written(conn)
        stray = await conn.fetch(
            "SELECT id, client_visible, is_archived FROM documents WHERE practice_id=$1", row["id"]
        )
        assert len(stray) == 1 and stray[0]["client_visible"] is False  # private, unpublished
    with pytest.raises(HTTPException) as retry:
        await _proof(pool, row)
    assert retry.value.status_code == 409
    assert retry.value.detail == "Duplicate file: same subject and contents"
    async with pool.acquire() as conn:
        await nothing_written(conn)
        assert await conn.fetchval("SELECT count(*) FROM documents WHERE practice_id=$1", row["id"]) == 1  # fmt: skip
        # The product's own soft delete (app/routers/crm_enhanced_documents.py:676, archive_document).
        await conn.execute(
            "UPDATE documents SET is_archived = true, updated_at = NOW() WHERE id = $1 AND client_id = $2",
            stray[0]["id"],
            row["client_id"],
        )
    done = await _proof(pool, row)
    assert done["status"] == "completed"
    async with pool.acquire() as conn:
        ledger = await conn.fetch(
            "SELECT amount_idr FROM hr_bonus_ledger WHERE practice_id=$1", row["id"]
        )
        assert [int(r["amount_idr"]) for r in ledger] == [1_500_000]
        assert wording_of(await documents_pending(conn, row["id"])) == FULL
        docs = await conn.fetch(
            "SELECT id, client_visible, is_archived FROM documents WHERE practice_id=$1 ORDER BY id",
            row["id"],
        )
        assert [(d["id"], d["client_visible"], bool(d["is_archived"])) for d in docs] == [
            (stray[0]["id"], False, True),  # the stray row stays archived and unpublished
            (docs[1]["id"], True, False),  # the retry's own file is the published proof
        ]


def test_14_the_runner_sees_the_dependency_and_the_rollback_marker() -> None:
    assert extract_dependencies(FILE_407.read_text(encoding="utf-8")) == [404]
    forward, rollback = _split5()
    assert "DELETE FROM practices" not in forward and "DELETE FROM practices" not in rollback
