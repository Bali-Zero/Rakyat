"""Old example conversations and guides that the search never hands out.

They were written to show a tone, and they state as facts prices, times and conditions that are not true, or that contradict
the official price list. The owner decided on 2026-12-25 that no answer reads them. All 65 texts we have a copy of were read
that day against the price list: these 61 are out, and four stay (the C10 conversation, import duty, NPWP, LKPM). Nothing is
deleted: the passages stay in the store, and the client that every search goes through leaves them behind.
"""

from __future__ import annotations

from typing import Any, Final

EXAMPLES_COLLECTION: Final[str] = "training_conversations_hybrid"

# File names, without the folder, ".md" and the "training_" that the archive puts in front.
REFUSED_EXAMPLES: Final[frozenset[str]] = frozenset(
    {
        "FREELANCE KITAS (180 Days)",
        "TOPICS_INDEX",
        "WORKING KITAS (1 YEAR)",
        "b1-visa-conversation-english 2",
        "b1-visa-conversation-medan-pekat 2",
        "business_001_pt_pma_core_setup",
        "business_002_restaurant_best_practices",
        "business_028_pt_pma_restaurant_setup",
        "business_029_pt_pma_villa_rental",
        "business_032_pt_lokal_vs_pt_pma",
        "business_033_kbli_foreign_ownership",
        "c11-visa-10bubble-3bahasa 2",
        "c2_business_visit_conversation",
        "c7-visa-10bubble-3bahasa 2",
        "conv_whatsap",
        "corporate_income_tax_22_conversation_20251210",
        "d1_tourism_visa_conversation_20251210",
        "d2_business_visa_conversation_20251210",
        "e26_spouse_kitas_conversation_20251210",
        "e28a_investor_pma_conversation",
        "e31a_spouse_mixed_marriage_conversation",
        "e33g_digital_nomad_conversation",
        "expatriate_tax_obligations_conversation_20251210",
        "golden_visa_conversation_20251210",
        "indonesian_buying_property_conversation_20251210",
        "kbli_it_consulting_conversation_20251210",
        "kbli_restaurant_conversation_20251210",
        "kbli_villa_conversation_20251210",
        "legal_055_labor_dispute_resolution",
        "legal_058_intellectual_property_basics",
        "licenses_001_slhs_hygiene_certificate",
        "licenses_002_npbbkc_alcohol_license",
        "licenses_003_slhs_procedure",
        "licenses_004_npbbkc_procedure",
        "oss_nib_registration_conversation_20251210",
        "oss_nib_registration_full_conversation_20251210",
        "percakapan-b1-bahasa-bali 2",
        "percakapan-dependent-kitas-3bahasa 2",
        "percakapan-investor-kitap-3bahasa 2",
        "percakapan-investor-kitas-3versi 2",
        "pt_lokal_vs_pma_conversation_20251210",
        "pt_pma_company_setup_conversation_20251210",
        "pt_pma_company_setup_full_conversation_20251210",
        "pt_pma_setup_conversation_20251210",
        "realestate_046_indonesian_buying_property",
        "spouse_mixed_marriage_conversation",
        "tax_016_pph21_individual_indonesian",
        "tax_019_ppn_vat_full_cycle",
        "tax_020_bpjs_insurance",
        "tax_022_spt_annual_tax",
        "tax_024_pph21_foreign_employees",
        "tax_pph_ppn_conversation",
        "transfer_pricing_conversation_20251210",
        "visa_001_e33g_digital_nomad_basic",
        "visa_003_e28a_investor_kitas",
        "visa_004_d1_tourism_multiple_entry",
        "visa_005_d12_business_investigation",
        "visa_006_retirement_visas_e33e_e33f",
        "visa_010_notebooklm_session1",
        "visa_011_notebooklm_session2",
        "visa_016_official_imigrasi_series_A_B_F_C",
    }
)

# How many more passages to ask for, so that the ones left behind are replaced. A good passage that comes after more than
# sixty refused ones is far from the question: the search then gives back fewer passages, or none.
SPARE_PASSAGES: Final[int] = 60


def is_refused_example(payload: dict[str, Any]) -> bool:
    """True for a passage of a refused example, by its identity fields and never by its words."""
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
