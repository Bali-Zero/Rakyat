"""Extract legal and business mentions for both the service and the standalone linker."""

from __future__ import annotations

import re

_ENTITY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Laws and regulations
    ("undang_undang", re.compile(r"UU\s*(?:No\.?\s*)?(\d+)\s*(?:Tahun\s*)?(\d{4})", re.IGNORECASE)),
    (
        "peraturan_pemerintah",
        re.compile(r"PP\s*(?:No\.?\s*)?(\d+)\s*(?:Tahun\s*)?(\d{4})", re.IGNORECASE),
    ),
    ("perpres", re.compile(r"Perpres\s*(?:No\.?\s*)?(\d+)\s*(?:Tahun\s*)?(\d{4})", re.IGNORECASE)),
    ("permen", re.compile(r"Permen\w*\s*(?:No\.?\s*)?(\d+)\s*(?:Tahun\s*)?(\d{4})", re.IGNORECASE)),
    # CONTEXT-style prefixes observed in legal_unified payloads:
    # `PP - NO 6624 - TAHUN 2021`, `UU - NO 11 - TAHUN 2020`
    (
        "ctx_law",
        re.compile(
            r"\b(UU|PP|Perpres|Permen\w*)\s*-\s*NO\s+(\d+)\s*-\s*TAHUN\s+(\d{4})",
            re.IGNORECASE,
        ),
    ),
    # KBLI codes
    ("kbli", re.compile(r"KBLI\s*(\d{4,5})", re.IGNORECASE)),
    # Visa types
    ("visa", re.compile(r"\b(KITAS|KITAP|VITAS|KUNJUNGAN|B211A?|C312|VOA)\b", re.IGNORECASE)),
    # Permits
    ("izin", re.compile(r"\b(NIB|SIUP|TDP|NPWP|IMB|AMDAL|OSS|RPTKA|IMTA)\b", re.IGNORECASE)),
    # Company types
    ("company", re.compile(r"\b(PT\s*PMA|PT\s*PMDN|PT\s*Perorangan|CV)\b", re.IGNORECASE)),
    # Tax types
    ("tax", re.compile(r"\b(PPh\s*\d{1,2}|PPN|PBB|BPHTB|SPT)\b", re.IGNORECASE)),
    # Government bodies
    ("gov", re.compile(r"\b(BKPM|DJP|Kemenkumham|Kemenaker|Imigrasi|BPN)\b", re.IGNORECASE)),
]


def extract_mentions(text: str) -> list[dict[str, str]]:
    """Extract entity mentions from text using regex patterns.

    Returns list of dicts with 'type', 'text', 'normalized' keys.
    """
    mentions: list[dict[str, str]] = []
    seen: set[str] = set()

    for entity_type, pattern in _ENTITY_PATTERNS:
        for match in pattern.finditer(text):
            mention_text = match.group(0).strip()
            normalized = mention_text.upper().replace(".", "").replace(" ", "_")

            if normalized not in seen:
                seen.add(normalized)
                mentions.append(
                    {
                        "type": entity_type,
                        "text": mention_text,
                        "normalized": normalized,
                    }
                )

    return mentions
