"""Unit tests of the pure helpers of the agent channel service. All values invented."""

from __future__ import annotations

import pytest

from backend.services.accounting import agent_channel_service
from backend.services.accounting.agent_channel_service import parse_team_emails, payment_status


def test_the_invoice_query_has_no_limit_the_cap_is_cut_in_python() -> None:
    # The totals must be exactly the sums of an uncapped list, so the SQL fetches every
    # invoice of the window and load_agent_channel cuts the list to CAP itself.
    assert "LIMIT" not in agent_channel_service.CHANNEL_INVOICES_SQL.upper()


@pytest.mark.parametrize("raw", [None, "", "   ", " , ,\n"])
def test_nothing_usable_is_an_empty_team(raw) -> None:
    assert parse_team_emails(raw) == frozenset()


def test_commas_whitespace_and_case_are_normalised() -> None:
    raw = " Team-A@Example.Test,team-b@example.test  TEAM-C@example.test\n,team-a@example.test, "
    assert parse_team_emails(raw) == frozenset(
        {"team-a@example.test", "team-b@example.test", "team-c@example.test"}
    )


@pytest.mark.parametrize(
    ("amount", "paid", "status"),
    [
        (100, 0, "unpaid"),
        (100, 40, "partial"),
        (100, 100, "paid"),
        (100, 150, "paid"),
        (0, 0, "unpaid"),
        # Outside the contract's partial window (0 < paid < amount): never "partial".
        (0, 1, "unpaid"),
        (-100, 50, "unpaid"),
        (100, -5, "unpaid"),
    ],
)
def test_payment_status(amount, paid, status) -> None:
    assert payment_status(amount, paid) == status


@pytest.mark.parametrize(
    ("amount", "paid", "recorded", "status"),
    [
        # settled on less: the accountant recorded the case as paid
        (100, 93, "paid", "paid"),
        # GUILT of an over-match: only a recorded "paid" settles a shortfall
        (100, 93, "partial", "partial"),
        (100, 93, None, "partial"),
        # INNOCENCE: a case marked paid with nothing received on the invoice is not touched
        (100, 0, "paid", "unpaid"),
        (100, 100, "unpaid", "paid"),
    ],
)
def test_payment_status_with_the_recorded_status(amount, paid, recorded, status) -> None:
    assert payment_status(amount, paid, recorded) == status
