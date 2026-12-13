"""Read-only tool selection for WhatsApp. No generated planning call.

The original text is always the only search input. History can suggest an
extra public index, never a past product for pricing or a classification code.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from functools import lru_cache
from typing import Any

from backend.services.integrations import wa_dialogue
from backend.services.misc.pricing_intent import has_pricing_intent
from backend.services.rag.agentic.query_plan import QueryDomain

logger = logging.getLogger(__name__)

# A single stable service named by the user and confirmed by the reply.
# No prior user/assistant content or identifiers become query tokens.
_INDEX = {
    "KITAS": "visa_oracle",
    "KITAP": "visa_oracle",
    "PT PMA": "kbli_2025_final",
    "NPWP": "nuzantara_general_hybrid",
}


def companion_index(
    query: str, domain: QueryDomain, history: list[dict[str, str]]
) -> tuple[str, str] | None:
    if domain != QueryDomain.GENERAL or has_pricing_intent(query):
        return None
    pair = wa_dialogue._pair(history)
    if not pair:
        return None
    subject = "KITAS" if wa_dialogue._active_request(history) else wa_dialogue._topic(*pair)
    if not subject or subject not in _INDEX:
        return None
    return subject, _INDEX[subject]


def corroborates(subject: str, chunk: dict[str, Any]) -> bool:
    return bool(re.search(r"\b" + re.escape(subject) + r"\b", chunk["text"], re.I))


_CODE = re.compile(r"\bKBLI\s*[:#-]?\s*([0-9]{5})\b", re.I)
# The index contains Markdown titles. Other numbers in the body can be
# postal codes or excluded activities, and cannot identify the record.
_TITLE = re.compile(r"^\s*#*\s*(?:kode(?:\s+kbli)?|kbli)\s*[:#-]?\s*([0-9]{5})\b", re.I)


def requested_code(query: str) -> str | None:
    codes = set(_CODE.findall(query))
    if len(codes) == 1 and set(re.findall(r"\b[0-9]{5}\b", query)) <= codes:
        return next(iter(codes))
    return None


def record_matches(hit: dict[str, Any], code: str) -> bool:
    metadata = hit.get("metadata")
    ids = set()
    if isinstance(metadata, dict):
        ids = {
            str(metadata[k]).strip()
            for k in ("kode_kbli_2025", "kode_kbli", "kode")
            if metadata.get(k) is not None
        }
    title = _TITLE.match(hit["text"])
    if title:
        ids.add(title[1])
    return ids == {code}


def same_or_general(chunk: dict[str, Any], code: str) -> bool:
    heading = _TITLE.match(chunk["text"])
    return not heading or heading[1] == code


@lru_cache(maxsize=1)
def _catalogue() -> Any:
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    return KBLICanonicalLookupTool()


async def exact_evidence(code: str) -> str | None:
    """An authoritative miss is the empty string. Only None permits indexed recovery."""
    try:
        async with asyncio.timeout(2):
            tool = await asyncio.to_thread(_catalogue)
            record = json.loads(await tool.execute(code=code))
        if record.get("code") == code:
            if record.get("found") is True and record.get("title"):
                return json.dumps(record, ensure_ascii=False, sort_keys=True)
            if record.get("reason") == "CODE_NOT_IN_KBLI_2025_CANONICAL":
                return ""
    except Exception:
        logger.warning("wa_package_builder: canonical code tool unavailable")
    return None
