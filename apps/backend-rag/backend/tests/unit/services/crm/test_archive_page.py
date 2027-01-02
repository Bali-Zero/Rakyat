"""Whose the page of an old permit is, and what it says for the rule of the stay. Invented people."""

from datetime import date

import pytest

from backend.services.crm.archive_page import is_of, with_its_page
from backend.services.crm.stay_dates import as_paper, decide_stay

TODAY = date(2027, 1, 2)
CARD = {
    "full_name": "Ada Maria Example",
    "client_type": "individual",
    "visa_expiry_date": None,
    "passport_number": "X 000-001",
    "date_of_birth": date(1980, 2, 6),
}
PAGE = {
    "permit_kind": "itas",
    "holder_name": "ADA MARIA EXAMPLE",
    "passport_number": "X000001",
    "birth_date": "1980-02-06",
    "visa_number": "N1",
    "visa_index": "E33F2C22",
    "issue_date": "2026-06-01",
    "expiry_date": "2027-06-01",
}
OTHER = {"holder_name": "BEN SAMPLE", "passport_number": "Y000002", "birth_date": "1999-09-09"}


def row(page=PAGE, **columns):
    return {
        "id": 7,
        "document_type": "misc_document",
        "file_name": "scan.pdf",
        "status": "active",
        "expiry_date": None,
        "issue_date": None,
        "created_at": None,
        "deleted_at": None,
        "is_archived": False,
        "ocr_extracted_data": None,
        "archive_page": page,
        **columns,
    }


def stay(page=PAGE, card=CARD, **columns):
    return decide_stay(card, [as_paper(row(page, **columns), card)], today=TODAY)


@pytest.mark.parametrize(
    ("page", "card", "own"),
    [
        ({}, {}, True),
        # Two proofs of three.
        ({"passport_number": "Y000002"}, {}, True),
        ({"birth_date": "1980-06-02"}, {}, True),
        ({"holder_name": "ADDY EXAMPLE"}, {}, True),
        # One alone is a doubt.
        ({"passport_number": "Y000002", "birth_date": "1980-06-02"}, {}, False),
        ({"holder_name": "BEN EXAMPLE", "birth_date": "2010-01-01"}, {}, False),
        ({"holder_name": "BEN EXAMPLE", "passport_number": "Y000002"}, {}, False),
        (OTHER, {}, False),
        # Without a birth date on the card the whole name is enough, the number alone is not.
        ({"passport_number": "Y000002"}, {"date_of_birth": None}, True),
        ({"holder_name": "BEN EXAMPLE"}, {"date_of_birth": None}, False),
        ({"holder_name": "BEN EXAMPLE"}, {"date_of_birth": None, "passport_number": None}, False),
        ({"passport_number": None}, {"date_of_birth": None, "passport_number": None}, True),
        # Two numbers that are missing are not the same number.
        ({"holder_name": "BEN EXAMPLE", "passport_number": None}, {"passport_number": None}, False),
        # A second name can be missing on either side; one word is no name.
        ({"holder_name": "ADA MARIA JANE EXAMPLE"}, {"date_of_birth": None}, True),
        ({"holder_name": "ADA EXAMPLE"}, {"date_of_birth": None}, True),
        ({"holder_name": "SAMUEL"}, {"full_name": "Samuel Example", "date_of_birth": None}, False),
        (
            {"holder_name": "SAMUEL J"},
            {"full_name": "Samuel Example", "date_of_birth": None},
            False,
        ),
    ],
)
def test_whose_permit_it_is(page, card, own):
    assert is_of({**PAGE, **page}, {**CARD, **card}) is own


def test_the_page_gives_the_date_and_the_kind():
    told = stay()
    assert (told.state, told.end, told.label, told.document_id) == (
        *("known", date(2027, 6, 1), "KITAS"),
        7,
    )
    visit = stay(
        {**PAGE, "permit_kind": "itk", "visa_index": "C12B14", "expiry_date": "2027-02-01"}
    )
    assert (visit.end, visit.label) == (date(2027, 2, 1), "Visit visa")
    evisa = {k: v for k, v in PAGE.items() if k != "expiry_date"}
    told = stay(
        {**evisa, "permit_kind": "evisa", "visa_index": "E33F", "entry_deadline": "2027-02-01"}
    )
    assert (told.state, told.end, told.old_date) == ("entry", None, date(2027, 2, 1))


def test_a_doubt_gives_no_date_and_another_person_asks_to_check():
    doubt = {**PAGE, "holder_name": "BEN EXAMPLE", "passport_number": "Y000002"}
    assert stay(doubt).state == "unknown"
    wrong = stay({**PAGE, **OTHER})
    assert (wrong.state, wrong.end, wrong.document_id) == ("misfiled", None, 7)


def test_with_the_card_s_own_number_another_name_is_a_nickname():
    assert stay({**PAGE, "holder_name": "LOVELACE COUNTESS"}).state == "known"


@pytest.mark.parametrize(
    "columns",
    [
        {"expiry_date": date(2026, 3, 1)},
        {"ocr_extracted_data": {"raw_response": {"permit_kind": "itk"}}},
        {"archive_page": None},
        {"archive_page": {"file_id": "f", "reader": 2}},
    ],
)
def test_what_the_document_says_by_itself_comes_first(columns):
    before = row(**columns)
    after = with_its_page(before, CARD)
    assert after == {k: v for k, v in before.items() if k != "archive_page"}


def test_a_page_as_the_database_gives_it_and_the_columns_of_the_portal():
    import json

    flat = {"permit_kind": None, "visa_type": None, "ocr_visa_number": None}
    told = with_its_page(row(json.dumps(PAGE), **flat), CARD)
    assert (told["permit_kind"], told["visa_type"], told["ocr_visa_number"]) == (
        *("itas", "E33F2C22"),
        "N1",
    )
    assert "ocr_visa_number" not in with_its_page(row(), CARD)


@pytest.mark.parametrize("filed", ["misc_document", "visa", "kitas", "other"])
@pytest.mark.parametrize(
    ("index", "label"),
    [
        *(("C314", "KITAS"), ("C317", "KITAS"), ("E33F", "KITAS")),
        *(("211A", "Visit visa"), ("B211A", "Visit visa"), ("D212", "Visit visa")),
        *(("C3", "Visit visa"), ("C1", "Visit visa"), ("B1", "Visit visa"), ("D12", "Visit visa")),
    ],
)
def test_the_e_visa_says_what_it_is_and_not_the_file(index, label, filed):
    page = {k: v for k, v in PAGE.items() if k != "expiry_date"}
    page |= {"permit_kind": "evisa", "visa_index": index, "entry_deadline": "2027-02-01"}
    told = stay(page, document_type=filed)
    assert (told.state, told.end, told.label) == ("entry", None, label)
