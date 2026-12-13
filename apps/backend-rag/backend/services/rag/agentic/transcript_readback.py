"""Narrow, read-only transcription of a selected KBLI number.

The transcript is caller-supplied. It cannot authorize a lookup, a write or
a claim about the classification. Return None on ambiguity so the ordinary
answer path can ask for clarification or retrieve independent evidence.
"""

from __future__ import annotations

import re

# Match the whole intent, including the output constraint. A mixed request,
# eligibility question or request to perform an action cannot take this path.
_REQUEST = re.compile(
    r"(?:(?:back to (?:our|my|the) project|torniamo al progetto|kembali ke proyek)"
    r"(?: in (?:inglese|italiano|english))? )?"
    r"(?:"
    r"(?:which|what)(?: is| was)? (?:the )?(?:(?:last|latest|chosen|selected) )?"
    r"kbli(?: code)? (?:did (?:i|we) (?:choose|select|pick)|(?:i|we) (?:chose|selected|picked))"
    r"|qual[e]? (?:è |era )?(?:il )?(?:codice )?kbli (?:ho|abbiamo) scelto"
    r"|(?:kode )?kbli (?:apa|mana) yang (?:saya|kami|kita) pilih"
    r") (?:give |return |reply with |write |rispondi con )?"
    r"(?:only (?:the )?(?:number|digits)|(?:number|digits) only|solo (?:il )?numero|"
    r"hanya (?:angka|angkanya)|angka saja)"
)
_SELECTED = re.compile(
    r"(?:(?:correction|correzione|koreksi) )?"
    r"(?:(?:i|we) (?:chose|selected|picked)|(?:ho|abbiamo) scelto|(?:saya|kami|kita) memilih)"
    r" (?:il |kode |the )?(?:codice )?kbli (?:code )?([0-9]{5})(?: instead)?"
)
_RECAP = re.compile(r"\b(?:recap|summari[sz]e|restate|riepiloga|riporta|riassumi|ringkas)\b")
_CODE = re.compile(
    r"\b(?:kbli|activity code|codice attività|kode kegiatan|(?:selected|chosen) code)\b"
)
_EXISTING = re.compile(
    r"\b(?:current|chosen|selected|confirmed|existing|previous|my|our|"
    r"attual\w*|confermat\w*|corrett\w*|aggiornat\w*|scelt\w*|mio|nostro|"
    r"sekarang|terakhir|dipilih)\b"
)
_FIELD = re.compile(
    r"(?:^|(?<=\.))[ \t\-•]*(?:(?:codice |kode )?kbli(?: code)?|codice attività(?: \(kbli\))?)"
    r"[ \t]*:[ \t]*([0-9]{5})[ \t]*(?:\.(?=\s|$)|$)",
    re.MULTILINE,
)
_ATTRIBUTION = re.compile(
    r"\b(?:you (?:supplied|provided|gave|selected|chose)|"
    r"hai (?:indicato|fornito|scelto|confermato|comunicato)|"
    r"(?:forniti|indicati|confermati|provengono|vengono) da te|"
    r"(?:tue indicazioni|tuoi dati|tua correzione)|"
    r"(?:anda|kamu) (?:berikan|pilih))\b"
)
_UNSETTLED = re.compile(
    r"\b(?:suggest\w*|recommend\w*|maybe|might|could|perhaps|example|"
    r"propos\w*|alternativ\w*|unconfirmed|hypothetical|tentative|instead|possible|options?|"
    r"not (?:selected|chosen|confirmed)|never (?:selected|chose)|did not (?:select|choose)|"
    r"non (?:confermat\w*|scelt\w*|hai scelto)|ipotesi|esempio|consigl\w*|"
    r"sugger\w*|potrebbe|forse|contoh|saran(?:kan|nya)?|menyarankan|mungkin)\b"
)
_RESET = re.compile(
    r"\b(?:cancel\w*|withdraw\w*|forget|discard|wrong|mistake|ignore|reset|"
    r"changed my mind|no longer|not my|not the right|never mind|not confirmed|"
    r"correction|corregg\w*|correzione|koreksi|not that|changed|different (?:one|code|choice)|"
    r"annull\w*|ritir\w*|dimentica|ignora|sbagliat\w*|"
    r"ho cambiato idea|batal\w*|lupakan|salah|project|progetto|proyek)\b"
)
_NUMBER = re.compile(r"\b[0-9]{5}\b")
_REVISION = re.compile(
    r"\b(?:updat\w*|chang\w*|revis\w*|replac\w*|switch\w*|supersed\w*|"
    r"aggiornat\w*|modific\w*|sostitui\w*|cambiat\w*|ganti\w*|diganti|diubah)\b"
)
_TOPIC_SWITCH = re.compile(
    r"^(?:now a new topic|new topic|(?:ora )?cambio argomento|ganti topik)[.,:!]\s*"
)
_INFO_REQUEST = re.compile(
    r"(?:what (?:is|are)|how (?:do|does)|tell me about|explain|parlami di|"
    r"spiegami|cos[’']è|apa(?: itu)?|jelaskan) [\w '’\-]+[.?]?"
    r"(?: (?:jawab singkat|rispondi brevemente|answer briefly)(?: dengan sumber| con fonti| with sources)?\.?)?"
)
_CHOICE = re.compile(
    r"\b(?:code|classification|category|choose|select|use|pick|take|prefer|go with|"
    r"that|other|another|one|it|codice|categoria|scel\w*|prend\w*|usar\w*|"
    r"quell\w*|altr\w*|kode|kategori|pilih\w*|pakai|ambil|lain)\b"
)
_CONFIRMATION = re.compile(
    r"^(?:sure|done|noted|yes|ok(?:ay)?|agreed|certainly|certo|fatto|va bene|"
    r"ricevuto|sì|si|bisa|sudah|dicatat|baik|ya|setuju)\b"
)


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def _recap_number(reply: str) -> str | None:
    plain = reply.casefold().replace("*", "").replace("`", "")
    fields = _FIELD.findall(plain)
    if len(fields) != 1 or not _ATTRIBUTION.search(plain) or _UNSETTLED.search(plain):
        return None
    # An attributed recap may explain the correction using the old number.
    # Only explicitly superseded numbers can be ignored.
    current = re.sub(
        r"\b(?:al posto di|invece di|replacing|previously|menggantikan) [0-9]{5}\b", "", plain
    )
    return fields[0] if set(_NUMBER.findall(current)) == set(fields) else None


def _clear_since(turns: list[tuple[str, str]], *, declaration: bool = False) -> bool:
    """Later turns can veto a copy, never supply a code by implication.

    A user can accept another option with a short affirmation, without ever
    typing the number again. Only skip unrelated questions and their replies.
    """
    if not turns:
        return True
    for _, content in turns:
        text = content.casefold()
        if _CODE.search(text) or _NUMBER.search(text) or _UNSETTLED.search(text):
            return False
        if _RESET.search(text) or _REVISION.search(text):
            return False
    # Only a direct declaration can have an acknowledgement here. A recap
    # already includes its assistant reply. Do not cross an open exchange.
    if declaration:
        role, ack = turns[0]
        if role != "assistant" or len(ack) >= 600 or "?" in ack or _CHOICE.search(_words(ack)):
            return False
        turns = turns[1:]
    if not turns:
        return True
    if len(turns) != 2 or [role for role, _ in turns] != ["user", "assistant"]:
        return False
    # At most one unrelated information exchange. A long explanation may
    # end outside the visible window, but no subsequent assent can follow.
    question = _TOPIC_SWITCH.sub("", " ".join(turns[0][1].casefold().split()))
    reply = _words(turns[1][1])
    return bool(
        _INFO_REQUEST.fullmatch(question)
        and not _CHOICE.search(question)
        and reply
        and not _CONFIRMATION.match(reply)
    )


def selected_code_readback(query: str, history: list[tuple[str, str]]) -> str | None:
    """Copy a value from visible conversation text, never from retrieved documents."""
    if not history or not _REQUEST.fullmatch(_words(query)):
        return None
    for index in range(len(history) - 1, -1, -1):
        role, content = history[index]
        if role != "user":
            continue
        if len(content) >= 600:
            return None
        words = _words(content)
        choice = _SELECTED.fullmatch(words)
        if choice and "?" not in content:
            return choice[1] if _clear_since(history[index + 1 :], declaration=True) else None
        if _RECAP.search(words) and _CODE.search(words):
            if not _EXISTING.search(words) or _UNSETTLED.search(words) or index + 1 == len(history):
                return None
            speaker, reply = history[index + 1]
            if speaker != "assistant" or len(reply) >= 600:
                return None
            code = _recap_number(reply)
            if not code:
                return None
            if any(
                number != code
                for previous_role, text in history[: index + 1]
                if previous_role == "user"
                for number in _NUMBER.findall(text)
            ):
                return None
            return code if _clear_since(history[index + 2 :]) else None
        # Skip intervening questions on unrelated topics only.
        if _CODE.search(words) or _RESET.search(words) or _NUMBER.search(words):
            return None
    return None
