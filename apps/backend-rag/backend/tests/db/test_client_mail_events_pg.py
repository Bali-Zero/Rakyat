"""Which event each client mail of a practice belongs to, on a real database.

Every mail an event asks for has its audit row with the event's number and the hash of the request
that left, or one log line that says why none is known. A schema of its own with the application's
tables and the production trigger; the mails are caught at the transport, never sent. All data is
invented.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from uuid import uuid4

import asyncpg
import httpx
import pytest
import pytest_asyncio

from backend.core.pg_json_codec import init_asyncpg_connection
from backend.services.accounting.reconcile_service import (
    HISTORICAL_NOTE,
    LINK_EMAILS_NOTE,
    UNDO_NOTE,
)
from backend.services.crm import client_mail_events as events
from backend.services.crm import practice_status_listener as mod
from backend.tests.db.test_auto_practice_creator_pg import _is_local_test_dsn
from backend.tests.db.test_client_mails_perhaps_not_sent_pg import TRIGGER_FUNCTION

DSN = os.environ.get("TEST_DATABASE_URL", "")
TABLES = "clients practice_types practices email_send_log events_outbox reconciliation_log".split()
PAID = "payment_status = 'paid'"
DONE = "status = 'completed'"
START = "status = 'on_process'"
CLIENT, TEAM = "client@example.test", "team.member@example.test"


def _hash(request: dict) -> str:
    """The hash of a mail caught at the transport."""
    mail = {part: value for part, value in request.items() if part != "idempotency_key"}
    return hashlib.sha256(json.dumps(mail, sort_keys=True).encode()).hexdigest()


def _event(change: str) -> int:
    return json.loads(change)["_outbox_id"]


class _Case:
    """One schema, its listener and the mails that reached the transport."""

    def __init__(self, admin, pool, lines) -> None:
        self.admin, self.pool, self._lines = admin, pool, lines
        self.listener = mod.PracticeStatusListener(DSN, pool)
        self.sent: list[dict] = []

    async def post(self, _client, url, *, headers=None, json=None) -> httpx.Response:
        self.sent.append(json)
        answer = {"success": True, "message": "Email sent via brevo"}
        return httpx.Response(200, json=answer, request=httpx.Request("POST", url))

    async def practice(self, status="sending_invoice", payment="unpaid", **more) -> int:
        email = more.get("email", CLIENT)
        client = await self.admin.fetchval(
            "SELECT id FROM clients WHERE email = $1", email
        ) or await self.admin.fetchval(
            "INSERT INTO clients (full_name, email) VALUES ('Placeholder', $1) RETURNING id", email
        )
        return await self.admin.fetchval(
            "INSERT INTO practices (client_id, practice_type_id, status, payment_status,"
            " assigned_to, client_visible) VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
            client,
            await self.admin.fetchval("SELECT max(id) FROM practice_types"),
            status,
            payment,
            TEAM,
            more.get("visible", True),
        )

    async def change(self, practice: int, what: str, *, note=None, visa=False) -> str:
        """Change the practice as kita does; the NOTIFY the trigger sent for it."""
        async with self.admin.transaction():
            if visa:
                await self.admin.execute("SET LOCAL nuzantara.issued_visa_silent = 'on'")
            before = await self.admin.fetchval(
                "SELECT payment_status FROM practices WHERE id = $1", practice
            )
            await self.admin.execute(f"UPDATE practices SET {what} WHERE id = $1", practice)
            if note:
                await self.admin.execute(
                    "INSERT INTO reconciliation_log (practice_id, note, confirmed_at,"
                    " status_before, status_after, confirmed_by)"
                    " SELECT id, $2, now(), $3, payment_status, 'x' FROM practices WHERE id = $1",
                    practice,
                    note,
                    before,
                )
        return await self.admin.fetchval(
            "SELECT (payload || jsonb_build_object('_outbox_id', id))::text FROM events_outbox"
            " ORDER BY id DESC LIMIT 1"
        )

    async def handle(self, change: str) -> None:
        await self.listener._handle_notification(change)

    async def audits(self) -> list[tuple]:
        """(kind, event, hash) of every audit row, read as a later program will read them."""
        tag = "(payload_cache #>> '{}')::jsonb"
        return [
            tuple(row)
            for row in await self.admin.fetch(
                f"SELECT email_type, ({tag}->>'event_id')::bigint, {tag}->>'request_sha256'"
                " FROM email_send_log ORDER BY id"
            )
        ]

    def said(self) -> list[tuple[int, str, str]]:
        """(event, mail, reason) of every line about a mail with no audit row."""
        return [
            (int(record.args[0]), record.args[2], record.args[3])
            for record in self._lines.records
            if "audit row known" in record.msg
        ]


@pytest_asyncio.fixture(params=[init_asyncpg_connection], ids=["production codec"])
async def case(request, monkeypatch, caplog):
    if not _is_local_test_dsn(DSN):
        pytest.skip("Requires a local test database (CI shard or pgrun.sh)")
    schema = f"client_mail_events_{uuid4().hex}"
    admin = await asyncpg.connect(DSN, server_settings={"search_path": schema})
    pool = None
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
        await admin.execute("INSERT INTO practice_types (code, name) VALUES ('CODE_X', 'Service')")
        pool = await asyncpg.create_pool(
            DSN,
            min_size=1,
            max_size=2,
            server_settings={"search_path": schema},
            init=request.param,
        )
        made = _Case(admin, pool, caplog)
        caplog.set_level(logging.INFO, logger=events.logger.name)
        monkeypatch.setattr(
            httpx.AsyncClient, "post", lambda client, *a, **k: made.post(client, *a, **k)
        )
        monkeypatch.setattr(mod, "notify_email_failure_critical", lambda **_: None)
        yield made
    finally:
        if pool is not None:
            pool.terminate()
        await admin.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await admin.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", [init_asyncpg_connection, None], ids=["production codec", "no codec"], indirect=True
)
async def test_each_audit_row_names_its_event_and_the_request_that_left(case):
    practice = await case.practice()
    paid = await case.change(practice, PAID)
    await case.handle(paid)
    done = await case.change(practice, DONE)
    await case.handle(done)

    to_client, to_team, completed = case.sent
    assert [mail["to"] for mail in case.sent] == [CLIENT, TEAM, CLIENT]
    assert "idempotency_key" in to_client and to_client["cc"] == TEAM
    assert await case.audits() == [
        ("payment_client", _event(paid), _hash(to_client)),
        ("payment_team", _event(paid), _hash(to_team)),
        ("completion_client", _event(done), _hash(completed)),
    ]
    assert case.said() == []


@pytest.mark.asyncio
async def test_two_practices_at_once_and_one_payment_told_twice_keep_their_own_events(case):
    first, second = await case.practice(), await case.practice(email="other@example.test")
    changes = [await case.change(practice, PAID) for practice in (first, second)]
    await asyncio.gather(*(case.handle(change) for change in changes))
    kinds = ("payment_client", "payment_team")
    assert sorted((kind, event) for kind, event, _ in await case.audits()) == sorted(
        (kind, _event(change)) for kind in kinds for change in changes
    )

    await case.handle(await case.change(first, "payment_status = 'unpaid'"))
    again = await case.change(first, PAID)
    await case.handle(again)
    assert case.said() == [(_event(again), events.PAYMENT, "told_today")]
    assert (await case.audits())[4][:2] == ("payment_team", _event(again))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("practice", "what", "options", "mail", "reason"),
    [
        ({"visible": False}, PAID, {}, events.PAYMENT, "hidden"),
        ({"email": None}, PAID, {}, events.PAYMENT, "no_address"),
        ({}, PAID, {"note": HISTORICAL_NOTE}, events.PAYMENT, "historical_or_undone"),
        (
            {"payment": "partial"},
            PAID,
            {"note": UNDO_NOTE},
            events.PAYMENT,
            "historical_or_undone",
        ),
        ({"payment": "paid"}, START, {}, events.PAYMENT, "start_already_paid"),
        ({"payment": "paid", "visible": False}, DONE, {}, events.COMPLETION, "hidden"),
        ({"payment": "paid", "email": None}, DONE, {}, events.COMPLETION, "no_address"),
        ({"payment": "paid"}, DONE, {"visa": True}, events.COMPLETION, "issued_visa"),
    ],
)
async def test_each_silence_is_one_line_with_its_event_and_its_reason(
    case, practice, what, options, mail, reason, caplog
):
    change = await case.change(await case.practice(**practice), what, **options)
    await case.handle(change)
    assert case.said() == [(_event(change), mail, reason)]
    assert CLIENT not in [sent["to"] for sent in case.sent]
    [line] = [m for m in caplog.messages if "audit row known" in m]
    assert "@" not in line and "Placeholder" not in line and "Service" not in line


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("practice", "what", "gone", "mail", "reason"),
    [
        ({}, PAID, "DELETE FROM clients", events.PAYMENT, "practice_or_client_gone"),
        ({}, PAID, "DELETE FROM practices", events.PAYMENT, "practice_or_client_gone"),
        (
            {"payment": "paid"},
            DONE,
            "DELETE FROM clients",
            events.COMPLETION,
            "practice_or_client_gone",
        ),
        ({}, PAID, "DROP TABLE reconciliation_log", events.PAYMENT, "reads_failed"),
        (
            {"payment": "paid"},
            START,
            "DROP TABLE reconciliation_log",
            events.PAYMENT,
            "reads_failed",
        ),
        ({}, PAID, "DROP TABLE practice_types", events.PAYMENT, "reads_failed"),
        ({"payment": "paid"}, DONE, "DROP TABLE practice_types", events.COMPLETION, "reads_failed"),
    ],
)
async def test_what_is_gone_or_cannot_be_read_is_said_too(case, practice, what, gone, mail, reason):
    change = await case.change(await case.practice(**practice), what)
    await case.admin.execute(gone)
    await case.handle(change)
    assert case.said() == [(_event(change), mail, reason)]
    assert case.sent == []


@pytest.mark.asyncio
async def test_a_start_a_link_asked_mails_for_carries_its_own_event(case):
    change = await case.change(await case.practice(payment="paid"), START, note=LINK_EMAILS_NOTE)
    await case.handle(change)
    assert [audit[:2] for audit in await case.audits()] == [
        ("payment_client", _event(change)),
        ("payment_team", _event(change)),
    ]
    assert case.said() == []


@pytest.mark.asyncio
async def test_the_request_that_was_hashed_is_the_one_that_leaves(case, monkeypatch):
    """Prepared once: a second one could differ from the hash, and nobody would know."""
    real, made = events.mail_request, []

    def counted(*args, **options):
        made.append(real(*args, **options))
        made[-1]["body"] += f"<!-- {len(made)} -->"
        return made[-1]

    for module in (events, mod):
        monkeypatch.setattr(module, "mail_request", counted)
    await case.handle(await case.change(await case.practice(), PAID))
    assert len(made) == len(case.sent) == 2
    assert [audit[2] for audit in await case.audits()] == [_hash(mail) for mail in case.sent]
    assert "idempotency_key" in case.sent[0] and "idempotency_key" not in made[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("for_good", [False, True])
async def test_a_request_that_cannot_be_prepared_changes_neither_the_audit_nor_the_send(
    case, for_good, monkeypatch, caplog
):
    """It fails before the audit row, where only the hash is lost, and again at the send if it is
    broken for good: there the audit row is 'failed', as it was when only the send prepared it."""

    named_after_the_client = type("client@example.test", (ValueError,), {})

    def broken(*_args, **_options):
        raise named_after_the_client("a text that must not be logged")

    monkeypatch.setattr(events, "mail_request", broken)
    if for_good:
        monkeypatch.setattr(mod, "mail_request", broken)
    change = await case.change(await case.practice(), f"{PAID}, {DONE}")
    await case.handle(change)
    kinds = ["payment_client", "payment_team", "completion_client"]
    assert await case.audits() == [(kind, _event(change), None) for kind in kinds]
    assert await case.admin.fetch("SELECT DISTINCT status FROM email_send_log") == [
        ("failed" if for_good else "sent",)
    ]
    assert len(case.sent) == (0 if for_good else 3) and case.said() == []
    said = [r for r in caplog.records if "was not prepared" in r.msg]
    assert len(said) == 3 and all(r.args[2] == "ValueError" and not r.exc_info for r in said)
    ours = [r.getMessage() for r in caplog.records if r.name == events.logger.name]
    assert "@" not in str(ours) and "a text that must not be logged" not in caplog.text


@pytest.mark.asyncio
async def test_an_event_without_its_number_sends_the_same_mails_and_guesses_none(case):
    change = json.loads(await case.change(await case.practice(), PAID))
    del change["_outbox_id"]
    await case.handle(json.dumps(change))
    assert [mail["to"] for mail in case.sent] == [CLIENT, TEAM]
    assert [audit[1:] for audit in await case.audits()] == [(None, None)] * 2


@pytest.mark.asyncio
async def test_an_audit_row_that_fails_is_said_whether_the_mail_goes_or_not(case, monkeypatch):
    async def no_row(*_args, **_more):
        return None

    monkeypatch.setattr(mod, "log_email_attempt", no_row)
    paid = await case.change(await case.practice(), PAID)
    done = await case.change(await case.practice(payment="paid"), DONE)
    await case.handle(paid)
    assert case.sent == []  # a payment mail never goes without its audit row
    await case.handle(done)
    assert [mail["to"] for mail in case.sent] == [CLIENT]
    assert case.said() == [
        (_event(paid), events.PAYMENT, "audit_failed"),
        (_event(done), events.COMPLETION, "audit_failed"),
    ]


@pytest.mark.asyncio
async def test_a_stop_says_the_changes_it_cuts_also_those_still_in_the_queue(case, monkeypatch):
    """The first change is at its send (its audit row is there), the second waits for its turn."""
    reached = asyncio.Event()

    async def slow(_client, _url, **_more):
        reached.set()
        await asyncio.Event().wait()

    case.post = slow
    monkeypatch.setattr(mod, "_DRAIN_TIMEOUT_S", 0)
    practice = await case.practice()
    paid, done = await case.change(practice, PAID), await case.change(practice, DONE)
    for change in (paid, done):
        case.listener._on_notification(None, 0, "practice_changed", change)
    await reached.wait()
    await case.listener.stop()
    assert [audit[:2] for audit in await case.audits()] == [("payment_client", _event(paid))]
    assert case.said() == [(_event(done), events.COMPLETION, "interrupted")]


@pytest.mark.asyncio
async def test_a_handler_that_fails_before_its_mail_is_not_a_silence_without_a_word(
    case, monkeypatch
):
    monkeypatch.setattr(mod, "_payment_client_subject", lambda _practice: 1 / 0)
    monkeypatch.setattr(case.listener, "_client_told", lambda *_: _false())
    change = await case.change(await case.practice(), PAID)
    await case.handle(change)
    assert case.said() == [(_event(change), events.PAYMENT, "handler_failed")]


async def _false() -> bool:
    return False
