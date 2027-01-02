"""Whose paper is it. Invented names only."""

from __future__ import annotations

from typing import Any

import pytest

from backend.services.crm.paper_holder import names_another


def another(client: str, holder: Any, kind: str | None = "individual", **read: Any) -> bool:
    paper = {"ocr_extracted_data": {"raw_response": {"full_name": holder, **read}}}
    return names_another(paper, {"full_name": client, "client_type": kind})


@pytest.mark.parametrize("holder", ["Somebody Else", "SU", "ELSE, SOMEBODY"])
def test_a_name_with_no_word_in_common_is_another_person(holder) -> None:
    assert another("Sue Person", holder)
    assert another("Sue Person", None, holder_name=holder)
    assert another("Sue Person", "  ", holder_name=holder)


@pytest.mark.parametrize(
    "holder", [None, "", "  ", "Иван", "Иван Else", "Mr PÉRSON", "PERSON, ANY"]
)
def test_a_name_that_proves_nothing_is_not_another_person(holder) -> None:
    assert not another("Sue Person", holder)
    assert not another(holder, "Sue Person")


@pytest.mark.parametrize(
    "raw", [None, {}, [], "text", {"raw_response": None}, {"raw_response": ["text"]}]
)
def test_a_paper_that_nobody_read_is_not_of_another_person(raw) -> None:
    client = {"full_name": "Sue Person", "client_type": None}
    assert not names_another({"ocr_extracted_data": raw}, client)


@pytest.mark.parametrize(
    ("typed", "printed"),
    [
        ("Łuk Wałę", "LUK WALE"),
        ("Jürg Mül", "JUERG MUEL"),
        ("Jürg", "JURG"),
        ("Jurg", "JUERG"),
        ("Bär", "BAER"),
        ("Sør", "SOER"),
        ("Bjørå", "BJOERAA"),
        ("Işı Yıldı", "ISI YILDI"),
        ("Groß", "GROSS"),
        ("Ægir", "AEGIR"),
        ("Þór", "THOR"),
        ("Đỗ", "DO"),
    ],
)
def test_a_name_is_the_same_as_a_passport_writes_it(typed, printed) -> None:
    assert not another(typed, printed)
    assert not another(printed, typed)
    assert another(typed, "Somebody Else")


def test_a_company_has_the_papers_of_its_people() -> None:
    assert not another("Example Holdings", "Somebody Else", "company")
    for name in ("PT Example", "P.T. Example", "P. T. Example", "C.V. Example"):
        assert not another(name, "Somebody Else")
        assert not another("Person One", name)  # the sponsor was read, not the holder
    assert another("Example Holdings", "Somebody Else", None)
