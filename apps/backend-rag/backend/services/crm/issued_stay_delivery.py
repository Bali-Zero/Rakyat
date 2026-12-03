"""Attach official post-entry permits to the verified holder and preserve the entry visa."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import date
from types import SimpleNamespace
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.services.crm import issued_visa_delivery as visa
from backend.services.crm.delivery_catalog import delivery_policy
from backend.services.crm.issued_stay_fields import UnverifiedPermit, parse_stay_pdf
from backend.services.crm.permit_label import code_shaped_tokens


class PassportPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_id: int = Field(gt=0)
    family_member_id: int | None = Field(default=None, gt=0)
    document_id: int = Field(gt=0)
    md5: str = Field(pattern=r"^[a-f0-9]{32}$")


class Destination(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    client_id: int = Field(gt=0)
    family_member_id: int | None = Field(default=None, gt=0)
    practice_id: int | None = Field(default=None, gt=0)
    action: Literal["dossier", "attach", "workflow"]


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    group_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    file_content: str = Field(min_length=4, max_length=visa.MAX_BODY)
    apply: bool = False
    target: Destination | None = None
    passport_page: PassportPage | None = None


LIVE = """d.deleted_at IS NULL AND NOT coalesce(d.is_archived,false)
          AND coalesce(d.status,'') NOT IN ('deleted','rejected')"""


def permit_types(kind: str) -> list[str]:
    return {"itas": ["itas", "kitas"], "imk": ["imk", "merp"], "itk": ["itk"]}[kind]


async def receipt_owners(conn: Any, g: dict[str, str]) -> set[tuple[int, int | None]]:
    # Reconstruct both independent receipt keys from this permit's printed
    # passport, name and birth date and the recorded original entry issuance.
    rows = await conn.fetch(
        f"""SELECT r.client_id,r.family_member_id,r.emission_key,r.holder_binding,
        d.issue_date,d.ocr_extracted_data->'raw_response' AS printed FROM issued_visa_receipts r
        JOIN clients c ON c.id=r.client_id AND c.deleted_at IS NULL
        JOIN documents d ON d.id=r.document_id AND d.file_id=r.file_id AND d.client_id=r.client_id
        AND d.family_member_id IS NOT DISTINCT FROM r.family_member_id
        WHERE lower(d.document_type)='evisa' AND d.issue_date <= $1 AND {LIVE}
        AND r.emission_key=encode(sha256(convert_to(
            '[' || to_json(d.ocr_extracted_data->'raw_response'->>'visa_number')::text || ',' ||
            to_json(d.ocr_extracted_data->'raw_response'->>'application_reference')::text || ',' ||
            to_json($2::text)::text || ']', 'UTF8')),'hex')
        ORDER BY r.emission_key,d.id""",
        date.fromisoformat(g["issue_date"]),
        g["passport"],
    )
    matched = set()
    for row in rows:
        raw = row["printed"]
        fields = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(fields, dict) or not all(
            isinstance(fields.get(k), str) and fields[k]
            for k in ("visa_number", "visa_type", "application_reference")
        ):
            continue
        known = {
            **g,
            "visa_type": fields["visa_type"],
            "visa_number": fields["visa_number"],
            "reference": fields["application_reference"],
            "issue_date": str(row["issue_date"]),
        }
        if (
            visa.token(known, ("visa_number", "reference", "passport")) == row["emission_key"]
            and visa.token(known, ("name", "birth_date", "visa_type", "issue_date"))
            == row["holder_binding"]
        ):
            matched.add((row["client_id"], row["family_member_id"]))
    return matched


async def registry_owners(conn: Any, g: dict[str, str]) -> set[tuple[int, int | None]]:
    # A reviewed household relationship still needs a specific registered
    # beneficiary. A dossier owner's last name never establishes that link.
    from backend.services.crm.related_birth_dates import confirmed_passport_relations

    sponsors = await conn.fetch(
        """SELECT DISTINCT l.client_id FROM related_subject_identifiers i
        JOIN related_subject_link_reviews l ON i.subject_id=l.subject_id
        JOIN clients c ON c.id=l.client_id WHERE i.id_type='passport' AND i.id_norm=$1
        AND c.deleted_at IS NULL ORDER BY l.client_id""",
        g["passport"],
    )
    matched = set()
    born = date.fromisoformat(g["birth_date"])
    for sponsor in sponsors:
        cid = sponsor["client_id"]
        for relation in await confirmed_passport_relations(conn, cid, g["passport"], born):
            aliases = {visa.normalized(v) for v in (relation["display_name"], *relation["aliases"])}
            if g["name"] not in aliases:
                continue
            if relation["relation"] == "self":
                matched.add((cid, None))
            elif relation["relation"] in ("child", "spouse"):
                members = await conn.fetch(
                    "SELECT id,full_name,date_of_birth,passport_number FROM client_family_members WHERE client_id=$1 ORDER BY id",
                    cid,
                )
                targets = [
                    m["id"]
                    for m in members
                    if visa.normalized(m["full_name"]) in aliases
                    and (
                        not m["passport_number"]
                        or visa.norm_pp(m["passport_number"]) == g["passport"]
                    )
                    and (not m["date_of_birth"] or str(m["date_of_birth"]) == g["birth_date"])
                ]
                if len(targets) == 1:
                    matched.add((cid, targets[0]))
    return matched


async def subject(
    conn: Any, g: dict[str, str], page: PassportPage | None = None, drive: Any = None
) -> tuple[int, int | None]:
    rows = await conn.fetch(
        f"""SELECT * FROM (
        SELECT c.id cid,NULL::bigint fid,c.full_name name,c.passport_number passport,
          c.passport_ocr_data->'raw_response'->>'passport_number' scan,c.date_of_birth dob,c.birth_date dob2
        FROM clients c WHERE c.deleted_at IS NULL
        UNION ALL SELECT f.client_id,f.id,f.full_name,f.passport_number,NULL,f.date_of_birth,NULL
        FROM client_family_members f JOIN clients c ON c.id=f.client_id WHERE c.deleted_at IS NULL
        ) p WHERE {visa.sql_normalized("passport", remove_spaces=True)}=$1
               OR {visa.sql_normalized("scan", remove_spaces=True)}=$1 ORDER BY cid,fid NULLS FIRST""",
        g["passport"],
    )
    card_owners = {(row["cid"], row["fid"]): row for row in rows}
    direct = set()
    for owner, row in card_owners.items():
        dates = {str(row[k]) for k in ("dob", "dob2") if row[k]}
        numbers = {visa.norm_pp(row[k]) for k in ("passport", "scan") if row[k]}
        if (
            numbers == {g["passport"]}
            and dates == {g["birth_date"]}
            and visa.normalized(row["name"]) == g["name"]
        ):
            direct.add(owner)
    proven = await receipt_owners(conn, g) | await registry_owners(conn, g)
    if page:
        owner = (page.client_id, page.family_member_id)
        # The signed local reader compared the checked MRZ and the printed
        # full birth date on this exact personal passport original.
        if not drive or not await visa.canonical_passport_page(
            conn, drive, owner, page.document_id, page.md5
        ):
            raise visa.Hold("passport_source_changed")
        proven.add(owner)
    candidates = direct | proven
    if len(candidates) == 1:
        owner = next(iter(candidates))
        if len(card_owners) > 1:
            raise visa.Hold("missing_or_ambiguous_passport")
        card = card_owners.get(owner)
        if not card:
            # An independently proved passport may be missing from the card,
            # but a conflicting passport or birthday still blocks assignment.
            card = await conn.fetchrow(
                """SELECT c.full_name name,c.passport_number passport,
                c.passport_ocr_data->'raw_response'->>'passport_number' scan,c.date_of_birth dob,c.birth_date dob2
                FROM clients c WHERE $2::bigint IS NULL AND c.id=$1 AND c.deleted_at IS NULL
                UNION ALL SELECT f.full_name,f.passport_number,NULL,f.date_of_birth,NULL
                FROM client_family_members f JOIN clients c ON c.id=f.client_id
                WHERE f.client_id=$1 AND f.id=$2 AND c.deleted_at IS NULL""",
                *owner,
            )
        if card:
            dates = {str(card[k]) for k in ("dob", "dob2") if card[k]}
            numbers = {visa.norm_pp(card[k]) for k in ("passport", "scan") if card[k]}
            if (
                dates <= {g["birth_date"]}
                and numbers <= {g["passport"]}
                and (
                    not page
                    or owner != (page.client_id, page.family_member_id)
                    or visa.normalized(card["name"]) == g["name"]
                )
                and (owner in card_owners or not card_owners)
            ):
                return owner
    raise visa.Hold(
        "missing_or_ambiguous_passport"
        if len(rows) != 1
        else "holder_fields_missing_or_conflicting"
    )


def compatible_index(permit_index: str, entry_index: str) -> bool:
    """An official index may append stay class and duration to its visa index."""
    tokens = code_shaped_tokens(permit_index)
    return len(tokens) == 1 and {code for code, _ in tokens[0]} == {entry_index}


async def case_for(
    conn: Any, owner: tuple[int, int | None], g: dict[str, str], original: str | None = None
) -> int | None:
    if original:
        rows = await conn.fetch(
            f"""SELECT d.practice_id,d.client_id,d.family_member_id,p.client_id case_client,
                   p.family_member_id case_member,p.status
            FROM documents d JOIN practices p ON p.id=d.practice_id
            WHERE d.file_id=$1 AND {LIVE} ORDER BY d.id""",
            original,
        )
        if rows:
            cases = {r["practice_id"] for r in rows}
            if len(rows) != 1 or any(
                (r["client_id"], r["family_member_id"]) != owner
                or (r["case_client"], r["case_member"]) != owner
                or str(r["status"]).lower() in ("cancelled", "canceled", "rejected", "void")
                for r in rows
            ):
                raise visa.Hold("existing_document_practice_conflict")
            return next(iter(cases))
    # Examine *all* the holder's processes, including renewals without an entry visa.
    # A closed entry case cannot absorb an extension issued after its completion.
    rows = await conn.fetch(
        """SELECT p.id,t.code,p.status,
        least(p.start_date,p.inquiry_date,(p.created_at AT TIME ZONE 'Asia/Makassar')::date) AS started,
        least(p.completion_date,p.actual_completion_date,
          (SELECT max((l.changed_at AT TIME ZONE 'Asia/Makassar')::date) FROM practice_status_log l
           WHERE l.practice_id=p.id AND l.new_status='completed')) AS ended,
        ARRAY(SELECT d.ocr_extracted_data->'raw_response'->>'visa_type' FROM documents d
          JOIN practice_delivery_slots s ON s.document_id=d.id AND s.practice_id=p.id AND s.service_code=t.code
          WHERE d.client_id=p.client_id AND d.family_member_id IS NOT DISTINCT FROM p.family_member_id
          AND d.practice_id=p.id AND lower(d.document_type)='evisa' AND d.deleted_at IS NULL
          AND NOT coalesce(d.is_archived,false) AND coalesce(d.status,'') NOT IN ('deleted','rejected')
          AND s.slot_key='electronic_visa' AND s.waiver_reason IS NULL AND d.issue_date <= $3 ORDER BY d.id) AS indexes
        FROM practices p JOIN practice_types t ON t.id=p.practice_type_id
        WHERE p.client_id=$1 AND p.family_member_id IS NOT DISTINCT FROM $2::bigint ORDER BY p.id""",
        *owner,
        date.fromisoformat(g["issue_date"]),
    )
    issue = date.fromisoformat(g["issue_date"])
    plausible = []
    for r in rows:
        policy = delivery_policy(r["code"])
        if not policy or not any(
            visa.final.document_type(slot["key"], slot["label"]) == g["kind"]
            for slot in policy["slots"]
        ):
            continue
        state = visa.final.normalize_state(r["status"])
        if state not in (
            "inquiry",
            "waiting_documents",
            "sending_invoice",
            "on_process",
            "completed",
        ):
            continue
        if (
            not r["started"]
            or issue < visa.calendar(r["started"])
            or (r["ended"] and issue > visa.calendar(r["ended"]))
        ):
            continue
        if state == "completed" and not r["ended"]:
            # Undated completed processes remain possible competitors.
            plausible.append((r["id"], False))
            continue
        service_codes = set(re.findall(r"(?:^|_)([a-e]\d{1,2}[a-z]?)(?=_|$)", r["code"], re.I))
        known = {code.upper() for code in service_codes} | {
            idx.upper() for idx in r["indexes"] if idx
        }
        if known and not any(compatible_index(g["index"], code) for code in known):
            continue
        plausible.append(
            (r["id"], bool(known) and all(compatible_index(g["index"], code) for code in known))
        )
    return plausible[0][0] if len(plausible) == 1 and plausible[0][1] else None


async def find_original(
    drive: Any, folder: str, g: dict[str, str], sha: str
) -> tuple[str, str] | None:
    files = []
    cursor = None
    while True:
        query = drive.service.files().list(
            q=f"'{folder}' in parents and trashed=false and mimeType='application/pdf'",
            fields="nextPageToken,incompleteSearch,files(id,size,sha256Checksum)",
            pageToken=cursor,
            pageSize=100,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        )
        page = await asyncio.to_thread(query.execute)
        if page.get("incompleteSearch"):
            raise visa.Hold("incomplete_folder_listing")
        for item in page.get("files", []):
            if not item.get("sha256Checksum"):
                raise visa.Hold("unverified_folder_file")
            same = item["sha256Checksum"] == sha
            if not same:
                if not 0 < int(item.get("size") or 0) <= visa.final.MAX_BYTES:
                    raise visa.Hold("unverified_folder_file")
                raw = await drive.download_file_content(item["id"])
                if visa.digest(raw) != item["sha256Checksum"]:
                    raise visa.Hold("folder_file_changed")
                try:
                    old = await asyncio.to_thread(parse_stay_pdf, raw)
                except UnverifiedPermit:
                    old = None
                if old and old["kind"] == g["kind"] and old["permit_number"] == g["permit_number"]:
                    if old != g:
                        raise visa.Hold("existing_permit_conflict")
                    same = True
            if same:
                files.append((item["id"], item["sha256Checksum"]))
        cursor = page.get("nextPageToken")
        if not cursor:
            break
    if len(files) > 1:
        raise visa.Hold("duplicate_existing_original")
    return next(iter(files), None)


async def bind(conn: Any, receipt: dict, req: Any, g: dict, actor: str, md5: str | None) -> int:
    key = "issued-stay:" + receipt["emission_key"]
    rows = await conn.fetch(
        """SELECT id,file_id,client_id,family_member_id,practice_id,document_type,
        content_hash,issue_date,expiry_date,status,deleted_at,is_archived,intake_idempotency_key
        FROM documents WHERE file_id=$1 OR content_hash=$2 OR content_hash=$7 OR intake_idempotency_key=$3 OR id=$4
        OR (lower(document_type)=ANY($5::text[]) AND
           upper(ocr_extracted_data->'raw_response'->>'visa_number')=$6) FOR UPDATE""",
        receipt["file_id"],
        receipt["sha256"],
        key,
        receipt["document_id"],
        permit_types(g["kind"]),
        g["permit_number"],
        md5,
    )
    if len(rows) > 1:
        raise visa.Hold("duplicate_document_binding")
    issued = date.fromisoformat(g["issue_date"])
    expiry = date.fromisoformat(g["expiry_date"])
    if rows:
        row = rows[0]
        generic = row["document_type"].lower() in ("visa", "immigration_document")
        if generic:
            slots = await conn.fetch(
                """SELECT s.slot_key,t.code FROM practice_delivery_slots s
                JOIN practices p ON p.id=s.practice_id JOIN practice_types t ON t.id=p.practice_type_id
                WHERE s.document_id=$1 AND s.service_code=t.code""",
                row["id"],
            )
            for linked in slots:
                policy = delivery_policy(linked["code"])
                allowed = policy and any(
                    slot["key"] == linked["slot_key"]
                    and visa.final.document_type(slot["key"], slot["label"]) == g["kind"]
                    for slot in policy["slots"]
                )
                if not allowed:
                    raise visa.Hold("existing_slot_type_conflict")
        if (row["client_id"], row["family_member_id"], row["file_id"]) != (
            req.client_id,
            req.family_member_id,
            receipt["file_id"],
        ) or (
            row["practice_id"] not in (None, req.practice_id)
            or (receipt["document_id"] is not None and row["id"] != receipt["document_id"])
            or row["content_hash"] not in (None, receipt["sha256"], md5)
            or row["deleted_at"]
            or row["is_archived"]
            or row["status"] in ("deleted", "rejected")
            or (not generic and row["document_type"].lower() not in permit_types(g["kind"]))
            or row["issue_date"] not in (None, issued)
            or row["expiry_date"] not in (None, expiry)
        ):
            raise visa.Hold("existing_document_conflict")
        await conn.execute(
            """UPDATE documents SET practice_id=coalesce(practice_id,$2),
            issue_date=coalesce(issue_date,$3),expiry_date=coalesce(expiry_date,$4),document_type=CASE WHEN $5 THEN $6 ELSE document_type END
            WHERE id=$1 AND ((practice_id IS NULL AND $2::int IS NOT NULL) OR issue_date IS NULL OR expiry_date IS NULL OR $5)""",
            row["id"],
            req.practice_id,
            issued,
            expiry,
            generic,
            g["kind"],
        )
        return row["id"]
    if receipt["document_id"]:
        raise visa.Hold("registered_document_missing")
    url = "https://drive.google.com/open?id=" + receipt["file_id"]
    return await conn.fetchval(
        """INSERT INTO documents(client_id,family_member_id,practice_id,document_type,
        document_category,file_name,storage_type,file_id,file_url,google_drive_file_url,content_hash,mime_type,
        status,client_visible,uploaded_by,uploaded_source,intake_idempotency_key,issue_date,expiry_date,ocr_extracted_data)
        VALUES($1,$2,$3,$4,'immigration',$5,'google_drive',$6,$7,$7,$8,'application/pdf','active',false,
        $9,'team',$10,$11,$12,$13::text::jsonb) RETURNING id""",
        req.client_id,
        req.family_member_id,
        req.practice_id,
        g["kind"],
        g["kind"].upper() + " " + receipt["emission_key"][:16] + ".pdf",
        receipt["file_id"],
        url,
        md5,
        actor,
        key,
        issued,
        expiry,
        json.dumps(
            {
                "raw_response": {"visa_number": g["permit_number"], "visa_type": g["index"]},
                "source": "issued_stay_pdf",
            }
        ),
    )


async def link_slot(
    conn: Any,
    pid: int,
    owner: tuple[int, int | None],
    doc: int,
    fields: dict[str, str],
    sha: str,
    actor: str,
) -> str:
    p = await conn.fetchrow(
        """SELECT p.id,p.client_id,p.family_member_id,p.assigned_to,p.client_visible,
        p.status,p.payment_status,pt.code,pt.name,pt.category FROM practices p
        JOIN practice_types pt ON pt.id=p.practice_type_id WHERE p.id=$1 FOR UPDATE OF p""",
        pid,
    )
    if not p or (p["client_id"], p["family_member_id"]) != owner:
        raise visa.Hold("practice_subject_changed")
    p = dict(p)
    p["status"] = visa.final.normalize_state(p["status"])
    if p["status"] != "completed" and (
        p["status"] != "on_process" or p["payment_status"] != "paid"
    ):
        return "case_document"
    view = await visa.final.state(conn, p)
    slots = [
        s for s in view["slots"] if visa.final.document_type(s["key"], s["label"]) == fields["kind"]
    ]
    if len(slots) != 1:
        return "case_document"
    slot = slots[0]
    if slot["document_id"] == doc:
        return "slot_verified"
    if (
        slot["document_id"]
        or slot["waiver_reason"]
        or (p["status"] == "completed" and not slot["can_repair"])
    ):
        return "case_document_slot_unavailable"
    if await visa.final.completed_company(conn, p, slot["key"], view, slot):
        return "case_document_company_slot"
    return await visa.write_slot(conn, p, doc, fields, sha, actor, key=slot["key"])


async def reconcile(
    pool: Any,
    apply: bool,
    data: bytes,
    g: dict[str, str],
    actor: str,
    *,
    target: Destination | None = None,
    page: PassportPage | None = None,
) -> dict:
    if page and hashlib.md5(data, usedforsecurity=False).hexdigest() == page.md5:
        raise visa.Hold("passport_source_is_current_permit")
    key = visa.token(g, ("kind", "permit_number", "passport"))
    number = visa.token(g, ("kind", "permit_number"))
    identity_fields = (
        "kind",
        "passport",
        "name",
        "birth_date",
        "issue_date",
        "expiry_date",
        "index",
    )
    if g["kind"] == "itas":
        identity_fields += ("embedded_reentry", "reentry_expiry_date")
    binding = visa.token(g, identity_fields)
    sha = visa.digest(data)
    drive = visa.ServiceAccountDriveService(validate_folders=False)
    async with pool.acquire() as conn, visa.issuance_lock(conn, number):
        evidence = visa.DatabaseEvidence(conn)
        owner = await subject(evidence, g, page, drive)
        req = SimpleNamespace(client_id=owner[0], family_member_id=owner[1], practice_id=None)
        folder = await visa.destination(evidence, req, drive)
        saved = await conn.fetchrow(
            "SELECT file_id,sha256 FROM issued_visa_receipts WHERE emission_key=$1", key
        )
        original = (
            (saved["file_id"], saved["sha256"])
            if saved
            else await find_original(drive, folder, g, sha)
        )
        original_id = original[0] if original else None
        # A legacy binding for this official number in another folder or
        # another holder is a conflict, even before reserving a Drive file.
        recorded = await conn.fetch(
            f"""SELECT d.file_id,d.client_id,d.family_member_id FROM documents d
              WHERE lower(d.document_type)=ANY($1::text[]) AND {LIVE}
              AND upper(d.ocr_extracted_data->'raw_response'->>'visa_number')=$2""",
            permit_types(g["kind"]),
            g["permit_number"],
        )
        if len(recorded) > 1 or any(
            (d["client_id"], d["family_member_id"], d["file_id"]) != (*owner, original_id)
            for d in recorded
        ):
            raise visa.Hold("existing_permit_conflict")
        pid = await case_for(evidence, owner, g, original_id)
        req.practice_id = pid
        prior = await visa.existing_receipt(conn, key, number, binding, req, folder)
        action = "dossier"
        if pid:
            state = await evidence.fetchrow(
                "SELECT status,payment_status FROM practices WHERE id=$1", pid
            )
            state_name = visa.final.normalize_state(state["status"])
            action = (
                "workflow"
                if state_name == "completed"
                or (state_name == "on_process" and state["payment_status"] == "paid")
                else "attach"
            )
        resolved = Destination(
            client_id=owner[0], family_member_id=owner[1], practice_id=pid, action=action
        )
        if not apply:
            return {
                **visa.response("preview", "verified_stay_destination", practice=pid),
                "target": resolved.model_dump(),
            }
        if target != resolved:
            raise visa.Hold("destination_or_action_changed")
        if not prior:
            if original:
                fid, stored_sha = original
            else:
                generated = await asyncio.to_thread(
                    drive.service.files().generateIds(count=1, space="drive").execute
                )
                fid, stored_sha = generated["ids"][0], sha
            async with conn.transaction():
                prior = await visa.reserved_file(
                    conn, key, number, binding, req, folder, stored_sha, fid
                )
        meta = await visa.store_original(drive, prior, data, file_label=g["kind"].upper())
        async with conn.transaction(isolation="serializable"):
            await evidence.recheck()
            document = await bind(conn, prior, req, g, actor, meta.get("md5Checksum"))
            if g["kind"] == "itas":
                # The dedicated property belongs to the verified PDF reader. Preserve
                # all legacy OCR fields when adopting an existing original.
                value = json.dumps(
                    {"mode": g["embedded_reentry"], "expires_on": g["reentry_expiry_date"]}
                )
                confirmed = await conn.fetchval(
                    """UPDATE documents SET ocr_extracted_data =
                         coalesce(ocr_extracted_data,'{}'::jsonb) || jsonb_build_object('issued_stay_reentry',$2::text::jsonb)
                       WHERE id=$1 AND jsonb_typeof(coalesce(ocr_extracted_data,'{}'::jsonb))='object'
                         AND NOT (coalesce(ocr_extracted_data,'{}'::jsonb) ? 'issued_stay_reentry')
                       RETURNING id""",
                    document,
                    value,
                )
                if confirmed != document and not await conn.fetchval(
                    """SELECT ocr_extracted_data->'issued_stay_reentry'=$2::text::jsonb
                       FROM documents WHERE id=$1""",
                    document,
                    value,
                ):
                    raise visa.Hold("existing_reentry_evidence_conflict")
            await conn.execute(
                "UPDATE issued_visa_receipts SET document_id=$2,practice_id=$3 WHERE emission_key=$1",
                key,
                document,
                pid,
            )
            reason = "verified_personal_dossier"
            if pid:
                reason = "case_document"
            if action == "workflow":
                try:
                    # Roll back only a declined workflow transition. The verified
                    # private document is still deliverable to this process.
                    async with conn.transaction():
                        reason = await link_slot(
                            conn, pid, owner, document, g, prior["sha256"], actor
                        )
                except HTTPException as exc:
                    if exc.status_code not in (400, 409, 422):
                        raise
                    reason = "case_document_slot_unavailable"
                except visa.Hold as exc:
                    if str(exc) not in {
                        "final_slot_occupied",
                        "final_slot_changed",
                        "missing_permit_repair_unavailable",
                    }:
                        raise
                    reason = "case_document_slot_unavailable"
            if reason == "completed":
                await conn.execute(
                    "UPDATE issued_visa_receipts SET silent_completion_at=coalesce(silent_completion_at,now()) WHERE emission_key=$1",
                    key,
                )
        if pid:
            await visa.final.invalidate_delivery_cache({"id": pid, "client_id": owner[0]})
        return visa.response("linked" if pid else "archived", reason, document, pid)
