"""The one rule for who a practice's team e-mail may go to.

Every CRM sender used to fall back from ``assigned_to`` to ``created_by`` and
use the result as an e-mail address. For a practice created by the
auto-creation job the creator is the program name
(``system_auto_practice_creator``), not an address: sent as a recipient, a
copy or the advisor's name it would go out verbatim. This module is the
shared guard all five senders call before they address a team mail or copy
someone.
"""

import re
from collections.abc import Mapping
from typing import Any

# Local part: dot-separated pieces, an apostrophe included. Domain: two labels or more,
# each starting and ending with a letter or a digit.
_PIECE = r"[^@\s,;:<>()\[\]\\\".]+"
_LABEL = r"[^\W_](?:(?:[^\W_]|-)*[^\W_])?"
_ADDRESS_RE = re.compile(rf"{_PIECE}(?:\.{_PIECE})*@{_LABEL}(?:\.{_LABEL})+")


def is_email_address(value: object) -> bool:
    """True only when ``value`` is a string shaped like exactly one e-mail address.

    A program name is rejected, and so is anything that would split a copy
    list (a comma, a semicolon) or read as a display name plus address
    (whitespace, angle brackets, quotes).
    """
    return isinstance(value, str) and _ADDRESS_RE.fullmatch(value) is not None


def creator_address(practice_data: Mapping[str, Any]) -> str | None:
    """``created_by`` when it is an e-mail address, else None."""
    created_by = practice_data.get("created_by")
    return created_by if is_email_address(created_by) else None


def team_contact(practice_data: Mapping[str, Any]) -> str | None:
    """The team contact for a practice: the assignee when set, else the creator's address.

    A set assignee is returned unchanged (assignee validation is a separate,
    owner-level decision); a creator that is not an e-mail address is dropped.
    """
    assigned_to = practice_data.get("assigned_to")
    if assigned_to:
        return assigned_to
    return creator_address(practice_data)


def same_mailbox(left: object, right: object) -> bool:
    """True when both are the same address, whatever the case and the spaces around it."""
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    return left.strip().casefold() == right.strip().casefold()


def team_contact_other_than(practice_data: Mapping[str, Any], client_email: object) -> str | None:
    """The assignee, else the creator's address, skipping the one that is the client's own.

    This is the address the sender chooses. What the send endpoint adds or redirects is always
    a company mailbox, and a company mailbox is read by the staff, whoever the client row names.
    """
    for candidate in (practice_data.get("assigned_to"), creator_address(practice_data)):
        if candidate and not same_mailbox(candidate, client_email):
            return candidate
    return None
