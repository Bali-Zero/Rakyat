"""Conversation style for the public WhatsApp worker. Never an access decision."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import re
from typing import Any, Literal

from backend.services.integrations import wa_dialogue

Style = Literal["neutral", "lead", "client", "team", "owner"]
logger = logging.getLogger(__name__)

# Return aggregate counts only. Portal accounts also live in team_members.
# A single SELECT gives both classifications the same database snapshot.
_COUNTS = r"""
WITH roster AS (
    SELECT lower(regexp_replace(coalesce(role, ''), '^[[:space:]]+|[[:space:]]+$', '', 'g')) AS kind,
           linked_client_id, active
    FROM team_members
    WHERE regexp_replace(whatsapp, '[^0-9+]', '', 'g') = ANY($1::text[])
), matches AS (
    SELECT id, lower(btrim(status)) AS state
    FROM clients
    WHERE deleted_at IS NULL AND (
        regexp_replace(phone, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR regexp_replace(phone_normalized, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR regexp_replace(whatsapp, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR id IN (SELECT linked_client_id FROM roster WHERE kind = 'client')
    )
)
SELECT (SELECT count(*) FROM roster WHERE active IS TRUE AND kind NOT IN ('', 'client')) AS staff,
       (SELECT count(*) FROM roster r
        WHERE r.active IS NOT TRUE OR r.kind = ''
           OR (r.kind = 'client' AND NOT EXISTS (
               SELECT 1 FROM matches m WHERE m.id = r.linked_client_id
           ))) AS incomplete,
       count(*) FILTER (WHERE state = 'active') AS clients,
       count(*) FILTER (WHERE state IN ('lead', 'prospect', 'unlabeled')) AS prospects,
       count(*) FILTER (WHERE coalesce(state, '') NOT IN ('active', 'lead', 'prospect', 'unlabeled')) AS other
FROM matches
"""


def _digits(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\+?[0-9 ()-]{8,32}", value.strip()):
        return ""
    digits = re.sub("[^0-9]", "", value)
    if not 8 <= len(digits) <= 15:
        return ""
    return "+" + digits if value.strip().startswith("+") else digits


async def sender_style(phone: str | None, pool: Any) -> Style:
    """Resolve the number from a bound thread, never from user text or a profile name."""
    number = _digits(phone or "")
    if number.startswith("+0"):
        return "neutral"
    number = number.removeprefix("+")
    if not number:
        return "neutral"
    if number.startswith("08"):
        number = "62" + number[1:]
    if number.startswith("0"):
        return "neutral"
    # The trusted Meta number is international. Never expand an Indonesian
    # mobile to bare 8... digits. They collide with country codes such as
    # +81. For those callers require an explicit '+' on stored numbers.
    aliases = ["+" + number] if number.startswith("8") else [number, "+" + number]
    if number.startswith("628") and len(number) >= 11:
        aliases.append("0" + number[2:])
    # The owner's preference applies to welcome, recognition and conversational
    # tone. It never enters the privileged resolver or grants access to tools.
    welcome = os.getenv("WA_OWNER_WELCOME_SHA256", "").strip().lower()
    try:
        async with asyncio.timeout(0.25):
            counts = await pool.fetchrow(_COUNTS, aliases)
        if counts["incomplete"] or counts["staff"] > 1:
            return "neutral"
        # The sole nickname preference is the digest of international
        # digits, with no '+'. Legacy lists can never select the nickname.
        if re.fullmatch("[0-9a-f]{64}", welcome) and hmac.compare_digest(
            welcome, hashlib.sha256(number.encode("ascii")).hexdigest()
        ):
            return "owner"
        if counts["staff"] == 1:
            return "team"
        if counts["other"] or counts["clients"] > 1:
            return "neutral"
        if counts["clients"]:
            return "neutral" if counts["prospects"] else "client"
        for key in ("WHATSAPP_TEAM_NUMBERS", "WHATSAPP_OWNER_NUMBERS"):
            if any(_digits(n.partition(":")[0]) in aliases for n in os.getenv(key, "").split(",")):
                return "team"
        return "lead"
    except Exception:
        # No query arguments, exception text, phone, or names in telemetry.
        logger.warning("wa_agent: relationship unavailable, continuing with neutral style")
        return "neutral"


def recognition(query: str, style: Style) -> str | None:
    """Recognize a bare self-query. Never read back contact or account information."""
    from backend.services.classification.intent_classifier import IDENTITY_KEYWORDS

    phrase = wa_dialogue._phrase(query)
    if phrase not in IDENTITY_KEYWORDS:
        return None
    if phrase in {
        "chi sono",
        "chi sono io",
        "mi conosci",
        "sai chi sono",
        "cosa sai di me",
        "il mio nome",
        "il mio ruolo",
        "mi riconosci",
    }:
        return {
            "owner": "Sì, Zero. Ti riconosco da questo numero. Su cosa lavoriamo?",
            "team": "Ti riconosco come collega. Su quale attività ti do una mano?",
            "client": "Ci siamo già sentiti. Vuoi riprendere una pratica?",
        }.get(style, "Non ho un’identità confermata per questo numero. Come posso aiutarti?")
    if phrase in {"siapa saya", "siapa aku", "apakah kamu kenal saya", "nama saya", "kenal saya"}:
        return {
            "owner": "Ya, Zero. Apa yang ingin kita kerjakan?",
            "team": "Saya mengenali Anda sebagai rekan kerja. Ada yang bisa saya bantu?",
            "client": "Selamat datang kembali. Mau melanjutkan urusan sebelumnya?",
        }.get(style, "Saya belum dapat memastikan identitas Anda. Ada yang bisa saya bantu?")
    if phrase not in {"who am i", "do you know me", "my name", "my role", "recognize me"}:
        return None
    return {
        "owner": "Yes, Zero. What should we work on?",
        "team": "I recognize you as a colleague. What do you need help with?",
        "client": "Welcome back. Do you want to continue a case?",
    }.get(style, "I don’t have a confirmed identity for this number. How can I help?")
