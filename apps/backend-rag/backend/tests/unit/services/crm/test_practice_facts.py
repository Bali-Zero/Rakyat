"""The pure rule that builds the visa facts of a practice summary: contract 2.b and 2.c.

No database, no settings, no app: visa_facts takes the aliased columns of the first statement.
"""

import json

import pytest

from backend.services.crm.practice_summary import visa_facts

FACT_KEYS = {"code", "stage", "stay", "entry", "sponsor", "usual_time", "allowed", "not_allowed"}
STAY_KEYS = {"initial_days", "options", "extendable", "max_total_days", "max_total_months"}


def row(**over):
    base = {
        "card_active": True,
        "card_stage": "new",
        "vt_code": "ZZ1",
        "vt_status": "VERIFIED",
        "vt_superseded_by": None,
        "vt_ended": False,
        "vt_not_yet": False,
        "vt_initial_days": 60,
        "vt_extendable": True,
        "vt_max_days": 180,
        "vt_max_months": None,
        "vt_stay_options": None,
        "vt_entry": "SINGLE",
        "vt_sponsor": "CONDITIONAL",
        "vt_usual_time": "6-8 business days",
    }
    base.update(over)
    return base


def test_a_verified_row_on_an_active_card_gives_exactly_these_keys():
    got = visa_facts(row())
    assert set(got) == FACT_KEYS
    assert set(got["stay"]) == STAY_KEYS
    assert got == {
        "code": "ZZ1",
        "stage": "new",
        "stay": {
            "initial_days": 60,
            "options": [],
            "extendable": True,
            "max_total_days": 180,
            "max_total_months": None,
        },
        "entry": "single",
        "sponsor": "conditional",
        "usual_time": "6-8 business days",
        "allowed": None,
        "not_allowed": None,
    }


@pytest.mark.parametrize(
    "over",
    [
        {"card_active": None, "card_stage": None, "vt_code": "ZZ1"},  # no card
        {"card_active": False},  # an inactive card
        {"card_active": None},
        {"vt_code": None},  # no code, or no row with that code
        {"vt_status": "TO_VERIFY"},
        {"vt_status": None},
        {"vt_status": "verified"},
        {"vt_superseded_by": "ZZ2"},
        {"vt_ended": True},
        {"vt_not_yet": True},
    ],
)
def test_every_rule_of_2b_gives_null(over):
    assert visa_facts(row(**over)) is None


def test_a_row_with_no_dates_reaches_python_as_none_and_is_in_force():
    got = visa_facts(row(vt_ended=None, vt_not_yet=None))
    assert got is not None and got["code"] == "ZZ1"


@pytest.mark.parametrize("stage", ["new", "extension", "conversion"])
def test_the_stage_is_the_cards(stage):
    assert visa_facts(row(card_stage=stage))["stage"] == stage


def test_options_from_a_list_lower_case_every_unit():
    options = [
        {"unit": "DAY", "value": 180},
        {"unit": "MONTH", "value": 6},
        {"unit": "YEAR", "value": 2},
    ]
    got = visa_facts(row(vt_stay_options=options))["stay"]["options"]
    assert got == [
        {"unit": "day", "value": 180},
        {"unit": "month", "value": 6},
        {"unit": "year", "value": 2},
    ]


def test_options_from_json_text_are_the_same_as_from_a_list():
    options = [{"unit": "YEAR", "value": 1}, {"unit": "YEAR", "value": 2}]
    from_list = visa_facts(row(vt_stay_options=options))
    from_text = visa_facts(row(vt_stay_options=json.dumps(options)))
    assert from_text == from_list
    assert from_text["stay"]["options"] == [
        {"unit": "year", "value": 1},
        {"unit": "year", "value": 2},
    ]


@pytest.mark.parametrize("value", [None, [], "[]", "null", "not json", "{}", 7])
def test_options_null_empty_or_unreadable_is_an_empty_list(value):
    assert visa_facts(row(vt_stay_options=value))["stay"]["options"] == []


def test_an_option_value_is_an_int_even_when_the_check_admits_a_float():
    got = visa_facts(row(vt_stay_options=[{"unit": "DAY", "value": 60.0}]))
    value = got["stay"]["options"][0]["value"]
    assert value == 60 and type(value) is int


def test_an_option_outside_the_shape_is_left_out_not_guessed():
    options = [{"unit": "WEEK", "value": 2}, {"unit": "DAY"}, "x", {"unit": "DAY", "value": 5}]
    assert visa_facts(row(vt_stay_options=options))["stay"]["options"] == [
        {"unit": "day", "value": 5}
    ]


@pytest.mark.parametrize(
    ("raw", "want"),
    [("SINGLE", "single"), ("MULTIPLE", "multiple"), (None, None), ("OTHER", None), ("", None)],
)
def test_entry_is_lower_cased_and_null_outside_the_two(raw, want):
    assert visa_facts(row(vt_entry=raw))["entry"] == want


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("REQUIRED", "required"),
        ("NOT_REQUIRED", "not_required"),
        ("CONDITIONAL", "conditional"),
        (None, None),
        ("MAYBE", None),
    ],
)
def test_sponsor_is_lower_cased_and_null_outside_the_three(raw, want):
    assert visa_facts(row(vt_sponsor=raw))["sponsor"] == want


@pytest.mark.parametrize(
    ("raw", "want"),
    [("  3-5 business days \n", "3-5 business days"), (None, None), ("", None), ("   ", None)],
)
def test_usual_time_is_trimmed_and_null_when_empty(raw, want):
    assert visa_facts(row(vt_usual_time=raw))["usual_time"] == want


def test_the_stay_scalars_pass_through_and_null_stays_null():
    got = visa_facts(
        row(
            vt_initial_days=None,
            vt_extendable=None,
            vt_max_days=None,
            vt_max_months=72,
        )
    )["stay"]
    assert got == {
        "initial_days": None,
        "options": [],
        "extendable": None,
        "max_total_days": None,
        "max_total_months": 72,
    }


def test_extendable_false_is_false_not_null():
    assert visa_facts(row(vt_extendable=False))["stay"]["extendable"] is False


def test_the_answer_carries_nothing_but_the_contract_keys_whatever_the_row_holds():
    extra = {
        "law_card": {"x": 1},
        "vt_name": "MARKER",
        "vt_allowed_activities": ["MARKER"],
        "vt_restrictions": ["MARKER"],
        "vt_duration": "MARKER",
        "vt_requirements": ["MARKER"],
    }
    got = visa_facts(row(**extra))
    assert "MARKER" not in json.dumps(got)
    assert set(got) == FACT_KEYS


# ---- the house's English reading of what the holder may and may not do (cut b2, contract 3.b) ----

STORED = {
    "allowed": {"main": "Tourism ", "detail": " Also events. "},
    "card_sha256": "b" * 64,
    "lang": "en",
    "not_allowed": {"main": "Selling goods or services", "detail": None},
}


def _cells(**over):
    got = visa_facts(row(**over))
    return got["allowed"], got["not_allowed"]


def test_a_current_object_gives_both_cells_trimmed_from_a_decoded_object():
    assert _cells(vt_house_activities=STORED, vt_house_current=True) == (
        {"main": "Tourism", "detail": "Also events."},
        {"main": "Selling goods or services", "detail": None},
    )


def test_a_current_object_handed_over_as_json_text_is_the_same():
    from_dict = _cells(vt_house_activities=STORED, vt_house_current=True)
    assert _cells(vt_house_activities=json.dumps(STORED), vt_house_current=True) == from_dict
    assert (
        _cells(vt_house_activities=json.dumps(STORED).encode(), vt_house_current=True) == from_dict
    )


@pytest.mark.parametrize("current", [False, None, "t", 1])
def test_an_object_that_is_not_current_gives_null_cells(current):
    assert _cells(vt_house_activities=STORED, vt_house_current=current) == (None, None)


def test_the_two_values_absent_from_the_row_count_as_null():
    assert "vt_house_current" not in row() and "vt_house_activities" not in row()
    assert _cells() == (None, None)


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "",
        "not json",
        "[]",
        "[1]",
        '"text"',
        "7",
        "null",
        json.dumps(json.dumps(STORED)),  # doubly encoded: a string after one decoding
        "text",
        7,
        [STORED],
        True,
    ],
)
def test_a_stored_value_that_is_not_an_object_gives_null_cells(stored):
    assert _cells(vt_house_activities=stored, vt_house_current=True) == (None, None)


@pytest.mark.parametrize(
    "cell",
    [None, "a string", ["main"], 7, {}, {"main": ""}, {"main": "   "}, {"main": None}, {"main": 3}],
)
def test_a_cell_that_is_null_not_an_object_or_has_no_main_is_null(cell):
    stored = {**STORED, "allowed": cell}
    allowed, not_allowed = _cells(vt_house_activities=stored, vt_house_current=True)
    assert allowed is None
    assert not_allowed == {"main": "Selling goods or services", "detail": None}


def test_a_missing_cell_key_is_null_for_that_cell_only():
    stored = {k: v for k, v in STORED.items() if k != "not_allowed"}
    allowed, not_allowed = _cells(vt_house_activities=stored, vt_house_current=True)
    assert allowed == {"main": "Tourism", "detail": "Also events."}
    assert not_allowed is None


@pytest.mark.parametrize("detail", ["", "   \n", None, 7, ["x"], {"a": 1}])
def test_a_detail_that_is_empty_or_not_a_string_is_null(detail):
    stored = {**STORED, "allowed": {"main": "Tourism", "detail": detail}}
    allowed, _ = _cells(vt_house_activities=stored, vt_house_current=True)
    assert allowed == {"main": "Tourism", "detail": None}


def test_the_other_keys_do_not_change_with_the_texts():
    plain = visa_facts(row())
    held = visa_facts(row(vt_house_activities=STORED, vt_house_current=True))
    assert {k: v for k, v in held.items() if k not in ("allowed", "not_allowed")} == {
        k: v for k, v in plain.items() if k not in ("allowed", "not_allowed")
    }


def test_facts_stay_null_whatever_the_house_text_says():
    assert (
        visa_facts(row(vt_status="TO_VERIFY", vt_house_activities=STORED, vt_house_current=True))
        is None
    )


def test_the_first_statement_never_names_the_column_outside_the_json_projection():
    from backend.services.crm.practice_summary import PRACTICE_SQL

    assert "house_activities" in PRACTICE_SQL
    leftover = PRACTICE_SQL.replace("to_jsonb(vt) -> 'house_activities'", "")
    leftover = leftover.replace("AS vt_house_activities", "")
    assert "house_activities" not in leftover
    assert "vt.house_activities" not in PRACTICE_SQL
    assert "IS TRUE AS vt_house_current" in PRACTICE_SQL
