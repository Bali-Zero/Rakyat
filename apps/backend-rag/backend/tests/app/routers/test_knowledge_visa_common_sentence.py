"""The two bans the decree repeats (stay beyond the permit, other activities) are said once at the
end of the restrictions of a code whatever its sheet (absent, NOT_FOUND, unverified), never a retired row, in the language the row serves.

Decree: Keputusan Menteri Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex, column
"Larangan": STAY on 105 live codes (not E32E-E32H), OTHER on 58 live E codes.
The sets below are written out here on purpose: the router's own are checked against them.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from backend.app.routers import knowledge_visa

_STAY = frozenset(
    "A1 A36 A37 A4 B1 B4 C1 C10 C10A C11 C11A C12 C13 C14 C15 C16 C17 C18 C19 C2 C20 C21 C22 "
    "C22A C22B C3 C4 C5 C5A C6 C7 C7A C7B C7C C8 C8A C8B C9 C9A C9B D1 D12 D14 D17 D2 D3 D4 "
    "D7 D8 E23 E23A E23U E23V E23X E23Y E25 E25A E25B E25C E25D E25E E25F E26 E27 E28 E28A "
    "E28B E28C E28D E28E E28F E29 E30 E30A E30B E30E E30F E31 E31A E31B E31C E31D E31E E31F "
    "E31G E31H E31J E32 E32A E32B E32C E32D E33 E33A E33B E33C E33D E33E E33F E33G E34 E35 "
    "E35A F1 F4".split()
)
_OTHER = frozenset(
    "E23 E23A E23U E23V E23X E23Y E25 E25A E25B E25C E25D E25E E25F E26 E27 E28 E28A E28B "
    "E28C E28D E28E E28F E29 E30 E30A E30B E30E E30F E31 E31A E31B E31C E31D E31E E31F E31G "
    "E31H E31J E32 E32A E32B E32C E32D E32E E32F E32G E32H E33 E33A E33B E33C E33D E33E E33F "
    "E33G E34 E35 E35A".split()
)
_STAY_SAID = frozenset(
    "E28A E28B E28C E28D E28F E30A E30B E31A E31C E31D E33A E33B E33C E33E E33G".split()
)
_OTHER_SAID = frozenset("E28B E28C E28D E28F".split())
_EN = frozenset(
    "A1 A36 A37 C11 C11A C13 C14 C15 C16 C17 C18 C19 C20 C21 C22 C5 C6 C7 C8 C8A C8B D4 D8 "
    "E23X E28 E28A E31 E31B E31C E31D E31E E31F E31G E31H E31J E33E E33F E33G".split()
)

_STAY_EN = "Must not stay in Indonesia beyond the period of the stay permit"
_STAY_ID = "Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggalnya"
_OTHER_EN = (
    "Must not carry out other activities than those of this visa, unless a request to combine or "
    "change the type of activity has been made"
)
_OTHER_ID = (
    "Dilarang melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian kegiatan dan "
    "haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan"
)
_TABLE = sorted(_STAY | _OTHER)  # the 109 codes of the decree table
_OUTSIDE = ["KITAP-DEP", "KITAP-INV", "KITAP-RET", "D7A", "D7B", "D8A", "D8B", "BRIDGING"]
_STORED = {"en": ["Sponsor required", "No work"], "id": ["Wajib sponsor", "Dilarang bekerja"]}


def _row(code: str, restrictions: list[str] | None = None, **over) -> dict:
    lang = "en" if code in _EN else "id"
    row = {
        "id": 1,
        "code": code,
        "name": code,
        "category": "Other",
        "duration": "stored duration",
        "extensions": None,
        "total_stay": None,
        "renewable": False,
        "processing_time_normal": None,
        "processing_time_express": None,
        "processing_timeline": None,
        "cost_visa": None,
        "cost_extension": None,
        "cost_details": None,
        "requirements": ["stored requirement"],
        "restrictions": list(_STORED[lang] if restrictions is None else restrictions),
        "allowed_activities": ["stored activity"],
        "benefits": [],
        "process_steps": ["stored step"],
        "tips": [],
        "metadata": {"series": "X"},
        "foreign_eligible": True,
        "last_updated": datetime(2026, 11, 28),
        "created_at": datetime(2026, 11, 1),
        "law_card": {"status": "VERIFIED_FROM_SOURCE", "prohibited_or_conditions_verbatim": []},
        "initial_stay_days": None,
        "extendable": None,
        "max_total_days": None,
        "max_total_months": None,
        "sponsor": None,
        "entry_type": "SINGLE",
    }
    row.update(over)
    return row


def _served(row: dict) -> dict:
    return knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")


def _expected_tail(code: str) -> list[str]:
    en = code in _EN
    tail = []
    if code in _STAY and code not in _STAY_SAID:
        tail.append(_STAY_EN if en else _STAY_ID)
    if code in _OTHER and code not in _OTHER_SAID:
        tail.append(_OTHER_EN if en else _OTHER_ID)
    return tail


def test_the_code_sets_are_exactly_the_decrees() -> None:
    assert (len(_STAY), len(_OTHER), len(_STAY_SAID), len(_OTHER_SAID)) == (105, 58, 15, 4)
    assert knowledge_visa._DECREE_STAY_CODES == _STAY
    assert knowledge_visa._DECREE_OTHER_CODES == _OTHER
    assert knowledge_visa._STAY_SAID == _STAY_SAID and knowledge_visa._OTHER_SAID == _OTHER_SAID
    assert knowledge_visa._COMMON_SENTENCE_EN == _EN
    assert _STAY_SAID <= _STAY and _OTHER_SAID <= _OTHER and len(_TABLE) == 109
    assert all(c.startswith("E") for c in _OTHER)  # never on A, B, C, D, F
    assert not {"E32E", "E32F", "E32G", "E32H"} & _STAY
    assert {"E32E", "E32F", "E32G", "E32H"} <= _OTHER
    assert not set(_OUTSIDE) & set(_TABLE)


@pytest.mark.parametrize("code", _TABLE)
def test_each_code_gets_exactly_the_bans_it_lacks_at_the_end_in_its_language(code) -> None:
    row = _row(code)
    out = _served(row)["restrictions"]
    tail = _expected_tail(code)
    assert out == [*row["restrictions"], *tail]  # stored part first, untouched, then STAY, OTHER
    assert len(out) == len(set(out))


def test_the_counts_the_decree_gives() -> None:
    stay = sum(
        _STAY_EN in r or _STAY_ID in r for r in (_served(_row(c))["restrictions"] for c in _TABLE)
    )
    other = sum(
        any(o in r for o in (_OTHER_EN, _OTHER_ID))
        for r in (_served(_row(c))["restrictions"] for c in _TABLE)
    )
    assert (stay, other) == (105 - 15, 58 - 4)


@pytest.mark.parametrize("code", sorted(_STAY_SAID | _OTHER_SAID))
def test_a_code_that_says_the_ban_in_its_own_words_does_not_get_it_twice(code) -> None:
    own = ["No overstay allowed", "Tinggal di wilayah Indonesia melebihi masa berlaku izin tinggal"]
    row = _row(code, own)
    out = _served(row)["restrictions"]
    assert out == [*own, *_expected_tail(code)]
    if code in _STAY_SAID:
        assert _STAY_EN not in out and _STAY_ID not in out
    if code in _OTHER_SAID:
        assert not {_OTHER_EN, _OTHER_ID} & set(out)


@pytest.mark.parametrize("code", ["C2", "E23", "E32E", "E35A"])
def test_a_sentence_already_in_the_list_is_not_added_again(code) -> None:
    tail = _expected_tail(code)
    stored = ["x", f"  {tail[0].upper()}  "]
    out = _served(_row(code, stored))["restrictions"]
    assert out == [*stored, *tail[1:]]


@pytest.mark.parametrize("code", sorted(_OTHER - _OTHER_SAID))
def test_the_other_ban_never_loses_the_exception_of_the_decree(code: str) -> None:
    """E35A too: its exception is on page 80 of the decree, a scan that a text copy leaves out."""
    last = _served(_row(code))["restrictions"][-1]
    assert "kecuali telah melakukan pengajuan" in last or "unless a request" in last


@pytest.mark.parametrize("code", ["E32E", "E32F", "E32G", "E32H"])
def test_the_global_citizen_codes_get_no_stay_ban(code) -> None:
    out = _served(_row(code))["restrictions"]
    assert out[-1] == _OTHER_ID and _STAY_ID not in out and _STAY_EN not in out


@pytest.mark.parametrize("code", ["A1", "B1", "C1", "D12", "F1"])
def test_codes_other_than_e_never_get_the_other_ban(code) -> None:
    out = _served(_row(code))["restrictions"]
    assert not {_OTHER_EN, _OTHER_ID} & set(out)
    assert out[-1] in (_STAY_EN, _STAY_ID)


@pytest.mark.parametrize("code", _OUTSIDE)
def test_a_code_outside_the_decree_table_gets_nothing(code) -> None:
    row = _row(code)
    assert _served(row)["restrictions"] == row["restrictions"]


@pytest.mark.parametrize("code", ["E23", "C2", "A1"])
def test_the_lower_case_code_gets_the_same(code) -> None:
    stored = _row(code)["restrictions"]
    assert (
        _served(_row(code.lower(), stored))["restrictions"] == _served(_row(code))["restrictions"]
    )


def test_put_and_post_return_what_is_stored() -> None:
    for code in ("E23", "C2", "E35A"):
        row = _row(code)
        assert (
            knowledge_visa._to_response(row).model_dump(mode="json")["restrictions"]
            == (row["restrictions"])
        )


@pytest.mark.parametrize(
    "card", [None, {"status": "NOT_FOUND"}, {"status": "REGULATION_SOURCED_TO_VERIFY"}, {}]
)
def test_every_code_of_both_tables_gets_its_tail_whatever_the_sheet(card) -> None:
    for code in _TABLE:
        row = _row(code, law_card=card)
        assert _served(row)["restrictions"] == [*row["restrictions"], *_expected_tail(code)], code
        low = {**row, "code": code.lower()}
        assert _served(low)["restrictions"] == _served(row)["restrictions"], code


@pytest.mark.parametrize("code", ["E23", "C2", "E35A", "A1"])
def test_a_retired_row_is_served_as_stored(code) -> None:
    row = _row(code, metadata={"retired": True})
    assert _served(row)["restrictions"] == row["restrictions"]


def test_the_other_fields_do_not_change() -> None:
    row = _row("C16")
    served = _served(row)
    served.pop("restrictions")
    stored = knowledge_visa._to_response(row).model_dump(mode="json")
    stored.pop("restrictions")
    served.pop("metadata"), stored.pop("metadata")
    assert served == stored


@pytest.mark.parametrize("card", [None, {"status": "VERIFIED_FROM_SOURCE"}])
@pytest.mark.parametrize("retired", [{}, {"retired": True}])
def test_the_public_answer_holds_one_price_and_the_rest_of_the_metadata(card, retired) -> None:
    old = {"bali_zero_prices": {"onshore": "1.000.000 IDR"}, "bali_zero_price": "2.000.000 IDR"}
    kept = {"series": "E", "bali_zero_service": True, **retired}
    row = _row("E33E", law_card=card, metadata={**kept, **old}, cost_visa="3.000.000 IDR")
    served = _served(row)
    assert (served["metadata"], served["cost_visa"]) == (kept, "3.000.000 IDR")
    # an admin who writes still sees what is stored
    assert knowledge_visa._to_response(row).metadata == row["metadata"] == {**kept, **old}
