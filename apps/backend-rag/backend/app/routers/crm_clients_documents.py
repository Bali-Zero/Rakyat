"""
CRM Clients - Document OCR & Metrics

Split from crm_clients.py for maintainability.
Provides: CRM metrics (summary, refresh), Passport OCR (basic + enhanced),
Document soft-delete, NPWP OCR, NIB OCR, Required documents for portal.
"""

import base64
import os
import re
from datetime import datetime, timezone
from typing import Any

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, Field

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.services.crm.metrics import metrics_collector
from backend.app.utils.crm_utils import (
    extract_json_from_llm_response,
    is_crm_admin,
    verify_client_access,
)
from backend.app.utils.error_handlers import handle_database_error
from backend.app.utils.json_utils import to_jsonb
from backend.app.utils.logging_utils import get_logger
from backend.core.cache import invalidate_cache
from backend.services.crm.documents import validate_client_document_date
from backend.services.crm.gender import normalize_gender_lenient
from backend.services.passport_scan.pro_client import (
    ProOcrUnavailable,
    ProOcrUnreadable,
    read_document,
)
from backend.services.passport_scan.prompt import PASSPORT_OCR_PROMPT
from backend.utils.person_name_compare import names_far_apart

logger = get_logger(__name__)

router = APIRouter(prefix="/api/crm/clients", tags=["crm-clients-documents"])


@router.get("/metrics/summary")
async def get_crm_metrics_summary(
    current_user: dict = Depends(get_current_user),
    _db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> Any:
    """
    Get CRM metrics summary for dashboard
    """
    try:
        user_email = current_user.get("email", "")
        if not user_email:
            raise HTTPException(status_code=401, detail="Authentication required")

        return await metrics_collector.get_metrics_summary()

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


@router.post("/metrics/refresh")
async def refresh_crm_metrics(
    current_user: dict = Depends(get_current_user),
    _db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> dict[str, Any]:
    """
    Force refresh of CRM metrics (Admin only)
    """
    try:
        if not is_crm_admin(current_user):
            raise HTTPException(status_code=403, detail="Admin access required")

        results = await metrics_collector.update_all_metrics()

        await invalidate_cache("zantara:crm_clients_documents:*")
        return {
            "message": "CRM metrics refreshed successfully",
            "timestamp": results.get("timestamp"),
            "metrics_updated": results.get("metrics_updated", []),
            "errors": results.get("errors", []),
        }

    except HTTPException:
        raise
    except Exception as e:
        raise handle_database_error(e) from e


# ================================================
# PASSPORT OCR EXTRACTION
# ================================================


class PassportExtractRequest(BaseModel):
    """Request model for passport data extraction"""

    client_id: int
    image_url: str


class PassportExtractResponse(BaseModel):
    """Response model for extracted passport data"""

    success: bool
    passport_number: str | None = None
    passport_expiry: str | None = None
    message: str | None = None


@router.post("/extract-passport", response_model=PassportExtractResponse, deprecated=True)
async def extract_passport_data(
    request: PassportExtractRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> PassportExtractResponse:
    """
    DEPRECATED — Use /extract-passport-enhanced instead.
    This endpoint only extracts 2 fields and requires a Drive URL.
    Kept for backward compatibility with existing callers.
    """
    return PassportExtractResponse(
        success=False,
        message="This endpoint is deprecated. Use /extract-passport-enhanced with base64 image instead.",
    )


# ================================================
# ENHANCED PASSPORT OCR (Full Extraction)
# ================================================


class PassportPreviewRequest(BaseModel):
    """Passport OCR — preview mode (client_id=None) or persist mode (client_id=int).

    Preview: stateless OCR, returns extracted fields, no DB write.
    Persist: OCR + DB update (existing behavior).
    """

    image_base64: str = Field(..., max_length=14_000_000)  # ~10MB after base64 overhead
    mime_type: str = "image/jpeg"
    client_id: int | None = None
    # Persist mode only: the user has seen that the passport name is far from the record's and
    # accepts the save. The server still runs the OCR again and judges the names itself.
    confirm_name_mismatch: bool = False


class PassportPreviewResponse(BaseModel):
    """Response model for passport OCR (preview + persist modes)"""

    success: bool
    confidence: float = 0.0
    full_name: str | None = None
    surname: str | None = None
    given_names: str | None = None
    nationality: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    passport_number: str | None = None
    passport_expiry: str | None = None
    issuing_country: str | None = None
    birthplace: str | None = None
    mrz_line1: str | None = None
    mrz_line2: str | None = None
    name_match: bool | None = None
    warnings: list[str] = []
    message: str | None = None
    # The MRZ answer has no birthplace: the front end then asks /extract-passport-birthplace.
    birthplace_pending: bool = False
    # Persist mode: the passport name is far from the record's and nothing was saved yet.
    name_confirmation_required: bool = False
    existing_full_name: str | None = None


@router.post("/extract-passport-enhanced", response_model=PassportPreviewResponse)
async def extract_passport_enhanced(
    request: PassportPreviewRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> PassportPreviewResponse:
    """
    Passport OCR using Gemini Vision — preview or persist mode.

    Preview mode (client_id=None): stateless OCR, returns extracted fields, no DB write.
    Persist mode (client_id=int): OCR + DB update + name match verification.

    Accepts base64 image data directly (no Drive download).
    """
    import base64
    import json
    from difflib import SequenceMatcher

    import httpx

    from backend.utils.passport_normalize import (
        normalize_date,
        normalize_nationality,
        title_case_name,
    )

    # Ollama URL: local Pro (H24) or configurable via env
    OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    OLLAMA_VISION_MODEL = os.environ.get("OLLAMA_VISION_MODEL", "qwen2.5vl:7b")
    pro_mrz_answer = False

    try:
        # Persist mode: RBAC check + client lookup
        existing_name: str | None = None
        if request.client_id is not None:
            async with db_pool.acquire() as conn:
                # RBAC: verify user has access to this specific client
                await verify_client_access(
                    request.client_id, current_user, conn, allow_assigned=True, write=True
                )

                client = await conn.fetchrow(
                    "SELECT full_name FROM clients WHERE id = $1",
                    request.client_id,
                )
                if not client:
                    return PassportPreviewResponse(
                        success=False,
                        message=f"Client {request.client_id} not found",
                    )
                existing_name = client["full_name"]

        # Decode base64 image
        raw_b64 = request.image_base64
        if "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1]  # Strip data URI prefix
        try:
            image_data = base64.b64decode(raw_b64, validate=True)
        except Exception:
            return PassportPreviewResponse(success=False, message="Invalid base64 image data")

        ocr_prompt = PASSPORT_OCR_PROMPT

        # Try Ollama Vision first (local, zero API cost), fallback to Gemini API
        response_text = ""
        ollama_ok = False

        # Pro Mac OCR service (Apple Vision + MRZ, Qwen fallback): Fly has no Ollama.
        pro_url = os.environ.get("PASSPORT_OCR_URL", "")
        pro_token = os.environ.get("PASSPORT_OCR_TOKEN", "")
        if pro_url and pro_token:
            try:
                # 100 s: Pro worst case is 20 s Apple Vision + 70 s Qwen; kita aborts at 120 s.
                async with httpx.AsyncClient(timeout=100.0) as http:
                    pro_response = await http.post(
                        f"{pro_url.rstrip('/')}/v1/passport-ocr",
                        json={
                            "image_base64": base64.b64encode(image_data).decode(),
                            "mime_type": request.mime_type,
                        },
                        headers={"Authorization": f"Bearer {pro_token}"},
                    )
                pro_body = pro_response.json() if pro_response.status_code == 200 else {}
                if pro_body.get("ok"):
                    response_text = json.dumps(pro_body["fields"])
                    ollama_ok = True
                    pro_mrz_answer = pro_body.get("engine") == "apple_vision_mrz"
                    logger.info("Passport OCR via Pro: engine=%s", pro_body.get("engine"))
                elif pro_response.status_code == 422:
                    # Pro read the image and found no passport data: say so, do not
                    # report it as an OCR outage.
                    return PassportPreviewResponse(
                        success=False,
                        message=(
                            "Passport not readable: retake the photo with the photo page "
                            "and the two MRZ lines at the bottom sharp and fully visible"
                        ),
                    )
                else:
                    logger.warning("Passport OCR via Pro failed: HTTP %s", pro_response.status_code)
            except Exception as e:
                logger.warning("Passport OCR via Pro unreachable (%s)", type(e).__name__)

        if not ollama_ok:
            try:
                ollama_payload = {
                    "model": OLLAMA_VISION_MODEL,
                    "prompt": ocr_prompt,
                    "images": [base64.b64encode(image_data).decode()],
                    "stream": False,
                    "options": {"temperature": 0.1, "num_predict": 2000},
                }

                async with httpx.AsyncClient(timeout=30.0) as http:
                    ollama_response = await http.post(
                        f"{OLLAMA_URL}/api/generate",
                        json=ollama_payload,
                    )

                if ollama_response.status_code == 200:
                    response_text = ollama_response.json().get("response", "")
                    if response_text:
                        ollama_ok = True
                        logger.info(f"Passport OCR via Ollama: len={len(response_text)}")
                    else:
                        logger.warning(
                            "Ollama returned empty response; cloud Gemini Vision OCR is permanently disabled"
                        )
                else:
                    logger.warning(
                        f"Ollama OCR failed: HTTP {ollama_response.status_code}; cloud Gemini Vision OCR is permanently disabled"
                    )
            except Exception as e:
                logger.warning(
                    "Ollama unreachable (%s); cloud Gemini Vision OCR is permanently disabled", e
                )

        # Cloud Gemini Vision is permanently disabled (SYMBIOSIS Law 2 / UU PDP Art. 56).
        if not ollama_ok:
            from backend.services.multimodal.cloud_vision_gate import note_cloud_ocr_blocked

            note_cloud_ocr_blocked("crm_clients_documents.extract_passport_enhanced")
            return PassportPreviewResponse(
                success=False,
                message=(
                    "Vision OCR unavailable: local Ollama down and cloud fallback "
                    "blocked for PII sovereignty (cloud Gemini OCR disabled)"
                ),
            )

        if not response_text:
            return PassportPreviewResponse(
                success=False,
                message="Vision OCR returned empty response",
            )

        # Parse JSON response (handles code fences and chain-of-thought)
        extracted = extract_json_from_llm_response(response_text)
        if not extracted:
            logger.error("Passport OCR: JSON parsing failed")
            return PassportPreviewResponse(success=False, message="Could not parse OCR response")

        # Normalize extracted fields
        extracted["full_name"] = title_case_name(extracted.get("full_name"))
        extracted["surname"] = title_case_name(extracted.get("surname"))
        extracted["given_names"] = title_case_name(extracted.get("given_names"))
        extracted["nationality"] = normalize_nationality(extracted.get("nationality"))
        extracted["date_of_birth"] = normalize_date(extracted.get("date_of_birth"))
        extracted["expiry_date"] = normalize_date(extracted.get("expiry_date"))
        extracted["gender"] = normalize_gender_lenient(extracted.get("gender"))

        # Build warnings
        warnings: list[str] = []
        confidence = extracted.get("confidence", 0.0)
        if isinstance(confidence, (int, float)) and confidence < 0.7:
            warnings.append("Low image quality — verify extracted fields")
        expiry = extracted.get("expiry_date")
        if expiry:
            try:
                from datetime import date

                if datetime.strptime(expiry, "%Y-%m-%d").date() < date.today():
                    warnings.append("Passport is expired")
            except ValueError:
                # UU PDP audit: document OCR returned a non-ISO expiry date.
                # Surfacing the mis-parse as a warning preserves traceability
                # without rejecting the whole extraction.
                warnings.append("Passport expiry date format unrecognised — manual review required")
                logger.info(
                    "crm.passport_ocr.invalid_expiry_format",
                    extra={"raw_expiry": str(expiry)[:32]},
                )

        birthplace_pending = pro_mrz_answer and not extracted.get("birthplace")

        # Preview mode — return without persisting
        if request.client_id is None:
            return PassportPreviewResponse(
                birthplace_pending=birthplace_pending,
                success=bool(extracted),
                confidence=extracted.get("confidence", 0.0) if extracted else 0.0,
                full_name=extracted.get("full_name") if extracted else None,
                surname=extracted.get("surname") if extracted else None,
                given_names=extracted.get("given_names") if extracted else None,
                nationality=extracted.get("nationality") if extracted else None,
                date_of_birth=extracted.get("date_of_birth") if extracted else None,
                gender=extracted.get("gender") if extracted else None,
                passport_number=extracted.get("passport_number") if extracted else None,
                passport_expiry=extracted.get("expiry_date") if extracted else None,
                issuing_country=extracted.get("issuing_country") or extracted.get("nationality")
                if extracted
                else None,
                birthplace=extracted.get("birthplace") if extracted else None,
                mrz_line1=extracted.get("mrz_line1") if extracted else None,
                mrz_line2=extracted.get("mrz_line2") if extracted else None,
                warnings=warnings if extracted else ["OCR extraction failed"],
                message="Preview — fields extracted but not saved"
                if extracted
                else "Could not extract passport data",
            )

        # --- Persist mode (client_id is not None) ---

        # Verify name match (order-insensitive: "Sample Client" must match "Client Sample").
        # name_match is the warning the page shows ("Name mismatch" when False) and is exactly
        # what it was before the confirmation gate: the token ratio, true from 0.8 up, None when
        # a name is missing. names_far_apart decides ONLY whether the question is asked.
        name_match = None
        ratio = None
        extracted_name = extracted.get("full_name")
        if extracted_name and existing_name:
            existing_tokens = sorted(existing_name.upper().replace(",", " ").split())
            extracted_tokens = sorted(extracted_name.upper().replace(",", " ").split())
            ratio = SequenceMatcher(None, existing_tokens, extracted_tokens).ratio()
            name_match = ratio >= 0.8
        # A reading can fill surname and given names and leave the full name empty: ask all the same.
        passport_name = extracted_name or " ".join(
            part for part in (extracted.get("given_names"), extracted.get("surname")) if part
        )
        far = names_far_apart(existing_name, passport_name)

        if far and not request.confirm_name_mismatch:
            # Nothing is written, not even passport_ocr_data: the user must confirm first.
            return PassportPreviewResponse(
                birthplace_pending=birthplace_pending,
                success=False,
                confidence=extracted.get("confidence", 0.0),
                full_name=passport_name,
                surname=extracted.get("surname"),
                given_names=extracted.get("given_names"),
                nationality=extracted.get("nationality"),
                date_of_birth=extracted.get("date_of_birth"),
                gender=extracted.get("gender"),
                passport_number=extracted.get("passport_number"),
                passport_expiry=extracted.get("expiry_date"),
                issuing_country=extracted.get("nationality"),
                birthplace=extracted.get("birthplace"),
                mrz_line1=extracted.get("mrz_line1"),
                mrz_line2=extracted.get("mrz_line2"),
                name_match=False,
                name_confirmation_required=True,
                existing_full_name=existing_name,
                warnings=warnings,
                message=(
                    "The name on the passport is very different from the client's name: "
                    "nothing was saved. Confirm to save it anyway."
                ),
            )

        # Prepare OCR data for storage
        ocr_data = {
            "extracted_at": datetime.now(tz=timezone.utc).replace(tzinfo=None).isoformat(),
            "fields_extracted": [k for k, v in extracted.items() if v is not None],
            "confidence": extracted.get("confidence", 0.0),
            "name_match_ratio": ratio if name_match is not None else None,
        }
        confirmed_far = bool(far and request.confirm_name_mismatch)
        confirmer = (current_user.get("email") or "").lower().strip()
        if confirmed_far:
            # Audit of who accepted a far name. The two names are never stored here.
            ocr_data["name_check"] = {
                "far": True,
                "confirmed_by": confirmer,
                "confirmed_at": datetime.now(tz=timezone.utc).replace(tzinfo=None).isoformat(),
            }

        # Update client record with extracted data
        async with db_pool.acquire() as conn:
            # ::text::jsonb — the app pools register a jsonb codec (encoder=
            # json.dumps); to_jsonb() already serializes to text, so without
            # this cast the bare $1 (inferred jsonb from the column) gets
            # double-encoded into a jsonb string scalar (clients.passport_ocr_data
            # had 225 polluted rows, live-probe 2026-07-16).
            update_parts = ["passport_ocr_data = $1::text::jsonb"]
            # Use to_jsonb for asyncpg JSONB compatibility (handles Decimal, datetime, UUID)
            params = [to_jsonb(ocr_data)]
            param_idx = 2

            if extracted.get("passport_number"):
                update_parts.append(f"passport_number = ${param_idx}")
                params.append(extracted["passport_number"])
                param_idx += 1

            if extracted.get("expiry_date"):
                try:
                    expiry_date = datetime.strptime(extracted["expiry_date"], "%Y-%m-%d").date()
                    validate_client_document_date(expiry_date)
                    update_parts.append(f"passport_expiry = ${param_idx}")
                    params.append(expiry_date)
                    param_idx += 1
                except ValueError:
                    logger.warning("Passport OCR: invalid expiry_date format in persist mode")

            ocr_gender = normalize_gender_lenient(extracted.get("gender"))
            if ocr_gender:
                update_parts.append(f"gender = ${param_idx}")
                params.append(ocr_gender)
                param_idx += 1

            if extracted.get("date_of_birth"):
                try:
                    dob = datetime.strptime(extracted["date_of_birth"], "%Y-%m-%d").date()
                    update_parts.append(f"date_of_birth = ${param_idx}")
                    params.append(dob)
                    param_idx += 1
                except ValueError:
                    logger.warning("Passport OCR: invalid date_of_birth format in persist mode")

            if extracted.get("birthplace"):
                # Owner rule (2026-12-10): OCR fills an empty birthplace only, never one on the record.
                update_parts.append(
                    f"birthplace = COALESCE(NULLIF(btrim(birthplace), ''), ${param_idx})"
                )
                params.append(extracted["birthplace"])
                param_idx += 1

            if extracted.get("nationality"):
                update_parts.append(f"nationality = ${param_idx}")
                params.append(extracted["nationality"])
                param_idx += 1

            params.append(request.client_id)
            update_sql = f"""
                UPDATE clients SET {", ".join(update_parts)}, updated_at = NOW()
                WHERE id = ${param_idx}
            """
            if confirmed_far:
                # One transaction: the confirmation row and the overwrite stand or fall together.
                async with conn.transaction():
                    fields_written = [p.split(" = ", 1)[0] for p in update_parts[1:]]
                    if extracted.get("birthplace"):
                        # COALESCE keeps a birthplace already on the record: list it only when
                        # this save really fills it (row locked, so the read cannot go stale).
                        current_birthplace = await conn.fetchval(
                            "SELECT birthplace FROM clients WHERE id = $1 FOR UPDATE",
                            request.client_id,
                        )
                        if (current_birthplace or "").strip():
                            fields_written.remove("birthplace")
                    await conn.execute(update_sql, *params)
                    await conn.execute(
                        """
                        INSERT INTO activity_log
                            (entity_type, entity_id, action, performed_by, description, changes)
                        VALUES ($1, $2, $3, $4, $5, $6::text::jsonb)
                        """,
                        "client",
                        request.client_id,
                        "passport_name_mismatch_confirmed",
                        confirmer,
                        "Passport data saved after the user confirmed that the passport name "
                        "is far from the client record name",
                        to_jsonb(
                            {
                                "fields_written": fields_written,
                                "name_check": "far",
                            }
                        ),
                    )
            else:
                await conn.execute(update_sql, *params)
            logger.info(f"Updated client {request.client_id} with enhanced OCR data")

        await invalidate_cache("zantara:crm_clients_documents:*")
        return PassportPreviewResponse(
            birthplace_pending=birthplace_pending,
            success=True,
            confidence=extracted.get("confidence", 0.0),
            full_name=extracted.get("full_name"),
            surname=extracted.get("surname"),
            given_names=extracted.get("given_names"),
            nationality=extracted.get("nationality"),
            date_of_birth=extracted.get("date_of_birth"),
            gender=extracted.get("gender"),
            passport_number=extracted.get("passport_number"),
            passport_expiry=extracted.get("expiry_date"),
            issuing_country=extracted.get("nationality"),
            birthplace=extracted.get("birthplace"),
            mrz_line1=extracted.get("mrz_line1"),
            mrz_line2=extracted.get("mrz_line2"),
            name_match=name_match,
            warnings=warnings,
            message="Passport data extracted and saved successfully",
        )

    except HTTPException:
        raise
    except json.JSONDecodeError as e:
        logger.warning("Enhanced OCR JSON parse error: %s", e)
        return PassportPreviewResponse(success=False, message="Failed to parse OCR response")
    except Exception as e:
        logger.error("Enhanced passport OCR failed: %s", e)
        return PassportPreviewResponse(success=False, message=str(e))


class PassportBirthplaceRequest(BaseModel):
    image_base64: str = Field(..., max_length=14_000_000)
    mime_type: str = "image/jpeg"


class PassportBirthplaceResponse(BaseModel):
    success: bool
    birthplace: str | None = None
    message: str | None = None


@router.post("/extract-passport-birthplace", response_model=PassportBirthplaceResponse)
async def extract_passport_birthplace(
    request: PassportBirthplaceRequest,
    _current_user: dict = Depends(get_current_user),
) -> PassportBirthplaceResponse:
    """Read only the birthplace of a passport page (Qwen on the Pro), after the MRZ answer.

    Read-only: it never writes to a client. The value is a proposal that staff confirms
    (the new-client form, or Save on the client page through PATCH /api/crm/clients/{id}).
    """
    import httpx

    pro_url = os.environ.get("PASSPORT_OCR_URL", "")
    pro_token = os.environ.get("PASSPORT_OCR_TOKEN", "")
    if not (pro_url and pro_token):
        return PassportBirthplaceResponse(success=False, message="Birthplace OCR not configured")
    try:
        async with httpx.AsyncClient(timeout=100.0) as http:
            pro_response = await http.post(
                f"{pro_url.rstrip('/')}/v1/passport-birthplace",
                json={"image_base64": request.image_base64, "mime_type": request.mime_type},
                headers={"Authorization": f"Bearer {pro_token}"},
            )
    except Exception as e:
        logger.warning("Passport birthplace via Pro unreachable (%s)", type(e).__name__)
        return PassportBirthplaceResponse(success=False, message="Birthplace OCR unreachable")

    if pro_response.status_code == 422:
        return PassportBirthplaceResponse(
            success=False, message="The birthplace could not be read from this image"
        )
    try:
        pro_body = pro_response.json() if pro_response.status_code == 200 else {}
    except Exception:
        pro_body = {}
    ok = isinstance(pro_body, dict) and pro_body.get("ok") is True
    birthplace = pro_body.get("birthplace") if ok else None
    if not isinstance(birthplace, str) or not birthplace.strip():
        logger.warning("Passport birthplace via Pro failed: HTTP %s", pro_response.status_code)
        return PassportBirthplaceResponse(success=False, message="Birthplace OCR unavailable")
    return PassportBirthplaceResponse(success=True, birthplace=birthplace.strip())


# ================================================
# MANUAL DOCUMENT UPLOAD & DELETE
# ================================================


# NOTE: Document upload endpoint moved to crm_enhanced.py
# Path: POST /api/crm/clients/{client_id}/documents/upload
# Uses DocumentUploadBase64 model with proper Pydantic validation


@router.delete("/documents/{document_id}")
async def delete_client_document(
    document_id: int = Path(..., gt=0, description="Document ID"),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
    current_user: dict = Depends(get_current_user),
) -> dict[str, Any]:
    """
    Delete a client document (soft delete).

    Sets the document status to 'deleted'. The file remains in Google Drive
    but is hidden from the UI.

    Args:
        document_id: Document ID to delete

    Returns:
        Success message
    """
    try:
        user_email = current_user.get("email", "").lower()

        async with db_pool.acquire() as conn:
            # Get document info
            doc = await conn.fetchrow(
                """
                SELECT id, client_id, document_type, file_name, status
                FROM documents
                WHERE id = $1
                """,
                document_id,
            )

            if not doc:
                raise HTTPException(status_code=404, detail="Document not found")

            # RBAC: verify caller has access to the client this document belongs to
            await verify_client_access(
                doc["client_id"], current_user, conn, allow_assigned=True, write=True
            )

            if doc["status"] == "deleted":
                return {
                    "success": True,
                    "message": f"Document {doc['file_name']} is already deleted",
                }

            # Soft delete (mark as deleted)
            await conn.execute(
                """
                UPDATE documents
                SET status = 'deleted', updated_at = NOW()
                WHERE id = $1
                """,
                document_id,
            )

            logger.info(
                f"Soft deleted document {document_id} (client {doc['client_id']}, type: {doc['document_type']}) by {user_email}",
            )
            await invalidate_cache("zantara:crm_clients_documents:*")
            return {
                "success": True,
                "message": f"Document {doc['file_name']} marked as deleted",
            }

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Document deletion failed: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Deletion failed: {e!s}") from e


# ================================================
# NPWP OCR ENDPOINT
# ================================================


class NpwpExtractRequest(BaseModel):
    client_id: int
    file: str  # base64 encoded file
    file_name: str


class NpwpExtractResponse(BaseModel):
    success: bool
    npwp: str | None = None
    message: str | None = None


async def _read_company_paper(
    kind: str, client_id: int, file: str, current_user: dict, db_pool: asyncpg.Pool
) -> dict[str, Any] | str:
    """Read the tax card or the NIB attached in "Add company" on the Pro; a text says why not.

    Nothing is written here: the form shows the values and the company is saved by the person who
    checks them. The number is the company's, so it does not go on the client's own card either.
    """
    async with db_pool.acquire() as conn:
        await verify_client_access(client_id, current_user, conn, allow_assigned=True, write=True)
    try:
        data = base64.b64decode(file.rpartition(",")[2], validate=True)
    except ValueError:
        return "Invalid base64 data"
    try:
        return await read_document(kind, data, "image/jpeg")  # the Pro recognises a PDF itself
    except ProOcrUnreadable:
        return "This document could not be read: type the fields by hand"
    except ProOcrUnavailable:
        return (
            "Document reading is unavailable right now: type the fields by hand or try again later"
        )


@router.post("/extract-npwp", response_model=NpwpExtractResponse)
async def extract_npwp(
    request: NpwpExtractRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> NpwpExtractResponse:
    """Read the number of a company's NPWP card for the "Add company" form."""
    read = await _read_company_paper("npwp", request.client_id, request.file, current_user, db_pool)
    if isinstance(read, str):
        return NpwpExtractResponse(success=False, message=read)
    return NpwpExtractResponse(success=True, npwp=re.sub(r"[^0-9]", "", read["npwp_number"]))


# ================================================
# NIB OCR ENDPOINT
# ================================================


class NibExtractRequest(BaseModel):
    client_id: int
    file: str  # base64 encoded file
    file_name: str


class NibExtractResponse(BaseModel):
    success: bool
    nib: str | None = None
    company_name: str | None = None
    message: str | None = None


@router.post("/extract-nib", response_model=NibExtractResponse)
async def extract_nib(
    request: NibExtractRequest,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> NibExtractResponse:
    """Read the number and the company name of a NIB for the "Add company" form."""
    read = await _read_company_paper("nib", request.client_id, request.file, current_user, db_pool)
    if isinstance(read, str):
        return NibExtractResponse(success=False, message=read)
    return NibExtractResponse(
        success=True, nib=read["nib_number"], company_name=read["printed_name"]
    )


# ================================================
@router.get("/client/{client_id}/required-documents")
async def get_client_required_documents(
    client_id: int,
    current_user: dict = Depends(get_current_user),
    db_pool: asyncpg.Pool = Depends(get_database_pool),
) -> list[Any]:
    """Get all required documents for a client across all their practices (for Portal)."""
    try:
        async with db_pool.acquire() as conn:
            # RBAC: verify user has access to this specific client
            await verify_client_access(client_id, current_user, conn, allow_assigned=True)

            rows = await conn.fetch(
                """
                SELECT
                    prd.id, prd.practice_id, prd.document_type, prd.document_label,
                    prd.description, prd.is_required, prd.uploaded_by_client,
                    prd.status, prd.client_notes, prd.team_member_notes,
                    COALESCE(pt.name, p.practice_type_code) as process_name,
                    p.status as process_status
                FROM practice_required_documents prd
                JOIN practices p ON prd.practice_id = p.id
                LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
                WHERE p.client_id = $1 AND p.status != 'cancelled'
                ORDER BY prd.is_required DESC, prd.created_at DESC
                """,
                client_id,
            )

            return [
                {
                    "id": row["id"],
                    "practice_id": row["practice_id"],
                    "process_name": row["process_name"],
                    "process_status": row["process_status"],
                    "document_type": row["document_type"],
                    "document_label": row["document_label"],
                    "description": row["description"],
                    "is_required": row["is_required"],
                    "uploaded_by_client": row["uploaded_by_client"],
                    "status": row["status"],
                    "client_notes": row["client_notes"],
                    "team_member_notes": row["team_member_notes"],
                }
                for row in rows
            ]

    except HTTPException:
        raise
    except Exception as e:
        logger.error("Failed to get client required documents: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to get documents: {e!s}") from e
