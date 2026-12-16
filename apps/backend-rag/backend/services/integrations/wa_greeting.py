"""Deterministic scripted greetings and courtesy turns for WhatsApp.

WHY THIS EXISTS (measured, cycle 359, 2026-09-01, WhatsApp thread 30)
---------------------------------------------------------------------
A bare ``halo`` — the single most likely first message a real client ever
sends — took **7m45s** and answered an English technical-error stub to an
Indonesian greeting. The chain, all of it working as written:

``QueryPlanner`` classifies the message correctly as ``QueryDomain.GREETING``;
``_DOMAIN_COLLECTIONS[GREETING]`` is ``[]`` by design (there is nothing to
retrieve for "hello"); ``wa_package_builder.build_context_package`` therefore
raises ``PackageUnbuildable("greeting_domain")``; the codex leg falls off; and
since the Gemini leg was cut for WhatsApp on 2026-08-27 there is no second
generator to hand it to, so the row takes the full retry ladder — five
attempts, ~7 minutes of backoff — and terminalizes as ``failed`` with the
localized apology (English whenever ``detect_language`` returns ``'auto'``,
which it does for most ordinary phrasings).

Nothing in that chain is a bug. The missing piece is that a greeting has an
answer and it is not a retrieval answer. Published practice says the same:
Google Dialogflow CX and Rasa both reach a scripted greeting/capability turn
BEFORE any retrieval or generation, never a generation attempt with no topic.

CONTRACT
--------
- **No LLM, no retrieval, no I/O.** Pure function over the message text.
- **Whole-message only.** ``halo`` is a greeting; ``halo, berapa harga PT
  PMA?`` is a pricing question that happens to open politely, and it MUST fall
  through to the normal route untouched. Guilt without innocence is how a
  guard eats the traffic it was meant to let past (scar family #3).
- **Conservative by construction.** Anything this module is not sure about
  returns ``None`` and costs nothing — the normal route still runs.
- **The greeting token decides the language**, not ``detect_language``. That
  detector returns ``'auto'`` for ordinary phrasings (measured 6 of 9 on
  2026-08-11) and its consumers then fall back to English. Here the entire
  input IS the greeting, so the token itself is the strongest available
  signal and there is nothing else to weigh.
- **No citation, no price, no client data.** Per ZERO-DECISIONS item 3 case
  (b), a courtesy turn carries no source line; prices come from PricingTool on
  the answering path, never from a canned string.

WHY THE CALL SITE IS INSIDE THE CODEX LEG (refuter finding 3, adjudicated)
--------------------------------------------------------------------------
A greeting is not a generation, so gating it on ``WA_GENERATION_PROVIDER``
looks wrong. It is not an exposure: when that switch is not ``codex`` the
worker raises ``BotStandingCondition`` before the leg is ever entered and the
product generates **nothing at all** — there is no state in which questions
are answered and greetings are not. The alternative, hoisting the check into
``wa_outbox_worker``, buys nothing and costs a second thread-context read plus
a second owner of "what the query is" — the exact drift ``_load_thread_context``
exists to prevent (W114). When a second generation route is added, this call
moves to whatever becomes the common pre-generation point, and the two
integration tests in ``test_wa_codex_leg.py`` move with it.

The short-circuit also returns before ``epoch = thread["handling_version"]``
is read, which the normal route uses for the broker's drift verdict. That
verdict exists because a broker round-trip takes seconds to minutes and a human
may take the thread over inside that window; a scripted constant takes
microseconds. The worker's own fenced re-read of ``human_handling`` and the
24h-window check still run before the send, unchanged.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Single-word greetings → the language they are written in. One language per
# token on purpose: a token that would need a coin-flip (e.g. "hallo", read as
# German, Dutch or Indonesian) is assigned the reading most likely on THIS
# number's traffic, and being wrong costs a greeting in the wrong language,
# never a wrong fact.
_GREETING_TOKENS: dict[str, str] = {
    # Indonesian
    "halo": "id",
    "hallo": "id",
    "hai": "id",
    "pagi": "id",
    "siang": "id",
    "sore": "id",
    "malam": "id",
    "permisi": "id",
    "assalamualaikum": "id",
    "assalamualaykum": "id",
    # English
    "hi": "en",
    "hello": "en",
    "hey": "en",
    "hiya": "en",
    "greetings": "en",
    # Italian
    "ciao": "it",
    "buongiorno": "it",
    "buonasera": "it",
    "salve": "it",
    # Russian
    "привет": "ru",
    "здравствуйте": "ru",
    "здравствуй": "ru",
    "приветствую": "ru",
    # Ukrainian
    "привіт": "uk",
    "вітаю": "uk",
}

# Multi-word greetings. Keyed on the normalized token TUPLE, not on the whole
# message, so "selamat pagi kak" and "good morning Zantara" are recognised —
# a whole-message match missed both (refuter finding 2). Longest phrase first
# is guaranteed by _MAX_PHRASE_TOKENS below.
_GREETING_PHRASES: dict[str, str] = {
    "selamat pagi": "id",
    "selamat siang": "id",
    "selamat sore": "id",
    "selamat malam": "id",
    "selamat datang": "id",
    "apa kabar": "id",
    "good morning": "en",
    "good afternoon": "en",
    "good evening": "en",
    "good day": "en",
    "buon giorno": "it",
    "buona sera": "it",
    "добрый день": "ru",
    "добрый вечер": "ru",
    "доброе утро": "ru",
    "доброго дня": "uk",
    "добрий день": "uk",
    # Apostrophes are stripped by _normalize, so the common transliteration
    # "Assalamu'alaikum" arrives here as two tokens (refuter finding 2).
    "assalamu alaikum": "id",
    "assalamualaikum warahmatullahi": "id",
    "salam sejahtera": "id",
}

_MAX_PHRASE_TOKENS = max(len(phrase.split()) for phrase in _GREETING_PHRASES)

# Tokens allowed to keep a message a greeting when at least one real greeting
# token is present: a vocative or an intensifier. "halo zantara" and "hi hi"
# are greetings; "bali zero" alone is not (no greeting token → no match).
_VOCATIVE_TOKENS: dict[str, str | None] = {
    # Neutral / brand — no language signal.
    "zantara": None,
    "bali": None,
    "zero": None,
    "balizero": None,
    "there": None,
    # Indonesian honorifics — these DO carry a language signal, used below to
    # break the tie when the greeting token itself is English ("hi kak").
    "kak": "id",
    "pak": "id",
    "bu": "id",
    "ibu": "id",
    "bapak": "id",
    "mas": "id",
    "mbak": "id",
    "min": "id",
}

# DELIBERATELY NOT vocatives: "admin", "team", "tim", "everyone", "all".
# Cross-family refuter (Codex GPT-5.6 Sol, 2026-09-03, BLOCK finding 1) on the
# exact string "Halo admin?": those words are not politeness, they are a
# request for a PERSON. Answering them with a capability list is the same
# class of defect this module exists to cure, pointed the other way — so they
# fall through to the normal route, which has the human-notification wiring.

# A greeting is short. The cap is a second, independent brake on over-match:
# whatever slips past the token rules, a long message is never answered from a
# canned string.
_MAX_GREETING_TOKENS = 5
_MAX_GREETING_CHARS = 48

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_WS_RE = re.compile(r"\s+", flags=re.UNICODE)

# One leading WhatsApp list-ordinal ("11.  ", "1) ", "3. "), stripped BEFORE
# anything else runs (B2.5 PR-3, ruling d). Measured defect: a client
# replying to a numbered menu sends "11.  Halo" — the ordinal is not a
# greeting token, not a vocative, so the pre-fix pipeline read it as
# unknown content and aborted the match at the first token, sending a bare
# greeting down the full retry ladder. Anchored at `^` so it can only ever
# consume the very start of the string once, never a mid-sentence numbered
# reference ("Pasal 6. Halo") or a bare number with no separator ("2026
# halo") — the trailing `\s+` requires the ordinal to actually separate
# from what follows, so "11." and "11. " alone (nothing after) are left
# untouched and still fall through as content-less/unknown, exactly as
# before this change.
_LEADING_ORDINAL_RE = re.compile(r"^\s*\d{1,3}\s*[.)]\s+")


def _strip_leading_ordinal(text: str) -> str:
    """Strip exactly one leading list-ordinal prefix, else return unchanged."""
    return _LEADING_ORDINAL_RE.sub("", text, count=1)

# Scripted greeting + capability turn, one per supported language. Deliberately
# names service FAMILIES and never a price: what the client may ask about, so
# the next turn lands on the answering path with a topic. English is the
# fallback for a language we recognise but do not script.
_GREETING_REPLIES: dict[str, str] = {
    "id": (
        "Halo! Saya Zantara, asisten Bali Zero.\n\n"
        "Saya bisa bantu soal:\n"
        "• Visa & izin tinggal (KITAS, KITAP, visa kunjungan)\n"
        "• Pendirian perusahaan & perizinan (PT PMA, NIB, OSS, KBLI)\n"
        "• Pajak & pelaporan (NPWP, SPT, LKPM)\n"
        "• Properti & sertifikat tanah\n\n"
        "Silakan tulis pertanyaan Anda — makin spesifik, makin tepat jawabannya."
    ),
    "en": (
        "Hello! I'm Zantara, the Bali Zero assistant.\n\n"
        "I can help you with:\n"
        "• Visas & stay permits (KITAS, KITAP, visit visas)\n"
        "• Company setup & licensing (PT PMA, NIB, OSS, KBLI)\n"
        "• Tax & reporting (NPWP, SPT, LKPM)\n"
        "• Property & land titles\n\n"
        "Just write your question — the more specific, the better the answer."
    ),
    "it": (
        "Ciao! Sono Zantara, l'assistente di Bali Zero.\n\n"
        "Posso aiutarti con:\n"
        "• Visti e permessi di soggiorno (KITAS, KITAP, visti turistici)\n"
        "• Apertura società e licenze (PT PMA, NIB, OSS, KBLI)\n"
        "• Tasse e adempimenti (NPWP, SPT, LKPM)\n"
        "• Immobili e titoli di proprietà\n\n"
        "Scrivimi pure la tua domanda — più è precisa, più la risposta sarà utile."
    ),
    "ru": (
        "Здравствуйте! Я Зантара, ассистент Bali Zero.\n\n"
        "Я могу помочь с:\n"
        "• Визами и видами на жительство (KITAS, KITAP, гостевые визы)\n"
        "• Регистрацией компании и лицензиями (PT PMA, NIB, OSS, KBLI)\n"
        "• Налогами и отчётностью (NPWP, SPT, LKPM)\n"
        "• Недвижимостью и правами на землю\n\n"
        "Напишите ваш вопрос — чем конкретнее, тем точнее ответ."
    ),
    "uk": (
        "Вітаю! Я Зантара, асистент Bali Zero.\n\n"
        "Я можу допомогти з:\n"
        "• Візами та дозволами на проживання (KITAS, KITAP, гостьові візи)\n"
        "• Реєстрацією компанії та ліцензіями (PT PMA, NIB, OSS, KBLI)\n"
        "• Податками та звітністю (NPWP, SPT, LKPM)\n"
        "• Нерухомістю та правами на землю\n\n"
        "Напишіть ваше запитання — що конкретніше, то точніша відповідь."
    ),
}

_FALLBACK_LANG = "en"

_WELCOME = {
    "it": {
        "team": "Ciao! Sono Zantara. Su quale attività operativa ti do una mano?",
        "owner": "Ciao Zero! Da dove partiamo oggi?",
        "client": "Ciao, che piacere risentirti! Sono Zantara. Riprendiamo una pratica o hai una nuova domanda?",
        "lead": "Ciao! Sono Zantara di Bali Zero. Che cosa vuoi fare in Indonesia?",
    },
    "en": {
        "team": "Hi! I’m Zantara. What are we working on today?",
        "owner": "Hi Zero! What should we work on first?",
        "client": "Welcome back! I’m Zantara. Are we continuing a case or starting something new?",
        "lead": "Hi! I’m Zantara from Bali Zero. What are you planning to do in Indonesia?",
    },
    "id": {
        "team": "Halo! Saya Zantara. Ada tugas yang bisa saya bantu hari ini?",
        "owner": "Halo Zero! Kita mulai dari mana hari ini?",
        "client": "Selamat datang kembali! Saya Zantara. Mau melanjutkan urusan sebelumnya atau membahas hal baru?",
        "lead": "Halo! Saya Zantara dari Bali Zero. Apa rencana Anda di Indonesia?",
    },
    "ru": {
        "team": "Привет! Я Зантара. С какой рабочей задачей помочь?",
        "owner": "Привет, Zero! С чего начнём?",
        "client": "Рада снова вас видеть! Продолжим работу над вашим делом или у вас новый вопрос?",
        "lead": "Здравствуйте! Я Зантара из Bali Zero. Какие у вас планы в Индонезии?",
    },
    "uk": {
        "team": "Привіт! Я Зантара. З яким робочим завданням допомогти?",
        "owner": "Привіт, Zero! З чого почнемо?",
        "client": "Рада знову вас бачити! Продовжимо роботу над вашою справою чи у вас нове запитання?",
        "lead": "Вітаю! Я Зантара з Bali Zero. Які у вас плани в Індонезії?",
    },
}


@dataclass(frozen=True)
class GreetingTurn:
    """A matched social turn and the scripted answer for it."""

    language: str
    text: str

    def welcome(self, style: str) -> str:
        if self.text != _GREETING_REPLIES.get(self.language):
            return self.text
        return _WELCOME.get(self.language, {}).get(style, self.text)


# Only whole phrases with a fixed, non-factual reply. In particular "ok",
# "yes" and "no" on their own may be answers to a previous question.
_COURTESIES = {
    phrase: GreetingTurn(language, reply)
    for language, reply, phrases in (
        ("it", "Prego!", ("grazie", "grazie mille", "mille grazie", "grazie di cuore")),
        (
            "en",
            "You're welcome!",
            ("thanks", "thank you", "thank you so much", "thanks a lot", "thx"),
        ),
        (
            "id",
            "Sama-sama!",
            ("terima kasih", "terima kasih banyak", "terimakasih", "makasih", "makasih ya"),
        ),
        ("ru", "Пожалуйста!", ("спасибо", "спасибо большое", "большое спасибо")),
        ("uk", "Будь ласка!", ("дякую", "дуже дякую")),
        (
            "it",
            "Certo, dimmi pure!",
            ("posso chiedere", "posso chiederti una cosa", "posso fare una domanda"),
        ),
        (
            "en",
            "Of course! What would you like to know?",
            ("can i ask a question", "can i ask something", "can you help me"),
        ),
        (
            "id",
            "Tentu, silakan tanya!",
            ("boleh tanya", "mau tanya", "saya mau tanya", "bisa bantu"),
        ),
        ("ru", "Конечно, спрашивайте!", ("можно спросить", "можно задать вопрос")),
        ("uk", "Звісно, запитуйте!", ("можна запитати", "можна поставити питання")),
    )
    for phrase in phrases
}
_ADDRESS = frozenset({"kak", "pak", "bu", "ibu", "bapak", "mas", "mbak", "zantara"})
_SOCIAL_TEXT = re.compile(r"[\w\s.,!?…！？，🙏👍👋😊🙂❤\ufe0f\U0001f3fb-\U0001f3ff]+")
_REPEATED_END = re.compile(r"(\w)\1+$")


def _courtesy(tokens: list[str]) -> GreetingTurn | None:
    if tokens[0] in _GREETING_TOKENS or tokens[0] in {"ok", "okay", "oke", "sip"}:
        tokens = tokens[1:]
    if tokens and tokens[0] in _ADDRESS:
        tokens = tokens[1:]
    if tokens and tokens[-1] in _ADDRESS:
        tokens = tokens[:-1]
    return _COURTESIES.get(" ".join(tokens))


def _normalize(text: str) -> str:
    """Lowercase, strip punctuation and emoji, collapse whitespace.

    NFKC first so a full-width or decomposed form normalizes to the same
    tokens as the plain one.
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    stripped = _PUNCT_RE.sub(" ", folded)
    return _WS_RE.sub(" ", stripped).strip()


def match_greeting(text: str | None) -> GreetingTurn | None:
    """Return the scripted turn for a bare greeting or courtesy, else None.

    Never raises, never performs I/O. `None` is the safe answer and means
    "not my business" — the caller runs the normal generation route.

    Try a whole courtesy phrase first. For greetings, consume the message
    left to right: a multi-word greeting phrase, then
    a single-word greeting, then an allowed vocative. ANY token that is none
    of those ends the match immediately, and at least one real greeting must
    have been consumed. So "selamat pagi kak" is a greeting, "bali zero" is
    not (no greeting token), and "halo, berapa harga PT PMA?" is not (the
    remaining tokens are a question).
    """
    if not text:
        return None

    text = _strip_leading_ordinal(text)

    if len(text) > _MAX_GREETING_CHARS:
        return None

    normalized = _normalize(text)
    if not normalized:
        return None

    # Restrict new matches to social punctuation and emoji. A currency
    # symbol, for instance, would otherwise disappear during normalization.
    tokens = normalized.split()
    if _SOCIAL_TEXT.fullmatch(text):
        for index, token in enumerate(tokens):
            short = _REPEATED_END.sub(r"\1", token)
            if short in _GREETING_TOKENS or short in _COURTESIES:
                tokens[index] = short
        courtesy = _courtesy(tokens)
        if courtesy is not None:
            return courtesy
    if not tokens or len(tokens) > _MAX_GREETING_TOKENS:
        return None

    greeting_langs: list[str] = []
    vocative_langs: list[str] = []
    i = 0
    while i < len(tokens):
        # Longest phrase first, so "assalamu alaikum" is not consumed as an
        # unknown single token.
        for span in range(min(_MAX_PHRASE_TOKENS, len(tokens) - i), 1, -1):
            phrase = " ".join(tokens[i : i + span])
            phrase_lang = _GREETING_PHRASES.get(phrase)
            if phrase_lang is not None:
                greeting_langs.append(phrase_lang)
                i += span
                break
        else:
            token = tokens[i]
            token_lang = _GREETING_TOKENS.get(token)
            if token_lang is not None:
                greeting_langs.append(token_lang)
            elif token in _VOCATIVE_TOKENS:
                vocative_lang = _VOCATIVE_TOKENS[token]
                if vocative_lang is not None:
                    vocative_langs.append(vocative_lang)
            else:
                # A word that is neither a greeting nor a vocative is content,
                # and content is answered by the retrieval route.
                return None
            i += 1

    if not greeting_langs:
        return None

    language = greeting_langs[0]
    if language == _FALLBACK_LANG and vocative_langs:
        # "hi kak" (refuter finding 5). An Indonesian honorific beside an
        # English greeting is stronger evidence of the client's language than
        # the greeting is: "hi" is used in every language on this number,
        # "kak" is not. The override is deliberately one-directional — a
        # vocative may displace the FALLBACK language, never an explicit
        # non-English one ("ciao kak" stays Italian).
        language = vocative_langs[0]

    reply = _GREETING_REPLIES.get(language) or _GREETING_REPLIES[_FALLBACK_LANG]
    return GreetingTurn(language=language, text=reply)
