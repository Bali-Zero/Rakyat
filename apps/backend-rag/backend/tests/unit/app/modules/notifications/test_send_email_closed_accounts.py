"""``/send-email`` writes nothing towards a closed company account.

The real route runs with the providers replaced by recorders and ``team_members`` by a fake
pool that answers with the closed rows; the query itself is tested on Postgres in
``tests/db/test_closed_mailboxes_pg.py``.
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.modules.notifications import router as route
from backend.services.notifications import closed_mailboxes as lookup

OWNER = "owner@balizero.com"
CLOSED = "closed.one@balizero.com"
OPEN = "open.one@balizero.com"
CLIENT = "client@example.test"
ASYA = "asya@balizero.com"
NAME = "Closed <One>"
PREFIX = f"[CLOSED MAILBOX {NAME}] "
#: an open account whose mailbox does not exist: declared in the code, not read from the database
UNREADABLE = "zainal@balizero.com"


class FakePool:
    """``pool.acquire()`` over the closed rows; keeps what each query asked for."""

    def __init__(self, *closed: str, error: Exception | None = None) -> None:
        self.closed = closed
        self.error = error
        self.asked: list[str] = []

    @asynccontextmanager
    async def acquire(self):
        yield self

    async def fetch(self, _sql: str, wanted: list[str], *_roles) -> list[dict]:
        if self.error:
            raise self.error
        self.asked += wanted
        return [{"email": a, "full_name": NAME} for a in wanted if a in self.closed]


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    monkeypatch.setattr(settings, "admin_notification_email", OWNER)
    mails: list[dict] = []

    async def record(to, subject, body, cc, bcc=None, attachments=None, idempotency_key=None):
        mails.append(
            {"to": to, "subject": subject, "body": body, "cc": cc or [], "bcc": bcc or []}
            | ({"key": idempotency_key} if idempotency_key else {})
        )
        return True

    for name in ("_send_via_zoho_smtp", "_send_via_brevo", "_send_via_resend"):
        monkeypatch.setattr(route, name, record)
    return mails


async def _post(pool: FakePool | None, **fields) -> route.SendEmailResponse:
    fields.setdefault("subject", "Subject")
    fields.setdefault("body", "<p>Body</p>")
    return await route.send_direct_email(route.SendEmailRequest(**fields), _auth={}, pool=pool)


@pytest.mark.asyncio
async def test_closed_to_goes_to_the_owner_and_says_who_it_was_for(sent, caplog) -> None:
    with caplog.at_level(logging.INFO):
        answer = await _post(FakePool(CLOSED), to=CLOSED)

    assert answer.success is True
    [mail] = sent
    assert (mail["to"], mail["cc"], mail["bcc"]) == (OWNER, [], [])
    assert mail["subject"] == PREFIX + "Subject"
    first, _, rest = mail["body"].partition("\n")
    assert "Closed &lt;One&gt;" in first and "Nobody else received it." in first
    assert rest == "<p>Body</p>"
    assert "closed mailbox" in caplog.text
    assert CLOSED not in caplog.text


@pytest.mark.asyncio
async def test_an_open_account_is_untouched(sent) -> None:
    await _post(FakePool(CLOSED), to=OPEN, cc=ASYA)

    [mail] = sent
    assert mail == {
        "to": OPEN,
        "subject": "Subject",
        "body": "<p>Body</p>",
        "cc": [ASYA],
        "bcc": [],
    }


@pytest.mark.asyncio
async def test_closed_copies_are_dropped_and_the_mail_leaves(sent) -> None:
    await _post(FakePool(CLOSED), to=OPEN, cc=f"{CLOSED}, {ASYA}", bcc=CLOSED.upper())

    [mail] = sent
    assert (mail["to"], mail["cc"], mail["bcc"], mail["subject"]) == (OPEN, [ASYA], [], "Subject")


@pytest.mark.asyncio
async def test_a_closed_hidden_copy_and_capital_letters(sent) -> None:
    await _post(FakePool(CLOSED), to=OPEN, bcc=f"{CLOSED.upper()}, {ASYA}")
    await _post(FakePool(CLOSED), to=f" {CLOSED.upper()} ")

    assert (sent[0]["to"], sent[0]["bcc"]) == (OPEN, [ASYA])
    assert (sent[1]["to"], sent[1]["subject"]) == (OWNER, PREFIX + "Subject")


@pytest.mark.asyncio
async def test_closed_in_to_and_in_copy(sent) -> None:
    await _post(FakePool(CLOSED), to=CLOSED, cc=f"{CLOSED}, {OPEN}", bcc=OWNER)

    [mail] = sent
    # The owner is already the `to`, so the hidden copy to the owner is not a second delivery.
    assert (mail["to"], mail["cc"], mail["bcc"]) == (OWNER, [OPEN], [])
    assert "Apart from the copies, nobody else received it." in mail["body"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("closed", "colleague"), [((CLOSED,), ASYA), ((CLOSED, ASYA), OWNER)], ids=["asya", "owner"]
)
async def test_client_mail_keeps_a_colleague_in_copy(sent, closed, colleague) -> None:
    await _post(FakePool(*closed), to=CLIENT, assigned_to=CLOSED)

    [mail] = sent
    assert (mail["to"], mail["cc"], mail["subject"]) == (CLIENT, [colleague], "Subject")
    assert mail["body"] == "<p>Body</p>"


@pytest.mark.asyncio
async def test_closed_colleague_in_a_joined_to_leaves_the_client_with_a_colleague(sent) -> None:
    await _post(FakePool(CLOSED), to=f"{CLIENT}, {CLOSED}")

    [mail] = sent
    assert (mail["to"], mail["cc"], mail["subject"]) == (CLIENT, [ASYA], "Subject")


@pytest.mark.asyncio
async def test_several_in_to_lose_only_the_closed_one_and_all_closed_go_to_the_owner(sent) -> None:
    second = "closed.two@balizero.com"
    pool = FakePool(CLOSED, second)
    await _post(pool, to=f"{CLOSED}, {OPEN}")
    await _post(pool, to=f"{CLOSED}, {second}")

    assert [m["to"] for m in sent] == [OPEN, OWNER]
    assert sent[0]["subject"] == "Subject"
    assert sent[1]["subject"] == f"[CLOSED MAILBOX {NAME}, {NAME}] Subject"


@pytest.mark.asyncio
@pytest.mark.parametrize("email_type", sorted(route._CREDENTIAL_DELIVERY_EMAIL_TYPES))
async def test_a_credential_for_a_closed_account_is_handed_to_nobody(sent, email_type) -> None:
    answer = await _post(FakePool(CLOSED), to=CLOSED, email_type=email_type)

    assert sent == []
    assert (answer.success, answer.delivery_uncertain) == (False, False)
    assert answer.message == "Mailbox closed: credential mail not sent"


@pytest.mark.asyncio
async def test_a_login_link_gets_no_copy_when_the_accounting_mailbox_is_closed(sent) -> None:
    await _post(FakePool(ASYA), to=CLIENT, email_type="portal_login_link")

    [mail] = sent
    assert (mail["to"], mail["cc"], mail["bcc"]) == (CLIENT, [], [])


@pytest.mark.asyncio
async def test_a_mute_database_holds_the_mail_no_longer_than_the_deadline(
    sent, monkeypatch
) -> None:
    """The cancelled reading does not end either: a server that no longer answers holds it."""
    monkeypatch.setattr(lookup, "_LOOKUP_TIMEOUT_SECONDS", 0.05)
    over = asyncio.Event()

    class Mute(FakePool):
        async def fetch(self, *_args) -> list[dict]:
            while not over.is_set():
                try:
                    await over.wait()
                except asyncio.CancelledError:
                    continue
            return []

    async with asyncio.timeout(2):
        await _post(Mute(CLOSED), to=CLOSED)
    over.set()

    assert [m["to"] for m in sent] == [CLOSED]


@pytest.mark.asyncio
async def test_a_mail_for_the_owner_is_never_rewritten(sent) -> None:
    await _post(FakePool(OWNER), to=OWNER)

    [mail] = sent
    assert (mail["to"], mail["subject"], mail["body"]) == (OWNER, "Subject", "<p>Body</p>")


@pytest.mark.asyncio
async def test_the_mailbox_after_the_redirect_is_the_one_checked(sent) -> None:
    await _post(FakePool("angel.tax@balizero.com"), to="tax@balizero.com")

    [mail] = sent
    assert mail["to"] == OWNER
    assert mail["subject"] == PREFIX + "Subject"


@pytest.mark.asyncio
async def test_keyed_delivery_is_rewritten_under_the_same_key(sent) -> None:
    key = "12345678-1234-5678-1234-567812345678"
    await _post(FakePool(CLOSED), to=CLOSED, idempotency_key=key)

    [mail] = sent
    assert (mail["to"], mail["subject"], mail["key"]) == (OWNER, PREFIX + "Subject", key)
    assert mail["body"].endswith("<p>Body</p>") and "mailbox is closed" in mail["body"]


@pytest.mark.asyncio
async def test_a_client_address_is_never_looked_up(sent) -> None:
    pool = FakePool()
    await _post(pool, to=CLIENT, cc="other@notbalizero.com", assigned_to=OPEN)

    assert pool.asked and all(a.endswith("@balizero.com") for a in pool.asked)


@pytest.mark.asyncio
@pytest.mark.parametrize("pool", [None, FakePool(CLOSED, error=TimeoutError(CLOSED))])
async def test_a_reading_that_fails_lets_the_mail_leave_as_before(sent, caplog, pool) -> None:
    with caplog.at_level(logging.WARNING):
        await _post(pool, to=CLOSED)

    [mail] = sent
    assert (mail["to"], mail["subject"], mail["body"]) == (CLOSED, "Subject", "<p>Body</p>")
    assert CLOSED not in caplog.text
    assert caplog.text.count("closed account lookup failed: TimeoutError") == (pool is not None)


@pytest.mark.parametrize("pool", [FakePool(CLOSED), None], ids=["pool", "no-database"])
def test_the_route_takes_the_pool_of_the_app_and_answers_without_one(sent, pool) -> None:
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[route.verify_internal_api_key] = lambda: {}
    app.state.db_pool = pool

    answer = TestClient(app).post(
        "/api/notifications/send-email", json={"to": CLOSED, "subject": "s", "body": "b"}
    )

    assert answer.status_code == 200
    assert [m["to"] for m in sent] == [OWNER if pool else CLOSED]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pool",
    [FakePool(), None, FakePool(error=OSError("down"))],
    ids=["account-open", "no-database", "database-down"],
)
async def test_an_unreadable_mailbox_gets_nothing_even_without_the_database(sent, pool) -> None:
    await _post(pool, to=f" {UNREADABLE.title()} ")
    await _post(pool, to=OPEN, cc=f"{UNREADABLE}, {ASYA}", bcc=UNREADABLE.upper())
    await _post(pool, to=CLIENT, assigned_to=UNREADABLE)
    refused = await _post(pool, to=UNREADABLE, email_type="portal_login_link")

    alone, copies, client = sent
    assert (alone["to"], alone["cc"], alone["bcc"]) == (OWNER, [], [])
    assert alone["subject"] == "[CLOSED MAILBOX zainal] Subject"
    assert (copies["to"], copies["cc"], copies["bcc"]) == (OPEN, [ASYA], [])
    assert (client["to"], client["cc"], client["subject"]) == (CLIENT, [ASYA], "Subject")
    assert client["body"] == "<p>Body</p>"
    assert refused.success is False


@pytest.mark.asyncio
@pytest.mark.parametrize("address", [CLOSED, UNREADABLE])
async def test_a_client_mail_changes_only_when_the_client_holds_a_closed_mailbox(
    sent, address
) -> None:
    """A client's record can hold a company address: the owner reads the mail in its place."""
    fields = {"email_type": "invoice_client", "assigned_to": OPEN}
    await _post(FakePool(CLOSED), to=address, **fields)
    await _post(FakePool(CLOSED), to=CLIENT, **fields)

    held, client = sent
    assert (held["to"], held["subject"].startswith("[CLOSED MAILBOX ")) == (OWNER, True)
    assert held["body"].endswith("<p>Body</p>")
    assert (client["to"], client["subject"], client["body"]) == (CLIENT, "Subject", "<p>Body</p>")


@pytest.mark.asyncio
async def test_without_the_database_a_shared_mailbox_and_an_open_account_get_their_mail(
    sent,
) -> None:
    pool = FakePool(error=OSError("down"))
    await _post(pool, to="info@balizero.com", cc=OPEN)

    [mail] = sent
    assert (mail["to"], mail["cc"], mail["subject"]) == ("info@balizero.com", [OPEN], "Subject")
