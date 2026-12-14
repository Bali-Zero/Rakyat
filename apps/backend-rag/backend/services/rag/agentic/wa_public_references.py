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
_OTHER_ROUTE = re.compile(
    r"\b(?:invest\w*|family|famiglia|keluarga|spouse|coniuge|pension\w*|retire\w*|"
    r"remote|remoto|kitap|pt\s+pma|kbli|npwp|e\d\d[a-z]?)\b",
    re.I,
)
_WORKER_SIDE = re.compile(
    r"\b(?:employee|worker|dipendente|lavoratore|pekerja|karyawan|"
    r"for (?:my |the )?(?:employer|company)|untuk perusahaan|fornire per)\b",
    re.I,
)
_CORPORATE = re.compile(
    r"\b(?:company|business|corporate|aziend\w*|societ\w*|impresa|ditta|badan|perusahaan|pt)\b",
    re.I,
)
_NOT_OWNERSHIP = re.compile(
    r"\b(?:tax\w*|tasse|fisc\w*|land|terreno|tanah|residen\w*|soggiorno|visa|visto|permit|pajak)\b",
    re.I,
)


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
            and not _WORKER_SIDE.search(current)
            and not _OTHER_ROUTE.search(current)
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
            and not _NOT_OWNERSHIP.search(current)
        ):
            return _note(_OWNERSHIP)
    return None


# On timeout only an explicit reference to the source of the documents
# is sufficient. A recipient of paperwork may be the opposite party.
_ACTOR_FRAGMENT = re.compile(
    r"(?:(?:e )?(?:quell[ie]|i documenti|le carte) "
    r"(?:(?:che )?(?:deve |dovrebbe )?(?:procurarsi|preparare|raccogliere|fornire) )?"
    r"(?:(?:del |dello |il |lo |la |l['’]|dell['’])?(?:sponsor|datore di lavoro|azienda)|chi mi assume)"
    r"|(?:and )?(?:those|the ones|the documents) (?:from |by )(?:the |my )?(?:employer|sponsor|company)"
    r"|(?:dan )?(?:yang|dokumen) (?:dari |harus disiapkan (?:oleh )?)(?:perusahaan|sponsor)(?: apa saja)?)",
    re.I,
)


def on_deadline(inputs: dict[str, Any], reply: str) -> dict[str, Any] | None:
    """No extra I/O, no guess from an old topic, no assistant text as evidence."""
    if set(inputs["subjects"]) != {"KITAS"}:
        return None
    fragment = " ".join(inputs["latest"].split()).rstrip("?! .")
    if not _ACTOR_FRAGMENT.fullmatch(fragment):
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
