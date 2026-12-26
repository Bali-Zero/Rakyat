"""Which mails a change is about, and what an audit row keeps of them. No database."""

from __future__ import annotations

import asyncio
import contextvars
import logging

import pytest

from backend.services.crm import client_mail_events as events
from backend.services.crm.client_mail_events import (
    COMPLETION,
    PAYMENT,
    audited,
    change_in_hand,
    mail_request,
    mails_asked_by,
    silent,
    tagged,
)

MAIL = ("client@example.test", "Subject", "Hello\nyou")


def _change(statuses=("on_process", "completed"), payments=("unpaid", "paid"), event=7) -> dict:
    return {
        "_outbox_id": event,
        "practice_id": 42,
        "old_status": statuses[0],
        "new_status": statuses[1],
        "old_payment": payments[0],
        "new_payment": payments[1],
    }


@pytest.mark.parametrize(
    ("statuses", "payments", "mails"),
    [
        (("sending_invoice", "sending_invoice"), ("unpaid", "paid"), [PAYMENT]),
        (("sending_invoice", "on_process"), ("partial", "paid"), [PAYMENT]),
        (("sending_invoice", "on_process"), (None, "paid"), [PAYMENT]),
        (("sending_invoice", "on_process"), ("paid", "paid"), [PAYMENT]),  # perhaps a link asked
        (("on_process", "completed"), ("paid", "paid"), [COMPLETION]),
        (("on_process", "completed"), ("unpaid", "paid"), [PAYMENT, COMPLETION]),
        (("completed", "completed"), ("unpaid", "paid"), [PAYMENT]),
        (("waiting_documents", "on_process"), ("paid", "paid"), []),
        (("sending_invoice", "on_process"), ("unpaid", "unpaid"), []),
        (("on_process", "approved"), ("paid", "paid"), []),
        (("completed", "on_process"), ("paid", "paid"), []),
        (("on_process", "on_process"), ("paid", "unpaid"), []),
    ],
)
def test_the_mails_a_change_is_about(statuses, payments, mails):
    assert mails_asked_by(_change(statuses, payments)) == mails


def test_only_the_three_mails_carry_the_event_and_only_while_a_change_is_in_hand():
    assert tagged(PAYMENT, *MAIL) == (None, None)
    with change_in_hand(_change()):
        for kind in (PAYMENT, COMPLETION, "payment_team"):
            assert tagged(kind, *MAIL)[1]["event_id"] == 7
        for kind in ("completion_team", "milestone_hidden_team", "status_approved_client"):
            assert tagged(kind, *MAIL) == (None, None)
    assert tagged(PAYMENT, *MAIL) == (None, None)


@pytest.mark.parametrize("wrong", [None, "7", 7.0, True])
def test_a_number_that_is_not_one_is_not_kept(wrong):
    with change_in_hand(_change(event=wrong)):
        assert tagged(PAYMENT, *MAIL) == (None, None)


def test_the_hash_changes_with_every_part_the_reader_gets():
    def digest(*mail, **options):
        return tagged(PAYMENT, *mail, **options)[1]["request_sha256"]

    with change_in_hand(_change()):
        request, _ = tagged(PAYMENT, *MAIL, cc="t@example.test")
        assert request == mail_request(*MAIL, cc="t@example.test")
        one = digest(*MAIL)
        assert len(one) == 64 and one == digest(*MAIL)
        others = [
            digest("other@example.test", *MAIL[1:]),
            digest(MAIL[0], "Other", MAIL[2]),
            digest(*MAIL[:2], "Other"),
            digest(*MAIL, cc="t@example.test"),
            digest(*MAIL, bcc="t@example.test"),
            digest(*MAIL, include_logo=True),
            digest(*MAIL, prebuilt_html=True),
        ]
        assert len({one, *others}) == 8
        assert len(digest(MAIL[0], "a broken letter \ud800", MAIL[2])) == 64


def test_the_request_escapes_plain_text_once_and_leaves_html_alone():
    assert mail_request("a@example.test", "S <b>", "x <b>\n& y") == {
        "to": "a@example.test",
        "subject": "S <b>",
        "body": "x &lt;b&gt;<br>&amp; y",
    }
    html = mail_request("a@example.test", "S", "<b>x</b>\n", "c@e.test", "b@e.test", True, True)
    assert (html["body"], html["cc"], html["bcc"]) == ("<b>x</b>\n", "c@e.test", "b@e.test")
    assert mail_request("a@example.test", "S", "x", include_logo=True)["body"].endswith("</div>x")


def _lines(caplog) -> list[str]:
    return [m.split("practice=42 ")[1] for m in caplog.messages if "audit row known" in m]


def test_the_first_reason_stays_and_an_audited_mail_has_no_line(caplog):
    caplog.set_level(logging.INFO, logger=events.logger.name)
    with change_in_hand(_change()):
        silent("hidden", PAYMENT)
        silent("reads_failed")
    assert _lines(caplog) == [
        "no payment_client audit row known: hidden",
        "no completion_client audit row known: reads_failed",
    ]
    caplog.clear()
    with change_in_hand(_change()):
        audited(PAYMENT)
        audited("payment_team")
        silent("hidden", PAYMENT, "payment_team")
    assert _lines(caplog) == ["no completion_client audit row known: handler_failed"]


class _BrokenHandler(logging.Handler):
    def __init__(self, error: type[BaseException]) -> None:
        super().__init__()
        self.error = error

    def emit(self, record):
        raise self.error("no log")


@pytest.fixture(params=[OSError, asyncio.CancelledError])
def broken_log(request):
    handler = _BrokenHandler(request.param)
    events.logger.addHandler(handler)
    yield request.param
    events.logger.removeHandler(handler)


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError])
def test_a_broken_log_takes_the_place_of_no_error_and_stops_nothing(broken_log, caplog, error):
    caplog.set_level(logging.INFO, logger=events.logger.name)
    with pytest.raises(broken_log):
        events.logger.info("the log is broken")
    with change_in_hand(_change()):
        assert tagged(PAYMENT, "client@example.test") == (None, {"event_id": 7})
    with pytest.raises(error, match="the one that counts"), change_in_hand(_change()):
        raise error("the one that counts")


@pytest.mark.parametrize(
    ("error", "reason"),
    [(RuntimeError, "handler_failed"), (asyncio.CancelledError, "interrupted")],
)
def test_an_error_or_a_stop_goes_on_and_the_line_is_written_all_the_same(error, reason, caplog):
    caplog.set_level(logging.INFO, logger=events.logger.name)
    with pytest.raises(error), change_in_hand(_change(payments=("paid", "paid"))):
        raise error("a text that must not be logged")
    assert _lines(caplog) == [f"no completion_client audit row known: {reason}"]
    assert "a text that must not be logged" not in caplog.text  # nor in a traceback


def test_a_change_closed_from_another_context_raises_nothing():
    """As when a loop that shuts down leaves a waiting coroutine to be collected."""
    change = change_in_hand(_change())
    contextvars.copy_context().run(change.__enter__)
    change.__exit__(None, None, None)


def test_a_long_number_in_the_place_of_the_event_is_not_repeated_in_the_log(caplog):
    caplog.set_level(logging.INFO, logger=events.logger.name)
    with change_in_hand(_change(event=6281234567890123)):
        tagged(PAYMENT)
    assert len(caplog.messages) == 3 and "6281234567890123" not in caplog.text


def test_outside_a_change_nothing_is_noted():
    silent("hidden")
    audited(PAYMENT)
    assert events._CHANGE.get() is None
