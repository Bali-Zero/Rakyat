"""File a relative's passport or stay permit on the client's card, under the relative.

Kita keeps a relative's paper on the client's card with ``documents.family_member_id``. The person
gates look at client cards only, so such a paper waited as "nobody in the book". This gate files it
only when the passport number printed on it belongs to exactly one relative and to no client card,
the whole name and the birth date agree, the client is live, and the relative has no such paper.
In doubt the paper waits. Nothing read from it is ever written on the client's card.

A number that is on no card at all is often misread, or is that of a passport the card does not have
yet. Then the paper is the client's own when one card only has the whole name and the same birth
date, under the same walls.

Armed by the same switch as the name-and-number gate.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import asyncpg

from backend.phone_lock import phone_core
from backend.services.intake import auto_attach, client_enricher, routing
from backend.services.intake import crm_delivery as intake_crm_delivery
from backend.services.intake import writer as intake_writer
from backend.services.intake.extract import _LOW_CONFIDENCE_THRESHOLD

logger = logging.getLogger("zantara.intake.family_attach")

ACTOR = "system:auto-family"
DOC_TYPES = frozenset({"passport", "itk", "kitas", "itap", "visa"})
CARD_ACTOR = "system:auto-birth"
CARD_TYPES = DOC_TYPES | {"ktp"}  # a birth certificate prints the names and dates of three people

# How a candidate was found, never its score: an identical name scores 1 too.
_BY_NUMBER = frozenset(auto_attach._STRONG_ID_REVALIDATORS) | {"nib", "npwp_company"}

# One permit under four names: the reader calls an ITAS "itap" often enough.
_STAY_PERMITS = ("kitas", "itas", "itap", "kitap", "kitas_card")
_RELATIVES = """SELECT f.id, f.client_id, f.full_name, f.passport_number, f.date_of_birth,
       c.deleted_at IS NULL AND lower(coalesce(c.status, '')) NOT IN ('inactive', 'archived') AS live
FROM client_family_members f JOIN clients c ON c.id = f.client_id"""
_CARDS = """SELECT NULL::int AS id, id AS client_id, full_name, passport_number, date_of_birth,
       lower(coalesce(status, '')) NOT IN ('inactive', 'archived') AS live
FROM clients WHERE deleted_at IS NULL AND date_of_birth = $1"""
# A person undid a filing of this paper, or refused these bytes.
# An undo names its proposal, not its queue row.
_A_PERSON_SAID_NO = """SELECT 1 FROM intake_commit_audit a
LEFT JOIN document_routing_proposal p ON p.id = a.proposal_id
LEFT JOIN intake_queue q ON q.id = p.queue_id
WHERE a.outcome = 'rolled_back' AND (a.queue_id = $1 OR q.id = $1 OR q.blob_hash = $2)
UNION ALL SELECT 1 FROM document_routing_proposal p JOIN intake_queue q ON q.id = p.queue_id
WHERE q.blob_hash = $2 AND p.status = 'rejected' LIMIT 1"""
_PAPER = """SELECT q.id, q.blob_hash FROM document_routing_proposal p
JOIN intake_queue q ON q.id = p.queue_id WHERE p.id = $1"""
_HAS_HASH = """SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema()
    AND table_name = 'documents' AND column_name = 'content_hash'"""
_SAME_BYTES = """SELECT 1 FROM documents d
LEFT JOIN document_routing_proposal p ON p.id = d.intake_proposal_id
LEFT JOIN intake_queue q ON q.id = p.queue_id
WHERE d.client_id = $1 AND (d.content_hash = $2 OR q.blob_hash = $3) LIMIT 1"""
# A live card other than the relative's that holds the sender's number in any of its three columns.
_OTHER_SENDER = intake_crm_delivery._PHONE_DUP_OWNERS_SQL.replace(
    "WHERE id <> $1", "WHERE id <> $1 AND deleted_at IS NULL"
)
_HAS_ONE = "SELECT 1 FROM documents WHERE family_member_id = $1 AND document_type = ANY($2::text[]) LIMIT 1"
# Of the client or of a relative: another one is for a person.
_CARD_HAS_ONE = _HAS_ONE.replace("family_member_id", "client_id")


@dataclass(frozen=True)
class Relative:
    id: int | None  # None: the client
    client_id: int
    name: str
    passport: str
    born: date | None
    client_live: bool


def passport_key(value: object) -> str:
    """At least six characters and a digit, and not a blank such as 000000."""
    number = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
    return number if len(number) >= 6 and len(set(number)) > 2 and re.search(r"\d", number) else ""


def _numbers(fields: dict[str, Any]) -> list[str]:
    """Every passport number of the paper, in the order in which they are locked."""
    read = (routing._field_value(fields, key) for key in ("passport_no", "passport_number"))
    return sorted({passport_key(number) for number in read} - {""})


def names_for(doc_type: str) -> list[str]:
    if doc_type in _STAY_PERMITS:
        return list(_STAY_PERMITS)
    names = routing.names_of_type(doc_type)
    return [*names, "e-visa"] if doc_type == "visa" else names


def assess(
    relatives: list[Relative],
    client_passports: set[str],
    doc_type: str | None,
    fields: dict[str, Any],
) -> tuple[Relative | None, str]:
    """Pure: the relative this paper is about, or None and why."""
    if doc_type not in DOC_TYPES:
        return None, "not_a_family_document"
    read = _numbers(fields)
    if len(read) != 1:
        return None, "two_passport_numbers" if read else "no_passport_number"
    number = read[0]
    owners = [r for r in relatives if passport_key(r.passport) == number]
    if not owners:
        return None, "number_of_no_relative"
    if number in client_passports:
        return None, "a_client_card_holds_this_number"
    if len(owners) > 1:
        return None, "several_relatives_with_this_number"
    relative = owners[0]
    if auto_attach._name_conflict(routing._field_value(fields, "name"), relative.name):
        return None, "the_name_does_not_agree"
    born = routing._field_value(fields, "dob")
    if born and relative.born and client_enricher._to_date(born) != relative.born:
        return None, "birth_date_differs"
    if not relative.client_live:
        return None, "client_not_live"
    return relative, "number_and_name"


def assess_card(
    cards: list[Relative], numbers: set[str], doc_type: str | None, fields: dict[str, Any]
) -> tuple[Relative | None, str]:
    """Pure: the client this paper is about when its number says nothing, or None and why.

    ``cards`` are the live ones with the birth date of the paper, ``numbers`` those of every card
    and of every relative.
    """
    if doc_type not in CARD_TYPES:
        return None, "not_a_paper_of_a_person"
    if numbers & set(_numbers(fields)):
        return None, "somebody_in_the_book_has_this_number"
    name = routing._field_value(fields, "name")
    same = [card for card in cards if not auto_attach._name_conflict(name, card.name)]
    if len(same) != 1:
        return None, "several_cards_with_this_name" if same else "nobody_in_the_book"
    return (same[0], "name_and_birth_date") if same[0].client_live else (None, "client_not_live")


def _people(rows: list[asyncpg.Record]) -> list[Relative]:
    return [
        Relative(
            r["id"],
            r["client_id"],
            r["full_name"],
            r["passport_number"] or "",
            r["date_of_birth"],
            r["live"],
        )
        for r in rows
    ]


def _birth_date(fields: dict[str, Any]) -> date | None:
    """A birth date that tells people apart: read with confidence, and not the first of January."""
    read = fields.get("dob")
    sure = read.get("confidence", 1) if isinstance(read, dict) else 1
    if not sure or sure < _LOW_CONFIDENCE_THRESHOLD:
        return None
    born = client_enricher._to_date(routing._field_value(fields, "dob") or "")
    return born if born and (born.month, born.day) != (1, 1) else None


async def _find(
    conn: asyncpg.Connection, doc_type: str | None, fields: dict[str, Any], a_number_decides: bool
) -> tuple[Relative | None, str]:
    """The relative with the number, or else the client with the name and the birth date."""
    relatives, numbers = await _book(conn)
    person, why = assess(relatives, numbers, doc_type, fields)
    none_has_it = ("not_a_family_document", "no_passport_number", "number_of_no_relative")
    born = _birth_date(fields)
    if person or why not in none_has_it or a_number_decides or not born:
        return person, why
    numbers |= {passport_key(relative.passport) for relative in relatives} - {""}
    return assess_card(_people(await conn.fetch(_CARDS, born)), numbers, doc_type, fields)


async def _book(conn: asyncpg.Connection) -> tuple[list[Relative], set[str]]:
    relatives = _people(await conn.fetch(_RELATIVES))
    # Archived and deleted cards too: a number that was ever a client's is not a relative's alone.
    cards = await conn.fetch(
        "SELECT passport_number FROM clients WHERE passport_number IS NOT NULL"
    )
    return relatives, {key for r in cards if (key := passport_key(r["passport_number"]))}


def _md5(path: str) -> str:
    return hashlib.md5(Path(path).read_bytes(), usedforsecurity=False).hexdigest()


async def a_person_decided(pool: asyncpg.Pool, proposal_id: int) -> bool:
    """Whether a person refused this file or undid its filing: no gate files it again."""
    async with pool.acquire() as conn:
        paper = await conn.fetchrow(_PAPER, proposal_id)
        return paper is not None and bool(
            await conn.fetchval(_A_PERSON_SAID_NO, paper["id"], paper["blob_hash"])
        )


async def try_family_auto_attach(
    proposal: dict[str, Any] | asyncpg.Record, pool: asyncpg.Pool
) -> dict[str, Any]:
    """File one waiting paper of a relative, or say why not. Never raises for a benign skip."""
    proposal_id = dict(proposal)["id"]

    def skip(why: str, **more: Any) -> dict[str, Any]:
        logger.info("family_auto_attach.skip proposal=%s reason=%s", proposal_id, why)
        return {"committed": False, "skipped": why, "proposal_id": proposal_id, **more}

    if not auto_attach.nameid_auto_attach_enabled():
        return skip("nameid_killswitch_off")
    if not intake_writer.writer_enabled():
        return skip("writer_off")
    try:
        return await _file(proposal_id, pool, skip)
    except client_enricher.StrongIdLockBusy:
        return skip("strong_id_lock_busy")
    except (asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError):
        return skip("the_book_is_changing")
    except asyncpg.UndefinedTableError:
        return skip("the_book_has_no_relatives")


async def _file(
    proposal_id: int, pool: asyncpg.Pool, skip: Callable[..., dict[str, Any]]
) -> dict[str, Any]:
    # The file is read before anything is locked.
    async with pool.acquire() as conn:
        path = await conn.fetchval(
            "SELECT q.blob_path FROM document_routing_proposal p"
            " JOIN intake_queue q ON q.id = p.queue_id WHERE p.id = $1",
            proposal_id,
        )
    try:
        digest = await asyncio.to_thread(_md5, path) if path else None
    except OSError:
        digest = None
    async with pool.acquire() as conn, conn.transaction():
        await conn.execute("SET LOCAL lock_timeout = '5s'")
        await auto_attach._lock_queue_row(conn, proposal_id)
        locked = await conn.fetchrow(
            """
            SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                   p.entity_resolution, p.routing, p.commit_gate,
                   q.stage_output, q.sender_phone, q.client_id_hint, q.blob_path, q.blob_hash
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
        if routing._pipeline_version_suppressed(str(locked["pipeline_version"] or "")):
            return skip("suppressed_pipeline_version")
        if await conn.fetchval(_A_PERSON_SAID_NO, locked["queue_id"], locked["blob_hash"]):
            return skip("a_person_decided")
        resolution = intake_writer._as_dict(locked["entity_resolution"])
        reason = resolution.get("reason")
        holder = intake_writer._as_dict(reason).get("kita_holder")
        if intake_writer._as_dict(holder).get("state") not in (None, "not_found"):
            return skip("a_client_holds_this_passport_in_kita")
        doc_type = intake_writer._as_dict(locked["routing"]).get("doc_type")
        extract = intake_writer._as_dict(locked["stage_output"]).get("extract") or {}
        fields = extract.get("fields") or {}
        # A tax or permit number that is on a card, or on two, is for the gates of the numbers.
        by_number = any(
            candidate.get("method") in _BY_NUMBER
            for candidate in resolution.get("candidates") or []
        )
        relative, why = await _find(conn, doc_type, fields, by_number)
        if relative is not None:
            # The number, then the two rows: the order of every writer that takes this lock.
            for number in [passport_key(relative.passport)] if relative.id else _numbers(fields):
                await client_enricher.acquire_strong_id_lock(conn, "passport", number)
            await conn.execute(
                "SELECT 1 FROM client_family_members WHERE id = $1 FOR SHARE", relative.id
            )
            await conn.execute("SELECT 1 FROM clients WHERE id = $1 FOR SHARE", relative.client_id)
            held = (relative.id, relative.client_id)
            relative, why = await _find(conn, doc_type, fields, by_number)
            if relative is not None and (relative.id, relative.client_id) != held:
                return skip("the_book_is_changing")
        if relative is None:
            return skip(why)
        core = phone_core(locked["sender_phone"])
        if locked["client_id_hint"] not in (None, relative.client_id) or (
            core and await conn.fetchval(_OTHER_SENDER, relative.client_id, core)
        ):
            return skip("the_sender_is_another_client")

        names = names_for(doc_type)
        # The lock of the person gates: two copies side by side are a second document too.
        alone = await conn.fetchval(
            "SELECT pg_try_advisory_xact_lock(hashtextextended($1, 0))",
            f"intake-file:{relative.client_id}:{names[0]}",
        )
        if not alone or await conn.fetchval(
            _HAS_ONE if relative.id else _CARD_HAS_ONE,
            relative.id or relative.client_id,
            names + [f"relative:{name}" for name in names],
        ):
            return skip("the_relative_has_one" if relative.id else "the_card_has_one")
        # The gates of the numbers lock the same card under the kind that was read.
        if not relative.id and await auto_attach._same_type_on_profile(
            conn, relative.client_id, doc_type
        ):
            return skip("the_card_has_one")
        if not await conn.fetchval(_HAS_HASH):
            return skip("the_book_has_no_fingerprints")
        if digest is None or locked["blob_path"] != path:
            return skip("the_file_cannot_be_read")
        if await conn.fetchval(_SAME_BYTES, relative.client_id, digest, locked["blob_hash"]):
            return skip("the_card_has_this_file")

        plan = await intake_writer.plan_commit(
            locked,
            conn,
            committed_by=ACTOR if relative.id else CARD_ACTOR,
            override_client_id=relative.client_id,
            client_explicit=True,
            practice_explicit=True,
            company_explicit=True,
            family_member_id=relative.id,
        )
        if plan.payload.get("kita_holder"):
            return skip("a_client_holds_this_passport_in_kita")
        advance = (
            {}
            if plan.blocked
            else {"advance_from": "review_pending", "advance_to": auto_attach.AUTO_ROUTED_STATUS}
        )
        # The number of the paper is on no card: it stays on the paper.
        result = await intake_writer.execute_commit(
            plan, conn, dry_run=False, enrich=relative.id is not None, **advance
        )
        if plan.blocked:
            return skip("plan_blocked", block_reasons=plan.block_reasons)

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool, queue_id=plan.queue_id, plan=plan, result=result
        )
    logger.info(
        "family_auto_attach.%s proposal=%s client=%s family_member=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id,
        relative.client_id,
        relative.id,
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "client_id": relative.client_id,
        "family_member_id": relative.id,
        "doc_id": result.doc_id,
        "status": auto_attach.AUTO_ROUTED_STATUS if committed else None,
        "delivery": delivery or {"status": "not_committed"},
    }
