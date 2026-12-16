"""Private, signed e-Visa intake. Revalidate the Pro worker's beneficiary proof at the writer."""

from __future__ import annotations

import asyncio
import base64
import csv
import hashlib
import hmac
import json
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException, Request
from googleapiclient.errors import HttpError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.app.core.config import settings
from backend.services.crm import practice_delivery as final
from backend.services.crm.drive_taxonomy import (
    INDIVIDUAL_ALIASES,
    folder_for_category,
    physical_root_layout,
)
from backend.services.crm.issued_visa_family_invoice import FamilyInvoice, verified_family_invoice
from backend.services.crm.issued_visa_fields import normalized, read_grant
from backend.services.crm.issued_visa_member_page import MemberPage, matches_grant
from backend.services.crm.issued_visa_renewal import RenewalEvidence, verified_renewal
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService

MAX_BODY = 4 * ((final.MAX_BYTES + 2) // 3) + 4096
SLOT = "electronic_visa"


class GrantImage(BaseModel):
    """A signed Pro observation of the same grant in a mirror-created OCR card."""

    model_config = ConfigDict(extra="forbid", strict=True)
    document_id: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ForeignOCRSource(BaseModel):
    """The signed reader compared both physical passport pages to their respective holders."""

    model_config = ConfigDict(extra="forbid", strict=True)
    document_id: int = Field(gt=0)
    md5: str = Field(pattern=r"^[a-f0-9]{32}$")
    member_id: int = Field(gt=0)
    member_name_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    member_identity_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    group_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    client_id: int = Field(gt=0)
    family_member_id: int | None = Field(default=None, gt=0)
    practice_id: int | None = Field(default=None, gt=0)
    passport_document_id: int | None = Field(default=None, gt=0)
    passport_document_md5: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    foreign_ocr_source: ForeignOCRSource | None = None
    renewal_evidence: RenewalEvidence | None = None
    copied_grant_image: GrantImage | None = None
    full_passport_page: bool = False
    household_document_id: int | None = Field(default=None, gt=0)
    household_document_md5: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    household_name_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    prior_visa_file_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{12,160}$")
    prior_visa_md5: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    registered_member_page: MemberPage | None = None
    vision_fields: dict[str, str] | None = None
    action: Literal["archive_only", "repair", "deliver"]
    file_content: str = Field(min_length=4, max_length=MAX_BODY)
    apply: bool
    family_invoice: FamilyInvoice | None = None


class Hold(Exception):
    """Public code only; no names or document identifiers may enter logs or exceptions."""


def digest(value: bytes | bytearray) -> str:
    return hashlib.sha256(value).hexdigest()


def response(
    outcome: str, reason: str, doc: int | None = None, practice: int | None = None
) -> dict[str, str | int | None]:
    return {"outcome": outcome, "reason": reason, "document_id": doc, "practice_id": practice}


async def signed_body(request: Request, audience: str = "", max_body: int = MAX_BODY) -> bytes:
    """Stamp, body bound and HMAC of the issued-document door; the key is ISSUED_EVISA_GRANT_KEY."""
    secret = os.getenv("ISSUED_EVISA_GRANT_KEY", "")
    if len(secret) < 32:
        raise HTTPException(503, "Issued visa workflow disabled")
    stamp = request.headers.get("X-Issued-Evisa-Time", "")
    if not re.fullmatch(r"[0-9]{10}", stamp) or abs(time.time() - int(stamp)) > 120:
        raise HTTPException(403, "Invalid grant")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > max_body:
            raise HTTPException(413, "Grant too large")
        body.extend(chunk)
    expected = hmac.new(
        secret.encode(), (audience + stamp + "." + digest(body)).encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("X-Issued-Evisa-Signature", "")):
        raise HTTPException(403, "Invalid grant")
    return bytes(body)


async def signed_pdf(request: Request, model: type[BaseModel], group_env: str) -> tuple[Any, bytes]:
    group = os.getenv(group_env, "")
    if not re.fullmatch(r"[a-f0-9]{64}", group) or len(os.getenv("ISSUED_EVISA_GRANT_KEY", "")) < 32:
        raise HTTPException(503, "Issued visa workflow disabled")
    if group_env != "ISSUED_EVISA_GROUP_SHA256" and group == os.getenv("ISSUED_EVISA_GROUP_SHA256"):
        raise HTTPException(503, "Overlapping issued-document sources")
    audience = "POST /api/crm/internal/stay-permits/reconcile\n" if group_env == "ISSUED_STAY_PERMIT_GROUP_SHA256" else ""
    body = await signed_body(request, audience)
    try:
        instruction = model.model_validate_json(body)
        data = base64.b64decode(instruction.file_content, validate=True)
        if not data or len(data) > final.MAX_BYTES:
            raise ValueError()
    except (ValidationError, ValueError):
        raise HTTPException(422, "Invalid issued visa request") from None
    if not hmac.compare_digest(instruction.group_hash, group):
        raise HTTPException(403, "Group not granted")
    return instruction, data


async def authenticated_request(request: Request) -> tuple[Instruction, bytes, dict[str, str]]:
    instruction, data = await signed_pdf(request, Instruction, "ISSUED_EVISA_GROUP_SHA256")
    try:
        grant = await asyncio.to_thread(read_grant, data, instruction.vision_fields)
    except ValueError:
        raise HTTPException(422, "Unverified issued visa") from None
    return instruction, data, grant


def token(grant: dict[str, str], columns: tuple[str, ...]) -> str:
    return digest(json.dumps([grant[k] for k in columns], separators=(",", ":")).encode())


@cache
def issued_services() -> dict[str, str]:
    with Path(__file__).with_name("delivery_catalog.csv").open(encoding="utf-8", newline="") as f:
        return {
            r["service_code"]: r["service"]
            for r in csv.DictReader(f)
            if r["bonus_trigger"] == "electronic_visa_issued"
        }


def compatible(code: str, visa_type: str) -> bool | None:
    title = issued_services().get("visa_b1_voa" if code == "visa_voa" else code, "").upper()
    if not title:
        return False
    indexes = set(re.findall(r"\b[A-E]\d{1,2}[A-Z]?\b", title))
    for pref, left, right in re.findall(r"\b([A-E]\d{1,2})([A-Z])\s*[&,/]\s*([A-Z])\b", title):
        indexes.update([pref + left, pref + right])
    if code.startswith("kitas_dependent_") and code.endswith("_offshore"):
        indexes.update(["E31E", "E31B"])
    return visa_type in indexes if indexes else None


def norm_pp(value: str | None) -> str:
    return "".join(normalized(value).split())


def calendar(x: date | datetime | None) -> date | None:
    if isinstance(x, datetime):
        return x.astimezone(final.WITA).date() if x.tzinfo else x.date()
    if isinstance(x, date):
        return x
    return None


def sql_normalized(column: str, *, remove_spaces: bool = False) -> str:
    """Use the same whitespace repertoire as Python str.split, independent of libc/PG locale."""
    if column not in {"passport", "scan", "name", "v.visa_number", "visa_number", "ref", "sample"}:
        raise ValueError("unknown_constant_column")
    codepoints = (
        *range(9, 14),
        *range(28, 33),
        0x85,
        0xA0,
        0x1680,
        *range(0x2000, 0x200B),
        0x2028,
        0x2029,
        0x202F,
        0x205F,
        0x3000,
    )
    escapes = "".join(chr(92) + format(x, "04x") for x in codepoints)
    spaces = f"translate(coalesce({column},''),U&'{escapes}',repeat(' ',{len(codepoints)}))"
    clean = f"trim(regexp_replace({spaces},' +',' ','g'))"
    return (
        f"upper(normalize(replace({clean},' ',''),NFC) COLLATE \"C\")"
        if remove_spaces
        else f'upper(normalize({clean},NFC) COLLATE "C")'
    )


def drive_rate_limited(exc: HttpError) -> bool:
    try:
        reasons = json.loads(exc.content).get("error", {}).get("errors", [])
    except (TypeError, ValueError, AttributeError):
        return False
    return any(
        str(r.get("reason", "")).lower()
        in {"ratelimitexceeded", "userratelimitexceeded", "downloadquotaexceeded", "quotaexceeded"}
        for r in reasons
        if isinstance(r, dict)
    )


async def evidence_metadata(drive, file_id: str):
    try:
        return await drive.get_file_metadata(file_id, checksums=True)
    except HttpError as exc:
        if exc.resp.status == 404 or (exc.resp.status == 403 and not drive_rate_limited(exc)):
            raise Hold("identity_evidence_unavailable") from None
        raise


async def canonical_passport_page(conn, drive, owner, document_id, fingerprint, *, unique=False):
    # The private signed Vision reader attests the check digits of this exact file.
    pages = await conn.fetch(
        """SELECT id,file_id FROM documents WHERE client_id=$1 AND family_member_id IS NOT DISTINCT FROM $2::bigint
        AND document_type ~* '^(passport|passport[ _](bio_page|copy|new|baru)|photo passport|family passport|passport family)$'
        AND deleted_at IS NULL AND NOT coalesce(is_archived,false) AND coalesce(status,'') NOT IN ('deleted','rejected')
        AND (family_member_id IS NOT NULL OR document_type !~* 'family') ORDER BY id""",
        *owner,
    )
    if unique and len(pages) != 1:
        return False
    row = next((p for p in pages if p["id"] == document_id and p["file_id"]), None)
    if not row:
        return False
    meta = await evidence_metadata(drive, row["file_id"])
    return (
        row["file_id"]
        if meta.get("trashed") is False and meta.get("md5Checksum") == fingerprint
        else None
    )


async def copied_card(conn, req, grant, target, others, drive):
    """Discount only a circular OCR observation, never a conflicting identity or a case."""
    proof = req.copied_grant_image
    owner = (req.client_id, req.family_member_id)
    if not req.practice_id or owner[1] is not None or len(others) != 1:
        raise Hold("copied_grant_scope_changed")
    other, member = next(iter(others))
    if member is not None or other == owner[0]:
        raise Hold("copied_grant_scope_changed")
    born = date.fromisoformat(grant["birth_date"])
    if (
        normalized(target["name"]) != grant["name"]
        or norm_pp(target["passport"]) != grant["passport"]
        or {calendar(target[k]) for k in ("dob", "dob2")} - {None} != {born}
    ):
        raise Hold("copied_grant_recipient_changed")

    # The other card was made by the mirror, has no business of its own and its
    # sole evidence file is the image from which its OCR fields were populated.
    row = await conn.fetchrow(
        """SELECT d.file_id, c.full_name, c.passport_number, c.passport_ocr_data->'raw_response'->>'full_name' scan_name,
           c.passport_ocr_data->'raw_response'->>'passport_number' scan_passport,
           c.passport_ocr_data->'raw_response'->>'date_of_birth' scan_birth
           FROM clients c JOIN documents d ON d.client_id=c.id
           WHERE c.id=$1 AND c.deleted_at IS NULL AND c.created_by='wa-mirror-crm-writer@balizero.com'
           AND d.id=$2 AND d.family_member_id IS NULL AND d.practice_id IS NULL
           AND d.document_type='passport' AND d.deleted_at IS NULL AND NOT coalesce(d.is_archived,false)
           AND coalesce(d.status,'') NOT IN ('deleted','rejected') AND d.verified_at IS NULL
           AND d.file_id=c.passport_ocr_data->>'file_id'
           AND (c.date_of_birth=$8 OR c.birth_date=$8)
           AND (c.date_of_birth IS NULL OR c.date_of_birth=$8) AND (c.birth_date IS NULL OR c.birth_date=$8)
           AND NOT EXISTS(SELECT 1 FROM documents x WHERE x.client_id=c.id AND x.id<>d.id)
           AND NOT EXISTS(SELECT 1 FROM practices p WHERE p.client_id=c.id)
           AND NOT EXISTS(SELECT 1 FROM client_family_members f WHERE f.client_id=c.id)
           AND NOT EXISTS(SELECT 1 FROM related_subject_link_reviews l WHERE l.client_id=c.id)
           AND NOT EXISTS(SELECT 1 FROM crm_audit_log a WHERE a.entity_type='client' AND a.entity_id=c.id)
           AND NOT EXISTS(SELECT 1 FROM visa_records v WHERE v.client_id=c.id)
           AND EXISTS(SELECT 1 FROM crm_audit_log a WHERE a.entity_type='client' AND a.entity_id=$3
             AND a.change_type='create' AND a.timestamp<c.created_at AND (a.timestamp AT TIME ZONE 'Asia/Makassar')::date<$4
             AND a.new_state->>'full_name'=$5 AND a.new_state->>'passport_number'=$6
             AND a.new_state->>'date_of_birth'=$7)""",
        other,
        proof.document_id,
        owner[0],
        date.fromisoformat(grant["issue_date"]),
        target["name"],
        target["passport"],
        grant["birth_date"],
        born,
    )
    if (
        not row
        or not normalized(row["full_name"])
        or normalized(row["full_name"]) == grant["name"]
        or normalized(row["scan_name"]) != grant["name"]
        or norm_pp(row["scan_passport"]) != grant["passport"]
        or norm_pp(row["passport_number"]) != grant["passport"]
        or row["scan_birth"] != grant["birth_date"]
    ):
        raise Hold("copied_grant_provenance_changed")
    # The authenticated Vision reader compared the labelled fields of these
    # exact image bytes with the grant; Drive must still attest the same bytes.
    meta = await evidence_metadata(drive, row["file_id"])
    if (
        meta.get("trashed") is not False
        or meta.get("mimeType") not in {"image/png", "image/jpeg"}
        or meta.get("sha256Checksum") != proof.sha256
    ):
        raise Hold("copied_grant_image_changed")
    return (other, None)


async def historical_ocr_subject(conn, req, grant, target, people, possible, drive):
    """A known family member's automatic OCR can explain the entire current contradiction."""
    owner = (req.client_id, None)
    source = req.foreign_ocr_source
    if (
        req.action != "repair"
        or req.family_member_id is not None
        or not req.practice_id
        or possible != {owner}
        or normalized(target["name"]) != grant["name"]
        or not req.passport_document_id
        or not req.passport_document_md5
        or source.document_id == req.passport_document_id
        or source.md5 == req.passport_document_md5
        or not grant.get("passport_expiry")
    ):
        raise Hold("historical_passport_scope_changed")
    member = next((p for p in people if (p["cid"], p["fid"]) == (owner[0], source.member_id)), None)
    member_name = normalized(member["name"]) if member else ""
    if (
        not member_name
        or member_name == grant["name"]
        or digest(member_name.encode()) != source.member_name_hash
    ):
        raise Hold("historical_passport_member_changed")

    ocr = await conn.fetchrow(
        """SELECT passport_ocr_data->>'file_id' file_id,
           passport_ocr_data->'raw_response'->>'full_name' name,
           passport_ocr_data->'raw_response'->>'passport_number' passport,
           passport_ocr_data->'raw_response'->>'date_of_birth' born,
           passport_ocr_data->'raw_response'->>'expiry_date' expiry
           FROM clients WHERE id=$1 AND deleted_at IS NULL
           AND passport_ocr_data->'auto_triggered'='true'::jsonb
           AND jsonb_typeof(passport_ocr_data->'raw_response'->'full_name')='string'""",
        req.client_id,
    )
    if not ocr or not normalized(ocr["name"]) or normalized(ocr["name"]) == grant["name"]:
        raise Hold("historical_ocr_source_changed")
    # A transcription is not the authority for the family member's name. Treat
    # a transcription naming a third registered person as competing evidence.
    ocr_name = normalized(ocr["name"])
    if ocr_name != member_name:
        names = await conn.fetch(
            f"""SELECT name FROM (
                SELECT full_name AS name FROM clients WHERE deleted_at IS NULL
                UNION ALL SELECT f.full_name FROM client_family_members f JOIN clients c
                ON c.id=f.client_id WHERE c.deleted_at IS NULL) holders
                WHERE {sql_normalized("name")}=$1 OR octet_length(name)<>char_length(name)
                ORDER BY name COLLATE "C" """,
            ocr_name,
        )
        if any(normalized(row["name"]) == ocr_name for row in names):
            raise Hold("historical_ocr_names_another_holder")
    foreign = norm_pp(ocr["passport"])
    current_births = {str(target[k]) for k in ("dob", "dob2") if target[k]}
    if (
        not foreign
        or foreign == grant["passport"]
        or foreign != norm_pp(target["passport"])
        or foreign != norm_pp(target["scan"])
        or not ocr["born"]
        or current_births != {ocr["born"]}
        or not ocr["expiry"]
        or str(target["passport_expiry"] or "") != ocr["expiry"]
        or norm_pp(member["passport"]) != foreign
        or str(member["passport_expiry"] or "") != ocr["expiry"]
        or (member["dob"] and str(member["dob"]) != ocr["born"])
        or digest(
            json.dumps(
                [member_name, foreign, ocr["born"], ocr["expiry"]], separators=(",", ":")
            ).encode()
        )
        != source.member_identity_hash
    ):
        raise Hold("historical_ocr_identity_changed")

    # Check both sides of the client history. A third identity or an incomplete
    # passport-bearing snapshot cannot be explained by the attested OCR source.
    history = await conn.fetch(
        """SELECT a.change_type, (a.timestamp AT TIME ZONE 'Asia/Makassar')::date as changed,
           h.side, h.state ? 'passport_number' has_passport, h.state->>'full_name' name,
           h.state->>'passport_number' passport, h.state->>'date_of_birth' dob,
           h.state->>'birth_date' dob2, h.state->>'passport_expiry' expiry
           FROM crm_audit_log a CROSS JOIN LATERAL
           (VALUES ('old',a.old_state),('new',a.new_state)) h(side,state)
           WHERE a.entity_type='client' AND a.entity_id=$1 ORDER BY a.timestamp,a.id,h.side""",
        req.client_id,
    )
    issued = date.fromisoformat(grant["issue_date"])
    created = 0
    for row in history:
        creation = row["side"] == "new" and row["change_type"] == "create"
        if not row["has_passport"] and not creation:
            if row["name"] is not None and normalized(row["name"]) != grant["name"]:
                raise Hold("historical_passport_audit_conflict")
            continue
        born = {d for d in (row["dob"], row["dob2"]) if d}
        original = (
            norm_pp(row["passport"]) == grant["passport"]
            and born == {grant["birth_date"]}
            and row["expiry"] == grant["passport_expiry"]
        )
        copied = (
            norm_pp(row["passport"]) == foreign
            and born == {ocr["born"]}
            and row["expiry"] == ocr["expiry"]
        )
        if normalized(row["name"]) != grant["name"] or not (original or copied):
            raise Hold("historical_passport_audit_conflict")
        if creation:
            if not original or not row["changed"] or row["changed"] >= issued:
                raise Hold("historical_passport_creation_unverified")
            created += 1
    if created != 1:
        raise Hold("historical_passport_creation_unverified")
    holder_file = await canonical_passport_page(
        conn, drive, owner, req.passport_document_id, req.passport_document_md5
    )
    foreign_file = await canonical_passport_page(
        conn, drive, (owner[0], source.member_id), source.document_id, source.md5
    )
    if (
        not holder_file
        or not foreign_file
        or holder_file == foreign_file
        or foreign_file != ocr["file_id"]
    ):
        raise Hold("historical_passport_files_changed")


async def verified_subject(conn, req, g, drive):
    # Any non-ASCII card reaches the Python comparison: PostgreSQL upper() need not
    # expand characters such as sharp S and C collation does not fold accented names.
    # ASCII discovery uses C collation, including on a database with Turkish casing.
    people = await conn.fetch(
        f"""SELECT * FROM (SELECT c.id cid,NULL::bigint fid,c.full_name name,c.passport_number passport,c.passport_expiry,
            c.date_of_birth dob,c.birth_date dob2,c.passport_ocr_data->'raw_response'->>'passport_number' scan
            FROM clients c WHERE c.deleted_at IS NULL
            UNION ALL SELECT f.client_id,f.id,f.full_name,f.passport_number,f.passport_expiry,f.date_of_birth,NULL,NULL
            FROM client_family_members f JOIN clients c ON c.id=f.client_id WHERE c.deleted_at IS NULL) person
            WHERE cid=$1 OR {sql_normalized("passport", remove_spaces=True)}=$2
            OR {sql_normalized("scan", remove_spaces=True)}=$2
            OR {sql_normalized("name")}=$3
            OR octet_length(name) <> char_length(name)
            OR octet_length(passport) <> char_length(passport)
            OR octet_length(scan) <> char_length(scan)
            ORDER BY cid,fid NULLS FIRST""",
        req.client_id,
        g["passport"],
        g["name"],
    )
    owner = (req.client_id, req.family_member_id)
    possible = set()
    strong = set()
    competing_cards = set()
    target = None
    born = date.fromisoformat(g["birth_date"])
    for p in people:
        subject = (p["cid"], p["fid"])
        numbers = norm_pp(p["passport"])
        names = normalized(p["name"]) == g["name"]
        if subject == owner:
            target = p
        if names or numbers == g["passport"] or norm_pp(p["scan"]) == g["passport"]:
            possible.add(subject)
        dates = {calendar(p["dob"]), calendar(p["dob2"])} - {None}
        # Missing evidence on a second matching card cannot select the more populated one.
        # A competing card is not an eligible recipient until it has its own positive proof.
        scan = norm_pp(p["scan"])
        coherent = (
            (not numbers or numbers == g["passport"])
            and (not scan or scan == g["passport"])
            and (not dates or dates == {born})
            and (
                not p.get("passport_expiry")
                or not g.get("passport_expiry")
                or str(p["passport_expiry"]) == g["passport_expiry"]
            )
        )
        if coherent and subject in possible:
            competing_cards.add(subject)
        if (
            coherent
            and names
            and numbers == g["passport"]
            and (
                dates == {born}
                or (
                    not dates
                    and g.get("passport_expiry")
                    and str(p.get("passport_expiry") or "") == g["passport_expiry"]
                )
            )
        ):
            strong.add(subject)
    if target is None:
        raise Hold("subject_unavailable")
    if (req.foreign_ocr_source or req.renewal_evidence) and (
        (req.foreign_ocr_source and req.renewal_evidence)
        or req.copied_grant_image
        or req.full_passport_page
        or req.household_document_id
        or req.household_document_md5
        or req.household_name_hash
        or req.prior_visa_file_id
        or req.prior_visa_md5
        or req.registered_member_page
        or getattr(req, "family_invoice", None)
    ):
        raise Hold("conflicting_issuer_evidence")
    if req.renewal_evidence is not None:
        if possible != {owner} or not await verified_renewal(conn, drive, req, g, target, people):
            raise Hold("passport_renewal_not_verified")
        return owner, possible, {owner}
    if req.foreign_ocr_source is not None:
        await historical_ocr_subject(conn, req, g, target, people, possible, drive)
        return owner, possible, {owner}
    if target["scan"] and norm_pp(target["scan"]) != g["passport"]:
        raise Hold("registered_passport_evidence_differs")
    if req.family_invoice is not None:
        if (
            req.copied_grant_image
            or req.full_passport_page
            or req.household_document_id
            or req.household_document_md5
            or req.household_name_hash
            or req.prior_visa_file_id
            or req.prior_visa_md5
            or req.registered_member_page
            or req.passport_document_id
            or req.passport_document_md5
            or getattr(req, "foreign_ocr_source", None)
            or getattr(req, "renewal_evidence", None)
        ):
            raise Hold("conflicting_issuer_evidence")
        if not await verified_family_invoice(conn, drive, req, g, target, people, possible):
            raise Hold("family_invoice_not_verified")
        return owner, possible, {owner}
    expiry_differs = bool(
        target.get("passport_expiry")
        and g.get("passport_expiry")
        and str(target["passport_expiry"]) != g["passport_expiry"]
    )
    page_verified = False
    if req.full_passport_page:
        if not (
            req.passport_document_id
            and req.passport_document_md5
            and normalized(target["name"]) == g["name"]
            and norm_pp(target["passport"]) == g["passport"]
            and all(not target[k] or calendar(target[k]) == born for k in ("dob", "dob2"))
        ):
            raise Hold("passport_page_subject_changed")
        page_verified = await canonical_passport_page(
            conn, drive, owner, req.passport_document_id, req.passport_document_md5
        )
        if not page_verified:
            raise Hold("passport_page_subject_changed")
        strong.add(owner)
        parent = (owner[0], None)
        if req.household_document_id:
            card = next((p for p in people if (p["cid"], p["fid"]) == parent), None)
            if (
                owner[1] is None
                or not card
                or not normalized(card["name"])
                or normalized(card["name"]) == g["name"]
                or digest(normalized(card["name"]).encode()) != req.household_name_hash
                or not req.household_document_md5
                or req.household_document_md5 == req.passport_document_md5
                or req.household_document_id == req.passport_document_id
            ):
                raise Hold("competing_household_passport_unverified")
            parent_file = await canonical_passport_page(
                conn,
                drive,
                parent,
                req.household_document_id,
                req.household_document_md5,
                unique=True,
            )
            if not parent_file or parent_file == page_verified:
                raise Hold("competing_household_passport_unverified")
            competing_cards.discard(parent)
    if expiry_differs and not page_verified:
        raise Hold("registered_passport_evidence_differs")
    if req.registered_member_page is not None:
        page = req.registered_member_page
        # The physical page establishes the missing birth evidence. Only Kita can
        # establish the relationship, using the very same registered passport.
        matching_numbers = {
            (p["cid"], p["fid"])
            for p in people
            if g["passport"] in {norm_pp(p["passport"]), norm_pp(p["scan"])}
        }
        if (
            not owner[1]
            or normalized(target["name"]) != g["name"]
            or norm_pp(target["passport"]) != g["passport"]
            or target["dob"]
            or target["dob2"]
            or matching_numbers != {owner}
            or competing_cards != {owner}
            or not matches_grant(page, g)
        ):
            raise Hold("independent_member_passport_changed")
        strong.add(owner)
    if (
        owner not in strong
        and req.prior_visa_file_id
        and req.prior_visa_md5
        and normalized(target["name"]) == g["name"]
        and norm_pp(target["passport"]) == g["passport"]
        and not target["dob"]
        and not target["dob2"]
        and (not target["scan"] or norm_pp(target["scan"]) == g["passport"])
        and (
            not target.get("passport_expiry")
            or not g.get("passport_expiry")
            or str(target["passport_expiry"]) == g["passport_expiry"]
        )
    ):
        # An earlier company-owned official grant corroborates the passport's birth date.
        # The selected card supplies the exact name and passport; another subject's
        # registered file is never used as this person's independent evidence.
        if await conn.fetchval(
            """SELECT EXISTS(SELECT 1 FROM documents WHERE file_id=$1
              AND deleted_at IS NULL AND (client_id IS DISTINCT FROM $2 OR
              family_member_id IS DISTINCT FROM $3::bigint))""",
            req.prior_visa_file_id,
            *owner,
        ):
            raise Hold("prior_document_assigned_elsewhere")
        meta = await evidence_metadata(drive, req.prior_visa_file_id)
        parents = meta.get("parents") or []
        seen = set()
        while parents:
            if len(parents) != 1 or parents[0] in seen or len(seen) >= 32:
                raise Hold("prior_document_location_ambiguous")
            parent = parents[0]
            seen.add(parent)
            if await conn.fetchval(
                """SELECT EXISTS (SELECT 1 FROM clients WHERE id<>$1
                    AND deleted_at IS NULL AND google_drive_folder_id=$2)""",
                req.client_id,
                parent,
            ):
                raise Hold("prior_document_assigned_elsewhere")
            parent_meta = await evidence_metadata(drive, parent)
            parents = parent_meta.get("parents") or []
        if (
            meta.get("trashed") is False
            and meta.get("mimeType") == "application/pdf"
            and meta.get("md5Checksum") == req.prior_visa_md5
            and 0 < int(meta.get("size") or 0) <= final.MAX_BYTES
            and any(
                o.get("emailAddress", "").lower().endswith("@balizero.com")
                for o in meta.get("owners", [])
            )
        ):
            try:
                other = await asyncio.to_thread(
                    read_grant, await drive.download_file_content(req.prior_visa_file_id)
                )
            except ValueError:
                raise Hold("prior_grant_unverified") from None
            except HttpError as exc:
                if exc.resp.status == 404 or (
                    exc.resp.status == 403 and not drive_rate_limited(exc)
                ):
                    raise Hold("prior_document_unavailable") from None
                raise
            if (
                all(other[k] == g[k] for k in ("passport", "name", "birth_date"))
                and other["visa_number"] != g["visa_number"]
                and other["reference"] != g["reference"]
                and other["issue_date"] <= g["issue_date"]
            ):
                strong.add(owner)
    if owner not in strong and req.passport_document_id and req.passport_document_md5:
        row = await conn.fetchrow(
            """SELECT file_id,document_type FROM documents WHERE id=$1 AND client_id=$2
            AND family_member_id IS NOT DISTINCT FROM $3::bigint AND deleted_at IS NULL
            AND NOT COALESCE(is_archived,false) AND COALESCE(status,'') NOT IN ('deleted','rejected') FOR SHARE""",
            req.passport_document_id,
            *owner,
        )
        # The signed worker attests the MRZ and printed name/DOB of these exact bytes.
        if (
            row
            and re.fullmatch(
                r"(?i)(?:passport(?:[ _](?:bio_page|copy|baru|new|old|family))?|photo passport|family passport|old_passport)",
                row["document_type"] or "",
            )
            and (owner[1] is not None or "family" not in row["document_type"].lower())
            and row["file_id"]
        ):
            meta = await evidence_metadata(drive, row["file_id"])
            dates = {calendar(target["dob"]), calendar(target["dob2"])} - {None}
            if (
                meta.get("trashed") is False
                and meta.get("md5Checksum") == req.passport_document_md5
                and (
                    normalized(target["name"]) == g["name"]
                    or (
                        dates == {born}
                        and norm_pp(target["passport"]) == g["passport"]
                        and len(
                            [
                                p
                                for p in people
                                if p["cid"] == owner[0] and norm_pp(p["passport"]) == g["passport"]
                            ]
                        )
                        == 1
                    )
                )
                and (not target["scan"] or norm_pp(target["scan"]) == g["passport"])
                and (not dates or dates == {born})
                and (not target["passport"] or norm_pp(target["passport"]) == g["passport"])
            ):
                possible.add(owner)
                strong.add(owner)
    if owner not in strong:
        # A reviewed registry relationship is usable only with independent passport-page birth evidence.
        from backend.services.crm.related_birth_dates import confirmed_passport_relations

        records = await confirmed_passport_relations(conn, req.client_id, g["passport"], born)
        target_dates = {calendar(target["dob"]), calendar(target["dob2"])} - {None}
        if (not target_dates or target_dates == {born}) and (
            not target["passport"] or norm_pp(target["passport"]) == g["passport"]
        ):
            for r in records:
                if g["name"] not in {normalized(v) for v in (r["display_name"], *r["aliases"])}:
                    continue
                members = [
                    p["fid"]
                    for p in people
                    if p["cid"] == owner[0] and p["fid"] and norm_pp(p["passport"]) == g["passport"]
                ]
                if (r["relation"] == "self" and owner[1] is None) or (
                    r["relation"] in ("child", "spouse") and members == [owner[1]]
                ):
                    possible.add(owner)
                    strong.add(owner)
    if owner not in strong:
        raise Hold("passport_identity_not_verified")
    contenders = strong | competing_cards
    if req.copied_grant_image:
        if strong != {owner}:
            raise Hold("copied_grant_competing_identity")
        contenders.remove(await copied_card(conn, req, g, target, contenders - {owner}, drive))
    return owner, possible, contenders


async def checked_case(conn, req, g, owner, possible, contenders):
    ids = sorted({s[0] for s in possible})
    cases = await conn.fetch(
        f"""SELECT p.id,p.client_id,p.family_member_id,p.assigned_to,p.client_visible,
        p.status,p.payment_status,t.code,t.name,t.category,p.start_date,p.inquiry_date,
        (p.created_at AT TIME ZONE 'Asia/Makassar')::date created,p.completion_date,p.actual_completion_date,
        (SELECT max((l.changed_at AT TIME ZONE 'Asia/Makassar')::date) FROM practice_status_log l
         WHERE l.practice_id=p.id AND l.new_status='completed') completed,
        array_remove(ARRAY[p.metadata->>'application_reference',p.custom_fields->>'application_reference',
        p.metadata->>'application_number',p.custom_fields->>'application_number',
        p.metadata->>'application_reference_number',p.custom_fields->>'application_reference_number'],NULL) refs,
        EXISTS(SELECT 1 FROM visa_records v WHERE v.practice_id=p.id AND {sql_normalized("v.visa_number")}=$2) visa_record
        FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
        WHERE p.client_id=ANY($1::integer[]) OR EXISTS (
            SELECT 1 FROM unnest(ARRAY[p.metadata->>'application_reference',p.custom_fields->>'application_reference',
            p.metadata->>'application_number',p.custom_fields->>'application_number',
            p.metadata->>'application_reference_number',p.custom_fields->>'application_reference_number']) ref
            WHERE {sql_normalized("ref")}=$3) ORDER BY p.id""",
        ids,
        g["visa_number"],
        g["reference"],
    )
    issued = date.fromisoformat(g["issue_date"])
    explicit = []
    window = []
    for p in cases:
        allowed = compatible(p["code"], g["visa_type"])
        refs = {normalized(s) for s in p["refs"] if s}
        if (
            p["status"] != "cancelled"
            and g["reference"] in refs
            and (
                refs != {g["reference"]}
                or (p["client_id"], p["family_member_id"]) not in possible
                or allowed is False
                or (req.practice_id is not None and p["id"] != req.practice_id)
            )
        ):
            raise Hold("conflicting_application_reference")
        if (
            p["status"] == "cancelled"
            or (p["client_id"], p["family_member_id"]) not in possible
            or allowed is False
        ):
            continue
        if refs and refs != {g["reference"]}:
            continue
        if refs or p["visa_record"]:
            explicit.append(p)
            continue
        starts = [v for k in ("created", "inquiry_date", "start_date") if (v := calendar(p[k]))]
        ends = [
            v
            for k in ("completed", "completion_date", "actual_completion_date")
            if (v := calendar(p[k]))
        ]
        if (
            starts
            and min(starts) <= issued
            and (
                (p["status"] == "completed" and ends and issued <= min(ends))
                or final.normalize_state(p["status"])
                in ("inquiry", "waiting_documents", "sending_invoice", "on_process")
            )
        ):
            window.append(p)
    if len(contenders) > 1 and not explicit:
        # A single candidate by time is insufficient for duplicate cards. Each other
        # card must have its own documented, differently typed visa business and
        # no case of the issued type that could identify it instead.
        for other in contenders - {owner}:
            others = [
                p
                for p in cases
                if (p["client_id"], p["family_member_id"]) == other
                and p["status"] != "cancelled"
                and ("visa_b1_voa" if p["code"] == "visa_voa" else p["code"]) in issued_services()
            ]
            if not others or any(
                compatible(p["code"], g["visa_type"]) is not False for p in others
            ):
                raise Hold("duplicate_subject_needs_case_evidence")
    candidates = explicit or window
    if (
        not explicit
        and len(contenders) == 1
        and owner[1] is not None
        and all(
            p["client_id"] == owner[0] and p["family_member_id"] in (None, owner[1]) for p in window
        )
    ):
        family_cases = [p for p in window if p["family_member_id"] == owner[1]]
        if family_cases:
            candidates = family_cases
    if await conn.fetchval(
        f"""SELECT EXISTS (SELECT 1 FROM visa_records v LEFT JOIN practices p ON p.id=v.practice_id
            WHERE {sql_normalized("v.visa_number")}=$1 AND ((v.practice_id IS NULL AND v.client_id IS DISTINCT FROM $2)
            OR (v.practice_id IS NOT NULL AND (p.client_id IS DISTINCT FROM $2 OR
            p.family_member_id IS DISTINCT FROM $3::bigint))))""",
        g["visa_number"],
        *owner,
    ):
        raise Hold("visa_record_on_other_subject")
    if req.practice_id is None:
        if getattr(req, "family_invoice", None) and candidates:
            raise Hold("family_invoice_requires_case_proof")
        if (
            len(contenders) != 1
            or req.action != "archive_only"
            or any((p["client_id"], p["family_member_id"]) != owner for p in explicit)
        ):
            raise Hold("practice_or_identity_ambiguous")
        return None
    if (
        len(candidates) != 1
        or (not explicit and not compatible(candidates[0]["code"], g["visa_type"]))
        or candidates[0]["id"] != req.practice_id
        or (candidates[0]["client_id"], candidates[0]["family_member_id"]) != owner
    ):
        raise Hold("practice_destination_changed")
    return {**candidates[0], "status": final.normalize_state(candidates[0]["status"])}


async def destination(conn, req, drive):
    client = await conn.fetchrow(
        "SELECT google_drive_folder_id root,client_type typ FROM clients WHERE id=$1 AND deleted_at IS NULL FOR SHARE",
        req.client_id,
    )
    if not client or not client["root"]:
        raise Hold("missing_client_drive_root")
    if await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM clients WHERE id<>$1 AND deleted_at IS NULL AND google_drive_folder_id=$2)",
        req.client_id,
        client["root"],
    ):
        raise Hold("shared_client_drive_root")
    root = await drive.get_file_metadata(client["root"])
    try:
        layout = physical_root_layout(
            root,
            client["root"],
            client["typ"],
            individuals_parent=settings.gdrive_individuals_folder_id,
            companies_parent=settings.gdrive_companies_folder_id,
        )
    except ValueError:
        raise Hold("unverified_client_drive_layout") from None
    if layout != "individual":
        raise Hold("no_verified_immigration_folder")
    canonical = folder_for_category("immigration", layout)
    names = [
        canonical,
        *[alias for alias, target in INDIVIDUAL_ALIASES.items() if target == canonical],
    ]
    candidates = []
    for name in names:
        try:
            entry = await drive.find_folder(name, client["root"])
        except RuntimeError as exc:
            if str(exc) in {
                "Ambiguous Drive folder name",
                "Drive destination is not a physical folder",
            }:
                raise Hold("immigration_folder_ambiguous_or_missing") from None
            raise
        if entry:
            candidates.append(entry["id"])
    if len(set(candidates)) != 1:
        raise Hold("immigration_folder_ambiguous_or_missing")
    folder = await drive.get_file_metadata(candidates[0])
    if (
        folder.get("trashed") is not False
        or folder.get("parents") != [client["root"]]
        or folder.get("mimeType") != "application/vnd.google-apps.folder"
    ):
        raise Hold("unverified_immigration_folder")
    return candidates[0]


async def existing_receipt(conn, key, visa_key, binding, req, folder):
    row = await conn.fetchrow(
        "SELECT * FROM issued_visa_receipts WHERE emission_key=$1 OR visa_key=$2 FOR UPDATE",
        key,
        visa_key,
    )
    if row:
        if (
            row["emission_key"],
            row["holder_binding"],
            row["client_id"],
            row["family_member_id"],
            row["folder_id"],
        ) != (key, binding, req.client_id, req.family_member_id, folder):
            raise Hold("existing_issuance_conflict")
        if row["practice_id"] and row["practice_id"] != req.practice_id:
            raise Hold("existing_practice_conflict")
        return dict(row)
    return None


async def reserved_file(conn, key, visa_key, binding, req, folder, sha, fid):
    row = await existing_receipt(conn, key, visa_key, binding, req, folder)
    if row:
        return row
    if not fid:
        raise Hold("reservation_changed")
    created = await conn.fetchrow(
        """INSERT INTO issued_visa_receipts(emission_key,visa_key,holder_binding,
        client_id,family_member_id,practice_id,folder_id,file_id,sha256) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
        ON CONFLICT(file_id) DO NOTHING RETURNING *""",
        key,
        visa_key,
        binding,
        req.client_id,
        req.family_member_id,
        None,
        folder,
        fid,
        sha,
    )
    if not created:
        raise Hold("file_reserved_for_another_issuance")
    return dict(created)


async def store_original(drive, r, data, *, file_label="Electronic Visa"):
    try:
        meta = await drive.get_file_metadata(r["file_id"], checksums=True)
    except HttpError as e:
        if e.resp.status != 404:
            raise
        if digest(data) != r["sha256"]:
            raise Hold("original_bytes_needed_for_retry")
        try:
            await drive.upload_file_to_folder(
                r["folder_id"],
                data,
                file_label + " " + r["emission_key"][:16] + ".pdf",
                "application/pdf",
                reserved_file_id=r["file_id"],
            )
        except HttpError as err:
            if err.resp.status != 409:
                raise
        meta = await drive.get_file_metadata(r["file_id"], checksums=True)
    if (
        meta.get("trashed") is not False
        or meta.get("parents") != [r["folder_id"]]
        or meta.get("mimeType") != "application/pdf"
        or meta.get("sha256Checksum") != r["sha256"]
    ):
        raise Hold("stored_bytes_or_folder_changed")
    return meta


async def write_slot(conn, p, document_id, g, sha, actor, *, key=SLOT):
    view = await final.state(conn, p)
    slot = final.slot_for(view, key)
    if slot["document_id"] or slot["waiver_reason"]:
        raise Hold("final_slot_occupied")
    repairing = p["status"] == "completed"
    if repairing and not slot["can_repair"]:
        raise Hold("missing_permit_repair_unavailable")
    if not repairing:
        final.require_open(p)
    if await final.completed_company(conn, p, key, view, slot):
        raise Hold("company_bound_delivery")
    issued = final.issue_date(view, slot, date.fromisoformat(g["issue_date"]) if key == SLOT else None)
    await final.check_fingerprint(conn, p, key, sha, record=True)
    wrote = await conn.fetchval(
        """INSERT INTO practice_delivery_slots(practice_id,service_code,slot_key,document_id,updated_by,issued_on)
        VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(practice_id,slot_key) DO NOTHING RETURNING document_id""",
        p["id"],
        p["code"],
        key,
        document_id,
        actor,
        issued,
    )
    if wrote != document_id:
        raise Hold("final_slot_changed")
    if repairing:
        if view["legacy_proof"]:
            await final.earn_legacy_proof(conn, p, view, key, issued)
        await final.audit(conn, p["id"], actor, "Missing final permit repaired: " + key)
        return "repaired"
    await final.apply_document_milestone(
        conn, p, view, key, issued_on=issued, share_documents=False
    )
    await final.audit(conn, p["id"], actor, "Final document uploaded: " + key)
    await final.lock_slot_documents(conn, p["id"])
    updated = await final.state(conn, p)
    if not final.proof_kind(updated):
        if key != SLOT:
            return "slot_verified"
        raise Hold("issued_visa_not_final_proof")
    await conn.execute("SELECT set_config('nuzantara.issued_visa_silent','on',true)")
    await final.finish(conn, p, updated, actor, share_documents=False)
    return "completed"


async def slot_snapshot(conn, p):
    if not p:
        return None
    return await conn.fetchrow(
        """SELECT s.document_id,s.waiver_reason,d.file_id,d.client_id,d.family_member_id,
        d.practice_id,d.deleted_at,d.is_archived,d.status FROM practice_delivery_slots s
        LEFT JOIN documents d ON d.id=s.document_id WHERE s.practice_id=$1 AND s.slot_key=$2""",
        p["id"],
        SLOT,
    )


async def verified_slot(p, slot, g, sha, drive, folder):
    if not slot or (not slot["document_id"] and not slot["waiver_reason"]):
        return None
    if (
        not slot["file_id"]
        or slot["waiver_reason"]
        or slot["is_archived"]
        or slot["deleted_at"]
        or slot["status"] in {"deleted", "rejected"}
        or (slot["client_id"], slot["family_member_id"], slot["practice_id"])
        != (p["client_id"], p["family_member_id"], p["id"])
    ):
        raise Hold("occupied_final_slot")
    meta = await drive.get_file_metadata(slot["file_id"], checksums=True)
    if (
        meta.get("trashed") is not False
        or meta.get("mimeType") != "application/pdf"
        or meta.get("parents") != [folder]
    ):
        raise Hold("final_document_unreadable")
    if meta.get("sha256Checksum") != sha:
        if not 0 < int(meta.get("size") or 0) <= final.MAX_BYTES:
            raise Hold("occupied_final_slot")
        old = await drive.download_file_content(slot["file_id"])
        try:
            issued = await asyncio.to_thread(read_grant, old)
        except ValueError:
            raise Hold("occupied_final_slot") from None
        if any(
            issued[k] != g[k]
            for k in ("visa_number", "reference", "passport", "birth_date", "visa_type")
        ):
            raise Hold("occupied_final_slot")
    return slot["document_id"], meta.get("sha256Checksum")


async def existing_drive_pdf(drive, folder, g, sha):
    """Check existing original PDFs in the selected folder before reserving a new ID."""
    # The folder ID came from a verified Drive directory, never from the caller.
    found = []
    cursor = None
    while True:
        page = await asyncio.to_thread(
            drive.service.files()
            .list(
                q=f"'{folder}' in parents and trashed = false and mimeType = 'application/pdf'",
                fields="nextPageToken,files(id,sha256Checksum,size)",
                supportsAllDrives=True,
                includeItemsFromAllDrives=True,
                pageToken=cursor,
                pageSize=100,
            )
            .execute
        )
        for item in page.get("files", []):
            if item.get("sha256Checksum") == sha:
                found.append(item)
                continue
            if not 0 < int(item.get("size") or 0) <= final.MAX_BYTES:
                continue
            content = await drive.download_file_content(item["id"])
            try:
                other = await asyncio.to_thread(read_grant, content)
            except ValueError:
                continue
            if any(other[k] != g[k] for k in ("visa_number", "reference", "passport")):
                continue
            if other["birth_date"] != g["birth_date"] or other["visa_type"] != g["visa_type"]:
                raise Hold("existing_grant_disagrees")
            found.append(item)
        cursor = page.get("nextPageToken")
        if not cursor:
            break
    if len(found) > 1:
        raise Hold("multiple_drive_copies")
    return found[0] if found else None


async def ensure_document(conn, r, meta, req, p, actor, grant):
    rows = await conn.fetch(
        """SELECT id,file_id,client_id, family_member_id,practice_id,deleted_at,
        is_archived,status FROM documents WHERE file_id=$1 OR intake_idempotency_key=$2 FOR UPDATE""",
        r["file_id"],
        "issued-evisa:" + r["emission_key"],
    )
    pid = p["id"] if p else None
    if rows:
        if len(rows) != 1:
            raise Hold("multiple_document_rows")
        prior = rows[0]
        if (
            prior["file_id"] != r["file_id"]
            or prior["deleted_at"]
            or prior["is_archived"]
            or prior["status"] in ("deleted", "rejected")
            or (prior["client_id"], prior["family_member_id"])
            != (req.client_id, req.family_member_id)
            or prior["practice_id"] not in (None, pid)
        ):
            raise Hold("existing_document_subject_conflict")
        if prior["practice_id"] is None and pid is not None:
            await conn.execute(
                "UPDATE documents SET practice_id=$2,updated_at=now() WHERE id=$1 AND practice_id IS NULL",
                prior["id"],
                pid,
            )
        return prior["id"]
    if r["document_id"]:
        raise Hold("registered_document_disappeared")
    return await conn.fetchval(
        """INSERT INTO documents
        (client_id,family_member_id,practice_id,document_type,document_category,file_name,storage_type,file_id,
        file_url,google_drive_file_url,content_hash,mime_type,status,client_visible,uploaded_by,uploaded_source,intake_idempotency_key,issue_date,ocr_extracted_data)
        VALUES($1,$2,$3,'evisa','immigration',$4,'google_drive',$5,$6,$6,$7,'application/pdf','active',false,$8,'team',$9,$10,$11::text::jsonb) RETURNING id""",
        req.client_id,
        req.family_member_id,
        pid,
        meta["name"],
        r["file_id"],
        meta.get("webViewLink"),
        meta["md5Checksum"],
        actor,
        "issued-evisa:" + r["emission_key"],
        date.fromisoformat(grant["issue_date"]),
        json.dumps(
            {
                "raw_response": {
                    "visa_type": grant["visa_type"],
                    "visa_number": grant["visa_number"],
                    "application_reference": grant["reference"],
                },
                "source": "issued_visa_pdf",
            }
        ),
    )


async def resolve_live(conn, req, g, drive):
    owner, possible, contenders = await verified_subject(conn, req, g, drive)
    case = await checked_case(conn, req, g, owner, possible, contenders)
    if req.foreign_ocr_source is not None and (not case or case["status"] != "completed"):
        raise Hold("historical_passport_requires_completed_practice")
    return case


async def existing_outcome(conn, p, req, document_id, actor):
    if p["status"] == "completed":
        return response("already_delivered", "live_final_slot", document_id, p["id"])
    if req.action != "deliver" or p["payment_status"] != "paid" or p["status"] != "on_process":
        return response("linked", "existing_slot_awaiting_closure", document_id, p["id"])
    if not req.apply:
        return response("preview", "existing_proof_ready", document_id, p["id"])
    await final.lock_slot_documents(conn, p["id"])
    view = await final.state(conn, p)
    if not final.proof_kind(view):
        raise Hold("issued_visa_not_final_proof")
    await conn.execute("SELECT set_config('nuzantara.issued_visa_silent','on',true)")
    await final.finish(conn, p, view, actor, share_documents=False)
    return response("completed", "existing_proof_completed", document_id, p["id"])


@asynccontextmanager
async def issuance_lock(conn, visa_key):
    name = "issued-evisa:" + visa_key
    await conn.execute("SELECT pg_advisory_lock(hashtextextended($1,0))", name)
    try:
        yield
    finally:
        await conn.execute("SELECT pg_advisory_unlock(hashtextextended($1,0))", name)


async def check_recorded_destination(conn, pid, grant, fingerprints):
    if not fingerprints or any(
        not isinstance(s, str) or not re.fullmatch(r"[a-f0-9]{64}", s) for s in fingerprints
    ):
        raise Hold("missing_verified_file_hash")
    targets = await conn.fetch(
        f"""SELECT practice_id FROM practice_delivery_fingerprints WHERE sha256=ANY($1::text[])
            UNION SELECT practice_id FROM visa_records WHERE practice_id IS NOT NULL AND {sql_normalized("visa_number")}=$2
            ORDER BY practice_id""",
        sorted(fingerprints),
        grant["visa_number"],
    )
    if any(row["practice_id"] != pid for row in targets):
        raise Hold("other_recorded_practice")
    if pid is not None and await conn.fetchval(
        f"""SELECT EXISTS(SELECT 1 FROM visa_records WHERE practice_id=$1 AND {sql_normalized("visa_number")}<>'' AND {sql_normalized("visa_number")}<>$2
            UNION ALL SELECT 1 FROM practice_delivery_fingerprints WHERE practice_id=$1 AND slot_key='electronic_visa' AND NOT (sha256=ANY($3::text[])))""",
        pid,
        grant["visa_number"],
        sorted(fingerprints),
    ):
        raise Hold("other_issuance_on_practice")


async def case_file_conflict(conn, practice, file_id):
    return practice and await conn.fetchval(
        """SELECT EXISTS(SELECT 1 FROM documents WHERE practice_id=$1
        AND deleted_at IS NULL AND NOT coalesce(is_archived,false) AND COALESCE(status,'') NOT IN ('deleted','rejected')
        AND document_type='evisa' AND file_id IS DISTINCT FROM $2)""",
        practice["id"],
        file_id,
    )


class DatabaseEvidence:
    """Replay only the database reads supporting the external evidence in the final transaction."""

    def __init__(self, conn):
        self.conn = conn
        self.reads = []

    async def _read(self, method, sql, args):
        value = await getattr(self.conn, method)(sql, *args)
        self.reads.append((method, sql, args, value))
        return value

    async def fetch(self, sql, *args):
        return await self._read("fetch", sql, args)

    async def fetchrow(self, sql, *args):
        return await self._read("fetchrow", sql, args)

    async def fetchval(self, sql, *args):
        return await self._read("fetchval", sql, args)

    async def recheck(self):
        for method, sql, args, expected in self.reads:
            actual = await getattr(self.conn, method)(sql, *args)
            if actual != expected:
                raise Hold("identity_or_destination_changed")


async def reconcile(pool, req, data, g, actor):
    sha = digest(data)
    if getattr(req, "family_invoice", None) and sha in {
        req.family_invoice.page_sha256,
        req.family_invoice.invoice_sha256,
    }:
        raise Hold("source_is_current_grant")
    if getattr(req, "registered_member_page", None) and req.registered_member_page.sha256 == sha:
        raise Hold("passport_source_is_current_grant")
    key = token(g, ("visa_number", "reference", "passport"))
    visa_key = token(g, ("visa_number",))
    binding = token(g, ("name", "birth_date", "visa_type", "issue_date"))
    drive = ServiceAccountDriveService(validate_folders=False)
    async with pool.acquire() as conn:
        # Only concurrent requests for the same issuance wait. No practice is locked during Drive I/O.
        async with issuance_lock(conn, visa_key):
            p = await resolve_live(conn, req, g, drive)
            folder = await destination(conn, req, drive)
            slot = await slot_snapshot(conn, p)
            slot_proof = await verified_slot(p, slot, g, sha, drive, folder)
            already = slot_proof[0] if slot_proof else None
            if getattr(req, "foreign_ocr_source", None) and not already:
                if not final.slot_for(await final.state(conn, p), SLOT)["can_repair"]:
                    raise Hold("missing_permit_repair_unavailable")
            fingerprints = {sha, slot_proof[1]} if slot_proof else {sha}
            prior = await existing_receipt(conn, key, visa_key, binding, req, folder)
            if prior:
                fingerprints.add(prior["sha256"])
                if already and (
                    prior["file_id"] != slot["file_id"]
                    or prior["document_id"] not in (None, already)
                    or prior["sha256"] != slot_proof[1]
                ):
                    raise Hold("receipt_conflicts_with_final_slot")
            await check_recorded_destination(conn, req.practice_id, g, fingerprints)
            if not req.apply:
                return response(
                    "preview", "verified_subject_and_destination", already, req.practice_id
                )
            r = meta = None
            if not already:
                file_id, stored_sha = (prior["file_id"], prior["sha256"]) if prior else (None, sha)
                if not file_id:
                    existing = await existing_drive_pdf(drive, folder, g, sha)
                    if existing:
                        file_id, stored_sha = existing["id"], existing["sha256Checksum"]
                    else:
                        ids = await asyncio.to_thread(
                            drive.service.files().generateIds(count=1, space="drive").execute
                        )
                        file_id = ids["ids"][0]
                fingerprints.add(stored_sha)
                await check_recorded_destination(conn, req.practice_id, g, fingerprints)
                if await case_file_conflict(conn, p, file_id):
                    raise Hold("existing_case_visa_requires_verification")
                # This reservation commits before upload. A lost acknowledgement reuses the same ID.
                async with conn.transaction():
                    r = await reserved_file(
                        conn, key, visa_key, binding, req, folder, stored_sha, file_id
                    )
                fingerprints.add(r["sha256"])
                await check_recorded_destination(conn, req.practice_id, g, fingerprints)
                meta = await store_original(drive, r, data)
            # Verify external evidence outside database transactions. Immediately before
            # committing, recheck exactly the SQL facts on which that verification depended.
            evidence = DatabaseEvidence(conn)
            p = await resolve_live(evidence, req, g, drive)
            if await destination(evidence, req, drive) != folder:
                raise Hold("drive_destination_changed")
            async with conn.transaction(isolation="serializable"):
                await evidence.recheck()
                await check_recorded_destination(conn, req.practice_id, g, fingerprints)
                if p:
                    await conn.fetchval("SELECT id FROM practices WHERE id=$1 FOR UPDATE", p["id"])
                if await slot_snapshot(conn, p) != slot:
                    raise Hold("final_slot_changed")
                if already:
                    persisted = await reserved_file(
                        conn, key, visa_key, binding, req, folder, slot_proof[1], slot["file_id"]
                    )
                    if (
                        persisted["file_id"] != slot["file_id"]
                        or persisted["sha256"] != slot_proof[1]
                        or persisted["document_id"] not in (None, already)
                    ):
                        raise Hold("receipt_conflicts_with_final_slot")
                    await conn.execute(
                        """UPDATE issued_visa_receipts SET document_id=$2, practice_id=$3
                            WHERE emission_key=$1""",
                        key,
                        already,
                        req.practice_id,
                    )
                    result = await existing_outcome(conn, p, req, already, actor)
                else:
                    if await case_file_conflict(conn, p, r["file_id"]):
                        raise Hold("existing_case_visa_requires_verification")
                    did = await ensure_document(conn, r, meta, req, p, actor, g)
                    await conn.execute(
                        "UPDATE issued_visa_receipts SET document_id=$2,practice_id=coalesce(practice_id,$3) WHERE emission_key=$1",
                        key,
                        did,
                        req.practice_id,
                    )
                    outcome = "linked" if p else "archived"
                    repair = False
                    if p and req.action == "repair" and p["status"] == "completed":
                        repair = final.slot_for(await final.state(conn, p), SLOT)["can_repair"]
                        if getattr(req, "foreign_ocr_source", None) and not repair:
                            raise Hold("missing_permit_repair_unavailable")
                    if p and (
                        repair
                        or (
                            req.action == "deliver"
                            and p["status"] == "on_process"
                            and p["payment_status"] == "paid"
                        )
                    ):
                        outcome = await write_slot(conn, p, did, g, r["sha256"], actor)
                    reason = (
                        "final_repair_unavailable"
                        if req.action == "repair" and outcome == "linked"
                        else "verified_drive_and_document"
                    )
                    result = response(outcome, reason, did, req.practice_id)
                if result["outcome"] == "completed":
                    await conn.execute(
                        "UPDATE issued_visa_receipts SET silent_completion_at=coalesce(silent_completion_at,now()) WHERE emission_key=$1",
                        key,
                    )
    if p:
        await final.invalidate_delivery_cache(p)
    return result
