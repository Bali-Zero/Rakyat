"""WhatsApp italics, "_text_": the readers of a client's message see the text without the marks.

"_" is a letter for a regular expression, so in "_ciao_", "_how much is the D12_" or "_KITAS_" no reader found the word:
not the greeting, not the request for a person, not the price search, not the redaction of a passport number. The other
marks (* ~ `) are not letters.

The text travels as the client wrote it, and each reader takes the marks away for itself, with this one function: the leg
and the package builder must see the same text, or a greeting that only the builder recognises is refused there and nobody
answers. The redaction reads both forms, see ``redact_twice``.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any

from backend.services.rag.agentic import wa_dlp

logger = logging.getLogger(__name__)

# A pair around a text on one line, with no space just inside; a "_" between two letters is part of the text. Links and
# e-mail addresses are skipped whole. "file_name", "_first_name", "____" and "5_000_000" stay as they are.
_ITALIC = re.compile(
    r"(?<!\w)_(?=[^\s_])(?P<text>(?:[^_\n]|(?<=\w)_(?=\w))*)(?<!\s)_(?![\w@])"
    r"|https?://\S+"
    r"|(?<!\S)[^\s@]+@\S+"
)


def without_italics(text: str) -> str:
    return _ITALIC.sub(lambda m: m[0] if m["text"] is None else m["text"], text)


def plain_turns(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**turn, "content": without_italics(str(turn.get("content", "")))} for turn in history]


def redact_twice(
    history: list[dict[str, Any]], chunks: list[dict[str, Any]], search_query: str | None = None
) -> wa_dlp.DlpResult:
    """The redaction of ``wa_dlp``, unchanged, on the text as written and then on the same text without italics.

    Covered is what it covers in either form. The second reading alone would lose something: a card number after "_Rp_"
    is redacted as written, and taken for a price after "Rp". Without italics this is one call of today's redaction.
    """
    texts = [str(turn.get("content", "")) for turn in history] + [search_query or ""]
    if all(without_italics(text) == text for text in texts):
        return wa_dlp.redact_package_fields(history, chunks, search_query)
    # One state for both readings, or two values would share the placeholder "[PII-CARD-1]".
    state = wa_dlp._RedactionState()

    def redact(text: str) -> str:
        covered = wa_dlp._redact_one(text, state)
        clean = without_italics(covered)
        return clean if clean == covered else wa_dlp._redact_one(clean, state)

    result = wa_dlp.DlpResult(
        history=[{**turn, "content": redact(str(turn.get("content", "")))} for turn in history],
        chunks=[
            {**chunk, "text": wa_dlp._redact_one(str(chunk.get("text", "")), state)}
            for chunk in chunks
        ],
        search_query=redact(search_query) if search_query else search_query,
        reversal_map=state.reversal_map,
        hits=state.hits,
    )
    if result.hits:  # The same line as `wa_dlp`: categories and counts, never a value.
        logger.info("wa_dlp: redacted %s", dict(Counter(hit.category for hit in result.hits)))
    return result
