"""Unit tests for EmailHealthMonitor.

We mock the db_pool and the Brevo HTTP call; the tests exercise the
phase orchestration logic rather than the actual SQL. The SQL is covered
by the migration 126 schema which ships with its own rollback section.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.security.pii_log_identifier import redact_identifier_for_log


@pytest.fixture
def monitor(fake_pool):
    from backend.services.notifications.email_health_monitor import EmailHealthMonitor

    return EmailHealthMonitor(fake_pool)


@pytest.fixture
def fake_pool():
    """A pool whose ``acquire()`` returns a connection with stub fetch/execute.

    Each test sets ``conn.fetch.return_value`` / ``conn.fetchval.return_value``
    before calling the monitor method.
    """
    conn = MagicMock()
    conn.fetch = AsyncMock()
    conn.fetchval = AsyncMock()
    conn.fetchrow = AsyncMock()
    conn.execute = AsyncMock()

    class _Acquire:
        async def __aenter__(self):
            return conn

        async def __aexit__(self, *a):
            return None

    pool = MagicMock()
    pool.acquire.return_value = _Acquire()
    pool._conn = conn  # expose for assertions
    return pool


# ----------------------------------------------------------------------
# 1. Retry logic
# ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retry_skips_when_no_failed_rows(monitor, fake_pool):
    fake_pool._conn.fetch.return_value = []

    stats = await monitor.check_and_retry_failed_emails()

    assert stats == {
        "considered": 0,
        "retried": 0,
        "succeeded": 0,
        "failed_again": 0,
    }


@pytest.mark.asyncio
async def test_retry_claims_row_and_succeeds(monitor, fake_pool):
    """A failed row with retry_after<NOW() and attempt_number<3 is
    claimed, re-sent via Brevo, and marked 'sent' on 200."""
    failed_row = {
        "id": 42,
        "email_type": "waiting_docs_client",
        "to_email": "client@example.com",
        "subject": "Documents Needed",
        "practice_id": 7,
        "client_id": 99,
        "attempt_number": 1,
    }
    fake_pool._conn.fetch.return_value = [failed_row]
    fake_pool._conn.fetchval.return_value = 43  # new audit row id

    mock_client = MagicMock()
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=mock_client),
    ):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_response)

        stats = await monitor.check_and_retry_failed_emails()

    assert stats["considered"] == 1
    assert stats["retried"] == 1
    assert stats["succeeded"] == 1
    assert stats["failed_again"] == 0

    # Verify the retry UPDATE to 'sent' was executed
    sent_update_calls = [
        call for call in fake_pool._conn.execute.call_args_list if "status = 'sent'" in str(call)
    ]
    assert sent_update_calls, "expected UPDATE ... status='sent' to run"


def _claim_row(row_id: int) -> dict:
    return {
        "id": row_id,
        "email_type": "payment_team",
        "to_email": "team@example.test",
        "subject": "Payment received",
        "practice_id": 7,
        "client_id": 99,
        "attempt_number": 1,
    }


def _released_ids(fake_pool) -> list[list[int]]:
    return [c.args[1] for c in fake_pool._conn.execute.call_args_list if "id = ANY($1" in c.args[0]]


@pytest.mark.asyncio
async def test_a_pass_that_dies_releases_every_claim_it_did_not_process(monitor, fake_pool):
    """The batch is claimed up front; an exception on row 2 must not leave rows 2 and 3 claimed."""
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1), _claim_row(2), _claim_row(3)]]
    outcomes = [True, RuntimeError("db gone")]
    monitor._retry_single = AsyncMock(side_effect=outcomes)

    with pytest.raises(RuntimeError, match="db gone"):
        await monitor.check_and_retry_failed_emails()

    assert _released_ids(fake_pool) == [[2, 3]]


@pytest.mark.asyncio
async def test_a_clean_pass_releases_nothing(monitor, fake_pool):
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1), _claim_row(2)]]
    monitor._retry_single = AsyncMock(return_value=True)

    await monitor.check_and_retry_failed_emails()

    assert _released_ids(fake_pool) == []


@pytest.mark.asyncio
async def test_a_failed_release_does_not_mask_the_exception_that_ended_the_pass(monitor, fake_pool):
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    fake_pool._conn.execute.side_effect = [None, RuntimeError("release failed")]
    monitor._retry_single = AsyncMock(side_effect=RuntimeError("original"))

    with pytest.raises(RuntimeError, match="original"):
        await monitor.check_and_retry_failed_emails()


@pytest.mark.asyncio
async def test_each_pass_starts_by_sweeping_claims_older_than_one_pass(monitor, fake_pool):
    from backend.services.notifications.email_health_monitor import CLAIM_STALE_THRESHOLD

    fake_pool._conn.fetch.side_effect = [[{"id": 5}], []]

    before = datetime.now(tz=timezone.utc)
    await monitor.check_and_retry_failed_emails()

    sweep = fake_pool._conn.fetch.call_args_list[0]
    assert "status = 'retry_scheduled'" in sweep.args[0]
    assert "SET status = 'failed'" in sweep.args[0]
    cutoff = sweep.args[1]
    assert before - CLAIM_STALE_THRESHOLD <= cutoff <= datetime.now(tz=timezone.utc)
    assert CLAIM_STALE_THRESHOLD == timedelta(hours=2)


@pytest.mark.asyncio
async def test_only_retry_safe_types_can_be_claimed_or_swept(monitor, fake_pool):
    """A released or swept claim may be sent again: payment_client must never be claimed."""
    from backend.services.notifications.email_audit import NON_RESURRECTABLE_EMAIL_TYPES

    assert "payment_client" in NON_RESURRECTABLE_EMAIL_TYPES
    assert "payment_team" not in NON_RESURRECTABLE_EMAIL_TYPES
    fake_pool._conn.fetch.side_effect = [[], []]

    await monitor.check_and_retry_failed_emails()

    sweep, claim = fake_pool._conn.fetch.call_args_list
    for call in (sweep, claim):
        assert "email_type <> ALL(" in call.args[0]
        types = call.args[2] if call is sweep else call.args[3]
        assert "payment_client" in types
        assert set(types) == set(NON_RESURRECTABLE_EMAIL_TYPES)


async def _retry_body_for(monitor, fake_pool, subject: str) -> dict:
    fake_pool._conn.fetch.return_value = [
        {
            "id": 42,
            "email_type": "hr_bonus_pending",
            "to_email": "hr@example.com",
            "subject": subject,
            "practice_id": 7,
            "client_id": 99,
            "attempt_number": 1,
        }
    ]
    fake_pool._conn.fetchval.return_value = 43
    mock_client = MagicMock()
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=mock_client),
    ):
        await monitor.check_and_retry_failed_emails()
    return mock_client.post.await_args.kwargs["json"]


@pytest.mark.asyncio
async def test_retry_body_escapes_markup_in_the_original_subject(monitor, fake_pool):
    """A catalog service name in the subject ("R&D <b>Visa</b>") must not become live HTML in
    the retry body; the subject line itself is plain text and stays as saved."""
    sent = await _retry_body_for(monitor, fake_pool, "HR Bonus Pending: R&D <b>Visa</b>")
    assert "<b>" not in sent["body"]
    assert "R&amp;D &lt;b&gt;Visa&lt;/b&gt;" in sent["body"]
    assert sent["subject"] == "[RETRY] HR Bonus Pending: R&D <b>Visa</b>"


@pytest.mark.asyncio
async def test_retry_body_keeps_a_plain_subject_readable(monitor, fake_pool):
    sent = await _retry_body_for(monitor, fake_pool, "Documents Needed")
    assert "<strong>Original subject:</strong> Documents Needed</p>" in sent["body"]


@pytest.mark.asyncio
async def test_retry_body_escapes_after_truncating_to_200(monitor, fake_pool):
    sent = await _retry_body_for(monitor, fake_pool, "A" * 199 + "<script>")
    assert "<script" not in sent["body"]
    assert "A" * 199 + "&lt;</p>" in sent["body"]


@pytest.mark.asyncio
async def test_retry_closes_original_row_on_success(monitor, fake_pool):
    """After a successful retry, BOTH the new row and the original
    'retry_scheduled' row must reach status='sent'. Review fix #1:
    prevents orphan rows accumulating invisibly in the dashboard."""
    failed_row = {
        "id": 42,
        "email_type": "hr_bonus",
        "to_email": "asya@balizero.com",
        "subject": "Bonus Pending",
        "practice_id": 7,
        "client_id": None,
        "attempt_number": 1,
    }
    fake_pool._conn.fetch.return_value = [failed_row]
    fake_pool._conn.fetchval.return_value = 43

    mock_client = MagicMock()
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=mock_client),
    ):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_response)

        await monitor.check_and_retry_failed_emails()

    # Both the new row (43) and the original (42) should appear in the
    # 'sent' UPDATE via ANY($1::bigint[]).
    sent_update_args = [
        call.args
        for call in fake_pool._conn.execute.call_args_list
        if "status = 'sent'" in str(call)
    ]
    # find the one with the bigint[] payload
    ids_payload = None
    for args in sent_update_args:
        for a in args:
            if isinstance(a, list) and 43 in a and 42 in a:
                ids_payload = a
                break
    assert ids_payload == [43, 42], (
        "Original row id=42 must be closed alongside the new retry row id=43"
    )


@pytest.mark.asyncio
async def test_retry_marks_original_superseded_on_failure(monitor, fake_pool):
    """After a retry that fails again, the original row is marked
    'superseded' so escalate_unrecoverable doesn't double-count it
    with the new retry row."""
    failed_row = {
        "id": 42,
        "email_type": "hr_bonus",
        "to_email": "asya@balizero.com",
        "subject": "s",
        "practice_id": 7,
        "client_id": None,
        "attempt_number": 1,
    }
    fake_pool._conn.fetch.return_value = [failed_row]
    fake_pool._conn.fetchval.return_value = 43

    mock_client = MagicMock()
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=mock_client),
    ):
        mock_client.post = AsyncMock(side_effect=RuntimeError("still down"))

        await monitor.check_and_retry_failed_emails()

    superseded_updates = [
        call for call in fake_pool._conn.execute.call_args_list if "superseded" in str(call)
    ]
    assert superseded_updates, "Original row must be marked status='superseded' on retry failure"


@pytest.mark.asyncio
async def test_retry_marks_failed_again_when_brevo_errors(monitor, fake_pool):
    """A retry that still fails leaves a new 'failed' row with a fresh
    retry_after for the *next* attempt."""
    failed_row = {
        "id": 42,
        "email_type": "hr_bonus",
        "to_email": "asya@balizero.com",
        "subject": "HR Bonus Pending",
        "practice_id": 7,
        "client_id": None,
        "attempt_number": 1,
    }
    fake_pool._conn.fetch.return_value = [failed_row]
    fake_pool._conn.fetchval.return_value = 43

    mock_client = MagicMock()
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=mock_client),
    ):
        mock_client.post = AsyncMock(side_effect=RuntimeError("network"))

        stats = await monitor.check_and_retry_failed_emails()

    assert stats["failed_again"] == 1
    assert stats["succeeded"] == 0

    # The UPDATE setting new status='failed' with error_message must have run
    failed_updates = [
        call
        for call in fake_pool._conn.execute.call_args_list
        if "status = 'failed'" in str(call) and "error_message" in str(call)
    ]
    assert failed_updates, "expected UPDATE to re-mark row 'failed' on retry error"


# ----------------------------------------------------------------------
# 2. Stale detection
# ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_sending_unsticks_old_rows(monitor, fake_pool):
    """Rows stuck at 'sending' for 30+ min get flipped to 'failed'.

    Dedup fix (2026-06-17): retry-safe types keep the +1h retry window,
    but client-facing personalized types (NON_RESURRECTABLE) get
    retry_after=NULL via a CASE so they escalate instead of re-sending a
    duplicate. The RETURNING clause now includes email_type."""
    # mix: one retry-safe (waiting_docs_team) + one client-facing (welcome)
    fake_pool._conn.fetch.return_value = [
        {"id": 1, "email_type": "waiting_docs_team"},
        {"id": 2, "email_type": "welcome"},
    ]

    stats = await monitor.check_stale_sendings()

    assert stats == {"unstuck": 2}
    assert fake_pool._conn.fetch.called
    executed_sql = str(fake_pool._conn.fetch.call_args_list[0])
    assert "status = 'failed'" in executed_sql
    assert "stale_sending" in executed_sql
    # client-facing types must NOT be re-sent → CASE emits NULL retry_after
    assert "CASE" in executed_sql
    assert "INTERVAL '1 hour'" in executed_sql  # still applies to retry-safe types


@pytest.mark.asyncio
async def test_stale_sending_no_rows_no_action(monitor, fake_pool):
    fake_pool._conn.fetch.return_value = []

    stats = await monitor.check_stale_sendings()

    assert stats == {"unstuck": 0}


# ----------------------------------------------------------------------
# 3. Escalation
# ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_escalate_pages_telegram_and_marks_escalated(monitor, fake_pool):
    """Rows with attempt_number>=3 get consolidated into one Telegram
    message and marked 'escalated' so they're paged once."""
    fake_pool._conn.fetch.return_value = [
        {
            "id": 100,
            "email_type": "invoice_client",
            "to_email": "client1@example.com",
            "subject": "Invoice INV-001",
            "practice_id": 10,
            "client_id": 1,
            "attempt_number": 3,
            "error_message": "brevo: 429 | zoho: unauthorized",
            "created_at": datetime(2026, 4, 21, 8, 0, tzinfo=timezone.utc),
        },
        {
            "id": 101,
            "email_type": "welcome",
            "to_email": "client2@example.com",
            "subject": "Welcome",
            "practice_id": None,
            "client_id": 2,
            "attempt_number": 3,
            "error_message": "timeout",
            "created_at": datetime(2026, 4, 21, 8, 5, tzinfo=timezone.utc),
        },
    ]

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        stats = await monitor.escalate_unrecoverable()

    assert stats == {"escalated": 2}
    assert mock_tg.called
    tg_text = mock_tg.call_args[0][0]
    assert "2 unrecoverable" in tg_text
    # C-2(a) of #7451's delta gate (PR #7488 follow-up): the raw address
    # used to go straight into this Telegram message — an OUTPUT channel
    # (Builder Contract §4) — not just into a log. Now it's redacted, same
    # helper as the #7449 log-line fix.
    assert "client1@example.com" not in tg_text
    assert "client2@example.com" not in tg_text
    assert redact_identifier_for_log("client1@example.com") in tg_text
    assert redact_identifier_for_log("client2@example.com") in tg_text
    assert "invoice_client" in tg_text


@pytest.mark.asyncio
async def test_escalate_no_unrecoverable_rows_skips_telegram(monitor, fake_pool):
    fake_pool._conn.fetch.return_value = []

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        stats = await monitor.escalate_unrecoverable()

    assert stats == {"escalated": 0}
    assert not mock_tg.called


@pytest.mark.asyncio
async def test_escalate_truncates_to_15_items_in_telegram(monitor, fake_pool):
    """Telegram Markdown messages must stay under the byte cap;
    beyond 15 rows we append a '...and N more' suffix."""
    big_batch = [
        {
            "id": i,
            "email_type": "welcome",
            "to_email": f"c{i}@example.com",
            "subject": "s",
            "practice_id": None,
            "client_id": i,
            "attempt_number": 3,
            "error_message": "e",
            "created_at": datetime(2026, 4, 21, 8, i % 60, tzinfo=timezone.utc),
        }
        for i in range(20)
    ]
    fake_pool._conn.fetch.return_value = big_batch

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        await monitor.escalate_unrecoverable()

    tg_text = mock_tg.call_args[0][0]
    assert "and 5 more" in tg_text


@pytest.mark.asyncio
async def test_escalate_scrubs_a_bounce_that_echoes_the_address_in_error_message(
    monitor, fake_pool
):
    """GUILT: `error_message` is caller/provider-supplied free text and can
    itself carry the recipient's address back (a bounce quoting it) — the
    old `[:80]` slice truncated but never scrubbed it."""
    addr = "bounced.client@example.com"
    fake_pool._conn.fetch.return_value = [
        {
            "id": 200,
            "email_type": "invoice_client",
            "to_email": addr,
            "subject": "Invoice INV-042",
            "practice_id": 10,
            "client_id": 1,
            "attempt_number": 3,
            "error_message": f"550 mailbox {addr} rejected",
            "created_at": datetime(2026, 4, 21, 8, 0, tzinfo=timezone.utc),
        }
    ]

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        await monitor.escalate_unrecoverable()

    tg_text = mock_tg.call_args[0][0]
    assert addr not in tg_text
    assert "bounced.client" not in tg_text
    assert redact_identifier_for_log(addr) in tg_text
    assert "mailbox" in tg_text and "rejected" in tg_text


@pytest.mark.asyncio
async def test_escalate_scrubs_an_address_echoed_in_the_subject_line(monitor, fake_pool):
    """GUILT: `subject` is caller-supplied free text too (e.g. a
    personalized subject line) and was never scrubbed at all, only
    sliced — see the module comment on `notify_email_failure_critical`
    in email_audit.py for the same note on `subject`."""
    addr = "subject.leak@example.com"
    fake_pool._conn.fetch.return_value = [
        {
            "id": 201,
            "email_type": "welcome",
            "to_email": "other@example.com",
            "subject": f"Welcome {addr}",
            "practice_id": None,
            "client_id": 2,
            "attempt_number": 3,
            "error_message": "timeout",
            "created_at": datetime(2026, 4, 21, 8, 0, tzinfo=timezone.utc),
        }
    ]

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        await monitor.escalate_unrecoverable()

    tg_text = mock_tg.call_args[0][0]
    assert addr not in tg_text
    assert "subject.leak" not in tg_text


@pytest.mark.asyncio
async def test_innocence_escalate_keeps_the_non_pii_diagnostic_text(monitor, fake_pool):
    """INNOCENCE: the fix must not wipe out non-PII diagnostic content —
    email_type, subject prose and error text without an address still
    read clearly in the Telegram message."""
    fake_pool._conn.fetch.return_value = [
        {
            "id": 202,
            "email_type": "invoice_client",
            "to_email": "clean@example.com",
            "subject": "Invoice INV-099 is ready",
            "practice_id": 10,
            "client_id": 1,
            "attempt_number": 3,
            "error_message": "connection timed out",
            "created_at": datetime(2026, 4, 21, 8, 0, tzinfo=timezone.utc),
        }
    ]

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        await monitor.escalate_unrecoverable()

    tg_text = mock_tg.call_args[0][0]
    assert "invoice_client" in tg_text
    assert "Invoice INV-099 is ready" in tg_text
    assert "connection timed out" in tg_text


# ----------------------------------------------------------------------
# 4. Daily report — 24h rate-limit
# ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_daily_report_skips_if_fired_within_24h(monitor, fake_pool):
    """If last_report_utc is 5h ago, skip with reason='fired_within_24h'."""
    recent = (datetime.now(tz=timezone.utc) - timedelta(hours=5)).isoformat()
    fake_pool._conn.fetchval.return_value = recent

    result = await monitor.generate_daily_report()

    assert result == {"report": "skipped", "reason": "fired_within_24h"}


@pytest.mark.asyncio
async def test_daily_report_fires_when_last_report_is_old(monitor, fake_pool):
    """If last_report_utc is 25h ago, the report fires and state is updated."""
    old = (datetime.now(tz=timezone.utc) - timedelta(hours=25)).isoformat()
    fake_pool._conn.fetchval.return_value = old
    fake_pool._conn.fetch.return_value = [
        {"email_type": "welcome", "status": "sent", "n": 12},
        {"email_type": "welcome", "status": "failed", "n": 1},
        {"email_type": "hr_bonus", "status": "sent", "n": 5},
    ]

    with patch("backend.services.notifications.email_health_monitor._post_telegram") as mock_tg:
        result = await monitor.generate_daily_report()

    assert result["report"] == "sent"
    assert mock_tg.called
    tg_text = mock_tg.call_args[0][0]
    assert "welcome" in tg_text
    assert "sent=12" in tg_text
    assert "failed=1" in tg_text
    assert "🚨" in tg_text  # welcome has failures → alert flag

    # State upsert must have executed
    upsert_calls = [
        call
        for call in fake_pool._conn.execute.call_args_list
        if "INSERT INTO system_settings" in str(call)
    ]
    assert upsert_calls


@pytest.mark.asyncio
async def test_daily_report_corrupt_state_still_fires(monitor, fake_pool):
    """A malformed last_report_utc value should not prevent the report."""
    fake_pool._conn.fetchval.return_value = "not-an-iso-timestamp"
    fake_pool._conn.fetch.return_value = []

    result = await monitor.generate_daily_report()

    assert result["report"] == "empty_window"


@pytest.mark.asyncio
async def test_daily_report_empty_window_still_marks_state(monitor, fake_pool):
    """When there are no rows, the state still gets stamped so we don't
    re-query on the next cron tick."""
    fake_pool._conn.fetchval.return_value = None
    fake_pool._conn.fetch.return_value = []

    result = await monitor.generate_daily_report()

    assert result == {"report": "empty_window"}
    upsert_calls = [
        call
        for call in fake_pool._conn.execute.call_args_list
        if "INSERT INTO system_settings" in str(call)
    ]
    assert upsert_calls


@pytest.mark.asyncio
async def test_a_pass_expires_too_old_retries_first_and_the_claim_query_is_age_guarded(
    monitor, fake_pool
):
    from backend.services.notifications.email_health_monitor import (
        EXPIRED_CLAIM_REASON,
        RETRY_MAX_AGE,
    )

    fake_pool._conn.fetch.side_effect = [[], []]

    before = datetime.now(tz=timezone.utc)
    await monitor.check_and_retry_failed_emails()

    expire = fake_pool._conn.execute.call_args_list[0]
    assert "retry_after = NULL" in expire.args[0] and "created_at < $1" in expire.args[0]
    assert before - RETRY_MAX_AGE <= expire.args[1] <= datetime.now(tz=timezone.utc)
    assert expire.args[2] == EXPIRED_CLAIM_REASON
    assert EXPIRED_CLAIM_REASON.startswith("stale_sending:")
    claim = fake_pool._conn.fetch.call_args_list[1]
    assert "created_at >= $2" in claim.args[0]
    assert before - RETRY_MAX_AGE <= claim.args[2] <= datetime.now(tz=timezone.utc)


@pytest.mark.asyncio
async def test_the_claim_is_one_atomic_statement(monitor, fake_pool):
    fake_pool._conn.fetch.side_effect = [[], []]

    await monitor.check_and_retry_failed_emails()

    claim = fake_pool._conn.fetch.call_args_list[1].args[0]
    assert claim.lstrip().startswith("UPDATE email_send_log")
    assert "retry_after = $4" in claim
    assert "FOR UPDATE SKIP LOCKED" in claim and "RETURNING" in claim
    assert not [
        c
        for c in fake_pool._conn.execute.call_args_list
        if "SET status = 'retry_scheduled'" in c.args[0]
    ]


@pytest.mark.asyncio
async def test_each_retry_post_carries_its_own_timeout(monitor, fake_pool):
    from backend.services.notifications.email_health_monitor import RETRY_POST_TIMEOUT

    fake_pool._conn.fetchval.return_value = 43
    client = MagicMock()
    client.post = AsyncMock(return_value=MagicMock())
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        await monitor._retry_single(_claim_row(1))

    assert client.post.call_args.kwargs["timeout"] == RETRY_POST_TIMEOUT == 30.0


@pytest.mark.asyncio
async def test_a_pass_stops_at_its_time_budget_and_releases_the_rest(monitor, fake_pool):
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1), _claim_row(2), _claim_row(3)]]
    monitor._retry_single = AsyncMock(return_value=True)

    with patch("backend.services.notifications.email_health_monitor.PASS_TIME_BUDGET", 0.0):
        stats = await monitor.check_and_retry_failed_emails()

    assert stats["retried"] == 0
    monitor._retry_single.assert_not_awaited()
    assert _released_ids(fake_pool) == [[1, 2, 3]]


def test_the_sweep_age_is_far_above_a_live_pass():
    from backend.services.notifications import email_health_monitor as health

    # the bound is the heartbeat, not the POST: a live pass renews its stamp many times per sweep age
    beat = health.HEARTBEAT_INTERVAL + health.ACQUIRE_TIMEOUT
    assert health.CLAIM_STALE_THRESHOLD == timedelta(hours=2)
    assert timedelta(seconds=beat) * 4 < health.CLAIM_STALE_THRESHOLD


@pytest.mark.asyncio
async def test_a_pass_stamps_its_claims_and_releases_only_rows_holding_that_stamp(
    monitor, fake_pool
):
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1), _claim_row(2)]]
    monitor._retry_single = AsyncMock(side_effect=RuntimeError("db gone"))

    with pytest.raises(RuntimeError, match="db gone"):
        await monitor.check_and_retry_failed_emails()

    claim = fake_pool._conn.fetch.call_args_list[1]
    stamp = claim.args[4]
    assert isinstance(stamp, datetime) and stamp.tzinfo is not None
    release = [c for c in fake_pool._conn.execute.call_args_list if "id = ANY($1" in c.args[0]]
    assert len(release) == 1
    assert "AND retry_after = ANY($4::timestamptz[])" in release[0].args[0]
    assert release[0].args[4] == [stamp]


@pytest.mark.asyncio
async def test_the_retry_path_never_waits_for_ever_on_the_pool(monitor, fake_pool):
    from backend.services.notifications.email_health_monitor import (
        ACQUIRE_TIMEOUT,
    )

    fake_pool._conn.fetchval.return_value = 43
    client = MagicMock()
    client.post = AsyncMock(return_value=MagicMock())
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        await monitor._retry_single(_claim_row(1))
    await monitor._release_claims([1], [datetime.now(tz=timezone.utc)])

    calls = fake_pool.acquire.call_args_list
    assert len(calls) == 3  # successor INSERT, the post-POST record, the release
    # every acquisition before the POST and outside it is bounded; the record after the POST
    # waits for the pool, as on main: a timeout there would release a row that was already sent
    assert [c.kwargs.get("timeout") for c in calls] == [ACQUIRE_TIMEOUT, None, ACQUIRE_TIMEOUT]


@pytest.mark.asyncio
async def test_a_row_whose_post_went_out_is_never_released_when_recording_fails(monitor, fake_pool):
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    fake_pool._conn.fetchval.return_value = 43
    client = MagicMock()
    client.post = AsyncMock(return_value=MagicMock())
    real = fake_pool.acquire.return_value
    n = {"acquired": 0}

    def acquire(**kwargs):
        n["acquired"] += 1
        if kwargs.get("timeout") is None:  # the post-POST record
            raise RuntimeError("db gone while recording")
        return real

    fake_pool.acquire.side_effect = acquire
    with patch(
        "backend.services.notifications.email_health_monitor.get_email_client",
        new=AsyncMock(return_value=client),
    ):
        with pytest.raises(RuntimeError, match="db gone while recording"):
            await monitor.check_and_retry_failed_emails()

    assert client.post.await_count == 1
    assert _released_ids(fake_pool) == []  # the sweep owns it from here, not the release


@pytest.mark.asyncio
async def test_the_expiry_and_the_sweep_never_wait_for_ever_on_the_pool(monitor, fake_pool):
    from backend.services.notifications.email_health_monitor import ACQUIRE_TIMEOUT

    fake_pool._conn.fetch.side_effect = [[], []]

    await monitor.check_and_retry_failed_emails()

    calls = fake_pool.acquire.call_args_list
    assert len(calls) == 3  # expiry, sweep, claim
    assert all(c.kwargs.get("timeout") == ACQUIRE_TIMEOUT for c in calls)


async def _beat(monitor, pending, holder, seconds: float):
    import asyncio

    stop = asyncio.Event()
    conn = monitor.db_pool._conn
    with patch("backend.services.notifications.email_health_monitor.HEARTBEAT_INTERVAL", 0.01):
        task = asyncio.create_task(monitor._heartbeat(pending, holder, stop))
        for _ in range(200):  # a loaded machine may be slow: wait for three beats, up to 2 s
            await asyncio.sleep(seconds / 10)
            if len(conn.execute.call_args_list) >= 3:
                break
        stop.set()
        await task
    return task


@pytest.mark.asyncio
async def test_the_heartbeat_renews_the_held_claims_under_the_current_stamp(monitor, fake_pool):
    first = datetime.now(tz=timezone.utc)
    holder = {"stamps": [first]}
    fake_pool._conn.execute.return_value = "UPDATE 2"

    await _beat(monitor, {3, 1}, holder, 0.1)

    calls = fake_pool._conn.execute.call_args_list
    assert len(calls) >= 2
    assert "AND retry_after = ANY($2::timestamptz[])" in calls[0].args[0]
    assert "status = 'retry_scheduled'" in calls[0].args[0]
    assert calls[0].args[1:3] == ([1, 3], [first])
    assert calls[1].args[2] == [first, calls[0].args[3]]  # a beat matches every stamp so far
    assert holder["stamps"] == [first] + [c.args[3] for c in calls]
    assert holder["stamps"] == sorted(holder["stamps"])


@pytest.mark.asyncio
async def test_the_heartbeat_records_its_stamp_even_when_the_update_fails(monitor, fake_pool):
    first = datetime.now(tz=timezone.utc)
    holder = {"stamps": [first]}
    fake_pool._conn.execute.side_effect = RuntimeError("reply lost after the commit")

    await _beat(monitor, {1}, holder, 0.05)

    sent = [c.args[3] for c in fake_pool._conn.execute.call_args_list]
    assert len(sent) >= 2 and holder["stamps"] == [first] + sent


@pytest.mark.asyncio
async def test_the_heartbeat_stops_when_signalled_and_survives_a_failure(monitor, fake_pool):
    holder = {"stamps": [datetime.now(tz=timezone.utc)]}
    fake_pool._conn.execute.side_effect = [RuntimeError("db hiccup")] + ["UPDATE 1"] * 50

    task = await _beat(monitor, {1}, holder, 0.1)

    assert task.done() and task.exception() is None
    calls = len(fake_pool._conn.execute.call_args_list)
    assert calls >= 2  # the first failed, the next ones went through
    import asyncio

    await asyncio.sleep(0.05)
    assert len(fake_pool._conn.execute.call_args_list) == calls  # stopped: no more beats


@pytest.mark.asyncio
async def test_a_pass_beats_while_it_holds_claims_and_releases_under_the_latest_stamp(
    monitor, fake_pool
):
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    two_beats = asyncio.Event()

    async def execute(sql, *args):
        if "SET retry_after = $3" in sql and len(beats_seen) < 2:
            beats_seen.append(args)
            if len(beats_seen) == 2:
                two_beats.set()
        return "UPDATE 1"

    beats_seen: list = []
    fake_pool._conn.execute.side_effect = execute

    async def slow_then_dies(row, *_):
        await asyncio.wait_for(two_beats.wait(), 10)  # two beats, however slow the machine is
        raise RuntimeError("db gone")

    monitor._retry_single = slow_then_dies
    with patch("backend.services.notifications.email_health_monitor.HEARTBEAT_INTERVAL", 0.01):
        with pytest.raises(RuntimeError, match="db gone"):
            await monitor.check_and_retry_failed_emails()

    calls = fake_pool._conn.execute.call_args_list
    beats = [c for c in calls if "SET retry_after = $3" in c.args[0]]
    release = [c for c in calls if "SET status = 'failed'" in c.args[0] and "ANY($1" in c.args[0]]
    assert len(beats) >= 2 and len(release) == 1
    assert calls[-1] is release[0]  # the heartbeat had stopped before the release
    first = fake_pool._conn.fetch.call_args_list[1].args[4]
    assert release[0].args[4] == [first] + [b.args[3] for b in beats]


def _spy_beat(monitor, after_stop=None):
    """Record the beat task the pass starts; after_stop (a coroutine fn) runs once it is signalled."""
    import asyncio

    real = monitor._heartbeat
    beats: list = []

    async def beat(held, holder, stop):
        beats.append(asyncio.current_task())
        if after_stop is None:
            return await real(held, holder, stop)
        await stop.wait()
        await after_stop()

    monitor._heartbeat = beat
    return beats


@pytest.mark.asyncio
async def test_a_beat_cancelled_from_outside_does_not_skip_the_release(monitor, fake_pool):
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1), _claim_row(2)]]
    beats = _spy_beat(monitor)

    async def first_row_cancels_the_beat(row, *_):
        await asyncio.sleep(0)  # let the beat start
        beats[0].cancel()
        await asyncio.sleep(0.1)  # past the pass budget below: row 2 is never taken
        return True

    monitor._retry_single = first_row_cancels_the_beat
    with patch("backend.services.notifications.email_health_monitor.PASS_TIME_BUDGET", 0.05):
        stats = await monitor.check_and_retry_failed_emails()  # no CancelledError out of this task

    assert stats["retried"] == 1
    assert _released_ids(fake_pool) == [[2]]


@pytest.mark.asyncio
async def test_a_pass_cancelled_while_it_awaits_the_beat_still_releases_and_stays_cancelled(
    monitor, fake_pool
):
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    in_finally = asyncio.Event()

    let_go = asyncio.Event()

    async def hangs_after_stop():
        in_finally.set()
        await let_go.wait()

    _spy_beat(monitor, hangs_after_stop)
    with patch("backend.services.notifications.email_health_monitor.PASS_TIME_BUDGET", 0):
        pass_task = asyncio.create_task(monitor.check_and_retry_failed_emails())
        await asyncio.wait_for(in_finally.wait(), 5)
        pass_task.cancel()
        await asyncio.sleep(0.05)
        assert not pass_task.done()  # the pass keeps joining the beat: a cancel does not reach it
        let_go.set()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(pass_task, 5)
    assert _released_ids(fake_pool) == [[1]]


@pytest.mark.asyncio
async def test_the_loop_exception_wins_over_a_beat_that_ended_cancelled(monitor, fake_pool):
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    beats = _spy_beat(monitor)

    async def cancels_the_beat_then_dies(row, *_):
        await asyncio.sleep(0)  # let the beat start
        beats[0].cancel()
        await asyncio.sleep(0.01)
        raise RuntimeError("db gone")

    monitor._retry_single = cancels_the_beat_then_dies
    with pytest.raises(RuntimeError, match="db gone"):
        await monitor.check_and_retry_failed_emails()

    assert _released_ids(fake_pool) == [[1]]


@pytest.mark.asyncio
@pytest.mark.parametrize("uncancel", [False, True])
@pytest.mark.parametrize("body_error", [False, True])
async def test_an_earlier_consumed_cancel_does_not_turn_into_a_new_one(
    monitor, fake_pool, uncancel, body_error
):
    """A cancellation caught earlier (cancelling() stays above 0) is no provenance for the beat's."""
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    beats = _spy_beat(monitor)

    async def row(*_):
        await asyncio.sleep(0)
        beats[0].cancel("the beat only")
        await asyncio.sleep(0)
        if body_error:
            raise RuntimeError("original body error")
        return True

    monitor._retry_single = row

    async def runner():
        task = asyncio.current_task()
        task.cancel("already consumed")
        try:
            await asyncio.sleep(0)
        except asyncio.CancelledError:
            if uncancel:
                task.uncancel()
        if body_error:
            with pytest.raises(RuntimeError, match="original body error"):
                await monitor.check_and_retry_failed_emails()
        else:
            assert (await monitor.check_and_retry_failed_emails())["succeeded"] == 1

    task = asyncio.create_task(runner())
    await task
    assert not task.cancelled()


@pytest.mark.asyncio
async def test_a_timeout_that_fires_while_the_pass_joins_the_beat_still_raises_timeout_error(
    monitor, fake_pool
):
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    in_finally, let_go = asyncio.Event(), asyncio.Event()

    async def hangs_after_stop():
        in_finally.set()
        await let_go.wait()

    _spy_beat(monitor, hangs_after_stop)
    with patch("backend.services.notifications.email_health_monitor.PASS_TIME_BUDGET", 0):
        asyncio.get_running_loop().call_later(0.2, let_go.set)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.05):
                await monitor.check_and_retry_failed_emails()
    assert in_finally.is_set()
    assert _released_ids(fake_pool) == [[1]]


@pytest.mark.asyncio
async def test_a_cancel_queued_right_before_the_join_still_propagates(monitor, fake_pool):
    """The real beat's wait_for(stop.wait()) can finish normally when a cancel races its stop."""
    import asyncio

    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    beats = _spy_beat(monitor)

    async def row(*_):
        await asyncio.sleep(0)
        await asyncio.sleep(0)  # the real beat and its stop.wait child are both suspended
        asyncio.get_running_loop().call_soon(asyncio.current_task().cancel, "cancel at the join")
        return True

    monitor._retry_single = row
    with pytest.raises(asyncio.CancelledError):
        await asyncio.create_task(monitor.check_and_retry_failed_emails())
    assert beats[0].done()


@pytest.mark.asyncio
async def test_a_cancel_of_the_pass_lets_the_beat_update_in_flight_commit(
    monitor, fake_pool, monkeypatch
):
    import asyncio

    from backend.services.notifications import email_health_monitor as health

    monkeypatch.setattr(health, "HEARTBEAT_INTERVAL", 0.001)
    fake_pool._conn.fetch.side_effect = [[], [_claim_row(1)]]
    started, finish = asyncio.Event(), asyncio.Event()
    interrupted, committed = [], []

    async def execute(sql, *_):
        if "SET retry_after = $3" in sql and not started.is_set():
            started.set()
            try:
                await finish.wait()
            except asyncio.CancelledError:
                interrupted.append(True)
                raise
            committed.append(True)
        return "UPDATE 1"

    async def row(*_):
        await started.wait()
        asyncio.get_running_loop().call_soon(asyncio.current_task().cancel, "shutdown")
        return True

    fake_pool._conn.execute.side_effect = execute
    monitor._retry_single = row
    task = asyncio.create_task(monitor.check_and_retry_failed_emails())
    await asyncio.wait_for(started.wait(), 5)
    await asyncio.sleep(0.05)  # the cancel lands while the pass joins the beat, UPDATE in flight
    assert not task.done()
    finish.set()

    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 5)
    assert committed == [True] and not interrupted
