"""The agreed baseline of a target is a fixed number: the live recount informs, never stops or pays."""

import pytest

from backend.app.services.hr.impact_live import drift
from backend.app.services.hr.impact_rules import TARGETS, calculate

UNIT = 50_000


def read(key, before, base_n, after, n, target):
    return calculate(
        key, {"base_n": base_n, "before": before, "n": n, "after": after}, UNIT, target
    )


@pytest.mark.parametrize(
    ("before", "base_n"), [(1, 103), (1, 102), (0, 103), (2, 104)], ids=lambda v: str(v)
)
def test_invitations_pay_the_same_whatever_the_recount_reads(before, base_n):
    agreed = (97, 5000)
    assert read("invitations", before, base_n, 50, 100, agreed) == read(
        "invitations", 1, 103, 50, 100, agreed
    )
    assert read("invitations", before, base_n, 49, 100, agreed)[0] == 0
    assert read("invitations", before, base_n, 50, 100, agreed)[0] > 0


def test_completion_55_of_65_and_passports_1_of_26_do_not_stop():
    assert read("completion", 55, 65, 89, 100, (8462, 9000))[0] == 0
    assert read("completion", 55, 65, 90, 100, (8462, 9000))[0] > 0
    goals = (0, 7000, 9000)
    assert read("passports", 1, 26, 95, 100, goals) == read("passports", 0, 26, 95, 100, goals)
    assert read("passports", 1, 26, 95, 100, goals)[0] > 0


def test_a_measure_without_an_agreed_target_still_asks_for_one():
    from backend.app.services.hr.impact_rules import EvidenceError

    for key in TARGETS:
        with pytest.raises(EvidenceError):
            read(key, 1, 103, 6, 100, None)


def test_thedrift_note_shows_both_figures_and_is_silent_when_nothing_moved():
    same = {"base_n": 103, "before": 1}
    assert drift((97, 5000), "invitations", same) == ""
    note = drift((97, 5000), "invitations", {"base_n": 102, "before": 1})
    assert "1 of 102" in note and "0.98%" in note and "0.97%" in note and "fixed" in note
    assert drift(None, "invitations", same) == ""
    assert drift((97, 5000), "speed", {"base_n": 102, "before": 5}) == ""
    assert drift((97, 5000), "invitations", {"base_n": 0, "before": 0}) == ""
