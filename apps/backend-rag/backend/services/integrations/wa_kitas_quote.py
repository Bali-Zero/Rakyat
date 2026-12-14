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
_PRICE_FRAMES = {
    "it": re.compile(r"(?:quanto (?:mi )?costa|(?:prezzo|costo) (?:del|di|per)) "),
    "en": re.compile(
        r"(?:how much (?:is|does|for)|(?:what(?:'s| is) (?:the )?)?(?:price|cost|fee) (?:of|for)) "
    ),
    "id": re.compile(r"(?:berapa (?:biaya|harga)|harga|biaya) "),
}
# The first form is the standalone question's qualifier. All forms are
# accepted only in direct response to the matching question.
_OPTIONS = {
    "it": {
        "onshore": ("per una prima domanda dall’Indonesia", "dall’Indonesia", "in Indonesia"),
        "offshore": ("per una prima domanda dall’estero", "dall’estero", "estero"),
        "extend": ("per un rinnovo", "un rinnovo", "rinnovo", "per rinnovo"),
    },
    "en": {
        "onshore": (
            "for a first application from Indonesia",
            "from Indonesia",
            "in Indonesia",
            "onshore",
        ),
        "offshore": ("for a first application from abroad", "from abroad", "abroad", "offshore"),
        "extend": (
            "for a renewal",
            "a renewal",
            "renewal",
            "for renewal",
            "for an extension",
            "extension",
        ),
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


# Use fullmatch for standalone products. In explicit price questions keep
# every trailing word for stage, term and mixed-request checks.
_PRODUCT = re.compile(
    r"(?:(?:il|un|the|a|an) )?"
    r"(?:kitas (?:(?:da|di|per) )?(?P<after>\w+)|(?P<before>\w+) kitas)\b",
    re.I,
)
_LABELS = {"work": "Working KITAS", "investment": "Investor KITAS"}
_ROUTES = {"onshore": "Altus/Onshore", "offshore": "Offshore", "extend": "Extend"}
_NUMBERS = {
    "a": 1,
    "un": 1,
    "one": 1,
    "satu": 1,
    "due": 2,
    "two": 2,
    "dua": 2,
    "tre": 3,
    "three": 3,
    "tiga": 3,
    "sei": 6,
    "six": 6,
    "enam": 6,
    "dodici": 12,
    "twelve": 12,
    "dua belas": 12,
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
    supported: bool


def product(phrase: str, choices: dict[str, str]) -> str | None:
    if match := _PRODUCT.fullmatch(phrase):
        role = (match["after"] or match["before"]).casefold()
        return "work" if role == "working" else choices.get(role)
    return None


def _other_subject(extra: str, choices: dict[str, str], purpose: str) -> bool:
    return bool(re.search(r"\b(?:k?itas|kitap|pt\s+pma|npwp|kbli)\b", extra)) or any(
        choices.get(w) not in (None, purpose) for w in re.findall(r"\w+", extra)
    )


def scope(query: str, choices: dict[str, str]) -> _Quote | None:
    """Distinguish an unrelated request from an unsupported single product.

    Once the caller names one of our products we must account for every
    qualifier. A parser miss must not expose the whole price list.
    """
    phrase = re.sub(r"^(?:ciao|buongiorno|hi|hello|halo|hai)[,!]? ", "", _key(query))
    for lang, frame in _PRICE_FRAMES.items():
        if not (start := frame.match(phrase)):
            continue
        subject = phrase[start.end() :]
        match = _PRODUCT.match(subject)
        if not match:
            return None
        purpose = product(match[0], choices)
        if not purpose or purpose not in _LABELS:
            return None
        extra = subject[match.end() :].strip(" ,:-")
        # A second service remains on the existing comparison path.
        if _other_subject(extra, choices, purpose):
            return None
        if start[0] == "how much does ":
            extra = re.sub(r"^cost(?: |$)", "", extra)
        stage, months = _term(extra)
        route = _REPLIES.get((lang, stage))
        return _Quote(purpose, route, months, not stage or route is not None)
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
        r"\b(?:k?itas|kitap|remote|remoto|jarak jauh|student|pelajar|freelance|nomad|turis|tourist|"
        r"or (?:working|employee|retiree)|oppure (?:impiego|pensionamento))\b"
        r"|\b(?:or|oppure|o|atau|instead|invece|beralih|vs)\b[^.!?;\n]{0,50}\b(?:visas?|vist[oi]|permits?)\b",
        rest,
    )


def restrict_prices(
    query: str, block: dict[str, Any], choices: dict[str, str]
) -> dict[str, Any] | None:
    """Keep only the selected public rows, before both pricing and support read them."""
    selected_scope = scope(query, choices)
    if not selected_scope:
        # Even if the question's framing isn't recognized, a single named
        # product is never authority to supply unrelated prices. Leave
        # genuine comparisons and other services on their original path.
        phrase = _key(query)
        for purpose, pattern in _AFFIRMATIVE.items():
            rest, count = pattern.subn(" ", phrase, count=1)
            if count and not _other_subject(rest, choices, purpose):
                return None
        return block
    if not selected_scope.supported:
        return None
    purpose, route, months, _ = selected_scope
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
