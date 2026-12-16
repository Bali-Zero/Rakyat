"""The visa expiry alert names clients and their dates: it is written to company mailboxes only (synthetic data)."""

import logging
from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.services.compliance import visa_expiry_team_notifier as module

LEADER = "leader.one@balizero.com"
SECOND = "leader.two@balizero.com"
OUTSIDE = "someone@outside.test"
NOTICE = "No individual notification for"


def _row(client_id: int, assigned_to: str) -> dict[str, object]:
    return {
        "client_id": client_id,
        "client_name": f"Zz Client {client_id}",
        "client_email": None,
        "client_phone": None,
        "nationality": "Example",
        "assigned_to": assigned_to,
        "document_type": "kitas",
        "expiry_date": date(2026, 5, 1),
        "days_until_expiry": 21,
        "current_visa_type": None,
        "current_visa_sponsor": None,
        "passport_expiry": None,
    }


async def _run(caplog, *rows: dict[str, object]) -> tuple[dict, dict[str, str], list[str]]:
    """The result, the body sent to each recipient and the warnings of one run."""
    post = AsyncMock(return_value=MagicMock())
    client = MagicMock(post=post)
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    notifier = module.VisaExpiryTeamNotifier(MagicMock())
    notifier._get_expiring_documents = AsyncMock(return_value=list(rows))
    with (
        caplog.at_level(logging.INFO),
        patch.object(module, "raise_if_not_delivered"),
        patch.object(module.httpx, "AsyncClient", return_value=client),
    ):
        result = await notifier.check_and_notify()
    sent = [call.kwargs["json"] for call in post.await_args_list]
    bodies = {mail["to"]: mail["body"] for mail in sent}
    assert len(bodies) == len(sent)
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    return result, bodies, warnings


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "assigned_to", [OUTSIDE, "leader.one@balizero.com.outside.test", "Leader One", " "]
)
async def test_an_assignee_outside_the_company_gets_no_alert_and_the_log_says_so(
    caplog, assigned_to
):
    result, bodies, warnings = await _run(caplog, _row(900001, assigned_to))

    assert list(bodies) == [module.ADMIN_EMAIL]
    assert result == {"total_alerts": 1, "emails_sent": 1, "emails_failed": 0}
    assert len(warnings) == 1 and "900001" in warnings[0] and "1 client(s)" in warnings[0]
    assert "@" not in caplog.text.replace(module.ADMIN_EMAIL, "")
    assert "Zz Client 900001" in bodies[module.ADMIN_EMAIL]
    assert f"{NOTICE} 1 client:" in bodies[module.ADMIN_EMAIL]


@pytest.mark.asyncio
async def test_a_company_mailbox_gets_its_alert_as_before(caplog):
    result, bodies, warnings = await _run(caplog, _row(900001, LEADER), _row(900002, LEADER))

    assert list(bodies) == [LEADER, module.ADMIN_EMAIL]
    assert result == {"total_alerts": 2, "emails_sent": 2, "emails_failed": 0}
    assert "Zz Client 900001" in bodies[LEADER] and "Zz Client 900002" in bodies[LEADER]
    assert warnings == [] and NOTICE not in bodies[module.ADMIN_EMAIL]


@pytest.mark.asyncio
async def test_the_outside_part_of_a_list_is_left_out_and_the_colleague_is_still_alerted(caplog):
    _, bodies, warnings = await _run(caplog, _row(900001, f"{OUTSIDE}, {LEADER}"))

    assert list(bodies) == [LEADER, module.ADMIN_EMAIL]
    assert len(warnings) == 1 and "900001" in warnings[0] and OUTSIDE not in caplog.text
    assert NOTICE not in bodies[module.ADMIN_EMAIL]


@pytest.mark.asyncio
async def test_each_company_mailbox_of_a_list_gets_the_client_once(caplog):
    _, bodies, warnings = await _run(caplog, _row(900001, f"{LEADER}, {SECOND}, {LEADER}"))

    assert list(bodies) == [LEADER, SECOND, module.ADMIN_EMAIL]
    assert bodies[LEADER].count("Zz Client 900001") == 1
    assert warnings == []
