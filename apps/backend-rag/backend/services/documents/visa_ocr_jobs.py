"""Document-bound CRM permit reads with retries on the Drive worker."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from time import monotonic
from typing import Any
from uuid import uuid4

import asyncpg

from backend.app.utils.json_utils import from_jsonb, to_jsonb
from backend.core.cache import invalidate_cache
from backend.services.crm.documents import validate_client_document_date
from backend.services.crm.issued_visa_fields import business_today
from backend.services.crm.permit_authority import (
    LaterRecord,
    document_agrees,
    later_record,
    summary_agrees,
)
from backend.services.crm.permit_label import catalogue_index, declared_permit_kind
from backend.services.crm.permit_page import read_archive_pdf
from backend.services.crm.visa_reading import index_for, read_pdf
from backend.services.garuda_documents.byte_validation import MAX_UPLOAD_BYTES
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService

logger = logging.getLogger(__name__)

# The type the intake gives to each kind of permit.
_INTAKE_TYPE = {"itk": "itk", "itas": "kitas", "itap": "itap"}
# From this moment the permits of the intake that were refused before it are read again, once.
# Move it past the deploy when the reader learns more.
_READER_LEARNED = datetime(2027, 1, 2, 16, tzinfo=UTC)
_ENROLL_EVERY_SECONDS = 600
# The archive is gone through again for the permits that came, or were refused, in the meantime.
_ARCHIVE_EVERY_SECONDS = 6 * 3600
# The files whose reading did not end: each one can keep a thread, so once for each process.
_STUCK: set[int] = set()
# What the page says when it does not agree with the card: for a person, never for the card.
_REFUSED = "refused_reading"
# What an old permit says: for who decides the client's date.
_ARCHIVE = "archive_reading"
# Raise it when the archive reader learns more: what an older one read, or could not, is read again.
_ARCHIVE_READER = 4


def _key(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _name(s: str) -> str:
    return "".join(c for c in s.upper() if c.isalpha())


# A lease survives a worker crash, expires, then admits at most two retries.
# The API and the Drive worker race for the same row. No lock spans network I/O.
async def claim(
    pool: Any,
    client_id: int | None = None,
    file_id: str | None = None,
    doc_id: int | None = None,
    *,
    manual: bool = False,
) -> dict[str, Any] | None:
    async with pool.acquire() as conn, conn.transaction():
        if manual:
            # A legacy Extract call may omit the document id. It must still bind
            # to exactly one live document of this client and Drive file.
            matches = await conn.fetch(
                """SELECT d.id FROM documents d WHERE d.client_id=$1
                AND crm_visa_ocr_file(d)=$2 AND ($3::bigint IS NULL OR d.id=$3)
                AND crm_visa_ocr_candidate(d) LIMIT 2 FOR UPDATE""",
                client_id,
                file_id,
                doc_id,
            )
            if len(matches) != 1:
                return None
            doc_id = matches[0]["id"]
            await conn.execute(
                """INSERT INTO crm_visa_ocr_jobs(document_id,requested_snapshot)
                SELECT id,crm_visa_ocr_snapshot(d) FROM documents d WHERE id=$1
                ON CONFLICT(document_id) DO UPDATE SET status='pending',attempts=0,available_at=now(),
                    requested_snapshot=excluded.requested_snapshot
                WHERE crm_visa_ocr_jobs.status IN ('review','completed')""",
                doc_id,
            )
        row = await conn.fetchrow(
            """SELECT d.id,d.client_id,d.family_member_id,d.document_type,d.content_hash,
                      crm_visa_ocr_file(d) AS file_id,j.attempts,crm_visa_ocr_snapshot(d) AS snapshot,
                      j.requested_snapshot IS NOT NULL AS manual,
                      crm_visa_ocr_candidate(d) AND crm_visa_ocr_bound(d) AND
                        CASE WHEN j.requested_snapshot IS NULL THEN crm_visa_ocr_needed(d)
                             ELSE j.requested_snapshot=crm_visa_ocr_snapshot(d) END AS eligible
               FROM crm_visa_ocr_jobs j JOIN documents d ON d.id=j.document_id
               WHERE j.status IN ('pending','leased') AND j.available_at<=clock_timestamp()
               AND ($1::bigint IS NULL OR d.id=$1)
               AND ($2::bigint IS NULL OR d.client_id=$2)
               AND ($3::text IS NULL OR crm_visa_ocr_file(d)=$3)
               ORDER BY j.available_at,j.document_id LIMIT 1 FOR UPDATE OF j SKIP LOCKED""",
            doc_id,
            client_id,
            file_id,
        )
        if row is None:
            return None
        if not row["eligible"]:
            await conn.execute(
                "UPDATE crm_visa_ocr_jobs SET status='review',lease_token=NULL WHERE document_id=$1",
                row["id"],
            )
            return None
        token = uuid4()
        await conn.execute(
            """UPDATE crm_visa_ocr_jobs SET status='leased',lease_token=$2,
                attempts=least(attempts+1,3),available_at=clock_timestamp()+interval '5 minutes'
                WHERE document_id=$1""",
            row["id"],
            token,
        )
        return {**dict(row), "token": token}


async def extract(
    job: dict[str, Any], read: Callable[[bytes], dict[str, str]] | None = None
) -> dict[str, Any]:
    try:
        drive = await asyncio.to_thread(ServiceAccountDriveService)
    except ValueError as exc:
        raise RuntimeError("drive_unavailable") from exc  # Not the file's fault: try again.
    file_id = job["file_id"]
    meta = await drive.get_file_metadata(file_id, checksums=True)
    mime = meta.get("mimeType")
    size = int(meta.get("size") or 0)
    if (
        meta.get("id") != file_id
        or meta.get("trashed") is not False
        or mime != "application/pdf"
        or not 0 < size <= MAX_UPLOAD_BYTES
    ):
        raise ValueError("unsupported_file")
    data = await drive.download_file_content(file_id)
    digest = job["content_hash"]
    if len(data) != size or (
        digest
        and digest.lower()
        not in {
            hashlib.md5(data, usedforsecurity=False).hexdigest(),
            hashlib.sha256(data).hexdigest(),
        }
    ):
        raise ValueError("file_changed")
    for server_digest, computed in (
        (meta.get("md5Checksum"), hashlib.md5(data, usedforsecurity=False).hexdigest()),
        (meta.get("sha256Checksum"), hashlib.sha256(data).hexdigest()),
    ):
        if server_digest and server_digest.lower() != computed:
            raise ValueError("download_changed")
    fields = await asyncio.to_thread(read or read_pdf, data)
    current = await drive.get_file_metadata(file_id, checksums=True)
    if any(
        meta.get(k) != current.get(k)
        for k in (
            "id",
            "parents",
            "modifiedTime",
            "trashed",
            "size",
            "mimeType",
            "headRevisionId",
            "md5Checksum",
            "sha256Checksum",
        )
    ):
        raise ValueError("file_changed")
    return fields


def _dates(raw: dict[str, Any]) -> tuple[date | None, date | None]:
    issue, expiry = (
        date.fromisoformat(raw[k]) if raw.get(k) else None for k in ("issue_date", "expiry_date")
    )
    if issue:
        validate_client_document_date(issue)
    if expiry:
        validate_client_document_date(expiry)
    if (issue and issue > business_today()) or (issue and expiry and issue > expiry):
        raise ValueError("invalid_dates")
    if raw.get("entry_deadline"):
        deadline = date.fromisoformat(raw["entry_deadline"])
        validate_client_document_date(deadline)
        if not issue or deadline < issue or expiry:
            raise ValueError("invalid_entry_deadline")
    return issue, expiry


async def _has_newer_stay(
    conn: Any, doc: Any, issue: date, expiry: date, catalogue: dict[str, str]
) -> bool:
    # The client row remains locked throughout both decisions.
    rows = await conn.fetch(
        """SELECT d.document_type, d.ocr_extracted_data->'raw_response'->>'permit_kind' AS kind,
           d.ocr_extracted_data->'raw_response'->>'visa_type' AS title,
           d.ocr_extracted_data->>'visa_type' AS prior_title,
           d.ocr_extracted_data->>'permit_kind' AS prior_kind,
           d.ocr_extracted_data->>'visa_index' AS prior_index,
           d.ocr_extracted_data->'raw_response'->>'visa_index' AS printed_index
           FROM documents d WHERE d.client_id=$1 AND d.id<>$2
             AND d.family_member_id IS NULL AND d.deleted_at IS NULL
             AND NOT coalesce(d.is_archived,false) AND d.rejection_reason IS NULL
             AND (d.status IN ('active','google_drive','verified') OR
                  (d.status='received' AND d.intake_proposal_id IS NOT NULL))
             AND lower(btrim(coalesce(d.subfolder,''))) <> 'previous visa'
             AND (d.expiry_date>$3 OR d.issue_date>$4)""",
        doc["client_id"],
        doc["id"],
        expiry,
        issue,
    )
    return any(later_record(row, catalogue) is LaterRecord.KEEP_SUMMARY for row in rows)


async def _apply(conn: Any, doc: Any, raw: dict[str, Any], manual: bool) -> tuple[str, bool]:
    """Keep a document's own fields. Only a proven stay may update the primary holder."""
    passport = _key(raw.get("passport_number"))
    member = doc["family_member_id"]
    if member is None:
        holder = await conn.fetchrow(
            "SELECT passport_number,date_of_birth,full_name,current_visa_type,visa_expiry_date,current_visa_sponsor FROM clients WHERE id=$1 AND deleted_at IS NULL AND lower(coalesce(status,'')) NOT IN ('inactive','archived') FOR UPDATE",
            doc["client_id"],
        )
    else:
        holder = await conn.fetchrow(
            """SELECT passport_number,date_of_birth,full_name FROM client_family_members
               WHERE id=$1 AND client_id=$2 FOR UPDATE""",
            member,
            doc["client_id"],
        )
    if (
        not holder
        or not passport
        or (
            raw.get("holder_name")
            and holder.get("full_name")
            and _name(raw["holder_name"]) != _name(holder["full_name"])
        )
        or passport != _key(holder["passport_number"])
        or (
            raw.get("birth_date")
            and holder["date_of_birth"]
            and str(holder["date_of_birth"]) != raw["birth_date"]
        )
    ):
        return "review", False

    old = from_jsonb(doc["ocr_extracted_data"])
    if old is None:
        old = {}
    if not isinstance(old, dict) or not isinstance(old.get("raw_response", {}), dict):
        return "review", False
    previous = old.get("raw_response") or {}
    if (
        not raw.get("visa_number")
        or previous.get("visa_number") not in (None, raw["visa_number"])
        or (
            old.get("source") in ("issued_visa_pdf", "issued_stay_pdf")
            and previous.get("visa_type") not in (None, "", raw.get("visa_type"))
        )
    ):
        return "review", False
    issue, expiry = _dates(raw)
    kind = raw.get("permit_kind")
    # A file label alone never proves that a bare index grants a stay.
    if kind not in {"itk", "itas", "itap", "imk", "evisa"}:
        return "review", False
    if not issue or (kind != "evisa" and not expiry):
        return "review", False
    # A prefilled date can corroborate the entry deadline, never a stay.
    if kind == "evisa" and (
        expiry
        or not raw.get("entry_deadline")
        or doc["expiry_date"] not in (None, date.fromisoformat(raw["entry_deadline"]))
    ):
        return "review", False
    if (issue and doc["issue_date"] not in (None, issue)) or (
        expiry and doc["expiry_date"] not in (None, expiry)
    ):
        return "review", False

    catalogue = {
        r["code"]: r["name"]
        for r in await conn.fetch("SELECT upper(code) AS code,name FROM visa_types")
    }
    code = index_for(raw, catalogue)
    printed = catalogue_index(str(raw.get("visa_index") or ""), catalogue)
    label = doc["document_type"]
    if not code or not printed:
        return "review", False
    if not document_agrees(label, kind, printed, catalogue):
        # A type the intake guessed gives way to the page, when its title and its index say the
        # same: an E index is a residence, every other one a visit.
        guessed = doc["guessed"] and {kind, declared_permit_kind(label)} <= _INTAKE_TYPE.keys()
        if not guessed or (kind == "itk") == code.startswith("E"):
            return "review", False
        label = _INTAKE_TYPE[kind]
    for prior in (old, previous):
        if any(
            prior.get(key) is not None and not isinstance(prior[key], str)
            for key in ("visa_type", "visa_index")
        ):
            return "review", False
        before = prior.get("visa_index")
        if before:
            old_index = catalogue_index(str(before), catalogue)
            if not old_index or old_index[0] != code or (old_index[1] and old_index != printed):
                return "review", False
        prior_type = str(prior.get("visa_type") or "")
        if not document_agrees(prior_type, kind, printed, catalogue):
            return "review", False
        if any(
            prior.get(key) not in (None, "", raw.get(key))
            for key in (
                "permit_kind",
                "visa_number",
                "issue_date",
                "expiry_date",
                "entry_deadline",
                "reentry_expiry_date",
                "sponsor",
                "permit_address",
            )
        ):
            return "review", False
    status = "completed"
    combined = {
        **previous,
        **{
            k: raw[k]
            for k in (
                "visa_number",
                "visa_type",
                "visa_index",
                "issue_date",
                "expiry_date",
                "entry_deadline",
                "reentry_expiry_date",
                "sponsor",
                "permit_address",
            )
            if raw.get(k)
        },
    }
    combined["permit_kind"] = kind
    if raw.get("holder_name"):
        combined["holder_name"] = raw["holder_name"]
    payload = {**old, "raw_response": combined, "auto_triggered": not manual}
    payload.pop(_REFUSED, None)
    await conn.execute(
        """UPDATE documents SET ocr_status=CASE WHEN intake_proposal_id IS NOT NULL AND
           ocr_status='completed' THEN ocr_status ELSE $1 END,ocr_extracted_data=$2::text::jsonb,
           issue_date=coalesce(issue_date,$3),expiry_date=coalesce(expiry_date,$4),
           ocr_completed_at=coalesce(ocr_completed_at,now()),document_type=$7,
           updated_at=now() WHERE id=$5 AND client_id=$6""",
        status,
        to_jsonb(payload),
        issue,
        expiry,
        doc["id"],
        doc["client_id"],
        label,
    )
    if (
        member is not None
        or kind not in {"itk", "itas", "itap"}
        or expiry is None
        or expiry < business_today()
        or (
            holder.get("visa_expiry_date") in (None, expiry)
            and not summary_agrees(
                holder.get("current_visa_type"),
                holder.get("current_visa_sponsor"),
                raw.get("sponsor"),
                code,
                kind,
            )
        )
    ):
        return status, False
    if await _has_newer_stay(conn, doc, issue, expiry, catalogue):
        return status, False
    result = await conn.execute(
        """UPDATE clients SET visa_expiry_date=$1,current_visa_type=$2,
               current_visa_sponsor=coalesce($6,current_visa_sponsor),updated_at=now()
           WHERE regexp_replace(upper(passport_number), '[^A-Z0-9]', '', 'g') = $3
             AND id=$4 AND deleted_at IS NULL AND (visa_expiry_date IS NULL OR visa_expiry_date<=$1)
             AND EXISTS (SELECT 1 FROM documents WHERE id=$5 AND family_member_id IS NULL
                          AND client_id=$4 AND lower(btrim(coalesce(subfolder,'')))<>'previous visa'
                          AND crm_visa_ocr_candidate(documents))""",
        expiry,
        code,
        passport,
        doc["client_id"],
        doc["id"],
        raw["sponsor"] if (raw.get("sponsor") or "").strip() else None,
    )
    return status, result == "UPDATE 1"


async def _keep_refused(conn: Any, doc: Any, raw: dict[str, Any]) -> None:
    """Keep the page beside the document: whose permit it is, and its dates, can tell why."""
    old = from_jsonb(doc["ocr_extracted_data"])
    if old is None:
        old = {}
    if not isinstance(old, dict) or not isinstance(old.get("raw_response", {}), dict):
        return
    number = await conn.fetchval(
        "SELECT passport_number FROM client_family_members WHERE id=$1 AND client_id=$2"
        if doc["family_member_id"]
        else "SELECT passport_number FROM clients WHERE $1::int IS NULL AND id=$2",
        doc["family_member_id"],
        doc["client_id"],
    )
    own = bool(_key(number)) and _key(number) == _key(raw.get("passport_number"))
    kept = {**old, _REFUSED: {k: v for k, v in raw.items() if v}}
    said = dict(old.get("raw_response", {}))
    if _REFUSED in old:
        said.pop("holder_name", None)  # It came from the refused reading that this one replaces.
    # With the holder's own passport number, another name is a spelling or a nickname.
    if raw.get("holder_name") and not own:
        said["holder_name"] = raw["holder_name"]
    if said != old.get("raw_response", {}):
        kept["raw_response"] = said
    await conn.execute(
        "UPDATE documents SET ocr_extracted_data=$2::text::jsonb,updated_at=now() WHERE id=$1",
        doc["id"],
        to_jsonb(kept),
    )


async def finish(
    pool: Any, job: dict[str, Any], raw: dict[str, Any] | None = None, *, retry: bool = False
) -> tuple[str, bool]:
    async with pool.acquire() as conn, conn.transaction():
        doc = await conn.fetchrow(
            """SELECT id,client_id,family_member_id,document_type,content_hash,issue_date,expiry_date,
               ocr_extracted_data,ocr_status,crm_visa_ocr_file(d) AS file_id,crm_visa_ocr_needed(d) AS needed,
               -- The intake names the file by the type it guessed and by what it noted: another
               -- type, or another name, is a person's. After one reading nothing is a guess.
               coalesce(intake_idempotency_key LIKE 'ik:%' AND starts_with(notes,'intake:')
                   AND file_name=document_type||'-'||substr(notes,8)
                   AND NOT coalesce(ocr_extracted_data ? 'auto_triggered',false),false) AS guessed,
               crm_visa_ocr_snapshot(d) AS snapshot
               FROM documents d WHERE id=$1 AND crm_visa_ocr_candidate(d) AND crm_visa_ocr_bound(d) FOR UPDATE""",
            job["id"],
        )
        token = await conn.fetchval(
            "SELECT lease_token FROM crm_visa_ocr_jobs WHERE document_id=$1 AND status='leased' AND available_at>clock_timestamp() FOR UPDATE",
            job["id"],
        )
        if not token or token != job["token"]:
            return "superseded", False
        bound = doc and all(
            doc[k] == job[k]
            for k in (
                "client_id",
                "family_member_id",
                "file_id",
                "content_hash",
                "document_type",
                "snapshot",
            )
        )
        writable = bound and (job["manual"] or doc["needed"])
        status, updated = "review", False
        if writable and retry and job["attempts"] < 2:
            status = "pending"
        elif writable and raw:
            status, updated = await _apply(conn, doc, raw, job["manual"])
            if status == "review":
                await _keep_refused(conn, doc, raw)
        if writable and status == "review":
            await conn.execute(
                """UPDATE documents SET ocr_status='review',ocr_completed_at=now()
                   WHERE id=$1 AND coalesce(ocr_status,'pending')='pending'""",
                job["id"],
            )
        await conn.execute(
            """UPDATE crm_visa_ocr_jobs SET status=$1,lease_token=NULL,
               available_at=clock_timestamp()+interval '1 minute' WHERE document_id=$2""",
            status,
            job["id"],
        )
        return status, updated


async def process_one(
    pool: Any,
    client_id: int | None = None,
    file_id: str | None = None,
    doc_id: int | None = None,
    *,
    manual: bool = False,
) -> dict[str, Any]:
    job = await claim(pool, client_id, file_id, doc_id, manual=manual)
    if job is None:
        return {
            "success": False,
            "status": "not_claimed",
            "error": "No matching document is ready.",
        }
    raw = None
    retry = False
    try:
        if job["attempts"] < 3:
            raw = await asyncio.wait_for(extract(job), timeout=120)
            _dates(raw)
    except ValueError as exc:
        logger.info("Visa reading requires review (%s)", type(exc).__name__)
        raw = None
    except Exception as exc:
        logger.warning("Visa reader unavailable (%s)", type(exc).__name__)
        retry = True
        raw = None
    status, updated = await finish(pool, job, raw, retry=retry)
    if updated:
        await invalidate_cache("zantara:crm_clients_stats:*")
    if status == "completed":
        logger.info("Auto OCR visa completed for client %s", job["client_id"])
        fields = {
            k: v
            for k, v in (raw or {}).items()
            if k
            in (
                "visa_type",
                "visa_index",
                "visa_number",
                "issue_date",
                "expiry_date",
                "entry_deadline",
            )
        }
        return {"success": True, "status": status, "extracted": fields, "client_updated": updated}
    return {
        "success": False,
        "client_updated": False,
        "status": status,
        "error": (
            "Document reading is unavailable right now: try again later"
            if retry
            else "Check the holder and visa index or upload the original digital PDF."
        ),
    }


async def enroll_intake_permits(pool: Any) -> int:
    """Queue the permits filed by the intake that were never queued, or refused by an older reader."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """INSERT INTO crm_visa_ocr_jobs AS j (document_id,requested_snapshot)
            SELECT d.id,CASE WHEN crm_visa_ocr_needed(d) THEN NULL ELSE crm_visa_ocr_snapshot(d) END
            FROM documents d LEFT JOIN crm_visa_ocr_jobs seen ON seen.document_id=d.id
            WHERE d.intake_idempotency_key LIKE 'ik:%' AND crm_visa_ocr_candidate(d)
              AND ((seen.document_id IS NULL AND crm_visa_ocr_needed(d))
                OR (seen.status='review' AND seen.available_at<$1 AND $1<=now()))
            ON CONFLICT(document_id) DO UPDATE SET status='pending',attempts=0,available_at=now(),
                requested_snapshot=excluded.requested_snapshot
            WHERE j.status='review' AND j.available_at<$1
            RETURNING document_id""",
            _READER_LEARNED,
        )
    return len(rows)


async def read_archived_permit(pool: Any, before: int) -> int | None:
    """Read one old permit of a client whose date is unknown or over, and keep what it says beside.

    Nothing of the card or of the document changes: an old permit cannot tell if a newer one is
    still unread. Who decides the client's date finds here the file that was read, the name, the
    number and the dates, and still has to check that the permit is this client's.
    Returns the document's id, to go on below it, or None at the end of the archive.
    """
    job = await pool.fetchrow(
        """SELECT d.id,d.client_id,d.content_hash,crm_visa_ocr_file(d) AS file_id,
               coalesce(d.ocr_status='pending' AND d.created_at>=now()-interval '31 days'
                 AND coalesce(d.ocr_extracted_data,'{}'::jsonb)='{}'::jsonb,false) AS waits
           FROM documents d JOIN clients c ON c.id=d.client_id
           WHERE d.id<$1::bigint AND d.id<>ALL($4::bigint[]) AND d.expiry_date IS NULL
             AND (c.visa_expiry_date IS NULL
               OR c.visa_expiry_date<(now() AT TIME ZONE 'Asia/Makassar')::date)
             AND c.deleted_at IS NULL AND lower(coalesce(c.status,'')) NOT IN ('archived','inactive')
             -- A permit that a person verified says its date as well as any other.
             AND d.status IN ('active','google_drive','verified')
             AND crm_visa_ocr_candidate(jsonb_populate_record(
                 d,'{"status":"active","verified_at":null,"verified_by":null}'::jsonb))
             -- The intake's permits have their own queue, and come here when it refused them.
             AND (coalesce(d.intake_idempotency_key,'') NOT LIKE 'ik:%' OR EXISTS (
               SELECT 1 FROM crm_visa_ocr_jobs j WHERE j.document_id=d.id AND j.status='review'))
             -- The renewals list shows the ITK of a case that nobody read for its first month.
             AND (d.practice_id IS NULL OR upper(btrim(d.document_type)) NOT LIKE 'ITK%'
               OR d.created_at<now()-interval '31 days')
             AND coalesce(jsonb_typeof(d.ocr_extracted_data),'object')='object'
             -- "Completed, with data" has a meaning for others: it is not ours to make.
             AND (d.ocr_extracted_data IS NOT NULL OR d.ocr_status IS DISTINCT FROM 'completed')
             AND (d.ocr_extracted_data->$2::text->>'file_id' IS DISTINCT FROM crm_visa_ocr_file(d)
               OR coalesce((d.ocr_extracted_data->$2::text->>'reader')::int,1)<$3)
           ORDER BY d.id DESC LIMIT 1""",
        before,
        _ARCHIVE,
        _ARCHIVE_READER,
        list(_STUCK),
    )
    if job is None:
        return None
    reading = []

    def read(data: bytes) -> dict[str, str]:
        reading.append(monotonic())
        page = read_archive_pdf(data)
        reading.clear()
        return page

    try:
        page = await asyncio.wait_for(extract(dict(job), read), timeout=120)
        _dates(page)
    except ValueError:
        if job["waits"]:
            # A new passport filed as something else: its own queue takes it, when somebody
            # corrects the type, only if nobody wrote on it.
            return job["id"]
        page = {}  # Not a page the reader knows: once is enough.
    except Exception as exc:
        if reading and monotonic() - reading[0] > 60:  # It is the file, not a slow Drive.
            _STUCK.add(job["id"])
        logger.warning("Visa reader unavailable for the archive (%s)", type(exc).__name__)
        return job["id"]
    await pool.execute(
        """UPDATE documents d SET ocr_extracted_data=
               coalesce(d.ocr_extracted_data,'{}'::jsonb)||jsonb_build_object($2::text,$3::text::jsonb)
           WHERE d.id=$1 AND d.client_id=$4 AND crm_visa_ocr_file(d)=$5
             AND d.content_hash IS NOT DISTINCT FROM $6
             AND coalesce(jsonb_typeof(d.ocr_extracted_data),'object')='object'
             AND NOT EXISTS (SELECT 1 FROM crm_visa_ocr_jobs j WHERE j.document_id=d.id
                             AND j.status IN ('pending','leased'))""",
        job["id"],
        _ARCHIVE,
        to_jsonb(
            {
                "file_id": job["file_id"],
                "reader": _ARCHIVE_READER,
                **{k: v for k, v in page.items() if v},
            }
        ),
        job["client_id"],
        job["file_id"],
        job["content_hash"],
    )
    return job["id"]


async def run_visa_loop(database_url: str, stop: asyncio.Event) -> None:
    look_again = archive_again = 0.0
    archive: int | None = None
    async with asyncpg.create_pool(database_url, min_size=0, max_size=1) as pool:
        while not stop.is_set():
            try:
                result = await process_one(pool)
                if result["status"] != "not_claimed":
                    continue
                if monotonic() >= look_again:
                    look_again = monotonic() + _ENROLL_EVERY_SECONDS
                    if enrolled := await enroll_intake_permits(pool):
                        logger.info("Visa reading: %d permits of the intake queued", enrolled)
                        continue
                # Nobody waits for the archive: one old permit at each idle turn.
                if archive is None and monotonic() >= archive_again:
                    archive_again = monotonic() + _ARCHIVE_EVERY_SECONDS
                    archive = 2**62
                if archive is not None:
                    archive = await read_archived_permit(pool, archive)
            except Exception as exc:
                logger.warning("CRM visa OCR cycle failed (%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=10)
            except TimeoutError:
                pass
