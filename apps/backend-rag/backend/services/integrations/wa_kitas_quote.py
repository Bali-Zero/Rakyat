"""Bind a short quote choice to a confirmed KITAS question, never to a price.

Only the current self-contained lookup can narrow catalogue evidence. The
original thread, any amounts in it and the assistant's examples stay out.
"""

from __future__ import annotations

import re
from typing import Any, NamedTuple

_SERVICES = {
    "it": {"work": "il KITAS di lavoro", "investment": "il KITAS da investitore"},
    "en": {"work": "the work KITAS", "investment": "the investor KITAS"},
    "id": {"work": "KITAS kerja", "investment": "KITAS investor"},
}
_PROMPTS = {
    "it": "Per {} quale totale vuoi verificare? Prima domanda dall’Indonesia, dall’estero o rinnovo?",
    "en": "For {}, should I check the total for a first application from Indonesia, from abroad or for a renewal?",
    "id": "Untuk {}, ingin cek total pengajuan baru dari Indonesia, dari luar Indonesia, atau perpanjangan?",
}
START = {"it": "Quanto costa", "en": "How much is", "id": "Berapa biaya"}
# The first form is the standalone question's qualifier. All forms are
# accepted only in direct response to the matching question.
_OPTIONS = {
    "it": {
        "onshore": ("per una prima domanda dall’Indonesia", "dall’Indonesia", "in Indonesia"),
        "offshore": ("per una prima domanda dall’estero", "dall’estero", "estero"),
        "extend": ("per un rinnovo", "un rinnovo", "rinnovo"),
    },
    "en": {
        "onshore": ("for a first application from Indonesia", "from Indonesia", "in Indonesia"),
        "offshore": ("for a first application from abroad", "from abroad", "abroad"),
        "extend": ("for a renewal", "a renewal", "renewal"),
    },
    "id": {
        "onshore": ("untuk pengajuan baru dari Indonesia", "dari Indonesia", "di Indonesia"),
        "offshore": ("untuk pengajuan baru dari luar Indonesia", "dari luar Indonesia"),
        "extend": ("untuk perpanjangan", "perpanjangan"),
    },
}
_QUESTIONS = {
    (lang, purpose, route): f"{START[lang]} {service} {options[0]}?"
    for lang, services in _SERVICES.items()
    for purpose, service in services.items()
    for route, options in _OPTIONS[lang].items()
}


def _key(text: str) -> str:
    """Normalize for recognition only. Never rewrite the evidence or the customer turn."""
    return " ".join(text.casefold().replace("’", "'").split()).rstrip("?! .")


_REPLIES = {
    (lang, _key(option)): route
    for lang, routes in _OPTIONS.items()
    for route, forms in routes.items()
    for form in forms
    for option in (form, re.sub(r"^(?:per una |for a |untuk )", "", form))
}


def prompt(lang: str, purpose: str) -> str | None:
    service = _SERVICES[lang].get(purpose)
    return _PROMPTS[lang].format(service) if service else None


def selection(lang: str, purpose: str, phrase: str) -> str | None:
    route = _REPLIES.get((lang, _key(phrase)))
    return _QUESTIONS[lang, purpose, route] if route and purpose in _SERVICES[lang] else None


def product_question(lang: str, purpose: str) -> str | None:
    service = _SERVICES[lang].get(purpose)
    return f"{START[lang]} {service}?" if service else None


# A selection must consume the whole product phrase. A comparison or
# extra request must not be reduced to a price for just one product.
_PRODUCT = re.compile(
    r"(?:(?:il|un|the|a|an) )?"
    r"(?:kitas (?:(?:da|di|per) )?(?P<after>\w+)|(?P<before>\w+) kitas)",
    re.I,
)
_LABELS = {"work": "Working KITAS", "investment": "Investor KITAS"}
_ROUTES = {"onshore": "Altus/Onshore", "offshore": "Offshore", "extend": "Extend"}
_NUMBERS = {
    "un": 1,
    "one": 1,
    "satu": 1,
    "due": 2,
    "two": 2,
    "dua": 2,
    "tre": 3,
    "three": 3,
    "tiga": 3,
}
_TERM = re.compile(
    r"(?:^| )(?:(?:per|for|selama) )?(" + "|".join(_NUMBERS) + r"|[0-9]{1,3}) "
    r"(ann[oi]|mes[ei]|years?|months?|tahun|bulan)$"
)


def _term(text: str) -> tuple[str, int | None]:
    match = _TERM.search(text)
    if not match:
        return text, None
    count, unit = match.groups()
    quantity = int(count) if count.isdigit() else _NUMBERS[count]
    months = quantity * 12 if unit in {"anno", "anni", "year", "years", "tahun"} else quantity
    return text[: match.start()], months


class _Quote(NamedTuple):
    purpose: str
    route: str | None
    months: int | None


def product(phrase: str, choices: dict[str, str]) -> str | None:
    if match := _PRODUCT.fullmatch(phrase):
        role = (match["after"] or match["before"]).casefold()
        return "work" if role == "working" else choices.get(role)
    return None


def scope(query: str, choices: dict[str, str]) -> _Quote | None:
    """The quote and the next turn must agree on what the customer selected."""
    phrase = _key(query)
    for lang, start in START.items():
        if not phrase.startswith(start.casefold() + " "):
            continue
        subject, months = _term(phrase[len(start) + 1 :])
        # A typed question and a generated one use the same stage vocabulary.
        # Try every matching suffix because "a renewal" also ends "for a renewal".
        for (locale, suffix), route in _REPLIES.items():
            if locale == lang and subject.endswith(" " + suffix):
                purpose = product(subject.removesuffix(" " + suffix), choices)
                if purpose and purpose in _LABELS:
                    return _Quote(purpose, route, months)
        purpose = product(subject, choices)
        if purpose and purpose in _LABELS:
            return _Quote(purpose, None, months)
    return None


# A generic mention of a permit is not confirmation. Remove only affirmative
# labels of the customer's product and reject a second or unidentified one.
_AFFIRMATIVE = {
    "work": re.compile(
        r"\b(?:(?:work|working|employment) k?itas|k?itas (?:(?:di |per )?lavoro|kerja))\b"
    ),
    "investment": re.compile(
        r"\b(?:(?:investor|investment) k?itas|k?itas (?:(?:per |da |di )?investitore|(?:per )?investimento|investor|investasi))\b"
    ),
}


def corroborates(purpose: str, reply: str, code: re.Pattern[str]) -> bool:
    """The applicant's product must have positive support outside a citation."""
    plain = " ".join(re.sub(r"[*_]", "", reply.casefold()).split())
    rest, count = _AFFIRMATIVE[purpose].subn(" ", plain)
    # A plain permit followed by its official index can also confirm the
    # product. An unrecognized modifier before the permit prevents this.
    if not count and code.search(plain):
        rest = re.sub(r"(?:^|\b(?:il|un|the|a|an) )k?itas(?=\s*\(?e\d)", " ", plain)
        count = 1
    return count > 0 and not re.search(
        r"\b(?:k?itas|kitap|visas?|vist[oi]|permits?|remote|remoto|jarak jauh|"
        r"student|pelajar|freelance|nomad|turis|tourist|instead|invece|beralih|"
        r"or (?:working|employee|retiree)|oppure (?:impiego|pensionamento))\b",
        rest,
    )


def restrict_prices(
    query: str, block: dict[str, Any], choices: dict[str, str]
) -> dict[str, Any] | None:
    """Keep only the selected public rows, before both pricing and support read them."""
    selected_scope = scope(query, choices)
    if not selected_scope:
        return block
    purpose, route, months = selected_scope
    results = block.get("results")
    rows = results.get("kitas_permits") if isinstance(results, dict) else None
    if not isinstance(rows, dict):
        return None
    suffix = f" ({_ROUTES[route]})" if route else ""
    selected = {}
    for name, entry in rows.items():
        if not isinstance(name, str) or not isinstance(entry, dict):
            continue
        if not name.startswith(_LABELS[purpose] + " ") or not name.endswith(suffix):
            continue
        if months is not None:
            # Processing duration is not permit validity. Some official
            # products encode validity only in the public service title.
            validity = entry.get("validity") or name.partition(" (")[0]
            if not isinstance(validity, str) or _term(_key(validity))[1] != months:
                continue
        selected[name] = entry
    return {**block, "results": {"kitas_permits": selected}} if selected else None
