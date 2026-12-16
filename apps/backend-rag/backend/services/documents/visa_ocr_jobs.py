"""Document-bound CRM permit reads with retries on the Drive worker."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import date
from typing import Any
from uuid import uuid4

import asyncpg

from backend.app.utils.json_utils import from_jsonb, to_jsonb
from backend.core.cache import invalidate_cache
from backend.services.crm.documents import validate_client_document_date
from backend.services.crm.issued_visa_fields import business_today
from backend.services.crm.permit_label import (
    catalogue_index,
    code_shaped_tokens,
    declared_permit_kind,
    normalize_permit_title,
    permit_families,
)
from backend.services.crm.visa_reading import index_for, read_pdf
from backend.services.garuda_documents.byte_validation import MAX_UPLOAD_BYTES
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService

logger = logging.getLogger(__name__)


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


async def extract(job: dict[str, Any]) -> dict[str, Any]:
    drive = await asyncio.to_thread(ServiceAccountDriveService)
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
    fields = await asyncio.to_thread(read_pdf, data)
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


_STAYS = {"itk", "itas", "itap"}
_KIND = {"kitas": "itas", "kitap": "itap", "merp": "imk"}


def _kinds(label: str | None) -> set[str]:
    """Handle both current upload labels and the titles stored by older readers."""
    value = str(label or "").strip()
    kinds = {_KIND.get(f, f) for f in permit_families(value)}
    # Compact legacy titles can flank a code at either end of a label.
    for part in (value, *re.findall(r"[^\W_\d]+", normalize_permit_title(value))):
        if declared := declared_permit_kind(part):
            kinds.add(declared)
    # A compact title has no word boundaries, e.g. EITASE28A, E28AITAP,
    # or an IMK placed next to a stay. Any stay signal protects a newer row.
    compact = re.sub(r"[\W_]+", "", normalize_permit_title(value))
    for signal, family in (
        (r"itk|visitstay|i[zj]intinggalkunjungan", "itk"),
        # A bare substring also occurs in unrelated words such as identitas.
        (
            r"(?:(?<![a-z])|k|e|[0-9][a-z]|imk|merp|visa|permit)itas|itas(?=[a-f][0-9])|limitedstay|tinggalterbatas|residencepermit",
            "itas",
        ),
        (r"itap|permanentstay|tinggaltetap", "itap"),
        (r"imk|merp|reentrypermit|multipleexit|izinmasukkembali", "imk"),
        (r"evisa|electronicvisa|telexvisa", "evisa"),
        (r"staypermit", "stay"),
    ):
        if re.search(signal, compact):
            kinds.add(family)
    return kinds


def _conflicting_kind(label: str | None, kind: str) -> bool:
    allowed = {kind, "stay"} if kind in _STAYS else {kind}
    return bool(_kinds(label) - allowed)


_CARD_TITLE = {
    "itk": r"(?:e ?)?itk|(?:electronic )?visit stay permit|izin tinggal kunjungan",
    "itas": (
        r"(?:investor |working )?(?:e ?)?k?itas|(?:electronic )?limited stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal terbatas|residence permit"
    ),
    "itap": (
        r"(?:e ?)?k?itap|(?:electronic )?permanent stay permit|"
        r"(?:kartu )?(?:izin|visa) tinggal tetap"
    ),
}
_DURATION = r"(?: ?[0-9]{1,4} ?(?:days?|months?|years?|hari|bulan|tahun)(?: arrival)?)?"


_DOCUMENT_TITLES = {
    **_CARD_TITLE,
    "imk": (
        r"(?:e ?)?(?:imk|merp)|(?:multiple (?:exit )?)?re entry(?: permit)?|"
        r"izin masuk kembali"
    ),
    "evisa": r"(?:e|electronic|telex) visa",
}


def _title(value: str) -> str:
    return re.sub(r"[\s/()·,:.|]+", " ", normalize_permit_title(value)).strip()


def _document_title_agrees(
    label: str | None, kind: str, printed: tuple[str, str | None], name: str | None
) -> bool:
    """Account for the whole upload label or earlier OCR title, including fused qualifiers."""
    if not label or not label.strip():
        return True
    code, suffix = printed
    title = _title(label)
    if not title or len(title) > 256:
        return False
    if title in {
        "other",
        "document",
        "misc document",
        "immigration document",
        "unknown",
        "misc",
        "uncategorized",
        "profile document",
        "family document",
    }:
        return True
    if _conflicting_kind(label, kind):
        return False
    if name and title in {_title(name), _title(name.partition("(")[0])}:
        return all(
            any(base == code and ext in (None, suffix) for base, ext in choices)
            for choices in code_shaped_tokens(title)
        )
    # Keep a code and its digits indivisible. Separators are optional only
    # *between* components, never inside a base code or a stay suffix.
    base = re.escape(code.lower())
    family = _DOCUMENT_TITLES[kind]
    if kind in _STAYS:
        family += r"|stay permit"
    if kind in {"itk", "evisa"}:
        family += r"|visa kunjungan|(?:e ?)?voa|visa on arrival|tourist visa|visit visa"
    family = re.sub(r" (?!\?)", " ?", family)
    description = rf"(?:visa|{family}){_DURATION}"
    index = base
    if suffix:
        tail = re.escape(suffix.lower())
        index = rf"(?:{base}(?: ?{tail})?|{tail})"
        if re.fullmatch(rf"{base} ?{description} ?{tail}", title):
            return True
    return bool(re.fullmatch(rf"{index}|{description}(?: ?{index})?|{index} ?{description}", title))


def _card_agrees(holder: Any, raw: dict[str, Any], code: str, kind: str) -> bool:
    """A missing date or tie requires affirmative evidence for the entire old title."""
    label = (holder.get("current_visa_type") or "").strip()
    if _conflicting_kind(label, kind):
        return False
    title = normalize_permit_title(label)
    # Consume the matching code once, at either end. An unknown qualifier,
    # conflicting family or a second code can never masquerade as a bare match.
    title = re.sub(r"[\s/()·,:]+", " ", title).strip()
    if not title and label:
        return False
    if title == code.lower():
        title = ""
    elif title.startswith(code.lower() + " "):
        title = title[len(code) + 1 :]
    elif title.endswith(" " + code.lower()):
        title = title[: -len(code) - 1]
    if title not in {"", "visa", "stay permit"} and not re.fullmatch(
        rf"(?:{_CARD_TITLE[kind]}){_DURATION}", title
    ):
        return False
    existing = holder.get("current_visa_sponsor") or ""
    incoming = raw.get("sponsor") or ""
    return not existing.strip() or not incoming.strip() or existing == incoming


async def _has_newer_stay(conn: Any, doc: Any, issue: date, expiry: date) -> bool:
    # We hold the client row lock through the primary update. Use the same family
    # classifier for a competing document and prior evidence on this document.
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
    for row in rows:
        kinds = set().union(*(_kinds(label) for label in row.values()))
        if kinds & (_STAYS | {"stay"}):
            return True
        if not kinds and any(
            title.strip() in {"visa", "immigration document"} or code_shaped_tokens(title)
            for label in row.values()
            if label
            for title in (normalize_permit_title(label),)
        ):
            return True
    return False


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
    if (
        not code
        or not printed
        or not _document_title_agrees(doc["document_type"], kind, printed, catalogue[code])
    ):
        return "review", False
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
        if not _document_title_agrees(prior_type, kind, printed, catalogue[code]):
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
    payload = {**old, "raw_response": combined, "auto_triggered": not manual}
    await conn.execute(
        """UPDATE documents SET ocr_status=CASE WHEN intake_proposal_id IS NOT NULL AND
           ocr_status='completed' THEN ocr_status ELSE $1 END,ocr_extracted_data=$2::text::jsonb,
           issue_date=coalesce(issue_date,$3),expiry_date=coalesce(expiry_date,$4),
           ocr_completed_at=coalesce(ocr_completed_at,now()),updated_at=now() WHERE id=$5 AND client_id=$6""",
        status,
        to_jsonb(payload),
        issue,
        expiry,
        doc["id"],
        doc["client_id"],
    )
    if (
        member is not None
        or kind not in {"itk", "itas", "itap"}
        or expiry is None
        or expiry < business_today()
        or (
            holder.get("visa_expiry_date") in (None, expiry)
            and not _card_agrees(holder, raw, code, kind)
        )
    ):
        return status, False
    if await _has_newer_stay(conn, doc, issue, expiry):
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


async def finish(
    pool: Any, job: dict[str, Any], raw: dict[str, Any] | None = None, *, retry: bool = False
) -> tuple[str, bool]:
    async with pool.acquire() as conn, conn.transaction():
        doc = await conn.fetchrow(
            """SELECT id,client_id,family_member_id,document_type,content_hash,issue_date,expiry_date,
               ocr_extracted_data,ocr_status,crm_visa_ocr_file(d) AS file_id,crm_visa_ocr_needed(d) AS needed,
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


async def run_visa_loop(database_url: str, stop: asyncio.Event) -> None:
    async with asyncpg.create_pool(database_url, min_size=0, max_size=1) as pool:
        while not stop.is_set():
            try:
                result = await process_one(pool)
                if result["status"] != "not_claimed":
                    continue
            except Exception as exc:
                logger.warning("CRM visa OCR cycle failed (%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=10)
            except TimeoutError:
                pass
