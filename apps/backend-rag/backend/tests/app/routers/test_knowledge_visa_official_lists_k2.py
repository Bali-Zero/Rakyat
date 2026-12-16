"""K2 of the public visa route: the sheet's bans are added or served, and its requirements for
the E23/E33 family.

a. ADD mode (C6, C18, E31E, E31F, E31G, E31J, A4, B4, A37): the stored restrictions stay and the
   sheet's prohibition sentences follow them, once.
b. Requirements from the sheet for E23, E33, E33E, E33F and E33G.
c. Restrictions from the sheet for A1 and B1, with the markers "tidak dapat digunakan" and
   "harus dipertahankan". The stored texts are the public catalogue of 2026-12-15, kept short.
Expected values are derived from the real card here, without the router's helpers.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from backend.app.routers import knowledge_visa
from backend.services.visa_engine.families.importer import build_rows

_LAW = (
    "law_card",
    "initial_stay_days",
    "extendable",
    "max_total_days",
    "max_total_months",
    "sponsor",
    "entry_type",
)
_REQ = {
    "E23": [
        "Passport valid min 6 months",
        "Passport photo 4x6 red background",
        "Return/onward ticket",
    ],
    "E33": [
        "Passport valid min 6 months",
        "Passport photo 4x6 red background",
        "Return/onward ticket",
    ],
    "E33E": [
        "Passport valid min 6 months",
        "Passport photo 4x6 red background",
        "Return/onward ticket",
    ],
    "E33F": [
        "Passport valid min 6 months",
        "Passport photo 4x6 red background",
        "Return/onward ticket",
    ],
    "E33G": [
        "Passport valid min 6 months",
        "Passport photo 4x6 red background",
        "Return/onward ticket",
    ],
}
_RES = {
    "A1": ["No work permitted", "Max 30 days stay", "Cannot be extended"],
    "A4": ["Government officials only", "Official assignment required"],
    "A36": ["Crew members only", "Transit purposes", "Must have crew documentation"],
    "A37": ["Maritime crew only", "Must have seafarer documentation"],
    "B1": ["No work permitted", "Must have return ticket", "Min USD 1,000 or equivalent"],
    "B4": ["Government officials only", "Official documentation required"],
    "E31E": ["No work permitted", "Age restrictions apply"],
    "C6": ["No paid work", "Non-profit activities only"],
    "C18": ["Maximum 90 days", "Must be sponsored by Indonesian company"],
    "E31F": ["No work without separate permit"],
    "E31G": ["No work permitted"],
    "E31J": ["No work permitted", "Age restrictions apply"],
    "E30A": [
        "Dilarang bekerja kecuali part-time dengan izin",
        "Harus aktif mengikuti program pendidikan",
    ],
    "E30B": [
        "Dilarang bekerja kecuali part-time dengan izin",
        "Harus aktif mengikuti program pendidikan",
    ],
}

_GENERIC_REQ = ["Passport valid min 6 months", "Passport photo 4x6 red background"]
_MARKERS = (
    "dilarang",
    "tidak diperkenankan",
    "tidak diizinkan",
    "tidak diperbolehkan",
    "tidak boleh",
    "tidak dapat digunakan",
    "harus dipertahankan",
)
_ADD = ("A1", "A4", "A37", "B4", "C6", "C18", "E31E")
_REPLACE = ("B1",)
_PIN = {  # an amount or condition that must reach the client exactly as the sheet writes it
    "E23": "Izin bekerja dari Kementerian Tenaga Kerja.",
    "E33": "senilai paling sedikit US$130.000 (seratus tiga puluh ribu dolar Amerika) atau setara; atau",
    "E33E": "sekurang-kurangnya US$3.000 (tiga ribu dolar Amerika Serikat) per bulan.",
    "E33F": "sekurang-kurangnya US$3.000 (tiga ribu dolar Amerika Serikat) per bulan.",
    "E33G": "paling sedikit US$60.000 per tahun;",
}


def _cards() -> dict[str, dict]:
    return {
        r["code"]: r
        for fam in ("A", "B", "C", "D", "E23", "E30", "E31", "E33")
        for r in build_rows(fam)
    }


def _row(code: str, **over) -> dict:
    src = _cards()[code]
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
        "requirements": _REQ.get(code, _GENERIC_REQ),
        "restrictions": _RES.get(code, ["stored restriction"]),
        "allowed_activities": ["stored activity"],
        "benefits": [],
        "process_steps": ["stored step", "Bayar PNBP Rp 9.999.999"],
        "tips": [],
        "metadata": {"series": "X"},
        "foreign_eligible": True,
        "last_updated": datetime(2026, 11, 28),
        "created_at": datetime(2026, 11, 1),
        **{k: src[k] for k in _LAW},
    }
    row.update(over)
    return row


# The decree's common bans (STAY, OTHER) end the restrictions of most codes; checked apart.
_COMMON = (
    "Must not stay in Indonesia beyond the period of the stay permit",
    "Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggalnya",
    "Must not carry out other activities than those of this visa, unless a request to combine or "
    "change the type of activity has been made",
    "Dilarang melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian kegiatan dan "
    "haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan",
    "Dilarang melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian kegiatan dan "
    "haknya",
)


def _split(restrictions: list[str]) -> tuple[list[str], list[str]]:
    """(what is served before the decree's common bans, those bans)."""
    head, tail = list(restrictions), []
    while head and head[-1] in _COMMON:
        tail.insert(0, head.pop())
    assert len(tail) == len(set(tail)) and len(tail) <= 2
    return head, tail


def _pre(field: str, out: list[str]) -> list[str]:
    return _split(out)[0] if field == "restrictions" else out


def _served(row: dict) -> dict:
    return knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")


def _stored(row: dict) -> dict:
    return knowledge_visa._to_response(row).model_dump(mode="json")


def _reqs(card: dict) -> list[str]:
    out = []
    for i in card["requirements_verbatim"]:
        text, section = i["text"].strip(), i["section"].strip()
        generic = section.lower() == "pengajuan visa (berkas elektronik)"
        out.append(text if generic else f"{section}: {text}")
    return out


def _bans(card: dict, markers: tuple[str, ...] = _MARKERS) -> list[str]:
    copies = {card.get("allowed_activities"), card.get("definition_verbatim")}
    return [
        p.strip()
        for p in card["prohibited_or_conditions_verbatim"]
        if p not in copies and any(m in " ".join(p.split()).lower() for m in markers)
    ]


# --- b. requirements --------------------------------------------------------------------------


@pytest.mark.parametrize("code", sorted(_REQ))
def test_the_requirements_are_every_item_of_the_sheet_in_order_and_once(code):
    row = _row(code)
    out = _served(row)["requirements"]
    assert out == _reqs(row["law_card"])
    assert len(out) == len(set(out)) and not set(out) & set(_REQ[code])
    assert any(_PIN[code] in item for item in out)


def test_e33_keeps_both_amounts_with_their_condition_and_the_90_days():
    out = " ".join(_served(_row("E33"))["requirements"])
    assert "US$130.000" in out and "US$1.000.000" in out and "paling lama 90 hari" in out
    assert out.count("atau setara; atau") == 2


@pytest.mark.parametrize("code", sorted(_REQ))
def test_the_restrictions_and_steps_of_the_e23_e33_family_stay_stored(code):
    card = dict(_row(code)["law_card"])
    card["prohibited_or_conditions_verbatim"] = ["Dilarang melakukan sesuatu."]
    row = _row(code, law_card=card)
    for field in ("restrictions", "process_steps"):
        assert _pre(field, _served(row)[field]) == _stored(row)[field]


# --- c. restrictions of A1 and B1 -------------------------------------------------------------


@pytest.mark.parametrize("code", _REPLACE)
def test_b1_serves_every_sheet_ban_in_order_and_drops_the_stored_text(code):
    row = _row(code)
    out, _ = _split(_served(row)["restrictions"])
    assert out == _bans(row["law_card"]) and len(out) == 2
    assert out[0].endswith(("fasilitas bebas visa.", "visa kunjungan saat kedatangan."))
    assert "menjual barang atau jasa" in out[1]
    assert not any("Masa berlaku" in s for s in out)
    assert not set(out) & set(_RES[code])


# --- a. ADD mode ------------------------------------------------------------------------------


@pytest.mark.parametrize("code", _ADD)
def test_the_stored_restrictions_stay_and_the_sheets_bans_follow_once(code):
    row = _row(code)
    served = _served(row)["restrictions"]
    out, _ = _split(served)
    assert out == [*_RES[code], *(b for b in _bans(row["law_card"]) if "terkecuali" not in b)]
    assert len(served) == len(set(served))
    assert not any("terkecuali" in s for s in served)


def test_a_sentence_already_stored_is_not_added_again():
    card = _row("C6")["law_card"]
    ban = _bans(card)[0]
    row = _row("C6", restrictions=["No paid work", f"  {ban.upper()} "])
    assert _split(_served(row)["restrictions"])[0] == row["restrictions"]


def test_e31e_gets_the_golden_visa_ban_and_keeps_the_age_and_work_sentences():
    out, _ = _split(_served(_row("E31E"))["restrictions"])
    assert out[:2] == ["No work permitted", "Age restrictions apply"]
    assert out[-1] == (
        "Visa ini tidak dapat digunakan untuk tujuan bergabung dengan pemegang golden visa "
        "sebagai Family Dependant"
    )


@pytest.mark.parametrize("code", ["A36", "E30A", "E30B", "E31F", "E31G", "E31J"])
def test_a36_and_the_two_student_permits_keep_their_stored_restrictions(code):
    row = _row(code)
    assert _split(_served(row)["restrictions"])[0] == _stored(row)["restrictions"] == _RES[code]


@pytest.mark.parametrize("code", ["A1", "A4", "A36", "A37", "B1", "B4", "E31E"])
def test_the_requirements_of_the_a_b_and_e31e_codes_stay_stored(code):
    row = _row(code)
    assert _served(row)["requirements"] == _stored(row)["requirements"]


# --- markers ----------------------------------------------------------------------------------


@pytest.mark.parametrize("marker", ["tidak dapat digunakan", "harus dipertahankan"])
def test_the_two_new_markers_qualify_an_item(marker):
    card = {"prohibited_or_conditions_verbatim": [f"Visa ini {marker} untuk X", "boleh saja"]}
    assert knowledge_visa._restriction_texts(card) == [f"Visa ini {marker} untuk X"]


def test_the_new_markers_change_no_list_already_served_from_the_sheet(monkeypatch):
    new = knowledge_visa._PROHIBITION
    old = tuple(m for m in new if m not in _MARKERS[5:])
    assert len(old) == 5 and set(new) == set(_MARKERS)
    cards = _cards()
    served = [
        c
        for c, f in knowledge_visa._SHEET_LIST_FIELDS.items()
        if "restrictions" in f and c not in _REPLACE
    ]
    assert len(served) == 16  # C1, C22A, D12 and the 13 K1 codes with restrictions
    now = {c: knowledge_visa._restriction_texts(cards[c]["law_card"]) for c in served}
    monkeypatch.setattr(knowledge_visa, "_PROHIBITION", old)
    for code in served:
        assert knowledge_visa._restriction_texts(cards[code]["law_card"]) == now[code], code


def test_a_sheet_sentence_with_its_own_exception_is_never_put_next_to_a_plain_ban():
    for code in ("E31E", "E31F", "E31G", "E31J"):
        assert not any("terkecuali" in s for s in _served(_row(code))["restrictions"]), code
    assert _split(_served(_row("E31E"))["restrictions"])[0] == [
        *_RES["E31E"],
        _bans(_row("E31E")["law_card"])[-1],
    ]
    # replace mode and the lists served from the sheet keep theirs
    assert any("terkecuali" in s for s in _served(_row("E31A"))["restrictions"])
