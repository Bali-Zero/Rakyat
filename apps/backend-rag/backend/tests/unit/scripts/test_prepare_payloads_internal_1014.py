"""Guilt + innocence tests for scripts/prepare_payloads.py internal-row filtering (2026-10-14).

Verifies:
1. Guilt (synthetic): flatten_services on a tiny synthetic catalogue containing internal
   rows ("internal": true) and public rows returns only the public rows (both top-level
   categories and 3-level sub-blocks).
2. Guilt (real catalogue): none of the 3 internal Retirement rows (read dynamically from
   bali_zero_official_prices_2026.json) appears in flatten_services(real_catalog), while
   all canonical E33F Second Home Senior rows do appear.
3. Innocence (real catalogue): every non-internal service row in the real catalogue is
   preserved (len(flatten_services(real_catalog)) equals the count of non-internal rows
   computed independently by walking the JSON).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import unittest.mock
from pathlib import Path
from typing import Any

import pytest

from backend.services.rag.agentic.reasoning_utils import calculate_evidence_score

BACKEND_RAG_ROOT = Path(__file__).resolve().parents[4]
SCRIPT_PATH = BACKEND_RAG_ROOT / "scripts" / "prepare_payloads.py"
CATALOG_PATH = BACKEND_RAG_ROOT / "backend" / "data" / "bali_zero_official_prices_2026.json"

_ENV_BEFORE_IMPORT: dict[str, str] = dict(os.environ)
_had_openai_key = "OPENAI_API_KEY" in os.environ
if not _had_openai_key:
    os.environ["OPENAI_API_KEY"] = "test-placeholder-key-not-called"
try:
    _SPEC = importlib.util.spec_from_file_location(
        "prepare_payloads_internal_1014",
        SCRIPT_PATH,
    )
    assert _SPEC and _SPEC.loader
    prepare_mod = importlib.util.module_from_spec(_SPEC)
    sys.modules[_SPEC.name] = prepare_mod
    with unittest.mock.patch("dotenv.load_dotenv", return_value=False):
        _SPEC.loader.exec_module(prepare_mod)
finally:
    if not _had_openai_key:
        os.environ.pop("OPENAI_API_KEY", None)
_ENV_AFTER_IMPORT: dict[str, str] = dict(os.environ)


def _walk_catalog_rows(
    catalog: dict[str, Any],
) -> tuple[list[str], list[str]]:
    """Independently walk the JSON catalogue and return (public_names, internal_names)."""
    public_names: list[str] = []
    internal_names: list[str] = []
    services = catalog.get("services", {})

    def _is_entry(obj: Any) -> bool:
        return isinstance(obj, dict) and ("price" in obj or "tier_range" in obj)

    for _category, category_items in services.items():
        if not isinstance(category_items, dict):
            continue
        for item_name, item_data in category_items.items():
            if not isinstance(item_data, dict):
                continue
            if (
                not _is_entry(item_data)
                and item_data
                and all(_is_entry(v) for v in item_data.values())
            ):
                for sub_name, sub_entry in item_data.items():
                    if sub_entry.get("internal") is True:
                        internal_names.append(sub_name)
                    else:
                        public_names.append(sub_name)
                continue
            if item_data.get("internal") is True:
                internal_names.append(item_name)
            else:
                public_names.append(item_name)

    return public_names, internal_names


def test_import_does_not_pollute_os_environ() -> None:
    assert set(_ENV_AFTER_IMPORT) == set(_ENV_BEFORE_IMPORT)
    assert _ENV_AFTER_IMPORT == _ENV_BEFORE_IMPORT


def test_guilt_synthetic_catalog_skips_internal_rows_and_keeps_public() -> None:
    synthetic_catalog: dict[str, Any] = {
        "metadata": {"contact": {"whatsapp": "+620840000000"}},
        "services": {
            "kitas_permits": {
                "Retirement (Offshore)": {
                    "price": "14.000.000 IDR",
                    "internal": True,
                    "notes": "Internal-only row.",
                },
                "E33F Second Home Senior (1 Year, Offshore)": {
                    "price": "14.000.000 IDR",
                    "notes": "Public E33F row.",
                },
            },
            "tax_accounting": {
                "monthly_tax_basic": {
                    "Internal Tax Tier": {
                        "price": "1.000.001 IDR",
                        "internal": True,
                    },
                    "Public Tax Tier": {
                        "price": "1.500.000 IDR",
                    },
                }
            },
        },
    }

    flattened = prepare_mod.flatten_services(synthetic_catalog)
    names = [item["name"] for item in flattened]

    assert names == [
        "E33F Second Home Senior (1 Year, Offshore)",
        "Public Tax Tier",
    ]
    assert "Retirement (Offshore)" not in names
    assert "Internal Tax Tier" not in names


def test_guilt_real_catalog_excludes_all_internal_rows_and_includes_e33f() -> None:
    real_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    _public_names, internal_names = _walk_catalog_rows(real_catalog)

    assert len(internal_names) == 3, f"Expected 3 internal rows in JSON, got {internal_names}"

    flattened = prepare_mod.flatten_services(real_catalog)
    flattened_names = {item["name"] for item in flattened}

    for internal_name in internal_names:
        assert internal_name not in flattened_names, (
            f"Internal row {internal_name!r} leaked into prepare_payloads.flatten_services"
        )

    expected_e33f_names = {
        name for name in _public_names if name.startswith("E33F Second Home Senior")
    }
    assert len(expected_e33f_names) >= 3
    for e33f_name in expected_e33f_names:
        assert e33f_name in flattened_names


def test_innocence_real_catalog_keeps_all_public_rows() -> None:
    real_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    expected_public_names, internal_names = _walk_catalog_rows(real_catalog)

    flattened = prepare_mod.flatten_services(real_catalog)
    flattened_names = [item["name"] for item in flattened]

    assert len(flattened) == len(expected_public_names)
    assert flattened_names == expected_public_names
    assert set(flattened_names).isdisjoint(internal_names)


def _index_texts() -> list[tuple[dict[str, Any], str]]:
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return [
        (
            i,
            prepare_mod.generate_semantic_text(
                i["name"], i["category"], i["data"], i["contact_info"]
            ),
        )
        for i in prepare_mod.flatten_services(catalog)
    ]


def test_the_index_shows_the_official_name_and_keeps_the_identity_of_a_renamed_row() -> None:
    texts = {row["name"]: (row, text) for row, text in _index_texts()}
    for months in ("12 Months", "6 Months or Less"):
        key, shown = f"Process IMTA & RPTKA Only ({months})", f"Process RPTKA Only ({months})"
        row, text = texts[key]
        assert text.startswith(f"# {shown} (earlier name: {key})\n")
        assert prepare_mod.shown_name(key, row["data"]) == shown
    assert prepare_mod.shown_name("A row with no name", {"price": "1 IDR"}) == "A row with no name"
    # the id is made from the key, so a rename updates the point and adds no second one
    source = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "point_id = generate_point_id(item_name, category)" in source
    assert '"name": shown_name(item_name, item_data),' in source


def test_no_row_of_the_index_loses_a_word_of_its_key() -> None:
    """A client asks by any word of the list; a word that is dropped makes the assistant refuse the question."""
    rows = _index_texts()
    assert len(rows) > 120
    for row, text in rows:
        title = text.split("\n", 1)[0].lower().replace("(", " ").replace(")", " ").split()
        key = row["name"].lower().replace("(", " ").replace(")", " ").split()
        assert set(key) <= set(title), row["name"]
        assert text.startswith(f"# {row['data'].get('name') or row['name']}"), row["name"]


@pytest.mark.parametrize(
    ("word", "question", "found"),
    [
        ("IMTA", "IMTA", 2),
        ("Tier 0-50", "how much is tier 0-50", 2),
        ("ERP", "price of the ERP permit", 1),
    ],
)
def test_a_question_by_a_word_of_the_key_is_answered_from_the_index(
    word: str, question: str, found: int
) -> None:
    hits = [t for _row, t in _index_texts() if re.search(rf"\b{re.escape(word)}\b", t)]
    assert len(hits) == found
    for text in hits:
        source = {"collection": "pricing", "text": text, "score": 1.0}
        score = calculate_evidence_score(sources=[source], context_gathered=[text], query=question)
        assert score >= 0.6, (question, text[:80])
