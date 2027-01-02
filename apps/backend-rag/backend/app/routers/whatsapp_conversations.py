"""
WhatsApp Conversations API - Final Stabilized Version

Outbound /send endpoint re-enabled 2026-03-15 with safety gates:
- Rate limit: max 20 outbound messages per phone per hour
- Recipient validation: must be a known CRM client OR a Bali Zero team member
  (team_members.whatsapp). Team/staff numbers in WHATSAPP_TEAM_ALLOWLIST also
  bypass the check via env config, without polluting the CRM.
- Auth required: all three routes are limited to team members
"""

import json
import logging
import re
import time
from collections import defaultdict
from typing import Any

from asyncpg import Pool
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.dependencies import (
    get_optional_database_pool,
    require_team_member,
)
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.wa_video_catalog import (
    get_wa_video_clip,
    search_wa_video_clips,
)
from backend.services.integrations.whatsapp_service import whatsapp_service

logger = logging.getLogger(__name__)

# Rate limiting: per-phone outbound message tracking
_outbound_rate: dict[str, list[float]] = defaultdict(list)
_RATE_LIMIT_MAX = 20  # messages per phone per hour
_RATE_LIMIT_WINDOW = 3600  # 1 hour in seconds


class SendWhatsAppRequest(BaseModel):
    """Validated request for outbound WhatsApp messages."""

    phone: str = Field(..., description="Recipient phone with country code, e.g. +6281234567890")
    message: str = Field(..., min_length=1, max_length=4096, description="Message text")


class SendWhatsAppVideoRequest(BaseModel):
    """Validated request for outbound WhatsApp catalog video clips."""

    phone: str = Field(..., min_length=6, max_length=32, description="Recipient phone with country code")
    video_id: str = Field(..., min_length=2, max_length=64, description="Validated WA catalog clip ID")
    caption: str | None = Field(default=None, max_length=1024, description="Optional caption override")
    reply_to: str | None = Field(default=None, max_length=128, description="Optional Meta message ID to reply to")


def _check_rate_limit(phone: str) -> bool:
    """Check if phone has exceeded outbound rate limit. Returns True if allowed."""
    now = time.time()
    # Clean old entries
    _outbound_rate[phone] = [t for t in _outbound_rate[phone] if now - t < _RATE_LIMIT_WINDOW]
    return len(_outbound_rate[phone]) < _RATE_LIMIT_MAX


def _normalize_phone(phone: str) -> str:
    """Strip every non-digit character so formatting variants compare equal."""
    return re.sub(r"\D", "", phone)


def _team_allowlist() -> frozenset[str]:
    """Parse WHATSAPP_TEAM_ALLOWLIST into normalized (digits-only) phone numbers."""
    raw = getattr(settings, "whatsapp_team_allowlist", "")
    if not isinstance(raw, str):
        return frozenset()
    return frozenset(
        normalized for entry in raw.split(",") if (normalized := _normalize_phone(entry))
    )


def _is_team_number(phone: str) -> bool:
    """True if the phone matches a team-allowlisted number (digits-only comparison)."""
    normalized = _normalize_phone(phone)
    return bool(normalized) and normalized in _team_allowlist()


router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


@router.get("/video-clips")
async def search_whatsapp_video_clips(
    q: str = Query(default="", max_length=120),
    language: str | None = Query(default=None, pattern="^(en|id)$"),
    series: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=10, ge=1, le=50),
    current_user: dict = Depends(require_team_member),
) -> dict[str, Any]:
    """Search pre-vetted public WhatsApp quick-reply explainer clips (read-only)."""
    _ = current_user
    return search_wa_video_clips(q=q, language=language, series=series, limit=limit)


@router.get("/conversations")
async def get_whatsapp_conversations(
    limit: int = 50,
    offset: int = 0,
    db: Pool | None = Depends(get_optional_database_pool),
    current_user: dict = Depends(require_team_member),
) -> Any:
    if not db:
        logger.warning("Database unavailable")
        # Return empty list gracefully if DB is down, but don't fake data
        return []

    try:
        async with db.acquire() as conn:
            # Simple query without REGEXP_REPLACE to be safe
            rows = await conn.fetch(
                """
                SELECT id, session_id, user_id, messages, metadata, created_at
                FROM conversations
                WHERE session_id LIKE 'wa_session_%' AND user_id LIKE 'whatsapp_%'
                ORDER BY created_at DESC
                LIMIT $1 OFFSET $2
                """,
                limit,
                offset,
            )

            conversations = []
            for row in rows:
                # Extract phone from session_id (wa_session_NUMBER) or user_id (whatsapp_NUMBER)
                session_id = row["session_id"] or ""
                user_id = row["user_id"] or ""
                phone = ""
                if "wa_session_" in session_id:
                    phone = session_id.replace("wa_session_", "")
                elif "whatsapp_" in user_id:
                    phone = user_id.replace("whatsapp_", "")

                if not phone:
                    phone = "unknown"

                # Robust but simple parsing
                messages_raw = row["messages"]
                last_msg_text = "Click to view messages"

                if isinstance(messages_raw, list) and messages_raw:
                    m = messages_raw[-1]
                    if isinstance(m, dict):
                        last_msg_text = m.get("content", "")[:100]
                elif isinstance(messages_raw, str) and messages_raw.startswith("["):
                    try:
                        msgs = json.loads(messages_raw)
                        if msgs:
                            m = msgs[-1]
                            last_msg_text = m.get("content", "")[:100]
                    except Exception as e:
                        logger.error("Failed to parse WhatsApp messages JSON: %s", e)
                        pass

                # Extract name from metadata if possible
                metadata_raw = row["metadata"]
                client_name = phone
                if metadata_raw:
                    try:
                        meta = (
                            json.loads(metadata_raw)
                            if isinstance(metadata_raw, str)
                            else metadata_raw
                        )
                        client_name = meta.get("sender_name") or meta.get("client_name") or phone
                    except Exception as e:
                        logger.error("Failed to parse WhatsApp metadata: %s", e)
                        pass

                conversations.append(
                    {
                        "id": row["id"],
                        "phone": phone,
                        "client_id": None,
                        "client_name": client_name,
                        "last_message": last_msg_text,
                        "last_message_date": row["created_at"].isoformat(),
                        "unread_count": 0,
                        "interaction_count": 0,
                        "session_id": row["session_id"],
                    },
                )

            return conversations
    except Exception as e:
        logger.error("FAIL: %s", e)
        return []  # Fallback to empty list instead of 500


@router.get("/messages/{phone}")
async def get_whatsapp_messages(
    phone: str,
    limit: int = 100,
    db: Pool | None = Depends(get_optional_database_pool),
    current_user: dict = Depends(require_team_member),
) -> Any:
    if not db:
        return []

    try:
        user_id = f"whatsapp_{phone}"
        session_id = f"wa_session_{phone}"

        async with db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT id, messages, created_at FROM conversations WHERE user_id = $1 AND session_id = $2 ORDER BY created_at DESC LIMIT 1",
                user_id,
                session_id,
            )

            if not row:
                return []

            messages_raw = row["messages"]
            messages = []
            if isinstance(messages_raw, str):
                try:
                    messages = json.loads(messages_raw)
                except Exception as e:
                    logger.error("Failed to parse WhatsApp messages string: %s", e)
                    messages = []
            else:
                messages = messages_raw or []

            # Handle stringified list within list
            if isinstance(messages, list) and len(messages) == 1 and isinstance(messages[0], str):
                try:
                    messages = json.loads(messages[0])
                except Exception as e:
                    logger.error("Failed to parse nested WhatsApp messages: %s", e)
                    pass

            result = []
            for i, m in enumerate(messages[-limit:]):
                if not isinstance(m, dict):
                    continue
                result.append(
                    {
                        "id": f"{row['id']}_{i}",
                        "interaction_id": row["id"],
                        "phone": phone,
                        "message_text": m.get("content", ""),
                        "direction": "inbound" if m.get("role") == "user" else "outbound",
                        "timestamp": row["created_at"].isoformat(),
                        "status": "read",
                    },
                )
            return result
    except Exception as e:
        logger.error("Failed to get WhatsApp messages: %s", e)
        return []


@router.post("/send")
async def send_whatsapp_message(
    body: SendWhatsAppRequest,
    db: Pool | None = Depends(get_optional_database_pool),
    current_user: dict = Depends(require_team_member),
) -> dict[str, Any]:
    """
    Send an outbound WhatsApp message via Meta Cloud API.

    Safety gates:
    - Auth required (JWT), team members only
    - Rate limit: 20 msgs/phone/hour
    - Recipient validation: must be a known CRM client (clients.phone) OR a
      Bali Zero team member (team_members.whatsapp). Numbers in
      WHATSAPP_TEAM_ALLOWLIST also bypass via env config (staff stay out of CRM)
    """
    phone = body.phone.lstrip("+")

    # Gate 1: Rate limit
    if not _check_rate_limit(phone):
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: max {_RATE_LIMIT_MAX} messages per phone per hour",
        )

    # Gate 2: team allowlist — staff numbers are sendable without a CRM record
    if _is_team_number(phone):
        logger.info(
            "whatsapp send to team-allowlisted number (%s)",
            redact_identifier_for_log(phone),
        )
    # Gate 2b: recipient validation — accept a known CRM client OR a Bali Zero
    # team member. Team-member numbers live in team_members.whatsapp (the HR
    # source of truth) and are NOT mirrored into the clients table, so a
    # clients-only check rejected staff as "unknown contacts" (e.g. Surya,
    # whose number sits in team_members.whatsapp but not in clients). This DB
    # check is the durable backstop to the env-var allowlist above: it works
    # even when WHATSAPP_TEAM_ALLOWLIST is empty or stale.
    elif db:
        async with db.acquire() as conn:
            recipient_known = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM clients
                    WHERE phone LIKE $1 AND deleted_at IS NULL
                    UNION ALL
                    SELECT 1 FROM team_members
                    WHERE whatsapp LIKE $1 AND COALESCE(active, true) = true
                )
                """,
                f"%{phone[-10:]}%",
            )
            if not recipient_known:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Phone {body.phone} not found in CRM or team directory. "
                        "Cannot send to unknown contacts."
                    ),
                )
    else:
        # No database handle: the known-contact check cannot run, so only the
        # allow-list above may authorise a recipient. Fail closed.
        logger.warning("whatsapp send refused: recipient check unavailable (no database)")
        raise HTTPException(
            status_code=503,
            detail="Recipient validation is unavailable. Message not sent.",
        )

    # Reserve the rate-limit slot before awaiting the provider: the check and
    # the reservation run with no await between them, so a concurrent burst
    # cannot all pass the check together. A failed send keeps its slot.
    if not _check_rate_limit(phone):
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: max {_RATE_LIMIT_MAX} messages per phone per hour",
        )
    _outbound_rate[phone].append(time.time())

    # Send via Meta WhatsApp Cloud API
    try:
        result = await whatsapp_service.send_message(phone=phone, text=body.message)
        logger.info(
            f"Outbound WA sent to {redact_identifier_for_log(phone)} "
            f"by {redact_identifier_for_log(current_user.get('email', 'unknown'))}"
        )
        return {"success": True, "data": result}
    except ValueError as e:
        logger.error(
            "WhatsApp send failed to %s: %s", redact_identifier_for_log(phone), type(e).__name__
        )
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception as e:
        logger.error(
            "WhatsApp send error to %s: %s", redact_identifier_for_log(phone), type(e).__name__
        )
        raise HTTPException(status_code=500, detail="Failed to send WhatsApp message") from e


@router.post("/send-video")
async def send_whatsapp_video(
    body: SendWhatsAppVideoRequest,
    db: Pool | None = Depends(get_optional_database_pool),
    current_user: dict = Depends(require_team_member),
) -> dict[str, Any]:
    """Send a catalog-validated WA quick-reply video clip to a known CRM/team recipient."""
    clip = get_wa_video_clip(body.video_id)
    if clip is None:
        raise HTTPException(status_code=404, detail="Video clip not found in catalog")

    phone = body.phone.lstrip("+")

    if not _check_rate_limit(phone):
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: max {_RATE_LIMIT_MAX} messages per phone per hour",
        )

    if _is_team_number(phone):
        logger.info(
            "whatsapp video send to team-allowlisted number (%s)",
            redact_identifier_for_log(phone),
        )
    elif db:
        async with db.acquire() as conn:
            recipient_known = await conn.fetchval(
                """
                SELECT EXISTS(
                    SELECT 1 FROM clients
                    WHERE phone LIKE $1 AND deleted_at IS NULL
                    UNION ALL
                    SELECT 1 FROM team_members
                    WHERE whatsapp LIKE $1 AND COALESCE(active, true) = true
                )
                """,
                f"%{phone[-10:]}%",
            )
            if not recipient_known:
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Phone {body.phone} not found in CRM or team directory. "
                        "Cannot send to unknown contacts."
                    ),
                )
    else:
        logger.warning("whatsapp video send refused: recipient check unavailable (no database)")
        raise HTTPException(
            status_code=503,
            detail="Recipient validation is unavailable. Message not sent.",
        )

    if not _check_rate_limit(phone):
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded: max {_RATE_LIMIT_MAX} messages per phone per hour",
        )
    _outbound_rate[phone].append(time.time())

    final_caption = (body.caption if body.caption is not None else clip["caption"]).strip() or None
    try:
        result = await whatsapp_service.send_video(
            phone=phone,
            video_url=clip["video_url"],
            caption=final_caption,
            reply_to_message_id=body.reply_to,
        )
        messages = result.get("messages") if isinstance(result, dict) else None
        wamid = (
            messages[0].get("id")
            if isinstance(messages, list) and messages and isinstance(messages[0], dict)
            else None
        )
        logger.info(
            "Outbound WA video %s sent to %s by %s",
            clip["video_id"],
            redact_identifier_for_log(phone),
            redact_identifier_for_log(current_user.get("email", "unknown")),
        )
        return {"success": True, "video_id": clip["video_id"], "message_id": wamid, "data": result}
    except ValueError as e:
        logger.error(
            "WhatsApp video send failed to %s: %s", redact_identifier_for_log(phone), type(e).__name__
        )
        raise HTTPException(status_code=502, detail=str(e)) from e
    except Exception as e:
        logger.error(
            "WhatsApp video send error to %s: %s", redact_identifier_for_log(phone), type(e).__name__
        )
        raise HTTPException(status_code=500, detail="Failed to send WhatsApp video") from e
