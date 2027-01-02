"""Who sends a waiting message, who is copied, when it is still true, and what it says."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any
from unittest.mock import AsyncMock

import pytest

from backend.services.crm import client_messages as mod
from backend.services.crm.stay_dates import StayDate

ADIT = mod.SETUP_DIRECTOR_EMAIL
ANGEL = mod.TAX_SUPERVISOR_EMAIL
SUBHI = mod.OPERATIONS_LEAD_EMAIL
SETUP_LEAD = sorted(mod.SETUP_TEAM_EMAILS - mod.SUPERVISORS)[0]
TAX_LEAD = sorted(mod.TAX_TEAM_EMAILS - mod.SUPERVISORS)[0]
STAFF = frozenset({ADIT, ANGEL, SUBHI, SETUP_LEAD, TAX_LEAD})
TODAY = date(2026, 12, 29)


def _row(**over: Any) -> dict[str, Any]:
    return {
        "id": 1,
        "language": "en",
        "dedup_marker": "[naga:draft-practice:501:sending_invoice]",
        "case_status": "sending_invoice",
        "payment_status": "unpaid",
        "invoice_sent": True,
        "invoice_number": "INV-1",
        "invoice_amount_idr": 2_300_000,
        "invoice_paid_idr": 0,
        "invoice_pph_idr": 0,
        "alert_status": None,
        "alert_deadline": None,
        "alert_current": True,
        "client_name": "ANNA EXAMPLE",
        "client_email": "client101@example.test",
        "service": "C1 Tourism Visa",
        **over,
    }


@pytest.mark.parametrize(
    ("sender", "tax", "copied"),
    [
        (SETUP_LEAD, False, ADIT),
        # The person's own team decides, whatever the service.
        (SETUP_LEAD, True, ADIT),
        (TAX_LEAD, True, ANGEL),
        (TAX_LEAD, False, ANGEL),
        (ADIT, False, SUBHI),
        (ANGEL, True, SUBHI),
        # Outside both teams the service decides.
        ("someone@example.test", True, ANGEL),
        ("someone@example.test", False, ADIT),
    ],
)
def test_who_is_copied(sender: str, tax: bool, copied: str) -> None:
    assert mod.supervisor_of(sender.upper(), tax_service=tax) == copied


def test_tax_services_are_told_by_category_then_by_team() -> None:
    assert mod.is_tax_service("tax_monthly_bundled", "visa")
    assert not mod.is_tax_service("kitas", "tax")
    assert mod.is_tax_service(None, "Tax")
    assert not mod.is_tax_service(None, None)


@pytest.mark.parametrize(
    ("case_lead", "client_lead", "tax", "lead"),
    [
        (SETUP_LEAD, TAX_LEAD, False, SETUP_LEAD),
        (None, TAX_LEAD, True, TAX_LEAD),
        (None, None, True, ANGEL),
        (None, None, False, ADIT),
        # Somebody who left: the supervisor, not the client's own contact.
        ("gone@example.test", TAX_LEAD, False, ADIT),
    ],
)
def test_who_leads(case_lead: Any, client_lead: Any, tax: bool, lead: str) -> None:
    assert mod.lead_of(case_lead, client_lead, tax_service=tax, active_staff=STAFF) == lead


def test_only_the_lead_and_their_supervisor_may_send() -> None:
    assert mod.may_send_for(SETUP_LEAD, SETUP_LEAD, tax_service=False)
    assert mod.may_send_for(ADIT, SETUP_LEAD, tax_service=False)
    assert mod.may_send_for(ANGEL, TAX_LEAD, tax_service=True)
    assert not mod.may_send_for(ANGEL, SETUP_LEAD, tax_service=False)
    assert not mod.may_send_for(TAX_LEAD, SETUP_LEAD, tax_service=False)
    assert not mod.may_send_for("", "", tax_service=False)


@pytest.mark.parametrize(
    ("over", "kind"),
    [
        ({}, "invoice"),
        ({"payment_status": "partial"}, "invoice"),
        ({"payment_status": "paid"}, None),
        ({"invoice_sent": False}, None),
        ({"invoice_paid_idr": 2_300_000}, None),
        ({"invoice_amount_idr": None}, None),
        ({"invoice_number": None}, None),
        ({"case_status": "completed"}, None),
        ({"case_status": None}, None),
        (
            {"dedup_marker": "[naga:draft-practice:501:on_process]", "case_status": "on_process"},
            "progress",
        ),
        (
            {"dedup_marker": "[naga:draft-practice:501:inquiry]", "case_status": "inquiry"},
            "inquiry",
        ),
        (
            {
                "dedup_marker": "[naga:draft-practice:501:waiting_documents]",
                "case_status": "waiting_documents",
            },
            "documents",
        ),
        ({"dedup_marker": "[naga:draft-practice:501:completed]", "case_status": "completed"}, None),
        ({"dedup_marker": "[naga:wave2a-smoke]"}, None),
        ({"dedup_marker": None}, None),
    ],
)
def test_a_case_message_lives_as_long_as_its_reason(over: dict[str, Any], kind: str | None) -> None:
    assert mod.kind_now(_row(**over), TODAY) == kind


@pytest.mark.parametrize(
    ("status", "deadline", "kind"),
    [
        ("pending", date(2026, 12, 29), "expiry"),
        ("pending", date(2026, 12, 28), None),
        ("expired", date(2027, 1, 18), None),
        ("pending", None, None),
        (None, None, None),
    ],
)
def test_an_expiry_message_needs_a_date_still_ahead(
    status: str | None, deadline: date | None, kind: str | None
) -> None:
    marker = "[naga:draft-compliance:alert_visa_expiry_12_20270118]"
    row = _row(dedup_marker=marker, alert_status=status, alert_deadline=deadline)
    assert mod.kind_now(row, TODAY) == kind


@pytest.mark.parametrize("current", [False, None])
def test_a_renewed_visa_silences_the_alert_written_before(current: bool | None) -> None:
    row = _row(
        dedup_marker="[naga:draft-compliance:alert_visa_expiry_12_20270118]",
        alert_status="pending",
        alert_deadline=date(2027, 1, 18),
        alert_current=current,
    )
    assert mod.kind_now(row, TODAY) is None


def test_the_facts_are_only_this_client_s() -> None:
    assert "p.client_id = d.client_id" in mod.FACTS_SQL
    # A case billed to somebody else: the latest invoice of this client, not simply the latest.
    assert "WHERE i.practice_id = p.id AND i.client_id = d.client_id" in mod.FACTS_SQL
    assert "ca.client_id = d.client_id" in mod.FACTS_SQL


def _ends(days: int) -> StayDate:
    return StayDate("known", TODAY + timedelta(days=days), "KITAS")


async def _read(
    monkeypatch: pytest.MonkeyPatch,
    rows: list[dict[str, Any]],
    stays: dict[int, StayDate],
    open_cases: dict[int, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], AsyncMock, AsyncMock, AsyncMock]:
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=rows)
    fetch_stays = AsyncMock(return_value=stays)
    fetch_cases = AsyncMock(return_value=open_cases or {})
    monkeypatch.setattr(mod, "fetch_stay_dates", fetch_stays)
    monkeypatch.setattr(mod, "fetch_open_cases", fetch_cases)
    facts = await mod.read_facts(conn, 7, today=TODAY)
    return facts, conn.fetch, fetch_stays, fetch_cases


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stay", "open_cases", "end_in", "current"),
    [
        (_ends(30), {}, 30, True),
        (_ends(0), {}, 0, True),
        (_ends(90), {}, 90, True),
        (_ends(91), {}, 91, False),
        (_ends(30), {101: {"id": 5}}, 30, False),
        (StayDate("renewed", None, "KITAS", old_date=TODAY), {}, None, False),
        (StayDate("closed"), {}, None, False),
        (None, {}, None, False),
    ],
    ids=["30 days", "today", "90 days", "91 days", "case under way", "renewed", "closed", "none"],
)
async def test_an_alert_message_carries_the_true_end_of_the_stay(
    monkeypatch: pytest.MonkeyPatch,
    stay: StayDate | None,
    open_cases: dict[int, dict[str, Any]],
    end_in: int | None,
    current: bool,
) -> None:
    # The day stored with the alert is wrong on purpose: it must not survive.
    row = {"id": 7, "client_id": 101, "alert_deadline": TODAY + timedelta(days=45)}
    facts, fetch, fetch_stays, _ = await _read(
        monkeypatch, [row], {101: stay} if stay else {}, open_cases
    )
    end = None if end_in is None else TODAY + timedelta(days=end_in)
    assert facts == [{**row, "alert_deadline": end, "alert_current": current}]
    fetch.assert_awaited_once_with(mod.FACTS_SQL, 7)
    assert fetch_stays.await_args.args[1] == [101]
    assert fetch_stays.await_args.kwargs == {"today": TODAY}


@pytest.mark.asyncio
async def test_a_row_without_an_alert_gets_no_date_from_the_stay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        {"id": 7, "client_id": 101, "alert_deadline": TODAY},
        {"id": 8, "client_id": 101, "alert_deadline": None},
    ]
    facts, _, _, _ = await _read(monkeypatch, rows, {101: _ends(30)})
    assert [(f["alert_deadline"], f["alert_current"]) for f in facts] == [
        (TODAY + timedelta(days=30), True),
        (None, False),
    ]


@pytest.mark.asyncio
async def test_no_stay_is_read_when_no_message_has_an_alert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [{"id": 7, "client_id": 101, "alert_deadline": None}]
    facts, _, fetch_stays, fetch_cases = await _read(monkeypatch, rows, {})
    assert [(f["alert_deadline"], f["alert_current"]) for f in facts] == [(None, False)]
    fetch_stays.assert_not_awaited()
    fetch_cases.assert_not_awaited()


@pytest.mark.parametrize(
    ("paid", "pph", "due"),
    [
        (0, 200_000, 9_800_000),  # the TOTAL DUE printed on the invoice
        (1_000_000, 200_000, 8_800_000),
        (1_000_000, 0, 9_000_000),
        (0, None, 10_000_000),
    ],
)
def test_what_is_still_open_is_what_the_client_transfers(paid: int, pph: Any, due: int) -> None:
    row = _row(invoice_amount_idr=10_000_000, invoice_paid_idr=paid, invoice_pph_idr=pph)
    assert mod.invoice_due(row) == due
    figure = f"{due:,}".replace(",", ".")
    assert f"Rp\u00a0{figure}" in mod.write_message("invoice", "en", row, "Rio")[1]


@pytest.mark.parametrize(
    ("marker", "automatic"),
    [
        ("[naga:draft-practice:501:sending_invoice]", True),
        ("[naga:draft-compliance:alert_visa_expiry_12_20270118]", True),
        ("[naga:draft-practice:501:completed]", False),
        ("[team:my-note]", False),
        (None, False),
    ],
)
def test_only_a_message_with_a_reason_can_lose_it(marker: str | None, automatic: bool) -> None:
    assert mod.is_automatic(marker) is automatic


def _key(
    kind: Any = "invoice", *, sender: str = SETUP_LEAD, copied: str = ADIT, **over: Any
) -> str:
    return mod.message_key(_row(**over), kind, sender=sender, copied=copied)


@pytest.mark.parametrize(
    "changed",
    [
        {"id": 2},
        {"client_email": "other@example.test"},
        {"client_name": "Someone Else"},
        {"service": "D12"},
        {"language": "it"},
        {"invoice_number": "INV-2"},
        {"invoice_paid_idr": 300_000},
        {"invoice_pph_idr": 46_000},
        {"sender": ADIT},
        {"copied": SUBHI},
        {"kind": "progress"},
    ],
)
def test_the_key_changes_with_everything_the_lead_reads(changed: dict[str, Any]) -> None:
    assert _key() == _key()
    assert _key(**changed) != _key()


def test_the_key_of_a_visa_message_follows_its_date_and_not_an_invoice() -> None:
    january = _key("expiry", alert_deadline=date(2027, 1, 18))
    assert january != _key("expiry", alert_deadline=date(2027, 5, 2))
    assert january == _key("expiry", alert_deadline=date(2027, 1, 18), invoice_paid_idr=300_000)


@pytest.mark.parametrize("language", ["en", "it", "id"])
@pytest.mark.parametrize("kind", ["invoice", "documents", "progress", "inquiry", "expiry"])
def test_every_message_names_the_client_and_is_signed(kind: Any, language: str) -> None:
    row = _row(alert_deadline=date(2027, 1, 18))
    subject, body = mod.write_message(kind, language, row, "Rio")
    assert "Anna Example," in body.splitlines()[0]
    assert body.endswith("\nRio\nBali Zero")
    assert "{" not in subject + body
    assert mod.has_blank_item(body) is (kind == "documents")


def test_the_invoice_message_carries_the_real_figures() -> None:
    subject, body = mod.write_message("invoice", "it", _row(), "Rio")
    assert subject == "Fattura INV-1: C1 Tourism Visa"
    assert "Rp\u00a02.300.000" in body


def test_a_case_without_a_named_service_never_says_custom() -> None:
    subject, body = mod.write_message("progress", "en", _row(service="Custom"), "Rio")
    assert "Custom" not in subject + body
    assert "your case with Bali Zero" in body


def test_an_unknown_language_reads_in_english() -> None:
    assert mod.write_message("progress", "fr", _row(), "Rio")[1].startswith("Dear ")


def test_a_filled_list_is_complete() -> None:
    assert not mod.has_blank_item("we still need:\n\n- passport scan\n\nThank you")
    assert mod.has_blank_item("we still need:\n\n- passport scan\n-  \n\nThank you")
