"""The two services once labelled "Process IMTA & RPTKA Only" show "Process RPTKA Only".

The IMTA is no longer a document: the approval of the RPTKA is the permission to employ. Only the
shown name and its description move. The practice codes, the catalogue keys that
/api/pricing/service looks up, the icons and the prices stay.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import pytest

from backend.db.migration_base import split_migration_sql

#: code -> (catalogue key, shown name, price)
ROWS = {
    "other_imta_rptka_only_12mo": (
        "Process IMTA & RPTKA Only (12 Months)",
        "Process RPTKA Only (12 Months)",
        "3.500.000 IDR",
    ),
    "other_imta_rptka_only_6mo_or_less": (
        "Process IMTA & RPTKA Only (6 Months or Less)",
        "Process RPTKA Only (6 Months or Less)",
        "6.000.000 IDR",
    ),
}

_BACKEND = Path(__file__).resolve().parents[3]
_SHEET = _BACKEND / "data" / "bali_zero_official_prices_2026.json"
_MOUTH = _BACKEND.parents[1] / "mouth"
_MIRROR = _MOUTH / "data" / "bali-zero-prices.json"
_LEDGER = _MOUTH / "src" / "data" / "visa-price-ledger.ts"
_SEED = _BACKEND / "db" / "migrations_v2" / "157_practice_types_2026_pricing_delta.sql"
_MIGRATION = _BACKEND / "db" / "migrations_v2" / "492_practice_types_rptka_only_label.sql"


@pytest.fixture(scope="module")
def pricing_service():
    # search_service appends the client-facing contact trailer, which imports app settings.
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("JWT_SECRET_KEY", "x" * 40)
        mp.setenv("API_KEYS", "test-key-for-pricing-search")
        from backend.services.pricing.pricing_service import PricingService

        service = PricingService()
        assert service.loaded
        yield service


def test_both_sheets_show_the_new_name_and_keep_key_price_and_icon():
    sheet = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]["other_process"]
    mirror = json.loads(_MIRROR.read_text(encoding="utf-8"))["services_by_category"]
    for key, name, price in ROWS.values():
        for row in (sheet[key], mirror["other_process"][key]):
            assert (row["name"], row["price"], row["icon_id"]) == (name, price, "other-cancel")
            assert "IMTA" not in row["description_en"] and "RPTKA" in row["description_en"]
        assert mirror["other_process"][key]["key"] == key


def test_the_price_page_finds_its_cells_by_key_and_shows_no_imta():
    text = _LEDGER.read_text(encoding="utf-8")
    assert 'name: "RPTKA only"' in text
    for key, _name, _price in ROWS.values():
        assert text.count(f'"{key}"') == 1
    assert "IMTA" not in re.sub(r'"Process IMTA & RPTKA Only \([^)]*\)"', "", text)
    # each price under its own column: the columns and the cells are in the same order
    matrix = text.split('id: "work-permit"')[1].split('kind: "')[0]
    assert re.search(r'columns: \["6 months or less", "12 months"\]', matrix)
    cells = re.findall(r'"(Process [^"]+)"', matrix)
    assert cells == [
        ROWS[c][0] for c in ("other_imta_rptka_only_6mo_or_less", "other_imta_rptka_only_12mo")
    ]


def test_the_key_lookup_answers_with_the_new_name(pricing_service):
    for key, name, price in ROWS.values():
        row = pricing_service.get_service_by_key(key)
        assert row is not None
        assert (row["name"], row["price"]) == (name, price)


@pytest.mark.parametrize("query", ["RPTKA", "IMTA", "process rptka only"])
def test_search_finds_both_by_new_and_old_words(pricing_service, query):
    found = pricing_service.search_service(query).get("results", {}).get("other_process", {})
    assert {key for key, _name, _price in ROWS.values()} <= set(found)


def test_the_llm_price_list_prints_the_new_names_only(pricing_service):
    context = pricing_service.format_for_llm_context()
    for key, name, price in ROWS.values():
        assert f"- {name}: {price}" in context
        assert f"- {key}:" not in context


def _whatsapp_text(pricing_service, query):
    from backend.services.rag.agentic import wa_package_builder as builder

    chunks = []
    block = builder._sanitize_pricing_block(pricing_service.search_service(query))
    builder._append_pricing_evidence_chunk(chunks, block)
    return chunks[0]["text"]


@pytest.mark.parametrize("query", ["RPTKA", "how much is IMTA", "harga IMTA 6 bulan"])
def test_the_whatsapp_price_text_says_the_new_name_first_and_the_old_one_as_old(
    pricing_service, query
):
    lines = _whatsapp_text(pricing_service, query).splitlines()
    for key, name, price in ROWS.values():
        assert f"{name} (earlier name: {key}): {price}" in lines
    assert not [line for line in lines if line.startswith("Process IMTA")]


@pytest.mark.parametrize("query", ["how much is IMTA", "berapa biaya IMTA?", "harga IMTA 6 bulan"])
def test_a_client_who_asks_by_the_old_word_is_still_answered(pricing_service, query):
    """With the new name alone this text scores 0.08 on these questions and the assistant refuses to answer."""
    from backend.app.core.constants import EvidenceScoreConstants
    from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

    def score(text):
        source = {"collection": "pricing", "text": text, "score": 1.0}
        return calculate_evidence_score(sources=[source], context_gathered=[text], query=query)

    text = _whatsapp_text(pricing_service, query)
    assert score(text) >= 0.6
    assert (
        score(re.sub(r" \(earlier name: [^)]*\)\)", "", text))
        < EvidenceScoreConstants.ABSTAIN_THRESHOLD
    )


def test_only_a_renamed_row_that_lost_a_word_keeps_its_earlier_name():
    from backend.services.pricing.pricing_service import earlier_name

    services = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]
    flat = {}
    for rows in services.values():
        for key, row in rows.items():
            flat |= {key: row} if "price" in row or "tier_range" in row else row
    kept = {key for key, row in flat.items() if earlier_name(key, row)}
    assert kept == {key for key, _name, _price in ROWS.values()} | {"ERP (Exit Re-entry Permit)"}


def test_the_delivery_catalogue_shows_the_same_names():
    path = _BACKEND / "services" / "crm" / "delivery_catalog.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        shown = {r["service_code"]: r["service"] for r in csv.DictReader(handle)}
    for code, (_key, name, _price) in ROWS.items():
        assert shown[code] == name


def test_the_migration_writes_name_and_description_of_the_two_codes_only():
    sheet = json.loads(_SHEET.read_text(encoding="utf-8"))["services"]["other_process"]
    forward, rollback = split_migration_sql(_MIGRATION.read_text(encoding="utf-8"))
    assert rollback is not None
    bodies = [re.sub(r"--.*$", "", part, flags=re.MULTILINE) for part in (forward, rollback)]
    update = re.compile(
        r"UPDATE practice_types\s+SET name = '([^']+)',\s+description = '([^']+)',\s+"
        r"updated_at = CURRENT_TIMESTAMP\s+WHERE code = '([^']+)'\s+AND name = '([^']+)'\s+"
        r"AND description = '([^']+)';"
    )
    done, undone = ({m[2]: (m[0], m[1], m[3], m[4]) for m in update.findall(b)} for b in bodies)
    assert list(done) == list(undone) == list(ROWS)
    for code, (key, name, _price) in ROWS.items():
        new_name, new_text, old_name, old_text = done[code]
        assert (old_name, new_name) == (key, name)
        assert new_text == sheet[key]["description_en"]
        assert old_text.startswith("Stand-alone processing of IMTA and RPTKA work permit documents")
        assert undone[code] == (old_name, old_text, new_name, new_text)
    # the stored description is the one migration 157 wrote: a wrong one would skip the row for ever
    seed = _SEED.read_text(encoding="utf-8")
    for code, (_new_name, _new_text, old_name, old_text) in done.items():
        assert re.search(
            rf"\('{code}',\s+'{re.escape(old_name)}',\s+'{re.escape(old_text)}',", seed
        )
    # nothing else runs: around the updates there is only the count and its notice, under no condition
    for body, mode in zip(bodies, ("forward", "rollback"), strict=True):
        rest = " ".join(update.sub("UPDATE", body).split())
        step = "UPDATE GET DIAGNOSTICS n = ROW_COUNT; IF n = 0 THEN RAISE NOTICE '492 {}: {} skipped: it is missing or does not hold the expected name and description'; END IF;"
        block = " ".join(
            ["DO $$ DECLARE n integer; BEGIN", *(step.format(mode, c) for c in ROWS), "END $$;"]
        )
        assert (
            rest.removeprefix("SET lock_timeout = '5s'; SET statement_timeout = '60s'; ") == block
        )
