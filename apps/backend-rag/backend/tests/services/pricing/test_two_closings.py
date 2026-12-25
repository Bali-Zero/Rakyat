"""Closing a company is two services: the company process and the tax closure (owner, 2026-12-25)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.crm.delivery_catalog import delivery_policy
from backend.services.crm.delivery_progress import documents_pending
from backend.services.crm.practice_delivery import files_by_slot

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
        "tax_close_pma_company": [("document_3", "Tax deregistration confirmation", None)],
    }
    for code in boxes:
        policy = delivery_policy(code)
        assert (policy["followup_slot"], policy["can_postpone"], policy["bonus_slot"]) == (
            None,
            False,
            None,
        )


#: What each box meant in the catalogue before the two services were split. A proof is saved with its number only.
OLD_BOXES = {
    "document_1": "Final dissolution deed",
    "document_2": "Corporate deregistration confirmation",
    "document_3": "Tax deregistration confirmation",
    "document_4": "Licensing deregistration confirmation",
}


class _SavedProofs:
    """A practice of `code` whose boxes `numbers` were filled under the old catalogue."""

    def __init__(self, code: str, numbers: tuple[int, ...]) -> None:
        self.code = code
        self.rows = [
            {
                "slot_key": f"document_{n}",
                "waiver_reason": None,
                "issued_on": None,
                "document_id": n,
                "file_name": f"{OLD_BOXES[f'document_{n}']}.pdf",
                "waived": False,
                "live": True,
                "accessible": True,
            }
            for n in numbers
        ]

    async def fetchrow(self, _sql: str, practice_id: int) -> dict:
        return {"id": practice_id, "code": self.code}

    async def fetch(self, _sql: str, *_args: object) -> list[dict]:
        return self.rows


@pytest.mark.parametrize(
    ("code", "saved", "pending"),
    [
        ("tax_close_pma_company", (3,), False),
        ("tax_close_pma_company", (1,), True),  # the deed alone never closes the tax side
        ("company_dissolving", (1, 2, 3, 4), False),
        ("company_dissolving", (1, 2, 4), False),
        ("company_dissolving", (2,), True),  # the one saved in production on 2026-12-25
        ("company_dissolving", (3,), True),
    ],
)
async def test_a_proof_saved_under_the_old_catalogue_keeps_its_meaning(
    code, saved, pending
) -> None:
    conn = _SavedProofs(code, saved)
    _saved, files = files_by_slot(conn.rows)
    shown = [
        (slot["label"], file["file_name"])
        for slot in delivery_policy(code)["slots"]
        for file in files.get(slot["key"], [])
    ]
    assert all(f"{label}.pdf" == file_name for label, file_name in shown)
    progress = await documents_pending(conn, 7)
    assert (progress.pending, progress.accessible_any) == (pending, bool(shown))
