"""Due logic of the proof reminders (R7): a pure function of the Bali instant."""

from datetime import date, datetime, timezone

import pytest

from backend.app.services.hr.proof_reminders import WITA, compose, due_reminder, window_month

NOV, DEC, FEB = date(2026, 11, 1), date(2026, 12, 1), date(2027, 2, 1)


def _t(y, m, d, h=0, mi=0, s=0):
    return datetime(y, m, d, h, mi, s, tzinfo=WITA)


@pytest.mark.parametrize(
    "now, expected",
    [
        (_t(2026, 11, 29, 12), None),  # the 29th: no
        (_t(2026, 11, 30, 8, 59), None),  # the 30th 08:59: no
        (_t(2026, 11, 30, 9), (NOV, "first")),  # the 30th 09:00: first
        (_t(2026, 12, 3, 23, 59, 59), (NOV, "first")),  # catch-up until the 3rd
        (_t(2026, 12, 4, 8, 59), None),
        (_t(2026, 12, 4, 9), (NOV, "last")),
        (_t(2026, 12, 5, 23, 59, 59), (NOV, "last")),  # catch-up until the 5th
        (_t(2026, 12, 6), None),  # the 6th: nothing
        (_t(2026, 12, 30, 9), (DEC, "first")),  # 31-day month starts on the 30th
        (_t(2026, 12, 29, 12), None),
        (_t(2027, 2, 27, 12), None),  # February: the 28th is the last day
        (_t(2027, 2, 28, 9), (FEB, "first")),
        (_t(2027, 3, 4, 9), (FEB, "last")),
        (_t(2026, 10, 30, 12), None),  # October is before the first month
        (_t(2026, 11, 3, 12), None),  # and its 1st-5th window is not November's
    ],
)
def test_due_reminder(now, expected):
    assert due_reminder(now) == expected


def test_the_instant_is_read_in_bali_time():
    # 2026-11-30 01:00Z is 09:00 WITA; 00:59Z is not.
    assert due_reminder(datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc)) == (NOV, "first")
    assert due_reminder(datetime(2026, 11, 30, 0, 59, tzinfo=timezone.utc)) is None


@pytest.mark.parametrize(
    "now, expected",
    [
        (_t(2026, 11, 29, 23, 59, 59), None),
        (_t(2026, 11, 30), NOV),
        (_t(2026, 12, 5, 23, 59, 59), NOV),
        (_t(2026, 12, 6), None),
        (_t(2026, 12, 1), NOV),  # days 1-5 of M+1 belong to M
    ],
)
def test_window_month(now, expected):
    assert window_month(now) == expected


def test_email_carries_the_deadline_and_every_link():
    practices = [
        {"id": 7, "client": "Client <A>", "service": "Service X"},
        {"id": 9, "client": "Client B", "service": "Service Y"},
    ]
    subject, body = compose(NOV, "first", practices)
    assert subject == "Pengingat bonus: unggah bukti sebelum 5 Desember 2026"
    assert compose(NOV, "last", practices)[0] == (
        "Pengingat terakhir: unggah bukti sebelum 5 Desember 2026"
    )
    assert "5 Desember 2026 pukul 23:59 WITA masuk bonus November 2026." in body
    assert "Proses yang dibuka sebelum 1 Desember" in body
    for pid in (7, 9):
        assert f"https://kita.balizero.com/process/{pid}" in body
    assert "Client &lt;A&gt;" in body and "Service Y" in body


@pytest.mark.asyncio
async def test_the_key_passes_the_real_send_path_and_the_notifications_request_model(monkeypatch):
    """Only the HTTP edge is faked: send_internal_email builds the payload, the router's own request model
    validates it (it accepts a UUID key only), and every attempt carries the same key."""
    import uuid

    from backend.app.modules.notifications.router import SendEmailRequest
    from backend.app.services import internal_email
    from backend.app.services.hr.proof_reminders import idempotency_key, reminder_identity

    seen: list[SendEmailRequest] = []

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"success": True}

    class Client:
        async def post(self, url, headers=None, json=None):
            seen.append(SendEmailRequest(**json))
            return Resp()

    async def client():
        return Client()

    monkeypatch.setattr(internal_email, "get_email_client", client)
    key = idempotency_key(NOV, 7, "first")
    for _ in range(2):
        await internal_email.send_internal_email(
            to="tm-a@example.test", subject="s", body="b", raise_on_failure=True,
            email_type="proof_reminder", idempotency_key=key,
        )  # fmt: skip
    assert [str(r.idempotency_key) for r in seen] == [key, key]
    assert uuid.UUID(key).version == 5
    assert reminder_identity(NOV, 7, "first") == "proof-reminder:2026-11:7:first"
    assert idempotency_key(NOV, 7, "last") != key and idempotency_key(NOV, 8, "first") != key


@pytest.mark.asyncio
async def test_the_health_monitor_never_resurrects_a_proof_reminder():
    from unittest.mock import AsyncMock, MagicMock

    from backend.services.notifications import email_audit
    from backend.services.notifications.email_health_monitor import EmailHealthMonitor

    assert "proof_reminder" in email_audit.NON_RESURRECTABLE_EMAIL_TYPES
    conn = MagicMock()
    conn.fetch = AsyncMock(return_value=[{"id": 1, "email_type": "proof_reminder"}])
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    await EmailHealthMonitor(pool).check_stale_sendings()
    sql, _cutoff, never_resent = conn.fetch.call_args.args
    assert "WHEN email_type = ANY($2::text[]) THEN NULL" in sql
    assert "proof_reminder" in never_resent
