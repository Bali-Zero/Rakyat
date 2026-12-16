"""Unit tests for backend/services/notifications/practice_contact.py.

be-crm-h75e: one shared rule for the five CRM senders that fall back from
``assigned_to`` to ``created_by``. A creator that is not an e-mail address
(the program name ``system_auto_practice_creator`` of the auto-creation job)
must never be used as a recipient, a copy or the advisor's name.
"""

from __future__ import annotations

import pytest

from backend.services.notifications.practice_contact import (
    creator_address,
    is_email_address,
    team_contact,
)

ASSIGNEE = "advisor@example.test"
CREATOR = "creator@example.test"
PROGRAM = "system_auto_practice_creator"


# ── is_email_address truth table ────────────────────────────────────────────


@pytest.mark.parametrize(
    "value",
    [
        ASSIGNEE,
        "a@b.test",
        "first.last+tag@sub.example.test",
        "o'connor@example.test",
        "Synthetic.Person@EXAMPLE.test",
        "josé_1@my-example.co.test",
    ],
)
def test_is_email_address_accepts_plain_addresses(value: str) -> None:
    assert is_email_address(value) is True


@pytest.mark.parametrize(
    "value",
    [
        PROGRAM,
        "",
        None,
        42,
        "a@b",
        "a b@c.test",
        "a@b.test, c@d.test",
        "<a@b.test>",
        "a@@b.test",
        "a@b.test\n",
        "a@b.test\nBcc: c@d.test",
        'say "hi"@b.test',
        "a..b@example.test",
        ".a@example.test",
        "a.@example.test",
        "a@b..test",
        "a@.test",
        "a@-example.test",
        "a@example-.test",
    ],
)
def test_is_email_address_rejects_everything_else(value: object) -> None:
    assert is_email_address(value) is False


# ── creator_address ─────────────────────────────────────────────────────────


def test_creator_address_returns_a_valid_creator_unchanged() -> None:
    assert creator_address({"created_by": CREATOR}) == CREATOR


def test_creator_address_drops_the_program_name() -> None:
    assert creator_address({"created_by": PROGRAM}) is None


def test_creator_address_without_the_key_is_none() -> None:
    assert creator_address({}) is None


# ── team_contact ────────────────────────────────────────────────────────────


def test_assignee_wins_even_when_the_creator_is_an_address() -> None:
    assert team_contact({"assigned_to": ASSIGNEE, "created_by": CREATOR}) == ASSIGNEE


def test_assignee_wins_even_over_the_program_name() -> None:
    assert team_contact({"assigned_to": ASSIGNEE, "created_by": PROGRAM}) == ASSIGNEE


def test_blank_assignee_falls_to_a_valid_creator() -> None:
    assert team_contact({"assigned_to": "", "created_by": CREATOR}) == CREATOR
    assert team_contact({"assigned_to": None, "created_by": CREATOR}) == CREATOR


def test_program_name_creator_yields_no_contact() -> None:
    assert team_contact({"assigned_to": None, "created_by": PROGRAM}) is None


def test_no_assignee_and_no_creator_yields_no_contact() -> None:
    assert team_contact({}) is None
    assert team_contact({"assigned_to": None, "created_by": None}) is None


def test_a_valid_creator_is_returned_unchanged() -> None:
    practice_data = {"assigned_to": None, "created_by": CREATOR}
    assert team_contact(practice_data) == CREATOR
    # not a copy: the very same object, so downstream identity checks keep working
    assert team_contact(practice_data) is practice_data["created_by"]
