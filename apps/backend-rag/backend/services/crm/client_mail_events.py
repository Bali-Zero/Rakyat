"""Which event each of the client's two practice mails belongs to.

"Payment received" and "practice completed" are sent by practice_status_listener. A register will
send them one day; before that, its decisions are compared with what the listener did, event by
event (the event is the change's row in events_outbox). So their audit rows carry the event's number
and the hash of the request (``tagged``). A mail an event asks for and that gets no audit row leaves
a log line with the reason (``change_in_hand``): a help for a person, best effort. A missing line
proves nothing.

payload_cache holds the tag as a JSON string where the pool has the application's codec and as an
object where it has none: ``(payload_cache #>> '{}')::jsonb`` reads both.

Nothing here waits, reads or writes, and nothing here decides whether a mail is sent. An error raised
by one of the two log calls stays here: the audit row and the mail go on as without it.
"""

import asyncio
import contextlib
import contextvars
import hashlib
import html
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from backend.app.utils.log_safety import describe_error, id_for_log
from backend.app.utils.logging_utils import get_logger
from backend.services.notifications.email_branding import logo_header_html

logger = get_logger(__name__)

# By email_send_log type.
PAYMENT, COMPLETION = "payment_client", "completion_client"
# The team's payment mail too: "were the payment emails sent?" counts it (linked_with_emails).
_TAGGED = frozenset({PAYMENT, COMPLETION, "payment_team"})


@dataclass
class _Change:
    event_id: int | None
    unaudited: dict[str, str | None]  # the mails asked for with no audit row yet: why, once known


_CHANGE: contextvars.ContextVar[_Change | None] = contextvars.ContextVar(
    "practice_change", default=None
)


def mails_asked_by(data: Mapping[str, Any]) -> list[str]:
    """The client mails a change is about, sent or not. A start of a case already paid is about the
    payment mail too: a link may ask for it."""
    old_payment, new_payment = data.get("old_payment"), data.get("new_payment")
    old_status, new_status = data.get("old_status"), data.get("new_status")
    start = old_status == "sending_invoice" and new_status == "on_process"
    asked = []
    if new_payment == "paid" and (old_payment != "paid" or start):
        asked.append(PAYMENT)
    if new_status == "completed" and old_status != "completed":
        asked.append(COMPLETION)
    return asked


@contextlib.contextmanager
def change_in_hand(data: Mapping[str, Any]) -> Iterator[None]:
    """Around all that is done for one change: at its end, one line for each mail it asked for that
    has no audit row, or whose audit row was not confirmed."""
    event_id = data.get("_outbox_id")
    change = _Change(
        event_id if type(event_id) is int else None, dict.fromkeys(mails_asked_by(data))
    )
    token = _CHANGE.set(change)
    unexplained = "handler_failed"
    try:
        yield
    except asyncio.CancelledError:
        unexplained = "interrupted"
        raise
    finally:
        with contextlib.suppress(ValueError):  # a loop that shuts down closes it from elsewhere
            _CHANGE.reset(token)
        for mail, reason in change.unaudited.items():
            with contextlib.suppress(Exception, asyncio.CancelledError):  # the log's own
                logger.info(
                    "practice_changed: event=%s practice=%s no %s audit row known: %s",
                    id_for_log(change.event_id),
                    id_for_log(data.get("practice_id")),
                    mail,
                    reason or unexplained,
                )


def silent(reason: str, *mails: str) -> None:
    """Why the change in hand has no audit row for these mails (none named: all). The first
    reason stays."""
    change = _CHANGE.get()
    if change is not None:
        for mail in mails or tuple(change.unaudited):
            if mail in change.unaudited:
                change.unaudited[mail] = change.unaudited[mail] or reason


def audited(email_type: str) -> None:
    """The mail has its audit row."""
    change = _CHANGE.get()
    if change is not None:
        change.unaudited.pop(email_type, None)


def mail_request(
    to_email: str,
    subject: str,
    body: str,
    cc: str | None = None,
    bcc: str | None = None,
    include_logo: bool = False,
    prebuilt_html: bool = False,
) -> dict[str, Any]:
    """A mail as /api/notifications/send-email gets it, without its idempotency key."""
    if prebuilt_html:
        html_body = body
    else:
        # the body is plain text with names in it: escape once, then turn newlines to <br>
        html_body = html.escape(body, quote=False).replace("\n", "<br>")
        if include_logo:
            html_body = f"{logo_header_html()}{html_body}"
    request: dict[str, Any] = {"to": to_email, "subject": subject, "body": html_body}
    if cc:
        request["cc"] = cc
    if bcc:
        request["bcc"] = bcc
    return request


def tagged(
    email_type: str, *mail: Any, **options: Any
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The request of a mail (``mail`` and ``options`` as mail_request takes them) and what its audit
    row keeps in payload_cache: the event's number and the request's hash. None and None for a mail
    that is not one of the three. A request that cannot be prepared here is None and has no hash: the
    audit row is written all the same, and the sending prepares it again and fails where it always
    did."""
    change = _CHANGE.get()
    if email_type not in _TAGGED or change is None or change.event_id is None:
        return None, None
    try:
        request = mail_request(*mail, **options)
        digest = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    except Exception as exc:
        with contextlib.suppress(Exception, asyncio.CancelledError):  # the log's own
            logger.warning(
                "practice_changed: event=%s the request of its %s mail was not prepared: %s",
                id_for_log(change.event_id),
                email_type,
                describe_error(exc),
            )
        return None, {"event_id": change.event_id}
    return request, {"event_id": change.event_id, "request_sha256": digest}
