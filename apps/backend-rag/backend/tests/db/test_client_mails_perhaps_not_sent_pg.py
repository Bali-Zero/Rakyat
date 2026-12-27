"""The owner's night summary names the practices whose client perhaps did not get a mail.

A local test database only. Each test has a schema of its own: the application's tables copied with
sequences of their own and the trigger function of the migrations, nothing of the public schema in
reach. The mails are caught at the transport, never sent. All data is invented.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio

from backend.app.core.config import settings
from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.accounting.reconcile_service import HISTORICAL_NOTE, UNDO_NOTE
from backend.services.crm.stale_practice_notifier import StalePracticeNotifier
from backend.tests.db.test_auto_practice_creator_pg import _is_local_test_dsn

DSN = os.environ.get("TEST_DATABASE_URL", "")
TABLES = "clients practice_types practices email_send_log events_outbox reconciliation_log".split()
_MIGRATION = Path(__file__).parents[2] / "db/migrations_v2/444_issued_visa_receipts.sql"
TRIGGER_FUNCTION = re.search(  # as its last migration defines it
    r"CREATE OR REPLACE FUNCTION notify_practice_change.*?LANGUAGE plpgsql;",
    _MIGRATION.read_text(encoding="utf-8"),
    re.DOTALL,
)[0]
UNREAD = "could not be checked tonight"

PAID = "payment_status = 'paid'"
UNPAID = "payment_status = 'unpaid'"
START = "status = 'on_process'"
DONE = "status = 'completed'"
PAYMENT, COMPLETION = "payment received", "practice completed"


@pytest_asyncio.fixture
async def pool():
    if not _is_local_test_dsn(DSN):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    schema = f"perhaps_not_sent_{uuid4().hex}"
    admin = await asyncpg.connect(DSN, server_settings={"search_path": schema})
    created = None
    try:
        await admin.execute(f"CREATE SCHEMA {schema}")
        for table in TABLES:
            await admin.execute(f"CREATE TABLE {table} (LIKE public.{table} INCLUDING ALL)")
        for table, column in await admin.fetch(
            "SELECT table_name, column_name FROM information_schema.columns"
            " WHERE table_schema = $1 AND column_default LIKE 'nextval(%'",
            schema,
        ):
            await admin.execute(
                f"CREATE SEQUENCE own_{table}_{column} START 1000;"
                f"ALTER TABLE {table} ALTER {column}"
                f" SET DEFAULT nextval('{schema}.own_{table}_{column}')"
            )
        await admin.execute(TRIGGER_FUNCTION)
        await admin.execute(
            "CREATE TRIGGER changed AFTER UPDATE ON practices"
            " FOR EACH ROW EXECUTE FUNCTION notify_practice_change()"
        )
        created = await asyncpg.create_pool(
            DSN,
            min_size=1,
            max_size=2,
            server_settings={"search_path": schema},
            init=init_asyncpg_connection,
        )
        yield created
    finally:
        if created is not None:
            created.terminate()  # at once, whatever a failed test left open
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest_asyncio.fixture
async def practice(pool) -> int:
    kind = await pool.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('CODE_X', 'Service') RETURNING id"
    )
    client = await pool.fetchval(
        "INSERT INTO clients (full_name, email) VALUES ('Placeholder', 'client@example.test')"
        " RETURNING id"
    )
    return await pool.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, payment_status)"
        " VALUES ($1, $2, 'sending_invoice', 'unpaid') RETURNING id",
        client,
        kind,
    )


async def _change(pool, practice, what, *, minutes_ago=60, silent=False, note=None) -> None:
    """Change the practice as kita does, some time ago."""
    async with pool.acquire() as conn, conn.transaction():
        if silent:
            await conn.execute("SET LOCAL nuzantara.issued_visa_silent = 'on'")
        await conn.execute(f"UPDATE practices SET {what} WHERE id = $1", practice)
        change = await conn.fetchrow(
            "UPDATE events_outbox SET created_at = created_at - $1 * interval '1 minute',"
            " payload = payload || jsonb_build_object("
            "  'ts', extract(epoch FROM created_at - $1 * interval '1 minute'))"
            " WHERE id = (SELECT max(id) FROM events_outbox) RETURNING created_at, payload",
            minutes_ago,
        )
        if note:
            await conn.execute(
                "INSERT INTO reconciliation_log"
                " (practice_id, note, confirmed_at, status_before, status_after, confirmed_by)"
                " VALUES ($1, $2, $3, $4, $5, 'someone')",
                practice,
                note,
                change["created_at"],
                change["payload"]["old_payment"],
                change["payload"]["new_payment"],
            )


async def _mail(pool, practice, kind, *, minutes_ago, status="sent") -> None:
    await pool.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, created_at)"
        " VALUES ($1, $2, 'client@example.test', $3, now() - $4 * interval '1 minute')",
        kind,
        practice,
        status,
        minutes_ago,
    )


async def _named(pool) -> str:
    """The line as somebody reads it, without its links."""
    line = await StalePracticeNotifier(pool)._client_mails_perhaps_not_sent()
    return re.sub(r"<[^>]*>", "", line)


async def _expect(pool, practice, *kinds: str) -> None:
    assert await _named(pool) == "; ".join(f"{kind} #{practice}" for kind in kinds)


@pytest.mark.parametrize(
    ("changes", "kinds"),
    [
        ([(PAID, {})], [PAYMENT]),
        ([(f"{PAID}, {START}", {})], [PAYMENT]),
        ([(DONE, {})], [COMPLETION]),  # completed and never paid
        ([(f"{PAID}, {DONE}", {})], [PAYMENT, COMPLETION]),
        ([(f"{PAID}, {START}", {}), (DONE, {})], [PAYMENT, COMPLETION]),
        ([(DONE, {}), (PAID, {})], [PAYMENT, COMPLETION]),
        ([(START, {})], []),
        # undone, and done again
        ([(PAID, {}), (UNPAID, {})], []),
        ([(PAID, {}), (UNPAID, {}), (PAID, {})], [PAYMENT]),
        ([(DONE, {}), (START, {})], []),
        ([(DONE, {}), (START, {}), (DONE, {})], [COMPLETION]),
        ([(PAID, {}), ("status = 'cancelled'", {})], []),
        # silent on purpose, the first time or the last
        ([(DONE, {"silent": True})], []),
        ([(DONE, {}), (START, {}), (DONE, {"silent": True})], []),
        ([(DONE, {"silent": True}), (PAID, {})], [PAYMENT]),
        ([(f"{PAID}, {START}", {}), (DONE, {"silent": True})], [PAYMENT]),
        ([(PAID, {"note": HISTORICAL_NOTE})], []),
        ([(PAID, {}), (UNPAID, {}), (PAID, {"note": HISTORICAL_NOTE})], []),
        ([(PAID, {}), (UNPAID, {}), (PAID, {"note": UNDO_NOTE})], []),
        ([(PAID, {"note": HISTORICAL_NOTE}), (DONE, {})], [COMPLETION]),
        # the last by the id of its row, whatever the clocks say
        ([(DONE, {}), (START, {}), (DONE, {"silent": True, "minutes_ago": 90})], []),
        # nobody to write to
        ([(f"client_visible = false, {PAID}, {DONE}", {})], []),
        ([(f"client_visible = NULL, {PAID}", {})], [PAYMENT]),
    ],
)
async def test_the_last_change_that_asks_for_a_mail_decides(pool, practice, changes, kinds):
    for what, how in changes:
        await _change(pool, practice, what, **how)
    await _expect(pool, practice, *kinds)


@pytest.mark.parametrize(
    ("minutes_ago", "kinds"),
    [(19, []), (21, [PAYMENT]), (26 * 60 - 1, [PAYMENT]), (26 * 60 + 1, [])],
)
async def test_the_last_26_hours_but_the_last_20_minutes(pool, practice, minutes_ago, kinds):
    await _change(pool, practice, PAID, minutes_ago=minutes_ago)
    await _expect(pool, practice, *kinds)


async def test_what_came_after_counts_even_when_it_is_a_minute_old(pool, practice):
    await _change(pool, practice, DONE)
    await _change(pool, practice, START, minutes_ago=2)
    await _change(pool, practice, DONE, minutes_ago=1, silent=True)
    await _expect(pool, practice)


@pytest.mark.parametrize("email", [None, "", "  "])
async def test_a_client_without_an_address_was_due_nothing(pool, practice, email):
    await _change(pool, practice, PAID)
    await pool.execute("UPDATE clients SET email = $1", email)
    await _expect(pool, practice)


@pytest.mark.parametrize(
    ("kind", "minutes_ago", "status", "left"),
    [
        ("payment_client", 59, "sent", [COMPLETION]),
        ("completion_client", 59, "sent", [PAYMENT]),
        ("payment_client", 59, "sending", [PAYMENT, COMPLETION]),
        ("payment_client", 59, "failed", [PAYMENT, COMPLETION]),
        ("payment_team", 59, "sent", [PAYMENT, COMPLETION]),
        # the same payment told in the day before is not told again; a completion always is
        ("payment_client", 60 + 23 * 60, "sent", [COMPLETION]),
        ("payment_client", 60 + 25 * 60, "sent", [PAYMENT, COMPLETION]),
        ("completion_client", 61, "sent", [PAYMENT, COMPLETION]),
    ],
)
async def test_each_mail_is_judged_by_its_own_row(pool, practice, kind, minutes_ago, status, left):
    await _change(pool, practice, f"{PAID}, {DONE}")
    await _mail(pool, practice, kind, minutes_ago=minutes_ago, status=status)
    await _mail(pool, practice + 1, "payment_client", minutes_ago=59)  # of another practice
    await _expect(pool, practice, *left)


async def test_two_practices_and_a_row_of_another_channel(pool, practice):
    other = await pool.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, status, payment_status)"
        " SELECT client_id, practice_type_id, 'on_process', 'unpaid' FROM practices RETURNING id"
    )
    await _change(pool, practice, PAID)
    await _change(pool, other, PAID)
    await pool.execute(
        "INSERT INTO events_outbox (channel, payload, created_at)"
        ' SELECT \'another\', payload || \'{"new_payment": "unpaid", "new_status": "completed",'
        ' "practice_id": "not a number"}\', created_at FROM events_outbox'
    )
    assert await _named(pool) == f"payment received #{practice}, #{other}"


# ── The summary ──────────────────────────────────────────────────────────────

_LINE = "Mail to the client perhaps not sent"
_STALLED = {
    "id": 7,
    "client_name": "Placeholder",
    "practice_type_name": "Service",
    "status": "inquiry",
    "assigned_to": None,
    "days_stale": 9,
    "updated_at": None,
}


@pytest.fixture
def mails(monkeypatch) -> list[dict]:
    sent: list[dict] = []
    real = httpx.AsyncClient

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"success": True})

    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw)
    )
    return sent


def _notifier(stale, rows) -> StalePracticeNotifier:
    pool = AsyncMock()
    pool.fetch.side_effect = [rows]
    notifier = StalePracticeNotifier(pool)
    notifier._get_stale_practices = AsyncMock(side_effect=[stale])
    return notifier


_FOUND = [{"id": 12, "mail": "completion_client", "ts": "1", "payment_before": "unpaid"}]
_DOWN = asyncpg.InterfaceError("closed")


@pytest.mark.parametrize(
    ("stale", "rows", "says"),
    [
        ([], _FOUND, "0 practices stalled for 7+ days"),
        ([_STALLED], _FOUND, "1 practices stalled for 7+ days"),
        (_DOWN, _FOUND, "Stalled practices could not be checked tonight"),
    ],
)
async def test_the_owner_alone_reads_the_line(mails, stale, rows, says):
    result = await _notifier(stale, rows).check_and_notify()
    assert [m["to"] for m in mails] == [settings.admin_notification_email]
    assert result["admin_notified"] and len(result["errors"]) == (stale is _DOWN)
    assert mails[0]["subject"].startswith(f"[STALE] ⏰ {says}, client mails to check — ")
    link = '<a href="https://kita.balizero.com/process/12" style="color:#60a5fa;">#12</a></p>'
    assert f"{_LINE}: practice completed {link}" in mails[0]["body"]


@pytest.mark.parametrize("stale", [[], [_STALLED], _DOWN])
async def test_a_lookup_that_fails_is_said(mails, stale, caplog):
    await _notifier(stale, _DOWN).check_and_notify()
    assert f"{_LINE}: {UNREAD}</p>" in mails[0]["body"]
    assert "Client mails perhaps not sent: lookup failed (InterfaceError)" in caplog.text
    assert ("Stalled practices could not be checked" in mails[0]["body"]) == (stale is _DOWN)


async def test_with_nothing_to_say_the_summary_is_as_before(mails):
    await _notifier([], []).check_and_notify()
    assert mails == []
    await _notifier([_STALLED], []).check_and_notify()
    assert mails[0]["subject"].startswith("[STALE] ⏰ 1 practices stalled for 7+ days — ")
    assert _LINE not in mails[0]["body"] and "1 total practices" in mails[0]["body"]
