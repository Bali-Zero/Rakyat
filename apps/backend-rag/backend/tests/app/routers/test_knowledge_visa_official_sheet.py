"""The public visa routes serve the official sheet's stay facts, and its lists for reviewed codes.

The importer fills the Law columns of visa_types from the verified sheets and never rewrites the
legacy text columns. Two kinds of fact are served from the Law columns on the read routes:
the stay and the sponsor of every single-entry verified row, and the list fields (requirements,
restrictions, process_steps) of the code and field pairs in _SHEET_LIST_FIELDS only (C1 and C22A
first; the later ones are pinned in the K1 and K2 test files), plus the bans appended to the stored
restrictions of _SHEET_RESTRICTIONS_ADD. Everything else is served as stored. The law columns of every row come from the real importer (build_rows); the stored C1
and C22A texts are the production texts of 2026-12-15 (public catalogue data).
"""

from __future__ import annotations

import json
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.deps.database import get_database_pool
from backend.app.routers import knowledge_visa
from backend.services.visa_engine.families.importer import build_rows

_FAMILIES = ("A", "B", "BRIDGING", "C", "D", "E23", "E28", "E30", "E31", "E33")
_LAW_COLUMNS = (
    "law_card",
    "initial_stay_days",
    "extendable",
    "max_total_days",
    "max_total_months",
    "sponsor",
    "entry_type",
)

_PROD = {
    "C1": {
        "duration": "60 days (extendable to 180)",
        "extensions": None,
        "total_stay": None,
        "renewable": True,
        "requirements": [
            "Passport valid for at least 6 months",
            "Proof of funds (bank statement, min USD 2,000)",
            "Return ticket",
            "Recent color photo",
        ],
        "restrictions": [
            "Dilarang bekerja",
            "Dilarang melakukan kegiatan bisnis",
            "Masa tinggal maksimal 60 hari, dapat diperpanjang 1x30 hari",
        ],
        "process_steps": [
            "Apply di evisa.imigrasi.go.id",
            "Upload paspor (valid 6+ bulan), foto, itinerary",
            "Bayar PNBP Rp 1.500.000",
            "Visa terbit dalam 3-5 hari kerja",
        ],
        "metadata": {
            "series": "C",
            "max_stay": "180 days",
            "entry_type": "Single",
            "extendable": True,
            "convertible": True,
            "initial_stay": "60 days",
            "sponsor_required": False,
        },
    },
    "C22A": {
        "duration": "60 days (extendable to 180)",
        "extensions": None,
        "total_stay": None,
        "renewable": True,
        "requirements": [
            "Passport valid for at least 6 months",
            "Letter from academic institution",
        ],
        "restrictions": [
            "Cannot work outside internship scope",
            "Must be affiliated with academic institution",
            "Cannot receive salary from Indonesian companies",
            "Must maintain valid student status",
            "Activities must match internship agreement",
        ],
        "process_steps": [
            "Siapkan surat dari institusi akademik asal",
            "Dapatkan surat penerimaan dari universitas Indonesia",
            "Buat akun di evisa.imigrasi.go.id",
            "Upload dokumen: paspor, surat akademik, foto",
            "Bayar biaya PNBP",
            "Tunggu verifikasi (3-5 hari kerja)",
            "Visa diterbitkan - gunakan dalam 90 hari",
        ],
        "metadata": {
            "series": "C",
            "purpose": "Academic Internship",
            "entry_type": "Single",
            "extendable": True,
            "convertible": True,
            "sponsor_required": True,
        },
    },
}

# What any other code stores: distinctive text, a fee step, a stay line that differs from the sheet.
_GENERIC = {
    "duration": "stored duration",
    "extensions": "stored extensions",
    "total_stay": "stored total",
    "renewable": False,
    "requirements": ["stored requirement one", "stored requirement two"],
    "restrictions": ["stored restriction"],
    "process_steps": ["stored step", "Bayar PNBP Rp 9.999.999", "stored last step"],
    "metadata": {"series": "X", "sponsor_required": True},
}
_SKIP_NEUTRAL = {"id", "code", "name", "category"}


def _all_law_rows() -> dict[str, dict]:
    return {r["code"]: r for fam in _FAMILIES for r in build_rows(fam)}


def _row(code: str, law: bool = True, **over) -> dict:
    stored = _PROD.get(code, _GENERIC)
    row = {
        "id": 1,
        "code": code,
        "name": code,
        "category": "Tourist",
        "processing_time_normal": "6-8 business days",
        "processing_time_express": None,
        "processing_timeline": None,
        "cost_visa": "2.300.000 IDR",
        "cost_extension": None,
        "cost_details": None,
        "allowed_activities": ["stored activity"],
        "benefits": ["stored benefit"],
        "tips": ["stored tip"],
        "foreign_eligible": True,
        "last_updated": datetime(2026, 11, 28),
        "created_at": datetime(2026, 11, 1),
        **stored,
    }
    if law:
        src = _all_law_rows()[code]
        row.update({k: src[k] for k in _LAW_COLUMNS})
    row.update(over)
    return row


def _stored(row: dict) -> dict:
    return knowledge_visa._to_response(row).model_dump(mode="json")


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


def _verified_codes() -> list[str]:
    return [
        c
        for c, r in _all_law_rows().items()
        if r["law_card"].get("status") == "VERIFIED_FROM_SOURCE" and c != "E28G"
    ]


_LISTS = ("requirements", "restrictions", "process_steps")
_NEVER = ("cost_visa", "processing_time_normal", "allowed_activities", "benefits", "tips")


# --- stay and sponsor -------------------------------------------------------------------------


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


@pytest.mark.parametrize("code", _verified_codes())
def test_the_stay_and_sponsor_follow_the_law_columns(code) -> None:
    row = _row(code)
    out, stored = _served(row), _stored(row)
    multiple = str(row["entry_type"] or row["law_card"].get("entry")).upper() == "MULTIPLE"
    for field in _NEVER:
        assert out[field] == stored[field], field
    if multiple:
        for field in ("duration", "total_stay", "extensions", "renewable"):
            assert out[field] == stored[field], field
        assert out["metadata"]["series"] == "X"
        assert "initial_stay" not in out["metadata"] and "max_stay" not in out["metadata"]
    else:
        total = (
            _days(row["max_total_days"])
            if row["max_total_days"]
            else f"{row['max_total_months']} months"
            if row["max_total_months"]
            else stored["total_stay"]
        )
        assert out["total_stay"] == total
        if row["initial_stay_days"]:
            assert out["duration"].startswith(_days(row["initial_stay_days"]))
            assert out["metadata"]["initial_stay"] == _days(row["initial_stay_days"])
        else:
            assert out["duration"] == stored["duration"]
        if row["extendable"] is not None:
            assert out["renewable"] is bool(row["extendable"])
            assert out["metadata"]["extendable"] is bool(row["extendable"])
    stated = (row["law_card"].get("sponsor_required") or {}).get("as_stated_boolean")
    meta = out["metadata"]
    assert meta["sponsor_required"] is (stated if isinstance(stated, bool) else True)
    assert meta.get("sponsor") == row["sponsor"] or row["sponsor"] is None


def test_null_stay_columns_keep_the_stored_duration_and_total_stay() -> None:
    row = _row(
        "C1",
        initial_stay_days=None,
        max_total_days=None,
        max_total_months=None,
        extendable=None,
        total_stay="up to 6 months",
    )
    out = _served(row)
    assert out["duration"] == _PROD["C1"]["duration"]
    assert out["total_stay"] == "up to 6 months"
    assert out["renewable"] is True and out["extensions"] is None


def test_a_card_without_a_stated_sponsor_boolean_keeps_the_stored_value() -> None:
    card = dict(_row("C1")["law_card"])
    card.pop("sponsor_required")
    meta = _served(_row("C1", law_card=card))["metadata"]
    assert meta["sponsor_required"] is False  # stored
    assert meta["sponsor"] == "CONDITIONAL"
    assert _served(_row("C22A"))["metadata"]["sponsor_required"] is True


# --- rows that are not projected --------------------------------------------------------------


def test_a_retired_row_is_served_exactly_as_stored() -> None:
    row = _row(
        "E28G",
        duration="Not applicable",
        renewable=False,
        requirements=["E28G is not a current visa (replaced): see E28A, E28B or E28C"],
        metadata={"retired": True},
    )
    assert row["law_card"]["status"] == "VERIFIED_FROM_SOURCE"
    assert _served(row) == _stored(row)


def _assert_stored_but_the_common_ban(out: dict, stored: dict) -> None:
    """Served as stored, except the decree's common ban that ends the restrictions of any code."""
    head, tail = _split(out["restrictions"])
    assert head == stored["restrictions"] and len(tail) == 1
    assert {**out, "restrictions": head} == stored


@pytest.mark.parametrize("status", ["NOT_FOUND", "TO_VERIFY", None])
def test_a_card_that_is_not_verified_is_served_as_stored(status) -> None:
    card = {**_row("C1")["law_card"], "status": status}
    row = _row("C1", law_card=card)
    _assert_stored_but_the_common_ban(_served(row), _stored(row))


def test_a_row_without_law_columns_is_served_as_stored() -> None:
    row = _row("C1", law=False)
    _assert_stored_but_the_common_ban(_served(row), _stored(row))


@pytest.mark.parametrize(
    "code", [c for c in _verified_codes() if _row(c)["entry_type"] == "MULTIPLE"]
)
def test_a_multiple_entry_row_differs_from_stored_only_in_the_sponsor_metadata(code) -> None:
    row = _row(code)
    out, stored = _served(row), _stored(row)
    out_meta, stored_meta = out.pop("metadata"), stored.pop("metadata")
    out["restrictions"] = _split(out["restrictions"])[0]  # the decree's common bans: their own test
    pinned = set(knowledge_visa._SHEET_LIST_FIELDS.get(code, ()))  # pinned in the K1/K2 tests
    if code in knowledge_visa._SHEET_RESTRICTIONS_ADD:
        pinned.add("restrictions")
    for field in pinned:
        out.pop(field), stored.pop(field)
    assert out == stored
    assert {k: v for k, v in out_meta.items() if k not in ("sponsor", "sponsor_required")} == {
        k: v for k, v in stored_meta.items() if k != "sponsor_required"
    }


# --- list fields: only the allowlist ----------------------------------------------------------


def test_the_allowlist_starts_with_c1_and_c22a_and_serves_all_their_lists() -> None:
    # K1 added more codes: test_knowledge_visa_official_lists_k1.py pins them.
    assert {"C1", "C22A"} <= knowledge_visa._SHEET_LIST_CODES
    assert knowledge_visa._SHEET_LIST_FIELDS["C1"] == set(_LISTS)
    assert knowledge_visa._SHEET_LIST_FIELDS["C22A"] == set(_LISTS)


@pytest.mark.parametrize(
    "code",
    [
        c
        for c in _verified_codes()
        if c not in knowledge_visa._SHEET_LIST_CODES
        and c not in knowledge_visa._SHEET_RESTRICTIONS_ADD
    ],
)
def test_the_list_fields_of_every_other_verified_code_are_the_stored_ones(code) -> None:
    row = _row(code)
    out, stored = _served(row), _stored(row)
    for field in _LISTS:
        assert _pre(field, out[field]) == stored[field], field


def test_e28c_keeps_its_stored_thresholds_with_their_durations() -> None:
    stored = [
        "US$350.000 (masa tinggal 5 tahun)",
        "Masa tinggal 10 tahun: US$700.000; atau US$1.000.000",
    ]
    assert _served(_row("E28C", requirements=stored))["requirements"] == stored


@pytest.mark.parametrize("code", ["E28A", "E33G", "E23"])
def test_the_stored_steps_of_e28a_e33g_and_e23_are_served_untouched(code) -> None:
    steps = ["Masuk dalam 90 hari sejak diterbitkan", "Bayar PNBP dan DKP-TKA (US$100/bulan)"]
    assert _served(_row(code, process_steps=steps))["process_steps"] == steps


# --- C1 ---------------------------------------------------------------------------------------


def test_c1_duration_total_and_extension_follow_the_columns() -> None:
    out = _served(_row("C1"))
    assert out["duration"] == "60 days, extendable up to 180 days in total"
    assert out["total_stay"] == "180 days"
    assert out["extensions"] == "Extendable"
    assert out["renewable"] is True
    assert "1x30" not in json.dumps(out)


def test_c1_requirements_are_the_sheets_without_the_return_ticket() -> None:
    out = _served(_row("C1"))["requirements"]
    assert len(out) == 3 and "6 bulan" in out[0] and "USD2000" in out[1]
    assert not any("Return ticket" in r for r in out)
    assert not any(": " in r.split("\n")[0][:30] for r in out)  # the section is the generic one


def test_c1_restrictions_are_its_two_sheet_prohibitions() -> None:
    out, tail = _split(_served(_row("C1"))["restrictions"])
    assert len(out) == 2 and len(tail) == 1
    assert "dilarang menjual" in out[0] and "Pembicara" in out[1]
    assert "Dilarang melakukan kegiatan bisnis" not in out


def test_c1_steps_lose_only_the_fee_step() -> None:
    out = _served(_row("C1"))["process_steps"]
    assert out == [s for s in _PROD["C1"]["process_steps"] if "PNBP" not in s]


def test_c1_sponsor_is_boolean_false_with_the_conditional_key() -> None:
    meta = _served(_row("C1"))["metadata"]
    assert meta["sponsor_required"] is False and meta["sponsor"] == "CONDITIONAL"
    assert (meta["initial_stay"], meta["max_stay"], meta["series"]) == ("60 days", "180 days", "C")


# --- C22A -------------------------------------------------------------------------------------


def test_c22a_first_stay_is_180_days_with_a_12_month_total() -> None:
    out = _served(_row("C22A"))
    assert out["duration"] == "180 days, extendable up to 12 months in total"
    assert out["total_stay"] == "12 months"
    assert out["metadata"]["initial_stay"] == "180 days"
    assert out["metadata"]["sponsor_required"] is True


def test_c22a_requirements_name_the_special_section() -> None:
    out = _served(_row("C22A"))["requirements"]
    assert len(out) == 5
    assert out[4].startswith("Persyaratan Khusus: surat perjanjian pemagangan")
    assert not any(r.startswith("Pengajuan visa") for r in out[:4])


def test_c22a_restrictions_and_steps() -> None:
    out = _served(_row("C22A"))
    restrictions, tail = _split(out["restrictions"])
    assert len(restrictions) == 1 and "dilarang menjual" in restrictions[0] and len(tail) == 1
    assert out["process_steps"] == _PROD["C22A"]["process_steps"]  # no fee amount in any step


# --- markers and fee steps (unit) -------------------------------------------------------------


@pytest.mark.parametrize(
    "marker",
    ["dilarang", "tidak diperkenankan", "tidak diizinkan", "tidak diperbolehkan", "tidak boleh"],
)
def test_each_prohibition_marker_qualifies_an_item(marker) -> None:
    card = {
        "prohibited_or_conditions_verbatim": [f"Pemegang {marker.upper()} bekerja", "boleh saja"]
    }
    assert knowledge_visa._restriction_texts(card) == [f"Pemegang {marker.upper()} bekerja"]


def test_a_copy_of_the_allowed_activity_is_not_a_restriction() -> None:
    text = "Anda dilarang mengira ini sebuah larangan"
    card = {
        "allowed_activities": text,
        "prohibited_or_conditions_verbatim": [text, "Dilarang bekerja"],
    }
    assert knowledge_visa._restriction_texts(card) == ["Dilarang bekerja"]


def test_fee_steps_are_those_with_pnbp_and_a_digit_or_rp_and_a_digit() -> None:
    steps = ["Bayar PNBP 3 juta", "Biaya Rp 1.500.000", "Biaya Rp. 2", "Bayar biaya PNBP", "Done"]
    assert knowledge_visa._process_steps(steps) == ["Bayar biaya PNBP", "Done"]


# --- routes -----------------------------------------------------------------------------------


def _app(rows: list[dict]) -> FastAPI:
    app = FastAPI()
    app.include_router(knowledge_visa.router)
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=rows[0])
    conn.fetchval = AsyncMock(return_value=None)
    conn.fetch = AsyncMock(
        side_effect=lambda q, *a: [{"category": "Tourist"}] if "DISTINCT" in q else rows
    )
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=conn)
    cm.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=cm)

    async def fake_pool() -> MagicMock:
        return pool

    app.dependency_overrides[get_database_pool] = fake_pool
    return app


async def _get(app: FastAPI, path: str) -> dict:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.get(path)
        assert r.status_code == 200, r.text
        return r.json()


async def test_every_read_route_serves_the_c1_sheet_facts() -> None:
    app = _app([_row("C1")])
    for path in ("/api/knowledge/visa/code/c1", "/api/knowledge/visa/1"):
        body = await _get(app, path)
        blob = json.dumps(body)
        assert "1x30" not in blob and "1.500.000" not in blob and "Return ticket" not in blob
        assert body["duration"] == "60 days, extendable up to 180 days in total"
        assert body["metadata"]["sponsor_required"] is False
    listing = await _get(app, "/api/knowledge/visa/")
    assert listing["items"][0]["restrictions"][0].startswith("Orang Asing")


async def test_a_route_serves_the_stored_lists_of_a_code_outside_the_allowlist() -> None:
    stored = ["US$350.000 (masa tinggal 5 tahun)"]
    body = await _get(_app([_row("E28C", requirements=stored)]), "/api/knowledge/visa/code/E28C")
    assert body["requirements"] == stored
    assert body["restrictions"] == _GENERIC["restrictions"]
    assert body["process_steps"] == _GENERIC["process_steps"]


async def test_put_and_post_return_what_was_stored_not_the_projection(monkeypatch) -> None:
    app = _app([_row("C1")])
    app.dependency_overrides[knowledge_visa.get_admin_user] = lambda: {"role": "admin"}
    monkeypatch.setattr(knowledge_visa, "invalidate_cache", AsyncMock())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        put = await c.put("/api/knowledge/visa/1", json={"duration": "x"})
        post = await c.post(
            "/api/knowledge/visa/", json={"code": "C1", "name": "C1", "category": "Tourist"}
        )
    for r in (put, post):
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["restrictions"] == _PROD["C1"]["restrictions"]
        assert body["duration"] == _PROD["C1"]["duration"]
        assert body["metadata"] == _PROD["C1"]["metadata"]
