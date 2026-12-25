"""Closing a company is two services: the company process and the tax closure (owner, 2026-12-25)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.crm.delivery_catalog import delivery_policy

_BACKEND = Path(__file__).resolve().parents[3]
_LIST = _BACKEND / "data" / "bali_zero_official_prices_2026.json"
_SITE = _BACKEND.parents[1] / "mouth" / "data" / "bali-zero-prices.json"

PROCESS = (
    "Dissolution and liquidation of an Indonesian limited company, local (PMDN) or foreign-owned (PT PMA): the notarial "
    "dissolution deed and the closing of its licences. The tax closure is a separate service."
)
TAX = (
    "Tax closure of an Indonesian foreign-owned limited company (PT PMA): its deregistration with the tax authority. The "
    "notarial deed and the closing of the licences are a separate service."
)
ROWS = (
    ("company_services", "Dissolving Company", PROCESS, "13.000.000 IDR", None),
    ("consultant_services", "Close PMA Company", TAX, "", ["6.000.000 IDR", "7.500.000 IDR"]),
)


@pytest.mark.parametrize(("path", "root"), [(_LIST, "services"), (_SITE, "services_by_category")])
@pytest.mark.parametrize(("category", "key", "text", "price", "prices"), ROWS)
def test_each_row_says_what_it_covers(path, root, category, key, text, price, prices) -> None:
    row = json.loads(path.read_text(encoding="utf-8"))[root][category][key]
    assert (row["name"], row["description_en"], row["price"]) == (key, text, price)
    assert row["tier_range"] == prices


def test_each_service_asks_for_its_own_proofs() -> None:
    """The numbers of the boxes stay: "document_2" of a case already delivered is still the same proof."""
    boxes = {
        code: [
            (slot["key"], slot["label"], slot["condition"])
            for slot in delivery_policy(code)["slots"]
        ]
        for code in ("company_dissolving", "tax_close_pma_company")
    }
    assert boxes == {
        "company_dissolving": [
            ("document_1", "Final dissolution deed", None),
            ("document_2", "Corporate deregistration confirmation", None),
            ("document_4", "Licensing deregistration confirmation", None),
        ],
        "tax_close_pma_company": [("document_1", "Tax deregistration confirmation", None)],
    }
