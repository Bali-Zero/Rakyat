"""Sixteen example conversations that the search never hands out.

They were written in December 2025 to show a tone, and they state as facts prices, times and conditions that are no longer
true. The owner decided on 2026-12-25 that no answer reads them. Nothing is deleted: the passages stay in the store, and the
client that every search goes through leaves them behind.
"""

from __future__ import annotations

from typing import Any, Final

EXAMPLES_COLLECTION: Final[str] = "training_conversations_hybrid"

# File names, without the folder, ".md" and the "training_" that the archive puts in front.
REFUSED_EXAMPLES: Final[frozenset[str]] = frozenset(
    {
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
    }
)

# How many more passages to ask for, so that the ones left behind are replaced. On 393 real questions at most 55 refused
# passages came before the eighth good one.
SPARE_PASSAGES: Final[int] = 60


def is_refused_example(payload: dict[str, Any]) -> bool:
    """True for a passage of one of the sixteen, by its identity fields and never by its words."""
    for fields in (payload, payload.get("metadata")):
        if not isinstance(fields, dict):
            continue
        for key, value in fields.items():
            if key in ("text", "content") or not isinstance(value, str):
                continue
            name = value.rsplit("/", 1)[-1].removesuffix(".md").removeprefix("training_")
            if name in REFUSED_EXAMPLES:
                return True
    return False
