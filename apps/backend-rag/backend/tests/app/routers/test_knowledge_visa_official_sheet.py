"""The public visa routes serve the official sheet's facts for a code that carries one.

The importer fills the Law columns of visa_types from the verified sheets and never rewrites the
legacy text columns, so production kept legacy text that contradicts the sheet (C1: «1x30 hari»,
«Dilarang melakukan kegiatan bisnis», PNBP Rp 1.500.000, «Return ticket», sponsor not required).
The law rows below come from the real importer output (law/C/C1.json, law/C/C22A.json); only the
legacy columns are hand-written, copied from what the route served.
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

_LEGACY_C1 = {
    "duration": "60 days (extendable to 180)",
    "extensions": None,
    "total_stay": None,
    "renewable": True,
    "processing_time_normal": "6-8 business days",
    "processing_time_express": None,
    "processing_timeline": None,
    "cost_visa": "2.300.000 IDR",
    "cost_extension": None,
    "cost_details": None,
    "requirements": ["Passport valid 6 months", "Return ticket"],
    "restrictions": [
        "Masa tinggal maksimal 60 hari, dapat diperpanjang 1x30 hari",
        "Dilarang melakukan kegiatan bisnis",
    ],
    "allowed_activities": ["Tourism"],
    "benefits": ["Fast"],
    "process_steps": ["Bayar PNBP Rp 1.500.000", "Visa terbit dalam 3-5 hari kerja"],
    "tips": [],
    "foreign_eligible": True,
    "metadata": {"series": "C", "sponsor_required": False, "max_stay": "180 days"},
}
_STALE = ("1x30", "Dilarang melakukan kegiatan bisnis", "1.500.000", "Return ticket")


_FAMILIES = ("A", "B", "BRIDGING", "C", "D", "E23", "E28", "E30", "E31", "E33")


def _all_law_rows() -> dict[str, dict]:
    return {r["code"]: r for fam in _FAMILIES for r in build_rows(fam)}


def _law_rows() -> dict[str, dict]:
    return _all_law_rows()


def _row(code: str, law: bool = True, **over) -> dict:
    row = {
        "id": 1,
        "code": code,
        "name": code,
        "category": "Tourist",
        "last_updated": datetime(2026, 11, 28),
        "created_at": datetime(2026, 11, 1),
        **_LEGACY_C1,
    }
    if law:
        src = _law_rows()[code]
        for key in (
            "law_card",
            "initial_stay_days",
            "extendable",
            "max_total_days",
            "max_total_months",
            "sponsor",
            "entry_type",
        ):
            row[key] = src[key]
    row.update(over)
    return row


def test_c1_serves_the_sheet_not_the_stale_legacy_text() -> None:
    out = knowledge_visa._to_response(_row("C1"), project_law=True).model_dump(mode="json")
    blob = json.dumps(out, ensure_ascii=False)
    for stale in _STALE:
        assert stale not in blob
    assert out["duration"] == "60 days, extendable up to 180 days in total"
    assert out["total_stay"] == "180 days"
    assert out["restrictions"][0].startswith(
        "Orang Asing dengan izin tinggal dari visa ini dilarang menjual"
    )
    assert any("Pembicara" in r for r in out["restrictions"])
    assert len(out["requirements"]) == 3 and "6 bulan" in out["requirements"][0]
    # No sheet steps on C1: the stored steps stay, minus the one that states a fee.
    assert out["process_steps"] == ["Visa terbit dalam 3-5 hari kerja"]
    assert out["allowed_activities"] == ["Tourism"]  # served as stored
    assert out["metadata"]["sponsor_required"] is False  # boolean, the sheet's stated value
    assert out["metadata"]["sponsor"] == "CONDITIONAL"
    assert out["metadata"]["initial_stay"] == "60 days"
    assert out["metadata"]["max_stay"] == "180 days"
    assert out["metadata"]["series"] == "C"  # legacy keys the sheet does not govern survive
    # Bali Zero's own price and operational estimate are not sheet facts.
    assert out["cost_visa"] == "2.300.000 IDR"
    assert out["processing_time_normal"] == "6-8 business days"


def test_the_legacy_text_is_what_the_row_would_have_served_without_the_projection() -> None:
    legacy = knowledge_visa._to_response(_row("C1", law=False)).model_dump(mode="json")
    blob = json.dumps(legacy, ensure_ascii=False)
    for stale in _STALE:
        assert stale in blob


def test_c22a_first_stay_is_180_days_not_the_legacy_60() -> None:
    row = _row("C22A", duration="60 days (extendable to 180)")
    out = knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")
    assert out["duration"].startswith("180 days, extendable")
    assert "60 days" not in out["duration"]
    assert out["total_stay"] == "12 months"
    assert out["metadata"]["initial_stay"] == "180 days"
    assert out["metadata"]["sponsor_required"] is True


def test_a_card_without_a_stated_sponsor_boolean_keeps_the_legacy_value() -> None:
    card = dict(_row("C1")["law_card"])
    card.pop("sponsor_required")
    out = knowledge_visa._to_response(_row("C1", law_card=card), project_law=True)
    assert out.metadata["sponsor_required"] is False  # legacy value
    assert out.metadata["sponsor"] == "CONDITIONAL"


def test_a_row_without_law_columns_is_served_unchanged() -> None:
    row = _row("C1", law=False)
    out = knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")
    assert out["duration"] == row["duration"]
    assert out["restrictions"] == row["restrictions"]
    assert out["requirements"] == row["requirements"]
    assert out["process_steps"] == row["process_steps"]
    assert out["metadata"] == row["metadata"]


@pytest.mark.parametrize("status", ["NOT_FOUND", "TO_VERIFY", None])
def test_a_card_that_is_not_verified_does_not_project(status) -> None:
    card = {**_row("C1")["law_card"], "status": status}
    out = knowledge_visa._to_response(_row("C1", law_card=card), project_law=True).model_dump(
        mode="json"
    )
    assert out["restrictions"] == _LEGACY_C1["restrictions"]
    assert out["duration"] == _LEGACY_C1["duration"]


def test_the_card_and_metadata_may_arrive_as_json_strings() -> None:
    base = _row("C1")
    row = _row(
        "C1", law_card=json.dumps(base["law_card"]), metadata=json.dumps(_LEGACY_C1["metadata"])
    )
    out = knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")
    assert out["metadata"]["sponsor_required"] is False
    assert out["metadata"]["sponsor"] == "CONDITIONAL"
    assert out["restrictions"] == knowledge_visa._to_response(base, project_law=True).restrictions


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


async def test_by_code_by_id_and_list_all_serve_the_sheet() -> None:
    app = _app([_row("C1")])
    for path in ("/api/knowledge/visa/code/c1", "/api/knowledge/visa/1"):
        body = await _get(app, path)
        assert "1x30" not in json.dumps(body)
        assert body["duration"] == "60 days, extendable up to 180 days in total"
    listing = await _get(app, "/api/knowledge/visa/")
    assert listing["items"][0]["restrictions"][0].startswith("Orang Asing")
    assert "Return ticket" not in json.dumps(listing)


async def test_put_and_post_return_what_was_stored_not_the_projection(monkeypatch) -> None:
    stored = _row("C1")
    app = _app([stored])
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
        assert body["restrictions"] == _LEGACY_C1["restrictions"]
        assert body["duration"] == _LEGACY_C1["duration"]
        assert body["metadata"] == _LEGACY_C1["metadata"]


def _stored(row: dict) -> dict:
    return knowledge_visa._to_response(row).model_dump(mode="json")


def _served(row: dict) -> dict:
    return knowledge_visa._to_response(row, project_law=True).model_dump(mode="json")


def test_a_retired_row_is_served_as_stored() -> None:
    legacy = {
        "name": "E28G",
        "duration": "Not applicable",
        "renewable": False,
        "requirements": ["E28G is not a current visa (replaced): see E28A, E28B or E28C"],
        "restrictions": [],
        "process_steps": [],
        "metadata": {"retired": True, "replaced_by": ["E28A", "E28B", "E28C"]},
    }
    row = _row("E28G", **legacy)
    assert row["law_card"]["status"] == "VERIFIED_FROM_SOURCE"  # the real card, and it is verified
    assert _served(row) == _stored(row)
    assert _served(row)["renewable"] is False
    assert "not a current visa" in _served(row)["requirements"][0]


def test_every_verified_card_yields_restrictions_that_are_prohibitions() -> None:
    checked = 0
    for code, src in _all_law_rows().items():
        row = _row(code)
        card = src["law_card"]
        if card.get("status") != "VERIFIED_FROM_SOURCE":
            continue
        checked += 1
        out = _served(row)
        if out["restrictions"] == _LEGACY_C1["restrictions"]:
            continue  # nothing usable on the sheet: stored restrictions
        forbidden = {
            knowledge_visa._norm(x)
            for x in (card.get("allowed_activities"), card.get("definition_verbatim"))
            if isinstance(x, str)
        }
        for r in out["restrictions"]:
            low = knowledge_visa._norm(r)
            assert low not in forbidden, (code, r)
            assert any(w in low for w in knowledge_visa._PROHIBITION), (code, r)
    assert checked >= 50


def test_e30a_does_not_serve_its_allowed_activity_as_a_restriction() -> None:
    card = _all_law_rows()["E30A"]["law_card"]
    assert card["allowed_activities"] in card["prohibited_or_conditions_verbatim"]  # the card slip
    out = _served(_row("E30A"))
    assert card["allowed_activities"] not in out["restrictions"]
    assert len(out["restrictions"]) == 1 and out["restrictions"][0].startswith("Anda dilarang")


def test_c8a_whose_only_entry_is_a_permission_serves_the_stored_restrictions() -> None:
    card = _all_law_rows()["C8A"]["law_card"]
    assert any("diperkenankan" in t for t in card["prohibited_or_conditions_verbatim"])
    out = _served(_row("C8A"))
    assert out["restrictions"] == _LEGACY_C1["restrictions"]


@pytest.mark.parametrize("code", ["D1", "D12"])
def test_a_multiple_entry_row_serves_every_stay_field_as_stored(code) -> None:
    stored = {
        "duration": "60 days per entry (1/2/5 year validity)",
        "total_stay": "5 years",
        "extensions": "per entry only",
        "renewable": False,
        "metadata": {"series": "D", "initial_stay": "60 days", "max_stay": "60 days"},
    }
    row = _row(code, **stored)
    assert row["law_card"]["entry"] == "multiple" and row["max_total_days"]
    out = _served(row)
    for field in ("duration", "total_stay", "extensions", "renewable"):
        assert out[field] == stored[field], field
    meta = out["metadata"]
    assert (meta["initial_stay"], meta["max_stay"]) == ("60 days", "60 days")
    assert "extendable" not in meta
    # what the sheet governs besides the stay is still projected
    assert meta["sponsor"] == row["sponsor"]
    assert out["requirements"] != _LEGACY_C1["requirements"]


@pytest.mark.parametrize("code", ["D1", "D12"])
def test_d_family_serves_only_its_real_prohibition_not_the_stateless_condition(code) -> None:
    card = _all_law_rows()[code]["law_card"]
    condition = card["prohibited_or_conditions_verbatim"][0]
    assert "dilarang" not in condition.casefold()  # a condition on stateless travellers
    out = _served(_row(code))
    assert condition not in out["restrictions"]
    assert len(out["restrictions"]) == 1 and "dilarang menjual" in out["restrictions"][0]


def test_c1_serves_exactly_its_two_sheet_prohibitions() -> None:
    out = _served(_row("C1"))
    assert len(out["restrictions"]) == 2
    assert "dilarang menjual" in out["restrictions"][0]
    assert "Pembicara" in out["restrictions"][1]


def test_official_application_steps_replace_the_stored_ones() -> None:
    legacy_steps = ["Step one", "Bayar PNBP Rp 1.000.000", "Step three", "Step four", "Step five"]
    out = _served(_row("E28A", process_steps=legacy_steps))
    card = _all_law_rows()["E28A"]["law_card"]
    assert card["proses_pengajuan_verbatim"]
    assert out["process_steps"] != legacy_steps
    assert any(
        "pemeriksaan" in step.lower() or "persetujuan" in step.lower()
        for step in out["process_steps"]
    )
    assert all(step == step.strip() and step for step in out["process_steps"])


def test_stored_steps_that_state_a_fee_are_dropped_the_others_kept() -> None:
    steps = [
        "Upload",
        "Bayar PNBP 3 juta",
        "Biaya Rp 1.500.000",
        "Biaya Rp. 2",
        "Pay the PNBP fee",
        "Done",
    ]
    out = _served(_row("C1", process_steps=steps))
    assert out["process_steps"] == ["Upload", "Pay the PNBP fee", "Done"]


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
    assert out["duration"] == _LEGACY_C1["duration"]
    assert out["total_stay"] == "up to 6 months"


async def test_routes_serve_stored_text_for_retired_and_multiple_entry_rows() -> None:
    d1 = _row("D1", duration="60 days per entry (1/2/5 year validity)")
    e28g = _row("E28G", requirements=["E28G is not a current visa"], metadata={"retired": True})
    for row in (d1, e28g):
        body = await _get(_app([row]), f"/api/knowledge/visa/code/{row['code']}")
        assert body["duration"] == row["duration"]
    assert (await _get(_app([e28g]), "/api/knowledge/visa/code/E28G"))["requirements"] == [
        "E28G is not a current visa"
    ]
    body = await _get(
        _app([_row("C1", process_steps=["Bayar PNBP Rp 1.500.000", "Done"])]),
        "/api/knowledge/visa/1",
    )
    assert body["process_steps"] == ["Done"]
