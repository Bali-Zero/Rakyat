"""Dated public evidence for selected WhatsApp research topics.

These notes go through the same scoring, redaction, hash and support vote
as the other public chunks. They are never sent as replies.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, date, datetime
from typing import Any

from backend.core import score_provenance
from backend.services.rag.agentic.query_planner import QueryPlanner

COLLECTION = "wa_official_reference"
_CHECKED = date(2026, 12, 14)
_REVIEW_DAYS = 30

_EMPLOYER = (
    "Indonesia. Work KITAS, hiring company's documents for the labour approval step, "
    "where RPTKA approval is required. Permenaker 8/2021 arts. 6, 8–10. "
    "The employer applies through TKA Online. For temporary work under arts. 8–9 and "
    "the art. 10 route, the employer uploads its RPTKA request, an assignment letter or "
    "power of attorney from management, NIB and/or business licence, relevant company "
    "deed and approval, proof of mandatory employment reporting, employer domicile "
    "and draft employment contract or other agreement. "
    "An additional organisation chart is listed in art. 10 for work over six months "
    "or in a special economic zone. It is not in the art. 9 upload list. "
    "Approval is the outcome of the RPTKA step. The worker's own paperwork and "
    "the immigration filing are separate. Special cases and exemptions may differ. "
    "https://jdih.kemnaker.go.id/asset/data_puu/2021PERMEN8.pdf#page=9 "
    "Separately, if the E23 work visa applies, Immigration lists the sponsor's "
    "application and employer declaration and the labour ministry work "
    "authorisation among the visa documents. The sponsor needs an eVisa account. "
    "This does not establish eligibility for E23. "
    "https://www.imigrasi.go.id/wna/daftar-visa-indonesia/E23"
)
_INDIVIDUAL = (
    "Indonesia. Individual NPWP registration. DJP Coretaxpedia, Pendaftaran WP orang pribadi. "
    "Online registration is available at https://coretaxdjp.pajak.go.id/. "
    "The NIK activation procedure applies to individuals with a NIK. It uses active "
    "contact details and identity verification. DJP separately describes how a nonresident "
    "taxpayer requests digital access to Coretax. Access alone does not establish a new "
    "NPWP or tax residence. "
    "https://www.pajak.go.id/id/coretaxpedia/pendaftaran-wp-orang-pribadi "
    "https://www.pajak.go.id/id/coretaxpedia/akses-coretax-djp-bagi-subjek-pajak-luar-negeri"
)
_OWNERSHIP = (
    "Indonesia. PT PMA ownership. Perpres 10/2021 as amended by Perpres 49/2021, "
    "arts. 2 and 6, Annex III. BKPM describes a general minimum of two shareholders. "
    "For an activity open to full foreign ownership, two foreign shareholders can own "
    "a PT PMA without an Indonesian shareholder. Some activities are closed, reserved, "
    "subject to foreign shareholding limits or special permits. Check the actual activity, "
    "applicable KBLI and sector rules. A single KBLI can cover more than one activity. "
    "The company form alone "
    "does not establish eligibility. "
    "https://jdih-storage.bkpm.go.id/jdih/userfiles/Perpres_Nomor_49_Tahun_2021.pdf#page=3 "
    "https://newyork.bkpm.go.id/online-single-submission"
)


def _today() -> date:
    return datetime.now(UTC).date()


def _note(text: str) -> dict[str, Any] | None:
    if os.getenv("WA_PUBLIC_REFERENCES_ENABLED", "true").strip().lower() not in {"1", "true", "on"}:
        return None
    if os.getenv("CURATED_QA_INJECTION_ENABLED", "true").lower() not in {"true", "1", "yes"}:
        return None
    if not 0 <= (_today() - _CHECKED).days < _REVIEW_DAYS:
        return None
    hit = {
        "collection": COLLECTION,
        "text": f"Source checked {_CHECKED.isoformat()}. {text}",
        "score": 1.0,
    }
    score_provenance.stamp(hit, score_provenance.CURATED_SYNTHETIC)
    return hit


# A topic shift at the end of a long answer matters even though the model
# only sees a preview. Prior assistant content is a veto, never a source.
_SHIFT = re.compile(
    r"\b(?:passiamo|invece|instead|cambio argomento|move on to|switch to|beralih|ganti topik)\b",
    re.I,
)
_NEGATED = re.compile(r"\b(?:non|no|not|tidak|bukan)\b", re.I)
_WORK = re.compile(r"\b(?:kitas (?:di |per )?(?:lavoro|kerja|work)|(?:work|working) kitas)\b", re.I)
_DOCS = re.compile(r"\b(?:document[oi]|documents?|paperwork|checklist|dokumen\w*)\b", re.I)
_PARTY = re.compile(r"\b(?:sponsor|azienda|datore|employer|company|perusahaan|rptka)\b", re.I)
# Constrain only the extra note. Unknown terms leave the ordinary channel
# model and all its normal sources in charge. A party named in a question
# is not necessarily the supplier of the documents or the object of a rule.
_OTHER_ROUTE = re.compile(
    r"\b(?:invest\w*|family|famili\w*|famiglia\w*|keluarga|spouse|coniuge|pasangan|"
    r"pension\w*|pensiun\w*|retire\w*|remote\w*|remoto|abroad|overseas|estero|estera|"
    r"jarak\s+jauh|perusahaan\s+asing|luar\s+negeri|dari\s+rumah|a\s+distanza|da\s+casa|from\s+home|foreign\s+(?:employer|company)|nomad\w*|"
    r"kitap|pt\s+pma|kbli|npwp|e\d\d[a-z]?)\b",
    re.I,
)
_CORPORATE = re.compile(
    r"\b(?:company|business|corporate|aziend\w*|societ\w*|impresa|ditta|badan|perusahaan|pt)\b",
    re.I,
)
_REGISTRATION = re.compile(
    r"\b(?:registr\w*|otten\w*|ottengo|richied\w*|aprire|apply|get|new|daftar\w*|mendaftar\w*|buat)\b",
    re.I,
)
_TAX_OTHER = re.compile(
    r"\b(?:password|reset|akses|access\w*|login|deactivat\w*|cancel\w*|chiud\w*|cessazion\w*|"
    r"hapus\w*|lupa|perubahan|aggiorna\w*|update|residen\w*|SPT)\b",
    re.I,
)
_NOT_OWNERSHIP = re.compile(
    r"\b(?:tax\w*|tass\w*|impost\w*|fisc\w*|land|terren\w*|tanah|residen\w*|soggiorno|"
    r"visa\w*|vist[oi]|permit\w*|pajak|izin tinggal|propert\w*|vill[ae]|immobil\w*|"
    r"real estate|hak pakai|lease\w*|affitt\w*|banc\w*|bank\w*|lavor\w*|work|employment)\b",
    re.I,
)

# A closed vocabulary is sufficient for the small subset of stand-alone
# equity questions. Requiring an ownership signal also excludes empty turns.
_EQUITY_WORDS = frozenset(
    (
        "e si può possiamo posso farlo fare con senza un uno una due altro altra entrambi tutti "
        "io noi i il gli dei delle al di la le solo anche sono essere serve servono ho bisogno "
        "è necessario necessari obbligatorio avere al cento 100 straniero stranieri esteri "
        "socio soci quote capitale locali locale indonesiani indonesiano "
        "and can may we i do it set up a an the as is are with without need have be both all "
        "one two another any only if what fully wholly foreign foreigners foreigner local "
        "indonesian shareholders shareholder owners owner ownership shares owned own partner partners "
        "apakah bisa boleh saya kami berdua perlu harus ada semua hanya dengan tanpa atau dua satu "
        "pemegang saham mitra lokal asing orang wna indonesia"
    ).split()
)
_EQUITY_SIGNAL = re.compile(
    r"\b(?:soc[io]|quote|capitale|shareholders?|shares|ownership|owners?|owned|partners?|saham|mitra)\b",
    re.I,
)
_REGISTRATION_WORDS = frozenset(
    (
        "e si può posso potrei possiamo farlo fare richiederlo registrarmi registrarsi la "
        "domanda richiesta registrazione online via internet da casa tutto anche "
        "and can i we do that this it apply register online via internet from home myself "
        "is registration available for me personally "
        "dan apakah bisa saya daftar mendaftar secara online daring sendiri dari rumah"
    ).split()
)


def _limited(text: str, vocabulary: frozenset[str]) -> bool:
    words = set(re.findall(r"\w+", text.casefold()))
    return bool(words) and words <= vocabulary


def _work_context(prior: str, reply: str) -> bool:
    return not any(
        pattern.search(text)
        for pattern in (_SHIFT, _NEGATED, _OTHER_ROUTE)
        for text in (prior, reply)
    )


def selected(
    inputs: dict[str, Any], subject: str, terms: list[str], reply: str
) -> dict[str, Any] | None:
    """Check the validated concepts against the most recent complete exchange."""
    prior = inputs["dialogue"][-2][1]
    current = inputs["latest"]
    if (
        len(prior) >= 300
        or any(_SHIFT.search(t) for t in (prior, reply, current))
        or _NEGATED.search(prior)
        or {e.name for e in QueryPlanner().plan(prior).entities} != {subject}
    ):
        return None
    keys = set(terms)
    if subject in {"KITAS", "RPTKA"}:
        if (
            keys
            <= {
                "employer",
                "sponsor",
                "work",
                "company",
                "documents",
                "application",
                "requirements",
                "procedure",
                "process",
            }
            and keys & {"employer", "sponsor"}
            and keys & {"documents", "requirements"}
            and (subject == "RPTKA" or _WORK.search(prior))
            and _work_context(prior, reply)
            and _from_employer(current)
        ):
            return _note(_EMPLOYER)
    if subject == "NPWP":
        if (
            keys
            <= {
                "online",
                "personal",
                "individual",
                "registration",
                "application",
                "process",
                "requirements",
                "documents",
                "procedure",
                "tax",
            }
            and "online" in keys
            and keys & {"personal", "individual"}
            and keys & {"registration", "application"}
            and _REGISTRATION.search(prior)
            and not any(_TAX_OTHER.search(t) for t in (prior, current))
            and _limited(current, _REGISTRATION_WORDS)
            and not any(_CORPORATE.search(t) for t in (prior, current, reply))
        ):
            return _note(_INDIVIDUAL)
    if subject == "PT PMA":
        if (
            keys
            <= {
                "foreign",
                "local",
                "ownership",
                "shareholders",
                "requirements",
                "eligibility",
                "company",
                "business",
                "individual",
                "options",
                "registration",
            }
            and "foreign" in keys
            and keys & {"ownership", "shareholders"}
            and _EQUITY_SIGNAL.search(current)
            and _limited(current, _EQUITY_WORDS)
            and not any(_NOT_OWNERSHIP.search(t) for t in (prior, reply, current))
        ):
            return _note(_OWNERSHIP)
    return None


# On both paths require the employer as source, never merely a recipient.
_ACTOR_FRAGMENT = re.compile(
    r"(?:(?:e )?(?:quell[ie]|i documenti|le carte) "
    r"(?:(?:che )?(?:deve |dovrebbe )?(?:procurarsi|preparare|raccogliere|fornire) )?"
    r"(?:(?:del |dello |il |lo |la |l['’]|dell['’])?(?:sponsor|datore di lavoro|azienda)|chi mi assume)"
    r"|(?:and )?(?:those|the ones|the documents) (?:from |by )(?:the |my )?(?:employer|sponsor|company)(?: sponsoring me)?"
    r"|(?:dan )?(?:yang|dokumen) (?:dari |harus disiapkan (?:oleh )?)(?:perusahaan|sponsor)(?: apa saja)?)",
    re.I,
)


def _from_employer(text: str) -> bool:
    return bool(_ACTOR_FRAGMENT.fullmatch(" ".join(text.split()).rstrip("?! .")))


def on_deadline(inputs: dict[str, Any], reply: str) -> dict[str, Any] | None:
    """No extra I/O, no guess from an old topic, no assistant text as evidence."""
    if set(inputs["subjects"]) != {"KITAS"}:
        return None
    if not _from_employer(inputs["latest"]):
        return None
    prior = inputs["dialogue"][-2][1]
    if (
        len(prior) >= 300
        or not _WORK.search(prior)
        or not _DOCS.search(prior)
        or not _work_context(prior, reply)
        or not re.search(r"\bKITAS\b", reply, re.I)
        or not _PARTY.search(reply)
    ):
        return None
    return _note(_EMPLOYER)
