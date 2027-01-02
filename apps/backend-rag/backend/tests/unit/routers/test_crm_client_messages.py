"""The lead's message list, and sending from it: own mailbox, supervisor copied, still true."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from backend.app.routers import crm_client_drafts as drafts
from backend.app.routers import crm_client_messages as mod
from backend.app.setup.router_manifest import routers_for_group
from backend.services.crm.client_messages import (
    FACTS_SQL,
    OPERATIONS_LEAD_EMAIL,
    SETUP_DIRECTOR_EMAIL,
    SETUP_TEAM_EMAILS,
    SUPERVISORS,
    TAX_SUPERVISOR_EMAIL,
    message_key,
    supervisor_of,
)
from backend.services.integrations.zoho_oauth_service import OwnMailbox
from backend.tests.unit.routers.test_crm_client_drafts import (
    _FakeDraftsDB,
    _make_pool,
    connected_zoho,
)

LEAD = sorted(SETUP_TEAM_EMAILS - SUPERVISORS)[0]
OTHER = sorted(SETUP_TEAM_EMAILS - SUPERVISORS)[1]


def _now() -> datetime:
    """Read when a test runs: a whole shard takes longer than a claim stays fresh."""
    return datetime.now(timezone.utc)


def _user(email: str) -> dict[str, Any]:
    return {"email": email, "role": "Consultant", "user_id": "u-1", "auth_method": "jwt_cookie"}


def _facts(draft_id: int = 1, **over: Any) -> dict[str, Any]:
    return {
        "id": draft_id,
        "client_id": 101,
        "practice_id": 501,
        "channel": "whatsapp",
        "language": "en",
        "subject": None,
        "body": "old words",
        "dedup_marker": "[naga:draft-practice:501:sending_invoice]",
        "owner_team": "visa",
        "status": "pending_review",
        "created_by": "naga-ops-worker",
        "created_at": _now(),
        "updated_at": _now(),
        "client_name": "Anna Example",
        "client_email": "client101@example.test",
        "client_lead": None,
        "case_status": "sending_invoice",
        "payment_status": "unpaid",
        "case_lead": LEAD,
        "service": "C1 Tourism Visa",
        "category": "single_entry_visa",
        "invoice_number": "INV-1",
        "invoice_sent": True,
        "invoice_amount_idr": 2_300_000,
        "invoice_paid_idr": 0,
        "invoice_pph_idr": 0,
        "alert_status": None,
        "alert_deadline": None,
        "alert_current": None,
        **over,
    }


def _zoho(email: str = LEAD, state: str = "ready") -> MagicMock:
    service = connected_zoho(email, state)
    service.send_email = AsyncMock(return_value={"message_id": "z-1"})
    return service


async def _list(rows: list[dict[str, Any]], email: str, zoho: MagicMock | None = None) -> Any:
    conn = MagicMock()

    async def fetch(sql: str, *args: Any) -> list[dict[str, Any]]:
        if sql == FACTS_SQL:
            assert args == (None,)
            return rows
        return [{"email": e, "name": "Rio"} for e in (LEAD, OTHER, *SUPERVISORS)]

    conn.fetch = fetch
    with patch.object(mod, "_get_zoho_email_service", return_value=zoho or _zoho(email)):
        return await mod.list_client_messages(db_pool=_make_pool(conn), current_user=_user(email))


def test_the_list_is_mounted_with_the_drafts() -> None:
    for group in ("api", "rag"):
        assert "crm_client_messages" in {entry.name for entry in routers_for_group(group)}


@pytest.mark.asyncio
async def test_a_lead_sees_their_messages_written_from_today_facts() -> None:
    rows = [_facts(1), _facts(2, case_lead=OTHER), _facts(3, payment_status="paid")]
    out = await _list(rows, LEAD)
    assert [m.draft_id for m in out.messages] == [1]
    message = out.messages[0]
    assert message.lead_name == "Rio"
    assert (message.cc, message.kind, message.mine, message.state) == (
        SETUP_DIRECTOR_EMAIL,
        "invoice",
        True,
        "ready",
    )
    assert "Rp\u00a02.300.000" in message.body and message.body.endswith("Rio\nBali Zero")
    assert out.mailbox == "ready"


@pytest.mark.asyncio
async def test_the_supervisor_sees_the_team_with_their_own_first() -> None:
    rows = [_facts(1), _facts(2, case_lead=SETUP_DIRECTOR_EMAIL)]
    out = await _list(rows, SETUP_DIRECTOR_EMAIL)
    assert [(m.draft_id, m.mine, m.cc) for m in out.messages] == [
        (2, True, OPERATIONS_LEAD_EMAIL),
        (1, False, OPERATIONS_LEAD_EMAIL),
    ]
    assert (await _list(rows, TAX_SUPERVISOR_EMAIL)).messages == []


@pytest.mark.asyncio
async def test_a_send_that_may_have_left_asks_to_check_even_when_the_reason_is_gone() -> None:
    old = _now() - timedelta(minutes=9)
    rows = [
        _facts(1, status="needs_reconciliation", payment_status="paid"),
        _facts(2, status="approved_sending", updated_at=old),
    ]
    out = await _list(rows, LEAD)
    assert [(m.draft_id, m.state) for m in out.messages] == [(1, "check"), (2, "check")]


@pytest.mark.asyncio
async def test_a_message_on_its_way_is_listed_as_such_with_nothing_to_send_it_again() -> None:
    leaving = {"status": "approved_sending", "subject": "As sent", "body": "The words that leave."}
    rows = [_facts(1, **leaving), _facts(2, **leaving, payment_status="paid")]
    out = await _list(rows, LEAD)
    assert [(m.draft_id, m.kind) for m in out.messages] == [(1, "invoice"), (2, None)]
    for message in out.messages:
        assert (message.state, message.facts) == ("sending", "")
        assert (message.subject, message.body) == ("As sent", "The words that leave.")
    assert (await _list(rows, OTHER)).messages == []


@pytest.mark.asyncio
async def test_the_list_says_the_state_of_the_person_own_mailbox() -> None:
    zoho = _zoho(LEAD, "other")
    assert (await _list([], LEAD, zoho)).mailbox == "other"
    zoho.oauth_service.own_mailbox_state.assert_awaited_once_with("u-1", LEAD)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["pending_review", "send_failed", "needs_reconciliation"])
@pytest.mark.parametrize(
    "saved",
    ["still open: Rp 2.300.000", "two million three hundred thousand rupiah", "C1 for Anna"],
)
async def test_saved_words_are_never_shown_to_be_sent(status: str, saved: str) -> None:
    """They were right when they were saved, and nothing in them says whether they still are."""
    row = _facts(1, status=status, subject=saved, body=saved, updated_at=_now() + timedelta(1))
    message = (await _list([row], LEAD)).messages[0]
    fresh = (await _list([_facts(1)], LEAD)).messages[0]
    assert (message.subject, message.body, message.facts) == (
        fresh.subject,
        fresh.body,
        fresh.facts,
    )


@pytest.mark.asyncio
async def test_a_send_to_settle_shows_what_may_have_left_and_has_no_key() -> None:
    row = _facts(1, status="needs_reconciliation", payment_status="paid", subject="Invoice INV-1")
    message = (await _list([row], LEAD)).messages[0]
    assert (message.subject, message.body, message.facts) == ("Invoice INV-1", "old words", "")


@pytest.mark.asyncio
async def test_a_client_account_never_reads_the_list() -> None:
    with pytest.raises(HTTPException) as refused:
        await mod.list_client_messages(
            db_pool=MagicMock(), current_user={"role": "client", "email": "c@example.test"}
        )
    assert refused.value.status_code == 403


# ── Sending from the list ────────────────────────────────────────────────────


def _read_by(email: str) -> str:
    """The key of the message of ``_facts()`` as the list hands it to this person."""
    return message_key(
        _facts(), "invoice", sender=email, copied=supervisor_of(email, tax_service=False)
    )


async def _send(
    email: str,
    zoho: MagicMock,
    *,
    facts: dict[str, Any] | None = None,
    body: str = "Dear Anna, the words I approved.",
    denied: bool = True,
    status: str = "pending_review",
    db: _FakeDraftsDB | None = None,
    facts_read: str | None = None,
    channel: str = "whatsapp",
    **payload: Any,
) -> tuple[Any, _FakeDraftsDB]:
    payload = {
        "by_email": True,
        "facts": _read_by(email) if facts_read is None else facts_read,
        **payload,
    }
    db = db or _FakeDraftsDB()
    db.staff = [LEAD, OTHER, *SUPERVISORS]
    pool = _make_pool(db)
    access = AsyncMock(side_effect=HTTPException(403, "no") if denied else None)
    with (
        patch.object(drafts, "verify_client_access", new=AsyncMock()),
        patch.object(drafts, "invalidate_cache", new=AsyncMock()),
        patch.object(drafts, "_get_zoho_email_service", return_value=zoho),
    ):
        draft = await drafts.create_client_draft(
            payload=drafts.ClientDraftCreate(
                channel=channel,
                subject="old subject",
                body="old words",
                dedup_marker="[naga:draft-practice:501:sending_invoice]",
                created_by="naga-ops-worker",
            ),
            client_id=101,
            db_pool=pool,
            current_user=_user(email),
        )
        db.drafts[draft.id]["status"] = status
        if facts != {}:
            db.facts[draft.id] = _facts(draft.id) if facts is None else {**facts, "id": draft.id}
        with patch.object(drafts, "verify_client_access", new=access):
            try:
                result = await drafts.approve_and_send_client_draft(
                    payload=drafts.ClientDraftApproveSendRequest(
                        subject="Invoice INV-1", body=body, **payload
                    ),
                    client_id=101,
                    draft_id=draft.id,
                    db_pool=pool,
                    current_user=_user(email),
                )
            except HTTPException as refused:
                return refused, db
    return result, db


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sender", "copied"),
    [(LEAD, SETUP_DIRECTOR_EMAIL), (SETUP_DIRECTOR_EMAIL, OPERATIONS_LEAD_EMAIL)],
)
async def test_the_lead_sends_from_their_mailbox_with_the_supervisor_copied(
    sender: str, copied: str
) -> None:
    zoho = _zoho(sender)
    result, db = await _send(sender, zoho)
    assert (result.status, result.channel) == ("sent", "email")
    zoho.send_email.assert_awaited_once_with(
        user_id="u-1",
        to=["client101@example.test"],
        subject="Invoice INV-1",
        content="Dear Anna, the words I approved.",
        cc=[copied],
        is_html=False,
        mailbox=OwnMailbox(email=sender, account_id="42", access_token="token"),
    )
    assert db.wa_outbox == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sender", "zoho", "over", "code", "detail"),
    [
        (LEAD, _zoho(LEAD, "other"), {}, 409, "mailbox_other"),
        (LEAD, _zoho(LEAD, "missing"), {}, 409, "mailbox_missing"),
        (LEAD, _zoho(LEAD), {"payment_status": "paid"}, 409, "reason_gone"),
        (LEAD, _zoho(LEAD), {"invoice_paid_idr": 300_000}, 409, "facts_changed"),
        (LEAD, _zoho(LEAD), {"client_email": "other@example.test"}, 409, "facts_changed"),
        (OTHER, _zoho(OTHER), {}, 403, "no"),
        (TAX_SUPERVISOR_EMAIL, _zoho(TAX_SUPERVISOR_EMAIL), {}, 403, "no"),
    ],
)
async def test_a_refused_send_leaves_the_message_waiting(
    sender: str, zoho: MagicMock, over: dict[str, Any], code: int, detail: str
) -> None:
    refused, db = await _send(sender, zoho, facts=_facts(**over))
    assert (refused.status_code, refused.detail) == (code, detail)
    zoho.send_email.assert_not_awaited()
    assert next(iter(db.drafts.values()))["status"] == "pending_review"


@pytest.mark.asyncio
async def test_a_mailbox_that_cannot_be_renewed_is_to_connect_again() -> None:
    zoho = _zoho(LEAD)
    zoho.oauth_service.own_mailbox.side_effect = ValueError("refused")
    refused, db = await _send(LEAD, zoho)
    assert (refused.status_code, refused.detail) == (409, "mailbox_missing")
    zoho.send_email.assert_not_awaited()
    assert next(iter(db.drafts.values()))["status"] == "pending_review"


@pytest.mark.asyncio
async def test_an_empty_document_list_is_not_sent() -> None:
    zoho = _zoho(LEAD)
    refused, _ = await _send(LEAD, zoho, body="we still need:\n\n- \n\nThank you")
    assert (refused.status_code, refused.detail) == (422, "message_incomplete")
    zoho.send_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_lost_answer_is_settled_by_the_person_without_a_second_send() -> None:
    zoho = _zoho(LEAD, "missing")
    result, _ = await _send(
        LEAD,
        zoho,
        facts=_facts(payment_status="paid"),
        status="needs_reconciliation",
        confirm_manual_sent=True,
    )
    assert result.status == "sent"
    zoho.send_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_retry_needs_a_reason_too() -> None:
    zoho = _zoho()
    refused, _ = await _send(
        LEAD,
        zoho,
        facts=_facts(payment_status="paid"),
        status="needs_reconciliation",
        force_retry_after_reconciliation=True,
    )
    assert (refused.status_code, refused.detail) == (409, "reason_gone")
    zoho.send_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_worker_held_up_while_the_draft_was_sent_again_does_not_send_it_twice() -> None:
    zoho, db = _zoho(), _FakeDraftsDB()

    def settled_and_resent(draft: dict[str, Any]) -> None:
        draft.update(status="approved_sending", attempt_token="another-worker")

    db.before_renewal = settled_and_resent
    refused, _ = await _send(LEAD, zoho, db=db)
    assert (refused.status_code, refused.detail) == (409, "draft_claim_superseded_verify_zoho_sent")
    zoho.send_email.assert_not_awaited()
    assert next(iter(db.drafts.values()))["attempt_token"] == "another-worker"


@pytest.mark.asyncio
async def test_a_send_that_takes_too_long_is_uncertain_not_failed() -> None:
    async def hangs(**_: Any) -> None:
        await asyncio.sleep(5)

    zoho = _zoho()
    zoho.send_email = AsyncMock(side_effect=hangs)
    with patch.object(drafts, "_DISPATCH_SECONDS", 0.01):
        refused, db = await _send(LEAD, zoho)
    assert refused.status_code == 502
    assert next(iter(db.drafts.values()))["status"] == "needs_reconciliation"


@pytest.mark.asyncio
async def test_a_whatsapp_draft_that_could_not_leave_by_email_stays_a_whatsapp_draft() -> None:
    """Else "I sent it on WhatsApp", pressed on an old page, would send it by email."""
    zoho = _zoho()
    zoho.oauth_service.own_mailbox_state = AsyncMock(side_effect=["ready", "missing"])
    refused, db = await _send(LEAD, zoho)
    draft = next(iter(db.drafts.values()))
    assert (refused.status_code, draft["status"], draft["channel"]) == (
        400,
        "send_failed",
        "whatsapp",
    )
    draft.update(channel="email")
    with (
        patch.object(drafts, "verify_client_access", new=AsyncMock()),
        patch.object(drafts, "_get_zoho_email_service", return_value=zoho),
        pytest.raises(HTTPException) as old_page,
    ):
        await drafts.approve_and_send_client_draft(
            payload=drafts.ClientDraftApproveSendRequest(confirm_manual_whatsapp=True),
            client_id=101,
            draft_id=draft["id"],
            db_pool=_make_pool(db),
            current_user=_user(LEAD),
        )
    assert old_page.value.detail == "channel_changed"
    zoho.send_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_what_the_list_shows_is_what_leaves() -> None:
    zoho = _zoho()
    shown = (await _list([_facts(1)], LEAD)).messages[0]
    result, _ = await _send(LEAD, zoho, body=shown.body, facts_read=shown.facts)
    assert result.status == "sent"
    sent = zoho.send_email.await_args.kwargs
    assert (sent["to"], sent["cc"], sent["content"]) == ([shown.to], [shown.cc], shown.body)


@pytest.mark.asyncio
@pytest.mark.parametrize("channel", ["email", "whatsapp"])
@pytest.mark.parametrize("retry", [False, True])
async def test_the_client_page_does_not_send_what_the_list_sends(channel: str, retry: bool) -> None:
    """It shows saved words: whatever they say, they are the words of another moment."""
    zoho, db = _zoho(), _FakeDraftsDB()
    refused, _ = await _send(
        LEAD,
        zoho,
        db=db,
        channel=channel,
        status="needs_reconciliation" if retry else "pending_review",
        by_email=False,
        facts_read="",
        force_retry_after_reconciliation=retry,
    )
    assert (refused.status_code, refused.detail) == (409, "send_from_messages")
    zoho.send_email.assert_not_awaited()
    assert db.wa_outbox == []


@pytest.mark.parametrize("missing", ["subject", "body", "facts"])
def test_send_from_the_list_carries_the_whole_message(missing: str) -> None:
    """Saved words never stand in for what the person read."""
    whole = {"subject": "Invoice INV-1", "body": "Dear Anna", "facts": "key"}
    assert drafts.ClientDraftApproveSendRequest(by_email=True, **whole)
    with pytest.raises(ValidationError, match="by_email needs"):
        drafts.ClientDraftApproveSendRequest(by_email=True, **{**whole, missing: None})
    with pytest.raises(ValidationError):
        drafts.ClientDraftApproveSendRequest(by_email=True)
    assert drafts.ClientDraftApproveSendRequest(by_email=True, confirm_manual_sent=True)


@pytest.mark.asyncio
async def test_an_internal_note_never_becomes_an_email() -> None:
    zoho = _zoho()
    refused, _ = await _send(LEAD, zoho, channel="note", facts={}, denied=False)
    assert (refused.status_code, refused.detail) == (409, "reason_gone")
    zoho.send_email.assert_not_awaited()


def test_today_is_the_day_in_bali() -> None:
    assert isinstance(drafts.bali_today(), date)
