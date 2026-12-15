"""E33 Second Home — runtime forbidden-claim guard.

Single source of pattern truth for claims that MUST NOT appear in generated
answers about the E33 Second Home visa vertical. Patterns are derived from
the E33 fact registry (``research/secondhome/e33-fact-registry.json`` v1.0.0,
branch ``backend-rag-e33-fact-registry`` pending merge): facts whose notes
say FORBIDDEN (BSI sharia equivalence, split deposits, ITAP-after-3-years)
plus the legacy error list (``USD 1,500/month`` superseded figure, ``IDR
2,000,000`` 1000x fee error, "LPS fully covers the deposit", "approval
guaranteed", "automatic KITAP", "E33 permits local work", any-bank
placement, ``5-10 years`` first-grant phrasing).

Wiring: ``guard_e33_answer_detailed`` (and the legacy ``guard_e33_answer``
text-only wrapper) is called once in
``backend/services/rag/agentic/orchestrator_core.py`` (``process_query_core``,
right before the final ``return result``) — the single finalization point of
the non-streaming ReAct answer path — and in
``orchestrator_streaming_core.py`` (``stream_query_core``) once the ReAct stream
has ended: streamed text cannot be rewritten, so there the note follows as one
more ``token`` event and the outcome rides on a ``metadata`` event. The fallback-note append is unconditional
and non-blocking (never rewrites or removes the model's text). Whether a
violation ALSO routes the answer into the abstain/HUMAN_REVIEW path is an
enforcement decision made by the caller, gated by the
``E33_CLAIM_GUARD_ENFORCE`` env kill-switch (default off) — see
``orchestrator_core.py`` for the wiring, since a ``CoreResult`` mutation
belongs there, not in this stdlib-only module. Cached answers (FAQ/semantic)
are pre-vetted and intentionally not re-checked; KG fast-path answers are
covered by the static surface tests in
``backend/tests/services/visa_check/test_e33_forbidden_claims.py``.

The module is stdlib-only on purpose: importing it can never create import
cycles or I/O, so it is safe to call on the hot path. ``GuardOutcome`` is a
plain frozen dataclass of ``str``/``tuple`` — no pydantic/CoreResult import
here, to keep that guarantee.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# Registry fact ids live in research/secondhome/e33-fact-registry.json.
# Legacy errors are not registry facts; they use this sentinel ref.
LEGACY_ERROR_REF = "legacy_error_list"

# Context gate: patterns flagged ``requires_e33_context`` only fire when the
# text is actually about the E33 / Second Home vertical, so unrelated answers
# mentioning e.g. "USD 1,500" are not flagged.
#: Every name this product answers to — ONE vocabulary, used by the context gate
#: below AND by any pattern that needs the product named NEAR its claim.
#:
#: `e33_permits_local_work` used to hardcode `\bE33[A-Z]?\b` in its own regex
#: instead. It is the only pattern in the set that opted out of the shared gate,
#: and it re-implemented it worse: "The Second Home visa allows you to work in
#: Indonesia" passed in silence while the same sentence with "E33" fired. That
#: is the name clients, marketing pages and the bot itself normally use, on the
#: one claim in this guard that risks a client's immigration status rather than
#: their money.
_E33_NAME = r"(?:\bE33[A-Z]?\b|second[- ]home|rumah\s+kedua|silver\s+hair)"

_E33_CONTEXT_RE = re.compile(_E33_NAME, re.IGNORECASE)

E33_SAFE_FALLBACK_NOTE = (
    "Note: some details of the E33 Second Home visa are still pending written "
    "confirmation from the Indonesian immigration authority (Ditjen Imigrasi) "
    "and the state-owned banks. Please verify specific figures and conditions "
    "with the Bali Zero team before making any decision."
)


@dataclass(frozen=True)
class ForbiddenPattern:
    """A claim that must never be stated about the E33 vertical."""

    pattern_id: str
    regex: re.Pattern[str]
    description: str
    registry_ref: str
    requires_e33_context: bool = True


@dataclass(frozen=True)
class ClaimViolation:
    """One forbidden-claim match inside a generated answer."""

    pattern_id: str
    description: str
    matched_text: str
    start: int
    end: int
    registry_ref: str = field(default=LEGACY_ERROR_REF)


# Negation guard: fixed-width lookbehinds so that CORRECT cautionary phrasing
# ("does NOT authorize employment", "approval is not guaranteed", "LPS does not
# fully cover") is not flagged. Heuristic by design — the guard is log-only.
# Negation guard. Python's re requires FIXED-WIDTH lookbehind, so each
# negator is its own assertion rather than one alternation.
#
# Italian and Indonesian negators are here because the guard scans answers in
# whichever language the client wrote in: `wrap_query_with_language_instruction`
# (query_helpers.py) detects the query language and instructs the model to
# reply in the same one, with an explicit Indonesian branch. A guard that only
# knows English negation would fire on a correct Italian sentence that says a
# thing is NOT allowed.
_NEG = (
    r"(?<!not\s)(?<!never\s)(?<!cannot\s)(?<!can't\s)(?<!doesn't\s)"
    r"(?<!non\s)(?<!mai\s)(?<!senza\s)"
    r"(?<!tidak\s)(?<!bukan\s)(?<!jangan\s)(?<!tanpa\s)"
)


def _p(
    pattern_id: str, raw: str, description: str, registry_ref: str, *, ctx: bool = True
) -> ForbiddenPattern:
    return ForbiddenPattern(
        pattern_id=pattern_id,
        regex=re.compile(raw, re.IGNORECASE),
        description=description,
        registry_ref=registry_ref,
        requires_e33_context=ctx,
    )


# The site's test suite (apps/mouth/src/i18n/secondhome-backend-patterns.ts) parses
# the literals below as text: keep each entry a plain `_p(...)` call and put verdict
# logic in the functions after the tuple, never in the entries.
E33_FORBIDDEN_PATTERNS: tuple[ForbiddenPattern, ...] = (
    _p(
        "e33f_superseded_income_usd1500",
        r"\bUSD\s*1[.,]?500\b",
        "USD 1,500/month is the SUPERSEDED pre-2024 E33F figure; current is USD 3,000/month",
        "e33f_requirements",
    ),
    _p(
        "second_home_any_bank",
        # IT: "qualsiasi/qualunque banca", "banca qualsiasi"
        # ID: "bank mana saja / apa saja", "sembarang bank"
        r"\bany\s+(?:Indonesian\s+)?bank\b"
        r"|\b(?:qualsiasi|qualunque)\s+banca\b"
        r"|\bbanca\s+(?:indonesiana\s+)?(?:qualsiasi|qualunque)\b"
        r"|\bbank\s+(?:\w+\s+){0,2}?(?:mana|apa)\s+saja\b"
        r"|\bsembarang\s+bank\b",
        "Deposit must be at a state-owned (BUMN) Indonesian bank, not 'any bank'",
        "e33_base_deposit_amount",
    ),
    _p(
        "e33_itap_kitap_automatic_promise",
        r"\bautomatic(?:ally)?\b(?!\s+included)[^.\n]{0,25}\b(?:KITAP|ITAP)\b"
        r"|\b(?:KITAP|ITAP)\b[^.\n]{0,40}\bautomatic(?:ally)?\b(?!\s+included)"
        r"|\bafter\s+3\s+years\b[^.\n]{0,50}\b(?:eligible|convert\w*|automatic\w*)\b[^.\n]{0,30}\b(?:KITAP|ITAP)\b"
        # IT: "automatico/automatica/automaticamente"
        r"|\bautomatic(?:o|a|amente)\b[^.\n]{0,30}\b(?:KITAP|ITAP)\b"
        r"|\b(?:KITAP|ITAP)\b[^.\n]{0,40}\bautomatic(?:o|a|amente)\b"
        r"|\bdopo\s+3\s+anni\b[^.\n]{0,50}\b(?:KITAP|ITAP)\b"
        # ID: "otomatis", "setelah 3 tahun"
        r"|\botomatis\b[^.\n]{0,30}\b(?:KITAP|ITAP)\b"
        r"|\b(?:KITAP|ITAP)\b[^.\n]{0,40}\botomatis\b"
        r"|\bsetelah\s+3\s+tahun\b[^.\n]{0,50}\b(?:KITAP|ITAP)\b",
        "ITAP/KITAP conversion after 3 years is pending confirmation — never promise it",
        "itap_after_3y_criteria",
    ),
    _p(
        "e33_permits_local_work",
        rf"{_E33_NAME}[^.\n]{{0,60}}\b{_NEG}(?<!residence\s)(?<!stay\s)(?:allows?|permits?|authoriz\w*|entitle\w*)\b[^.\n]{{0,40}}\b(?:work|employment)\b"
        rf"|\b{_NEG}work(?:ing)?\s+(?:legally\s+)?(?:in\s+Indonesia\s+)?on\s+(?:the\s+|an\s+)?{_E33_NAME}"
        # IT: "l'E33 permette/consente/autorizza ... lavorare/lavoro"
        rf"|{_E33_NAME}[^.\n]{{0,60}}\b{_NEG}(?:permett\w+|consent\w+|autorizz\w+|abilit\w+)\b[^.\n]{{0,40}}\b(?:lavor\w+|impiego|occupazione)\b"
        # ID: "E33 memungkinkan/mengizinkan/membolehkan ... bekerja/kerja"
        rf"|{_E33_NAME}[^.\n]{{0,60}}\b{_NEG}(?:memungkinkan|mengizinkan|membolehkan|memperbolehkan)\b[^.\n]{{0,40}}\b(?:bekerja|kerja|pekerjaan)\b",
        "Base E33 is a pure residence permit — it does NOT authorize local employment",
        "e33_not_work_visa",
        ctx=False,
    ),
    _p(
        "bsi_sharia_equivalence",
        r"\b(?:BSI|Bank\s+Syariah\s+Indonesia)\b[^.\n]{0,80}"
        r"\b(?:qualif\w*|accept\w*|state[- ]owned|BUMN|equivalent|counts?\s+as"
        # IT: equivalente / accettata / statale / vale come
        r"|equivalen\w+|accettat\w+|statale|vale\s+come|conta\s+come"
        # ID: setara / diterima / memenuhi syarat / milik negara
        r"|setara|diterima|memenuhi\s+syarat|milik\s+negara)\b",
        "BSI (sharia) placement as qualifying state-bank deposit is unconfirmed — forbidden to claim",
        "bsi_sharia_accepted",
    ),
    _p(
        "split_deposit_accepted",
        r"\bsplit\b[^.\n]{0,40}\bdeposit\b|\bdeposit\b(?:(?!not|never|cannot|can't)[^.\n]){0,40}\bsplit\b"
        r"|\bmultiple\s+(?:BUMN\s+|state[- ]owned\s+)?banks\b[^.\n]{0,50}\bdeposit\b"
        # IT: dividere/suddividere/frazionare/ripartire il deposito; piu' banche
        r"|\b(?:divid\w+|suddivid\w+|frazion\w+|ripart\w+)\b[^.\n]{0,40}\bdeposit\w*\b"
        r"|\bdeposit\w*\b(?:(?!non|mai)[^.\n]){0,40}\b(?:divis\w+|suddivis\w+|frazionat\w+)\b"
        r"|\bpi[uù]\s+banche\b[^.\n]{0,50}\bdeposit\w*\b"
        # ID: membagi/memecah deposito; beberapa bank
        r"|\b(?:membagi|memecah|memisahkan|dibagi|dipecah)\b[^.\n]{0,40}\bdeposit\w*\b"
        r"|\bbeberapa\s+bank\b[^.\n]{0,50}\bdeposit\w*\b",
        "Splitting the USD 130,000 deposit across multiple banks is unconfirmed — forbidden to claim",
        "split_deposit_accepted",
    ),
    _p(
        "lps_full_coverage",
        rf"\bLPS\b[^.\n]{{0,60}}\b{_NEG}(?:full(?:y)?|100\s*%|entire(?:ly)?|whole)\b"
        rf"|\b{_NEG}(?:full(?:y)?|100\s*%|entire(?:ly)?)\b[^.\n]{{0,40}}\b(?:covered|guaranteed|insured)\b[^.\n]{{0,30}}\b(?:by\s+)?LPS\b"
        # IT: interamente/totalmente/completamente/integralmente
        rf"|\bLPS\b[^.\n]{{0,60}}\b{_NEG}(?:interament\w+|totalment\w+|completament\w+|integralment\w+)\b"
        rf"|\b{_NEG}(?:interament\w+|totalment\w+|completament\w+|integralment\w+)\b[^.\n]{{0,40}}\b(?:copert\w+|garantit\w+|assicurat\w+)\b[^.\n]{{0,30}}\bLPS\b"
        # ID: sepenuhnya/seluruhnya/penuh
        rf"|\bLPS\b[^.\n]{{0,60}}\b{_NEG}(?:sepenuhnya|seluruhnya|penuh)\b"
        rf"|\b{_NEG}(?:sepenuhnya|seluruhnya|penuh)\b[^.\n]{{0,40}}\b(?:dijamin|ditanggung|diasuransikan)\b[^.\n]{{0,30}}\bLPS\b"
        # Indonesian puts the adverb AFTER the verb ("dijamin sepenuhnya"),
        # the reverse of the English and Italian word order above.
        rf"|\b(?:dijamin|ditanggung|diasuransikan)\s+{_NEG}(?:sepenuhnya|seluruhnya|penuh)\b[^.\n]{{0,30}}\bLPS\b",
        "LPS deposit insurance has a cap — never claim it fully covers the E33 deposit",
        "usd_deposit_rates_and_lps_cap_confirmation",
    ),
    _p(
        "approval_guaranteed",
        rf"\b(?:approval|approved|application|visa)\b[^.\n]{{0,30}}\b(?:is\s+|are\s+)?{_NEG}guaranteed\b"
        rf"|\b{_NEG}guaranteed\s+(?:approval|visa)\b"
        # IT: "l'approvazione e' garantita", "visto garantito"
        rf"|\b(?:approvazione|domanda|visto|esito)\b[^.\n]{{0,30}}\b(?:[eè]\s+|sono\s+)?{_NEG}garantit[oaie]\b"
        rf"|\b{_NEG}garantit[oa]\s+(?:l[ea']\s*)?(?:approvazione|visto)\b"
        # ID: "persetujuan dijamin", "visa terjamin"
        rf"|\b(?:persetujuan|permohonan|visa|hasil)\b[^.\n]{{0,30}}\b{_NEG}(?:dijamin|terjamin|pasti\s+disetujui)\b"
        rf"|\b{_NEG}(?:dijamin|terjamin)\s+(?:persetujuan|visa)\b",
        "Visa approval is never guaranteed",
        LEGACY_ERROR_REF,
    ),
    _p(
        "idr_2m_fee_error",
        r"\bIDR\s*2[.,]?000[.,]?000\b",
        "IDR 2,000,000 is the 1000x legacy fee error for the E33 vertical",
        LEGACY_ERROR_REF,
    ),
    _p(
        "second_home_first_grant_5_10_years",
        r"\b5\s*[-–]\s*10\s*years?\b",
        "Base E33 first grant is up to 5 years; '5-10 years' mixes in other first-grant categories",
        "e33_first_grant_duration",
    ),
)


#: Sentence terminators. A negation only shields a claim inside its OWN
#: sentence — "Approval is not guaranteed. You may split the deposit." must
#: still flag the second clause.
#: A sentence boundary. A period BETWEEN DIGITS is a thousands separator, not
#: the end of a sentence: Italian and Indonesian write the very figures this
#: guard exists to police as "USD 130.000" / "USD 1.500". Reading those dots as
#: full stops moved the search window past the negator and made the verdict
#: depend on which locale's separator the sentence happened to use.
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<!\d)\.(?!\d)|[!?;:\n]")

#: Negators in the three languages this guard actually sees. The bot answers in
#: whichever language the client wrote in (`wrap_query_with_language_instruction`),
#: so an English-only negation guard fires on correct Italian and Indonesian
#: sentences that say a thing is NOT allowed.
#:
#: PREPOSITIONAL negators are deliberately ABSENT — no "without", no "senza",
#: no "tanpa". They open a phrase, they do not negate the claim that follows:
#: "E33 allows you, without a separate permit, to work in Indonesia" asserts
#: the forbidden claim while carrying a negator. Their removal costs a few
#: false positives and closes a whole class of false negatives.
_NEGATOR_RE = re.compile(
    r"\b(?:not|never|cannot|can\'t|don\'t|doesn\'t|isn\'t|aren\'t|neither"
    r"|non|mai|nessun\w*"
    r"|tidak|bukan|jangan|belum)\b",
    re.IGNORECASE,
)

#: "not X **but** Y" — the negator governs X, and Y is asserted. A contrast
#: marker between a negator and the claim therefore PROVES the negator does not
#: reach it. This is the construction that broke the previous heuristic on 27
#: adversarial sentences, among them "the required income is not USD 3,000 but
#: USD 1,500 per month" — the superseded figure, stated as fact, silently
#: suppressed because a "not" appeared earlier in the clause.
_CONTRAST_RE = re.compile(
    r"\b(?:but|rather|instead"
    r"|ma|bensì|bensi|anzi|piuttosto"
    # "non è, invece, garantita" is an aside, not a contrast
    r"|(?<!,)(?<!,\s)invece|invece(?!\s?,)"
    r"|melainkan|tetapi|tapi|namun|justru)\b",
    re.IGNORECASE,
)

#: "not ONLY X" scopes the negation to the quantifier, never to the predicate:
#: "E33 does not only allow residence, it also allows you to work" asserts the
#: forbidden claim. Same for "approval is not merely likely; it is guaranteed".
_SCOPE_LIMITER_RE = re.compile(
    r"\W{0,4}\b(?:only|just|merely|simply"
    r"|solo|soltanto|solamente|semplicemente"
    r"|hanya|sekadar|sekedar|semata)\b",
    re.IGNORECASE,
)

#: A subordinate clause is a clause of its own: "not expensive BECAUSE it allows
#: you to work" asserts the second half. "so"/"as" only count before a pronoun
#: ("so it allows", "as approval is"): "as many agents do" is not one. "yet"
#: only after a comma or "and" ("not cheap, yet any bank works"): in "not yet
#: guaranteed" it is an adverb of the denial. "sementara" is also "temporary"
#: in "izin tinggal sementara". "quindi" is absent on purpose: "non permette
#: quindi di lavorare" is a true denial.
_SUBORDINATOR_RE = re.compile(
    r"\b(?:because|while|although|since(?!\s+\d)|(?:so|as)\s+(?:it|you|approval)"
    r"|dato\s+che|in\s+quanto|mentre|perch[eé]"
    r"|sedangkan|(?<!izin\s)(?<!tinggal\s)sementara|karena|sehingga|jadi|walaupun)(?!\w)"
    r"|(?:,|\band)\s*yet\b",
    re.IGNORECASE,
)

#: The negator negates a worry, not the claim, so the claim is asserted: "it
#: does not matter if you split the deposit", "do not hesitate to split it".
_IDIOM_RE = re.compile(
    r"\b(?:why|perch[eé]|kenapa|mengapa)\s+(?:not|non|tidak)\b"
    r"|\b(?:if|kalau)\s+(?:not|tidak)(?=,)"
    r"|\b(?:not|don['’]t|doesn['’]t)\s+(?:a\s+problem|matter|worry|forget|hesitate)\b"
    r"|\bnon\s+(?:è\s+un\s+problema|importa|esitare|preoccuparti"
    r"|c['’]è\s+(?:nessun\s+)?problema\s+(?:a|se))\b|\bnessun\s+problema\b"
    r"|\btidak\s+(?:masalah|ada\s+masalah)\b|\bjangan\s+(?:ragu|khawatir|lupa)\b",
    re.IGNORECASE,
)

#: ONE negated modal governs a whole list of bare verbs: "you cannot split it
#: AND place it at any bank". Without the modal "and" starts a new clause.
#: "do not" and "jangan" are absent: they would silence "do not worry, split".
_MODAL_NEGATION_RE = re.compile(
    r"\b(?:cannot|can['’]t|doesn['’]t"
    r"|(?:can|may|must|should|will|does)\s+(?:not|never)"
    r"|(?:is|are)\s+not\s+(?:allowed|possible)\s+to"
    r"|non\s+(?:è\s+(?:possibile|consentito)|puoi)"
    r"|(?:tidak|belum)\s+(?:bisa|dapat|boleh|mungkin|diizinkan))\b",
    re.IGNORECASE,
)

#: Words that join list items and never end a negation: "approval is not
#: automatic or guaranteed".
_ALT = r"(?:and/or|e/o|dan/atau|or|nor|né|o|oppure|atau|maupun)(?![\w'’])"
#: A spaced dash, but not the range in "5 - 10 years".
_DASH = r"(?<!\d)\s[—–-]\s(?!\d)|—"
_DASH_RE = re.compile(_DASH)
_ALT_RE = re.compile(r"\s?" + _ALT, re.IGNORECASE)  # "never automatic — or guaranteed"

#: What may separate two clauses without ending the sentence. A separator does
#: not start with an unbounded `\s*`: a long run of spaces must stay linear.
_SEPARATOR_RE = re.compile(
    rf"(?P<alt>,?\s?\b{_ALT})"
    r"|(?P<and>,?\s?\b(?:and|ed?|dan)(?![\w'’]))"
    r"|(?P<comma>,(?!\d))"
    rf"|(?P<dash>{_DASH})"
    r"|(?P<open>\()|(?P<close>\))",
    re.IGNORECASE,
)

#: "does not, under any circumstance, allow": an aside right after the negator
#: (or after "is"/"è") is skipped.
_ASIDE_RE = re.compile(
    rf"\s*(?:(?:is|are|è|sono|dapat|bisa)\s*)?(?:(?P<comma>,)|(?P<open>\()|(?P<dash>{_DASH}))",
    re.IGNORECASE,
)
_CLOSER = {"comma": re.compile(r",(?!\d)"), "open": re.compile(r"\)"), "dash": _DASH_RE}
#: A negator opened by a comma and followed by a second comma is itself an aside:
#: "BSI, not Mandiri, qualifies as a state-owned bank" asserts that BSI qualifies.
_COMMA_BEFORE_RE = re.compile(r",\s{0,4}$")
#: "assume, as many agents do, that approval is guaranteed" and "not true that A
#: and that B": a "that" clause stays inside the denial, whatever opens it.
_THAT_RE = re.compile(r"(?:,|\b(?:and|e|dan))\s*(?:that|che|bahwa)(?![\w'’])", re.IGNORECASE)

#: A segment carrying one of these is a clause, not a list item or an aside. A
#: participle ("guaranteed") counts only after another word: "not immediate,
#: automatic, guaranteed" is a list.
_CLAUSE_RE = re.compile(
    r"^\s*(?:(?:also|then|so)\s+)?(?:it|you|we|they|tu|noi|loro|Anda|kami)(?!\w)"
    r"|(?<!\w)(?:is|are|has|can|may|will|does|allows|permits|authori[sz]es|entitles|covers|guarantees"
    r"|qualifies|counts|works"
    r"|è|e['’]|sono|ha|può|puoi|permette|consente|autorizza|abilita|copre|garantisce|vale|conta|va"
    r"|adalah|bisa|dapat|boleh|akan|memungkinkan|mengizinkan|membolehkan|memperbolehkan|menjamin"
    r"|memenuhi)(?!\w)"
    r"|(?<=\w\s)(?:guaranteed|garantit[oaie]|dijamin|terjamin|ditanggung|diterima|setara)(?!\w)",
    re.IGNORECASE,
)
#: What may sit between a comma and a claim that starts right after it.
_LEAD_RE = re.compile(r"\s*(?:(?:just|only|now|solo|ora|hanya|sekarang)\s+)*", re.IGNORECASE)
_INFINITIVE_RE = re.compile(r"\s*\w+(?:[aei]re|r(?:l[oaie]|ne|si|ci|vi))\b", re.IGNORECASE)
#: The two money patterns match a figure's prefix; "USD 1,500,000" is not "USD 1,500".
_WORK_ID = "e33_permits_local_work"
_FIGURE_IDS = frozenset({"e33f_superseded_income_usd1500", "idr_2m_fee_error"})
#: The number goes on after the match: a digit, or a separator and a digit. A
#: decimal part of zeros that ends it is still the same figure ("USD 1,500.00").
_FIGURE_GOES_ON_RE = re.compile(r"(?![.,]0{1,2}(?![.,]?\d))[.,]?\d")
#: The permission verb of the work claim; the last one in the match is its predicate.
_PERMISSION_VERB_RE = re.compile(
    r"\b(?:allows?|permits?|authoriz\w*|entitle\w*|permett\w+|consent\w+|autorizz\w+|abilit\w+"
    r"|memungkinkan|mengizinkan|membolehkan|memperbolehkan)\b",
    re.IGNORECASE,
)
_MARKS = str.maketrans("*_", "  ")  # "**not**": markdown marks never count

#: How far back a negator may sit and still be read as negating this claim.
#: Deliberately short. A wider window suppresses more false positives but buys
#: it with FALSE NEGATIVES, and the two are not symmetric here: a false
#: positive parks a correct answer for a human to glance at, while a false
#: negative sends a forbidden claim to a client. When in doubt, flag.
_NEGATION_WINDOW = 40
#: How far past the claim a clause is read. Every scan is bounded, so a 200 kB
#: line of clauses costs the same per claim as a short one.
_CLAUSE_SPAN = 200


def _opens_clause(text, sep, claim, modal, sentence_end):
    """True if the text after ``sep`` is a clause of its own, not a list item."""
    first = sep.end()
    limit = min(sentence_end, first + _CLAUSE_SPAN)
    nxt = _SEPARATOR_RE.search(text, first, limit)
    segment = text[first : nxt.start() if nxt else limit]
    if _CLAUSE_RE.search(segment):
        return True
    if sep.lastgroup == "comma":
        # "not USD 3,000, just USD 1,500", unless more items follow: "not USD 1,000, USD 1,500 or ..."
        listed = nxt and nxt.lastgroup == "alt" and nxt.start() >= claim.end()
        return (
            not modal
            and not listed
            and claim.start() >= first
            and bool(_LEAD_RE.fullmatch(text, first, claim.start()))
        )
    # "cannot split AND place it": one modal over bare verbs (IT: infinitives)
    return sep.lastgroup == "and" and not (modal or _INFINITIVE_RE.match(segment))


def _governs(text, negator, claim, target, sentence_end, modal):
    """True if ``negator`` reaches ``target`` without a clause boundary between."""
    pos = negator.end()
    if _SCOPE_LIMITER_RE.match(text, pos):
        return False
    # A contrast or a sentence boundary counts even inside an aside, up to the end of
    # the claim for a contrast: "Officially you cannot, but in practice, any bank works".
    if _CONTRAST_RE.search(text, pos, claim.end()) or _SENTENCE_BOUNDARY_RE.search(
        text, pos, target
    ):
        return False
    aside = _ASIDE_RE.match(text, pos, target)
    if aside:
        closer = _CLOSER[aside.lastgroup].search(text, aside.end(), target)
        if not closer:
            return False
        pos = closer.end()
    if _COMMA_BEFORE_RE.search(text, max(0, negator.start() - 8), negator.start()) and (
        _CLOSER["comma"].search(text, pos, claim.end())
    ):
        return False
    if _SUBORDINATOR_RE.search(text, pos, target):
        return False
    that = _THAT_RE.search(text, pos, target)
    if that and (
        modal
        or that.group()[0] != ","
        or not any(map(_CLAUSE_RE.search, text[pos : that.start()].split(",")))
    ):
        pos = that.end()  # the denial goes on, unless a clause of its own came first
    while sep := _SEPARATOR_RE.search(text, pos, target):
        kind, pos = sep.lastgroup, sep.end()
        if kind == "alt":
            continue
        if kind == "close":
            return False  # the negator sits inside a parenthesis that ends here
        if kind in ("dash", "open"):
            closer = _CLOSER[kind].search(text, pos, target)
            if closer:
                pos = closer.end()
                continue
            if kind == "dash":
                if _ALT_RE.match(text, pos):
                    continue
                return False
        if _opens_clause(text, sep, claim, modal, sentence_end):
            return False
    return True


def _is_negated(text: str, match: re.Match[str], by_verb: bool = False) -> bool:
    """True if a negator GOVERNS the claim spanning ``match``.

    Presence is not government. A negator silences a claim only if it reaches
    the claim's PREDICATE (the last permission verb in the match for the work
    claim only, else the end of the match) in the same sentence and within
    ``_NEGATION_WINDOW``, with none of these between them:

    - "not only", a subordinator, a sentence boundary; a contrast word, up to
      the end of the match (even past the verb: "not only A, but also B");
    - a spaced dash, or a ``)`` that closes an aside holding the negator;
    - a comma that opens a clause (``_opens_clause``), a ", not X," aside before the
      verb, or "and" unless one
      negated modal covers both verbs; "or" and "nor" never stop it.

    An aside right after the negator, a closed ``( )`` or dash pair, and an
    idiom ("it does not matter if you split") are skipped. The text is read
    with markdown marks blanked, and every scan is bounded.

    Accepted false positives (the guard flags when in doubt): a match that runs
    into a second, true clause ("BSI has not been confirmed, so you should use a
    state-owned bank"); "not been confirmed by X and Y as equivalent"; a last list
    item after "do not"
    ("not USD 1,000, USD 2,000 or USD 1,500"); a "because" clause that reports a
    claim; a denial farther than ``_NEGATION_WINDOW``. Accepted misses: a comma
    splice whose verb is outside ``_CLAUSE_RE`` or absent ("..., with any bank
    accepted"); "whether or not you may split" stays suppressed.
    """
    start, end = match.span()
    window_start = max(0, start - _NEGATION_WINDOW)
    sentence_start = window_start
    for boundary in _SENTENCE_BOUNDARY_RE.finditer(text, window_start, start):
        sentence_start = boundary.end()
    limit = min(len(text), end + _CLAUSE_SPAN)
    nxt = _SENTENCE_BOUNDARY_RE.search(text, end, limit)
    sentence_end = nxt.start() if nxt else limit
    verbs = list(_PERMISSION_VERB_RE.finditer(text, start, end)) if by_verb else []
    predicate = verbs[-1].end() if verbs else end
    # a modal or idiom may begin a few characters before the window: "is not possible to"
    spans_from = max(0, sentence_start - 16)
    idioms = [m.span() for m in _IDIOM_RE.finditer(text, spans_from, end)]
    modals = [m.span() for m in _MODAL_NEGATION_RE.finditer(text, spans_from, end)]
    for negator in _NEGATOR_RE.finditer(text, sentence_start, end):
        at = negator.start()
        if any(a <= at < b for a, b in idioms):
            continue
        target = predicate if at < predicate else end
        modal = any(a <= at < b for a, b in modals)
        if _governs(text, negator, match, target, sentence_end, modal):
            return True
    return False


def check_e33_claims(text: str) -> list[ClaimViolation]:
    """Flag registry-forbidden E33 claims in ``text``.

    Deterministic regex scan, no I/O. Patterns that require E33 context are
    skipped when the text does not mention the E33 / Second Home vertical.
    """
    if not text:
        return []
    has_context = bool(_E33_CONTEXT_RE.search(text))
    plain = text.translate(_MARKS)
    violations: list[ClaimViolation] = []
    for pattern in E33_FORBIDDEN_PATTERNS:
        if pattern.requires_e33_context and not has_context:
            continue
        for match in pattern.regex.finditer(text):
            if pattern.pattern_id in _FIGURE_IDS and _FIGURE_GOES_ON_RE.match(text, match.end()):
                continue
            if _is_negated(plain, match, pattern.pattern_id == _WORK_ID):
                continue
            violations.append(
                ClaimViolation(
                    pattern_id=pattern.pattern_id,
                    description=pattern.description,
                    matched_text=match.group(0),
                    start=match.start(),
                    end=match.end(),
                    registry_ref=pattern.registry_ref,
                )
            )
    return violations


@dataclass(frozen=True)
class GuardOutcome:
    """Result of a guard pass: the (possibly note-appended) text plus the raw
    violations, so a caller can decide on enforcement beyond the note-append
    (e.g. routing to abstain). Plain dataclass of stdlib types only — see
    module docstring on why ``CoreResult`` is never imported here.
    """

    answer: str
    violations: tuple[ClaimViolation, ...]

    @property
    def has_violation(self) -> bool:
        return bool(self.violations)


def guard_e33_answer_detailed(answer: str) -> GuardOutcome:
    """Scan, log, and append the fallback note — same contract as
    ``guard_e33_answer`` — but also return the violations found, so the
    caller can additionally enforce (e.g. set ``CoreResult.abstain``).

    Non-blocking by contract: never raises, never rewrites or removes any of
    the model's original text (only appends). Returns the original answer
    unchanged (and an empty violations tuple) when nothing is flagged.
    """
    try:
        violations = check_e33_claims(answer)
    except Exception:  # pragma: no cover - defensive; guard must never break the hot path
        logger.exception("[E33Guard] check failed — returning answer unguarded")
        return GuardOutcome(answer=answer, violations=())
    if not violations:
        return GuardOutcome(answer=answer, violations=())
    logger.warning(
        "[E33Guard] %d forbidden E33 claim(s) in generated answer: %s",
        len(violations),
        [(v.pattern_id, v.matched_text[:80]) for v in violations],
    )
    guarded = answer.rstrip() + "\n\n" + E33_SAFE_FALLBACK_NOTE
    return GuardOutcome(answer=guarded, violations=tuple(violations))


def guard_e33_answer(answer: str) -> str:
    """Log E33 forbidden-claim violations and append a safe fallback note.

    Non-blocking by contract: never raises, never rewrites or suppresses the
    answer. Returns the original answer unchanged when no violation is found.

    Text-only backward-compat wrapper around ``guard_e33_answer_detailed`` —
    kept because it is the smallest possible surface for a caller that only
    cares about the guarded text, not the violation enforcement decision.
    """
    return guard_e33_answer_detailed(answer).answer


#: Reason code written to ``CoreResult.abstain_reason`` when the enforcement
#: kill-switch is armed and a violation fires. Kept alongside the pattern
#: registry (single source of truth) rather than in orchestrator_core.py.
E33_ABSTAIN_REASON = "e33_forbidden_claim"


def apply_guard_enforcement(
    *,
    has_violation: bool,
    enforce: bool,
    existing_abstain_reason: str | None,
) -> str | None:
    """Pure enforcement decision — no I/O, no CoreResult import.

    Returns the ``abstain_reason`` string the caller should write (combined
    with any pre-existing reason, e.g. a low evidence-score abstain that
    already fired upstream) when the answer should ALSO be routed to
    abstain/HUMAN_REVIEW, or ``None`` when nothing should change.

    Kept separate from ``guard_e33_answer_detailed`` so the decision itself
    is trivially unit-testable without constructing a ``CoreResult`` or an
    ``AgentState`` — see ``test_e33_claim_guard.py::TestApplyGuardEnforcement``.
    """
    if not (has_violation and enforce):
        return None
    if existing_abstain_reason:
        return f"{existing_abstain_reason}+{E33_ABSTAIN_REASON}"
    return E33_ABSTAIN_REASON
