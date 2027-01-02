"""File a company document on its company when two independent proofs name it.

The person gates (``auto_attach``) never file a company document: there was no rule for one, so
each waited for a human. Here the document must state its own SUBJECT, by number (NIB, NPWP) or
by exact legal name, and a second proof must agree:

  * ``number``  the subject's NIB or NPWP belongs to this company and to no other;
  * ``name``    the subject's legal name is this company's, whole, and no other has it;
  * ``sender``  the sender is a client with an active link to this company;
  * ``owner``   a client with an active link is named in the text, and this company is the one
                the text names most.

A new company's deed also names the company that founds it, that company's director signs it
and often sends it. So a subject known by name alone must also be the company the text names
most. Any other known company in the document, a number that a person's card holds, or a
subject that reads as something else, and the document stays in review. A name that is only
similar proves nothing.
"""

from __future__ import annotations

import logging
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any

import asyncpg

from backend.services.intake import auto_attach
from backend.services.intake import crm_delivery as intake_crm_delivery
from backend.services.intake import writer as intake_writer
from backend.services.intake.routing import (
    _field_value,
    _match_person_strong,
    _match_sender_phone,
)

logger = logging.getLogger("zantara.intake.company_attach")

ACTOR = "system:auto-company"
DOC_TYPES = frozenset(
    {"nib", "npwp", "skt", "akta_pendirian", "profil_perseroan", "sk_kemenkumham"}
)
# Only these print the taxpayer's name, company or person, under a plain "name".
_TAX_DOC_TYPES = frozenset({"npwp", "skt"})

_FORM = re.compile(r"\b(?:P\.?\s?T\b\.?|PERSEROAN|TERBATAS|TBK|PMA)")
# "PT" and the words after it that start with a capital or a digit: prose ends the name. The
# words are only looked at, so a second "PT" among them is read on its own.
_NAMED = re.compile(r"\bP\.?\s?T\b[.:,]?[ \t]+(?=((?:[A-Z0-9][\w&.'’\-]*,?[ \t]*){1,8}))")
_MIN_KEY = 5


@dataclass(frozen=True)
class Company:
    id: int
    name: str
    nib: str
    npwp: str
    owners: tuple[tuple[int, str], ...]


def enabled() -> bool:
    """Armed together with strong-id auto-attach; ``false`` switches off this gate alone."""
    own = os.environ.get("INTAKE_COMPANY_AUTO_ATTACH_ENABLED", "").strip().lower()
    return auto_attach.auto_attach_enabled() and own not in {"0", "false", "no", "off"}


def _ascii(value: object) -> str:
    return (
        unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().upper()
    )


def name_key(value: object) -> str:
    """A legal name without its form and punctuation: equal keys are equal names."""
    key = re.sub(r"[^A-Z0-9]", "", _FORM.sub(" ", _ascii(value)))
    return key if len(key) >= _MIN_KEY else ""


def _digits(value: object, lengths: tuple[int, ...]) -> str:
    digits = re.sub(r"[^0-9]", "", str(value or ""))
    return digits if len(digits) in lengths else ""


def _named_in(text: str, known: dict[str, set[int]]) -> Counter[int]:
    """How often the text names each known company, by the longest whole name that fits."""
    found: Counter[int] = Counter()
    for match in _NAMED.finditer(text):
        words = match[1].split()
        for size in range(len(words), 0, -1):
            if ids := known.get(name_key(" ".join(words[:size]))):
                found.update(ids)
                break
    return found


def _words(name: str) -> list[str]:
    return re.sub(r"[^A-Z0-9 ]", "", _FORM.sub(" ", _ascii(name))).split()


def _is_named_most(text: str, target: Company, times: int) -> bool:
    """The text says this whole name more often than any other "PT <name>", known or not."""
    own = _words(target.name)
    others: Counter[tuple[str, ...]] = Counter()
    for match in _NAMED.finditer(text):
        words = _words(match[1])
        # The name itself, or the beginning of it: OCR cuts a line.
        if words and own[: len(words)] != words[: len(own)]:
            others[tuple(words[:2])] += 1
    return times > max(others.values(), default=0)


def assess(
    companies: list[Company],
    doc_type: str | None,
    fields: dict[str, Any],
    text: str,
    sender_client_ids: set[int],
) -> tuple[Company | None, tuple[str, ...], str]:
    """Pure: (the company, its proofs, why not). A company comes back only with two proofs."""
    by_name: dict[str, set[int]] = {}
    by_number: dict[str, set[int]] = {}
    for company in companies:
        if key := name_key(company.name):
            by_name.setdefault(key, set()).add(company.id)
        for number in (_digits(company.nib, (13,)), _digits(company.npwp, (15, 16))):
            if number:
                by_number.setdefault(number, set()).add(company.id)

    raw = _field_value(fields, "company_name")
    plain = not raw and doc_type in _TAX_DOC_TYPES
    if plain:
        raw = _field_value(fields, "name")
    read = name_key(raw)
    numbers = (
        _digits(_field_value(fields, "nib_number"), (13,)),
        _digits(_field_value(fields, "npwp_number"), (15, 16)),
    )
    by_id = set().union(*(by_number.get(number, set()) for number in numbers if number))
    named = by_name.get(read, set()) if read else set()
    if plain and not by_id and not _FORM.search(_ascii(raw)):
        named = set()  # the same words without "PT" on a tax card can be a person's name
    said = _named_in(text, by_name)

    subjects = by_id | named
    if not subjects:
        return None, (), "no_known_subject"
    if len(subjects | set(said)) > 1:
        return None, (), "more_than_one_company"
    target = next(company for company in companies if company.id in subjects)
    key = name_key(target.name)
    # A number with a name that is neither this one nor a cut of it: two different subjects.
    if by_id and read and not named and not (key.startswith(read) or read.startswith(key)):
        return None, (), "number_and_name_disagree"

    # Without its number, a company is the subject only when no other one is named as often: a
    # new company's deed names the company that founds it, and a founder's owner may send it.
    most = _is_named_most(text, target, said[target.id])
    if not by_id and not most and _NAMED.search(text):
        return None, (), "another_company_is_named_as_often"

    proofs = []
    if by_id:
        proofs.append("number")
    if named or (by_id and read):
        proofs.append("name")
    if sender_client_ids & {client_id for client_id, _ in target.owners}:
        proofs.append("sender")
    words = f" {' '.join(re.sub(r'[^A-Z ]', ' ', _ascii(text)).split())} "
    people = (" ".join(re.sub(r"[^A-Z ]", " ", _ascii(name)).split()) for _, name in target.owners)
    if most and any(len(name.split()) >= 2 and f" {name} " in words for name in people):
        proofs.append("owner")
    if len(proofs) < 2:
        return None, tuple(proofs), "one_proof"
    return target, tuple(proofs), "two_proofs"


async def _companies(conn: asyncpg.Connection) -> list[Company]:
    rows = await conn.fetch(
        """
        SELECT c.id, c.company_name, c.nib, c.npwp_company,
               array_agg(p.id) FILTER (WHERE p.id IS NOT NULL) AS owner_ids,
               array_agg(p.full_name) FILTER (WHERE p.id IS NOT NULL) AS owner_names
        FROM companies c
        LEFT JOIN client_company_links l
               ON l.company_id = c.id AND COALESCE(l.status, 'active') = 'active'
        LEFT JOIN clients p ON p.id = l.client_id AND p.deleted_at IS NULL
        WHERE COALESCE(c.status, '') <> 'deleted'
        GROUP BY c.id
        """
    )
    return [
        Company(
            row["id"],
            row["company_name"] or "",
            row["nib"] or "",
            row["npwp_company"] or "",
            tuple(zip(row["owner_ids"] or (), row["owner_names"] or (), strict=True)),
        )
        for row in rows
    ]


def _document_text(stage_output: Any) -> str:
    classify = (intake_writer._as_dict(stage_output) or {}).get("classify") or {}
    pages = classify.get("ocr_text_per_page") or []
    return "\n".join(
        str((page.get("text") if isinstance(page, dict) else page) or "") for page in pages
    )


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
                   q.sender_phone, q.source_context, q.stage_output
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
        # A group member passes on other people's papers: only a direct chat says who it is.
        context = intake_writer._as_dict(locked["source_context"]) or {}
        fields = extract.get("fields") or {}
        if await _match_person_strong(conn, fields):
            return skip("a_person_holds_this_number")
        sender = locked["sender_phone"] if context.get("chat_type") == "direct" else None
        senders: set[int] = set()
        if sender and not auto_attach._is_internal_sender_phone(sender):
            senders = {row["id"] for row in await _match_sender_phone(conn, sender)}
        company, proofs, why = assess(
            await _companies(conn),
            doc_type,
            fields,
            _document_text(locked["stage_output"]),
            senders,
        )
        if company is None:
            return skip(why, proofs=list(proofs))
        plan = await intake_writer.plan_commit(
            locked,
            conn,
            committed_by=ACTOR,
            override_client_id=None,
            client_explicit=True,
            override_company_id=company.id,
            company_explicit=True,
        )
        plan.payload["company_proofs"] = list(proofs)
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
            return skip("plan_blocked", block_reasons=plan.block_reasons)

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool, queue_id=plan.queue_id, plan=plan, result=result
        )
    logger.info(
        "company_auto_attach.%s proposal=%s company=%s proofs=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id,
        company.id,
        "+".join(proofs),
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "company_id": company.id,
        "proofs": list(proofs),
        "delivery": delivery or {"status": "not_committed"},
    }
