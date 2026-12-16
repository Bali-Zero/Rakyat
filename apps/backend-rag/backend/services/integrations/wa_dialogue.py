"""Resolve short WhatsApp turns using the current sequence of exchanges.

An assistant can list examples without changing the customer's subject.
Only fixed labels and questions may be inferred. No history text is copied
into a lookup and no factual answer is scripted here.
"""

from __future__ import annotations

import re
from typing import Any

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


def _fragment(text: str) -> str:
    if len(text) > 100:
        return ""
    phrase = " ".join(text.split()).rstrip("?! .")
    return re.sub(r"^(?:ciao|buongiorno|hi|hello|halo|hai)[,!]?\s+", "", phrase, flags=re.I)


def _phrase(text: str) -> str:
    return _fragment(text).casefold()


# An elliptical total is not authority to quote a product from history.
# Request the missing service and use only the customer's fresh selection.
_TOTALS = {
    "it": re.compile(
        r"(?:e )?(?:(?:in (?:tutto|totale)|alla fine) )?quanto (?:mi |ci )?"
        r"(?:verrebbe a costare|viene a costare|verrebbe|viene|costerebbe)"
        r"(?: in (?:tutto|totale))?"
    ),
    "en": re.compile(
        r"(?:and )?(?:how much (?:would|will|does) (?:that|it|this) cost"
        r"(?: in total| altogether)?|what(?:'s| is) the total(?: cost)?)"
    ),
    "id": re.compile(r"(?:jadi )?(?:total(?:nya)? berapa|berapa total(?:nya| biayanya)?)"),
}
_QUOTE_PROMPTS = {
    "it": "Per controllare il totale sul listino, quale servizio vuoi quotare e per quale durata, se prevista?",
    "en": "Which service and duration, if applicable, should I check in the official price list?",
    "id": "Untuk cek total di daftar harga resmi, layanan apa dan berapa lama jika ada pilihan durasi?",
}
_QUOTE_START = {"it": "Quanto costa", "en": "How much is", "id": "Berapa biaya"}
_QUOTE_PURPOSE = "(?:" + "|".join(map(re.escape, (*_CHOICES, "working"))) + ")"
_PRODUCT_REPLY = re.compile(
    rf"(?:pt pma|npwp|{_QUOTE_PURPOSE} kit(?:as|ap)|kit(?:as|ap)(?: (?:di |per )?{_QUOTE_PURPOSE})?)"
    r"(?: (?:per |for |selama )?(?:un|due|one|two|satu|dua|[1-9]|1[0-2]) "
    r"(?:ann[oi]|mes[ei]|years?|months?|tahun|bulan))?"
)


def _total_language(text: str) -> str | None:
    phrase = _phrase(text)
    return next((lang for lang, pattern in _TOTALS.items() if pattern.fullmatch(phrase)), None)


def is_short_intake(text: str) -> bool:
    return _phrase(text) in _INTENTS or _total_language(text) is not None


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


# Search the Indonesian terminology used by the tax index, keeping the
# customer's wording and language for generation and verification. This
# lookup covers a new individual registration only, never an account action.
_PERSONAL_REGISTRATION_SEARCH = (
    "Pendaftaran Wajib Pajak orang pribadi melalui Coretax DJP apakah bisa secara online?"
)
_PERSONAL_APPLICATION = re.compile(
    r"(?:"
    r"(?:come (?:ottengo|(?:posso )?(?:richiedere|ottenere|registrare))|posso (?:richiedere|ottenere|registrare)) "
    r"(?:il mio |un |il |l['’])?npwp personale"
    r"|(?:how (?:do|can) i|can i) (?:register for|apply for|get) (?:an? |my )?(?:individual|personal) npwp"
    r"|(?:bagaimana (?:cara )?|(?:apakah )?bisa )(?:saya )?(?:daftar|mendaftar|buat) npwp (?:orang )?pribadi"
    r")"
)
_ONLINE_ONLY = re.compile(
    r"(?:(?:e )?(?:posso farlo|si può fare)|(?:and )?can i (?:do (?:it|that)|apply|register)|"
    r"(?:apakah )?bisa (?:saya )?(?:daftar |mendaftar )?(?:secara )?) ?online"
)
_PERSONAL_TOPIC = re.compile(
    r"\b(?:npwp (?:personale|(?:orang )?pribadi)|(?:individual|personal) npwp)\b", re.I
)
# An explicit change of task in the whole preceding answer supersedes
# earlier evidence of a match, including a switch beyond a long checklist.
_TASK_CHANGE = re.compile(
    r"\b(?:passiamo|(?:ora|adesso)\s+parliamo|cambio\s+argomento|switch|move\s+on|"
    r"beralih|ganti\s+topik)\b",
    re.I,
)
_NO_IDENTIFIER = re.compile(
    r"\b(?:non\s+(?:hai|ha)(?:\s+ancora)?(?:\s+(?:il|un))?|"
    r"(?:do not|don['’]t|does not|doesn['’]t)\s+have(?:\s+a)?|"
    r"tidak\s+(?:punya|memiliki))\s+NIK\b",
    re.I,
)
_ACCOUNT_OR_SWITCH = re.compile(
    r"\b(?:oss|kbli|pma|pt|cv|company|corporate|business|societ\w*|aziend\w*|impresa|"
    r"perusahaan|badan|yayasan|usaha|firma|fondazione|foundation|kitas|kitap|spt|"
    r"password|(?:log|sign)[\s-]*in|acced\w*|masuk|reset|activat\w*|attiva\w*|aktivasi|access\w*|akses|account|akun|"
    r"aggiorna\w*|update\w*|modific\w*|variazion\w*|hapus\w*|perubahan|recuper\w*|"
    r"deactivat\w*|disattiv\w*|cancell\w*|chiusura|chiud\w*|cancel\w*|close|closure|"
    r"renew\w*|rinnov\w*|berubah|"
    r"filing|declar\w*|dichiar\w*|pagament\w*|payment\w*|bayar\w*|"
    r"già|already|existing|sudah|invece|instead)\b",
    re.I,
)


def individual_registration_online(query: str, history: list[dict[str, str]]) -> bool:
    """An explicit individual application and online channel must both be user supplied."""
    phrase = _phrase(query)
    if not phrase.endswith(" online"):
        return False
    before_channel = phrase.removesuffix(" online").removesuffix(" secara")
    if _PERSONAL_APPLICATION.fullmatch(before_channel):
        return True
    if not _ONLINE_ONLY.fullmatch(phrase):
        return False
    pair = _pair(history)
    if not pair or not _PERSONAL_APPLICATION.fullmatch(_phrase(pair[0])):
        return False
    reply = pair[1]
    return bool(
        _PERSONAL_TOPIC.search(reply)
        and not _ACCOUNT_OR_SWITCH.search(reply)
        and not _TASK_CHANGE.search(reply)
        # Lack of an identifier is compatible with a registration request.
        # Only remove that condition, preserving every other negation.
        and not _negative(_NO_IDENTIFIER.sub(" ", reply))
    )


def retrieval_query(query: str, history: list[dict[str, str]]) -> str:
    """Use an agreed subject for retrieval while preserving the original turn."""
    if individual_registration_online(query, history):
        return _PERSONAL_REGISTRATION_SEARCH
    intent = _INTENTS.get(_phrase(query))
    if not intent or intent[1] == 0 or has_pricing_intent(query):
        return query
    pair = _pair(history)
    topic = _topic(*pair) if pair else None
    return f"{topic} {query}" if topic else query


_EMPLOYERS = {
    "it": {
        "local": (
            "azienda indonesiana",
            "un'azienda indonesiana",
            "l'azienda indonesiana",
            "datore di lavoro indonesiano",
        ),
        "remote": ("da remoto", "lavoro da remoto", "da remoto per un'azienda estera"),
    },
    "en": {
        "local": ("indonesian employer", "indonesian company", "an indonesian company"),
        "remote": ("remotely", "remote work", "remotely for a company abroad"),
    },
    "id": {
        "local": ("perusahaan indonesia", "perusahaan di indonesia"),
        "remote": ("jarak jauh", "kerja jarak jauh", "jarak jauh untuk perusahaan asing"),
    },
}
_EMPLOYER_CUES = {
    word: (lang, role)
    for lang, roles in _EMPLOYERS.items()
    for role, words in roles.items()
    for word in words
}
_WORK_DETAILS = {
    "local": (
        "con un’azienda indonesiana",
        "with an Indonesian employer",
        "untuk perusahaan Indonesia",
    ),
    "remote": (
        "da remoto per un’azienda estera",
        "if I work remotely for a company abroad",
        "jarak jauh untuk perusahaan asing",
    ),
}


def _employer(text: str, previous: tuple[str, str] | None) -> tuple[str, str] | None:
    # These fragments are meaningful only as answers to our own question.
    cue = _EMPLOYER_CUES.get(_phrase(text).replace("’", "'"))
    if previous and cue and previous[1] == _UNCERTAIN[cue[0]]["work"]:
        return cue
    return None


def _question(lang: str, kind: int, purpose: str) -> str:
    if purpose in _WORK_DETAILS:
        detail = _WORK_DETAILS[purpose][_LANGS.index(lang)]
        if lang == "it" and purpose == "local" and kind == 0:
            return "Come si avvia la domanda di KITAS di lavoro con un’azienda indonesiana e quali documenti servono?"
        return _question(lang, kind, "work").removesuffix("?") + f" {detail}?"
    label = _PURPOSES[purpose][_LANGS.index(lang)]
    template = _QUESTIONS[lang][kind]
    if lang == "en" and purpose == "investment":
        template = template.replace(" a {}", " an {}")
    return template.format(label)


_ASKED = {text: key for key, text in _PROMPTS.items()}
_REQUESTS = {
    _question(lang, kind, purpose): (lang, kind, purpose)
    for lang in _LANGS
    for kind in range(3)
    for purpose in (*_PURPOSES, *_WORK_DETAILS)
}
_MORE = {
    "documenti": ("it", 1),
    "tempi": ("it", 2),
    "documents": ("en", 1),
    "timeline": ("en", 2),
    "dokumen": ("id", 1),
    "waktu": ("id", 2),
}
_PIVOTS = {
    "it": ("e per ", "mentre per ", "invece per ", "e invece per ", "per ", "e quello per "),
    "en": ("what about ", "how about ", "and for ", "and ", "for "),
    "id": ("kalau untuk ", "kalau ", "bagaimana dengan ", "untuk "),
}


def _pivot(text: str) -> tuple[str, str] | None:
    """Require a whole choice. Never drop a qualifier or second question."""
    phrase = _phrase(text)
    for lang, prefixes in _PIVOTS.items():
        for prefix in prefixes:
            if phrase.startswith(prefix):
                rest = phrase[len(prefix) :]
                if lang == "it":
                    rest = re.sub(
                        r"^(?:(?:il |la |l['’])?kitas (?:per |di )?|il |la |l['’])", "", rest
                    )
                elif lang == "en":
                    rest = rest.removeprefix("a ").removesuffix(" kitas")
                else:
                    rest = rest.removeprefix("kitas ")
                if rest in _CHOICES:
                    return lang, _CHOICES[rest]
    return None


_OWN_INDEX = {
    "local": re.compile(r"\bE23[A-Z]?\b", re.I),
    "remote": re.compile(r"\bE33G\b", re.I),
    "investment": re.compile(r"\bE28A\b", re.I),
    "work": re.compile(r"\bE23[A-Z]?\b", re.I),
    "family": re.compile(r"\bE31[A-HJ]?\b", re.I),
    "retirement": re.compile(r"\bE33[EF]\b", re.I),
}
# A caution about paperwork or confidence does not cancel a confirmed
# request. Only treat a negative about the permit itself as a rejection.
_NO_PERMIT = re.compile(
    r"\b(?:non (?:hai bisogno|(?:ti )?serve|occorre|è necessario)|niente|senza|"
    r"no|not|without|do(?:es)?(?:n['’]t| not) need|bukan|tanpa|tidak (?:perlu|membutuhkan|memerlukan))"
    r"\s+(?:(?:del|di|il|un|a|the)\s+){0,2}(?:l['’])?K?ITAS\b"
    r"|\bK?ITAS[\s,.:?!*]+(?:non (?:è |ti |mi )?(?:necessario|richiesto|"
    r"(?:serve|occorre)(?=\s*(?:$|[,.!?;:]|per\b)))|"
    r"is(?:n['’]t| not) (?:required|needed|necessary)|tidak (?:diperlukan|perlu))\b",
    re.I,
)
# The contrast can be between the applicant and sponsor inside the same
# checklist. Remove only that connective, never a subsequent transition.
_SPONSOR_CONTRAST = re.compile(
    r"\b((?:sponsor|azienda|società|datore di lavoro)\s+(?:servono|occorrono|sono richiesti))"
    r"\s+invece(?=\s+(?:(?:il|lo|i|gli|dei|degli)\s+)?(?:documenti|allegati|RPTKA|NIB|OSS)\b)",
    re.I,
)
_SPONSOR_FILES = re.compile(
    r"\b(?:sponsor|datore di lavoro|employer|penjamin)\b[^.!?;\n]{0,100}\b(?:NIB|RPTKA)\b",
    re.I,
)


def is_followup_cue(text: str) -> bool:
    """Cheap precheck for short answers that can require a full lookup."""
    return bool(
        _choice(text)
        or _pivot(text)
        or _phrase(text) in _MORE
        or _phrase(text).replace("’", "'") in _EMPLOYER_CUES
    )


def lookup_progress(query: str, history: list[dict[str, str]]) -> tuple[str, str] | None:
    """Return a resolved question and a receipt only for confirmed lookups.

    Use fixed labels only. An unavailable provider can take several
    attempts, so the receipt must not promise a completion time.
    """
    if not is_followup_cue(query):
        return None
    clarification, question = resolve_turn(query, history)
    request = _REQUESTS.get(question)
    if clarification or not request:
        return None
    lang, kind, purpose = request
    if purpose == "local":
        purpose = "work"
    labels = (
        ("lavoro da remoto", "remote work", "kerja jarak jauh")
        if purpose == "remote"
        else _PURPOSES[purpose]
    )
    label = labels[_LANGS.index(lang)]
    if lang == "it":
        subject = ("i requisiti", "i documenti", "i tempi")[kind]
        category = {
            "work": "di lavoro",
            "remote": "per lavoro da remoto",
            "investment": "per investitori",
            "family": "familiare",
            "retirement": "per pensionati",
        }[purpose]
        text = f"Verifico {subject} del KITAS {category}."
    elif lang == "id":
        subject = ("persyaratan", "dokumen", "waktu proses")[kind]
        text = f"Saya cek {subject} untuk KITAS {label}."
    else:
        subject = ("requirements", "documents", "timeline")[kind]
        text = f"I’m checking the {subject} for the {label} KITAS."
    return question, text


def _changes_service(reply: str, purpose: str) -> bool:
    # Ignore the index belonging to an already selected category. An
    # unrelated code or a switch to a different service still ends it.
    checked = _OWN_INDEX[purpose].sub("", reply)
    return bool(
        _NO_PERMIT.search(reply)
        or _SWITCH.search(_SPONSOR_CONTRAST.sub(r"\1", reply))
        or _COMPARE.search(reply)
        or _OTHER.search(checked)
        or re.search(r"\b(?:oppure|o|atau|or)\b[^.!?;\n]{0,45}\b(?:PT\s+PMA|NPWP)\b", reply, re.I)
    )


def _active_request(history: list[dict[str, str]]) -> tuple[int, str] | None:
    """Reconstruct a confirmed choice, stopping at any unrelated exchange.

    The customer owns the choice. A reply can mention a visa code, company
    and other roles without replacing it. Never infer a choice from them.
    """
    from backend.services.rag.agentic._reasoning_stubs import STUB_MESSAGES

    active = None
    # Align to the newest complete pair even if the bounded history
    # starts midway through an exchange. Never skip an intervening turn.
    for end in reversed(range(len(history), max(1, len(history) - 12), -2)):
        pair = _pair(history[:end])
        previous = _pair(history[: end - 2])
        if not pair:
            active = None
            continue
        user, reply = pair
        asked = _ASKED.get(previous[1]) if previous else None
        choice = _choice(user)
        pivot = _pivot(user)
        intent = _MORE.get(_phrase(user)) or _INTENTS.get(_phrase(user))
        selected = _explicit_purpose(user)
        if asked and pivot:
            active = (asked[1], pivot[1])
        elif asked and choice:
            active = (asked[1], choice)
        elif user in _REQUESTS:
            active = _REQUESTS[user][1:]
        elif selected:
            active = (0, selected)
        elif active and active[1] == "work" and (employer := _employer(user, previous)):
            active = (active[0], employer[1])
        elif active and pivot:
            active = (active[0], pivot[1])
        elif active and intent and intent[1] != 0:
            active = (intent[1], active[1])
        else:
            active = None
        if not active:
            continue
        if reply in STUB_MESSAGES["abstain"].values() or any(
            reply == replies.get(active[1]) for replies in _UNCERTAIN.values()
        ):
            # A failed lookup alone must not erase a confirmed purpose.
            continue
        # A localized continuation emitted by the finalizer is a signal
        # even when an answer uses ITAS or describes the permit in prose.
        content = reply.partition("📜")[0].rstrip()
        offered = any(content.endswith(options[active[0]]) for options in _SUGGEST.values())
        # A sponsor checklist may have been sent without an offer, for
        # example when it already asks a question. It can confirm an
        # existing paperwork turn but cannot establish a purpose alone.
        checklist = active[0] == 1 and _SPONSOR_FILES.search(content)
        if _changes_service(reply, active[1]) or (
            not offered and not checklist and not re.search(r"\bK?ITAS\b", reply, re.I)
        ):
            active = None
    return active


def next_step(question: str, *, uncertain: bool, answer: str = "") -> str | None:
    """An actionable follow-up, only for a known, single-purpose request."""
    request = _REQUESTS.get(question)
    if not request:
        return None
    lang, kind, purpose = request
    if uncertain:
        # Once the customer answered the employer question, use the
        # localized handoff if evidence is still insufficient. Never loop.
        return _UNCERTAIN[lang].get(purpose)
    if (
        _changes_service(answer, purpose)
        or len(answer) > 3500
        or any(suggestion in answer for suggestion in _SUGGEST[lang])
    ):
        return None
    return _SUGGEST[lang][kind]


_SUGGEST = {
    "it": (
        "Vuoi approfondire? Scrivi «documenti» o «tempi».",
        "Per i tempi della pratica, scrivi «tempi».",
        "Per la lista dei documenti, scrivi «documenti».",
    ),
    "en": (
        "What would help next? Reply “documents” or “timeline”.",
        "Reply “timeline” for the next steps and timing.",
        "Reply “documents” for the checklist.",
    ),
    "id": (
        "Mau lanjut? Balas “dokumen” atau “waktu”.",
        "Balas “waktu” untuk membahas lama prosesnya.",
        "Balas “dokumen” untuk melihat daftar persyaratan.",
    ),
}
_UNCERTAIN = {
    "it": {
        "work": "Non ho abbastanza riscontri per confermare la procedura del KITAS di lavoro. Ti assumerebbe un’azienda indonesiana o lavoreresti da remoto per un’azienda estera?",
        "investment": "Non ho abbastanza riscontri per confermare il percorso del KITAS per investimento. Hai già una quota nella società indonesiana o devi ancora costituirla?",
        "family": "Per verificare il KITAS familiare mi manca un dettaglio. Chi sarebbe il familiare di riferimento e quale permesso o cittadinanza ha?",
        "retirement": "Non ho dati sufficienti per confermare il percorso del KITAS per pensione. Stai valutando una prima domanda o un rinnovo?",
    },
    "en": {
        "work": "I can't confirm the work KITAS route yet. Would your employer be in Indonesia or would you work remotely for a company abroad?",
        "investment": "I can't confirm the investor KITAS route yet. Do you already hold shares in the Indonesian company or are you setting it up?",
        "family": "I need more context for the family KITAS. Which family member would sponsor you and what is their status in Indonesia?",
        "retirement": "I can't confirm the retirement KITAS route yet. Is this your first application or a renewal?",
    },
    "id": {
        "work": "Saya belum bisa memastikan jalur KITAS kerja. Apakah Anda akan bekerja untuk perusahaan Indonesia atau bekerja jarak jauh untuk perusahaan asing?",
        "investment": "Saya belum bisa memastikan jalur KITAS investor. Apakah Anda sudah memiliki saham di perusahaan Indonesia atau baru akan mendirikannya?",
        "family": "Saya perlu informasi untuk KITAS keluarga. Siapa anggota keluarga yang akan menjadi penjamin dan apa statusnya di Indonesia?",
        "retirement": "Saya belum bisa memastikan jalur KITAS pensiun. Apakah ini permohonan pertama atau perpanjangan?",
    },
}


# A role-only fragment cannot stand on its own for retrieval or for the
# evidence judge. Bind it only to a complete, single-purpose customer
# question. Every match consumes the entire turn, including any qualifier.
_WORK_CHECKLIST = re.compile(
    r"(?:"
    r"documenti kitas (?:di |per )?lavoro|work kitas documents|documents for (?:a )?work kitas"
    r"|dokumen (?:untuk )?kitas kerja"
    r"|"
    r"(?:(?:quali|che) documenti (?:servono|occorrono|sono necessari)|documenti)"
    r" per (?:il |un )?kitas (?:di |per )?lavoro"
    r"|(?:what|which) documents (?:do i need|are (?:needed|required)) for (?:a |my )?work kitas"
    r"|(?:apa saja (?:syarat )?dokumen|dokumen apa saja) (?:untuk )?kitas kerja"
    r")"
)
# The generated strings are search questions, never answers. In particular
# 'from my employer' and 'for my employer' do not establish the same role.
_ROLE_QUESTIONS = (
    (
        re.compile(
            r"(?:e )?(?:quell[ie]|(?:i )?documenti|le carte) "
            r"(?:(?:del datore di lavoro|dell'azienda)|"
            r"che deve (?:procurarsi|preparare|fornire|presentare|raccogliere) "
            r"(?:chi mi assume|il datore di lavoro|l'azienda))"
        ),
        "Quali documenti deve predisporre il datore di lavoro per il KITAS di lavoro?",
    ),
    (
        re.compile(
            r"(?:e )?(?:quell[ie]|(?:i )?documenti|le carte) "
            r"(?:del lavoratore|del dipendente|che deve (?:preparare|fornire|presentare) il lavoratore)"
        ),
        "Quali documenti personali deve preparare il lavoratore per il KITAS di lavoro?",
    ),
    (
        re.compile(
            r"(?:and )?(?:those|the ones|(?:the )?documents) from "
            r"(?:(?:my|the) employer|the company sponsoring me)"
        ),
        "Which documents must the employer provide for a work KITAS?",
    ),
    (
        re.compile(
            r"(?:and )?(?:those|the ones|(?:the )?documents) "
            r"from the (?:employee|worker)"
        ),
        "Which personal documents must the employee provide for a work KITAS?",
    ),
    (
        re.compile(
            r"(?:dan )?(?:(?:dokumen|yang) dari|(?:dokumen )?yang harus disiapkan oleh) perusahaan(?: apa saja)?"
        ),
        "Dokumen apa saja yang harus disiapkan oleh perusahaan untuk KITAS kerja?",
    ),
    (
        re.compile(r"(?:dan )?(?:dokumen |yang )dari (?:pekerja|karyawan)(?: apa saja)?"),
        "Dokumen pribadi apa saja yang harus disiapkan oleh pekerja untuk KITAS kerja?",
    ),
)
_DIFFERENT_SCOPE = re.compile(
    r"\b(?:pt\s+pma|kbli|npwp|invest\w*|famil\w*|famigli\w*|keluarga|pasangan|"
    r"suami|istri|spouse|moglie|marito|pension\w*|pensiun|retire\w*|remote\w*|remoto|"
    r"jarak jauh|lavoro a distanza|smart working|student|pelajar|studi|study|b211a|c317)\b",
    re.I,
)


def _work_checklist(prior: tuple[str, str]) -> bool:
    if not _WORK_CHECKLIST.fullmatch(_phrase(prior[0])):
        return False
    # The employer paperwork in the answer can confirm the scope. It can
    # never contribute words, facts or service codes to the new question.
    reply = prior[1].partition("📜")[0]
    if (
        not re.search(r"\bKITAS\b", reply, re.I)
        or not re.search(r"\bRPTKA\b", reply, re.I)
        or not re.search(
            r"\b(?:azienda|società|sponsor|datore|employer|company|perusahaan|penjamin)\b",
            reply,
            re.I,
        )
        or _negative(reply)
        or _changes_service(reply, "work")
        or _DIFFERENT_SCOPE.search(reply)
        or _TASK_CHANGE.search(reply)
    ):
        return False
    return True


def _role_question(query: str, history: list[dict[str, str]]) -> str | None:
    fragment = _phrase(query).replace("’", "'")
    question = next((q for pattern, q in _ROLE_QUESTIONS if pattern.fullmatch(fragment)), None)
    prior = _pair(history) if question else None
    return question if prior and _work_checklist(prior) else None


_SCENARIOS = {
    "it": re.compile(
        r"(?:e )?se (?:invece )?(?:io )?(?:fossi|sono|diventassi) "
        r"(?:invece )?(?:un |una |un['’])?(\w+)"
    ),
    "en": re.compile(r"(?:and )?(?:what )?if i (?:were|was|am|became) (?:an? )?(\w+)(?: instead)?"),
    "id": re.compile(r"(?:bagaimana )?(?:kalau|jika) saya (?:seorang |menjadi )?(\w+)"),
}


def _scenario(text: str) -> tuple[str, str] | None:
    phrase = _phrase(text)
    for lang, pattern in _SCENARIOS.items():
        if (match := pattern.fullmatch(phrase)) and (purpose := _CHOICES.get(match[1])):
            return lang, purpose
    return None


def followup_language(text: str) -> str | None:
    """A closed conditional still identifies a language when its subject expired."""
    known = _REQUESTS.get(text) or _scenario(text)
    return {"it": "ITALIAN", "en": "ENGLISH", "id": "INDONESIAN"}[known[0]] if known else None


def _work_continues(reply: str, *, timing: bool) -> bool:
    from backend.services.rag.agentic._reasoning_stubs import STUB_MESSAGES

    if reply in STUB_MESSAGES["abstain"].values():
        return True
    text = reply.partition("📜")[0]
    if _changes_service(text, "work") or _TASK_CHANGE.search(text) or _DIFFERENT_SCOPE.search(text):
        return False
    # An unqualified or differently qualified permit cannot stand in for
    # the work permit, even when the answer also discusses a location.
    if re.search(r"\bK?ITAS\b", text, re.I):
        return bool(
            re.search(
                r"\b(?:(?:work|working) K?ITAS|K?ITAS (?:(?:di |per )?lavoro|kerja))\b", text, re.I
            )
        )
    if re.search(r"\bRPTKA\b", text, re.I):
        return True
    return bool(
        timing
        and "?" in text
        and re.search(
            r"\b(?:temp[oi]|processing time|timeline|waktu proses|berapa lama)\b", text, re.I
        )
        and re.search(r"\b(?:Indonesia|onshore)\b", text, re.I)
        and re.search(
            r"\b(?:estero|offshore|abroad|overseas|luar negeri|luar Indonesia)\b", text, re.I
        )
        and not re.search(
            r"\b(?:visas?|vist[oi]|permits?|izin|lease|affitto|sewa|tax|pajak|NIB|OSS)\b",
            text,
            re.I,
        )
    )


def _after_documents(query: str, history: list[dict[str, str]]) -> str | None:
    """Replay only an uninterrupted checklist, optional actor and optional timeline."""
    intent = _INTENTS.get(_phrase(query)) or _MORE.get(_phrase(query))
    change = _scenario(query)
    if not change and not (intent and intent[1] == 2):
        return None
    prior = _pair(history)
    kind = 1
    if prior and change:
        task = _INTENTS.get(_phrase(prior[0])) or _MORE.get(_phrase(prior[0]))
        if task and task[1] == 2:
            if not _work_continues(prior[1], timing=True):
                return None
            kind = 2
            history = history[:-2]
            prior = _pair(history)
    if not prior or not (
        _work_checklist(prior)
        or (_role_question(prior[0], history[:-2]) and _work_continues(prior[1], timing=False))
    ):
        return None
    if change:
        return _question(change[0], kind, change[1])
    assert intent is not None
    return _question(intent[0], 2, "work")


# One closed continuation of a scripted abstention. A generated answer
# mentioning a product or index is never authority for this transition.
_STAGE_PROMPTS = {
    "it": "Per il totale del KITAS da investitore, quale pratica vuoi verificare? Rispondi «dall’Indonesia», «dall’estero» o «rinnovo». Per cambiare servizio scrivi il nome completo.",
    "en": "Which investor KITAS total should I check? Reply “from Indonesia”, “from abroad” or “renewal”. To switch services, name the other service.",
    "id": "Total KITAS investor yang mana? Balas “dari Indonesia”, “dari luar Indonesia” atau “perpanjangan”. Untuk layanan lain, sebutkan nama layanannya.",
}
_FOCUS_PROMPTS = {
    "it": "Quale totale vuoi verificare? Per il KITAS da investitore scrivi «dall’Indonesia», «dall’estero» o «rinnovo». Per quello di lavoro scrivi «KITAS lavoro».",
    "en": "Which total should I check? For an investor KITAS, reply “from Indonesia”, “from abroad” or “renewal”. For a work permit, reply “work KITAS”.",
    "id": "Mau cek total yang mana? Untuk KITAS investor, balas “dari Indonesia”, “dari luar Indonesia” atau “perpanjangan”. Untuk izin kerja, balas “KITAS kerja”.",
}
# Reply labels are not free-text classifiers. Only the advertised choices
# and complete product names can generate these standalone questions.
_STAGES = {
    "it": {
        "dall'indonesia": (
            "onshore",
            "il KITAS da investitore per una prima domanda dall’Indonesia",
        ),
        "dall'estero": ("offshore", "il KITAS da investitore per una prima domanda dall’estero"),
        "rinnovo": ("renewal", "il KITAS da investitore per un rinnovo"),
        "kitas di lavoro": ("work", "il KITAS di lavoro"),
        "kitas da investitore": ("investor", "il KITAS da investitore"),
    },
    "en": {
        "from indonesia": ("onshore", "the investor KITAS for a first application from Indonesia"),
        "from abroad": ("offshore", "the investor KITAS for a first application from abroad"),
        "renewal": ("renewal", "the investor KITAS for a renewal"),
        "work kitas": ("work", "the work KITAS"),
        "investor kitas": ("investor", "the investor KITAS"),
    },
    "id": {
        "dari indonesia": ("onshore", "KITAS investor untuk pengajuan baru dari Indonesia"),
        "dari luar indonesia": (
            "offshore",
            "KITAS investor untuk pengajuan baru dari luar Indonesia",
        ),
        "perpanjangan": ("renewal", "KITAS investor untuk perpanjangan"),
        "kitas kerja": ("work", "KITAS kerja"),
        "kitas investor": ("investor", "KITAS investor"),
    },
}
_STAGE_QUESTIONS = {
    (lang, selection): f"{_QUOTE_START[lang]} {product}?"
    for lang, choices in _STAGES.items()
    for selection, product in choices.values()
}
# A full product name can be written in another supported language.
# Only the exact names below and the menu labels select catalogue rows.
_PRODUCT_NAMES = {
    key: selection
    for choices in _STAGES.values()
    for key, (selection, _) in choices.items()
    if selection in {"work", "investor"}
} | {
    "working kitas": "work",
    "kitas lavoro": "work",
    "kitas per lavoro": "work",
    "kitas investitore": "investor",
    "investment kitas": "investor",
    "kitas investimento": "investor",
    "kitas per investimento": "investor",
    "kitas investasi": "investor",
}


def investor_request(query: str, question: str, history: list[dict[str, str]]) -> str | None:
    """Record a resolved customer scenario before the model sees the question."""
    scenario = _scenario(query)
    if scenario and scenario[1] == "investment" and _after_documents(query, history) == question:
        return {1: "investor_documents", 2: "investor_timing"}.get(_REQUESTS[question][1])
    return None


def focus_menu(history: list[dict[str, str]]) -> str | None:
    pair = _pair(history)
    if pair and (lang := _total_language(pair[0])) and pair[1] == _FOCUS_PROMPTS[lang]:
        return lang
    return None


def stage_selection(query: str, lang: str) -> str | None:
    key = _phrase(query).replace("’", "'")
    return _STAGES[lang][key][0] if key in _STAGES[lang] else _PRODUCT_NAMES.get(key)


def named_product_quote(query: str, lang: str) -> str | None:
    """A different product or qualified duration keeps the regular catalogue lookup."""
    key = _phrase(query).replace("’", "'")
    if _PRODUCT_REPLY.fullmatch(key) and (
        key.startswith(("pt pma", "npwp")) or re.search(rf"\b{_QUOTE_PURPOSE}\b", key)
    ):
        return f"{_QUOTE_START[lang]} {_fragment(query)}?"
    return None


def stage_label(history: list[dict[str, str]], selection: str) -> str:
    """Display the matched catalogue product in the menu's language."""
    lang = focus_menu(history)
    if lang:
        for choice, label in _STAGES[lang].values():
            if selection == choice:
                return label
    return ""


def _scripted_investor_turn(history: list[dict[str, str]]) -> bool:
    from backend.services.rag.agentic._reasoning_stubs import STUB_MESSAGES

    last = _pair(history)
    if not last or not (scenario := _scenario(last[0])) or scenario[1] != "investment":
        return False
    if (
        last[1] != _UNCERTAIN[scenario[0]]["investment"]
        and last[1] not in STUB_MESSAGES["abstain"].values()
    ):
        return False
    # The customer must independently have changed the verified checklist.
    return _after_documents(last[0], history[:-2]) is not None


def _stage_offer(history: list[dict[str, str]]) -> str | None:
    pair = _pair(history)
    if pair and (lang := _total_language(pair[0])) and pair[1] == _STAGE_PROMPTS[lang]:
        if _scripted_investor_turn(history[:-2]):
            return lang
    return None


_STAGE_SUFFIX = {"onshore": "Altus/Onshore", "offshore": "Offshore", "renewal": "Extend"}
_PRICE_ROWS = re.compile(
    r"(Working|Investor) KITAS(?: [0-9]+ Years?)? \((Altus/Onshore|Offshore|Extend)\)"
)


def prices_for_stage(
    query: str,
    history: list[dict[str, str]],
    block: dict[str, Any],
    *,
    confirmed_choice: str | None = None,
) -> dict[str, Any] | None:
    """Independently recheck the exact prompt and lookup, never classify free text."""
    lang = focus_menu(history) if confirmed_choice else _stage_offer(history)
    if not lang:
        return None if confirmed_choice else block
    selection = next(
        (
            choice
            for (locale, choice), question in _STAGE_QUESTIONS.items()
            if locale == lang and query == question
        ),
        None,
    )
    if confirmed_choice and confirmed_choice != selection:
        return None
    if not selection:
        return block
    groups = block.get("results")
    rows = groups.get("kitas_permits") if isinstance(groups, dict) else None
    if not isinstance(rows, dict):
        return None
    product = "Working" if selection == "work" else "Investor"
    stage = _STAGE_SUFFIX.get(selection)
    selected = {}
    for name, entry in rows.items():
        match = _PRICE_ROWS.fullmatch(name) if isinstance(name, str) else None
        if not match or match[1] != product or (stage and match[2] != stage):
            continue
        if (
            isinstance(entry, dict)
            and entry.get("name", name) == name
            and (entry.get("price") or entry.get("tier_range"))
        ):
            selected[name] = entry
    return {**block, "results": {"kitas_permits": selected}} if selected else None


def resolve_turn(query: str, history: list[dict[str, str]]) -> tuple[str | None, str]:
    """Return a clarification or a self-contained question for grounded generation.

    A fragment like "lavoro" can only complete a known clarification. Keep
    the raw ledger intact. The support judge reads
    just the final question, so search alone cannot resolve these turns.
    """
    if question := _role_question(query, history) or _after_documents(query, history):
        return None, question
    if lang := _total_language(query):
        if _scripted_investor_turn(history):
            return _STAGE_PROMPTS[lang], query
        return _QUOTE_PROMPTS[lang], query
    if lang := _stage_offer(history):
        selection = stage_selection(query, lang)
        if selection:
            return None, _STAGE_QUESTIONS[lang, selection]
        if named := named_product_quote(query, lang):
            return None, named
    if _PRODUCT_REPLY.fullmatch(_phrase(query)):
        previous = _pair(history)
        if (
            previous
            and (lang := _total_language(previous[0]))
            and previous[1] == _QUOTE_PROMPTS[lang]
        ):
            return None, f"{_QUOTE_START[lang]} {_fragment(query)}?"

    intent = _INTENTS.get(_phrase(query))
    followup = _MORE.get(_phrase(query)) or intent
    pivot = _pivot(query)
    choice = _choice(query)
    other = _phrase(query) in _OTHER_CHOICES
    if employer := _employer(query, _pair(history)):
        active = _active_request(history)
        if active and active[1] == "work":
            return None, _question(employer[0], active[0], employer[1])
    if not (followup or choice or other or pivot) or has_pricing_intent(query):
        return None, query
    if pivot or (followup and followup[1] != 0):
        active = _active_request(history)
        if active and pivot:
            return None, _question(pivot[0], active[0], pivot[1])
        if active and followup:
            return None, _question(*followup, active[1])
        if pivot and not choice:
            previous = _pair(history)
            if previous and previous[1] in _ASKED:
                return None, _question(pivot[0], _ASKED[previous[1]][1], pivot[1])
            return None, query
        if not intent and not choice:
            intent = followup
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
    subject = _topic(user, assistant)
    if subject and subject != "KITAS" and intent[1] in (1, 2):
        # Use fixed subjects for short requests across services. Never
        # forward a previous answer as a fact to the support checker.
        templates = {
            "it": ("Quali documenti servono per {}?", "Quali sono i tempi per {}?"),
            "en": ("What documents do I need for {}?", "How long does {} take?"),
            "id": ("Apa saja syarat dokumen untuk {}?", "Berapa lama proses {}?"),
        }
        return None, templates[intent[0]][intent[1] - 1].format(subject)
    if subject != "KITAS":
        return (_PROMPTS[intent] if intent[1] == 0 else None), query
    purpose = _explicit_purpose(user)
    if purpose:
        return None, _question(*intent, purpose)
    return _PROMPTS[intent], query
