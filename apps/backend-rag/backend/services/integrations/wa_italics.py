"""WhatsApp italics, "_text_", removed from what a client writes before anybody reads it.

"_" is a letter for a regular expression, so in "_ciao_", "_how much is the D12_" or "_KITAS_" no reader found the word:
not the greeting, not the request for a person, not the price search, not the redaction of a passport number. The other
marks (* ~ `) are not letters.

One place only, where the leg has just read the thread: the readers before the package and the package itself must see the
same text. A greeting that only the package builder recognises is refused there and the client gets no answer.
"""

from __future__ import annotations

import re
from dataclasses import replace

from backend.services.integrations.wa_inbox_bot import BoundThreadContext

# A pair around a text on one line, with no space just inside; a "_" between two letters is part of the text. Links and
# e-mail addresses are skipped whole. "file_name", "_first_name", "____" and "5_000_000" stay as they are.
_ITALIC = re.compile(
    r"(?<!\w)_(?=[^\s_])(?P<text>(?:[^_\n]|(?<=\w)_(?=\w))*)(?<!\s)_(?![\w@])"
    r"|https?://\S+"
    r"|(?<!\S)[^\s@]+@\S+"
)


def without_italics(text: str) -> str:
    return _ITALIC.sub(lambda m: m[0] if m["text"] is None else m["text"], text)


def read_plain(bound: BoundThreadContext) -> BoundThreadContext:
    """The bound thread as the client meant it: the question and every turn of the history."""
    return replace(
        bound,
        query=without_italics(bound.query),
        history=[{**turn, "content": without_italics(turn["content"])} for turn in bound.history],
    )
