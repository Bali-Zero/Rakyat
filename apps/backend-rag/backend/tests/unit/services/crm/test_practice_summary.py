"""The pure rule of whose turn a practice is: the whole table of contract 2.c, both views.

No database, no settings, no app: ``turn_of`` takes a status and six counts.
"""

import hashlib
from datetime import date

import pytest

from backend.services.crm import practice_summary
from backend.services.crm.practice_summary import ANSWER_COUNTS, STAGE_KEYS, turn_of

# The two counts statements as `main` sent them before a slot could wait for another practice
# (D4d1, base eeebf6d78c0d): their sha256, taken from that commit's module.
STATEMENTS_BEFORE_THE_WAITS = {
    "COUNTS_SQL": "6c15d6bf186201c118f57e802365547c49500c038aed3d0cd69c59f753237a12",  # pragma: allowlist secret - a sha256 of SQL text
    "COUNTS_WITH_PROPOSALS_SQL": "340bfa80087e58d51e92a6704f4c42f400c40a093ad39b7ab3a4de196e8bd26d",  # pragma: allowlist secret - a sha256 of SQL text
}


def counts(**over):
    base = {"total": 0, "ready": 0, "to_check": 0, "to_send": 0, "to_send_live": 0, "to_prepare": 0}
    base.update(over)
    return base


def turn(status, view="staff", **over):
    return turn_of(status, counts(**over), view)


def shape(who, label, detail):
    return {"who": who, "label": label, "detail": detail}


@pytest.mark.parametrize("view", ["staff", "client"])
def test_row_1_completed_is_done(view):
    assert turn("completed", view, to_send=3, to_check=2) == shape("done", "Done", None)


@pytest.mark.parametrize("view", ["staff", "client"])
def test_row_2_cancelled_is_done_and_says_cancelled(view):
    assert turn("cancelled", view, to_send=3) == shape("done", "Cancelled", None)


def test_row_3_sending_invoice_belongs_to_accounting_for_staff_and_to_us_for_the_client():
    assert turn("sending_invoice", "staff", to_check=2, to_send=1) == shape(
        "accounting", "Accounting's turn", None
    )
    assert turn("sending_invoice", "client", to_check=2, to_send=1) == shape(
        "ours", "Our turn", None
    )


def test_row_4_documents_with_documents_to_send_is_the_clients_turn():
    assert turn("waiting_documents", "staff", to_send=1) == shape(
        "client", "Client's turn", "1 document missing"
    )
    assert turn("waiting_documents", "client", to_send=1) == shape(
        "client", "Your turn", "1 document to send"
    )


def test_row_4_plural():
    assert turn("waiting_documents", "staff", to_send=2)["detail"] == "2 documents missing"
    assert turn("waiting_documents", "client", to_send=2)["detail"] == "2 documents to send"


def test_row_4_comes_before_the_check_row_the_mocks_case():
    # the passport verified, the photo arrived and unchecked, two documents missing
    got = turn("waiting_documents", total=4, ready=2, to_check=1, to_send=2)
    assert got == shape("client", "Client's turn", "2 documents missing")


def test_row_4_counts_to_send_not_to_send_live():
    got = turn("waiting_documents", to_send=3, to_send_live=1)
    assert got["detail"] == "3 documents missing"


@pytest.mark.parametrize("status", ["inquiry", "on_process", "completed", "sending_invoice"])
def test_row_4_is_only_for_documents(status):
    # slots to send but none asked live: only Documents hands the turn to the client
    assert turn(status, to_send=2, to_send_live=0)["who"] != "client"


def test_inquiry_with_slots_to_send_is_ours():
    assert turn("inquiry", to_send=2, to_send_live=2) == shape("ours", "Our turn", None)


def test_row_5_on_process_with_a_live_ask_is_the_clients_turn_with_the_live_count():
    assert turn("on_process", "staff", to_send=4, to_send_live=2) == shape(
        "client", "Client's turn", "2 documents missing"
    )
    assert turn("on_process", "client", to_send=4, to_send_live=1) == shape(
        "client", "Your turn", "1 document to send"
    )


def test_on_process_with_pending_slots_that_were_not_asked_is_ours():
    assert turn("on_process", to_send=3, to_send_live=0) == shape("ours", "Our turn", None)


def test_on_process_with_a_rejected_slot_is_the_clients_turn():
    # a rejected slot is counted live by the query: here it arrives as to_send_live=1
    assert turn("on_process", to_send=1, to_send_live=1)["who"] == "client"


def test_row_6_documents_to_check_is_ours_with_the_count():
    assert turn("waiting_documents", "staff", to_check=1) == shape(
        "ours", "Our turn", "1 document to check"
    )
    assert turn("waiting_documents", "client", to_check=3) == shape(
        "ours", "Our turn", "We are checking 3 documents"
    )
    assert turn("waiting_documents", "client", to_check=1)["detail"] == "We are checking 1 document"


@pytest.mark.parametrize("status", ["inquiry", "on_process"])
def test_row_6_in_inquiry_and_processing(status):
    assert turn(status, to_check=2) == shape("ours", "Our turn", "2 documents to check")


def test_row_6_beats_row_7_and_row_5_beats_row_6():
    assert turn("on_process", to_check=1, to_prepare=4)["detail"] == "1 document to check"
    assert turn("on_process", to_check=1, to_send=1, to_send_live=1)["who"] == "client"


def test_row_7_to_prepare_in_the_staff_detail_only():
    assert turn("waiting_documents", "staff", to_prepare=2) == shape(
        "ours", "Our turn", "2 documents to prepare"
    )
    assert turn("inquiry", "staff", to_prepare=1)["detail"] == "1 document to prepare"
    assert turn("waiting_documents", "client", to_prepare=2) == shape("ours", "Our turn", None)


@pytest.mark.parametrize("status", ["inquiry", "waiting_documents", "on_process"])
@pytest.mark.parametrize("view", ["staff", "client"])
def test_row_7_nothing_pending_has_no_detail(status, view):
    assert turn(status, view) == shape("ours", "Our turn", None)


@pytest.mark.parametrize(
    "status", [None, "in_progress", "waiting_payment", "canceled", "Completed", "", " on_process"]
)
@pytest.mark.parametrize("view", ["staff", "client"])
def test_row_8_an_unknown_status_has_no_turn_and_is_not_normalised(status, view):
    assert turn(status, view, to_send=5, to_check=5, to_send_live=5, to_prepare=5) is None


@pytest.mark.parametrize("status", ["waiting_documents", "on_process", "inquiry"])
@pytest.mark.parametrize(
    "c",
    [
        {},
        {"to_check": 1},
        {"to_send": 1},
        {"to_send": 1, "to_send_live": 1},
        {"to_prepare": 2},
        {"to_check": 2, "to_send": 1, "to_send_live": 1, "to_prepare": 1},
    ],
)
def test_the_two_views_agree_on_who_except_on_row_3(status, c):
    staff, client = turn(status, "staff", **c), turn(status, "client", **c)
    assert staff["who"] == client["who"]


def test_the_two_views_differ_on_who_only_for_sending_invoice():
    assert turn("sending_invoice", "staff")["who"] != turn("sending_invoice", "client")["who"]


def test_an_unknown_view_is_refused():
    with pytest.raises(ValueError):
        turn_of("on_process", counts(), "partner")


def test_turn_has_exactly_three_keys():
    assert set(turn("waiting_documents", to_send=1)) == {"who", "label", "detail"}


def test_the_answer_carries_five_counts_and_the_stage_keys_are_those_of_the_contract():
    assert ANSWER_COUNTS == ("total", "ready", "to_check", "to_send", "to_prepare")
    assert STAGE_KEYS == {
        "inquiry": "inquiry",
        "waiting_documents": "documents",
        "sending_invoice": "invoice",
        "on_process": "processing",
        "completed": "done",
        "cancelled": "cancelled",
    }


@pytest.mark.parametrize("view", ["staff", "client"])
def test_waiting_turn_order_and_distinct_practices(view):
    waiting = [(2, "Zz Service"), (3, "Zz Other")]
    assert turn_of("waiting_documents", counts(to_send=1), view, waiting)["who"] == "client"
    assert "check" in turn_of("waiting_documents", counts(to_check=1), view, waiting)["detail"]
    assert (
        turn_of("waiting_documents", counts(), view, waiting)["detail"] == "Waiting for 2 practices"
    )
    assert turn_of("waiting_documents", counts(), view, [(2, "Zz Service")])["detail"] == (
        "Waiting for Zz Service"
    )
    if view == "staff":
        assert (
            "prepare" in turn_of("waiting_documents", counts(to_prepare=1), view, waiting)["detail"]
        )


@pytest.mark.parametrize("name", sorted(STATEMENTS_BEFORE_THE_WAITS))
def test_with_no_wait_the_counts_statements_are_those_of_before_the_waits(name):
    statement = getattr(practice_summary, name)
    assert hashlib.sha256(statement.encode()).hexdigest() == STATEMENTS_BEFORE_THE_WAITS[name]


FILED = {"filed_on": date(2026, 12, 10), "expected_by": date(2026, 12, 22)}


@pytest.mark.parametrize("view", ["staff", "client"])
@pytest.mark.parametrize(
    "status, over, waiting",
    [
        ("waiting_documents", {"to_send": 2}, ()),
        ("on_process", {"to_send_live": 1}, ()),
        ("on_process", {"to_check": 1}, ()),
        ("on_process", {"to_prepare": 1}, ()),
        ("on_process", {}, ((2, "Zz Service"),)),
        ("sending_invoice", {}, ()),
        ("on_process", {}, ()),
    ],
    ids=["client-to-send", "client-live", "to-check", "to-prepare", "waiting", "invoice", "none"],
)
def test_a_filing_waiting_for_an_answer_is_our_turn_before_any_other_row(
    view, status, over, waiting
):
    assert turn_of(status, counts(**over), view, waiting, FILED) == shape(
        "ours", "Our turn", "Filed with the authority · expected by 22 Dec 2026"
    )


@pytest.mark.parametrize("view", ["staff", "client"])
def test_a_filing_with_no_expected_day_says_only_that_it_is_filed(view):
    filing = {"filed_on": date(2026, 12, 10), "expected_by": None}
    assert turn_of("on_process", counts(), view, (), filing)["detail"] == "Filed with the authority"


def test_the_expected_day_has_no_leading_zero():
    filing = {"filed_on": date(2026, 12, 21), "expected_by": date(2027, 1, 6)}
    assert turn_of("on_process", counts(), "staff", (), filing)["detail"].endswith(
        "expected by 6 Jan 2027"
    )


@pytest.mark.parametrize("view", ["staff", "client"])
@pytest.mark.parametrize("status, label", [("completed", "Done"), ("cancelled", "Cancelled")])
def test_a_closed_practice_is_done_whatever_its_filing(view, status, label):
    assert turn_of(status, counts(), view, (), FILED) == shape("done", label, None)


def test_with_no_filing_the_turn_is_the_one_of_before():
    for status in ("waiting_documents", "on_process", "sending_invoice"):
        for c in (counts(), counts(to_send=1), counts(to_check=1)):
            assert turn_of(status, c, "staff", (), None) == turn_of(status, c, "staff")


@pytest.mark.parametrize("status", [None, "in_progress", "Completed", "On Process", ""])
def test_a_status_outside_the_table_has_no_turn_even_with_a_filing(status):
    assert turn_of(status, counts(to_send=1), "staff", (), FILED) is None


# The statements of the summary and of the waits as `main` sent them before the desk (V6a), taken
# from that commit's modules: the shared template and the shared rows statement change no byte.
STATEMENTS_BEFORE_THE_DESK = {
    "PRACTICE_SQL": "8c68526c91e0c96cd5ce399fc31ae5fc3916532b82ee0b5a3588f2d283d3b532",  # pragma: allowlist secret - a sha256 of SQL text
    "waits_alone": "b51bd35cf6f727697ecc8900dbe57c1699199165df5f842227be00f3d2becff3",  # pragma: allowlist secret - a sha256 of SQL text
    "waits_with_proposals": "4624cc59f23f201cb19518eae4d9eccb89a708e7cae639f736e37ce2540f8b62",  # pragma: allowlist secret - a sha256 of SQL text
}


def _sha(sql):
    return hashlib.sha256(sql.encode()).hexdigest()


def test_the_summary_statements_are_those_of_main_byte_for_byte():
    assert _sha(practice_summary.PRACTICE_SQL) == STATEMENTS_BEFORE_THE_DESK["PRACTICE_SQL"]
    assert _sha(practice_summary.COUNTS_SQL) == STATEMENTS_BEFORE_THE_WAITS["COUNTS_SQL"]
    assert (
        _sha(practice_summary.COUNTS_WITH_PROPOSALS_SQL)
        == STATEMENTS_BEFORE_THE_WAITS["COUNTS_WITH_PROPOSALS_SQL"]
    )
    assert (
        _sha(practice_summary._counts_with_waits_sql(False))
        == STATEMENTS_BEFORE_THE_DESK["waits_alone"]
    )
    assert (
        _sha(practice_summary._counts_with_waits_sql(True))
        == STATEMENTS_BEFORE_THE_DESK["waits_with_proposals"]
    )


def test_the_desk_counts_read_the_outer_practice_and_leave_no_practice_parameter():
    sql = practice_summary.DESK_SQL
    assert sql.count("$1") == 1 and "prd.id = ANY($1::int[])" in sql
    assert "prd.id = ANY($2::int[]) AS waiting" in sql
    assert "dp.status = ANY($3::text[])" in sql
    assert sql.count("r.practice_id = dp.id") == 2 and sql.count("prd.practice_id = dp.id") == 1
    assert "practice_id = p.id" not in sql
    assert "deleted_at IS NULL" in sql and "f.answer IS NULL" in sql


TODAY = date(2026, 12, 10)
ELSE = {"expected_by": None}
OURS = shape("ours", "Our turn", None)


@pytest.mark.parametrize(
    ("who", "filing", "column"),
    [
        (None, None, None),
        ("done", None, None),
        ("client", None, "client"),
        ("client", {"expected_by": date(2026, 12, 1)}, "client"),
        ("accounting", None, "accounting"),
        ("accounting", {"expected_by": date(2026, 12, 1)}, "accounting"),
        ("ours", None, "ours"),
        ("ours", {"expected_by": None}, "authority"),  # undated is never late
        ("ours", {"expected_by": date(2026, 12, 11)}, "authority"),  # tomorrow
        ("ours", {"expected_by": TODAY}, "authority"),  # due today is not late
        ("ours", {"expected_by": date(2026, 12, 9)}, "ours"),  # due yesterday is late
        ("ours", {"expected_by": date(2026, 1, 2)}, "ours"),
    ],
)
def test_desk_column_table(who, filing, column):
    turn_ = None if who is None else shape(who, "x", None)
    assert practice_summary.desk_column(turn_, filing, TODAY) == column


def test_desk_column_agrees_with_the_turn_of_a_filed_practice_in_invoice():
    filing = {"filed_on": date(2026, 12, 1), "expected_by": date(2026, 12, 20)}
    filed = turn_of("sending_invoice", counts(), "staff", (), filing)
    assert practice_summary.desk_column(filed, filing, TODAY) == "authority"
    unfiled = turn_of("sending_invoice", counts(), "staff")
    assert practice_summary.desk_column(unfiled, None, TODAY) == "accounting"
