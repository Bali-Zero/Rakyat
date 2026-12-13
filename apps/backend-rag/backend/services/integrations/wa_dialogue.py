"""Resolve short WhatsApp turns using only the preceding exchange.

An assistant can list examples without changing the customer's subject.
Only fixed labels and questions may be inferred. No history text is copied
into a lookup and no factual answer is scripted here.
"""

from __future__ import annotations

import re

from backend.services.misc.pricing_intent import has_pricing_intent

_TOPICS = frozenset({"KITAS", "KITAP", "PT PMA", "NPWP", "E33G", "E28A"})
_ALTERNATIVE = re.compile(r"\b(?:or|atau|oppure|o|vs|versus|instead|invece|bukan)\b", re.I)
# A negative customer turn is ambiguous unless the negative expression
# explicitly refers to missing paperwork or sponsorship.
_NEGATIVE = re.compile(
    r"\b(?:non|senza|niente|nessun|no|not|neither|without|don['’]t|doesn['’]t|"
    r"isn['’]t|bukan|tidak|tanpa)\b",
    re.I,
)
_CONSTRAINT = re.compile(
    r"\b(?:non (?:ho|abbiamo|ha)(?: ancora)?|senza|no|without|"
    r"(?:don['’]t|doesn['’]t|not) have|tidak (?:punya|memiliki|ada)|tanpa)"
    r"\s+(?:(?:un|uno|una|il|la|i|gli|le|a|an|the|any|my)\s+)?"
    r"(?:sponsor|penjamin|document[oi]|documents?|paperwork|dokumen|passaporto|passport|paspor)\b"
    r"|\btidak apa[- ]apa\b",
    re.I,
)
_OTHER = re.compile(r"\b(?:KITAP|VITAS|KBLI|E\d{2}[a-z]?|[BCDF]\d{1,2}[a-z]?)\b", re.I)
# In "per il KITAS servono invece i documenti della PT PMA", the
# requirement still belongs to KITAS. Normalize this construction only
# for topic classification. Keep other transitions in the same answer.
_PAPERWORK_CONTRAST = re.compile(
    r"\b(KITAS(?:[ \t]+(?:investor|investitore|di lavoro|familiare))?"
    r"[ \t]+(?:servono|occorrono|sono richiesti))[ \t]+invece"
    r"(?=[ \t]+(?:(?:i|gli|dei|degli)[ \t]+)?(?:documenti|allegati)\b)",
    re.I,
)
_SWITCH = re.compile(
    r"\b(?:passiamo|invece|ora parliamo|switch|instead|move on to|ganti topik|beralih)\b"
    r"[^.!?\n]{0,60}\b(?:PT\s+PMA|NPWP|OSS|NIB)\b",
    re.I,
)
_COMPARE = re.compile(
    r"\b(?:KITAS|PT\s+PMA|NPWP)[\s,;:]*(?:/|or|vs|o|atau|oppure|e|and|dan)\s*"
    r"(?:(?:per|la|il|un|a|an|the|for|untuk)\s+){0,3}(?:l['’])?(?:KITAS|PT\s+PMA|NPWP)\b",
    re.I,
)
_PAPERWORK = re.compile(
    r"\b(?:document[ois]?|documentation|dokumen(?:nya)?|paperwork|passaport[oi]|passport|paspor|foto|photo|"
    r"checklist|allegat\w*|lampiran|NIB|RPTKA)\b",
    re.I,
)
_OTHER_CHOICES = {"altro", "other", "something else", "lainnya"}
_PURPOSES = {
    "work": ("lavoro", "work", "kerja"),
    "investment": ("investimento", "investment", "investasi"),
    "family": ("famiglia", "family", "keluarga"),
    "retirement": ("pensione", "retirement", "pensiun"),
}
_LANGS = ("it", "en", "id")
_CHOICES = {word: key for key, words in _PURPOSES.items() for word in words} | {
    "lavoratore": "work",
    "dipendente": "work",
    "employment": "work",
    "investitore": "investment",
    "investor": "investment",
    "coniuge": "family",
    "spouse": "family",
    "pasangan": "family",
    "pensionato": "retirement",
    "retired": "retirement",
}
_DOCUMENT_ITEMS = {
    "documento",
    "documenti",
    "document",
    "documents",
    "travel document",
    "dokumen",
    "passaporto",
    "passport",
    "paspor",
    "foto",
    "photo",
    "nib",
    "npwp",
    "cv",
    "rptka",
    "oss",
}
_OPENERS = {
    "it": (
        "come si richiede il kitas",
        "come si richiede un kitas",
        "come richiedere il kitas",
        "come posso richiedere il kitas",
        "come si fa il kitas",
        "come faccio a richiedere il kitas",
        "come ottenere il kitas",
        "come posso ottenere il kitas",
        "come faccio a ottenere il kitas",
    ),
    "en": ("how do i apply for a kitas", "how do i get a kitas", "how to apply for kitas"),
    "id": ("bagaimana cara mengurus kitas", "cara mengurus kitas", "cara membuat kitas"),
}
_DOCUMENTS = {
    "it": (
        "e quali documenti servono",
        "quali documenti servono",
        "che documenti servono",
        "e i documenti",
        "e che documenti servono",
        "quali documenti occorrono",
    ),
    "en": (
        "what documents do i need",
        "what documents are required",
        "and what documents do i need",
    ),
    "id": ("syaratnya apa", "apa saja syaratnya", "dokumen apa saja yang diperlukan"),
}
_DURATION = {
    "it": ("quanto tempo ci vuole", "e quanto tempo ci vuole", "quanto ci vuole"),
    "en": ("how long does that take", "how long does it take"),
    "id": ("berapa lama prosesnya", "berapa lama"),
}
# The only direct answers are questions about purpose. The second turn
# prompts for a short choice rather than repeating the original question.
_ASK = {
    "it": (
        "Per il KITAS partiamo dal motivo del soggiorno in Indonesia.",
        "Per la lista dei documenti del KITAS, chi ti sponsorizza? "
        "Puoi rispondere «lavoro» se ti assume un’azienda, «investimento» per la tua società, "
        "«famiglia», «pensione» o «altro».",
        "Per stimare i tempi del KITAS mi serve il motivo del soggiorno.",
        "È per lavoro, investimento, famiglia, pensione o altro?",
    ),
    "en": (
        "What is the purpose of your stay in Indonesia for this KITAS?",
        "To list the documents for your KITAS, I need to know the purpose of your stay.",
        "To estimate the timing for your KITAS, I need to know the purpose of your stay.",
        "Work, investment, family, retirement or something else? A word is enough.",
    ),
    "id": (
        "Untuk mengajukan KITAS, apa tujuan Anda tinggal di Indonesia?",
        "Untuk menentukan dokumen KITAS, saya perlu tahu tujuan Anda tinggal di Indonesia.",
        "Untuk memperkirakan waktu pengurusan KITAS, saya perlu tahu tujuan Anda.",
        "Kerja, investasi, keluarga, pensiun atau lainnya? Cukup jawab satu kata.",
    ),
}
_QUESTIONS = {
    "it": (
        "Come si richiede il KITAS per {}?",
        "Quali documenti servono per richiedere il KITAS per {}?",
        "Quanto tempo ci vuole per ottenere il KITAS per {}?",
    ),
    "en": (
        "How do I apply for a {} KITAS?",
        "What documents do I need for a {} KITAS?",
        "How long does a {} KITAS take?",
    ),
    "id": (
        "Bagaimana cara mengurus KITAS {}?",
        "Apa saja syarat dokumen KITAS {}?",
        "Berapa lama proses KITAS {}?",
    ),
}
_INTENTS = {
    phrase: (lang, kind)
    for kind, group in enumerate((_OPENERS, _DOCUMENTS, _DURATION))
    for lang, phrases in group.items()
    for phrase in phrases
}
_PROMPTS = {
    (lang, kind): parts[kind] if lang == "it" and kind == 1 else f"{parts[kind]} {parts[-1]}"
    for lang, parts in _ASK.items()
    for kind in range(3)
}
_OTHER_PROMPT = {
    "it": "Per quale attività vuoi soggiornare in Indonesia? Descrivimela in una frase e vediamo quale percorso valutare per il KITAS.",
    "en": "What are you planning to do in Indonesia? One sentence will help me narrow down the KITAS options.",
    "id": "Kegiatan apa yang akan Anda lakukan di Indonesia? Ceritakan secara singkat agar saya bisa membantu memilih jenis KITAS.",
}


def _phrase(text: str) -> str:
    if len(text) > 100:
        return ""
    phrase = " ".join(text.casefold().split()).rstrip("?! .")
    return re.sub(r"^(?:ciao|buongiorno|hi|hello|halo|hai)[,!]?\s+", "", phrase)


def is_short_intake(text: str) -> bool:
    return _phrase(text) in _INTENTS


def _pair(history: list[dict[str, str]]) -> tuple[str, str] | None:
    if len(history) < 2:
        return None
    user, assistant = history[-2:]
    for turn, role in ((user, "user"), (assistant, "assistant")):
        if not isinstance(turn, dict) or turn.get("role") != role:
            return None
        text = turn.get("content")
        if not isinstance(text, str) or not text.strip() or len(text) > 4096:
            return None
    return user["content"], assistant["content"]


def _choice(text: str) -> str | None:
    return _CHOICES.get(re.sub(r"^(?:per (?:il |la )?|for |untuk )", "", _phrase(text)))


def _explicit_purpose(text: str) -> str | None:
    # A word such as "work" in a free sentence can describe the sponsor
    # instead of the applicant. Only accept a complete service request.
    phrase = _phrase(text)
    for prefix in ("kitas", *[item for items in _OPENERS.values() for item in items]):
        if phrase.startswith(prefix + " "):
            return _choice(phrase[len(prefix) + 1 :])
    return None


def _negative(text: str) -> bool:
    # Source numbers such as "No. 11/2024" are frequent in assistant answers.
    without_numbers = re.sub(r"\bno\.\s*(?=\d)", "", text, flags=re.I)
    return bool(_NEGATIVE.search(_CONSTRAINT.sub(" ", without_numbers)))


def _menu_only(text: str) -> bool:
    """Every alternative must join two purposes or two document items.

    An unrelated mention of paperwork anywhere else in the message is
    insufficient. Service changes always take precedence over this check.
    """
    words = re.findall(r"\w+", text.casefold())
    for i, word in enumerate(words):
        if not _ALTERNATIVE.fullmatch(word):
            continue
        if not i or i + 1 == len(words) or word not in {"or", "o", "atau", "oppure"}:
            return False
        left, right = words[i - 1], words[i + 1]
        phrase = " ".join(words[i + 1 : i + 3])
        if left in _CHOICES and (
            right in _CHOICES or right in _OTHER_CHOICES or phrase in _OTHER_CHOICES
        ):
            continue
        if left in _DOCUMENT_ITEMS and (right in _DOCUMENT_ITEMS or phrase in _DOCUMENT_ITEMS):
            continue
        return False
    return True


def _topic(user: str, assistant: str) -> str | None:
    from backend.services.rag.agentic.query_planner import QueryPlanner

    if _phrase(user) in _OTHER_CHOICES and assistant in _OTHER_PROMPT.values():
        return "KITAS"
    if _ALTERNATIVE.search(user) or _negative(user):
        return None
    entities = QueryPlanner().plan(user).entities
    if len(entities) != 1 or (topic := entities[0].name.upper()) not in _TOPICS:
        return None
    labels = [e.name.upper() for e in QueryPlanner().plan(assistant).entities]
    if not labels or labels[0] != topic or _negative(assistant):
        return None
    if topic == "KITAS":
        assistant = _PAPERWORK_CONTRAST.sub(r"\1", assistant)
    if topic == "KITAS" and (
        _OTHER.search(assistant)
        or _OTHER.search(user)
        or _SWITCH.search(assistant)
        or _COMPARE.search(assistant)
    ):
        return None
    if len(labels) == 1 and not _ALTERNATIVE.search(assistant):
        return topic
    # A KITAS answer may list sponsor documents (NIB, RPTKA, CV) or
    # alternative purposes. A comparison of products remains ambiguous.
    paperwork = _PAPERWORK.search(assistant)
    if (
        topic == "KITAS"
        and set(labels) <= {"KITAS", "NIB", "RPTKA", "CV", "IMTA", "PT PMA", "OSS", "NPWP"}
        and ("NPWP" not in labels or paperwork)
        and _menu_only(assistant)
    ):
        return topic
    return None


def retrieval_query(query: str, history: list[dict[str, str]]) -> str:
    """Use an agreed subject for retrieval while preserving the original turn."""
    intent = _INTENTS.get(_phrase(query))
    if not intent or intent[1] == 0 or has_pricing_intent(query):
        return query
    pair = _pair(history)
    topic = _topic(*pair) if pair else None
    return f"{topic} {query}" if topic else query


def _question(lang: str, kind: int, purpose: str) -> str:
    label = _PURPOSES[purpose][_LANGS.index(lang)]
    return _QUESTIONS[lang][kind].format(label)


def resolve_turn(query: str, history: list[dict[str, str]]) -> tuple[str | None, str]:
    """Return a clarification or a self-contained question for grounded generation.

    A fragment like "lavoro" can only complete a known clarification. Keep
    the raw ledger and finalization input intact. The support judge reads
    just the final question, so search alone cannot resolve these turns.
    """
    intent = _INTENTS.get(_phrase(query))
    choice = _choice(query)
    other = _phrase(query) in _OTHER_CHOICES
    if not (intent or choice or other) or has_pricing_intent(query):
        return None, query
    pair = _pair(history)
    if not pair:
        if intent and intent[1] == 0:
            return _PROMPTS[intent], query
        return None, query
    user, assistant = pair
    asked = next((key for key, value in _PROMPTS.items() if assistant == value), None)
    if _phrase(user) in _OTHER_CHOICES and assistant in _OTHER_PROMPT.values():
        previous = _pair(history[:-2])
        if previous:
            asked = next((key for key, value in _PROMPTS.items() if previous[1] == value), None)
    if other:
        return (_OTHER_PROMPT[asked[0]] if asked else None), query
    if choice:
        if asked:
            return None, _question(*asked, choice)
        prior_intent = _INTENTS.get(_phrase(user))
        if prior_intent and "?" in assistant and _topic(user, assistant) == "KITAS":
            return None, _question(*prior_intent, choice)
        return None, query
    assert intent is not None
    if asked == intent:
        # Repeating the same question is not a category selection. Try
        # grounded general guidance instead of sending the same menu again.
        return None, query if intent[1] == 0 else f"KITAS — {query}"
    if asked:
        return _PROMPTS[intent], query

    # One more exchange after the customer answered our own question.
    previous = _pair(history[:-2])
    selected = _choice(user)
    if (
        selected
        and previous
        and previous[1] in _PROMPTS.values()
        and _topic("KITAS", assistant) == "KITAS"
    ):
        return None, _question(*intent, selected)
    if _topic(user, assistant) != "KITAS":
        return (_PROMPTS[intent] if intent[1] == 0 else None), query
    purpose = _explicit_purpose(user)
    if purpose:
        return None, _question(*intent, purpose)
    return _PROMPTS[intent], query
