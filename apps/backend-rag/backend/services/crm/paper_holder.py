"""Whose paper is it: the name that was read on a document against the name of the client."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

#: The letters that Unicode does not take apart, and the ones that a passport can write with two.
_ONE_LETTER = str.maketrans(
    {"Ł": "L", "Ø": "O", "Đ": "D", "Ð": "D", "Æ": "AE", "Œ": "OE", "Þ": "TH"}
)
_TWO_LETTERS = str.maketrans({"Ä": "AE", "Ö": "OE", "Ü": "UE", "Ø": "OE", "Å": "AA"})


def _words(name: Any) -> set[str]:
    """The words of a name in every way that a passport can write them.

    Bär is BAR or BAER. In a word of five letters or more the E is dropped too, for a name that was
    typed without its dots: MUELLER is Muller. Empty when a letter would be lost: a name in another
    alphabet says nothing of another person.
    """
    typed = unicodedata.normalize("NFC", str(name or "").upper())
    words: set[str] = set()
    for written in (typed, typed.translate(_TWO_LETTERS)):
        plain = unicodedata.normalize("NFKD", written.translate(_ONE_LETTER))
        if any(char.isalpha() and not char.isascii() for char in plain):
            return set()
        plain = re.sub(r"\b(P)\.\s?(T)\b|\b(C)\.\s?(V)\b", r"\1\2\3\4", plain)  # P.T. is PT
        words |= set(re.findall("[A-Z]{2,}", re.sub(r"[^\x00-\x7f]", "", plain)))
    return words | {re.sub("(?<=[AOU])E", "", word) for word in words if len(word) >= 5}


def names_another(document: Mapping[str, Any], client: Mapping[str, Any]) -> bool:
    """A name was read on the paper, and not one word of it is in the name of the client.

    One word in common is not proof of the same person, but the rest can be a second name or a
    spelling: such a paper is left to the people who file it. The name of a company proves nothing:
    as a client it has the papers of its people, and on a paper it can be the sponsor.
    """
    if client.get("client_type") == "company":
        return False
    own = _words(client["full_name"])
    ocr = document.get("ocr_extracted_data")
    raw = ocr.get("raw_response") if isinstance(ocr, Mapping) else None
    raw = raw if isinstance(raw, Mapping) else {}
    # ``full_name`` is on the papers read until December 2026. ``holder_name`` is how the reader of
    # today calls it, and it does not keep it yet: until it does, a new paper names nobody.
    holder = _words(raw.get("full_name")) or _words(raw.get("holder_name"))
    return bool(holder and own) and not holder & own and not (holder | own) & {"PT", "CV"}
