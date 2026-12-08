"""A link that would start a waiting case asks the 'payment received' question (owner 2026-12-06).

A confirmation answered No records the payment without emails and leaves the case waiting; a later
transfer linked to the same invoice used to start the case with no email to anybody. Now, when no
payment email ever went out for the case, the link needs the accountant's answer: Yes starts the
case and the practice listener sends the payment emails, No leaves it waiting. A case already told
of its payment starts as before, with no question and no email. The listener's decision is read
from the notification the production trigger sends (the harness of the historical-mode tests).
Invented data only.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from decimal import Decimal

import pytest

from backend.services.accounting.reconcile_service import (
    LINK_EMAILS_NOTE,
    LINK_NOTE,
    ReconcileError,
    link_asks_emails,
    link_outcome,
    link_recorded,
    linked_with_emails,
)
from backend.tests.services.test_accounting_historical_confirm_integration import _Db, _listener

WHO = "accountant@example.test"


async def _waiting(db: _Db, n: int = 1, *, amount: int = 1_500_000) -> tuple[int, int, int]:
    """A case in sending_invoice whose 1,500,000 invoice was recorded paid with no email, and one
    transfer of `amount` for it."""
    pid, iid, txid = await db.seed(n)
    await db.conn.execute(
        "UPDATE practices SET payment_status = 'paid', paid_amount = 1500000 WHERE id = $1", pid
    )
    await asyncio.wait_for(db.notes.get(), timeout=10)  # the payment recorded by hand
    await db.conn.execute(
        "UPDATE bank_transactions SET amount_idr = $1 WHERE id = $2", amount, txid
    )
    return pid, iid, txid


async def _transfer(db: _Db, amount: int) -> int:
    return await db.conn.fetchval(
        "INSERT INTO bank_transactions (statement_id, txn_date, amount_idr, direction)"
        " SELECT statement_id, txn_date, $1, 'credit' FROM bank_transactions ORDER BY id LIMIT 1"
        " RETURNING id",
        amount,
    )


def _link(db: _Db, pid: int, iid: int, txid: int, send_emails: bool | None = None):
    return link_recorded(
        db.conn,
        bank_txn_id=txid,
        practice_id=pid,
        invoice_id=iid,
        linked_by=WHO,
        send_emails=send_emails,
    )


async def _asks(db: _Db, pid: int, iid: int, txid: int) -> bool:
    """What the candidate list tells the page about this link."""
    amount = int(
        await db.conn.fetchval("SELECT amount_idr FROM bank_transactions WHERE id = $1", txid)
    )
    pos = await link_outcome(db.conn, invoice_id=iid, practice_id=pid, transfer_idr=amount)
    assert pos is not None
    return await link_asks_emails(
        db.conn, practice_id=pid, invoice_id=iid, transfer_idr=amount, pos=pos
    )


async def _emailed(db: _Db, pid: int, status: str, email_type: str) -> None:
    await db.conn.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status)"
        " VALUES ($1, $2, 'someone@example.test', $3)",
        email_type,
        pid,
        status,
    )


async def _state(db: _Db, pid: int, txid: int) -> tuple:
    return (
        await db.conn.fetchval("SELECT status FROM practices WHERE id = $1", pid),
        await db.conn.fetchval(
            "SELECT reconciled_status FROM bank_transactions WHERE id = $1", txid
        ),
        await db.conn.fetchval("SELECT note FROM reconciliation_log WHERE bank_txn_id = $1", txid),
    )


@pytest.mark.asyncio
async def test_unanswered_the_link_is_refused_and_writes_nothing() -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        assert await _asks(db, pid, iid, txid) is True
        with pytest.raises(ReconcileError, match="say whether to send") as refused:
            await _link(db, pid, iid, txid)
        assert refused.value.code == "link_asks_emails"
        assert await _state(db, pid, txid) == ("sending_invoice", "unmatched", None)
        assert await db.conn.fetchval("SELECT count(*) FROM weekly_cashout") == 0
        assert await db.conn.fetchval("SELECT paid_date FROM invoices WHERE id = $1", iid) is None


@pytest.mark.asyncio
async def test_yes_starts_the_case_and_the_listener_sends_the_payment_emails() -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=True)
        assert await _state(db, pid, txid) == ("on_process", "manual", LINK_EMAILS_NOTE)

        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        data = json.loads(payload)
        assert (
            data["old_status"],
            data["new_status"],
            data["old_payment"],
            data["new_payment"],
        ) == (
            "sending_invoice",
            "on_process",
            "paid",
            "paid",
        )
        listener = _listener(db.pool)
        await listener._handle_notification(payload)
        listener._on_payment_received.assert_awaited_once()
        assert listener._on_payment_received.await_args.args[0] == pid
        # The start still reaches its own handler, which sends no start email on a paid case.
        listener._on_status_changed.assert_awaited_once()
        assert listener._on_status_changed.await_args.args[:2] == (pid, "on_process")


@pytest.mark.asyncio
async def test_no_records_the_link_and_the_case_keeps_waiting() -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=False)
        assert await _state(db, pid, txid) == ("sending_invoice", "manual", LINK_NOTE)
        assert (
            await db.conn.fetchval(
                "SELECT count(*) FROM weekly_cashout WHERE linked_bank_txn_id = $1", txid
            )
            == 1
        )
        assert await db.conn.fetchval("SELECT paid_date FROM invoices WHERE id = $1", iid)
        assert await db.conn.fetchval("SELECT count(*) FROM activity_log") == 0

        # A move made later by hand is an ordinary change: no payment email rides on it.
        await db.conn.execute("UPDATE practices SET status = 'on_process' WHERE id = $1", pid)
        listener = _listener(db.pool)
        await listener._handle_notification(await asyncio.wait_for(db.notes.get(), timeout=10))
        listener._on_payment_received.assert_not_awaited()
        listener._on_status_changed.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "email_type"),
    [("sent", "payment_client"), ("sending", "payment_client"), ("sent", "payment_team")],
)
async def test_a_case_already_told_of_its_payment_starts_with_no_question_and_no_email(
    status: str, email_type: str
) -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _emailed(db, pid, status, email_type)
        assert await _asks(db, pid, iid, txid) is False
        await _link(db, pid, iid, txid)
        assert await _state(db, pid, txid) == ("on_process", "manual", LINK_NOTE)

        listener = _listener(db.pool)
        await listener._handle_notification(await asyncio.wait_for(db.notes.get(), timeout=10))
        listener._on_payment_received.assert_not_awaited()
        listener._on_status_changed.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "email_type", "other_case"),
    [
        ("failed", "payment_client", False),  # it did not go out
        ("sent", "process_start_client", False),  # another email
        ("sent", "payment_client", True),  # another case's
    ],
)
async def test_an_email_that_did_not_tell_this_case_of_its_payment_still_asks(
    status: str, email_type: str, other_case: bool
) -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _emailed(db, pid + 1000 if other_case else pid, status, email_type)
        assert await _asks(db, pid, iid, txid) is True
        with pytest.raises(ReconcileError, match="say whether to send"):
            await _link(db, pid, iid, txid)


@pytest.mark.asyncio
async def test_a_link_that_starts_nothing_asks_nothing_and_ignores_an_answer() -> None:
    async with _Db() as db:
        pid, iid, first = await _waiting(db, amount=500_000)
        assert await _asks(db, pid, iid, first) is False
        await _link(db, pid, iid, first, send_emails=True)
        assert await _state(db, pid, first) == ("sending_invoice", "manual", LINK_NOTE)

        # The last part starts the case: that link asks, and only that one carries the answer.
        second = await _transfer(db, 1_000_000)
        assert await _asks(db, pid, iid, second) is True
        await _link(db, pid, iid, second, send_emails=True)
        assert await _state(db, pid, second) == ("on_process", "manual", LINK_EMAILS_NOTE)
        assert (await _state(db, pid, first))[2] == LINK_NOTE

        # A case not waiting for its payment is never asked about.
        other, other_iid, other_txid = await _waiting(db, 2)
        await db.conn.execute("UPDATE practices SET status = 'on_process' WHERE id = $1", other)
        assert await _asks(db, other, other_iid, other_txid) is False
        await _link(db, other, other_iid, other_txid)
        assert await _state(db, other, other_txid) == ("on_process", "manual", LINK_NOTE)


@pytest.mark.asyncio
async def test_the_stamp_names_the_link_that_asked_for_the_emails() -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=True)
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        stamp = json.loads(payload, parse_float=str)["ts"]

        assert await linked_with_emails(db.pool, pid, stamp) is True
        off = str(Decimal(stamp) + Decimal("0.000001"))
        assert await linked_with_emails(db.pool, pid, off) is False
        assert await linked_with_emails(db.pool, pid, None) is False
        assert await linked_with_emails(db.pool, pid + 1, stamp) is False


@pytest.mark.asyncio
async def test_a_case_told_of_its_payment_after_the_link_gets_no_second_email() -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=True)
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        await _emailed(db, pid, "sending", "payment_team")

        stamp = json.loads(payload, parse_float=str)["ts"]
        assert await linked_with_emails(db.pool, pid, stamp) is False
        listener = _listener(db.pool)
        await listener._handle_notification(payload)
        listener._on_payment_received.assert_not_awaited()
        listener._on_status_changed.assert_awaited_once()


@pytest.mark.asyncio
async def test_a_payment_by_hand_and_a_yes_link_in_flight_together_send_the_emails_once() -> None:
    """The first instance's replay (PR #1652, round 1): the emails of a payment recorded by hand
    are still being sent, their audit row not written, when the link reads 'not told' and the
    accountant answers Yes. The listener handles the practice's two changes in order, so the
    link's start reads the first change's emails and sends none."""
    async with _Db() as db:
        pid, iid, txid = await db.seed(1)
        await db.conn.execute(
            "UPDATE practices SET payment_status = 'paid', paid_amount = 1500000 WHERE id = $1", pid
        )
        by_hand = await asyncio.wait_for(db.notes.get(), timeout=10)
        await _link(db, pid, iid, txid, send_emails=True)
        linked = await asyncio.wait_for(db.notes.get(), timeout=10)

        gate = asyncio.Event()
        sends: list[int] = []

        async def send(practice_id: int, _data: dict) -> None:
            sends.append(practice_id)
            await gate.wait()  # the send is under way, its audit row not written yet
            await db.pool.execute(
                "INSERT INTO email_send_log (email_type, practice_id, to_email, status)"
                " VALUES ('payment_client', $1, 'someone@example.test', 'sending')",
                practice_id,
            )

        listener = _listener(db.pool)
        listener._on_payment_received = send
        listener._on_notification(None, 0, "practice_changed", by_hand)
        listener._on_notification(None, 0, "practice_changed", linked)
        await asyncio.sleep(0.3)
        assert sends == [pid]
        gate.set()
        await asyncio.gather(*list(listener._handler_tasks))
        assert sends == [pid]
        listener._on_status_changed.assert_awaited_once()


_STALE = "stale_sending: worker_crash_or_timeout"
_LATER = "now() + interval '1 hour'"
_TOLD_CASES = [
    # (status, email_type, error_message, retry_after SQL, told)
    ("failed", "payment_team", _STALE, "NULL", True),
    ("failed", "payment_client", _STALE, "NULL", True),
    ("failed", "payment_team", "provider down", _LATER, True),
    # overdue and not yet claimed by the retry worker: still told (kills retry_after > now())
    ("failed", "payment_team", "provider down", "now() - interval '1 minute'", True),
    ("failed", "payment_team", "provider down", "NULL", False),
    ("failed", "payment_client", "provider down", "NULL", False),
    # The lifecycle: a stale row the escalator closed stays told; a retry the worker claimed is told
    # while it is in flight; a successful retry leaves both rows 'sent'; a final failure is not told.
    ("escalated", "payment_client", _STALE, "NULL", True),
    ("escalated", "payment_team", _STALE, _LATER, True),
    ("escalated", "payment_client", "provider down", "NULL", False),
    ("escalated", "payment_team", "provider down", _LATER, False),
    ("retry_scheduled", "payment_team", "provider down", _LATER, True),
    ("retry_scheduled", "payment_team", "provider down", "NULL", True),
    ("sent", "payment_team", "", "NULL", True),
    ("superseded", "payment_team", "superseded_by_retry", "NULL", False),
    ("superseded", "payment_client", "stale_sending: superseded_by_retry", "NULL", True),
    ("superseded", "payment_team", "stale_sending: superseded_by_retry", "NULL", True),
    ("skipped_idempotent", "payment_team", "", "NULL", False),
]


async def _failed_payment(
    db: _Db, pid: int, status: str, kind: str, error: str, retry_sql: str
) -> None:
    await db.conn.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
        f" retry_after) VALUES ($1, $2, 'someone@example.test', $3, $4, {retry_sql})",
        kind,
        pid,
        status,
        error,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "kind", "error", "retry_sql", "told"), _TOLD_CASES)
async def test_told_means_went_out_or_may_have_for_the_inbox(
    status, kind, error, retry_sql, told
) -> None:
    """A stale payment row (it most likely went out) and a retry-pending one (its retry will tell)
    count as told; a final failure does not: nobody was told, a Yes link may tell."""
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _failed_payment(db, pid, status, kind, error, retry_sql)
        assert await _asks(db, pid, iid, txid) is (not told)


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "kind", "error", "retry_sql", "told"), _TOLD_CASES)
async def test_told_means_went_out_or_may_have_for_the_listener(
    status, kind, error, retry_sql, told
) -> None:
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=True)
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        stamp = json.loads(payload, parse_float=str)["ts"]
        assert await linked_with_emails(db.pool, pid, stamp) is True
        await _failed_payment(db, pid, status, kind, error, retry_sql)
        assert await linked_with_emails(db.pool, pid, stamp) is (not told)


async def _run_chain(db: _Db, pid: int, *, stale: bool) -> None:
    """The real monitor: an original payment_team row, two failed retries, then the escalation."""
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    await db.conn.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, created_at)"
        " VALUES ('payment_team', $1, 'someone@example.test', 'sending', now() - interval '2 hours')",
        pid,
    )
    monitor = health.EmailHealthMonitor(db.pool)
    if stale:
        assert await monitor.check_stale_sendings() == {"unstuck": 1}
    else:  # a definite provider failure, as record_email_result writes it
        await db.conn.execute(
            "UPDATE email_send_log SET status = 'failed', error_message = 'provider down',"
            " retry_after = now() + interval '1 hour'"
        )
    client = MagicMock()
    client.post = AsyncMock(side_effect=RuntimeError("provider rejection"))
    with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
        for _ in range(2):
            await db.conn.execute(
                "UPDATE email_send_log SET retry_after = now() - interval '1 second'"
                " WHERE status = 'failed' AND retry_after IS NOT NULL"
            )
            assert (await monitor.check_and_retry_failed_emails())["failed_again"] == 1
    with patch.object(health, "_post_telegram", return_value=True):
        assert (await monitor.escalate_unrecoverable())["escalated"] == 1
    states = await db.conn.fetch("SELECT status FROM email_send_log ORDER BY id")
    assert [r["status"] for r in states] == ["superseded", "superseded", "escalated"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("stale", "told"), [(True, True), (False, False)])
async def test_a_chain_of_failed_retries_keeps_a_stale_origin_told_for_the_inbox(stale, told):
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _run_chain(db, pid, stale=stale)
        assert await _asks(db, pid, iid, txid) is (not told)


@pytest.mark.asyncio
@pytest.mark.parametrize(("stale", "told"), [(True, True), (False, False)])
async def test_a_chain_of_failed_retries_keeps_a_stale_origin_told_for_the_listener(stale, told):
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _link(db, pid, iid, txid, send_emails=True)
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        stamp = json.loads(payload, parse_float=str)["ts"]
        await _run_chain(db, pid, stale=stale)
        assert await linked_with_emails(db.pool, pid, stamp) is (not told)


def _failing_post(exc):
    from unittest.mock import AsyncMock, patch

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.side_effect = exc
    return patch(
        "backend.services.crm.practice_status_listener.httpx.AsyncClient", return_value=client
    )


async def _send_payment_client_failing(db: _Db, pid: int, exc: Exception) -> None:
    from unittest.mock import patch

    from backend.services.crm.practice_status_listener import PracticeStatusListener

    listener = PracticeStatusListener("unused", db.pool)
    with (
        _failing_post(exc),
        patch("backend.services.crm.practice_status_listener.notify_email_failure_critical"),
        pytest.raises(type(exc)),
    ):
        await listener._send_logged(
            "payment_client", pid, None, "someone@example.test", "synthetic", "body"
        )


@pytest.mark.asyncio
async def test_a_keyed_delivery_uncertain_answer_reads_told_and_a_yes_link_sends_nothing() -> None:
    """Through the real _send_logged: the router fake answers the keyed path's delivery_uncertain,
    the row is failed with the may-have text, and a later Yes link sends nothing."""
    from unittest.mock import AsyncMock, patch

    import httpx

    from backend.services.crm.practice_status_listener import (
        EmailNotDelivered,
        PracticeStatusListener,
    )

    sent: list[dict] = []
    answer = httpx.Response(
        200,
        json={"success": False, "message": "Email delivery uncertain", "delivery_uncertain": True},
        request=httpx.Request("POST", "https://mail.invalid/send"),
    )
    client = AsyncMock()
    client.__aenter__.return_value = client

    async def _post(url, headers=None, json=None):
        sent.append(json)
        return answer

    client.post.side_effect = _post
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        listener = PracticeStatusListener("unused", db.pool)
        with (
            patch(
                "backend.services.crm.practice_status_listener.httpx.AsyncClient",
                return_value=client,
            ),
            patch("backend.services.crm.practice_status_listener.notify_email_failure_critical"),
            pytest.raises(EmailNotDelivered),
        ):
            await listener._send_logged(
                "payment_client", pid, None, "someone@example.test", "synthetic", "body"
            )
        assert sent[0]["idempotency_key"]
        row = await db.conn.fetchrow(
            "SELECT status, error_message, retry_after FROM email_send_log WHERE practice_id = $1",
            pid,
        )
        assert row["status"] == "failed" and row["retry_after"] is None
        assert row["error_message"] == (
            "stale_sending: may_have_gone_out: EmailNotDelivered delivery_uncertain"
        )
        assert await _asks(db, pid, iid, txid) is False  # told: the inbox asks nothing
        await _link(db, pid, iid, txid, send_emails=True)  # a later Yes link
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        stamp = json.loads(payload, parse_float=str)["ts"]
        # the listener's own gate: a may-have-gone-out row stops a later link from sending again
        assert await linked_with_emails(db.pool, pid, stamp) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["read_timeout", "connect_error"])
async def test_a_post_timeout_may_have_gone_out_but_a_connect_error_did_not(kind) -> None:
    """The listener's real send writes the audit row: a ReadTimeout (the router may have taken the
    request) reads told for the inbox and for the listener, so a later Yes link sends nothing; a
    ConnectError (nothing left) stays not told. The stale monitor has no 'sending' row to flip."""
    import httpx

    from backend.services.notifications import email_health_monitor as health

    req = httpx.Request("POST", "https://mail.invalid/send")
    exc = (
        httpx.ReadTimeout("", request=req)
        if kind == "read_timeout"
        else httpx.ConnectError("", request=req)
    )
    told = kind == "read_timeout"
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _send_payment_client_failing(db, pid, exc)
        row = await db.conn.fetchrow(
            "SELECT status, error_message, retry_after FROM email_send_log WHERE practice_id = $1",
            pid,
        )
        assert row["status"] == "failed" and row["retry_after"] is None
        assert row["error_message"].startswith("stale_sending:") is told
        assert await _asks(db, pid, iid, txid) is (not told)
        # The monitor's next pass escalates a retry-less failed row (its text is kept): told stays.
        await health.EmailHealthMonitor(db.pool).escalate_unrecoverable()
        assert await _asks(db, pid, iid, txid) is (not told)
        await _link(db, pid, iid, txid, send_emails=True)  # a later Yes link
        payload = await asyncio.wait_for(db.notes.get(), timeout=10)
        stamp = json.loads(payload, parse_float=str)["ts"]
        assert await linked_with_emails(db.pool, pid, stamp) is (not told)
        assert await health.EmailHealthMonitor(db.pool).check_stale_sendings() == {"unstuck": 0}


async def _claim_state(db: _Db, pid: int) -> list[tuple[str, str]]:
    rows = await db.conn.fetch(
        "SELECT status, email_type FROM email_send_log WHERE practice_id = $1 ORDER BY id", pid
    )
    return [(r["status"], r["email_type"]) for r in rows]


async def _due(db: _Db, pid: int, kind: str = "payment_team", n: int = 1) -> None:
    for _ in range(n):
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
            " retry_after) VALUES ($1, $2, 'someone@example.test', 'failed', 'provider down',"
            " now() - interval '1 second')",
            kind,
            pid,
        )


@pytest.mark.asyncio
async def test_a_pass_that_dies_gives_its_claims_back_and_the_next_pass_retries_them() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid, n=3)
        monitor = health.EmailHealthMonitor(db.pool)
        real = monitor._retry_single
        calls = {"n": 0}

        async def dies_on_the_second(row, *rest):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("restart mid-pass")
            return await real(row, *rest)

        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            monitor._retry_single = dies_on_the_second
            with pytest.raises(RuntimeError, match="restart mid-pass"):
                await monitor.check_and_retry_failed_emails()
            # rows 2 and 3 are back to failed, not orphaned; row 1 went through
            statuses = sorted(s for s, _ in await _claim_state(db, pid))
            assert "retry_scheduled" not in statuses
            assert statuses.count("failed") == 2
            monitor._retry_single = real
            stats = await monitor.check_and_retry_failed_emails()
        assert stats["considered"] == 2 and stats["succeeded"] == 2
        assert "retry_scheduled" not in {s for s, _ in await _claim_state(db, pid)}


@pytest.mark.asyncio
async def test_a_stale_claim_is_swept_a_fresh_one_of_a_running_pass_is_not() -> None:
    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        for age, delta in (("2 hours", timedelta(hours=2)), ("5 minutes", timedelta(minutes=5))):
            await db.conn.execute(
                "INSERT INTO email_send_log (email_type, practice_id, to_email, status,"
                " error_message, retry_after) VALUES ('payment_team', $1, 'someone@example.test',"
                " 'retry_scheduled', $2, now() - $3::interval)",
                pid,
                f"claimed {age} ago",
                delta,
            )
        monitor = health.EmailHealthMonitor(db.pool)
        assert await monitor._sweep_orphaned_claims() == 1
        rows = await db.conn.fetch("SELECT status, error_message FROM email_send_log ORDER BY id")
        assert [(r["status"], r["error_message"]) for r in rows] == [
            ("failed", "claimed 2 hours ago"),
            ("retry_scheduled", "claimed 5 minutes ago"),
        ]


@pytest.mark.asyncio
async def test_a_swept_claim_reads_told_as_defined_and_is_never_read_as_escalated() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
            " retry_after) VALUES ('payment_team', $1, 'someone@example.test', 'retry_scheduled',"
            " 'provider down', now() - interval '3 hours')",
            pid,
        )
        assert await _asks(db, pid, iid, txid) is False  # told while claimed
        monitor = health.EmailHealthMonitor(db.pool)
        assert await monitor._sweep_orphaned_claims() == 1
        # failed with a retry_after: told, as the predicate already defines
        assert await _asks(db, pid, iid, txid) is False
        with patch.object(health, "_post_telegram", return_value=True):
            assert (await monitor.escalate_unrecoverable())["escalated"] == 0
        assert [s for s, _ in await _claim_state(db, pid)] == ["failed"]
        # the next pass retries it and the case still reads told
        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            assert (await monitor.check_and_retry_failed_emails())["succeeded"] == 1
        assert await _asks(db, pid, iid, txid) is False


@pytest.mark.asyncio
async def test_payment_client_is_never_claimed_nor_swept() -> None:
    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        # as record_email_result writes it: a client payment email that failed has no retry_after
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status,"
            " error_message) VALUES ('payment_client', $1, 'someone@example.test', 'failed',"
            " 'provider down')",
            pid,
        )
        # even a stray retry_after must not make it claimable, nor an orphaned claim sweepable
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status,"
            " error_message, retry_after) VALUES ('payment_client', $1, 'someone@example.test',"
            " 'failed', 'provider down', now() - interval '1 second'),"
            " ('payment_client', $1, 'someone@example.test', 'retry_scheduled', 'x',"
            " now() - interval '3 hours')",
            pid,
        )
        monitor = health.EmailHealthMonitor(db.pool)
        assert await monitor._sweep_orphaned_claims() == 0
        stats = await monitor.check_and_retry_failed_emails()
        assert stats["considered"] == 0
        assert [s for s, _ in await _claim_state(db, pid)] == [
            "failed",
            "failed",
            "retry_scheduled",
        ]


@pytest.mark.asyncio
async def test_a_pass_sweeps_a_claim_orphaned_by_a_restart_and_retries_it() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
            " retry_after) VALUES ('payment_team', $1, 'someone@example.test', 'retry_scheduled',"
            " 'provider down', now() - interval '2 hours')",
            pid,
        )
        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            stats = await health.EmailHealthMonitor(db.pool).check_and_retry_failed_emails()
        assert stats["considered"] == 1 and stats["succeeded"] == 1
        assert client.post.await_count == 1
        assert sorted(s for s, _ in await _claim_state(db, pid)) == ["sent", "sent"]


async def _old_row(db: _Db, pid: int, kind: str, status: str, error: str, age_sql: str) -> None:
    # an orphaned claim's stamp is old too; a young stamp is a live pass's claim, never closed
    due = "3 hours" if status == "retry_scheduled" else "1 second"
    await db.conn.execute(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
        f" retry_after, created_at) VALUES ($1, $2, 'someone@example.test', $3, $4,"
        f" now() - interval '{due}', {age_sql})",
        kind,
        pid,
        status,
        error,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "status"),
    [
        ("payment_team", "retry_scheduled"),
        ("welcome", "retry_scheduled"),
        ("payment_team", "failed"),
    ],
)
async def test_a_months_old_orphan_is_never_resent_and_is_escalated(kind, status) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _old_row(
            db,
            pid,
            kind,
            status,
            "stale_sending: worker_crash_or_timeout",
            "now() - interval '7 months'",
        )
        monitor = health.EmailHealthMonitor(db.pool)
        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            stats = await monitor.check_and_retry_failed_emails()
            assert stats["considered"] == 0
            # a second pass does not find it either
            assert (await monitor.check_and_retry_failed_emails())["considered"] == 0
        assert client.post.await_count == 0
        row = await db.conn.fetchrow(
            "SELECT status, retry_after, error_message FROM email_send_log"
        )
        assert (row["status"], row["retry_after"]) == ("failed", None)
        assert row["error_message"].startswith("stale_sending:")
        with patch.object(health, "_post_telegram", return_value=True):
            assert (await monitor.escalate_unrecoverable())["escalated"] == 1
        assert [s for s, _ in await _claim_state(db, pid)] == ["escalated"]


@pytest.mark.asyncio
async def test_an_old_orphan_with_another_reason_is_closed_with_the_stale_prefix() -> None:
    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _old_row(
            db,
            pid,
            "payment_team",
            "retry_scheduled",
            "provider down",
            "now() - interval '7 months'",
        )
        await health.EmailHealthMonitor(db.pool)._expire_too_old_retries()
        row = await db.conn.fetchrow(
            "SELECT status, retry_after, error_message FROM email_send_log"
        )
        assert (row["status"], row["retry_after"]) == ("failed", None)
        assert row["error_message"] == health.EXPIRED_CLAIM_REASON
        # told stays as the predicate defines: a stale_sending: failed row may have gone out
        assert await _asks(db, pid, iid, txid) is False


@pytest.mark.asyncio
async def test_a_recent_orphan_is_still_swept_and_retried() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _old_row(
            db,
            pid,
            "payment_team",
            "retry_scheduled",
            "provider down",
            "now() - interval '3 hours'",
        )
        await db.conn.execute("UPDATE email_send_log SET retry_after = now() - interval '2 hours'")
        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            stats = await health.EmailHealthMonitor(db.pool).check_and_retry_failed_emails()
        assert stats["considered"] == 1 and stats["succeeded"] == 1
        assert client.post.await_count == 1


@pytest.mark.asyncio
async def test_the_claim_stamps_retry_after_and_the_sweep_leaves_a_live_claim_alone() -> None:

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await db.conn.execute(
            "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
            " retry_after) VALUES ('payment_team', $1, 'someone@example.test', 'failed',"
            " 'provider down', now() - interval '2 hours')",
            pid,
        )
        monitor = health.EmailHealthMonitor(db.pool)
        seen: dict = {}

        async def look_while_live(row, *_):
            seen["row"] = await db.conn.fetchrow(
                "SELECT status, now() - retry_after AS age FROM email_send_log WHERE id = $1",
                row["id"],
            )
            seen["swept"] = await monitor._sweep_orphaned_claims()
            return True

        monitor._retry_single = look_while_live
        await monitor.check_and_retry_failed_emails()
        assert seen["row"]["status"] == "retry_scheduled"
        assert seen["row"]["age"].total_seconds() < 60  # stamped to the claim, not 2 hours ago
        assert seen["swept"] == 0


@pytest.mark.asyncio
async def test_two_overlapping_passes_post_each_overdue_row_exactly_once() -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid, n=6)
        client = MagicMock()

        async def slow_post(*args, **kwargs):
            await asyncio.sleep(0.2)
            return MagicMock()

        client.post = AsyncMock(side_effect=slow_post)
        first = health.EmailHealthMonitor(db.pool)
        second = health.EmailHealthMonitor(db.pool)
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            a, b = await asyncio.gather(
                first.check_and_retry_failed_emails(), second.check_and_retry_failed_emails()
            )
        assert a["considered"] + b["considered"] == 6
        assert client.post.await_count == 6
        assert sorted(s for s, _ in await _claim_state(db, pid)) == ["sent"] * 12


async def _claimed_row(db: _Db, pid: int, *, status: str, error: str | None, age: str, stamp):
    return await db.conn.fetchval(
        "INSERT INTO email_send_log (email_type, practice_id, to_email, status, error_message,"
        " retry_after, created_at) VALUES ('payment_team', $1, 'someone@example.test', $2, $3,"
        f" $4, now() - interval '{age}') RETURNING id",
        pid,
        status,
        error,
        stamp,
    )


async def _row(db: _Db, rid: int):
    return await db.conn.fetchrow(
        "SELECT status, retry_after, error_message FROM email_send_log WHERE id = $1", rid
    )


@pytest.mark.asyncio
async def test_the_expiry_never_touches_a_failed_payment_row_with_no_retry_after() -> None:
    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        rid = await _claimed_row(
            db, pid, status="failed", error="provider down", age="30 hours", stamp=None
        )
        assert await _asks(db, pid, iid, txid) is True  # a definite failure: not told
        await health.EmailHealthMonitor(db.pool)._expire_too_old_retries()
        row = await _row(db, rid)
        assert (row["status"], row["retry_after"], row["error_message"]) == (
            "failed",
            None,
            "provider down",
        )
        assert await _asks(db, pid, iid, txid) is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("held", "closed"), [(timedelta(minutes=5), False), (timedelta(hours=3), True)]
)
async def test_the_expiry_closes_an_old_claim_only_once_its_stamp_is_stale(held, closed) -> None:
    from datetime import datetime, timezone

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        rid = await _claimed_row(
            db,
            pid,
            status="retry_scheduled",
            error="provider down",
            age="25 hours",
            stamp=datetime.now(tz=timezone.utc) - held,
        )
        await health.EmailHealthMonitor(db.pool)._expire_too_old_retries()
        row = await _row(db, rid)
        assert (row["status"] == "failed") is closed
        assert (row["retry_after"] is None) is closed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("age", "error", "want_error", "want_cleared"),
    [
        ("30 hours", "provider down", "stale_sending: orphaned_claim_too_old", True),
        ("30 hours", "stale_sending: may_have_gone_out: ReadTimeout", None, True),
        ("1 hour", "provider down", None, False),
    ],
)
async def test_a_released_claim_older_than_the_retry_age_is_closed_never_retried(
    age, error, want_error, want_cleared
) -> None:
    from datetime import datetime, timezone

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        stamp = datetime.now(tz=timezone.utc)
        rid = await _claimed_row(
            db, pid, status="retry_scheduled", error=error, age=age, stamp=stamp
        )
        await health.EmailHealthMonitor(db.pool)._release_claims([rid], [stamp])
        row = await _row(db, rid)
        assert row["status"] == "failed"
        assert row["error_message"] == (want_error or error)
        assert (row["retry_after"] is None) is want_cleared
        if not want_cleared:
            assert row["retry_after"] == stamp


@pytest.mark.asyncio
async def test_a_pass_resuming_after_a_hang_does_not_release_another_passes_claim() -> None:
    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        rid = await db.conn.fetchval("SELECT id FROM email_send_log")
        pass_a = health.EmailHealthMonitor(db.pool)
        pass_b = health.EmailHealthMonitor(db.pool)
        b_stamp: dict = {}

        async def b_holds_the_claim(row, *_):
            b_stamp["retry_after"] = (await _row(db, row["id"]))["retry_after"]
            return True  # the claim stays pending under B's stamp for A to find

        async def a_hangs_then_dies(row, *_):
            # A hung past the sweep age; B sweeps its claim and takes it under its own stamp
            await db.conn.execute(
                "UPDATE email_send_log SET retry_after = now() - interval '3 hours' WHERE id = $1",
                row["id"],
            )
            pass_b._retry_single = b_holds_the_claim
            assert (await pass_b.check_and_retry_failed_emails())["considered"] == 1
            raise RuntimeError("resumed after the hang")

        pass_a._retry_single = a_hangs_then_dies
        with pytest.raises(RuntimeError, match="resumed after the hang"):
            await pass_a.check_and_retry_failed_emails()
        row = await _row(db, rid)
        assert row["status"] == "retry_scheduled"
        assert row["retry_after"] == b_stamp["retry_after"]


@pytest.mark.asyncio
async def test_a_claim_skips_a_row_another_session_holds_locked_and_never_waits() -> None:
    from unittest.mock import AsyncMock

    from backend.services.notifications import email_health_monitor as health

    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid, n=2)
        ids = [r["id"] for r in await db.conn.fetch("SELECT id FROM email_send_log ORDER BY id")]
        monitor = health.EmailHealthMonitor(db.pool)
        monitor._retry_single = AsyncMock(return_value=True)
        async with db.pool.acquire() as holder:
            tx = holder.transaction()
            await tx.start()
            try:
                await holder.execute(
                    "SELECT 1 FROM email_send_log WHERE id = $1 FOR UPDATE", ids[0]
                )
                # without SKIP LOCKED the claim waits for the lock: it times out, the test fails
                stats = await asyncio.wait_for(monitor.check_and_retry_failed_emails(), timeout=10)
            finally:
                await tx.rollback()
        assert stats["considered"] == 1
        monitor._retry_single.assert_awaited_once()
        assert monitor._retry_single.await_args.args[0]["id"] == ids[1]
        assert (await _row(db, ids[0]))["status"] == "failed"


@pytest.mark.asyncio
async def test_a_pass_inside_a_slow_post_keeps_its_claim_through_a_concurrent_sweep_and_expiry(
    monkeypatch,
) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    # scaled constants: the POST outlives the sweep age and the retry age several times over
    monkeypatch.setattr(health, "CLAIM_STALE_THRESHOLD", timedelta(seconds=1.0))
    monkeypatch.setattr(health, "RETRY_MAX_AGE", timedelta(seconds=1.5))
    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.15, raising=False)
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        client = MagicMock()

        async def slow_post(*args, **kwargs):
            await asyncio.sleep(3.0)
            return MagicMock()

        client.post = AsyncMock(side_effect=slow_post)
        first = health.EmailHealthMonitor(db.pool)
        second = health.EmailHealthMonitor(db.pool)
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            running = asyncio.create_task(first.check_and_retry_failed_emails())
            await asyncio.sleep(0.3)
            considered = []
            while not running.done():
                # a later cron pass: expiry, sweep and claim, while the first is inside its POST
                considered.append((await second.check_and_retry_failed_emails())["considered"])
                await asyncio.sleep(0.2)
            stats = await running
        assert len(considered) >= 5 and sum(considered) == 0
        assert stats["considered"] == 1 and stats["succeeded"] == 1
        assert client.post.await_count == 1
        assert sorted(s for s, _ in await _claim_state(db, pid)) == ["sent", "sent"]


class _FlakyCleanup:
    """A pool whose connection cleanup raises after a heartbeat UPDATE has committed."""

    def __init__(self, pool, times: int) -> None:
        self._pool, self.times = pool, times

    def acquire(self, **kwargs):
        outer = self

        class _Cm:
            async def __aenter__(self):
                self.cm = outer._pool.acquire(**kwargs)
                self.conn = await self.cm.__aenter__()
                self.beat = False
                cm = self

                class _Conn:
                    def __getattr__(self, name):
                        return getattr(cm.conn, name)

                    async def execute(self, sql, *args, **kw):
                        result = await cm.conn.execute(sql, *args, **kw)
                        cm.beat = cm.beat or "SET retry_after = $3" in sql
                        return result

                return _Conn()

            async def __aexit__(self, *exc):
                await self.cm.__aexit__(*exc)
                if self.beat and outer.times > 0:
                    outer.times -= 1
                    raise RuntimeError("connection reset failed after the beat committed")

        return _Cm()


@pytest.mark.asyncio
async def test_a_beat_whose_cleanup_fails_still_keeps_the_claim_beating_and_released(
    monkeypatch,
) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    monkeypatch.setattr(health, "CLAIM_STALE_THRESHOLD", timedelta(seconds=1.0))
    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.15, raising=False)
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        client = MagicMock()

        async def slow_post(*args, **kwargs):
            await asyncio.sleep(2.5)
            return MagicMock()

        client.post = AsyncMock(side_effect=slow_post)
        # the first beat commits and its cleanup raises; every later beat must still renew
        first = health.EmailHealthMonitor(_FlakyCleanup(db.pool, times=1))
        second = health.EmailHealthMonitor(db.pool)
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            running = asyncio.create_task(first.check_and_retry_failed_emails())
            await asyncio.sleep(0.3)
            considered = []
            while not running.done():
                considered.append((await second.check_and_retry_failed_emails())["considered"])
                await asyncio.sleep(0.2)
            stats = await running
        assert len(considered) >= 5 and sum(considered) == 0
        assert stats["succeeded"] == 1 and client.post.await_count == 1


@pytest.mark.asyncio
async def test_a_release_finds_the_claims_even_when_every_beat_cleanup_failed(monkeypatch) -> None:
    from backend.services.notifications import email_health_monitor as health

    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.05, raising=False)
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        monitor = health.EmailHealthMonitor(_FlakyCleanup(db.pool, times=10_000))

        async def beats_then_dies(row, *_):
            await asyncio.sleep(0.4)  # several beats, each committing then failing its cleanup
            raise RuntimeError("pass died")

        monitor._retry_single = beats_then_dies
        with pytest.raises(RuntimeError, match="pass died"):
            await monitor.check_and_retry_failed_emails()
        assert [s for s, _ in await _claim_state(db, pid)] == ["failed"]


@pytest.mark.asyncio
async def test_a_retry_that_went_out_is_sent_once_when_the_pool_is_busy_after_its_post(
    monkeypatch,
) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    # scaled: the pool stays exhausted for longer than the acquire timeout right after the POST
    monkeypatch.setattr(health, "ACQUIRE_TIMEOUT", 0.3)
    monkeypatch.setattr(health, "CLAIM_STALE_THRESHOLD", timedelta(seconds=1.5))
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        client = MagicMock()
        giving_back = None

        async def post_then_a_busy_pool(*args, **kwargs):
            nonlocal giving_back
            held = [await db.pool.acquire() for _ in range(3)]  # max_size of the pool

            async def give_back():
                await asyncio.sleep(1.0)
                for conn in held:
                    await db.pool.release(conn)

            giving_back = asyncio.create_task(give_back())
            return MagicMock()

        client.post = AsyncMock(side_effect=post_then_a_busy_pool)
        monitor = health.EmailHealthMonitor(db.pool)
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            first = await monitor.check_and_retry_failed_emails()
            await giving_back
            await asyncio.sleep(1.7)  # past the scaled sweep age
            later = [await monitor.check_and_retry_failed_emails() for _ in range(2)]
        assert first["succeeded"] == 1 and all(s["considered"] == 0 for s in later)
        assert client.post.await_count == 1
        assert sorted(s for s, _ in await _claim_state(db, pid)) == ["sent", "sent"]


class _BeatFailsBeforeCommit:
    """A pool whose first heartbeat UPDATE raises before it reaches the database."""

    def __init__(self, pool) -> None:
        self._pool, self.failed = pool, False

    def acquire(self, **kwargs):
        outer = self

        class _Cm:
            async def __aenter__(self):
                self.cm = outer._pool.acquire(**kwargs)
                conn = await self.cm.__aenter__()

                class _Conn:
                    def __getattr__(self, name):
                        return getattr(conn, name)

                    async def execute(self, sql, *args, **kw):
                        if "SET retry_after = $3" in sql and not outer.failed:
                            outer.failed = True
                            raise RuntimeError("beat failed before its commit")
                        return await conn.execute(sql, *args, **kw)

                return _Conn()

            async def __aexit__(self, *exc):
                await self.cm.__aexit__(*exc)

        return _Cm()


@pytest.mark.asyncio
async def test_a_beat_that_fails_before_its_commit_leaves_the_next_beat_renewing(
    monkeypatch,
) -> None:
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    monkeypatch.setattr(health, "CLAIM_STALE_THRESHOLD", timedelta(seconds=1.0))
    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.15, raising=False)
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        client = MagicMock()

        async def slow_post(*args, **kwargs):
            await asyncio.sleep(2.5)
            return MagicMock()

        client.post = AsyncMock(side_effect=slow_post)
        flaky = _BeatFailsBeforeCommit(db.pool)
        first = health.EmailHealthMonitor(flaky)
        second = health.EmailHealthMonitor(db.pool)
        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            running = asyncio.create_task(first.check_and_retry_failed_emails())
            await asyncio.sleep(0.3)
            considered = []
            while not running.done():
                considered.append((await second.check_and_retry_failed_emails())["considered"])
                await asyncio.sleep(0.2)
            stats = await running
        # the failed beat recorded a stamp no row holds: the next beat must still match the
        # stamp the rows do hold, so no sweep ever takes them
        assert flaky.failed and len(considered) >= 5 and sum(considered) == 0
        assert stats["succeeded"] == 1 and client.post.await_count == 1


class _StalledRecording:
    """The pool of the first pass: its untimed acquire (the record after a POST) waits for the test.

    Only that step waits, and it waits BEFORE it takes a connection, so every connection stays free
    for the beat and for the contender. The contender uses the same db.pool (not a second pool): the
    claim, the beat and the sweep all work against the same rows and the same free capacity.
    """

    def __init__(self, pool, entered: asyncio.Event, release: asyncio.Event) -> None:
        self._pool, self._entered, self._release = pool, entered, release

    def acquire(self, **kwargs):
        owner = self
        inner = owner._pool.acquire(**kwargs)

        class _Ctx:
            async def __aenter__(self):
                if kwargs.get("timeout") is None:
                    owner._entered.set()
                    await owner._release.wait()
                return await inner.__aenter__()

            async def __aexit__(self, *exc):
                return await inner.__aexit__(*exc)

        return _Ctx()


@pytest.mark.asyncio
async def test_a_row_whose_post_returned_keeps_beating_while_its_record_is_stalled(
    monkeypatch,
) -> None:
    """The stamp of a row whose POST returned keeps advancing while its recording is stalled.

    The recording waits before taking a connection, so every connection stays free for the beat.
    The contender at the end uses the same db.pool (not a second pool). The stale age is scaled
    far above the test, so nothing can sweep the row: the observation is the stamp itself, which
    only a beat over the held set (not the pending set) can advance.
    """
    from unittest.mock import AsyncMock, MagicMock, patch

    from backend.services.notifications import email_health_monitor as health

    monkeypatch.setattr(health, "CLAIM_STALE_THRESHOLD", timedelta(seconds=60))
    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.15, raising=False)
    async with _Db() as db:
        pid, iid, txid = await _waiting(db)
        await _due(db, pid)
        client = MagicMock()
        client.post = AsyncMock(return_value=MagicMock())
        entered, release = asyncio.Event(), asyncio.Event()
        first = health.EmailHealthMonitor(_StalledRecording(db.pool, entered, release))
        contender = health.EmailHealthMonitor(db.pool)
        loop = asyncio.get_running_loop()

        async def stamp():
            return await db.conn.fetchval(
                "SELECT retry_after FROM email_send_log"
                " WHERE practice_id = $1 AND status = 'retry_scheduled'",
                pid,
            )

        with patch.object(health, "get_email_client", AsyncMock(return_value=client)):
            running = asyncio.create_task(first.check_and_retry_failed_emails())
            try:
                await asyncio.wait_for(entered.wait(), 30)  # the POST returned, the record is held
                first_stamp, advanced = await stamp(), False
                deadline = loop.time() + 30  # generous: the beat is 0.15 s
                while not advanced and loop.time() < deadline:
                    await asyncio.sleep(0.1)
                    advanced = (await stamp()) > first_stamp
                considered = (await contender.check_and_retry_failed_emails())["considered"]
            finally:
                release.set()
            stats = await asyncio.wait_for(running, 30)
        assert advanced, "the stamp of the row whose POST returned never advanced"
        assert considered == 0
        assert stats["considered"] == 1 and stats["succeeded"] == 1
        assert client.post.await_count == 1
        assert sorted(s for s, _ in await _claim_state(db, pid)) == ["sent", "sent"]
