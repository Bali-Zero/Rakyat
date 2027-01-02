"""The two services once labelled "Process IMTA & RPTKA Only" show "Process RPTKA Only".

The IMTA is no longer a document: the approval of the RPTKA is the permission to employ. Only the
shown name and its description move. The practice codes, the catalogue keys that
/api/pricing/service looks up and the icons stay. The two prices were swapped on 2026-12-25 (the
owner: 12 months cost 6,000,000, 6 months or less 3,500,000).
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
        "6.000.000 IDR",
    ),
    "other_imta_rptka_only_6mo_or_less": (
        "Process IMTA & RPTKA Only (6 Months or Less)",
        "Process RPTKA Only (6 Months or Less)",
        "3.500.000 IDR",
    ),
}

_BACKEND = Path(__file__).resolve().parents[3]
_SHEET = _BACKEND / "data" / "bali_zero_official_prices_2026.json"
_MOUTH = _BACKEND.parents[1] / "mouth"
_MIRROR = _MOUTH / "data" / "bali-zero-prices.json"
_LEDGER = _MOUTH / "src" / "data" / "visa-price-ledger.ts"
_MIGRATION = _BACKEND / "db" / "migrations_v2" / "495_practice_types_rptka_only_label.sql"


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


def test_the_answers_of_the_site_name_the_imta_only_to_say_that_it_is_gone():
    faqs = (_MOUTH / "src" / "data" / "services_data.ts").read_text(encoding="utf-8")
    assert re.findall(r"[^.;\"]*IMTA[^.;\"]*", faqs) == [" the IMTA is no longer a separate permit"]
    investor = next(
        line for line in faqs.splitlines() if "Investor KITAS (E28A), residency as an investor" in line
    )
    # never a flat exemption: UU 27/2026 pending implementing regulations and Kemnaker case check
    for part in (
        "separate from operational employment authorization",
        "UU 27/2026",
        "PP 34/2021",
        "we verify every director or commissioner case with Kemnaker before advising",
    ):
        assert part in investor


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
    assert set(done) == set(undone) == set(ROWS)
    for code, (key, name, _price) in ROWS.items():
        new_name, new_text, old_name, old_text = done[code]
        assert (old_name, new_name) == (key, name)
        assert new_text == sheet[key]["description_en"]
        assert old_text.startswith("Stand-alone processing of IMTA and RPTKA work permit documents")
        assert undone[code] == (old_name, old_text, new_name, new_text)
    for body in bodies:
        assert body.count("UPDATE practice_types") == len(ROWS)
        assert not re.search(r"\b(ALTER|CREATE|DROP|TRUNCATE|DELETE|INSERT|EXCEPTION)\b", body)
        assert not re.search(r"\b(base_price|is_active|category)\b", body)
