"""The lead's message list, and sending from it: own mailbox, supervisor copied, still true."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from backend.app.routers import crm_client_drafts as drafts
from backend.app.routers import crm_client_messages as mod
from backend.app.setup.router_manifest import routers_for_group
from backend.services.crm.client_messages import (
    OPERATIONS_LEAD_EMAIL,
    SETUP_DIRECTOR_EMAIL,
    SETUP_TEAM_EMAILS,
    SUPERVISORS,
    TAX_SUPERVISOR_EMAIL,
)
from backend.tests.unit.routers.test_crm_client_drafts import _FakeDraftsDB, _make_pool

LEAD = sorted(SETUP_TEAM_EMAILS - SUPERVISORS)[0]
OTHER = sorted(SETUP_TEAM_EMAILS - SUPERVISORS)[1]
NOW = datetime.now(timezone.utc)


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
        "created_at": NOW,
        "updated_at": NOW,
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
        "invoice_due_idr": 2_300_000,
        "alert_status": None,
        "alert_deadline": None,
        **over,
    }


def _zoho(email: str | None, *, days_old: int = 0) -> MagicMock:
    service = MagicMock()
    service.send_email = AsyncMock(return_value={"message_id": "z-1"})
    service.oauth_service.get_connection_status = AsyncMock(
        return_value={
            "connected": email is not None,
            "email": email,
            "expires_at": (NOW - timedelta(days=days_old)).isoformat(),
        }
    )
    service.oauth_service.get_valid_token = AsyncMock(return_value="token")
    service.oauth_service.can_connect = MagicMock(return_value=True)
    return service


async def _list(rows: list[dict[str, Any]], email: str, zoho: MagicMock | None = None) -> Any:
    conn = MagicMock()

    async def fetch(sql: str, *args: Any) -> list[dict[str, Any]]:
        if sql == mod.FACTS_SQL:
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
async def test_words_a_person_changed_are_kept() -> None:
    rows = [_facts(1, subject="Mine", body="my words", updated_at=NOW + timedelta(seconds=1))]
    message = (await _list(rows, LEAD)).messages[0]
    assert (message.subject, message.body) == ("Mine", "my words")


@pytest.mark.asyncio
async def test_a_send_that_may_have_left_asks_to_check_even_when_the_reason_is_gone() -> None:
    old = NOW - timedelta(minutes=9)
    rows = [
        _facts(1, status="needs_reconciliation", payment_status="paid"),
        _facts(2, status="approved_sending", updated_at=old),
        _facts(3, status="approved_sending"),
    ]
    out = await _list(rows, LEAD)
    assert [(m.draft_id, m.state) for m in out.messages] == [(1, "check"), (2, "check")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("zoho", "state"),
    [
        (_zoho(None), "missing"),
        (_zoho(LEAD, days_old=200), "missing"),
        (_zoho("zero@balizero.com"), "other"),
    ],
)
async def test_the_mailbox_state(zoho: MagicMock, state: str) -> None:
    assert (await _list([], LEAD, zoho)).mailbox == state


@pytest.mark.asyncio
async def test_a_client_account_never_reads_the_list() -> None:
    with pytest.raises(HTTPException) as refused:
        await mod.list_client_messages(
            db_pool=MagicMock(), current_user={"role": "client", "email": "c@example.test"}
        )
    assert refused.value.status_code == 403


# ── Sending from the list ────────────────────────────────────────────────────


async def _send(
    email: str,
    zoho: MagicMock,
    *,
    facts: dict[str, Any] | None = None,
    body: str = "Dear Anna, the words I approved.",
    denied: bool = True,
    status: str = "pending_review",
    **payload: Any,
) -> tuple[Any, _FakeDraftsDB]:
    db = _FakeDraftsDB()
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
                channel="whatsapp", body="old words", created_by="naga-ops-worker"
            ),
            client_id=101,
            db_pool=pool,
            current_user=_user(email),
        )
        db.drafts[draft.id]["status"] = status
        db.facts[draft.id] = _facts(draft.id) if facts is None else {**facts, "id": draft.id}
        with patch.object(drafts, "verify_client_access", new=access):
            try:
                result = await drafts.approve_and_send_client_draft(
                    payload=drafts.ClientDraftApproveSendRequest(
                        by_email=True, subject="Invoice INV-1", body=body, **payload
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
    )
    assert db.wa_outbox == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("sender", "zoho", "over", "code", "detail"),
    [
        (LEAD, _zoho("zero@balizero.com"), {}, 409, "mailbox_other"),
        (LEAD, _zoho(None), {}, 409, "mailbox_missing"),
        (LEAD, _zoho(LEAD), {"payment_status": "paid"}, 409, "reason_gone"),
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
    zoho.oauth_service.get_valid_token.side_effect = ValueError("refused")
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
    zoho = _zoho(None)
    result, _ = await _send(
        LEAD,
        zoho,
        facts=_facts(payment_status="paid"),
        status="needs_reconciliation",
        confirm_manual_sent=True,
    )
    assert result.status == "sent"
    zoho.send_email.assert_not_awaited()


def test_today_is_the_day_in_bali() -> None:
    assert isinstance(drafts.bali_today(), date)
