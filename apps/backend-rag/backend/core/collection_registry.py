"""Canonical logical-to-physical Qdrant collection registry."""

from __future__ import annotations

from typing import Final

SKILLS_MIRROR_COLLECTION: Final[str] = "bali_zero_skills_hybrid"

CANONICAL_LOGICAL_COLLECTIONS: Final[tuple[str, ...]] = (
    "bali_zero_pricing_hybrid",
    "visa_oracle",
    "kbli_2025_final",
    "tax_genius",
    "legal_unified",
    # Closed on 2026-12-25: no search reads it (core/refused_examples.py). It stays listed
    # because the passages are still in the store.
    "training_conversations_hybrid",
    "immigration_circulars",
    "balizero_news",
    # R5 AIL #1 (2026-05-17): Mata-Garuda skills/reflections/insights mirrored
    # to Qdrant Cloud (613 docs). Replaces local-only bali_zero_skills_local.
    SKILLS_MIRROR_COLLECTION,
    # Sprint 2 Shadow Graphing (2026-04-25): NLM-extracted claims projected
    # offline into Qdrant for sub-second runtime retrieval. Schema is
    # NLMShadowChunk (NOT HierarchicalChunk) — kept fully separate so
    # legal_unified / visa_oracle / etc. payloads stay rigid.
    "nlm_shadow_hybrid",
    # SPEC v2 D3 (2026-07-17, F1b): pre-vetted curated Q&A (E33/golden/prewarm/
    # guides corpora), embedded on the QUESTION. Flat payload: {question(as
    # "text"), answer, domain, lang, source_ref, source_date, confidence_class,
    # law_refs, source_priority}. Populated by scripts/curated_qa_harvest.py,
    # read by the D3-L2 grounding-injection step in orchestrator_core.py.
    "curated_qa",
)

LOGICAL_TO_PHYSICAL_COLLECTIONS: Final[dict[str, str]] = {
    "bali_zero_pricing_hybrid": "bali_zero_pricing_hybrid",
    "visa_oracle": "visa_oracle",
    "kbli_2025_final": "kbli_2025_final_hybrid",
    "tax_genius": "tax_genius_hybrid",
    "tax_genius_hybrid": "tax_genius_hybrid",
    "legal_architect": "legal_unified_hybrid_hybrid",
    "legal_unified": "legal_unified_hybrid_hybrid",
    "legal_unified_hybrid": "legal_unified_hybrid_hybrid",
    "training_conversations_hybrid": "training_conversations_hybrid",
    "immigration_circulars": "immigration_circulars",
    "balizero_news": "balizero_news",
    "tax_updates": "tax_genius_hybrid",
    "tax_knowledge": "tax_genius_hybrid",
    "legal_updates": "legal_unified_hybrid_hybrid",
    "legal_intelligence": "legal_unified_hybrid_hybrid",
    # R5 AIL #1: skills on Qdrant Cloud
    SKILLS_MIRROR_COLLECTION: SKILLS_MIRROR_COLLECTION,
    # Sprint 2 Shadow Graphing
    "nlm_shadow_hybrid": "nlm_shadow_hybrid",
    # SPEC v2 D3 (F1b): curated Q&A — no hybrid successor yet.
    "curated_qa": "curated_qa",
}

CANONICAL_COLLECTION_ALIASES: Final[dict[str, str]] = {
    "bali_zero_pricing_hybrid": "bali_zero_pricing_hybrid",
    "visa_oracle": "visa_oracle",
    "kbli_2025_final": "kbli_2025_final",
    "kbli_2025_final_hybrid": "kbli_2025_final",
    "tax_genius": "tax_genius",
    "tax_genius_hybrid": "tax_genius",
    "tax_updates": "tax_genius",
    "tax_knowledge": "tax_genius",
    "legal_architect": "legal_unified",
    "legal_unified": "legal_unified",
    "legal_unified_hybrid": "legal_unified",
    "legal_unified_hybrid_hybrid": "legal_unified",
    "legal_updates": "legal_unified",
    "legal_intelligence": "legal_unified",
    "training_conversations_hybrid": "training_conversations_hybrid",
    "immigration_circulars": "immigration_circulars",
    "balizero_news": "balizero_news",
    "intel_authoritative_sources": "balizero_news",
    "nlm_shadow_hybrid": "nlm_shadow_hybrid",
    # R5 AIL #1
    SKILLS_MIRROR_COLLECTION: SKILLS_MIRROR_COLLECTION,
    # SPEC v2 D3 (F1b)
    "curated_qa": "curated_qa",
}


def resolve_collection_name(collection_name: str) -> str:
    """Resolve a logical collection name to the live physical Qdrant collection."""
    return LOGICAL_TO_PHYSICAL_COLLECTIONS.get(collection_name, collection_name)


def is_known_collection(collection_name: str) -> bool:
    """Return True when the collection name is defined in the logical registry."""
    return collection_name in LOGICAL_TO_PHYSICAL_COLLECTIONS


def get_canonical_collection_names() -> tuple[str, ...]:
    """Return the canonical logical collection names exposed across the platform."""
    return CANONICAL_LOGICAL_COLLECTIONS


def canonicalize_collection_name(collection_name: str) -> str:
    """Normalize aliases and physical names back to the canonical logical name."""
    return CANONICAL_COLLECTION_ALIASES.get(collection_name, collection_name)
