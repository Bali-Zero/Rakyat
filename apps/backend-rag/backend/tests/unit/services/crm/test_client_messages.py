"""Who sends a waiting message, who is copied, when it is still true, and what it says."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from backend.services.crm import client_messages as mod

ADIT = mod.SETUP_DIRECTOR_EMAIL
ANGEL = mod.TAX_SUPERVISOR_EMAIL
SUBHI = mod.OPERATIONS_LEAD_EMAIL
SETUP_LEAD = sorted(mod.SETUP_TEAM_EMAILS - mod.SUPERVISORS)[0]
TAX_LEAD = sorted(mod.TAX_TEAM_EMAILS - mod.SUPERVISORS)[0]
STAFF = frozenset({ADIT, ANGEL, SUBHI, SETUP_LEAD, TAX_LEAD})
TODAY = date(2026, 12, 29)


def _row(**over: Any) -> dict[str, Any]:
    return {
        "dedup_marker": "[naga:draft-practice:501:sending_invoice]",
        "case_status": "sending_invoice",
        "payment_status": "unpaid",
        "invoice_sent": True,
        "invoice_number": "INV-1",
        "invoice_due_idr": 2_300_000,
        "alert_status": None,
        "alert_deadline": None,
        "client_name": "ANNA EXAMPLE",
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
        ({"invoice_due_idr": 0}, None),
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
