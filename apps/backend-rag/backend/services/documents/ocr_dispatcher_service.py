"""
Shared OCR Dispatcher Service.

Routes documents to the correct OCR handler. Two-tier strategy:

  Tier 1 — filename keywords + folder hints (fast, free, no API call)
  Tier 2 — Gemini Vision content classifier (fallback when Tier 1 misses,
           1 cheap Vision call, kicks the right OCR handler if confidence
           is high enough)

After a successful OCR handler call, optionally links the document into
the CRM Knowledge Graph (Tier-A direct edges). Controlled by env var
CRM_KG_ENABLED — off by default during gradual rollout.

Used by both CRM uploads and Portal uploads.
"""

import os
from typing import Any, NamedTuple

from backend.app.utils.logging_utils import get_logger

logger = get_logger(__name__)

# Minimum content classifier confidence to trigger an OCR handler.
# Below this threshold the file is logged as 'unknown' and skipped — better
# than running the wrong handler and writing bad data to the client record.
_CONTENT_CONFIDENCE_THRESHOLD = 0.70


def is_passport_document_type(value: str | None) -> bool:
    """Match the type accepted by crm_passport_ocr_is_passport in the database."""
    return (value or "").strip(" \t\r\n\v\f\u00a0").lower() in {"passport", "paspor"}


def _kg_enabled() -> bool:
    """Feature flag for CRM Knowledge Graph linking.

    Off by default. Set CRM_KG_ENABLED=true (or 1, yes, on) to activate.
    Allows progressive rollout: deploy the wiring first, observe metrics,
    flip the flag once the linker is verified safe in prod.
    """
    return os.environ.get("CRM_KG_ENABLED", "").lower() in ("true", "1", "yes", "on")


async def _kg_link_after_ocr(
    db_pool: Any,
    *,
    file_id: str,
    client_id: int,
    doc_type: str,
    handler_result: Any,
    doc_id: int | None = None,  # noqa: ARG001 — reserved for PR-B backfill via documents.id
    filename: str | None = None,
) -> None:
    """Best-effort fire-and-forget hook to crm_kg document_linker.

    Called from inside dispatch_ocr_by_folder after a handler succeeds.
    All exceptions are swallowed: KG linking is a derived view, never
    a blocker for the OCR caller. If this fails, a backfill cron will
    pick up the orphan documents on the next sweep.

    Extracts the OCR fields from the handler result envelope. Each
    handler returns a dict shaped like:
        {"success": bool, "extracted": {<fields>}, ...}

    """
    if doc_type == "visa" and (
        not isinstance(handler_result, dict) or handler_result.get("status") != "completed"
    ):
        return
    if doc_type == "passport" or not _kg_enabled():
        return

    try:
        # Lazy import — keeps dispatch_ocr_by_folder import-cheap
        from backend.services.knowledge_graph.document_linker import kg_link_document

        # Pull extracted_fields out of the handler envelope. Handlers vary
        # in shape: some put fields under 'extracted', some under
        # 'raw_response', some return a flat dict. Be defensive.
        extracted: dict[str, Any] = {}
        practice_id: int | None = None
        drive_url: str | None = None

        if isinstance(handler_result, dict):
            # Common envelope: {"success": True, "extracted": {...}}
            if isinstance(handler_result.get("extracted"), dict):
                extracted = handler_result["extracted"]
            # OCR data field used by passport/visa handlers
            elif isinstance(handler_result.get("raw_response"), dict):
                extracted = handler_result["raw_response"]
            # Fallback: top-level keys are the extraction
            elif "passport_number" in handler_result or "npwp" in handler_result:
                extracted = handler_result

            practice_id = handler_result.get("practice_id") or practice_id
            drive_url = handler_result.get("drive_url") or drive_url

        result = await kg_link_document(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            document_type=doc_type,
            extracted_fields=extracted,
            practice_id=practice_id,
            drive_url=drive_url,
            filename=filename,
        )

        if result.get("ok"):
            logger.info(
                "kg_link_document OK for file %s (client %d, type %s): nodes=%d edges=%d",
                file_id,
                client_id,
                doc_type,
                result.get("nodes", 0),
                result.get("edges", 0),
            )
        else:
            # ok=False is logged by document_linker itself; just note here
            # that the dispatcher saw the failure so it shows up in trace.
            logger.warning(
                "kg_link_document returned ok=False for file %s: %s",
                file_id,
                result.get("error"),
            )

    except Exception as e:
        # Total swallow: KG linking failures must NEVER cause an OCR caller
        # to think the upload failed. Document state of truth lives in the
        # documents table, populated by the handler before this hook fires.
        logger.error(
            "kg_link_document hook crashed for file %s (client %d): %s",
            file_id,
            client_id,
            e,
            exc_info=True,
        )


class _PermitSource(NamedTuple):
    document_id: int
    source: bytes
    snapshot: bytes
    candidate: bool


async def _visa_source(
    pool: Any, client_id: int, file_id: str, doc_id: int | None
) -> _PermitSource | None:
    """Bind the existing content classifier to exactly one eligible file."""
    rows = await pool.fetch(
        """SELECT d.id, crm_visa_ocr_source(d) AS source, crm_visa_ocr_snapshot(d) AS snapshot,
                  crm_visa_ocr_candidate(d) AS candidate
           FROM documents d
           WHERE d.client_id=$1 AND crm_visa_ocr_file(d)=$2 AND ($3::bigint IS NULL OR d.id=$3)
             AND (crm_visa_ocr_generic(d) OR crm_visa_ocr_candidate(d))
             AND crm_visa_ocr_needed(d) AND crm_visa_ocr_bound(d)
           LIMIT 2""",
        client_id,
        file_id,
        doc_id,
    )
    if len(rows) != 1:
        return None
    row = rows[0]
    return _PermitSource(row["id"], row["source"], row["snapshot"], row["candidate"])


async def _route_confirmed_visa(pool: Any, before: _PermitSource) -> bool:
    """A content hint can enqueue an unchanged neutral file. It cannot edit it."""
    async with pool.acquire() as conn, conn.transaction():
        proven = await conn.fetchval(
            """SELECT true FROM documents d
               WHERE d.id=$1 AND crm_visa_ocr_generic(d) AND crm_visa_ocr_needed(d)
                 AND crm_visa_ocr_bound(d) AND crm_visa_ocr_source(d)=$2
                 AND crm_visa_ocr_snapshot(d)=$3 FOR UPDATE""",
            before.document_id,
            before.source,
            before.snapshot,
        )
        if not proven:
            return False
        return bool(
            await conn.fetchval(
                """INSERT INTO crm_visa_ocr_jobs(document_id,classified_source) VALUES($1,$2)
               ON CONFLICT(document_id) DO UPDATE
                 SET classified_source=EXCLUDED.classified_source, status='pending',
                     lease_token=NULL,attempts=0,available_at=now()
               WHERE crm_visa_ocr_jobs.classified_source IS DISTINCT FROM EXCLUDED.classified_source
                 AND crm_visa_ocr_jobs.requested_snapshot IS NULL
                 AND crm_visa_ocr_jobs.status <> 'leased'
               RETURNING true""",
                before.document_id,
                before.source,
            )
        )


async def dispatch_ocr_by_folder(
    db_pool: Any,
    client_id: int,
    file_id: str,
    folder_name: str,  # noqa: ARG001 -- retained for existing upload and poll callers
    filename: str,
    doc_id: int | None = None,
    document_type: str | None = None,
) -> dict:
    """
    Central OCR dispatcher. Routes to the correct OCR handler based on:
      1. Subfolder name + filename keywords + explicit document_type (Tier 1)
      2. Gemini Vision content classifier as fallback (Tier 2)

    On successful handler dispatch (Tier 1 or Tier 2), optionally fires the
    crm_kg document_linker hook (controlled by CRM_KG_ENABLED env var).

    Returns:
        {"dispatched": True, "handler": "<type>", "tier": "filename"|"content",
         "result": <ocr_result>}
        or {"dispatched": False, "tier": "content", "classifier": <class_result>}
        or {"dispatched": False}
    """
    # Lazy import to avoid circular dependencies — handlers live in the router module
    from backend.app.routers.crm_enhanced import (
        _auto_classify_content,
        _auto_ocr_company_profile,
        _auto_ocr_nib,
        _auto_ocr_npwp,
        _auto_ocr_passport,
        _auto_ocr_visa,
    )
    from backend.services.crm.permit_label import (
        NEUTRAL_UPLOAD_TYPES,
        is_passport_filename,
        non_permit_attachment,
        normalize_permit_title,
        permit_upload_bucket,
    )

    fn_lower = filename.lower()
    dtype = normalize_permit_title(document_type or "").strip()
    neutral = dtype in NEUTRAL_UPLOAD_TYPES
    typed_visa = permit_upload_bucket(dtype) is not None
    # A declared identity or immigration record wins over a misleading filename.
    if is_passport_document_type(document_type) or (
        not typed_visa and is_passport_filename(filename)
    ):
        ocr_result = await _auto_ocr_passport(db_pool, client_id, file_id, doc_id)
        return {
            "dispatched": True,
            "handler": "passport",
            "tier": "filename",
            "result": ocr_result,
        }

    async def run_visa(document_id: int | None) -> dict[str, Any]:
        result = await _auto_ocr_visa(db_pool, client_id, file_id, document_id, manual=False)
        await _kg_link_after_ocr(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            doc_type="visa",
            handler_result=result,
            doc_id=document_id,
            filename=filename,
        )
        return {"dispatched": True, "handler": "visa", "tier": "filename", "result": result}

    other_file = non_permit_attachment(filename)
    if typed_visa and other_file:
        return {"dispatched": False}
    if typed_visa or (neutral and permit_upload_bucket(filename, filename=True)):
        return await run_visa(doc_id)

    # NIB detection
    if "nib" in fn_lower or "berusaha" in fn_lower or "oss" in fn_lower:
        logger.info("OCR dispatch: NIB detected for client %s, file %s", client_id, filename)
        ocr_result = await _auto_ocr_nib(db_pool, client_id, file_id, doc_id)
        await _kg_link_after_ocr(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            doc_type="nib",
            handler_result=ocr_result,
            doc_id=doc_id,
            filename=filename,
        )
        return {
            "dispatched": True,
            "handler": "nib",
            "tier": "filename",
            "result": ocr_result,
        }

    # NPWP detection
    if "npwp" in fn_lower or ("tax" in fn_lower and "id" in fn_lower):
        logger.info("OCR dispatch: NPWP detected for client %s, file %s", client_id, filename)
        ocr_result = await _auto_ocr_npwp(db_pool, client_id, file_id, doc_id)
        await _kg_link_after_ocr(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            doc_type="npwp",
            handler_result=ocr_result,
            doc_id=doc_id,
            filename=filename,
        )
        return {
            "dispatched": True,
            "handler": "npwp",
            "tier": "filename",
            "result": ocr_result,
        }

    # Company Profile / Profil Perseroan
    profile_keywords = [
        "company profile",
        "profil perseroan",
        "profil pt",
        "profil perusahaan",
        "profile perseroan",
    ]
    if any(kw in fn_lower for kw in profile_keywords) or dtype in (
        "company profile",
        "profile perseroan",
        "company_profile",
    ):
        logger.info("OCR dispatch: company_profile for client %s", client_id)
        result = await _auto_ocr_company_profile(db_pool, client_id, file_id, doc_id)
        await _kg_link_after_ocr(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            doc_type="company_profile",
            handler_result=result,
            doc_id=doc_id,
            filename=filename,
        )
        # Existing handler returns its own dict; preserve it as-is for
        # backward compatibility but enrich with tier metadata.
        if isinstance(result, dict):
            result.setdefault("dispatched", True)
            result.setdefault("handler", "company_profile")
            result.setdefault("tier", "filename")
        return result

    if (
        other_file
        and neutral
        and any(permit_upload_bucket(part) for part in normalize_permit_title(filename).split())
    ):
        return {"dispatched": False}

    # ─── Tier 2: Gemini Vision content classifier (fallback) ─────────────
    #
    # If filename gave us no signal, ask Gemini to look at the actual
    # content. One cheap Vision call (Ollama qwen2.5vl:7b → Gemini CLI →
    # Gemini API). The classifier is robust against filename obfuscation
    # ("IMG_2847.pdf", "scan_001.jpeg", clienti che caricano dal cellulare).
    logger.info(
        "OCR dispatch: trying content classifier for client %s",
        client_id,
    )
    # A registered permit has its own lease. Only neutral files may take a
    # new routing hint from the existing fall-through classifier.
    before = await _visa_source(db_pool, client_id, file_id, doc_id) if neutral else None
    if before and before.candidate:
        return await run_visa(before.document_id)
    # Do not redirect a rejected legacy keyword match into a new paid call.
    if any(key in fn_lower for key in ("visa", "voa", "b211", "c31", "itas", "itap", "telex")):
        return {"dispatched": False}
    classification = await _auto_classify_content(file_id)

    if "error" in classification:
        logger.warning("OCR dispatch: content classifier failed for client %s", client_id)
        return {"dispatched": False, "tier": "content", "classifier": classification}

    detected_type = classification.get("document_type", "unknown")
    raw_confidence = classification.get("confidence")
    try:
        confidence = 0.0 if isinstance(raw_confidence, bool) else float(raw_confidence)
    except (TypeError, ValueError, OverflowError):
        confidence = 0.0
    if (
        not isinstance(detected_type, str)
        or detected_type == "unknown"
        or not _CONTENT_CONFIDENCE_THRESHOLD <= confidence <= 1
    ):
        return {"dispatched": False, "tier": "content", "classifier": classification}

    if permit_upload_bucket(detected_type):
        if not before or not await _route_confirmed_visa(db_pool, before):
            return {"dispatched": False, "tier": "content", "classifier": classification}
        response = await run_visa(before.document_id)
        return {**response, "tier": "content", "classifier": classification}

    # Confidence high enough → re-route to the matching OCR handler.
    # Only types that already have a handler are listed here. Akta / SPT /
    # Faktur / bukti_potong / contract / family_doc are recognized by the
    # classifier but produce {"dispatched": False, "classifier": ...} until
    # their handlers ship in Phase 2.
    handler_map = {
        "passport": ("passport", lambda: _auto_ocr_passport(db_pool, client_id, file_id, doc_id)),
        "nib": ("nib", lambda: _auto_ocr_nib(db_pool, client_id, file_id, doc_id)),
        "npwp": ("npwp", lambda: _auto_ocr_npwp(db_pool, client_id, file_id, doc_id)),
        "company_profile": (
            "company_profile",
            lambda: _auto_ocr_company_profile(db_pool, client_id, file_id, doc_id),
        ),
    }
    if detected_type in handler_map:
        handler_name, handler_call = handler_map[detected_type]
        logger.info(
            f"OCR dispatch: content classifier matched {detected_type} "
            f"(confidence {confidence:.2f}) for client {client_id} — "
            f"running {handler_name} handler",
        )
        try:
            result = await handler_call()
        except Exception as e:
            logger.error(
                "OCR dispatch: handler %s failed after content classification (%s)",
                handler_name,
                type(e).__name__,
            )
            return {
                "dispatched": False,
                "tier": "content",
                "classifier": classification,
                "handler_error": str(e),
            }
        # Fire KG hook after content-tier dispatch too
        await _kg_link_after_ocr(
            db_pool,
            file_id=file_id,
            client_id=client_id,
            doc_type=handler_name,
            handler_result=result,
            doc_id=doc_id,
            filename=filename,
        )
        # Normalize handler return shape (some handlers return raw dicts,
        # others return the already-wrapped {dispatched, handler, result}).
        if isinstance(result, dict) and "dispatched" in result:
            result.setdefault("tier", "content")
            result.setdefault("classifier", classification)
            return result
        return {
            "dispatched": True,
            "handler": handler_name,
            "tier": "content",
            "classifier": classification,
            "result": result,
        }

    # Recognized type but no handler yet (akta/spt/faktur/etc — Phase 2).
    logger.info(
        f"OCR dispatch: content classifier matched {detected_type} "
        f"(confidence {confidence:.2f}) but no handler implemented yet — "
        f"file {filename} cataloged as classified but unprocessed",
    )
    return {"dispatched": False, "tier": "content", "classifier": classification}
