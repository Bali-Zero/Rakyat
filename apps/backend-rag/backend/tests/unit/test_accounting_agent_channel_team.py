"""Unit tests of the pure helpers of the agent channel service. All values invented."""

from __future__ import annotations

import pytest

from backend.services.accounting.agent_channel_service import parse_team_emails, payment_status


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
