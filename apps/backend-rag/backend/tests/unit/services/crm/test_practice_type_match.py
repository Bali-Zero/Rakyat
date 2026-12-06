"""The terms a practice type answers to in a note (V8a): pure, no database."""

from __future__ import annotations

import pytest

from backend.services.crm.practice_type_match import (
    SUGGEST_ALIASES,
    SUGGEST_EXCLUDED,
    match_terms,
    normalise,
)


def test_terms_are_name_law_code_and_aliases() -> None:
    assert match_terms("visa_zz_one", "ZZ Service One", "D12") == ["zz service one", "d12"]
    assert match_terms("other_epo", "Exit Permit", None) == ["exit permit", "epo"]
    assert match_terms("tax_lkpm_yearly", "Yearly report", "T1") == ["yearly report", "t1", "lkpm"]
    assert match_terms("other_reset_molina", "Reset", None) == ["reset", "molina"]


def test_the_code_the_category_and_the_description_are_not_terms() -> None:
    assert match_terms("visa_zz_code", "Zz Name", None) == ["zz name"]


def test_terms_are_deduplicated_and_never_blank() -> None:
    assert match_terms("zz_dup", "D12", "d12") == ["d12"]
    assert match_terms("zz_blank", "  ", "") == []
    assert match_terms("other_epo", "EPO", None) == ["epo"]


def test_a_law_code_is_only_what_the_caller_passes() -> None:
    assert match_terms("zz_card_less", "Zz Card Less", None) == ["zz card less"]


@pytest.mark.parametrize("code", sorted(SUGGEST_EXCLUDED))
def test_excluded_codes_have_no_terms(code: str) -> None:
    assert match_terms(code, "Some Name", "D12") == []


def test_the_excluded_list_is_closed() -> None:
    assert SUGGEST_EXCLUDED == {"other_custom", "open_inquiry", "ext_d12"}
    assert set(SUGGEST_ALIASES) == {"other_epo", "tax_lkpm_yearly", "other_reset_molina"}


def test_normalisation_folds_case_accents_and_punctuation() -> None:
    assert normalise("  Café—D12,  (Zz)! ") == "cafe d12 zz"
    assert normalise("Zürich") == "zurich"
    assert normalise("D-12") == "d 12"
    assert normalise("a_b") == "a b"
    assert normalise(None) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("a\u034fb", "ab"),
        ("\u2109", "f"),
        ("\u216b", "xii"),
        ("x\u20ddy", "xy"),
        ("\u0130stanbul", "istanbul"),
    ],
)
def test_every_mark_is_dropped_and_compatibility_forms_fold_as_in_kita(
    raw: str, expected: str
) -> None:
    assert normalise(raw) == expected


@pytest.mark.parametrize(
    ("note", "hit"),
    [("d12", True), ("Visa D12, please", True), ("(D12)", True), ("d121", False), ("ad12", False)],
)
def test_a_term_matches_whole_words_only(note: str, hit: bool) -> None:
    assert (f" {normalise('D12')} " in f" {normalise(note)} ") is hit
