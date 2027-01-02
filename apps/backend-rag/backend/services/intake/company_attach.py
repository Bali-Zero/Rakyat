"""File a company's own registration paper on the company, when Kita already knows both facts.

The person gates (``auto_attach``) never file a company document, so each waited for a human.
This gate takes only the papers an office issues to ONE bearer and that print the bearer's own
number: the business registration (NIB) and the tax card or letter (NPWP, SKT). It files when

  * it is that paper: the words with which the office issues it, the number and the name are on
    its first page. Screenshots of the portal, payment slips, licences and letters quote the
    number and the name too, and the reader takes them for a NIB or an NPWP; and
  * the bearer's number is in Kita on exactly one company, and on no person; and
  * the bearer's name is that company's name, whole. A name that is cut, longer or only similar
    is another name: a parent and its subsidiary differ by one word.

Anything that speaks for somebody else and the paper stays in review: a page that is not the annex
of that NIB or the back of that card, a second number that is not this company's, another known
company in the text, or a second company with this name. So does a paper of a kind that the company
has already: it is a copy, or a new edition that a person puts in the place of the old one.

A paper that names a company, or carries a company's number, is never offered to the gates that
file on a person: the director who sent it, or whose card holds the company's tax number, is not
its bearer. That stop holds also when the switch of this gate is off.

Deeds, decrees and company profiles are not here on purpose. They name founders, shareholders and
counterparties, often more than the company they are about, and no rule on the text told them
apart safely.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import asyncpg

from backend.services.intake import auto_attach
from backend.services.intake import crm_delivery as intake_crm_delivery
from backend.services.intake import writer as intake_writer
from backend.services.intake.routing import _field_value

logger = logging.getLogger("zantara.intake.company_attach")

ACTOR = "system:auto-company"
# The paper, and the field that holds its bearer's own number.
OWN_NUMBER = {"nib": "nib", "npwp": "npwp", "skt": "npwp"}
DOC_TYPES = frozenset(OWN_NUMBER)
NO_NUMBER, NO_COMPANY = "no_number_of_its_own", "number_in_kita_on_no_company"
SEVERAL_COMPANIES = "number_in_kita_on_several_companies"
NOT_THE_PAPER = "not_the_paper_itself"

_HAS_ONE = "SELECT 1 FROM company_documents WHERE company_id = $1 AND document_type = $2 LIMIT 1"
_FORM = re.compile(r"\b(?:P\.?\s?T\.?|PERSEROAN|TERBATAS|TBK|PMA)(?![A-Z0-9])")


_NIB_ISSUED = re.compile(r"\bMENERBITKAN (?:NOMOR INDUK BERUSAHA(?: ?\(NIB\))?|NIB),? KEPADA\b")
_NIB_ANNEX = re.compile(
    r"\bNOMOR INDUK BERUSAHA ?: ?(\d{13}) LAMPIRAN BERIKUT INI MEMUAT DAFTAR BIDANG USAHA UNTUK"
    r" ?(.{0,120}?) ?:"
)
_TAX_LETTER = re.compile(r"\bSURAT KETERANGAN TERDAFTAR ?NOMOR ?: ?S ?- ?\d+ ?/? ?S?KT\b")
_TAX_OFFICE = re.compile(r"\b(?:KPP|KANTOR PELAYANAN PAJAK) (?:PRATAMA|MADYA)\b")
_PERSON = re.compile(r"\bNIK\b")
# The longest certificate and the longest card seen, with room. A text that is longer has more in it.
_PAGE, _CARD = 3000, 700
_NIB_PRINTED = re.compile(r"\b(?:NOMOR INDUK BERUSAHA|NIB)\b(?: ?\(NIB\))? ?[:;.]? ?(\d{13})\b")
# The dotted form, and the sixteen digits that tax offices print since 2024.
_NPWP_PRINTED = re.compile(
    r"\b(?:\d{2}\.\d{3}\.\d{3}\.\d[-.]\d{3}\.\d{3}|\d{4} ?\d{4} ?\d{4} ?\d{4})\b"
)


@dataclass(frozen=True)
class Company:
    id: int
    name: str
    nib: str
    npwp: str


def enabled() -> bool:
    """Armed together with strong-id auto-attach; ``false`` stops the filing, not the reading."""
    own = os.environ.get("INTAKE_COMPANY_AUTO_ATTACH_ENABLED", "").strip().lower()
    return auto_attach.auto_attach_enabled() and own not in {"0", "false", "no", "off"}


def name_words(value: object) -> str:
    """A legal name, or a text, as plain words between spaces, without the legal form."""
    plain = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    plain = re.sub(r"['.’]", "", _FORM.sub(" ", plain.upper()))
    return " ".join(re.sub(r"[^A-Z0-9]", " ", plain).split())


def may_be_a_persons(
    companies: list[Company], doc_type: str | None, why: str, fields: dict[str, Any]
) -> bool:
    """Only a tax number that no company holds, on a paper that names no company."""
    if doc_type != "npwp" or why not in (NO_NUMBER, NO_COMPANY):
        return False
    name = str(_field_value(fields, "name") or "")
    return not (
        name_words(_field_value(fields, "company_name"))
        or re.search(rf"{_FORM.pattern}|\bCV\b", name.upper())
        or name_words(name) in {name_words(c.name) for c in companies} - {""}
    )


def nib_key(value: object) -> str:
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    return digits if len(digits) == 13 else ""


def npwp_key(value: object) -> str:
    """15 digits, or 16. The new form of an old number is the old one after a zero."""
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    if len(digits) == 16 and digits[0] == "0":
        digits = digits[1:]
    return digits if len(digits) in (15, 16) else ""


def is_the_paper_itself(doc_type: str, pages: list[str], number: str, own_name: str) -> bool:
    """The office issues it here, to this name; a text that only quotes them is another paper."""
    first, *rest = [" ".join(page.upper().split()) for page in pages] or [""]
    if (
        len(first) > _PAGE
        or number not in re.sub(r"[^0-9]", "", first)
        or f" {own_name} " not in f" {name_words(first)} "
    ):
        return False
    if doc_type == "skt":
        return not rest and len(_TAX_LETTER.findall(first)) == 1
    if doc_type == "npwp":
        back = not rest or (
            len(rest) == 1 and "PAJAK KITA UNTUK KITA" in rest[0] and not re.search(r"\d", rest[0])
        )
        card = len(first) <= _CARD and first.count("TANGGAL TERDAFTAR") == 1
        return bool(back and card and _TAX_OFFICE.search(first) and not _PERSON.search(first))
    # The portal prints its foot once on each page: twice, and two papers are on one page.
    foot = "DITERBITKAN SISTEM OSS"
    if len(_NIB_ISSUED.findall(first)) != 1 or first.count(foot) > 1 or len(rest) > 2:
        return False
    if any(page.count(foot) != 1 for page in rest):
        return False
    if rest:
        annex = _NIB_ANNEX.search(rest[0])
        # The older form of the annex has no name between "untuk" and the colon.
        if not annex or annex[1] != number or name_words(annex[2]) not in ("", own_name):
            return False
    # After the annex only the notes the portal prints under it: no value, and no number.
    return not any(re.search(r":|\d\d", page) for page in rest[1:])


def assess(
    companies: list[Company],
    person_npwps: set[str],
    doc_type: str | None,
    fields: dict[str, Any],
    pages: list[str],
) -> tuple[Company | None, str]:
    """Pure: the company this paper was issued to, or None and why."""
    read = {
        "nib": nib_key(_field_value(fields, "nib_number") or _field_value(fields, "nib")),
        "npwp": npwp_key(_field_value(fields, "npwp_number") or _field_value(fields, "npwp")),
    }
    number = read.get(OWN_NUMBER.get(doc_type or "", ""))
    if not number:
        return None, NO_NUMBER
    held = {c.id: {"nib": nib_key(c.nib), "npwp": npwp_key(c.npwp)} for c in companies}
    kind = OWN_NUMBER[doc_type or ""]
    owners = [c for c in companies if held[c.id][kind] == number]
    if len(owners) != 1:
        return None, SEVERAL_COMPANIES if owners else NO_COMPANY
    text, target = "\n".join(pages), owners[0]
    own_name = name_words(target.name)
    if not is_the_paper_itself(doc_type or "", pages, number, own_name):
        return None, NOT_THE_PAPER
    words, digits = f" {name_words(text)} ", re.sub(r"[^0-9]", "", text)
    if any(key == read["npwp"] or key in digits for key in person_npwps):
        return None, "a_person_holds_this_number"

    names = {name_words(_field_value(fields, key)) for key in ("company_name", "name")} - {""}
    if names != {own_name}:
        return None, "the_name_is_not_this_company_s"
    if [name_words(c.name) for c in companies].count(own_name) > 1:
        return None, "several_companies_with_this_name"
    printed = {"nib": {read["nib"]}, "npwp": {read["npwp"]}}
    flat = " ".join(text.upper().split())
    printed["nib"] |= set(_NIB_PRINTED.findall(flat))
    printed["npwp"] |= {npwp_key(number) for number in _NPWP_PRINTED.findall(flat)}
    for other_kind, numbers in printed.items():
        # One number of each kind, and the one in Kita when Kita has it.
        if len({*numbers, held[target.id][other_kind]} - {""}) > 1:
            return None, "a_second_number_disagrees"

    for company in companies:
        if company.id == target.id:
            continue
        name = name_words(company.name)
        if any(key and key in digits for key in held[company.id].values()) or (
            " " in name and f" {name} " in words and f" {name} " not in f" {own_name} "
        ):
            return None, "another_company_is_on_the_paper"
    return target, "number_and_name"


async def _book(conn: asyncpg.Connection) -> tuple[list[Company], set[str]]:
    companies = await conn.fetch(
        "SELECT id, company_name, nib, npwp_company FROM companies"
        " WHERE COALESCE(status, '') <> 'deleted'"
    )
    people = await conn.fetch(
        "SELECT npwp FROM clients WHERE npwp IS NOT NULL AND deleted_at IS NULL"
    )
    return [
        Company(r["id"], r["company_name"] or "", r["nib"] or "", r["npwp_company"] or "")
        for r in companies
    ], {key for r in people if (key := npwp_key(r["npwp"]))}


def _pages(stage_output: Any) -> list[str]:
    classify = (intake_writer._as_dict(stage_output) or {}).get("classify") or {}
    pages = classify.get("ocr_text_per_page") or []
    return [str((page.get("text") if isinstance(page, dict) else page) or "") for page in pages]


async def try_company_auto_attach(
    proposal: dict[str, Any] | asyncpg.Record, pool: asyncpg.Pool
) -> dict[str, Any]:
    """File one waiting company document, or say why not. Never raises for a benign skip.

    The evidence is read again inside the transaction that files, under a lock on the proposal
    and, for a paper that is about to be filed, on the book: what the router saw earlier is not
    trusted. ``not_for_a_person`` tells the router not to offer the paper to the other gates.
    Reversible with the writer's ``rollback_commit``.
    """
    proposal_id = dict(proposal)["id"]

    def skip(why: str, **more: Any) -> dict[str, Any]:
        logger.info("company_auto_attach.skip proposal=%s reason=%s", proposal_id, why)
        return {"committed": False, "skipped": why, "proposal_id": proposal_id, **more}

    if not intake_writer.writer_enabled():
        return skip("writer_off")
    try:
        return await _file(proposal_id, pool, skip)
    except (asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
        return skip("the_book_is_changing", not_for_a_person=True)


async def _file(
    proposal_id: int, pool: asyncpg.Pool, skip: Callable[..., dict[str, Any]]
) -> dict[str, Any]:
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SET LOCAL lock_timeout = '5s'")
        locked = await conn.fetchrow(
            """
            SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                   p.entity_resolution, p.routing, p.commit_gate,
                   q.stage_output
            FROM document_routing_proposal p
            JOIN intake_queue q ON q.id = p.queue_id
            WHERE p.id = $1
            FOR UPDATE OF p
            """,
            proposal_id,
        )
        if locked is None:
            return skip("not_found")
        if locked["status"] != "review_pending":
            return skip("not_review_pending", status=locked["status"])
        extract = (intake_writer._as_dict(locked["stage_output"]) or {}).get("extract") or {}
        doc_type = (intake_writer._as_dict(locked["routing"]) or {}).get("doc_type")
        if doc_type not in DOC_TYPES:
            return skip("not_a_company_document")
        fields, pages = extract.get("fields") or {}, _pages(locked["stage_output"])
        companies, person_npwps = await _book(conn)
        company, why = assess(companies, person_npwps, doc_type, fields, pages)
        if company is not None and not enabled():
            return skip("company_killswitch_off", not_for_a_person=True)
        if company is not None:
            # Nobody changes a card until this is filed: the answer is the one of the locked book.
            # People first, then companies: the order of everything that writes both.
            await conn.execute("LOCK TABLE clients, companies IN SHARE MODE")
            companies, person_npwps = await _book(conn)
            company, why = assess(companies, person_npwps, doc_type, fields, pages)
        if company is None:
            a_person_s = may_be_a_persons(companies, doc_type, why, fields)
            return skip(why, not_for_a_person=not a_person_s)
        if await conn.fetchval(_HAS_ONE, company.id, doc_type):
            return skip("the_company_has_one", not_for_a_person=True)
        plan = await intake_writer.plan_commit(
            locked,
            conn,
            committed_by=ACTOR,
            override_client_id=None,
            client_explicit=True,
            override_practice_id=None,
            practice_explicit=True,
            override_company_id=company.id,
            company_explicit=True,
        )
        advance = (
            {}
            if plan.blocked
            else {
                "advance_from": "review_pending",
                "advance_to": auto_attach.AUTO_ROUTED_STATUS,
            }
        )
        result = await intake_writer.execute_commit(plan, conn, dry_run=False, **advance)
        if plan.blocked:
            return skip("plan_blocked", block_reasons=plan.block_reasons, not_for_a_person=True)

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool, queue_id=plan.queue_id, plan=plan, result=result
        )
    logger.info(
        "company_auto_attach.%s proposal=%s company=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id,
        company.id,
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "company_id": company.id,
        "status": auto_attach.AUTO_ROUTED_STATUS if committed else None,
        "delivery": delivery or {"status": "not_committed"},
    }
