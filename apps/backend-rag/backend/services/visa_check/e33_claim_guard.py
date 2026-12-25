"""E33 Second Home — runtime forbidden-claim guard.

Single source of pattern truth for claims that MUST NOT appear in generated
answers about the E33 Second Home visa vertical. Patterns are derived from
the E33 fact registry (``research/secondhome/e33-fact-registry.json`` v1.0.0,
branch ``backend-rag-e33-fact-registry`` pending merge): facts whose notes
say FORBIDDEN (BSI sharia equivalence, split deposits, ITAP-after-3-years)
plus the legacy error list (``USD 1,500/month`` superseded figure, ``IDR
2,000,000`` 1000x fee error, "LPS fully covers the deposit", "approval
guaranteed", "automatic KITAP", "E33 permits work" without its condition, any-bank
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
from bisect import bisect_left
from dataclasses import dataclass, field

from backend.services.visa_check.e33_article_guard import (
    _SECOND_HOME_DURATION_RE,
    deciding_name,
)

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
        "E33 work claim without Immigration's condition: report it to the office that issued the permit",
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
    r"|ma|bensì|bensi|invece|anzi|piuttosto"
    r"|melainkan|tetapi|tapi|namun|justru)\b",
    re.IGNORECASE,
)

#: "not ONLY X" scopes the negation to the quantifier, never to the predicate:
#: "E33 does not only allow residence, it also allows you to work" asserts the
#: forbidden claim. Same for "approval is not merely likely; it is guaranteed".
_SCOPE_LIMITER_RE = re.compile(
    r"\W*\b(?:only|just|merely|simply"
    r"|solo|soltanto|solamente|semplicemente"
    r"|hanya|sekadar|sekedar|semata)\b",
    re.IGNORECASE,
)

#: A negator fenced inside a comma-delimited aside governs the aside, not the
#: predicate: "BSI, not Mandiri, qualifies as a state-owned bank" ASSERTS that
#: BSI qualifies. The closing comma must fall before the claim ends, which is
#: what separates the aside from an ordinary "not X, only Y" correction.
_PARENTHETICAL_OPEN_RE = re.compile(r",\s*$")

#: How far back a negator may sit and still be read as negating this claim.
#: Deliberately short. A wider window suppresses more false positives but buys
#: it with FALSE NEGATIVES, and the two are not symmetric here: a false
#: positive parks a correct answer for a human to glance at, while a false
#: negative sends a forbidden claim to a client. When in doubt, flag.
_NEGATION_WINDOW = 40


#: A subordinate clause is a clause of its own: "not expensive BECAUSE it allows
#: you to work" asserts the second half. "so"/"as" only count before a pronoun
#: ("so it allows"): "as many agents do" is not one. "jadi" is "become" before
#: KITAP ("tidak bisa jadi KITAP"). "quindi" is absent on purpose: "non permette
#: quindi di lavorare" is a true denial.
_SUBORDINATOR_RE = re.compile(
    r"\b(?:because|while|(?:so|as)\s+(?:it|approval)|dato\s+che|in\s+quanto|mentre|perch[eé]"
    r"|karena|sehingga|jadi(?!\s+(?:KITAP|ITAP|bank)))(?!\w)",
    re.IGNORECASE,
)

#: The negator negates a worry, not the claim: "it does not matter if you split it".
_IDIOM_RE = re.compile(
    r"\bwhy\s+not\b|\b(?:if|kalau)\s+(?:not|tidak)(?=,)"
    r"|\b(?:not|don['’]t|doesn['’]t)\s+(?:a\s+problem|matter|hesitate|forget)\b"
    r"|\bnon\s+(?:è\s+un\s+problema|importa|esitare|c['’]è\s+(?:nessun\s+)?problema\s+(?:a|se))\b|\bnessun\s+problema\b"
    r"|\btidak\s+(?:masalah|ada\s+masalah)\b|\bjangan\s+ragu\b",
    re.IGNORECASE,
)

#: ONE negated modal governs a list of bare verbs: "you cannot split it AND place it".
#: "do not" and "jangan" are absent: they would silence "do not need X and split".
_MODAL_NEGATION_RE = re.compile(
    r"\b(?:cannot|can['’]t|(?:may|does)\s+(?:not|never)|(?:is|are)\s+not\s+(?:allowed|possible)\s+to"
    r"|non\s+(?:è\s+(?:possibile|consentito)|puoi|si\s+può|possono)"
    r"|(?:tidak|belum)\s+(?:bisa|boleh|diizinkan|diperbolehkan))\b",
    re.IGNORECASE,
)

#: Words that join list items, never ending a negation: "not automatic or guaranteed".
_ALT = r"(?:and/or|e/o|dan/atau|or|nor|né|o|atau)(?![\w'’])"
#: A spaced dash, but not the range in "5 - 10 years".
_DASH = r"(?<!\d)\s[—–-]\s(?!\d)|—"
_DASH_RE = re.compile(_DASH)
_ALT_RE = re.compile(r"\s?" + _ALT, re.IGNORECASE)  # "never automatic — or guaranteed"

#: What may separate two clauses. None starts with an unbounded `\s*` (linear time).
_SEPARATOR_RE = re.compile(
    rf"(?P<alt>,?\s?\b{_ALT})"
    r"|(?P<and>,?\s?\b(?:and|ed?|dan)(?![\w'’]))"
    r"|(?P<comma>,(?!\d))"
    rf"|(?P<dash>{_DASH})"
    r"|(?P<open>\()|(?P<close>\))",
    re.IGNORECASE,
)

#: "does not, under any circumstance, allow": an aside right after the negator is skipped.
_ASIDE_RE = re.compile(
    r"\s*(?:(?P<comma>,)|(?P<open>\())",
)
_CLOSER = {"comma": re.compile(","), "open": re.compile(r"\)"), "dash": _DASH_RE}
#: "assume, as many agents do, that approval is guaranteed": a "that" clause stays denied.
_THAT_RE = re.compile(r"(?:,|\b(?:and|e|dan))\s*(?:that|che|bahwa)(?![\w'’])", re.IGNORECASE)

#: A segment carrying one of these is a clause, not a list item. A participle counts
#: only after another word: "not immediate, automatic, guaranteed" is a list.
_CLAUSE_RE = re.compile(
    r"^\s*(?:it|you)(?!\w)"
    r"|(?<!\w)(?:is|can|allows|authori[sz]es|counts|qualifies|covers|works"
    r"|è|e['’]|può|permette|autorizza|abilita|conta|vale|copre|va"
    r"|adalah|bisa|memungkinkan|membolehkan|memenuhi|menjamin)(?!\w)"
    r"|(?<=\w\s)(?:guaranteed|garantit[oaie]|dijamin|diterima|setara)(?!\w)",
    re.IGNORECASE,
)
_LEAD_RE = re.compile(r"\s*(?:(?:just|only|now|ora)\s+)*", re.IGNORECASE)
_INFINITIVE_RE = re.compile(r"\s*\w+(?:[aei]re|rl[oaie])\b", re.IGNORECASE)
_MARKS = str.maketrans("*_", "  ")  # "**not**": markdown marks never count
#: The last permission verb in a work match is its predicate.
_PERMISSION_VERB_RE = re.compile(
    r"\b(?:allows?|permits?|authoriz\w*|entitle\w*|permett\w+|consent\w+|autorizz\w+|abilit\w+"
    r"|memungkinkan|mengizinkan|membolehkan|memperbolehkan)\b",
    re.IGNORECASE,
)
_WORK_ID = "e33_permits_local_work"
_WORK = (
    r"(?:work|be\s+employed|take\s+(?:up\s+)?a\s+job|bekerja|kerja|lavorare)\b"
    # "work with us on your E33 file", "work out which route": nobody's job.
    r"(?!\s+(?:with\s+(?:us|you|our|(?:an?|the)\s+(?:E2|work))|together|out\b|as\s+your|con\s+(?:noi|voi|te)\b|insieme"
    r"|sama\b|dengan\s+(?:kami|KITAS)|on\s+(?:your|the|our)\s+(?:E33\s+)?(?:file|documents?|application|paper\w*|forms?|case)))"
)
_CAN = (
    r"(?:(?:can|may|could|will)(?:\s+(?:also|then|still|just|\w+ly))?|(?:free|able|allowed|permitted|entitled|(?<!no\s)right)"
    r"\s+to(?:\s+\w+ly)?|lets?\s+(?:you|holders)|(?:puoi|pu(?:ò|o')|potete|possono|potrai|potrà|potrete)(?:\s+(?:anche|pure"
    r"|\w+mente))?|(?<!nessun\s)diritto\s+(?:di|a)|(?:bisa|dapat|boleh|berhak|diperbolehkan|diizinkan)(?:\s+(?:juga|langsung))?)"
)
#: "You can work on the E33": the claim without a permission verb, which the `_p` entry does not read.
#: It stays out of the entries because the site's test reads those without the condition below.
_CAN_WORK_RE = re.compile(
    rf"{_E33_NAME}[^.\n]{{0,60}}\b{_CAN}\s+{_WORK}"
    rf"|{_E33_NAME}[^.\n]{{0,40}}\b(?:includes?|comes?\s+with|gives?|grants?)\s+(?:work\s+rights|permission\s+to\s+work)\b"
    rf"|\b{_CAN}\s+{_WORK}[^.\n]{{0,40}}\b(?:on|with|under|con|dengan)\s+[^.\n]{{0,20}}{_E33_NAME}"
    rf"|\bwork\s+is\s+(?:permitted|allowed)\s+(?:on|with|under)\s+[^.\n]{{0,20}}{_E33_NAME}",
    re.IGNORECASE,
)
#: Immigration lets the holder of an E33 or an E33E work, study or do something else "dengan melakukan pelaporan rangkap
#: kegiatan ke kantor imigrasi yang menerbitkan izin tinggal" (imigrasi.go.id, read on 2026-12-25; the pages of the E33F and
#: the E33G do not say it). A work claim is let through only when its own sentence carries that report, and nothing more.
_REPORT_RE = re.compile(
    r"\b(?:report(?:s|ed|ing)?|segnal\w+|(?:me)?lapor\w*|pelaporan)\b", re.IGNORECASE
)
_OFFICE_RE = re.compile(
    r"\bimmigration\s+office\s+(?:that|which)\s+(?:issued|granted)\b|\bissuing\s+immigration\s+office\b"
    r"|\bufficio\s+(?:immigrazione|dell['’]immigrazione)\s+che\s+(?:\w+\s+)?ha\s+(?:rilasciato|emesso)\b"
    r"|\bkantor\s+imigrasi\s+yang\s+(?:menerbitkan|mengeluarkan)\b",
    re.IGNORECASE,
)
#: What the page does not say, or what makes the report optional: an employer, a work permit, "you can report it later".
_BEYOND_REPORT_RE = re.compile(
    r"\b(?:employ\w*|compan\w+|firms?|business\w*|clients?|customers?|jobs?|hired|director|teacher|hotel|staff|freelanc\w*"
    r"|salar\w+|PT|RPTKA|IMTA|work(?:ing)?\s+(?:permits?|KITAS)|any(?!\s+(?:additional|other)\s+activit)|unless|even|optional\w*"
    r"|(?:without|senza|tanpa)\s+(?:\w+\s+)?(?:report|segnal|(?:me|pe)?lapor)\w*"
    r"|later|afterwards|(?:can|may|could|should|might)\s+(?:\w+\s+)?report"
    r"|datore|datori|aziend\w+|societ\w+|impres\w+|clienti|dipendent\w+|direttore|assunt\w+|permesso\s+di\s+lavoro|qualsiasi"
    r"|qualunque|anche\s+se|(?:puoi|potete)\s+(?:\w+\s+)?segnalar\w+"
    r"|perusahaan|majikan|pemberi\s+kerja|usaha|klien|karyawan|pegawai|direktur|izin\s+kerja|KITAS\s+kerja|apa\s+pun|apa\s+saja"
    r"|nanti|(?:bisa|boleh)\s+(?:(?!bekerja)\w+\s+)?(?:me)?lapor\w*|(?:1|one|un|uno|satu)[\s-]+(?:year|anno|tahun))\b",
    re.IGNORECASE,
)
#: The same, said right after: the next sentence takes the condition back or gives it to the two permits that do not have it.
_TAKEN_BACK_RE = re.compile(
    r"\b(?:(?:no|without\s+an?)\s+(?:separate\s+|other\s+)?work\s+permit|work\s+permit\s+is\s+(?:not|never|replaced)"
    r"|(?:senza|non\s+(?:serve|occorre))\s+(?:(?:il|un|alcun)\s+)?permesso\s+di\s+lavoro"
    r"|(?:tanpa|tidak\s+(?:perlu|memerlukan|butuh))\s+izin\s+kerja"
    r"|any\s+(?:Indonesian\s+|local\s+)?(?:employer|company)|qualsiasi\s+(?:datore|azienda)|perusahaan\s+mana\s+pun"
    r"|(?:also\s+applies|same\s+(?:goes|applies)|vale\s+anche|stesso\s+vale|berlaku\s+juga|juga\s+berlaku)[^.\n]{0,40}\bE33[FG])\b",
    re.IGNORECASE,
)
_A_NO_RE = re.compile(rf"{_NEGATOR_RE.pattern}|\bno\b", re.IGNORECASE)
_E33_CODE_RE = re.compile(r"\bE33([A-Z]?)\b", re.IGNORECASE)
#: The E33G is for work done for an employer abroad: an Indonesian employer, or the report that its page does not name, makes
#: its "you can work" a claim to stop.
_LOCAL_EMPLOYER_RE = re.compile(
    r"\b(?:indonesian[aeio]?|local[ei]?|lokal|(?:perusahaan|klien|pemberi\s+kerja)\s+(?:di\s+)?Indonesia)\b",
    re.IGNORECASE,
)
#: The first-grant range is read by ONE rule shared with the article guard
#: (``e33_article_guard``): the `_p` regex above stays the English fast path, and
#: ``check_e33_claims`` adds every other wording of 5-10 years (en, it, id, fr, ru)
#: whose ``deciding_name`` is an E33 name, under the same pattern id. A range whose
#: deciding name is a true one (Golden Visa, E33A-C, E28B-G) or that is not a grant
#: (a ban, a passport, "in total") is silent, even for the `_p` regex.
_FIRST_GRANT_ID = "second_home_first_grant_5_10_years"
#: How far past the claim a clause is read: every scan is bounded.
_CLAUSE_SPAN = 200


def _covers(regex, text, at, end):
    """True if a match of ``regex`` spans the negator at ``at``."""
    return any(m.start() <= at < m.end() for m in regex.finditer(text, max(0, at - 16), end))


def _opens_clause(text, sep, start, end, modal, sentence_end):
    """True if the text after ``sep`` is a clause of its own, not a list item."""
    first = sep.end()
    limit = min(sentence_end, first + _CLAUSE_SPAN)
    nxt = _SEPARATOR_RE.search(text, first, limit)
    segment = text[first : nxt.start() if nxt else limit]
    if _CLAUSE_RE.search(segment):
        return True
    if sep.lastgroup == "comma":
        # "not USD 3,000, just USD 1,500", unless more items follow: "not USD 1,000, USD 1,500 or ..."
        listed = nxt and nxt.lastgroup == "alt" and nxt.start() >= end
        return (
            not modal
            and not listed
            and start >= first
            and bool(_LEAD_RE.fullmatch(text, first, start))
        )
    # "cannot split AND place it": one modal over bare verbs (IT: infinitives)
    return sep.lastgroup == "and" and not (modal or _INFINITIVE_RE.match(segment))


def _clause_ends_before(text, negator, start, end, by_verb):
    """True if a clause of its own starts between ``negator`` and its claim.

    ``text`` has its markdown marks blanked.
    """
    at, pos = negator.start(), negator.end()
    if _covers(_IDIOM_RE, text, at, end):
        return True
    modal = _covers(_MODAL_NEGATION_RE, text, at, end)
    limit = min(len(text), end + _CLAUSE_SPAN)
    after = _SENTENCE_BOUNDARY_RE.search(text, end, limit)
    sentence_end = after.start() if after else limit
    verbs = list(_PERMISSION_VERB_RE.finditer(text, start, end)) if by_verb else []
    target = verbs[-1].end() if verbs and at < verbs[-1].end() else end
    aside = _ASIDE_RE.match(text, pos, target)
    closer = _CLOSER[aside.lastgroup].search(text, aside.end(), target) if aside else None
    pos = closer.end() if closer else pos
    if _SUBORDINATOR_RE.search(text, pos, target):
        return True
    that = _THAT_RE.search(text, pos, target)
    if that and (
        that.group()[0] != ","
        or not any(map(_CLAUSE_RE.search, text[pos : that.start()].split(",")))
    ):
        pos = that.end()  # the denial goes on, unless a clause of its own came first
    while sep := _SEPARATOR_RE.search(text, pos, target):
        kind, pos = sep.lastgroup, sep.end()
        if kind == "alt":
            continue
        if kind == "close":
            return True  # the negator sits inside a parenthesis that ends here
        if kind in ("dash", "open"):
            closer = _CLOSER[kind].search(text, pos, target)
            if closer:
                pos = closer.end()
                continue
            if kind == "dash":
                if _ALT_RE.match(text, pos):
                    continue
                return True
        if _opens_clause(text, sep, start, end, modal, sentence_end):
            return True
    return False


def _is_negated(
    text: str, match_start: int, match_end: int, plain: str | None = None, by_verb: bool = False
) -> bool:
    """True if a negator GOVERNS the claim spanning ``match_start:match_end``.

    Presence is not government. The previous version answered "is there a
    negator nearby", which a contrast clause turns into a silencer: an
    adversarial matrix of 29 sentences that each state a forbidden claim after
    negating something else was suppressed 27 times. Four tests now stand
    between a negator and a suppression:

    1. it must lie in the same sentence (``_SENTENCE_BOUNDARY_RE``, which knows
       a thousands separator from a full stop) and within ``_NEGATION_WINDOW``;
    2. no contrast marker may sit between it and the claim — "not X **but** Y"
       asserts Y;
    3. it must not be a scope limiter — "not **only** X" asserts X;
    4. no clause of its own may open before the claim (``_clause_ends_before``).

    The span searched runs to ``match_end``, not ``match_start``: several
    patterns swallow the negator themselves ("KITAP is not automatic after 3
    years" matches from "KITAP"), and those ARE correct cautionary sentences.
    Rules 2 and 3 are what keep that span from becoming a loophole — they are
    applied to the text between the negator and the end of the claim, so a
    contrast inside the match disqualifies the negator exactly as one before it
    does.

    Rule 4 only ever ADDS flags to those rules 1-3 give: a true sentence they flag stays
    flagged ("approval is not, however, guaranteed"; "USD 3,000, not USD 1,500"). It reads
    the work claim up to its permission verb, the others to the end of the match.
    Accepted false positives (the guard flags when in doubt): a match that runs into a
    second, true clause ("BSI has not been confirmed, so you should use a state-owned
    bank"); "not confirmed by X and Y as equivalent"; a last list item after "do not"; a
    "because" clause that reports a claim; a denial farther than ``_NEGATION_WINDOW``.
    Accepted misses: a comma splice whose verb is outside ``_CLAUSE_RE`` or absent.
    """
    window_start = max(0, match_start - _NEGATION_WINDOW)
    sentence_start = window_start
    for boundary in _SENTENCE_BOUNDARY_RE.finditer(text, window_start, match_start):
        sentence_start = boundary.end()

    for negator in _NEGATOR_RE.finditer(text, sentence_start, match_end):
        tail_start = negator.end()
        if _SCOPE_LIMITER_RE.match(text, tail_start):
            continue  # "not only" — the predicate is asserted, not denied
        if _CONTRAST_RE.search(text, tail_start, match_end):
            continue  # "not X but Y" — this negator governs X, not the claim
        if (
            _PARENTHETICAL_OPEN_RE.search(text, sentence_start, negator.start())
            and text.find(",", tail_start, match_end) != -1
        ):
            continue  # ", not X," — an aside; the predicate is still asserted
        if _SENTENCE_BOUNDARY_RE.search(text, tail_start, match_end):
            # The negator sits INSIDE a match that swallowed a sentence break:
            # "LPS does not cover a fraction; it fully covers the deposit."
            # Government stops at the break, so it does not reach the claim.
            continue
        if _clause_ends_before(plain or text, negator, match_start, match_end, by_verb):
            continue  # a clause of its own opens between the negator and the claim
        return True
    return False


def _sentence(text: str, start: int, end: int) -> tuple[int, int]:
    """Bounds of the sentence around a claim, at most ``_CLAUSE_SPAN`` away on each side."""
    first = max(0, start - _CLAUSE_SPAN)
    for boundary in _SENTENCE_BOUNDARY_RE.finditer(text, first, start):
        first = boundary.end()
    after = _SENTENCE_BOUNDARY_RE.search(text, end, end + _CLAUSE_SPAN)
    return first, after.start() if after else min(len(text), end + _CLAUSE_SPAN)


def _e33_letters(text: str, first: int, last: int) -> set[str]:
    """Letters of the E33 codes the sentence is about; without one, the last code named before it, unless in a denial."""
    letters = {code.upper() for code in _E33_CODE_RE.findall(text, first, last)}
    if letters or not (before := list(_E33_CODE_RE.finditer(text, 0, first))):
        return letters
    if _A_NO_RE.search(text, *_sentence(text, *before[-1].span())):
        return set()
    return {before[-1].group(1).upper()}


def _is_remote_work(text: str, start: int, end: int) -> bool:
    """True if a bare "you can work" speaks of the E33G alone, of no Indonesian employer and of no report."""
    first, last = _sentence(text, start, end)
    local = _LOCAL_EMPLOYER_RE.search(text, first, last) and not _NEGATOR_RE.search(
        text, first, last
    )
    if local or _OFFICE_RE.search(text, first, last):
        return False
    return _e33_letters(text, first, last) == {"G"}


def _carries_the_report(text: str, start: int, end: int) -> bool:
    """True if the sentence around a work claim is the one Immigration writes for the E33 and the E33E."""
    first, last = _sentence(text, start, end)
    if _e33_letters(text, first, last) - {"", "E"}:
        return False
    if _NEGATOR_RE.search(text, first, last) or _BEYOND_REPORT_RE.search(text, first, last):
        return False
    if _TAKEN_BACK_RE.search(text, first, last + _CLAUSE_SPAN):
        return False
    return bool(_REPORT_RE.search(text, first, last) and _OFFICE_RE.search(text, first, last))


#: The money patterns match a figure's prefix: "USD 1,500,000" is not "USD 1,500".
_FIGURE_IDS = frozenset({"e33f_superseded_income_usd1500", "idr_2m_fee_error"})
#: The number goes on: a digit, or a separator and a digit; ".00" ends it ("USD 1,500.00").
_FIGURE_GOES_ON_RE = re.compile(r"(?![.,]0{1,2}(?![.,]?\d))[.,]?\d")


def check_e33_claims(text: str) -> list[ClaimViolation]:
    """Flag registry-forbidden E33 claims in ``text``.

    Deterministic regex scan, no I/O. Patterns that require E33 context are
    skipped when the text does not mention the E33 / Second Home vertical.

    The first-grant "5-10 years" claim is also read by the range rule shared with
    the article guard (all five site languages, words and signs), judged by the
    nearest name; limits are listed in ``e33_article_guard``. Reported once per range.
    """
    if not text:
        return []
    has_context = bool(_E33_CONTEXT_RE.search(text))
    plain = text.translate(_MARKS)
    violations: list[ClaimViolation] = []
    for pattern in E33_FORBIDDEN_PATTERNS:
        if pattern.requires_e33_context and not has_context:
            continue
        matches = list(pattern.regex.finditer(text))
        if pattern.pattern_id == _WORK_ID:
            matches += [
                bare
                for bare in _CAN_WORK_RE.finditer(plain)
                if all(bare.end() <= m.start() or m.end() <= bare.start() for m in matches)
                and not _is_remote_work(plain, bare.start(), bare.end())
            ]
        for match in matches:
            if pattern.pattern_id == _WORK_ID and _carries_the_report(
                plain, match.start(), match.end()
            ):
                continue
            if (
                pattern.pattern_id == _FIRST_GRANT_ID
                and deciding_name(text, match.start(), match.end(), keep_old="any") == "cleared"
            ):
                continue
            if pattern.pattern_id in _FIGURE_IDS and _FIGURE_GOES_ON_RE.match(text, match.end()):
                continue
            if _is_negated(text, match.start(), match.end(), plain, pattern.pattern_id == _WORK_ID):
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
    # The shared range rule needs no context gate: its deciding name IS the context.
    first_grant = next(p for p in E33_FORBIDDEN_PATTERNS if p.pattern_id == _FIRST_GRANT_ID)
    taken = [(v.start, v.end) for v in violations if v.pattern_id == _FIRST_GRANT_ID]
    starts = [s for s, _ in taken]
    for match in _SECOND_HOME_DURATION_RE.finditer(text):
        i = (
            bisect_left(starts, match.end()) - 1
        )  # the last reported range that starts before this one ends
        if i >= 0 and taken[i][1] > match.start():
            continue  # already reported by the `_p` regex: no double report
        if deciding_name(text, match.start(), match.end(), keep_old="nearest") != "guilty":
            continue
        if _is_negated(text, match.start(), match.end(), plain, False):
            continue
        violations.append(
            ClaimViolation(
                pattern_id=first_grant.pattern_id,
                description=first_grant.description,
                matched_text=match.group(0),
                start=match.start(),
                end=match.end(),
                registry_ref=first_grant.registry_ref,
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
