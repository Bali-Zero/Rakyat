"""The agent's marker leaves the client name once, and nothing else of the name changes."""

import pytest

from backend.services.hr.owner_cashout.repository import _without_marker


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("CLIENT (AGENT)", "CLIENT"),
        ("CLIENT (agent)", "CLIENT"),
        ("(AGENT) CLIENT", "CLIENT"),
        ("CLIENT (AGENT)(agent)", "CLIENT (agent)"),
        ("CLIENT  A (AGENT)", "CLIENT  A"),
        ("CLIENT A", "CLIENT A"),
    ],
)
def test_without_marker(name, expected):
    assert _without_marker(name, "(AGENT)") == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("CLIENT (AGENT)", "CLIENT"),
        ("CLIENT (AGENT )", "CLIENT"),
        ("CLIENT ( agent)", "CLIENT"),
        ("CLIENT AGENT", "CLIENT"),
        ("CLIENT (B) (AGENT)", "CLIENT (B)"),
        ("CLIENT (B)", "CLIENT (B)"),
    ],
)
def test_bare_marker_takes_its_parentheses(name, expected):
    assert _without_marker(name, "AGENT") == expected
