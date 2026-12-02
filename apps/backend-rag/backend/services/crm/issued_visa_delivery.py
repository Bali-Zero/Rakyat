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
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Literal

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
from backend.services.crm.issued_visa_fields import normalized, read_grant
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService

MAX_BODY = 4 * ((final.MAX_BYTES + 2) // 3) + 4096
SLOT = "electronic_visa"


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    group_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    client_id: int = Field(gt=0)
    family_member_id: int | None = Field(default=None, gt=0)
    practice_id: int | None = Field(default=None, gt=0)
    passport_document_id: int | None = Field(default=None, gt=0)
    passport_document_md5: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    vision_fields: dict[str, str] | None = None
    action: Literal["archive_only", "repair", "deliver"]
    file_content: str = Field(min_length=4, max_length=MAX_BODY)
    apply: bool


class Hold(Exception):
    """Public code only; no names or document identifiers may enter logs or exceptions."""


def digest(value):
    return hashlib.sha256(value).hexdigest()


def response(outcome, reason, doc=None, practice=None):
    return {"outcome": outcome, "reason": reason, "document_id": doc, "practice_id": practice}


async def authenticated_request(request: Request):
    group = os.getenv("ISSUED_EVISA_GROUP_SHA256", "")
    secret = os.getenv("ISSUED_EVISA_GRANT_KEY", "")
    if not re.fullmatch(r"[a-f0-9]{64}", group) or len(secret) < 32:
        raise HTTPException(503, "Issued visa workflow disabled")
    stamp = request.headers.get("X-Issued-Evisa-Time", "")
    if not re.fullmatch(r"[0-9]{10}", stamp) or abs(time.time() - int(stamp)) > 120:
        raise HTTPException(403, "Invalid grant")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Grant too large")
        body.extend(chunk)
    expected = hmac.new(
        secret.encode(), (stamp + "." + digest(body)).encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("X-Issued-Evisa-Signature", "")):
        raise HTTPException(403, "Invalid grant")
    try:
        instruction = Instruction.model_validate_json(body)
        data = base64.b64decode(instruction.file_content, validate=True)
        if not data or len(data) > final.MAX_BYTES:
            raise ValueError()
    except (ValidationError, ValueError):
        raise HTTPException(422, "Invalid issued visa request") from None
    if not hmac.compare_digest(instruction.group_hash, group):
        raise HTTPException(403, "Group not granted")
    try:
        grant = await asyncio.to_thread(read_grant, data, instruction.vision_fields)
    except ValueError:
        raise HTTPException(422, "Unverified issued visa") from None
    return instruction, data, grant


def token(grant, columns):
    return digest(json.dumps([grant[k] for k in columns], separators=(",", ":")).encode())


@cache
def issued_services():
    with Path(__file__).with_name("delivery_catalog.csv").open(encoding="utf-8", newline="") as f:
        return {
            r["service_code"]: r["service"]
            for r in csv.DictReader(f)
            if r["bonus_trigger"] == "electronic_visa_issued"
        }


def compatible(code, visa_type):
    title = issued_services().get(code, "").upper()
    if not title:
        return False
    indexes = set(re.findall(r"\b[A-E]\d{1,2}[A-Z]?\b", title))
    for pref, left, right in re.findall(r"\b([A-E]\d{1,2})([A-Z])\s*[&,/]\s*([A-Z])\b", title):
        indexes.update([pref + left, pref + right])
    if code.startswith("kitas_dependent_") and code.endswith("_offshore"):
        indexes.update(["E31E", "E31B"])
    return visa_type in indexes


def norm_pp(value):
    return "".join(normalized(value).split())


def calendar(x):
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return None


async def verified_subject(conn, req, g, drive):
    # Include exact passport candidates on other cards and beneficiaries; name alone is only a lead.
    people = await conn.fetch("""SELECT c.id cid,NULL::integer fid,c.full_name name,c.passport_number passport,
            c.date_of_birth dob,c.birth_date dob2,c.passport_ocr_data->'raw_response'->>'passport_number' scan
            FROM clients c WHERE c.deleted_at IS NULL
            UNION ALL SELECT f.client_id,f.id,f.full_name,f.passport_number,f.date_of_birth,NULL,NULL
            FROM client_family_members f JOIN clients c ON c.id=f.client_id WHERE c.deleted_at IS NULL""")
    owner = (req.client_id, req.family_member_id)
    possible = set()
    strong = set()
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
        if names and numbers == g["passport"] and dates == {born}:
            strong.add(subject)
    if target is None:
        raise Hold("subject_unavailable")
    if owner not in strong and req.passport_document_id and req.passport_document_md5:
        row = await conn.fetchrow(
            """SELECT file_id,document_type FROM documents WHERE id=$1 AND client_id=$2
            AND family_member_id IS NOT DISTINCT FROM $3::integer AND deleted_at IS NULL
            AND NOT COALESCE(is_archived,false) AND status NOT IN ('deleted','rejected') FOR SHARE""",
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
            and row["file_id"]
        ):
            meta = await drive.get_file_metadata(row["file_id"], checksums=True)
            dates = {calendar(target["dob"]), calendar(target["dob2"])} - {None}
            if (
                not meta.get("trashed")
                and meta.get("md5Checksum") == req.passport_document_md5
                and (not dates or dates == {born})
                and (not target["passport"] or norm_pp(target["passport"]) == g["passport"])
            ):
                possible.add(owner)
                strong.add(owner)
    if owner not in strong:
        # A reviewed registry relationship is usable only with independent passport-page birth evidence.
        records = await conn.fetch(
            """SELECT s.display_name, r.relation,
               ARRAY(SELECT n.name FROM related_subject_names n WHERE n.subject_id=s.id) aliases
               FROM related_subjects s JOIN related_subject_identifiers i ON i.subject_id=s.id
               JOIN related_subject_birth_dates b ON b.subject_id=s.id
               JOIN LATERAL (SELECT relation,decision FROM related_subject_link_reviews
                   WHERE subject_id=s.id AND client_id=$1 ORDER BY created_at DESC,id DESC LIMIT 1) r ON true
               WHERE s.kind='person' AND s.merged_into IS NULL AND i.id_type='passport'
                   AND i.id_norm=$2 AND b.birth_date=$3 AND b.document_kind='passport_data_page'
                   AND r.decision='confirmed'""",
            req.client_id,
            g["passport"],
            born,
        )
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
    return owner, possible, strong


async def checked_case(conn, req, g, owner, possible, strong):
    ids = sorted({s[0] for s in possible})
    cases = await conn.fetch(
        """SELECT p.id,p.client_id,p.family_member_id,p.assigned_to,p.client_visible,
        p.status,p.payment_status,t.code,t.name,t.category,p.start_date,p.inquiry_date,
        (p.created_at AT TIME ZONE 'Asia/Makassar')::date created,p.completion_date,p.actual_completion_date,
        (SELECT max((l.changed_at AT TIME ZONE 'Asia/Makassar')::date) FROM practice_status_log l
         WHERE l.practice_id=p.id AND l.new_status='completed') completed,
        array_remove(ARRAY[p.metadata->>'application_reference',p.custom_fields->>'application_reference',
        p.metadata->>'application_number',p.custom_fields->>'application_number',
        p.metadata->>'application_reference_number',p.custom_fields->>'application_reference_number'],NULL) refs,
        EXISTS(SELECT 1 FROM visa_records v WHERE v.practice_id=p.id AND upper(trim(v.visa_number))=$2) visa_record
        FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
        WHERE p.client_id=ANY($1::integer[]) ORDER BY p.id FOR UPDATE OF p""",
        ids,
        g["visa_number"],
    )
    issued = date.fromisoformat(g["issue_date"])
    explicit = []
    window = []
    for p in cases:
        if (p["client_id"], p["family_member_id"]) not in possible or not compatible(
            p["code"], g["visa_type"]
        ):
            continue
        refs = {normalized(s) for s in p["refs"] if s}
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
                or p["status"]
                in ("inquiry", "sending_invoice", "on_process", "payment_pending", "in_progress")
            )
        ):
            window.append(p)
    candidates = explicit or window
    if req.practice_id is None:
        if len(strong) != 1 or req.action != "archive_only":
            raise Hold("practice_or_identity_ambiguous")
        return None
    if (
        len(candidates) != 1
        or candidates[0]["id"] != req.practice_id
        or (candidates[0]["client_id"], candidates[0]["family_member_id"]) != owner
    ):
        raise Hold("practice_destination_changed")
    return dict(candidates[0])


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
    layout = physical_root_layout(
        root,
        client["root"],
        client["typ"],
        individuals_parent=settings.gdrive_individuals_folder_id,
        companies_parent=settings.gdrive_companies_folder_id,
    )
    if layout != "individual":
        raise Hold("no_verified_immigration_folder")
    canonical = folder_for_category("immigration", layout)
    names = [
        canonical,
        *[alias for alias, target in INDIVIDUAL_ALIASES.items() if target == canonical],
    ]
    candidates = []
    for name in names:
        entry = await drive.find_folder(name, client["root"])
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


async def reserved_file(conn, key, visa_key, binding, req, folder, sha, drive, g):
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
    existing = await existing_drive_pdf(drive, folder, g, sha)
    if existing:
        fid = existing["id"]
        sha = existing["sha256Checksum"]
    else:
        generated = await asyncio.to_thread(
            drive.service.files().generateIds(count=1, space="drive").execute
        )
        fid = generated["ids"][0]
    return dict(
        await conn.fetchrow(
            """INSERT INTO issued_visa_receipts(emission_key,visa_key,holder_binding,
        client_id,family_member_id,practice_id,folder_id,file_id,sha256) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)
        RETURNING *""",
            key,
            visa_key,
            binding,
            req.client_id,
            req.family_member_id,
            req.practice_id,
            folder,
            fid,
            sha,
        )
    )


async def store_original(drive, r, data):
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
                "Electronic Visa " + r["emission_key"][:16] + ".pdf",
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


async def write_slot(conn, p, document_id, g, sha, actor):
    key = SLOT
    internal = {**p, "client_visible": False}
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
    issued = final.issue_date(view, slot, date.fromisoformat(g["issue_date"]))
    await final.check_fingerprint(conn, p, key, sha, record=True)
    wrote = await conn.fetchval(
        """INSERT INTO practice_delivery_slots(practice_id,service_code,slot_key,document_id,updated_by,issued_on)
        VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(practice_id,slot_key) DO UPDATE SET
        document_id=excluded.document_id,updated_at=now(),updated_by=excluded.updated_by,issued_on=excluded.issued_on
        WHERE practice_delivery_slots.document_id IS NULL AND practice_delivery_slots.waiver_reason IS NULL
        AND practice_delivery_slots.service_code=excluded.service_code RETURNING document_id""",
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
            await final.earn_legacy_proof(conn, internal, view, key, issued)
        await final.audit(conn, p["id"], actor, "Missing final permit repaired: electronic_visa")
        return "repaired"
    await final.apply_document_milestone(conn, internal, view, key, issued_on=issued)
    await final.audit(conn, p["id"], actor, "Final document uploaded: electronic_visa")
    await final.lock_slot_documents(conn, p["id"])
    updated = await final.state(conn, p)
    if not final.proof_kind(updated):
        raise Hold("issued_visa_not_final_proof")
    await conn.execute("SELECT set_config('nuzantara.issued_visa_silent','on',true)")
    await final.finish(conn, internal, updated, actor, share_documents=False)
    return "completed"


async def existing_slot(conn, p, g, sha, drive):
    if not p:
        return None
    slot = await conn.fetchrow(
        """SELECT s.document_id,s.waiver_reason,d.file_id,d.client_id,d.family_member_id,
        d.practice_id,d.deleted_at,d.is_archived,d.status FROM practice_delivery_slots s
        LEFT JOIN documents d ON d.id=s.document_id WHERE s.practice_id=$1 AND s.slot_key=$2""",
        p["id"],
        SLOT,
    )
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
    if meta.get("trashed") is not False or meta.get("mimeType") != "application/pdf":
        raise Hold("final_document_unreadable")
    if meta.get("sha256Checksum") != sha:
        if not 0 < int(meta.get("size") or 0) <= final.MAX_BYTES:
            raise Hold("occupied_final_slot")
        old = await drive.download_file_content(slot["file_id"])
        try:
            issued = await asyncio.to_thread(read_grant, old)
        except ValueError:
            raise Hold("occupied_final_slot") from None
        if any(issued[k] != g[k] for k in ("visa_number", "reference", "passport")):
            raise Hold("occupied_final_slot")
    return slot["document_id"]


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
    owner, possible, strong = await verified_subject(conn, req, g, drive)
    return await checked_case(conn, req, g, owner, possible, strong)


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


async def reconcile(pool, req, data, g, actor):
    sha = digest(data)
    key = token(g, ("visa_number", "reference", "passport"))
    visa_key = token(g, ("visa_number",))
    binding = token(g, ("name", "birth_date", "visa_type", "issue_date"))
    drive = ServiceAccountDriveService(validate_folders=False)
    async with pool.acquire() as conn:
        # A committed reservation survives a request/Drive timeout. No upload happens before it.
        async with conn.transaction(isolation="serializable"):
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended($1,0))", "issued-evisa:" + visa_key
            )
            p = await resolve_live(conn, req, g, drive)
            already = await existing_slot(conn, p, g, sha, drive)
            if already:
                return await existing_outcome(conn, p, req, already, actor)
            folder = await destination(conn, req, drive)
            if not req.apply:
                return response(
                    "preview", "verified_subject_and_destination", practice=req.practice_id
                )
            r = await reserved_file(conn, key, visa_key, binding, req, folder, sha, drive, g)
        async with conn.transaction(isolation="serializable"):
            r = dict(
                await conn.fetchrow(
                    "SELECT * FROM issued_visa_receipts WHERE emission_key=$1 FOR UPDATE", key
                )
            )
            p = await resolve_live(conn, req, g, drive)
            if await destination(conn, req, drive) != r["folder_id"]:
                raise Hold("drive_destination_changed")
            already = await existing_slot(conn, p, g, sha, drive)
            if already:
                return await existing_outcome(conn, p, req, already, actor)
            # Reject a conflicting already-filed document even if the operator has not populated its slot.
            if p and await conn.fetchval(
                """SELECT EXISTS(SELECT 1 FROM documents WHERE practice_id=$1
                AND deleted_at IS NULL AND NOT coalesce(is_archived,false) AND status NOT IN ('deleted','rejected')
                AND document_type='evisa' AND file_id IS DISTINCT FROM $2)""",
                p["id"],
                r["file_id"],
            ):
                raise Hold("existing_case_visa_requires_verification")
            meta = await store_original(drive, r, data)
            did = await ensure_document(conn, r, meta, req, p, actor, g)
            await conn.execute(
                "UPDATE issued_visa_receipts SET document_id=$2,practice_id=coalesce(practice_id,$3) WHERE emission_key=$1",
                key,
                did,
                req.practice_id,
            )
            outcome = "linked" if p else "archived"
            if (req.action == "repair" and p and p["status"] == "completed") or (
                req.action == "deliver"
                and p
                and p["status"] == "on_process"
                and p["payment_status"] == "paid"
            ):
                outcome = await write_slot(conn, p, did, g, r["sha256"], actor)
                if outcome == "completed":
                    await conn.execute(
                        "UPDATE issued_visa_receipts SET silent_completion_at=now() WHERE emission_key=$1",
                        key,
                    )
    if p:
        await final.invalidate_delivery_cache(p)
    return response(outcome, "verified_drive_and_document", did, req.practice_id)
