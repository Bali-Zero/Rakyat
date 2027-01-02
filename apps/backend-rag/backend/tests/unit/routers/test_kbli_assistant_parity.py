"""Unit tests for KBLI assistant, inspect, and Prime search parity."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.app.routers.kbli_notebook import (
    KBLIDetail,
    KBLISearchResult,
    _apply_bps_disclosure,
    _official_scope,
    _resolve_bali_fields,
    _result_from_payload,
)
from backend.app.routers.kbli_notebook_chat import (
    KBLI_MASTER_PROMPT,
    _fill_bali_verdicts,
)
from backend.app.routers.prime import search_kbli
from backend.services.kbli_canonical_reader import (
    _load_canonical_index,
    get_canonical_bali_fields,
    get_canonical_besar_risk,
    get_canonical_uraian,
)


def test_canonical_reader_returns_besar_risk_and_uraian() -> None:
    assert get_canonical_besar_risk("93114", require_oss_native=True) == "Tinggi"
    assert get_canonical_besar_risk("56101", require_oss_native=True) == "Menengah Tinggi"
    assert get_canonical_besar_risk("00000") is None
    uraian_56101 = get_canonical_uraian("56101")
    assert uraian_56101 is not None and len(uraian_56101) > 20


def test_canonical_reader_bali_sourced_closure_survives_unverified_pma() -> None:
    bali_68111 = get_canonical_bali_fields("68111")
    assert bali_68111["bali_status"] == "CHIUSO_BALI"
    assert bali_68111["bali_blocked"] is True
    assert isinstance(bali_68111["bali_closure_url"], str)
    assert bali_68111["bali_closure_url"].startswith("https://")

    detail = KBLIDetail(
        code="68111",
        title="Real Estat",
        description="Test",
        licensing_status="REGULATED",
        sector="L",
        risk_profile="Menengah Tinggi",
        licenses=[],
        pma_verification_status="declared_gap",
        **bali_68111,
    )
    assert detail.pma_status == "NOT_VERIFIED"
    assert detail.bali_status == "CHIUSO_BALI"
    assert detail.bali_blocked is True


def test_detail_withholds_unsourced_bali_when_pma_unverified() -> None:
    detail = KBLIDetail(
        code="99999",
        title="Synthetic",
        description="Test",
        licensing_status="REGULATED",
        sector="M",
        risk_profile="Rendah",
        licenses=[],
        pma_verification_status="declared_gap",
        bali_status="ATTENZIONE_FASCIA_BALI",
        bali_blocked=False,
        bali_needs_review=True,
    )
    assert detail.bali_status is None
    assert detail.bali_blocked is None


def test_official_scope_stays_payload_only() -> None:
    assert _official_scope({}, "56101") == "Official BPS description unavailable for KBLI 56101."
    assert (
        _official_scope({"description": "Legacy gold prose"}, "56101")
        == "Official BPS description unavailable for KBLI 56101."
    )
    assert _official_scope({"uraian": "Official BPS scope text"}, "56101") == "Official BPS scope text..."


@pytest.mark.asyncio
async def test_fill_bali_verdicts_falls_back_to_canonical_when_qdrant_missing() -> None:
    result = KBLISearchResult(
        code="68111",
        title="Real Estat",
        description="Test",
        score=1.0,
        pma_verification_status="declared_gap",
    )
    with patch(
        "backend.app.routers.kbli_notebook_chat._get_kbli_payload_from_qdrant",
        new=AsyncMock(return_value=None),
    ):
        await _fill_bali_verdicts([result])

    assert result.bali_status == "CHIUSO_BALI"
    assert result.bali_blocked is True


def test_canonical_reader_rejects_pending_l2_status_and_non_besar_codes() -> None:
    # Real canonical codes carrying _l2_status == "absent_pending_corroboration".
    assert get_canonical_besar_risk("35131", require_oss_native=True) is None
    assert get_canonical_besar_risk("59111", require_oss_native=True) is None
    # Real OSS-native code with Mikro/Kecil/Menengah rows only (no Usaha Besar row).
    assert get_canonical_besar_risk("55203", require_oss_native=True) is None


def test_canonical_reader_handles_missing_and_malformed_dataset(tmp_path) -> None:
    missing = tmp_path / "missing.json"
    _load_canonical_index.cache_clear()
    try:
        with patch("backend.services.kbli_canonical_reader._dataset_path", return_value=missing):
            assert _load_canonical_index() == {}
            assert get_canonical_besar_risk("56101") is None
            assert get_canonical_uraian("56101") is None

        bad = tmp_path / "bad.json"
        bad.write_text("{not-json", encoding="utf-8")
        _load_canonical_index.cache_clear()
        with patch("backend.services.kbli_canonical_reader._dataset_path", return_value=bad):
            assert _load_canonical_index() == {}
            assert get_canonical_bali_fields("68111") == {}
    finally:
        _load_canonical_index.cache_clear()


def test_master_prompt_cites_bkpm_7_2026_and_5_2025() -> None:
    prompt = KBLI_MASTER_PROMPT.format(lang="English")
    assert "BKPM 5/2025" in prompt
    assert "BKPM 7/2026" in prompt
    assert "2026-11-19" in prompt
    assert "Pasal 26" in prompt
    assert "Pasal 27" in prompt
    assert "Pasal 26(3)(a)" in prompt
    assert "Pasal 26(3)(b)" in prompt
    assert "26(3)(c)" in prompt
    assert "Pasal 26(3)(d)" in prompt
    assert "26(4)" in prompt
    assert "FIRST 2 DIGITS" in prompt
    assert "Pasal 26(5)" in prompt
    assert "26(6)(a)" in prompt
    assert "26(6)(b)" in prompt
    assert "26(7)" in prompt
    assert "Pasal 26(8)" in prompt
    assert "12 months" in prompt or "12-month" in prompt
    # Also pin guideline #3 and the task-prompt template source for 26(6)(b) accuracy.
    from pathlib import Path

    router_src = (
        Path(__file__).resolve().parents[3] / "app" / "routers" / "kbli_notebook_chat.py"
    ).read_text(encoding="utf-8")
    assert router_src.count("26(6)(b)") >= 3
    assert "26(5)/(6)" not in router_src


@pytest.mark.asyncio
async def test_prime_search_kbli_handles_dict_hybrid_search_result() -> None:
    fake_service = MagicMock()
    fake_service.search_hybrid = AsyncMock(
        return_value={
            "results": [
                {"text": "Restaurant allowed in zone K-2 and C-1", "score": 0.9},
                "malformed non-dict item ignored safely",
            ],
            "query": "restaurant",
            "total_results": 1,
        }
    )
    with patch("backend.app.routers.prime.HybridSearchService", return_value=fake_service):
        resp = await search_kbli(q="restaurant")

    assert resp["status"] == "success"
    assert "K-1" in resp["matching_zone_codes"]
    assert "K-2" in resp["matching_zone_codes"]
    assert "K-3" in resp["matching_zone_codes"]


def test_kbli_detail_withholds_pma_verified_at_when_unverified_even_on_sourced_bali_closure() -> None:
    bali_68111 = get_canonical_bali_fields("68111")
    unverified = KBLIDetail(
        code="68111",
        title="Real Estat",
        description="Test",
        licensing_status="REGULATED",
        sector="L",
        risk_profile="Menengah Tinggi",
        licenses=[],
        pma_verification_status="declared_gap",
        pma_verified_at="2027-01-02",
        **bali_68111,
    )
    assert unverified.pma_status == "NOT_VERIFIED"
    assert unverified.pma_verified_at is None
    assert unverified.bali_status == "CHIUSO_BALI"
    assert unverified.bali_blocked is True

    verified = KBLIDetail(
        code="56101",
        title="Restoran",
        description="Test",
        licensing_status="REGULATED",
        sector="I",
        risk_profile="Menengah Tinggi",
        licenses=[],
        pma_status="TERBUKA",
        pma_max_asing=100,
        pma_cap_verified=True,
        pma_verification_status="located",
        pma_official_basis="Perpres 10/2021 Pasal 3(1)(d)",
        pma_source_vintage="2021-05-25",
        pma_verified_at="2027-01-02",
    )
    assert verified.pma_verdict_verified is True
    assert verified.pma_verified_at == "2027-01-02"


def test_kbli_search_result_withholds_pma_verified_at_when_unverified() -> None:
    bali_68111 = get_canonical_bali_fields("68111")
    unverified = _result_from_payload(
        {
            "kode_kbli_2025": "68111",
            "judul": "Real Estat",
            "pma_verification_status": "declared_gap",
            **bali_68111,
        },
        0.9,
    )
    assert unverified.pma_status == "NOT_VERIFIED"
    assert unverified.pma_verified_at is None
    assert unverified.bali_status == "CHIUSO_BALI"
    assert unverified.bali_blocked is True

    verified = _result_from_payload(
        {
            "kode_kbli_2025": "56101",
            "judul": "Restoran",
            "pma_status": "TERBUKA",
            "pma_max_asing": 100,
            "pma_cap_verified": True,
            "pma_verification_status": "located",
            "pma_official_basis": "Perpres 10/2021 Pasal 3(1)(d)",
            "pma_source_vintage": "2021-05-25",
        },
        0.9,
    )
    assert verified.pma_verdict_verified is True
    assert verified.pma_verified_at == "2027-01-02"


def test_apply_bps_disclosure_clears_pma_verified_at_on_downgrade_and_sets_on_upgrade() -> None:
    bali_68111 = get_canonical_bali_fields("68111")
    verified = KBLISearchResult(
        code="68111",
        title="Real Estat",
        description="Test",
        score=1.0,
        pma_status="TERBUKA",
        pma_max_asing=100,
        pma_cap_verified=True,
        pma_verification_status="located",
        pma_official_basis="Perpres 10/2021 Pasal 3(1)(d)",
        pma_source_vintage="2021-05-25",
        pma_verified_at="2027-01-02",
        **bali_68111,
    )
    downgraded = _apply_bps_disclosure(verified, {"pma_verification_status": "declared_gap"})
    assert downgraded.pma_status == "NOT_VERIFIED"
    assert downgraded.pma_verdict_verified is False
    assert downgraded.pma_verified_at is None
    assert downgraded.bali_status == "CHIUSO_BALI"
    assert downgraded.bali_blocked is True

    unverified = KBLISearchResult(
        code="56101",
        title="Restoran",
        description="Test",
        score=1.0,
        pma_verification_status="declared_gap",
    )
    assert unverified.pma_verified_at is None
    upgraded = _apply_bps_disclosure(
        unverified,
        {
            "pma_status": "TERBUKA",
            "pma_max_asing": 100,
            "pma_cap_verified": True,
            "pma_verification_status": "located",
            "pma_official_basis": "Perpres 10/2021 Pasal 3(1)(d)",
            "pma_source_vintage": "2021-05-25",
        },
    )
    assert upgraded.pma_verdict_verified is True
    assert upgraded.pma_verified_at == "2027-01-02"


@pytest.mark.asyncio
async def test_fill_bali_verdicts_clears_pma_verified_at_on_downgrade() -> None:
    bali_68111 = get_canonical_bali_fields("68111")
    result = KBLISearchResult(
        code="68111",
        title="Real Estat",
        description="Test",
        score=1.0,
        pma_status="TERBUKA",
        pma_max_asing=100,
        pma_cap_verified=True,
        pma_verification_status="located",
        pma_official_basis="Perpres 10/2021 Pasal 3(1)(d)",
        pma_source_vintage="2021-05-25",
        pma_verified_at="2027-01-02",
    )
    assert result.pma_verdict_verified is True
    assert result.bali_blocked is None

    with patch(
        "backend.app.routers.kbli_notebook_chat._get_kbli_payload_from_qdrant",
        new=AsyncMock(return_value={"pma_verification_status": "declared_gap", **bali_68111}),
    ):
        await _fill_bali_verdicts([result])

    assert result.pma_status == "NOT_VERIFIED"
    assert result.pma_verdict_verified is False
    assert result.pma_verified_at is None
    assert result.bali_status == "CHIUSO_BALI"
    assert result.bali_blocked is True


def test_result_from_payload_falls_back_to_canonical_when_qdrant_bali_unsourced() -> None:
    res = _result_from_payload(
        {
            "kode_kbli_2025": "68111",
            "judul": "Real Estat",
            "pma_verification_status": "declared_gap",
            "bali_status": "CHIUSO_BALI",
            "bali_blocked": True,
            "bali_needs_review": False,
            # missing bali_closure_url -> disclose_bali rejects Qdrant tuple
        },
        1.0,
    )
    assert res.pma_status == "NOT_VERIFIED"
    assert res.pma_verified_at is None
    assert res.bali_status == "CHIUSO_BALI"
    assert res.bali_blocked is True
    assert isinstance(res.bali_closure_url, str) and res.bali_closure_url.startswith("https://")


def test_resolve_bali_fields_fallback_and_qdrant_precedence() -> None:
    located_pma = {
        "pma_status": "TERBUKA",
        "pma_max_asing": 100,
        "pma_cap_verified": True,
        "pma_verification_status": "located",
        "pma_official_basis": "Perpres 10/2021 Pasal 3(1)(d)",
        "pma_source_vintage": "2021-05-25",
    }
    stale_qdrant = {
        "bali_status": "OK_or_HIGHER_RISK",
        "bali_blocked": False,
        # missing bali_needs_review bool -> falls back to canonical
    }
    fb = _resolve_bali_fields("56101", stale_qdrant, located_pma)
    assert fb["bali_status"] == "OK_or_HIGHER_RISK"
    assert fb["bali_blocked"] is False
    assert isinstance(fb["bali_needs_review"], bool)

    valid_qdrant = {
        "bali_status": "BLOCCATO_DIPENDE_SCOPE",
        "bali_blocked": False,
        "bali_needs_review": True,
        "bali_reason": "Valid Qdrant override",
        "bali_closure_url": None,
        "bali_closure_scope": None,
        "bali_confidence": "HIGH",
    }
    chosen = _resolve_bali_fields("56101", valid_qdrant, located_pma)
    assert chosen["bali_status"] == "BLOCCATO_DIPENDE_SCOPE"
    assert chosen["bali_reason"] == "Valid Qdrant override"


@pytest.mark.asyncio
async def test_fill_bali_verdicts_falls_back_when_qdrant_bali_unsourced() -> None:
    result = KBLISearchResult(
        code="68111",
        title="Real Estat",
        description="Test",
        score=1.0,
        pma_verification_status="declared_gap",
    )
    stale_payload = {
        "pma_verification_status": "declared_gap",
        "bali_status": "CHIUSO_BALI",
        "bali_blocked": True,
        "bali_needs_review": False,
        # missing bali_closure_url
    }
    with patch(
        "backend.app.routers.kbli_notebook_chat._get_kbli_payload_from_qdrant",
        new=AsyncMock(return_value=stale_payload),
    ):
        await _fill_bali_verdicts([result])

    assert result.pma_status == "NOT_VERIFIED"
    assert result.pma_verified_at is None
    assert result.bali_status == "CHIUSO_BALI"
    assert result.bali_blocked is True
    assert isinstance(result.bali_closure_url, str) and result.bali_closure_url.startswith("https://")
