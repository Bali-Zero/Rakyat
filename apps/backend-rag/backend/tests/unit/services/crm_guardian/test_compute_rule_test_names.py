"""Word-token matching for R1 test-data classification (defect be-crm-h44).

GUILT names must classify as R1_TEST_DATA only when a whole word of the name
is a marker; INNOCENCE names contain a marker as a substring of a word and must
fall through to R2-R5 like any ordinary name. None/missing/"" must not raise.
"""

from __future__ import annotations

import pytest

from backend.services.crm_guardian.base import (
    OWNER_CLIENT_ID,
    Rule,
    _name_word_tokens,
    compute_rule,
)


def _row(client_id: int = 100, full_name: str | None = "Client Testaverde Example", **overrides):
    row = {
        "client_id": client_id,
        "full_name": full_name,
        "status": "active",
        "has_canonical": True,
        "n_satellites": 0,
    }
    row.update(overrides)
    return row


GUILT_NAMES = [
    "TestUser Sim_ab12cd34",
    "test client",
    "DEMO Company",
    "Autocheck 2026",
    "qa-test-01",
    "Client (TEST)",
    "Müller TEST",
    "ÜberTest Example",
    "demo – Ünïcode Example",
]

INNOCENCE_NAMES = [
    "Maria Testaverde Example",
    "Paolo Contestabile Example",
    "Demosthenes Example",
    "Celeste Example",
    "Latest Example",
    "Testé Ruiz Example",
    "Josètest Example",
    "Démo Ltd Example",
    "Müller Example",
    "Contestàbile Example",
]


def test_name_word_tokens_unicode_aware():
    assert _name_word_tokens("Testé Ruiz") == ["testé", "ruiz"]
    assert _name_word_tokens("TestUser") == ["test", "user"]
    assert _name_word_tokens("DémoLtd") == ["démo", "ltd"]
    assert _name_word_tokens("ÜberTest") == ["über", "test"]


@pytest.mark.parametrize("full_name", GUILT_NAMES)
def test_guilt_names_classify_as_r1_test_data(full_name):
    assert compute_rule(_row(full_name=full_name)) is Rule.R1_TEST_DATA


@pytest.mark.parametrize("full_name", INNOCENCE_NAMES)
def test_innocence_names_with_marker_substring_fall_through_to_r2(full_name):
    assert compute_rule(_row(full_name=full_name)) is Rule.R2_CLEAN


def test_innocence_can_still_merge_r3():
    assert (
        compute_rule(_row(full_name="Paolo Contestabile Example", n_satellites=2)) is Rule.R3_MERGE
    )


@pytest.mark.parametrize(
    "full_name,overrides,expected",
    [
        (None, {"has_canonical": False, "n_satellites": 0}, Rule.R5_PROVISION_ONLY),
        (None, {"has_canonical": False, "n_satellites": 1}, Rule.R4_PROVISION_CONSOLIDATE),
        ("", {"has_canonical": False, "n_satellites": 0}, Rule.R5_PROVISION_ONLY),
        ("", {"has_canonical": True, "n_satellites": 1}, Rule.R3_MERGE),
        (
            "Client Testaverde Example",
            {"has_canonical": False, "n_satellites": 0},
            Rule.R5_PROVISION_ONLY,
        ),
    ],
)
def test_none_empty_and_missing_names_fall_through_without_raising(full_name, overrides, expected):
    row = _row(full_name=full_name, **overrides)
    if full_name is None:
        # Explicitly exercise the "key present, value None" crash shape too.
        assert compute_rule(row) is expected
        row_missing = {k: v for k, v in row.items() if k != "full_name"}
        assert compute_rule(row_missing) is expected
    else:
        assert compute_rule(row) is expected


def test_earlier_rules_win_over_test_name_marker():
    testy = "test client"

    assert (
        compute_rule(_row(full_name=testy), exceptions={("client", "100")}) is Rule.SKIP_EXCEPTION
    )
    assert compute_rule(_row(client_id=OWNER_CLIENT_ID, full_name=testy)) is Rule.SKIP_ANTONELLO
    assert compute_rule(_row(full_name=testy, status="team_internal")) is Rule.SKIP_TEAM_INTERNAL
    assert compute_rule(_row(full_name=testy, status="archived")) is Rule.SKIP_ARCHIVED
