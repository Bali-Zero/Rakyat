"""Old examples that contradict our price list never leave the store: no answer reads them (owner, 2026-12-25)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.core.qdrant_db import QdrantClient, get_qdrant_metrics
from backend.core.refused_examples import REFUSED_EXAMPLES, SPARE_PASSAGES, is_refused_example

EXAMPLES = "training_conversations_hybrid"
SPARSE = {"indices": [1, 2], "values": [0.5, 0.5]}
# Why each one is out: read whole on 2026-12-25 against the official price list.
OUT = {
    "the first sixteen: prices, times and conditions of December 2025": (
        "d2_business_visa_conversation_20251210",
        "e26_spouse_kitas_conversation_20251210",
        "e31a_spouse_mixed_marriage_conversation",
        "e33g_digital_nomad_conversation",
        "kbli_it_consulting_conversation_20251210",
        "kbli_restaurant_conversation_20251210",
        "kbli_villa_conversation_20251210",
        "percakapan-dependent-kitas-3bahasa 2",
        "percakapan-investor-kitap-3bahasa 2",
        "pt_pma_company_setup_conversation_20251210",
        "spouse_mixed_marriage_conversation",
        "visa_001_e33g_digital_nomad_basic",
        "visa_003_e28a_investor_kitas",
        "visa_004_d1_tourism_multiple_entry",
        "visa_005_d12_business_investigation",
        "visa_006_retirement_visas_e33e_e33f",
    ),
    "PT PMA set-up, NIB and restaurant prices that are not in the list": (
        "business_001_pt_pma_core_setup",
        "business_002_restaurant_best_practices",
        "business_028_pt_pma_restaurant_setup",
        "business_029_pt_pma_villa_rental",
        "business_032_pt_lokal_vs_pt_pma",
        "business_033_kbli_foreign_ownership",
        "oss_nib_registration_conversation_20251210",
        "oss_nib_registration_full_conversation_20251210",
        "pt_lokal_vs_pma_conversation_20251210",
        "pt_pma_company_setup_full_conversation_20251210",
        "pt_pma_setup_conversation_20251210",
    ),
    "hygiene certificate and alcohol licence at another price": (
        "licenses_001_slhs_hygiene_certificate",
        "licenses_002_npbbkc_alcohol_license",
        "licenses_003_slhs_procedure",
        "licenses_004_npbbkc_procedure",
    ),
    "visas: another price, a price in two parts, or the State fee given as the cost": (
        "FREELANCE KITAS (180 Days)",
        "TOPICS_INDEX",
        "WORKING KITAS (1 YEAR)",
        "b1-visa-conversation-english 2",
        "b1-visa-conversation-medan-pekat 2",
        "c11-visa-10bubble-3bahasa 2",
        "c2_business_visit_conversation",
        "c7-visa-10bubble-3bahasa 2",
        "conv_whatsap",
        "d1_tourism_visa_conversation_20251210",
        "e28a_investor_pma_conversation",
        "golden_visa_conversation_20251210",
        "percakapan-b1-bahasa-bali 2",
        "percakapan-investor-kitas-3versi 2",
        "visa_010_notebooklm_session1",
        "visa_011_notebooklm_session2",
        "visa_016_official_imigrasi_series_A_B_F_C",
    ),
    "tax services at another price, or a wrong sum": (
        "corporate_income_tax_22_conversation_20251210",
        "expatriate_tax_obligations_conversation_20251210",
        "tax_016_pph21_individual_indonesian",
        "tax_019_ppn_vat_full_cycle",
        "tax_020_bpjs_insurance",
        "tax_022_spt_annual_tax",
        "tax_024_pph21_foreign_employees",
        "tax_pph_ppn_conversation",
        "transfer_pricing_conversation_20251210",
    ),
    "property, labour and trademark: old thresholds, wrong sums, prices in two parts": (
        "indonesian_buying_property_conversation_20251210",
        "legal_055_labor_dispute_resolution",
        "legal_058_intellectual_property_basics",
        "realestate_046_indonesian_buying_property",
    ),
}
ALL_OUT = sorted(name for names in OUT.values() for name in names)
# The four that stay, and names that begin or end like a refused one.
KEPT = (
    "c10-visa-10bubble-3bahasa 2",
    "customs_040_import_duty_basics",
    "tax_021_npwp_registration",
    "tax_023_lkpm_investment_report",
    "visa_004_d1_tourism_multiple_entry_notes",
    "new_spouse_mixed_marriage_conversation",
    "WORKING KITAS",
)


def _flat(name: str) -> dict:
    """The shape written by scripts/reingest_training_data.py."""
    return {
        "source": f"training-data/visa/{name}.md",
        "filename": f"{name}.md",
        "title": name.replace("_", " ").title(),
        "chunk_index": 3,
        "text": "Price and conditions",
    }


def _shapes(name: str) -> list[dict]:
    return [
        _flat(name),
        {"filename": f"{name}.md", "text": "x"},
        {"text": "x", "metadata": {"document_id": f"training_{name}"}},
        {"text": "x", "metadata": {"source": f"/any/folder/{name}.md"}},
    ]


def _client(points: list[dict], collection: str = EXAMPLES, *, named_vectors: bool = False):
    """The real client in front of a store that gives back the first `limit` points, best first."""
    asked: list[dict] = []

    async def post(url: str, json: dict) -> MagicMock:
        asked.append({"url": url, **json})
        response = MagicMock()
        if named_vectors and isinstance(json.get("vector"), list):
            response.status_code = 400
            response.text = "Vector params for  are not specified"
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "400", request=MagicMock(), response=response
            )
            return response
        found = [
            {"id": i, "score": 1 - i / 1000, "payload": p}
            for i, p in enumerate(points[: json["limit"]])
        ]
        response.json.return_value = {
            "result": {"points": found} if url.endswith("/query") else found
        }
        return response

    client = QdrantClient(qdrant_url="http://localhost:6333", collection_name=collection)
    client._get_client = AsyncMock(return_value=MagicMock(post=post))  # type: ignore[method-assign]
    return client, asked


async def _dense(client: QdrantClient, limit: int) -> dict:
    return await client.search([0.1, 0.2], limit=limit)


async def _hybrid(client: QdrantClient, limit: int) -> dict:
    return await client.hybrid_search([0.1, 0.2], query_sparse=SPARSE, limit=limit)


def test_the_refused_examples_are_these() -> None:
    assert len(ALL_OUT) == 61
    assert set(ALL_OUT) == REFUSED_EXAMPLES


def test_the_conversations_the_passport_script_corrected_are_out() -> None:
    path = Path(__file__).resolve().parents[4] / "scripts/ops/fix_old_passport_lines.py"
    spec = importlib.util.spec_from_file_location("fix_old_passport_lines", path)
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    corrected = {document.removeprefix("training_") for document in script.LINES}
    assert len(corrected) == 15
    assert corrected <= REFUSED_EXAMPLES


@pytest.mark.parametrize("name", ALL_OUT)
def test_a_passage_is_known_by_its_identity(name: str) -> None:
    assert all(is_refused_example(payload) for payload in _shapes(name))


@pytest.mark.parametrize("name", KEPT)
def test_the_other_examples_stay(name: str) -> None:
    assert not any(is_refused_example(payload) for payload in _shapes(name))


def test_the_words_of_a_passage_never_decide() -> None:
    words = "visa_005_d12_business_investigation"
    assert not is_refused_example({"text": words, "content": words, "filename": "other.md"})
    assert not is_refused_example({"source": f"see {words}.md for more", "text": "x"})
    assert not is_refused_example({})


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [_dense, _hybrid])
@pytest.mark.parametrize("name", ALL_OUT)
async def test_no_search_hands_out_a_refused_example(name: str, read) -> None:
    client, _ = _client([*_shapes(name), *(_flat(kept) for kept in KEPT)])
    before = get_qdrant_metrics()["refused_passages"]
    result = await read(client, 3)
    assert get_qdrant_metrics()["refused_passages"] == before + 4
    assert [m["filename"] for m in result["metadatas"]] == [f"{kept}.md" for kept in KEPT[:3]]
    assert result["ids"] == ["4", "5", "6"]
    assert result["total_found"] == 3
    assert {len(result[k]) for k in ("ids", "documents", "metadatas", "distances", "scores")} == {3}


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [_dense, _hybrid])
async def test_the_places_left_empty_are_filled(read) -> None:
    refused = [_flat(ALL_OUT[i % 61]) for i in range(SPARE_PASSAGES)]
    client, asked = _client([*refused, *(_flat(kept) for kept in KEPT)])
    result = await read(client, 5)
    assert len(result["ids"]) == 5
    assert asked[0]["limit"] == 5 + SPARE_PASSAGES
    assert [p["limit"] for p in asked[0].get("prefetch", [])] in (
        [],
        [20 + SPARE_PASSAGES, 20 + SPARE_PASSAGES],
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [_dense, _hybrid])
async def test_a_question_that_only_refused_examples_answer_gets_nothing(read) -> None:
    client, _ = _client([_flat(name) for name in ALL_OUT] * 3)
    result = await read(client, 5)
    assert result["ids"] == result["documents"] == result["metadatas"] == []
    assert result["total_found"] == 0


@pytest.mark.asyncio
async def test_the_second_try_with_the_named_vector_refuses_them_too() -> None:
    client, asked = _client(
        [_flat("visa_003_e28a_investor_kitas"), _flat(KEPT[0])], named_vectors=True
    )
    result = await client.search([0.1, 0.2], limit=5)
    assert len(asked) == 2
    assert [m["filename"] for m in result["metadatas"]] == [f"{KEPT[0]}.md"]


@pytest.mark.asyncio
@pytest.mark.parametrize("read", [_dense, _hybrid])
async def test_every_other_collection_is_read_as_before(read) -> None:
    client, asked = _client(
        [_flat("visa_003_e28a_investor_kitas"), _flat(KEPT[0])], collection="visa_oracle"
    )
    result = await read(client, 5)
    assert len(result["ids"]) == 2
    assert asked[0]["limit"] == 5
    assert [p["limit"] for p in asked[0].get("prefetch", [])] in ([], [20, 20])
