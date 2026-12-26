"""The public visa routes serve the official sheet's lists for the codes reviewed in K1.

C1 and C22A were the first; K1 adds the codes and fields below, each read against the real sheet
(build_rows) and the text the route served on 2026-12-15 (public catalogue data, kept short).
A code or field not listed is served as stored, byte for byte.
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
_STORED = {
    "C2": (
        ["Invitation letter from Indonesian company/institution"],
        ["No work permitted", "No business transactions"],
    ),
    "C6": (
        ["Statement from Government/Private institution explaining activities"],
        ["No paid work", "Non-profit activities only"],
    ),
    "C7A": (
        ["Contract or letter from impresario"],
        ["Wajib ada sponsor penyelenggara acara", "Tidak dapat diperpanjang"],
    ),
    "C7B": (
        ["Proof of crew status with performing artist"],
        ["Wajib ada sponsor", "Tidak dapat diperpanjang"],
    ),
    "C7C": (
        ["Portfolio or proof of talent"],
        ["Wajib izin produksi dari Kemkominfo", "Tidak dapat diperpanjang"],
    ),
    "C8A": (["Proof of athlete status"], ["Federation invitation required", "Event duration only"]),
    "C8B": (
        ["Proof of official status"],
        ["Federation invitation required", "Event duration only"],
    ),
    "C10": (
        ["Invitation letter detailing agenda"],
        ["Dilarang bekerja atau menerima gaji dari Indonesia"],
    ),
    "C12": (
        ["Business relationship/intent documentation"],
        ["Cannot enroll in formal study programs", "No work permitted"],
    ),
    "C18": (
        ["Invitation for competency test"],
        ["Maximum 90 days", "Must be sponsored by Indonesian company"],
    ),
    "C22B": (
        ["Enrollment in skills development program"],
        ["Training agreement required", "Cannot receive full salary"],
    ),
    "D1": (
        ["Statement letter from relative or invitation"],
        ["No work permitted", "Max 60 days per visit"],
    ),
    "D2": (["Proof of funds"], ["No work permitted", "Max 60 days per visit"]),
    "D3": (["Proof of funds"], ["No work permitted", "Max 60 days per visit"]),
    "D7": (["Event schedule"], ["Officials only", "Official invitation required"]),
    "D12": (
        ["Business plan or investment intent documentation"],
        ["No work or business transactions", "Maximum 180 days per visit"],
    ),
    "D14": (["Filming permit"], ["Purpose-specific", "Max 60 days per visit"]),
    "D17": (["Company letter"], ["Purpose-specific", "Max 60 days per visit"]),
    "E30A": (
        ["Return/onward ticket"],
        [
            "Dilarang bekerja kecuali part-time dengan izin",
            "Harus aktif mengikuti program pendidikan",
        ],
    ),
    "E30B": (
        ["Return/onward ticket"],
        [
            "Dilarang bekerja kecuali part-time dengan izin",
            "Harus aktif mengikuti program pendidikan",
        ],
    ),
    "E31A": (
        ["Return/onward ticket"],
        ["No work without separate permit", "Marriage certificate required"],
    ),
    "E31F": (["Return/onward ticket"], ["No work without separate permit"]),
    "E31G": (["Return/onward ticket"], ["No work permitted"]),
    "E31J": (["Return/onward ticket"], ["No work permitted", "Age restrictions apply"]),
}
_D12_STEPS = [
    "Siapkan business plan atau investment intent letter",
    "Bukti dana minimal USD 5,000",
    "Buat akun di evisa.imigrasi.go.id",
    "Upload dokumen: paspor, bukti dana, rencana bisnis",
    "Bayar biaya PNBP (7.5M untuk 1 tahun, 10M untuk 2 tahun)",
    "Tunggu verifikasi (7-10 hari kerja)",
    "Visa multiple entry diterbitkan",
]
_FEE_STEP = "Bayar PNBP Rp 9.999.999"

# code -> (a phrase of the sheet's requirements, a phrase of the sheet's prohibitions)
_PINS = {
    "C2": ("Surat keterangan/undangan/korespondensi", "menjual barang atau jasa"),
    "C6": ("rincian kegiatan", "menjual barang atau jasa"),
    "C7A": ("impresariat", "dilarang bekerja dalam hubungan kerja"),
    "C7B": ("kontrak kerja sama penampil", "menampilkan seni"),
    "C8A": ("surat sponsor", None),
    "C8B": ("surat sponsor", None),
    "C10": ("agenda dan materi", "tidak diperbolehkan bekerja dalam hubungan kerja"),
    "C12": ("Tiket kembali", "menjual barang atau jasa"),
    "C18": ("uji coba kemampuan", None),
    "C22B": ("Persyaratan Khusus: surat perjanjian pemagangan", "menjual barang atau jasa"),
    "D1": ("kartu keluarga", "menjual barang atau jasa"),
    "D2": ("kartu keluarga", "supervisi"),
    "D3": ("pengobatan", "menjual barang atau jasa"),
    "D7": ("impresariat", "dilarang bekerja dalam hubungan kerja"),
    "D12": ("USD5000", "menjual barang atau jasa"),
    "D14": ("pengambilan gambar", "menjual barang atau jasa"),
    "D17": ("penyelenggara kegiatan", "menjual barang atau jasa"),
    "E30A": ("institusi pendidikan", "terkecuali diperlukan dalam pekerjaannya"),
    "E30B": ("institusi pendidikan", "terkecuali diperlukan dalam pekerjaannya"),
    "E31A": ("buku nikah", "terkecuali diperlukan dalam pekerjaannya"),
    "E31F": ("Kartu keluarga orangtua", "terkecuali diperlukan dalam pekerjaannya"),
    "E31G": ("pilih salah satu", "terkecuali diperlukan dalam pekerjaannya"),
    "E31J": ("Akta kelahiran saudara kandung", "terkecuali diperlukan dalam pekerjaannya"),
}
_NEW = {c: {"requirements", "restrictions"} for c in _PINS}
_NEW["D12"].add("process_steps")
for _c in ("C6", "C8A", "C8B", "C18", "E30A", "E30B", "E31F", "E31G", "E31J"):
    _NEW[_c] = {"requirements"}
# The prohibitions of the decree that the official sheet of the code leaves out (Keputusan Menteri
# Imigrasi dan Pemasyarakatan M.IP-08.GR.01.01 of 2 May 2025, annex), served after the sheet's own.
_DECREE = {
    "C2": [
        "Dilarang melakukan pengawasan kegiatan produksi terhadap produsen/penjual (rapat, "
        "presentasi, paparan, melihat, atau sejenisnya) secara terus menerus",
        "Dilarang mengoperasikan, memperbaiki, atau memasang mesin",
    ],
    "C7A": ["Dilarang menjual barang atau jasa"],
    "C7B": [
        "Dilarang menjual barang atau jasa",
        "Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia",
    ],
    "C10": ["Dilarang menjual barang atau jasa secara langsung"],
    "D7": [
        "Dilarang mempertunjukkan seni, budaya, atau perilaku yang tidak sesuai dengan peraturan "
        "perundang-undangan atau norma yang berlaku",
        "Dilarang menjual barang atau jasa",
    ],
}
# test_knowledge_visa_d7_pay.py: the pay sentence of the D7 sheet is served as the decree's ban 4.
_D7_SHEET = (
    "Orang Asing dengan izin tinggal dari Visa D7 diperkenankan menerima imbalan atau fasilitas atas "
    "atas aktivitasnya. Namun dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi "
    "di Indonesia"
)
_D7_BAN = "Dilarang bekerja dalam hubungan kerja dengan perorangan atau korporasi di Indonesia"
_LEFT_OUT = [
    (c, f)
    for c in _STORED
    for f in ("requirements", "restrictions", "process_steps")
    if f not in _NEW.get(c, ())
    and not (f == "restrictions" and c in knowledge_visa._SHEET_RESTRICTIONS_ADD)  # K2 pins them
]
_PROJECTED = [(c, f) for c, fields in _NEW.items() for f in sorted(fields)]


def _cards() -> dict[str, dict]:
    return {r["code"]: r for fam in ("C", "D", "E30", "E31") for r in build_rows(fam)}


def _row(code: str, **over) -> dict:
    reqs, restr = _STORED[code]
    steps = _D12_STEPS if code == "D12" else ["stored step", _FEE_STEP]
    src = _cards()[code]
    row = {
        "id": 1,
        "code": code,
        "name": code,
        "category": "Tourist",
        "duration": "stored duration",
        "extensions": None,
        "total_stay": None,
        "renewable": False,
        "processing_time_normal": "3-5 business days",
        "processing_time_express": None,
        "processing_timeline": None,
        "cost_visa": "stored cost",
        "cost_extension": None,
        "cost_details": None,
        "requirements": reqs,
        "restrictions": restr,
        "allowed_activities": ["stored activity"],
        "benefits": ["stored benefit"],
        "process_steps": steps,
        "tips": ["stored tip"],
        "metadata": {"series": "X"},
        "foreign_eligible": True,
        "last_updated": datetime(2026, 11, 28),
        "created_at": datetime(2026, 11, 1),
        **{k: src[k] for k in _LAW},
    }
    row.update(over)
    return row


# The decree's own bans on staying beyond the permit and on other activities (said at the END of
# the restrictions of most codes, STAY then OTHER). The tests below check the part served before
# them exactly as they did, and these bans apart (test_knowledge_visa_common_sentence.py).
_COMMON = (
    "Must not stay in Indonesia beyond the period of the stay permit",
    "Dilarang tinggal di wilayah Indonesia melebihi jangka waktu izin tinggalnya",
    "Must not carry out other activities than those of this visa, unless a request to combine or "
    "change the type of activity has been made",
    "Dilarang melakukan kegiatan lain selain jenis kegiatannya sesuai dengan uraian kegiatan dan "
    "haknya, kecuali telah melakukan pengajuan rangkap jenis kegiatan atau perubahan jenis kegiatan",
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


_MARKERS = (
    "dilarang",
    "tidak diperkenankan",
    "tidak diizinkan",
    "tidak diperbolehkan",
    "tidak boleh",
)


def _expected(card: dict, field: str) -> list[str]:
    """Every item of the sheet that the route must serve, in order, derived without the router."""
    if field == "requirements":
        out = []
        for item in card["requirements_verbatim"]:
            text, section = item["text"].strip(), item["section"].strip()
            generic = section.lower() == "pengajuan visa (berkas elektronik)"
            out.append(text if generic else f"{section}: {text}")
        return out
    copies = {card.get("allowed_activities"), card.get("definition_verbatim")}
    return [
        p.strip()
        for p in card["prohibited_or_conditions_verbatim"]
        if p not in copies and any(m in " ".join(p.split()).lower() for m in _MARKERS)
    ]


def _sheet_items(card: dict, field: str) -> list[str]:
    if field == "requirements":
        return [i["text"].strip() for i in card["requirements_verbatim"]]
    return [t.strip() for t in card["prohibited_or_conditions_verbatim"]]


@pytest.mark.parametrize(("code", "field"), _PROJECTED)
def test_the_field_is_the_sheets_and_says_nothing_the_sheet_and_the_stored_text_do_not(code, field):
    row = _row(code)
    out = _served(row)[field]
    if field == "restrictions":
        out, _ = _split(out)
    assert out and out != _stored(row)[field]
    if field == "process_steps":
        assert out == [s for s in _D12_STEPS if "PNBP" not in s]
        return
    if field == "restrictions" and code in _DECREE:
        own = len(out) - len(_DECREE[code])
        assert out[own:] == _DECREE[code]
        out = out[:own]
    if field == "restrictions" and code == "D7":
        assert out[0] == _D7_BAN
        out = [_D7_SHEET, *out[1:]]
    assert out == _expected(row["law_card"], field)  # all of them, in order, once
    sheet = _sheet_items(row["law_card"], field)
    for item in out:
        head, _, rest = item.partition(": ")
        bare = rest if head.lower() == "persyaratan khusus" else item
        assert bare in sheet, item
    pin = _PINS[code][0 if field == "requirements" else 1]
    assert any(pin in item for item in out)
    assert not set(out) & set(_stored(row)[field])


@pytest.mark.parametrize(("code", "field"), _LEFT_OUT)
def test_a_code_or_field_left_out_is_served_as_stored(code, field):
    card = dict(_row(code)["law_card"])
    # Give the sheet an item that would qualify as a prohibition, so only the allowlist holds it.
    card["prohibited_or_conditions_verbatim"] = ["Dilarang melakukan sesuatu."]
    row = _row(code, law_card=card)
    assert _pre(field, _served(row)[field]) == _stored(row)[field]


def test_the_allowlist_is_c1_c22a_and_the_k1_codes_with_their_fields():
    assert set(knowledge_visa._SHEET_LIST_CODES) >= {"C1", "C22A", *_NEW}
    for code, fields in _NEW.items():
        assert knowledge_visa._SHEET_LIST_FIELDS[code] == fields


def test_a_permission_in_the_prohibited_list_is_not_served_as_a_prohibition():
    for code in ("C7B", "C10", "D1"):
        out = _served(_row(code))["restrictions"]
        assert not any(s.startswith(("Orang Asing tanpa", "Masa berlaku")) for s in out), code
    assert not any("diperkenankan" in s for s in _served(_row("C7B"))["restrictions"])
    assert knowledge_visa._restriction_texts(_row("C8A")["law_card"]) == []


def test_c10_keeps_the_permission_with_its_ban_in_one_sentence():
    sentence = _served(_row("C10"))["restrictions"][0]
    assert "diperkenankan menerima imbalan" in sentence
    assert "tidak diperbolehkan bekerja dalam hubungan kerja" in sentence


def test_the_decree_adds_to_the_five_codes_and_to_no_other():
    assert set(knowledge_visa._DECREE_RESTRICTIONS) == set(_DECREE)
    for code in _STORED:
        out = _served(_row(code))["restrictions"]
        assert len(out) == len(set(out)), code
        if code not in _DECREE and code not in knowledge_visa._SHEET_RESTRICTIONS_ADD:
            card = _row(code)["law_card"]
            sheet = _expected(card, "restrictions")
            assert _split(out)[0] in (sheet, _stored(_row(code))["restrictions"]), code


@pytest.mark.parametrize("code", sorted(_DECREE))
def test_a_missing_ban_of_the_decree_is_not_in_the_sheet(code):
    """The day the official page says it, the sentence here is a repetition and must go."""
    sheet = " ".join(" ".join(_sheet_items(_row(code)["law_card"], "restrictions")).lower().split())
    words = {
        "C2": ("secara terus menerus", "memasang mesin"),
        "C7A": ("menjual", "penjualan"),
        "C7B": ("menjual", "penjualan", "hubungan kerja"),
        "C10": ("menjual", "penjualan"),
        "D7": ("menjual", "penjualan", "norma yang berlaku"),
    }[code]
    assert not any(w in sheet for w in words)


@pytest.mark.parametrize("code", sorted(_DECREE))
def test_a_sheet_without_prohibitions_leaves_the_stored_ones_and_no_decree_sentence(code):
    card = dict(_row(code)["law_card"])
    card["prohibited_or_conditions_verbatim"] = ["Masa berlaku visa 60 hari"]  # no prohibition
    row = _row(code, law_card=card)
    out, _ = _split(_served(row)["restrictions"])
    assert out == _stored(row)["restrictions"]
    assert not set(_DECREE[code]) & set(_served(row)["restrictions"])


@pytest.mark.parametrize("code", sorted(_DECREE))
def test_a_lower_case_code_gets_the_decree_sentences_too(code):
    upper = _served(_row(code))["restrictions"]
    assert _served({**_row(code), "code": code.lower()})["restrictions"] == upper
    head = _split(upper)[0]
    assert head[len(head) - len(_DECREE[code]) :] == _DECREE[code]


@pytest.mark.parametrize("code", sorted(_DECREE))
def test_without_a_usable_sheet_the_stored_restrictions_stay_and_only_the_common_bans_follow(code):
    row = _row(code, law_card=None)
    out = _served(row)["restrictions"]
    head, tail = _split(out)  # no decree sentence of _DECREE_RESTRICTIONS, but the common bans
    assert head == _stored(row)["restrictions"] and len(tail) >= 1


def test_d12_steps_lose_only_the_fee_step_and_keep_their_order():
    out = _served(_row("D12"))["process_steps"]
    assert out == _D12_STEPS[:4] + _D12_STEPS[5:]
    assert not any("7.5M" in s or "PNBP" in s for s in out)


def test_c7c_is_not_projected_at_all():
    row = _row("C7C")
    out, stored = _served(row), _stored(row)
    for field in ("requirements", "restrictions", "process_steps"):
        assert _pre(field, out[field]) == stored[field]
    assert len(out["restrictions"]) - len(stored["restrictions"]) == 1  # only the STAY ban


@pytest.mark.parametrize(
    ("code", "kept"),
    [
        ("E31J", ["No work permitted", "Age restrictions apply"]),
        ("E31G", ["No work permitted"]),
        ("E31F", ["No work without separate permit"]),
        ("E30A", ["Dilarang bekerja kecuali part-time dengan izin"]),
        ("E30B", ["Dilarang bekerja kecuali part-time dengan izin"]),
    ],
)
def test_the_family_and_student_permits_keep_the_stored_sentence_on_work(code, kept):
    out = _split(_served(_row(code))["restrictions"])[0]
    assert out[: len(kept)] == kept
