"""
CRM Enhanced Routes - Family Members, Documents, Expiry Alerts

Provides endpoints for:
- Client family members (spouse, children)
- Document management with categories
- Expiry alerts with color indicators
- Auto OCR for passport documents
"""

import asyncio
import logging
import re as regex
import unicodedata
from datetime import date, datetime, timezone
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, field_validator

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.utils.client_pools import can_manage_client_tax_documents, can_write_client
from backend.app.utils.crm_utils import (
    AvatarUrl,
    can_create_company,
    extract_json_from_llm_response,
    verify_client_access,
)
from backend.app.utils.json_utils import from_jsonb, to_jsonb
from backend.core.cache import invalidate_cache
from backend.services.crm.admin_document_visibility import admin_document_not_team_deleted_clause
from backend.services.crm.client_attention import build_client_attention, today_wita
from backend.services.crm.documents import validate_client_document_date
from backend.services.crm.permit_label import resolve_permit_label
from backend.services.crm.welcome.log_facts import id_fact
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService
from backend.services.passport_scan.pro_client import (
    ProOcrUnavailable,
    ProOcrUnreadable,
    read_document,
)

logger = logging.getLogger(__name__)

# Private staff profile: project the printed date only for the exact receipted original.
VERIFIED_MULTIPLE_REENTRY_EXPIRY = """CASE WHEN lower(d.document_type) IN ('itas','kitas')
    AND d.ocr_extracted_data->'issued_stay_reentry'->>'mode' = 'multiple'
    AND EXISTS (SELECT 1 FROM issued_visa_receipts r
         WHERE r.document_id=d.id AND r.file_id=d.file_id AND r.client_id=d.client_id
           AND r.family_member_id IS NOT DISTINCT FROM d.family_member_id)
    THEN d.ocr_extracted_data->'issued_stay_reentry'->>'expires_on'
END"""


def _validate_document_date_string(value: str | None) -> str | None:
    """Reject asyncpg's date-infinity sentinels at HTTP request boundaries."""
    if not value:
        return value
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        # The existing write handlers retain their invalid-format behaviour.
        return value
    validate_client_document_date(parsed)
    return value


# Model and OCR output read from a client document is client data: a log line
# may say how long it was and which fields came back, never any part of it.
# The same holds for an exception raised while handling it -- asyncpg and the
# parsers echo the offending value in the message -- so failures log the
# exception type, not its text.
_CLASSIFIER_LOG_TYPES = frozenset(
    {
        "passport",
        "visa",
        "nib",
        "npwp",
        "company_profile",
        "akta",
        "spt",
        "faktur",
        "bukti_potong",
        "contract",
        "family_doc",
        "unknown",
    }
)
_CLASSIFIER_LOG_LANGUAGES = frozenset({"id", "en", "mixed", "unknown"})


def _log_label(value: Any, allowed: frozenset[str]) -> str:
    return value if isinstance(value, str) and value in allowed else "other"


def _log_confidence(value: float) -> str:
    return f"{value:.2f}" if 0.0 <= value <= 1.0 else "out_of_range"


# ============================================
# AUTO OCR HELPER
# ============================================


async def _download_drive_file(file_id: str) -> tuple[bytes, str]:
    """
    Download a file from Google Drive using Service Account credentials.
    Returns (file_content, mime_type).
    Raises RuntimeError on failure.

    `file_id` reaches here from a REQUEST BODY (`DocumentCreate.file_id`, stored
    verbatim by `crm_enhanced_documents.create_document`), and is interpolated
    into the Drive API path below. A value carrying `/`, `?` or `..` does not
    name a file — it rewrites the URL and reaches other Drive endpoints entirely
    (CodeQL py/partial-ssrf, same class as `documents_proxy`). Anchor the shape
    before the network call; see `documents_proxy._assert_file_id_shape`.
    """
    import google.auth.transport.requests as google_auth_requests
    import httpx

    # The check is the one in documents_proxy (single definition); the failure is
    # raised as RuntimeError, not HTTPException, because this helper runs in
    # background tasks and the Drive-poll cron, where callers handle RuntimeError.
    # Both URLs below are built from the value the check returned.
    from backend.app.routers.documents_proxy import _checked_drive_file_id

    checked_id = _checked_drive_file_id(file_id)
    if checked_id is None:
        raise RuntimeError("Malformed Drive file id")
    file_id = checked_id

    drive_service = ServiceAccountDriveService()
    if not drive_service.credentials.token:
        # google-auth's refresh() is synchronous: called bare inside an async
        # function it blocks the event loop for the whole TLS handshake to
        # oauth2.googleapis.com. `documents_proxy._get_drive_access_token`
        # already offloads it; this twin did not.
        await asyncio.to_thread(drive_service.credentials.refresh, google_auth_requests.Request())
    access_token = drive_service.credentials.token
    if not access_token:
        raise RuntimeError("Drive not connected")

    async with httpx.AsyncClient(timeout=30.0) as http_client:
        meta_response = await http_client.get(
            f"https://www.googleapis.com/drive/v3/files/{file_id}",
            params={"fields": "mimeType,name"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if meta_response.status_code != 200:
            raise RuntimeError(f"Metadata fetch failed: {meta_response.status_code}")

        mime_type = meta_response.json().get("mimeType", "image/jpeg")

        download_response = await http_client.get(
            f"https://www.googleapis.com/drive/v3/files/{file_id}",
            params={"alt": "media"},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if download_response.status_code != 200:
            raise RuntimeError(f"Download failed: {download_response.status_code}")

        return download_response.content, mime_type


async def _gemini_ocr(image_data: bytes, mime_type: str, prompt: str) -> str:
    """
    Run OCR on image data, LOCAL ONLY (Ollama qwen2.5vl:7b).
    The Gemini CLI and Gemini API tiers were removed (owner order 2026-11-27):
    when local vision is unavailable the call raises and the caller degrades.
    Returns raw text response from the model.
    """
    import base64 as _base64

    # --- Attempt 1: Ollama qwen2.5vl:7b (local, free) ---
    try:
        import httpx as _httpx

        from backend.llm.ollama_client import is_ollama_available

        _OLLAMA_VISION_MODEL = "qwen2.5vl:7b"
        if await is_ollama_available(_OLLAMA_VISION_MODEL):
            image_b64 = _base64.b64encode(image_data).decode()
            ollama_prompt = f"{prompt} Return JSON only, null for missing fields."
            async with _httpx.AsyncClient(timeout=120.0) as _client:
                resp = await _client.post(
                    f"{settings.ollama_url}/api/chat",
                    json={
                        "model": _OLLAMA_VISION_MODEL,
                        "messages": [
                            {
                                "role": "user",
                                "content": ollama_prompt,
                                "images": [image_b64],
                            },
                        ],
                        "stream": False,
                        "options": {"temperature": 0.1, "num_predict": 512},
                    },
                )
                resp.raise_for_status()
                content = resp.json().get("message", {}).get("content", "").strip()
                if content:
                    logger.info(
                        f"OCR via Ollama {_OLLAMA_VISION_MODEL} (local): {len(content)} chars",
                    )
                    return content
                logger.warning(
                    "Ollama vision returned empty; cloud OCR fallback is permanently disabled"
                )
    except Exception as _e:
        logger.warning(
            "Ollama vision error: %s; cloud OCR fallback is permanently disabled", type(_e).__name__
        )

    # Cloud Gemini OCR is permanently disabled (SYMBIOSIS Law 2 / UU PDP Art. 56):
    # record the degradation and raise so the caller falls back to manual handling.
    from backend.services.multimodal.cloud_vision_gate import note_cloud_ocr_blocked

    note_cloud_ocr_blocked("crm_enhanced._gemini_ocr")
    raise RuntimeError(
        "Cloud OCR fallback blocked for PII sovereignty (cloud Gemini OCR disabled); "
        "local Ollama vision unavailable",
    )


async def _auto_ocr_passport(
    db_pool: Any, client_id: int, file_id: str, doc_id: int | None = None
) -> dict:
    """Process the pending job for this exact CRM document."""
    from backend.services.documents.passport_ocr_jobs import review_untyped
    from backend.services.documents.passport_ocr_processing import process_one

    if doc_id is None:
        return {"success": False, "status": "missing_document"}
    result = await process_one(db_pool, doc_id=doc_id, client_id=client_id, file_id=file_id)
    if result["status"] == "not_claimed" and await review_untyped(
        db_pool, doc_id=doc_id, client_id=client_id, file_id=file_id
    ):
        return {"success": False, "status": "review"}
    return result


_OCR_UNREADABLE = "The page could not be read: type the fields by hand or upload a sharper page"
_OCR_UNAVAILABLE = "Document reading is unavailable right now: try again later"
_OCR_FAILED = "Document reading failed: type the fields by hand or try again later"


def _ocr_failure(exc: Exception) -> str:
    return _OCR_UNREADABLE if isinstance(exc, ProOcrUnreadable) else _OCR_UNAVAILABLE


def _name_tokens(name: Any) -> set[str]:
    folded = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    return set(regex.findall(r"[a-z0-9]+", folded.lower()))


def _passport_key(value: Any) -> str:
    return regex.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _holder_is_client(extracted: dict, client: Any) -> bool:
    """True when the permit's holder, as read, is this client: same passport number, or, when one
    of the two passport numbers is missing, the name tokens match (one set holds the other with two
    in common; equal for a one-word name). A different passport number or no holder read means no."""
    if not client:
        return False
    read_passport = _passport_key(extracted.get("passport_number"))
    known_passport = _passport_key(client.get("passport_number"))
    if read_passport and known_passport:
        return read_passport == known_passport
    read, known = _name_tokens(extracted.get("full_name")), _name_tokens(client.get("full_name"))
    if not read or not known:
        return False
    if len(read) == 1 or len(known) == 1:
        return read == known
    return (read <= known or known <= read) and len(read & known) >= 2


async def _auto_ocr_visa(
    db_pool: Any, client_id: int, file_id: str, doc_id: int | None = None
) -> dict:
    """
    OCR on visa/KITAS/KITAP document → extract visa_type, expiry, number.
    Updates documents.expiry_date and documents.ocr_extracted_data, then syncs
    the client's visa fields unless the document belongs to a family member.
    Uses the shared app-level pool passed in to avoid connection churn.
    """
    try:
        # Download from Drive, then read the page on the Pro (Apple Vision, labels)
        image_data, mime_type = await _download_drive_file(file_id)
        try:
            extracted = await read_document("visa", image_data, mime_type)
        except (ProOcrUnreadable, ProOcrUnavailable) as exc:
            logger.info("Auto OCR visa not read for client %s: %s", client_id, type(exc).__name__)
            return {"success": False, "error": _ocr_failure(exc)}

        ocr_data = {
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "auto_triggered": True,
            "raw_response": extracted,
            "file_id": file_id,
            "document_type": "visa",
        }

        async with db_pool.acquire() as conn:
            # Update document with OCR data and expiry
            update_parts = [
                "ocr_status = 'completed'",
                "ocr_completed_at = NOW()",
                "ocr_extracted_data = $1::text::jsonb",
            ]
            params: list[Any] = [to_jsonb(ocr_data)]
            param_idx = 2

            if extracted.get("expiry_date"):
                try:
                    expiry = datetime.strptime(extracted["expiry_date"], "%Y-%m-%d").date()
                    validate_client_document_date(expiry)
                    update_parts.append(f"expiry_date = ${param_idx}")
                    params.append(expiry)
                    param_idx += 1
                except ValueError:
                    logger.debug(
                        "Skipping invalid visa expiry_date format for client %s", client_id
                    )

            if extracted.get("issue_date"):
                try:
                    issue = datetime.strptime(extracted["issue_date"], "%Y-%m-%d").date()
                    update_parts.append(f"issue_date = ${param_idx}")
                    params.append(issue)
                    param_idx += 1
                except ValueError:
                    logger.debug("Skipping invalid visa issue_date format for client %s", client_id)

            if doc_id:
                params.append(doc_id)
                await conn.execute(
                    f"UPDATE documents SET {', '.join(update_parts)}, updated_at = NOW() WHERE id = ${param_idx}",
                    *params,
                )

            # Sync visa data to clients table for notifications and CRM display
            visa_type = extracted.get("visa_type")
            sponsor = extracted.get("sponsor")
            expiry_date_parsed = None
            if extracted.get("expiry_date"):
                try:
                    expiry_date_parsed = datetime.strptime(
                        extracted["expiry_date"], "%Y-%m-%d"
                    ).date()
                    validate_client_document_date(expiry_date_parsed)
                except ValueError:
                    expiry_date_parsed = None
                    logger.info(
                        "crm_enhanced.visa_expiry_unparseable",
                        extra={"raw_expiry_len": len(str(extracted.get("expiry_date")))},
                    )

            sync_parts: list[str] = []
            sync_params: list[Any] = []
            sync_idx = 1

            if expiry_date_parsed:
                sync_parts.append(f"visa_expiry_date = ${sync_idx}")
                sync_params.append(expiry_date_parsed)
                sync_idx += 1

            if visa_type:
                sync_parts.append(f"current_visa_type = ${sync_idx}")
                sync_params.append(visa_type[:50])
                sync_idx += 1

            if sponsor:
                sync_parts.append(f"current_visa_sponsor = ${sync_idx}")
                sync_params.append(sponsor[:255])
                sync_idx += 1

            if sync_parts and not _holder_is_client(
                extracted,
                await conn.fetchrow(
                    "SELECT passport_number, full_name FROM clients WHERE id = $1", client_id
                ),
            ):
                logger.info(
                    "Visa OCR not synced to client %s: holder not read as client", client_id
                )
            elif sync_parts:
                # The client's visa fields describe the client's OWN permit. A
                # document of a family member (`family_member_id` set) keeps its
                # OCR on the document only: the guard sits in the same statement,
                # so it holds whichever caller ran the OCR. No doc_id (NULL)
                # matches no document and keeps the client sync as before.
                sync_params.extend([client_id, doc_id])
                result = await conn.execute(
                    f"UPDATE clients SET {', '.join(sync_parts)}, updated_at = NOW() "
                    f"WHERE id = ${sync_idx} AND NOT EXISTS ("
                    f"SELECT 1 FROM documents WHERE id = ${sync_idx + 1} "
                    "AND family_member_id IS NOT NULL)",
                    *sync_params,
                )
                if result == "UPDATE 0":
                    logger.info(
                        "Visa OCR not synced to client %s: family member document or no client row",
                        client_id,
                    )
                else:
                    logger.info(
                        "Synced visa OCR to client %s: type=%s, expiry=%s, sponsor=%s",
                        client_id,
                        bool(visa_type),
                        bool(expiry_date_parsed),
                        bool(sponsor),
                    )

        logger.info(
            "Auto OCR visa completed for client %s (visa_type extracted: %s)",
            client_id,
            bool(extracted.get("visa_type")),
        )
        return {"success": True, "extracted": extracted}

    except Exception as e:
        logger.error("Auto OCR visa failed for client %s: %s", client_id, type(e).__name__)
        return {"success": False, "error": _OCR_FAILED}


async def _linked_company_for_ocr(conn: Any, client_id: int) -> Any:
    """The client's linked company for an NIB/NPWP OCR write, with the link count.

    One row (`id` = lowest linked company id, `linked` = distinct companies
    linked) or None when the client has no company. With more than one linked
    company the document cannot be tied to one of them, so the callers write to
    no company (DAI-236, fail-closed).
    """
    return await conn.fetchrow(
        """SELECT min(c.id) AS id, count(DISTINCT c.id) AS linked FROM companies c
        JOIN client_company_links ccl ON ccl.company_id = c.id
        WHERE ccl.client_id = $1
        HAVING count(*) > 0""",
        client_id,
    )


def _links_more_than_one_company(company: Any) -> bool:
    # A row without the count is read as the single company it names.
    return company is not None and (company.get("linked") or 1) > 1


async def _auto_ocr_nib(
    db_pool: Any, client_id: int, file_id: str, doc_id: int | None = None
) -> dict:
    """
    OCR on NIB (Nomor Induk Berusaha) document → extract NIB number, company_name, KBLI codes.
    Updates companies table if client has a linked company. A NIB already on the company is
    never replaced: a different NIB is logged as a conflict and nothing is written to the company.
    A client linked to more than one company gets no company write (DAI-236).
    Uses the shared app-level pool passed in to avoid connection churn.
    """
    try:
        # Download from Drive + OCR (CLI free → API fallback)
        image_data, mime_type = await _download_drive_file(file_id)

        ocr_prompt = "Extract from this NIB (Nomor Induk Berusaha) document: nib_number, company_name, kbli_codes (array of strings), address, issue_date (YYYY-MM-DD), capital_amount, confidence (0-1)."

        response_text = await _gemini_ocr(image_data, mime_type, ocr_prompt)
        logger.info("Auto OCR NIB response for client %s: %d chars", client_id, len(response_text))

        extracted = extract_json_from_llm_response(response_text)
        if not extracted:
            logger.error("Auto OCR NIB JSON parsing failed for client %s", client_id)
            return {"success": False, "error": "Could not parse OCR response"}

        ocr_data = {
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "auto_triggered": True,
            "raw_response": extracted,
            "file_id": file_id,
            "document_type": "nib",
        }

        async with db_pool.acquire() as conn:
            # Update document with OCR data
            if doc_id:
                await conn.execute(
                    """UPDATE documents
                    SET ocr_status = 'completed', ocr_completed_at = NOW(),
                        ocr_extracted_data = $1::text::jsonb, updated_at = NOW()
                    WHERE id = $2""",
                    to_jsonb(ocr_data),
                    doc_id,
                )

            # Try to update linked company
            if extracted.get("nib_number") or extracted.get("company_name"):
                company = await _linked_company_for_ocr(conn, client_id)
                if _links_more_than_one_company(company):
                    # The NIB cannot be tied to one of the companies: none is written.
                    # Ids and the count only; the values stay out of the log.
                    logger.warning(
                        "NIB OCR not written to any company: client %s is linked to %s "
                        "companies (document %s)",
                        client_id,
                        company["linked"],
                        doc_id,
                    )
                elif company:
                    nib = str(extracted["nib_number"]) if extracted.get("nib_number") else None
                    # Fill an empty NIB; never replace one already set. The same NIB in another
                    # format is no conflict and keeps the stored text. The check is in the
                    # statement, so a NIB set since the read above is not overwritten either.
                    result = await conn.execute(
                        """UPDATE companies
                        SET nib = CASE WHEN btrim(COALESCE(nib, '')) = ''
                                       THEN COALESCE($1::text, nib) ELSE nib END,
                            company_name = COALESCE($2::text, company_name),
                            updated_at = NOW()
                        WHERE id = $3
                          AND ($1::text IS NULL
                               OR btrim(COALESCE(nib, '')) = ''
                               OR nib = $1::text
                               OR (regexp_replace($1::text, '[^0-9]', '', 'g') <> ''
                                   AND regexp_replace(nib, '[^0-9]', '', 'g')
                                       = regexp_replace($1::text, '[^0-9]', '', 'g')))""",
                        nib,
                        extracted.get("company_name") or None,
                        company["id"],
                    )
                    if result == "UPDATE 0":
                        # The document may belong to another company, so its name is not
                        # written either. The values stay out of the log.
                        logger.warning(
                            "NIB OCR conflict: company %s already has a different NIB, nothing "
                            "written (client %s, document %s)",
                            company["id"],
                            client_id,
                            doc_id,
                        )

        logger.info(
            "Auto OCR NIB completed for client %s (nib_number extracted: %s)",
            client_id,
            bool(extracted.get("nib_number")),
        )
        return {"success": True, "extracted": extracted}

    except Exception as e:
        logger.error("Auto OCR NIB failed for client %s: %s", client_id, type(e).__name__)
        return {"success": False, "error": str(e)}


async def _auto_ocr_npwp(
    db_pool: Any, client_id: int, file_id: str, doc_id: int | None = None
) -> dict:
    """
    OCR on NPWP (tax ID) document → extract NPWP number, address, KPP.
    Fills the linked company's empty NPWP, or the client's custom_fields when
    there is no company; a family member's document updates neither, and a
    client linked to more than one company gets neither write (DAI-236).
    Uses the shared app-level pool passed in to avoid connection churn.
    """
    try:
        # Download from Drive + OCR (CLI free → API fallback)
        image_data, mime_type = await _download_drive_file(file_id)

        ocr_prompt = "Extract from this NPWP (Indonesian Tax ID) document: npwp_number, full_name, address, kpp_name (Kantor Pelayanan Pajak), registration_date (YYYY-MM-DD), confidence (0-1)."

        response_text = await _gemini_ocr(image_data, mime_type, ocr_prompt)
        logger.info("Auto OCR NPWP response for client %s: %d chars", client_id, len(response_text))

        extracted = extract_json_from_llm_response(response_text)
        if not extracted:
            logger.error("Auto OCR NPWP JSON parsing failed for client %s", client_id)
            return {"success": False, "error": "Could not parse OCR response"}

        ocr_data = {
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "auto_triggered": True,
            "raw_response": extracted,
            "file_id": file_id,
            "document_type": "npwp",
        }

        async with db_pool.acquire() as conn:
            # Update document with OCR data
            if doc_id:
                await conn.execute(
                    """UPDATE documents
                    SET ocr_status = 'completed', ocr_completed_at = NOW(),
                        ocr_extracted_data = $1::text::jsonb, updated_at = NOW()
                    WHERE id = $2""",
                    to_jsonb(ocr_data),
                    doc_id,
                )

            # Update client NPWP fields. A family member's document carries the
            # family member's NPWP, so its OCR stays on the document only: each
            # write below skips a document with `family_member_id`, in the same
            # statement, whichever caller ran the OCR. No doc_id (NULL) matches
            # no document and keeps the write as before.
            if extracted.get("npwp_number"):
                # Check if this is a company NPWP (linked company exists)
                company = await _linked_company_for_ocr(conn, client_id)
                if _links_more_than_one_company(company):
                    # A company NPWP that cannot be tied to one of the companies is
                    # written to none of them, nor to the client as a personal NPWP.
                    logger.warning(
                        "NPWP OCR not written to any company: client %s is linked to %s "
                        "companies (document %s)",
                        client_id,
                        company["linked"],
                        doc_id,
                    )
                elif company:
                    # Fill an empty company NPWP; never replace one already set.
                    try:
                        result = await conn.execute(
                            """UPDATE companies SET npwp_company = $1, updated_at = NOW()
                            WHERE id = $2
                              AND (npwp_company IS NULL OR npwp_company = '')
                              AND NOT EXISTS (
                                  SELECT 1 FROM documents
                                  WHERE id = $3 AND family_member_id IS NOT NULL
                              )""",
                            extracted["npwp_number"],
                            company["id"],
                            doc_id,
                        )
                        if result == "UPDATE 0":
                            logger.info(
                                "NPWP OCR not written to company %s: family member document "
                                "or NPWP already set",
                                company["id"],
                            )
                    except asyncpg.UniqueViolationError:
                        # npwp_company is unique: another company already holds
                        # this NPWP. The value stays out of the log.
                        logger.warning(
                            "NPWP OCR not written to company %s: NPWP already used by another company",
                            company["id"],
                        )
                else:
                    # Personal NPWP → update clients custom_fields
                    await conn.execute(
                        """UPDATE clients
                        SET custom_fields = COALESCE(custom_fields, '{}'::jsonb) || $1::text::jsonb,
                            updated_at = NOW()
                        WHERE id = $2
                          AND NOT EXISTS (
                              SELECT 1 FROM documents
                              WHERE id = $3 AND family_member_id IS NOT NULL
                          )""",
                        to_jsonb(
                            {"npwp": extracted["npwp_number"], "kpp": extracted.get("kpp_name")},
                        ),
                        client_id,
                        doc_id,
                    )

        logger.info(
            "Auto OCR NPWP completed for client %s (npwp_number extracted: %s)",
            client_id,
            bool(extracted.get("npwp_number")),
        )
        return {"success": True, "extracted": extracted}

    except Exception as e:
        logger.error("Auto OCR NPWP failed for client %s: %s", client_id, type(e).__name__)
        return {"success": False, "error": str(e)}


async def _auto_ocr_company_profile(
    db_pool: Any, client_id: int, file_id: str, doc_id: int | None = None
) -> dict:
    """
    OCR on Profil Perseroan / Company Profile document.
    Extracts: shareholders, capital, akta, SK, notaris, address, KBLI.
    Saves to companies.custom_fields via client → company link.
    """
    try:
        image_data, mime_type = await _download_drive_file(file_id)

        ocr_prompt = (
            "Extract from this Indonesian company profile (Profil Perseroan) document. "
            "Return JSON with these fields: "
            "company_name, authorized_capital (number in IDR), paid_up_capital (number in IDR), "
            "shareholders (array of objects with: name, passport, nationality, role, shares, value), "
            "akta_no (string), akta_date (YYYY-MM-DD), "
            "sk_no (string, AHU number), sk_date (YYYY-MM-DD), "
            "notaris (string, full name with title), notaris_kedudukan (string, city), "
            "registered_address (string, full address), "
            "company_status (TERTUTUP/TERBUKA), jangka_waktu (string), "
            "kbli_codes (array of strings if present), risk_status (string if present), "
            "share_price (number per share), total_shares (number), "
            "confidence (0-1)."
        )

        response_text = await _gemini_ocr(image_data, mime_type, ocr_prompt)
        logger.info(
            "Auto OCR company profile response for client %s: %d chars",
            client_id,
            len(response_text),
        )

        extracted = extract_json_from_llm_response(response_text)
        if not extracted:
            logger.error("Auto OCR company profile JSON parsing failed for client %s", client_id)
            return {"success": False, "error": "Could not parse OCR response"}

        # Build custom_fields update
        custom_fields: dict[str, str] = {}
        for key in [
            "authorized_capital",
            "paid_up_capital",
            "shareholders",
            "akta_no",
            "akta_date",
            "sk_no",
            "sk_date",
            "notaris",
            "notaris_kedudukan",
            "company_status",
            "jangka_waktu",
            "kbli_codes",
            "risk_status",
            "share_price",
            "total_shares",
        ]:
            val = extracted.get(key)
            if val is not None:
                if isinstance(val, (list, dict)):
                    import json as json_module

                    custom_fields[key] = json_module.dumps(val)
                else:
                    custom_fields[key] = str(val)

        async with db_pool.acquire() as conn:
            # Update document OCR status
            if doc_id:
                ocr_data = {
                    "extracted_at": datetime.now(timezone.utc).isoformat(),
                    "auto_triggered": True,
                    "raw_response": extracted,
                    "file_id": file_id,
                    "document_type": "company_profile",
                }
                await conn.execute(
                    """UPDATE documents SET ocr_status = 'completed', ocr_completed_at = NOW(),
                       ocr_extracted_data = $1::text::jsonb, updated_at = NOW() WHERE id = $2""",
                    to_jsonb(ocr_data),
                    doc_id,
                )

            # Find company linked to this client
            company_id = await conn.fetchval(
                """SELECT c.id FROM companies c
                   JOIN client_company_links ccl ON ccl.company_id = c.id
                   WHERE ccl.client_id = $1 LIMIT 1""",
                client_id,
            )

            if company_id and custom_fields:
                import json as json_module

                update_parts = [
                    "custom_fields = CASE WHEN custom_fields IS NULL "
                    "OR jsonb_typeof(custom_fields) = 'object' "
                    "THEN COALESCE(custom_fields, '{}'::jsonb) || $1::text::jsonb "
                    "ELSE custom_fields END",
                    "updated_at = NOW()",
                ]
                params: list[Any] = [json_module.dumps(custom_fields)]
                idx = 2

                addr = extracted.get("registered_address")
                if addr:
                    update_parts.append(f"registered_address = ${idx}")
                    params.append(str(addr)[:500])
                    idx += 1

                akta = extracted.get("akta_no")
                if akta:
                    update_parts.append(f"akta_pendirian_no = ${idx}")
                    params.append(str(akta)[:100])
                    idx += 1

                sk = extracted.get("sk_no")
                if sk:
                    update_parts.append(f"sk_menhumkam_no = ${idx}")
                    params.append(str(sk)[:100])
                    idx += 1

                params.append(company_id)
                cf_type = await conn.fetchval(
                    f"UPDATE companies SET {', '.join(update_parts)} WHERE id = ${idx} "
                    "RETURNING jsonb_typeof(custom_fields)",
                    *params,
                )
                if cf_type != "object":
                    logger.warning(
                        "Auto OCR company profile: company %s custom_fields is %s, "
                        "OCR fields not merged",
                        id_fact(company_id),
                        cf_type,
                    )
                logger.info(
                    "Auto OCR company profile: updated company %s with %d fields",
                    company_id,
                    len(custom_fields),
                )

        return {"success": True, "extracted": extracted}

    except Exception as e:
        logger.error(
            "Auto OCR company profile failed for client %s: %s", client_id, type(e).__name__
        )
        return {"success": False, "error": str(e)}


async def _auto_classify_content(file_id: str) -> dict[str, Any]:
    """Content-based document classification via Gemini Vision.

    Used as a fallback when filename keywords don't match any known doc-type
    in dispatch_ocr_by_folder. Reads the actual file content from Drive,
    asks Gemini Vision to classify into one of the known types, returns a
    dict with the detected type + confidence.

    The classifier is deliberately small/cheap (single Vision call, JSON-only
    response) so it can run on every uploaded file without blowing the OCR
    budget. The downstream OCR handler (passport/visa/nib/npwp/etc.) is the
    expensive step and only runs when classification confidence > 0.7.

    Returns:
        {
            "document_type": "passport" | "visa" | "nib" | "npwp" |
                             "company_profile" | "akta" | "spt" | "faktur" |
                             "bukti_potong" | "contract" | "family_doc" |
                             "unknown",
            "confidence": float (0.0-1.0),
            "language": "id" | "en" | "mixed" | "unknown",
            "reasoning": str (one-line),
        }
        or {"error": str} on failure.
    """
    try:
        image_data, mime_type = await _download_drive_file(file_id)

        classification_prompt = (
            "You are a document classifier for an Indonesian business services CRM "
            "(immigration, visa, company setup, tax). "
            "Classify the document shown in the image/PDF into ONE of these types:\n"
            "- passport: any passport bio page (any nationality)\n"
            "- visa: KITAS, KITAP, ITAS, ITAP, VOA, B211, C2, C7, telex visa, e-visa\n"
            "- nib: Nomor Induk Berusaha (Indonesian business ID), OSS document\n"
            "- npwp: Nomor Pokok Wajib Pajak (Indonesian tax ID), personal or company\n"
            "- company_profile: Profil Perseroan, company presentation, profilo aziendale\n"
            "- akta: Akta Pendirian/Perubahan, notarial deed (Indonesian)\n"
            "- spt: Surat Pemberitahuan Tahunan (Indonesian annual tax return)\n"
            "- faktur: Faktur Pajak (Indonesian VAT/PPN tax invoice)\n"
            "- bukti_potong: bukti potong PPh (Indonesian withholding tax certificate)\n"
            "- contract: lease, rental agreement, MOU, perjanjian, kontrak\n"
            "- family_doc: kartu keluarga (KK), akta nikah (marriage), akta kelahiran (birth)\n"
            "- unknown: cannot classify with confidence\n\n"
            'Return ONLY valid JSON: {"document_type": "<type>", "confidence": <0.0-1.0>, '
            '"language": "id|en|mixed|unknown", "reasoning": "<one-line why>"}. '
            "No markdown, no extra text."
        )

        response_text = await _gemini_ocr(image_data, mime_type, classification_prompt)
        extracted = extract_json_from_llm_response(response_text)
        if not extracted:
            logger.warning(
                "Content classifier: JSON parse failed for file %s (%d chars)",
                file_id,
                len(response_text),
            )
            return {"error": "Could not parse classifier response"}

        doc_type = extracted.get("document_type", "unknown")
        confidence = float(extracted.get("confidence", 0.0))
        logger.info(
            "Content classifier: file %s → type=%s confidence=%s language=%s",
            file_id,
            _log_label(doc_type, _CLASSIFIER_LOG_TYPES),
            _log_confidence(confidence),
            _log_label(extracted.get("language"), _CLASSIFIER_LOG_LANGUAGES),
        )
        return {
            "document_type": doc_type,
            "confidence": confidence,
            "language": extracted.get("language", "unknown"),
            "reasoning": extracted.get("reasoning", ""),
        }

    except Exception as e:
        logger.error("Content classifier failed for file %s: %s", file_id, type(e).__name__)
        return {"error": str(e)}


async def _dispatch_ocr_by_folder(
    db_pool: Any,
    client_id: int,
    file_id: str,
    folder_name: str,
    filename: str,
    doc_id: int | None = None,
    document_type: str | None = None,
) -> dict:
    """Central OCR dispatcher — delegates to shared service."""
    from backend.services.documents.ocr_dispatcher_service import (
        dispatch_ocr_by_folder as _shared_dispatch,
    )

    return await _shared_dispatch(
        db_pool=db_pool,
        client_id=client_id,
        file_id=file_id,
        folder_name=folder_name,
        filename=filename,
        doc_id=doc_id,
        document_type=document_type,
    )


router = APIRouter(prefix="/api/crm", tags=["crm-enhanced"])


# ============================================
# MODELS
# ============================================


class FamilyMemberCreate(BaseModel):
    full_name: str
    relationship: str  # 'spouse', 'child', 'parent', 'sibling', 'other'
    date_of_birth: str | None = None
    nationality: str | None = None
    passport_number: str | None = None
    passport_expiry: str | None = None
    current_visa_type: str | None = None
    visa_expiry: str | None = None
    email: str | None = None
    phone: str | None = None
    notes: str | None = None

    @field_validator("passport_expiry", "visa_expiry")
    @classmethod
    def validate_document_dates(cls, value: str | None) -> str | None:
        return _validate_document_date_string(value)


class FamilyMemberUpdate(BaseModel):
    full_name: str | None = None
    relationship: str | None = None
    date_of_birth: str | None = None
    nationality: str | None = None
    passport_number: str | None = None
    passport_expiry: str | None = None
    current_visa_type: str | None = None
    visa_expiry: str | None = None
    email: str | None = None
    phone: str | None = None
    notes: str | None = None

    @field_validator("passport_expiry", "visa_expiry")
    @classmethod
    def validate_document_dates(cls, value: str | None) -> str | None:
        return _validate_document_date_string(value)


class DocumentCreate(BaseModel):
    document_type: str
    document_category: str | None = None  # 'immigration', 'pma', 'tax', 'personal'
    file_name: str | None = None
    file_id: str | None = None  # Google Drive file ID
    file_url: str | None = None
    google_drive_file_url: str | None = None
    expiry_date: str | None = None
    notes: str | None = None
    family_member_id: int | None = None  # If document belongs to family member
    practice_id: int | None = None

    @field_validator("expiry_date")
    @classmethod
    def validate_document_date(cls, value: str | None) -> str | None:
        return _validate_document_date_string(value)


class DocumentUpdate(BaseModel):
    document_type: str | None = None
    document_category: str | None = None
    file_name: str | None = None
    file_id: str | None = None
    file_url: str | None = None
    google_drive_file_url: str | None = None
    expiry_date: str | None = None
    status: str | None = None
    notes: str | None = None
    is_archived: bool | None = None
    client_visible: bool | None = None

    @field_validator("expiry_date")
    @classmethod
    def validate_document_date(cls, value: str | None) -> str | None:
        return _validate_document_date_string(value)


class ClientProfileUpdate(BaseModel):
    """`google_drive_folder_id` is deliberately NOT a field here (removed
    2026-08-09, PENDING-ARMS adversarial review of the Drive write-provenance
    fix). This column is the trust anchor `assert_drive_file_belongs_to_client`
    checks new document `file_id`s against — accepting it from a generic
    profile PATCH let any caller with write access to a client poison that
    anchor with an arbitrary folder id, then either read the victim folder's
    contents through the read proxy directly or launder a foreign document
    through the new write guard. The canonical, backend-controlled path is
    `POST /clients/{id}/ensure-drive-folder` (`crm_clients.py`), which creates
    the folder itself under a per-client advisory lock and never takes a
    caller-supplied folder id. No live frontend flow ever sent this field
    through `PATCH .../profile` (grepped `apps/mouth`, 2026-08-09)."""

    avatar_url: AvatarUrl = None
    date_of_birth: str | None = None
    passport_expiry: str | None = None
    company_name: str | None = None

    @field_validator("passport_expiry")
    @classmethod
    def validate_document_date(cls, value: str | None) -> str | None:
        return _validate_document_date_string(value)

    @field_validator("date_of_birth")
    @classmethod
    def validate_not_minor(cls, v: str | None) -> str | None:
        """Block standalone profiles for minors and asyncpg date-infinity sentinels."""
        if not v:
            return v
        try:
            dob = datetime.strptime(v, "%Y-%m-%d").date()
            if dob in (date.min, date.max):
                raise ValueError("date_of_birth cannot be 0001-01-01 or 9999-12-31")
            today = datetime.now(tz=timezone.utc).date()
            age = (today - dob).days // 365
            if age < 18:
                raise ValueError(
                    f"MINORE ({age} anni): i clienti under 18 non possono avere profilo singolo. "
                    "Collegare al profilo del genitore tramite family members.",
                )
        except ValueError as e:
            if "MINORE" in str(e) or "0001-01-01 or 9999-12-31" in str(e):
                raise
            # Invalid date format — handled elsewhere
        return v


# ============================================
# CLIENT PROFILE ENDPOINTS
# ============================================


def _optional_request_auth_method(request: Request) -> str | None:
    """Read HybridAuthMiddleware's auth_method/auth_type when present on the HTTP request."""
    state_user = getattr(request.state, "user", None)
    if isinstance(state_user, dict):
        method = state_user.get("auth_method")
        if isinstance(method, str) and method.strip():
            return method.strip()
        # Middleware authenticated this request without a recognized auth_method: fail closed.
        return "unknown"
    auth_type = getattr(request.state, "auth_type", None)
    if isinstance(auth_type, str) and auth_type.strip():
        return auth_type.strip()
    return None


@router.get("/clients/{client_id}/profile")
async def get_client_profile(
    client_id: int,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
    request_auth_method: str | None = Depends(_optional_request_auth_method),
) -> dict[str, Any]:
    """
    Get enhanced client profile with family members, documents, and expiry alerts.
    """
    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True)
        # Get client with extended fields
        client = await conn.fetchrow(
            """
            SELECT
                id, uuid, full_name, email, phone, whatsapp,
                nationality, passport_number, passport_expiry,
                date_of_birth, gender, avatar_url, company_name,
                google_drive_folder_id, status, client_type,
                assigned_to, tax_consultant, address, notes, tags, custom_fields,
                first_contact_date, last_interaction_date,
                birthplace, npwp, nib, lead_source,
                created_at, updated_at, created_by
            FROM clients
            WHERE id = $1 AND deleted_at IS NULL
            """,
            client_id,
        )

        if not client:
            raise HTTPException(status_code=404, detail="Client not found")

        viewer_can_write = can_write_client(
            current_user, client.get("assigned_to"), client.get("created_by")
        )
        # Direct unit tests omit `request_auth_method` and receive the unresolved Depends marker.
        tax_doc_user = (
            {**current_user, "auth_method": request_auth_method}
            if isinstance(request_auth_method, str)
            else current_user
        )
        viewer_can_manage_tax_documents = can_manage_client_tax_documents(
            tax_doc_user,
            client.get("assigned_to"),
            client.get("created_by"),
            client.get("tax_consultant"),
        )
        client = {k: v for k, v in dict(client).items() if k != "created_by"}

        # Get family members
        family_members = await conn.fetch(
            """
            SELECT
                id, full_name, relationship, date_of_birth,
                nationality, passport_number, passport_expiry,
                current_visa_type, visa_expiry, email, phone, notes,
                created_at, updated_at
            FROM client_family_members
            WHERE client_id = $1
            ORDER BY
                CASE relationship
                    WHEN 'spouse' THEN 1
                    WHEN 'child' THEN 2
                    ELSE 3
                END,
                full_name
            """,
            client_id,
        )

        # Get documents grouped by category
        documents = await conn.fetch(
            f"""
            SELECT
                d.id, d.client_id, d.document_type, d.document_category,
                d.file_name, d.file_id, d.file_url, d.google_drive_file_url,
                d.status, d.expiry_date, d.issue_date, d.fiscal_year, d.fiscal_period, d.notes,
                d.family_member_id,
                d.practice_id, d.created_at, d.updated_at,
                d.deleted_at, d.uploaded_source, d.ocr_extracted_data, d.client_visible,
                {VERIFIED_MULTIPLE_REENTRY_EXPIRY} AS multiple_reentry_expiry,
                fm.full_name as family_member_name,
                CASE
                    WHEN d.expiry_date <= CURRENT_DATE THEN 'expired'
                    WHEN d.expiry_date <= CURRENT_DATE + INTERVAL '8 months' THEN 'red'
                    WHEN d.expiry_date <= CURRENT_DATE + INTERVAL '12 months' THEN 'yellow'
                    ELSE 'green'
                END as alert_color
            FROM documents d
            LEFT JOIN client_family_members fm ON d.family_member_id = fm.id
            WHERE d.client_id = $1
              AND (d.is_archived IS NULL OR d.is_archived = false)
              AND {admin_document_not_team_deleted_clause("d")}
            ORDER BY d.document_category, d.document_type
            """,
            client_id,
        )

        # Load the visa index catalogue once per request (single query, same
        # connection) so the resolver can lead with the official index name
        # (e.g. "E23 — Working KITAS") instead of just the family. A failed
        # catalogue query must never break the profile — fall back to
        # code-only labels (resolve_permit_label(..., catalogue=None) still
        # parses the index, see permit_label.py).
        try:
            catalogue_rows = await conn.fetch("SELECT upper(code) AS code, name FROM visa_types")
            visa_catalogue = {row["code"]: row["name"] for row in catalogue_rows}
        except Exception:
            logger.warning(
                "visa_types catalogue query failed; falling back to code-only permit labels",
                exc_info=True,
            )
            visa_catalogue = None

        # Derive a precise permit label per document from `document_type` +
        # whatever OCR already extracted (`ocr_extracted_data->raw_response`)
        # — never invent one when there is no evidence (see permit_label.py).
        # The raw OCR blob itself (full_name, address, capital_amount, …) is
        # NOT forwarded to the client — only the resolved, display-ready
        # fields are.
        documents_out: list[dict[str, Any]] = []
        attention_docs: list[dict[str, Any]] = []
        for d in documents:
            doc = dict(d)
            ocr_data = from_jsonb(doc.pop("ocr_extracted_data", None))
            # Raw OCR stays server-side: only the attention classifier reads it.
            attention_docs.append({**doc, "ocr_extracted_data": ocr_data})
            permit = resolve_permit_label(
                doc.get("document_type"), ocr_data, catalogue=visa_catalogue
            )
            if permit:
                doc["permit_family"] = permit["permit_family"]
                doc["permit_code"] = permit["permit_code"]
                doc["permit_label"] = permit["permit_label"]
                doc["permit_family_label"] = permit["permit_family_label"]
                doc["permit_stay_index"] = permit["permit_stay_index"]
                if permit["permit_number"]:
                    doc["permit_number"] = permit["permit_number"]
                if permit["permit_sponsor"]:
                    doc["permit_sponsor"] = permit["permit_sponsor"]
            documents_out.append(doc)

        # Get expiry alerts
        expiry_alerts = await conn.fetch(
            """
            SELECT
                entity_type, entity_id, entity_name, document_type,
                expiry_date, days_until_expiry, alert_color
            FROM client_expiry_alerts_view
            WHERE client_id = $1
              AND alert_color IN ('expired', 'red', 'yellow')
            ORDER BY
                CASE alert_color
                    WHEN 'expired' THEN 1
                    WHEN 'red' THEN 2
                    WHEN 'yellow' THEN 3
                END,
                expiry_date
            """,
            client_id,
        )

        # Get practices with financial + assignment fields for frontend
        practices = await conn.fetch(
            """
            SELECT
                p.id, p.status, p.priority, p.expiry_date, p.start_date,
                p.completion_date, p.title,
                p.quoted_price, p.actual_price, p.paid_amount, p.payment_status,
                p.expected_completion_date AS estimated_completion,
                p.updated_at,
                p.assigned_to,
                p.family_member_id,
                fm.full_name as family_member_name,
                fm.relationship as family_member_relationship,
                COALESCE(pt.code, p.practice_type_code) as practice_type_code,
                COALESCE(pt.name, p.title) as practice_type_name,
                pt.category AS practice_category,
                psc.company_id AS subject_company_id,
                sc.company_name AS subject_company_name,
                CASE
                    WHEN p.expiry_date <= CURRENT_DATE THEN 'expired'
                    WHEN p.expiry_date <= CURRENT_DATE + INTERVAL '8 months' THEN 'red'
                    WHEN p.expiry_date <= CURRENT_DATE + INTERVAL '12 months' THEN 'yellow'
                    ELSE 'green'
                END as alert_color
            FROM practices p
            LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
            LEFT JOIN client_family_members fm ON p.family_member_id = fm.id
            LEFT JOIN practice_subject_company psc ON psc.practice_id = p.id
            LEFT JOIN companies sc ON sc.id = psc.company_id
            WHERE p.client_id = $1
            ORDER BY
                CASE p.status
                    WHEN 'on_process' THEN 1
                    WHEN 'sending_invoice' THEN 2
                    WHEN 'waiting_documents' THEN 3
                    ELSE 4
                END,
                p.created_at DESC
            """,
            client_id,
        )

        # Get company links
        company_links = await conn.fetch(
            """
            SELECT
                ccl.id, ccl.company_id, ccl.role, ccl.is_primary,
                ccl.ownership_percentage, ccl.status, ccl.notes,
                c.company_name, c.company_type, c.brand_name, c.kbli_code,
                c.kbli_description, c.nib, c.npwp_company,
                c.akta_pendirian_no, c.akta_pendirian_date,
                c.akta_perubahan_no, c.akta_perubahan_date,
                c.sk_menhumkam_no, c.sk_menhumkam_date,
                c.registered_address, c.office_address, c.city, c.province,
                c.company_phone, c.company_email,
                c.status as company_status, c.setup_progress,
                c.custom_fields
            FROM client_company_links ccl
            JOIN companies c ON ccl.company_id = c.id
            WHERE ccl.client_id = $1
            ORDER BY ccl.is_primary DESC, c.company_name
            """,
            client_id,
        )

        # Get company documents via company_links
        company_documents = await conn.fetch(
            """
            SELECT
                cd.id, cd.uuid, cd.company_id, cd.document_type, cd.document_subtype,
                cd.document_number, cd.document_title, cd.description,
                cd.issue_date, cd.expiry_date, cd.fiscal_year, cd.status,
                cd.google_drive_file_id, cd.google_drive_file_url,
                cd.file_name, cd.file_size_kb, cd.mime_type,
                cd.is_verified, cd.created_at, cd.updated_at,
                c.company_name
            FROM company_documents cd
            JOIN companies c ON cd.company_id = c.id
            WHERE cd.company_id IN (
                SELECT company_id FROM client_company_links WHERE client_id = $1
            )
            AND cd.status = 'active'
            ORDER BY c.company_name, cd.document_type, cd.created_at DESC
            """,
            client_id,
        )

        # "Needs attention" (owner rules 2026-11-03) — additive next to the
        # legacy view-based `expiry_alerts` / `stats`. A failure here must
        # never break the profile.
        # One WITA day for the whole payload: the attention rows are computed for it and
        # the card derives every document date from the same value (`as_of`).
        today = today_wita()
        try:
            lkpm_rows = await conn.fetch(
                """
                SELECT r.company_id, r.quarter, r.year, r.status, r.oss_submitted,
                       EXISTS (SELECT 1 FROM lkpm_receipts rc
                               WHERE rc.lkpm_report_id = r.id) AS has_receipts
                FROM lkpm_reports r
                WHERE r.company_id IN (
                        SELECT company_id FROM client_company_links WHERE client_id = $1
                      )
                   OR (r.client_id = $1 AND r.company_id IS NULL)
                """,
                client_id,
            )
            attention_payload = build_client_attention(
                client=dict(client),
                family_members=[dict(fm) for fm in family_members],
                documents=attention_docs,
                company_links=[dict(cl) for cl in company_links],
                company_documents=[dict(cd) for cd in company_documents],
                lkpm_reports=[dict(r) for r in lkpm_rows],
                catalogue=visa_catalogue,
                today=today,
            )
            attention_payload["attention_error"] = None
        except Exception as exc:
            # The exception text can echo a client field value; log the type only.
            logger.warning("client attention build failed: %s", type(exc).__name__)
            attention_payload = {
                "attention": [],
                "attention_stats": {"expired": 0, "urgent": 0, "upcoming": 0, "done": 0},
                "attention_error": "attention_build_failed",
            }

        return {
            "client": dict(client),
            "viewer_can_write": viewer_can_write,
            "viewer_can_create_company": can_create_company(current_user),
            "viewer_can_manage_tax_documents": viewer_can_manage_tax_documents,
            "family_members": [dict(fm) for fm in family_members],
            "documents": documents_out,
            "expiry_alerts": [dict(a) for a in expiry_alerts],
            **attention_payload,
            "as_of": today.isoformat(),
            "practices": [dict(p) for p in practices],
            "company_links": [dict(cl) for cl in company_links],
            "company_documents": [dict(cd) for cd in company_documents],
            "stats": {
                "family_count": len(family_members),
                "documents_count": len(documents),
                "practices_count": len(practices),
                "company_count": len(company_links),
                "company_documents_count": len(company_documents),
                "expired_count": sum(1 for a in expiry_alerts if a["alert_color"] == "expired"),
                "red_alerts": sum(1 for a in expiry_alerts if a["alert_color"] == "red"),
                "yellow_alerts": sum(1 for a in expiry_alerts if a["alert_color"] == "yellow"),
            },
        }


@router.get("/clients/{client_id}/recap")
async def get_client_recap(
    client_id: int,
    scope: str = Query(..., pattern="^(immigration|company)$"),
    company_id: int | None = Query(None),
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """Short AI recap for the kita client card; a model failure yields text=null, never a 5xx."""
    from backend.services.crm import client_recap as recap

    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True)
        if not recap.RECAP_ENABLED:
            return recap.empty_recap(scope)
        subject_key = ""
        try:
            if scope == recap.SCOPE_IMMIGRATION:
                inputs = await recap.fetch_immigration_inputs(conn, client_id)
                facts = recap.build_immigration_facts(**inputs)
            else:
                resolved = await recap.resolve_company_id(conn, client_id, company_id)
                if resolved is None:
                    return recap.empty_recap(scope)
                subject_key = str(resolved)
                facts = recap.build_company_facts(
                    **await recap.fetch_company_inputs(conn, resolved)
                )
        except Exception as exc:
            logger.warning(
                "client recap facts failed for client %s: %s", client_id, type(exc).__name__
            )
            return recap.empty_recap(scope)
    return await recap.get_recap(pool, client_id, scope, subject_key, facts)


@router.patch("/clients/{client_id}/profile")
async def update_client_profile(
    client_id: int,
    data: ClientProfileUpdate,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Update client profile fields (avatar, date of birth, passport expiry,
    company name). Does NOT accept `google_drive_folder_id` — see
    `ClientProfileUpdate`'s docstring for why; use
    `POST /clients/{id}/ensure-drive-folder` to associate a Drive folder.
    """
    async with pool.acquire() as _conn:
        await verify_client_access(client_id, current_user, _conn, allow_assigned=True, write=True)
    update_fields = []
    values = []
    param_num = 1

    if data.avatar_url is not None:
        update_fields.append(f"avatar_url = ${param_num}")
        values.append(data.avatar_url)
        param_num += 1

    if data.date_of_birth is not None:
        try:
            date_of_birth = datetime.strptime(data.date_of_birth, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=422, detail="date_of_birth must be YYYY-MM-DD")
        update_fields.append(f"date_of_birth = ${param_num}")
        values.append(date_of_birth)
        param_num += 1

    if data.passport_expiry is not None:
        try:
            passport_expiry = datetime.strptime(data.passport_expiry, "%Y-%m-%d").date()
            validate_client_document_date(passport_expiry)
        except ValueError:
            raise HTTPException(status_code=422, detail="passport_expiry must be YYYY-MM-DD")
        update_fields.append(f"passport_expiry = ${param_num}")
        values.append(passport_expiry)
        param_num += 1

    if data.company_name is not None:
        update_fields.append(f"company_name = ${param_num}")
        values.append(data.company_name)
        param_num += 1

    if not update_fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    values.append(client_id)

    async with pool.acquire() as conn:
        await conn.execute(
            f"""
            UPDATE clients
            SET {", ".join(update_fields)}, updated_at = NOW()
            WHERE id = ${param_num}
            """,
            *values,
        )

    await invalidate_cache("zantara:crm_clients_stats:*")
    return {"success": True, "message": "Client profile updated"}


# ============================================
# COMPANY LINKS ENDPOINTS
# ============================================


@router.get("/companies/by-client/{client_id}")
async def get_client_companies(
    client_id: int,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get all companies linked to a client."""
    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True)
        rows = await conn.fetch(
            """
            SELECT
                ccl.id as link_id, ccl.company_id, ccl.role, ccl.is_primary,
                ccl.ownership_percentage, ccl.shares_count, ccl.start_date,
                ccl.status, ccl.notes,
                c.company_name, c.company_type, c.brand_name, c.kbli_code,
                c.kbli_description, c.nib, c.npwp_company,
                c.akta_pendirian_no, c.akta_pendirian_date,
                c.akta_perubahan_no, c.akta_perubahan_date,
                c.sk_menhumkam_no, c.sk_menhumkam_date,
                c.registered_address, c.office_address, c.city, c.province,
                c.company_phone, c.company_email,
                c.status as company_status, c.setup_progress,
                c.custom_fields
            FROM client_company_links ccl
            JOIN companies c ON ccl.company_id = c.id
            WHERE ccl.client_id = $1
            ORDER BY ccl.is_primary DESC, c.company_name
            """,
            client_id,
        )
        return [dict(r) for r in rows]


@router.get("/companies/{company_id}/documents", operation_id="get_crm_company_documents")
async def get_company_documents(
    company_id: int,
    doc_type: str | None = Query(None),
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Get all documents for a company."""
    async with pool.acquire() as conn:
        if doc_type:
            rows = await conn.fetch(
                """
                SELECT id, uuid, company_id, document_type, document_subtype,
                       document_number, document_title, description,
                       issue_date, expiry_date, status,
                       google_drive_file_id, google_drive_file_url,
                       file_name, file_size_kb, mime_type,
                       is_verified, verified_by, verified_at,
                       created_at, updated_at
                FROM company_documents
                WHERE company_id = $1 AND document_type = $2
                ORDER BY created_at DESC
                """,
                company_id,
                doc_type,
            )
        else:
            rows = await conn.fetch(
                """
                SELECT id, uuid, company_id, document_type, document_subtype,
                       document_number, document_title, description,
                       issue_date, expiry_date, status,
                       google_drive_file_id, google_drive_file_url,
                       file_name, file_size_kb, mime_type,
                       is_verified, verified_by, verified_at,
                       created_at, updated_at
                FROM company_documents
                WHERE company_id = $1
                ORDER BY created_at DESC
                """,
                company_id,
            )
        return [dict(r) for r in rows]


# ============================================
# FAMILY MEMBERS ENDPOINTS
# ============================================


@router.get("/clients/{client_id}/family")
async def get_family_members(
    client_id: int,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> list[Any]:
    """
    Get all family members for a client.
    """
    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True)
        members = await conn.fetch(
            """
            SELECT
                id, full_name, relationship, date_of_birth,
                nationality, passport_number, passport_expiry,
                current_visa_type, visa_expiry, email, phone, notes,
                created_at, updated_at,
                CASE
                    WHEN passport_expiry <= CURRENT_DATE THEN 'expired'
                    WHEN passport_expiry <= CURRENT_DATE + INTERVAL '8 months' THEN 'red'
                    WHEN passport_expiry <= CURRENT_DATE + INTERVAL '12 months' THEN 'yellow'
                    ELSE 'green'
                END as passport_alert,
                CASE
                    WHEN visa_expiry <= CURRENT_DATE THEN 'expired'
                    WHEN visa_expiry <= CURRENT_DATE + INTERVAL '8 months' THEN 'red'
                    WHEN visa_expiry <= CURRENT_DATE + INTERVAL '12 months' THEN 'yellow'
                    ELSE 'green'
                END as visa_alert
            FROM client_family_members
            WHERE client_id = $1
            ORDER BY
                CASE relationship
                    WHEN 'spouse' THEN 1
                    WHEN 'child' THEN 2
                    ELSE 3
                END,
                full_name
            """,
            client_id,
        )
        return [dict(m) for m in members]


@router.post("/clients/{client_id}/family")
async def create_family_member(
    client_id: int,
    data: FamilyMemberCreate,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Add a family member to a client.
    """
    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True, write=True)

        # Sanitize date fields - convert strings to date objects for asyncpg
        date_of_birth = None
        if data.date_of_birth:
            try:
                date_of_birth = datetime.strptime(data.date_of_birth, "%Y-%m-%d").date()
            except ValueError:
                date_of_birth = None

        passport_expiry = None
        if data.passport_expiry:
            try:
                passport_expiry = datetime.strptime(data.passport_expiry, "%Y-%m-%d").date()
                validate_client_document_date(passport_expiry)
            except ValueError:
                passport_expiry = None

        visa_expiry = None
        if data.visa_expiry:
            try:
                visa_expiry = datetime.strptime(data.visa_expiry, "%Y-%m-%d").date()
                validate_client_document_date(visa_expiry)
            except ValueError:
                visa_expiry = None

        member_id = await conn.fetchval(
            """
            INSERT INTO client_family_members (
                client_id, full_name, relationship, date_of_birth,
                nationality, passport_number, passport_expiry,
                current_visa_type, visa_expiry, email, phone, notes
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            RETURNING id
            """,
            client_id,
            data.full_name,
            data.relationship,
            date_of_birth,  # Sanitized
            data.nationality,
            data.passport_number,
            passport_expiry,  # Sanitized
            data.current_visa_type,
            visa_expiry,  # Sanitized
            data.email,
            data.phone,
            data.notes,
        )

        await invalidate_cache("zantara:crm_clients_stats:*")
        return {"id": member_id, "success": True}


@router.patch("/clients/{client_id}/family/{member_id}")
async def update_family_member(
    client_id: int,
    member_id: int,
    data: FamilyMemberUpdate,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Update a family member.
    """
    async with pool.acquire() as _conn:
        await verify_client_access(client_id, current_user, _conn, allow_assigned=True, write=True)
    # Date fields that need string → date object conversion for asyncpg
    date_fields = {"date_of_birth", "passport_expiry", "visa_expiry"}

    update_fields = []
    values = []
    param_num = 1

    for field, value in data.model_dump(exclude_unset=True).items():
        # Convert date fields: empty string → None, valid string → date object
        if field in date_fields:
            if value == "" or value is None:
                value = None
            elif isinstance(value, str):
                try:
                    value = datetime.strptime(value, "%Y-%m-%d").date()
                    if field != "date_of_birth":
                        validate_client_document_date(value)
                except ValueError:
                    value = None

        if value is not None:
            update_fields.append(f"{field} = ${param_num}")
            values.append(value)
            param_num += 1

    if not update_fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    values.extend([member_id, client_id])

    async with pool.acquire() as conn:
        result = await conn.execute(
            f"""
            UPDATE client_family_members
            SET {", ".join(update_fields)}, updated_at = NOW()
            WHERE id = ${param_num} AND client_id = ${param_num + 1}
            """,
            *values,
        )

        if result == "UPDATE 0":
            raise HTTPException(status_code=404, detail="Family member not found")

    await invalidate_cache("zantara:crm_clients_stats:*")
    return {"success": True}


@router.delete("/clients/{client_id}/family/{member_id}")
async def delete_family_member(
    client_id: int,
    member_id: int,
    pool: Any = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Delete a family member.
    """
    async with pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True, write=True)
        result = await conn.execute(
            "DELETE FROM client_family_members WHERE id = $1 AND client_id = $2",
            member_id,
            client_id,
        )
        if result == "DELETE 0":
            raise HTTPException(status_code=404, detail="Family member not found")

    await invalidate_cache("zantara:crm_clients_stats:*")
    return {"success": True}


# ============================================
# DOCUMENTS ENDPOINTS
# ============================================


# DOCUMENT/ALERTS ENDPOINTS → crm_enhanced_documents.py, crm_enhanced_alerts.py
