"""Word-token matching for R1 test-data classification (defect be-crm-h44).

GUILT names must classify as R1_TEST_DATA only when a whole word of the name
is a marker; INNOCENCE names contain a marker as a substring of a word and must
fall through to R2-R5 like any ordinary name. None/missing/"" must not raise.
"""

from __future__ import annotations

import unicodedata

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
    assert compute_rule(_row(client_id=OWNER_CLIENT_ID, full_name=testy)) is Rule.SKIP_OWNER
    assert compute_rule(_row(full_name=testy, status="team_internal")) is Rule.SKIP_TEAM_INTERNAL
    assert compute_rule(_row(full_name=testy, status="archived")) is Rule.SKIP_ARCHIVED


@pytest.mark.parametrize(
    "full_name",
    [
        "test01 Example",
        "Demo2 Example",
        "01test Example",
        "QATest User",
        "TESTUser Example",
        "Example AUTOCHECKRun",
    ],
)
def test_digit_and_acronym_edges_make_a_whole_marker_token(full_name):
    assert compute_rule(_row(full_name=full_name)) is Rule.R1_TEST_DATA


@pytest.mark.parametrize(
    "full_name",
    [
        "NASA Contestabile",
        "ABC Demos",
        "ABC Testini",
        "Sim_ad038dcc",
        "qatest Example",
        "Room 12 Latest",
    ],
)
def test_edges_do_not_make_a_marker_out_of_a_longer_word(full_name):
    assert compute_rule(_row(full_name=full_name)) is Rule.R2_CLEAN


def test_new_token_boundaries():
    assert _name_word_tokens("QATest") == ["qa", "test"]
    assert _name_word_tokens("TESTUser") == ["test", "user"]
    assert _name_word_tokens("test01") == ["test", "01"]
    assert _name_word_tokens("01test") == ["01", "test"]
    assert _name_word_tokens("Sim_ad038dcc") == ["sim", "ad", "038", "dcc"]
    # all-lowercase fused text has no boundary: kept whole on purpose
    assert _name_word_tokens("qatest") == ["qatest"]


def test_decomposed_accents_give_the_same_rule_as_composed_ones():
    composed_demo = "D\u00e9mo Ltd"
    decomposed_demo = unicodedata.normalize("NFD", composed_demo)
    assert decomposed_demo != composed_demo
    assert compute_rule(_row(full_name=decomposed_demo)) is compute_rule(
        _row(full_name=composed_demo)
    )
    assert _name_word_tokens(decomposed_demo) == _name_word_tokens(composed_demo)


def test_decomposed_accent_does_not_cut_a_marker_out_of_an_accented_word():
    # "Demó" is not "demo"; written with a combining accent it must still not match
    composed = "Dem\u00f3 Example"
    decomposed = unicodedata.normalize("NFD", composed)
    assert decomposed != composed
    assert compute_rule(_row(full_name=composed)) is Rule.R2_CLEAN
    assert compute_rule(_row(full_name=decomposed)) is Rule.R2_CLEAN
    decomposed_teste = unicodedata.normalize("NFD", "Test\u00e9 Ruiz Example")
    assert compute_rule(_row(full_name=decomposed_teste)) is Rule.R2_CLEAN


def test_owner_with_a_test_looking_name_is_still_skipped_with_the_owner_member():
    assert Rule.SKIP_OWNER.value == "SKIP_owner"
    assert (
        compute_rule(_row(client_id=OWNER_CLIENT_ID, full_name="Demo01 Example")) is Rule.SKIP_OWNER
    )
