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
_STALE = ("1x30", "Dilarang melakukan kegiatan bisnis", "1.500.000", "Return ticket", "3-5 hari")


def _law_rows() -> dict[str, dict]:
    return {r["code"]: r for r in build_rows("C")}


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
    assert not any("PNBP" in s for s in out["process_steps"])
    assert out["process_steps"][0].startswith("Orang asing harus memiliki akun di evisa")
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
