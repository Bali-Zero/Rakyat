"""A payment recorded, undone and recorded again is told to the client once.

Every change of payment_status to 'paid' used to send the client's 'payment received' email. Staff
correct a payment within minutes (paid, undone, paid), and the client read the same text twice.
Real Postgres: the changes go through the production trigger and the listener reads the mail log
its own sends wrote. Invented data only.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from backend.services.accounting.reconcile_service import client_told_today
from backend.services.crm import practice_status_listener as mod
from backend.tests.services.test_accounting_historical_confirm_integration import _Db
from backend.tests.services.test_accounting_link_asks_emails_integration import (
    _TOLD_CASES,
)

CLIENT = "client@example.test"
TEAM = "team.member@example.test"
SUBJECT = "[CLIENT] ✅ Payment Received — Your Service A is Now in Motion!"


class _Case:
    """One practice, its listener and the emails handed to the internal send API."""

    def __init__(self, db: _Db, pid: int) -> None:
        self.db, self.pid = db, pid
        self.practice = {
            "id": pid,
            "client_id": 1,
            "practice_type_name": "Service A",
            "assigned_to": TEAM,
            "quoted_price": 1000,
            "client_visible": True,
        }
        self.client = {"full_name": "Placeholder Client", "email": CLIENT}
        self.sent: list[tuple[str, str]] = []
        self.fail: Exception | None = None
        with patch.object(mod, "ProcessAutomationService"):
            self.listener = mod.PracticeStatusListener("unused", db.pool)
        self.listener._process_svc._fetch_practice_data = AsyncMock(
            side_effect=lambda _pid: dict(self.practice)
        )
        self.listener._process_svc._fetch_client_data = AsyncMock(
            side_effect=lambda _cid: dict(self.client)
        )
        self.listener._fetch_start = AsyncMock(return_value=(None, None))
        self.listener._on_status_changed = AsyncMock()
        self.listener._send_via_internal_api = self._send

    async def _send(self, to: str, subject: str, body: str, **_: object) -> str:
        if self.fail is not None and subject.startswith("[CLIENT]"):
            raise self.fail
        self.sent.append((to, subject))
        return "brevo"

    async def pay(self, paid: bool = True) -> None:
        """Staff record the payment (which starts the case) or undo it, on the practice page."""
        await self.db.conn.execute(
            "UPDATE practices SET payment_status = $2, status = $3 WHERE id = $1",
            self.pid,
            "paid" if paid else "unpaid",
            "on_process" if paid else "sending_invoice",
        )
        payload = await asyncio.wait_for(self.db.notes.get(), timeout=10)
        await self.listener._handle_notification(payload)

    async def again(self) -> None:
        await self.pay(False)
        await self.pay()

    def to_client(self) -> list[tuple[str, str]]:
        return [m for m in self.sent if m[1].startswith("[CLIENT]")]

    def to_team(self) -> list[tuple[str, str]]:
        return [m for m in self.sent if m[1].startswith("[PAYMENT IN]")]


async def _case(db: _Db, n: int = 1) -> _Case:
    pid, _iid, _txid = await db.seed(n)
    return _Case(db, pid)


@pytest.mark.asyncio
async def test_a_payment_recorded_twice_is_told_to_the_client_once_and_to_the_colleague_each_time(
    caplog,
) -> None:
    async with _Db() as db:
        case = await _case(db)
        await case.pay()
        assert case.to_client() == [(CLIENT, SUBJECT)]
        with caplog.at_level("INFO"):
            await case.again()
            await case.again()
        assert case.to_client() == [(CLIENT, SUBJECT)]
        assert len(case.to_team()) == 3
        assert caplog.text.count("the same email went out, or may have, in the last 24 hours") == 2
        assert CLIENT not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("change", "expected"),
    [
        # a corrected address or service name makes another email: it goes
        ({"client": {"email": "right@example.test"}}, 2),
        ({"practice": {"practice_type_name": "Service B"}}, 2),
        # the same address written in capitals is the same address
        ({"client": {"email": CLIENT.upper()}}, 1),
        ({"practice": {"quoted_price": 2000}}, 1),
    ],
)
async def test_only_the_same_email_is_held_back(change, expected) -> None:
    async with _Db() as db:
        case = await _case(db)
        await case.pay()
        case.client.update(change.get("client", {}))
        case.practice.update(change.get("practice", {}))
        await case.again()
        assert len(case.to_client()) == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("age", "expected"), [("23 hours 59 minutes", 1), ("24 hours 1 minute", 2)]
)
async def test_after_a_day_a_payment_is_told_again(age, expected) -> None:
    async with _Db() as db:
        case = await _case(db)
        await case.pay()
        await db.conn.execute(f"UPDATE email_send_log SET created_at = now() - interval '{age}'")
        await case.again()
        assert len(case.to_client()) == expected


@pytest.mark.asyncio
async def test_a_first_email_that_was_refused_does_not_count() -> None:
    async with _Db() as db:
        case = await _case(db)
        case.fail = mod.EmailNotDelivered("refused")
        with patch.object(mod, "notify_email_failure_critical"):
            await case.pay()
        case.fail = None
        await case.again()
        assert case.to_client() == [(CLIENT, SUBJECT)]


@pytest.mark.asyncio
async def test_the_check_is_made_before_the_first_email_and_only_once() -> None:
    """Inside the reads of the change: the sends cannot spend its budget."""
    async with _Db() as db:
        case = await _case(db)
        sent_before: list[int] = []

        async def told(*_: object) -> bool:
            sent_before.append(len(case.sent))
            return False

        with (
            patch.object(mod, "client_told_today", told),
            patch.object(case.listener, "_send_payment_emails", AsyncMock()) as sends,
        ):
            await case.pay()
            assert sent_before == [0]  # read before the sends begin
            sends.assert_awaited_once()
        with patch.object(mod, "client_told_today", told):
            await case.again()
        assert sent_before == [0, 0]


@pytest.mark.asyncio
async def test_another_practice_and_the_colleagues_email_do_not_count() -> None:
    async with _Db() as db:
        first, second = await _case(db, 1), await _case(db, 2)
        await first.pay()
        await second.pay()
        assert (len(first.to_client()), len(second.to_client())) == (1, 1)
        await db.conn.execute(
            "UPDATE email_send_log SET email_type = 'payment_team' WHERE practice_id = $1",
            second.pid,
        )
        await second.again()
        assert len(second.to_client()) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "error", "retry_sql", "told"),
    sorted({(s, e, r, t) for s, _kind, e, r, t in _TOLD_CASES} | {("sending", "", "NULL", True)}),
)
async def test_told_has_the_meaning_of_the_bank_links(status, error, retry_sql, told) -> None:
    async with _Db() as db:
        pid, _iid, _txid = await db.seed(1)
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, subject, status,"
            f" error_message, retry_after) VALUES ('payment_client', $1, $2, $3, $4, $5, {retry_sql})",
            pid,
            CLIENT,
            SUBJECT,
            status,
            error,
        )
        assert await client_told_today(db.pool, pid, CLIENT, SUBJECT) is told


@pytest.mark.asyncio
async def test_a_subject_longer_than_the_log_keeps_is_still_found() -> None:
    async with _Db() as db:
        case = await _case(db)
        case.practice["practice_type_name"] = "S" * 600
        await case.pay()
        await case.again()
        assert len(case.to_client()) == 1


@pytest.mark.asyncio
async def test_when_the_mail_log_cannot_be_read_nothing_is_sent_and_the_log_says_so(caplog) -> None:
    async with _Db() as db:
        case = await _case(db)
        with patch.object(mod, "client_told_today", AsyncMock(side_effect=OSError("synthetic"))):
            await case.pay()
        assert case.sent == []
        assert "must be checked by hand" in caplog.text
        assert "synthetic" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("hide", [{"client_visible": False}, None])
async def test_no_read_for_a_client_who_gets_no_email(hide) -> None:
    """Hidden practice, or a client without an address: the check has nothing to ask."""
    async with _Db() as db:
        case = await _case(db)
        case.practice.update(hide or {})
        if hide is None:
            case.client["email"] = None
        with patch.object(mod, "client_told_today", AsyncMock(side_effect=AssertionError)) as read:
            await case.pay()
        read.assert_not_awaited()
        assert case.to_client() == []
        assert len(case.to_team()) == 1
