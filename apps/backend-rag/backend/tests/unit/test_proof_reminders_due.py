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
