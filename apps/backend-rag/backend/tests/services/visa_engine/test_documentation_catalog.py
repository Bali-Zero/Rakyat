"""The source-stamped document catalogue: AVAILABLE only where an official page was read."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from backend.scripts.visa_engine.portal_read_receipt import fingerprint, visible_text
from backend.services.visa_engine.api_models import CandidateDocumentationDTO
from backend.services.visa_engine.documentation_catalog import (
    UNKNOWN_REASON_CODE,
    catalogue_codes,
    documentation_for,
)

# Reused as module fixtures: the signed seq-29 pack and the census walks' displays.
from backend.tests.services.visa_engine.test_evaluate_path_display import (  # noqa: F401
    candidate_displays,
    signed_seq29_pack,
)

_REPO_ROOT = Path(__file__).resolve().parents[6]
_CATALOGUE = _REPO_ROOT / "apps/backend-rag/backend/data/bali_zero_documentation_catalog_2026.json"
_HISTORICAL_RECEIPTS = _REPO_ROOT / "research/visa/2026-10-14-e33-documents/e33-documents.receipts.jsonl"
_NEW_RECEIPTS = (
    _REPO_ROOT
    / "apps/backend-rag/backend/tests/services/visa_engine/fixtures/documentation_catalog/C2-C12-D12.receipts.jsonl"
)
_TOURIST_RECEIPTS = (
    _REPO_ROOT
    / "apps/backend-rag/backend/tests/services/visa_engine/fixtures/documentation_catalog/B1-C1.receipts.jsonl"
)
_EXCERPT_CODES = {"B1", "C1", "C2", "C12", "D12"}
_CONDITIONAL_REENTRY_CODES = {"C2", "C12", "D12"}
# The pack freshness max age (one year): a page read older than this must be read again.
_MAX_AGE_SECONDS = 31536000
_EXPECTED_CODES = {"B1", "C1", "C2", "C12", "D12", "E33", "E33A", "E33B", "E33C", "E33E", "E33F", "E33G"}
_OBSERVED = "2026-10-14T01:00:00+00:00"


def _raw() -> dict[str, Any]:
    return json.loads(_CATALOGUE.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).lower()


def test_catalogue_covers_exactly_the_verified_products() -> None:
    assert catalogue_codes() == _EXPECTED_CODES
    assert set(_raw()["products"]) == _EXPECTED_CODES


def test_every_item_has_both_languages_and_every_product_lists_a_document() -> None:
    for code, row in _raw()["products"].items():
        assert row["requirements"] or row["checklist"], code
        for item in [*row["requirements"], *row["checklist"]]:
            assert set(item) == {"en", "id", "page_quote"}, (code, item)
            assert item["en"].strip() and item["id"].strip() and item["page_quote"].strip()
            assert item["en"] != item["id"], (code, item)


def test_every_product_is_stamped_with_an_official_page_a_time_and_a_fingerprint() -> None:
    for code, row in _raw()["products"].items():
        assert (
            row["canonical_url"] == f"https://www.imigrasi.go.id/wna/daftar-visa-indonesia/{code}"
        )
        assert datetime.fromisoformat(row["fetched_at"].replace("Z", "+00:00")).tzinfo is not None
        assert re.fullmatch(r"[0-9a-f]{64}", row["content_sha256"]), code


def test_stamps_agree_with_the_saved_pages_and_the_read_receipts() -> None:
    receipts = {
        json.loads(line)["canonical_url"]: json.loads(line)
        for receipts_path in (_HISTORICAL_RECEIPTS, _NEW_RECEIPTS, _TOURIST_RECEIPTS)
        for line in receipts_path.read_text(encoding="utf-8").splitlines()
    }
    for code, row in _raw()["products"].items():
        receipt = receipts[row["canonical_url"]]
        assert receipt["http_status"] == 200 and receipt["key_phrase_found"] is True
        assert receipt["fetched_at"] == row["fetched_at"], code
        assert receipt["visible_text_sha256"] == row["content_sha256"], code
        page = (_REPO_ROOT / row["text_file"]).read_text(encoding="utf-8")
        if code in _EXCERPT_CODES:
            # Public extracts keep the relevant visible wording compact; their receipt retains
            # the fingerprint of the complete official page observed at the same time.
            assert page.strip(), code
        else:
            # The historical saved text re-derives the fingerprint: the stamp is not free-floating.
            assert fingerprint(page.rstrip("\n")) == row["content_sha256"], code
            assert visible_text(page) == page.rstrip("\n")


def test_every_item_quotes_the_saved_official_page_verbatim() -> None:
    for code, row in _raw()["products"].items():
        page = _norm((_REPO_ROOT / row["text_file"]).read_text(encoding="utf-8"))
        for item in [*row["requirements"], *row["checklist"]]:
            assert _norm(item["page_quote"]) in page, (code, item["page_quote"])


def test_no_vendor_only_item_is_listed() -> None:
    blob = json.dumps(_raw()["products"], ensure_ascii=False).lower()
    for banned in ("health insurance", "asuransi", "helper", "pembantu", "domestic"):
        assert banned not in blob, banned


def test_stale_guard_fails_when_a_page_was_read_more_than_one_year_ago() -> None:
    now = datetime.now(timezone.utc)
    for code, row in _raw()["products"].items():
        fetched = datetime.fromisoformat(row["fetched_at"].replace("Z", "+00:00"))
        age = (now - fetched).total_seconds()
        assert 0 <= age <= _MAX_AGE_SECONDS, (
            f"{code} page read {age:.0f}s ago is in the future or exceeds the "
            f"{_MAX_AGE_SECONDS}s freshness max age: re-read the official page and re-stamp "
            "the catalogue"
        )


@pytest.mark.parametrize("code", ["E31B", "E31A", "D2", "E28A", "E30", "BRIDGING", "XX9"])
def test_codes_outside_the_catalogue_stay_unknown(code: str) -> None:
    block = documentation_for(code, _OBSERVED)
    assert block == {
        "status": "UNKNOWN",
        "reason_code": UNKNOWN_REASON_CODE,
        "observed_at": _OBSERVED,
        "requirements": [],
        "checklist": [],
    }
    CandidateDocumentationDTO.model_validate(block)


@pytest.mark.parametrize("code", sorted(_EXPECTED_CODES))
def test_catalogue_codes_are_available_and_dto_valid(code: str) -> None:
    block = documentation_for(code, _OBSERVED)
    assert block["status"] == "AVAILABLE"
    dto = CandidateDocumentationDTO.model_validate(block)
    assert all(item.en and item.id for item in [*dto.requirements, *dto.checklist])


def test_the_catalogue_returns_copies_not_the_shared_snapshot() -> None:
    first = documentation_for("E33F", _OBSERVED)
    first["requirements"].append({"en": "x", "id": "y"})  # type: ignore[union-attr]
    assert {"en": "x", "id": "y"} not in documentation_for("E33F", _OBSERVED)["requirements"]  # type: ignore[operator]


def test_e33_family_figures_are_the_pages_own() -> None:
    flat = {
        code: json.dumps(documentation_for(code, _OBSERVED), ensure_ascii=False)
        for code in _EXPECTED_CODES
    }
    assert "USD 2,000" in flat["E33"] and "USD 130,000" in flat["E33"]
    assert "USD 1,000,000" in flat["E33"]
    assert "USD 50,000" in flat["E33E"] and "USD 3,000 per month" in flat["E33E"]
    assert "USD 3,000 per month" in flat["E33F"] and "surat penjaminan" in flat["E33F"].lower()
    assert "GPA of at least 3.5" in flat["E33B"] and "top 100" in flat["E33B"]
    assert "central government" in flat["E33C"]
    assert "USD 60,000 per year" in flat["E33G"] and "company established outside" in flat["E33G"]


def test_an_e33f_persona_carries_available_with_the_penjamin_letter(
    candidate_displays: list[tuple[Any, Any, dict[str, Any]]],  # noqa: F811
) -> None:
    e33f = [
        shown
        for _d, _c, display in candidate_displays
        for shown in display["candidates"]
        if shown["product_code"] == "E33F"
    ]
    assert e33f
    for shown in e33f:
        documentation = shown["documentation"]
        assert documentation["status"] == "AVAILABLE"
        assert documentation["reason_code"] == "OFFICIAL_IMIGRASI_DOCUMENT_CHECKLIST"
        assert any(
            "sponsorship letter" in item["en"].lower() and "surat penjaminan" in item["id"].lower()
            for item in documentation["requirements"]
        )


def test_available_exactly_where_the_catalogue_verifies_and_unknown_everywhere_else(
    candidate_displays: list[tuple[Any, Any, dict[str, Any]]],  # noqa: F811
) -> None:
    seen: set[str] = set()
    for _d, _c, display in candidate_displays:
        for shown in display["candidates"]:
            code = shown["product_code"]
            seen.add(code)
            documentation = shown["documentation"]
            if code in _EXPECTED_CODES:
                assert documentation["status"] == "AVAILABLE", code
            else:
                assert documentation["status"] == "UNKNOWN", code
                assert documentation["reason_code"] == UNKNOWN_REASON_CODE
                assert documentation["requirements"] == [] and documentation["checklist"] == []
    # The census reaches both sides: an E31B persona shows none, every E33-family code shows its list.
    assert "E31B" in seen and (_EXPECTED_CODES - _EXCERPT_CODES) <= seen


# The approved EN/ID pairs for the items whose two languages must say the same thing.
_TRAVEL_PAIRS = {
    "Riwayat perjalanan dan rencana perjalanan (itinerary)": "Travel history and travel plan (itinerary)",
    "Riwayat perjalanan (itinerary)": "Travel history (itinerary)",
    "rencana perjalanan (travel itinerary).": "Travel itinerary",
}


def test_the_travel_items_pin_the_approved_english_for_each_indonesian_text() -> None:
    seen: set[str] = set()
    for code, row in _raw()["products"].items():
        for item in [*row["requirements"], *row["checklist"]]:
            if item["id"] in _TRAVEL_PAIRS:
                seen.add(item["id"])
                assert item["en"] == _TRAVEL_PAIRS[item["id"]], (code, item)
            else:
                assert "itinerary" not in item["id"].lower(), (code, item["id"])
    assert seen == set(_TRAVEL_PAIRS)


def test_no_post_entry_obligation_is_listed_as_a_document() -> None:
    blob = json.dumps(_raw()["products"], ensure_ascii=False)
    assert "must be kept" not in blob and "dipertahankan" not in blob


def test_the_two_numeric_thresholds_are_anchored_on_the_page() -> None:
    products = _raw()["products"]
    e33_quotes = [_norm(i["page_quote"]) for i in products["E33"]["requirements"]]
    assert any("us$130.000" in q and "pernyataan komitmen" in q for q in e33_quotes)
    e33b_quotes = [_norm(i["page_quote"]) for i in products["E33B"]["requirements"]]
    assert any("paling sedikit 3,5" in q for q in e33b_quotes)


def test_c2_c12_d12_document_branches_match_their_official_pages() -> None:
    products = _raw()["products"]
    c2 = json.dumps(products["C2"]["requirements"], ensure_ascii=False).lower()
    c12 = json.dumps(products["C12"]["requirements"], ensure_ascii=False).lower()
    d12 = json.dumps(products["D12"]["requirements"], ensure_ascii=False).lower()

    assert "usd" not in c2
    assert "recent colour photograph" in c2
    assert "surat permohonan dan surat pernyataan penjamin" in c12
    assert "usd 2,000" in c12 and "slip gaji" in c12 and "deposito berjangka" in c12
    assert "tiket kembali" in c12
    assert "sponsor application letter" not in d12 and "sponsor statement letter" not in d12
    assert "usd 5,000" in d12 and "curriculum vitae" in d12 and "travel itinerary" in d12

    for code in _CONDITIONAL_REENTRY_CODES:
        branch = json.dumps(products[code]["requirements"], ensure_ascii=False).lower()
        assert "izin masuk kembali ke negara tempat anda mengajukan visa" in branch
        assert "tiket kembali/tiket terusan" in branch
        assert "awak alat angkut" in branch


def test_b1_and_c1_tourist_document_branches_match_their_official_pages() -> None:
    products = _raw()["products"]
    b1 = products["B1"]
    c1 = products["C1"]

    assert len(b1["requirements"]) == 4 and not b1["checklist"]
    passport, photo, ticket, voucher = b1["requirements"]
    assert "12 months" in passport["en"] and "12 bulan" in passport["id"]
    assert "emergency or temporary passport" in passport["en"]
    assert "paspor darurat atau sementara" in passport["id"]
    assert "upload" in passport["en"].lower() and "unggah" in passport["id"].lower()
    assert "arrival bank counter" in passport["en"] and "konter bank saat kedatangan" in passport["id"]
    for online_item in [photo, ticket]:
        assert "online" in online_item["en"] and "daring" in online_item["id"]
    assert "on arrival" in voucher["en"] and "saat kedatangan" in voucher["id"]

    b1_excerpt = _norm((_REPO_ROOT / b1["text_file"]).read_text(encoding="utf-8"))
    passport_clause = _norm(
        "paspor yang sah dan masih berlaku paling singkat 6 bulan sebelum masa berlakunya habis"
    )
    twelve_month_clause = _norm(
        "untuk pemegang dokumen perjalanan selain paspor kebangsaan seperti paspor darurat "
        "(emergency passport) atau paspor sementara (temporary passport) dll harus berlaku selama 12 bulan"
    )
    assert b1_excerpt.count(passport_clause) == 3
    assert b1_excerpt.count(twelve_month_clause) == 3
    assert _norm(
        "paspor sementara (temporary passport) dan paspor darurat (emergency passport) "
        "diizinkan mengajukan visa kunjungan saat kedatangan"
    ) in b1_excerpt
    assert _norm(
        "titre du voyage, certificate of identity, laissez passer , atau dokumen sejenis lainnya "
        "tidak diizinkan mengajukan visa kunjungan saat kedatangan"
    ) in b1_excerpt

    assert len(c1["requirements"]) == 4
    assert not c1["checklist"]
    c1_branch = json.dumps(c1["requirements"], ensure_ascii=False).lower()
    assert "usd 2,000" in c1_branch
    assert "tidak ada persyaratan khusus" not in c1_branch
    assert "izin masuk kembali" in c1_branch and "awak alat angkut" in c1_branch

    # Existing control counts must not move while adding these two verified products.
    assert len(products["C2"]["requirements"]) == 5
    assert len(products["C12"]["requirements"]) == 7
    assert len(products["D12"]["requirements"]) == 7
