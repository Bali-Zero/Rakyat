"""File a company's own registration paper on the company, when Kita already knows both facts.

The person gates (``auto_attach``) never file a company document, so each waited for a human.
This gate takes only the papers an office issues to ONE bearer and that print the bearer's own
number: the business registration (NIB) and the tax card or letter (NPWP, SKT). It files when

  * the bearer's number is in Kita on exactly one company, and on no person; and
  * the bearer's name is that company's name, whole. A name that is cut, longer or only similar
    is another name: a parent and its subsidiary differ by one word.

Anything that speaks for somebody else and the paper stays in review: a second page, a second
number that is not this company's, or another known company in the text. And a paper that names a
company, or carries a company's number, is never offered to the gates that file on a person: the
director who sent it, or whose card holds the company's tax number, is not its bearer. Deeds, decrees and company profiles
are not here on purpose. They name founders, shareholders and counterparties, often more than
the company they are about, and no rule on the text told them apart safely.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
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

_FORM = re.compile(r"\b(?:P\.?\s?T\.?|PERSEROAN|TERBATAS|TBK|PMA)(?![A-Z0-9])")


@dataclass(frozen=True)
class Company:
    id: int
    name: str
    nib: str
    npwp: str


def enabled() -> bool:
    """Armed together with strong-id auto-attach; ``false`` switches off this gate alone."""
    own = os.environ.get("INTAKE_COMPANY_AUTO_ATTACH_ENABLED", "").strip().lower()
    return auto_attach.auto_attach_enabled() and own not in {"0", "false", "no", "off"}


def name_words(value: object) -> str:
    """A legal name, or a text, as plain words between spaces, without the legal form."""
    plain = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()
    plain = re.sub(r"['.’]", "", _FORM.sub(" ", plain.upper()))
    return " ".join(re.sub(r"[^A-Z0-9]", " ", plain).split())


def names_a_company(fields: dict[str, Any]) -> bool:
    """The paper itself says that its bearer is a company."""
    return bool(
        name_words(_field_value(fields, "company_name"))
        or re.search(rf"{_FORM.pattern}|\bCV\b", str(_field_value(fields, "name") or "").upper())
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
    if read["npwp"] and read["npwp"] in person_npwps:
        return None, "a_person_holds_this_number"
    written = [page for page in pages if page.strip()]
    if len(written) != 1:
        return None, "not_one_page"
    text, target = written[0], owners[0]

    names = {name_words(_field_value(fields, key)) for key in ("company_name", "name")} - {""}
    own_name = name_words(target.name)
    if names != {own_name}:
        return None, "the_name_is_not_this_company_s"
    for other_kind, other in read.items():
        if other and held[target.id][other_kind] not in ("", other):
            return None, "a_second_number_disagrees"

    words, digits = f" {name_words(text)} ", re.sub(r"[^0-9]", "", text)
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

    The evidence is read again inside the transaction that files, under a lock on the proposal:
    what the router saw earlier is not trusted. The writer checks the company once more.
    Reversible with the writer's ``rollback_commit``.
    """
    proposal_id = dict(proposal)["id"]

    def skip(why: str, **more: Any) -> dict[str, Any]:
        logger.info("company_auto_attach.skip proposal=%s reason=%s", proposal_id, why)
        return {"committed": False, "skipped": why, "proposal_id": proposal_id, **more}

    if not enabled():
        return skip("company_killswitch_off")
    if not intake_writer.writer_enabled():
        return skip("writer_off")

    async with pool.acquire() as conn, conn.transaction():
        locked = await conn.fetchrow(
            """
            SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                   p.entity_resolution, p.routing, p.commit_gate,
                   q.stage_output
            FROM document_routing_proposal p
            JOIN intake_queue q ON q.id = p.queue_id
            WHERE p.id = $1
            FOR UPDATE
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
        companies, person_npwps = await _book(conn)
        fields = extract.get("fields") or {}
        company, why = assess(
            companies, person_npwps, doc_type, fields, _pages(locked["stage_output"])
        )
        if company is None:
            a_person_s = why in (NO_NUMBER, NO_COMPANY) and not names_a_company(fields)
            return skip(why, not_for_a_person=not a_person_s)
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
