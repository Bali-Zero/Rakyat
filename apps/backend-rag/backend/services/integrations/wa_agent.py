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
    SELECT lower(btrim(coalesce(role, ''))) AS kind, linked_client_id
    FROM team_members
    WHERE active IS TRUE
      AND regexp_replace(whatsapp, '[^0-9+]', '', 'g') = ANY($1::text[])
), matches AS (
    SELECT lower(btrim(status)) AS state
    FROM clients
    WHERE deleted_at IS NULL AND (
        regexp_replace(phone, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR regexp_replace(phone_normalized, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR regexp_replace(whatsapp, '[^0-9+]', '', 'g') = ANY($1::text[])
        OR id IN (SELECT linked_client_id FROM roster WHERE kind = 'client')
    )
)
SELECT (SELECT count(*) FROM roster WHERE kind NOT IN ('', 'client')) AS staff,
       (SELECT count(*) FROM roster WHERE kind = '') AS incomplete,
       count(*) FILTER (WHERE state = 'active') AS clients,
       count(*) FILTER (WHERE state IN ('lead', 'prospect')) AS prospects,
       count(*) FILTER (WHERE coalesce(state, '') NOT IN ('active', 'lead', 'prospect')) AS other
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
    # Keep an explicit international prefix on stored numbers. For example,
    # an international +81 number is not an unprefixed Indonesian mobile.
    aliases = [number, "+" + number]
    if number.startswith("628") and len(number) >= 11:
        aliases.extend([number[2:], "0" + number[2:]])
    # The owner's preference applies to welcome, recognition and conversational
    # tone. It never enters the privileged resolver or grants access to tools.
    welcome = os.getenv("WA_OWNER_WELCOME_SHA256", "").strip().lower()
    if re.fullmatch("[0-9a-f]{64}", welcome) and hmac.compare_digest(
        welcome, hashlib.sha256(number.encode("ascii")).hexdigest()
    ):
        return "owner"
    if any(_digits(n) in aliases for n in os.getenv("WHATSAPP_OWNER_NUMBERS", "").split(",")):
        return "owner"
    if any(
        _digits(entry.partition(":")[0]) in aliases
        for entry in os.getenv("WHATSAPP_TEAM_NUMBERS", "").split(",")
    ):
        return "team"
    try:
        async with asyncio.timeout(0.25):
            counts = await pool.fetchrow(_COUNTS, aliases)
        if counts["incomplete"]:
            return "neutral"
        if counts["staff"] == 1:
            return "team"
        if counts["staff"] or counts["other"] or counts["clients"] > 1:
            return "neutral"
        if counts["clients"]:
            return "neutral" if counts["prospects"] else "client"
        return "lead"
    except Exception:
        # No query arguments, exception text, phone, or names in telemetry.
        logger.warning("wa_agent: relationship unavailable, continuing with neutral style")
        return "neutral"


def recognition(query: str, style: Style) -> str | None:
    """Recognize a bare self-query. Never read back contact or account information."""
    from backend.services.classification.intent_classifier import IDENTITY_KEYWORDS

    phrase = wa_dialogue._phrase(query)
    if phrase not in IDENTITY_KEYWORDS or phrase in ("chi sei", "who is this"):
        return None
    if re.search(r"\b(?:chi|mi|me|mio)\b", phrase) and not phrase.startswith(("do ", "recognize ")):
        return {
            "owner": "Sì, Zero. Ti riconosco da questo numero. Su cosa lavoriamo?",
            "team": "Ti riconosco come collega. Su quale attività ti do una mano?",
            "client": "Ci siamo già sentiti. Vuoi riprendere una pratica?",
        }.get(style, "Non ho un’identità confermata per questo numero. Come posso aiutarti?")
    if re.search(r"\b(?:aku|saya)\b", phrase):
        return {
            "owner": "Ya, Zero. Apa yang ingin kita kerjakan?",
            "team": "Saya mengenali Anda sebagai rekan kerja. Ada yang bisa saya bantu?",
            "client": "Selamat datang kembali. Mau melanjutkan urusan sebelumnya?",
        }.get(style, "Saya belum dapat memastikan identitas Anda. Ada yang bisa saya bantu?")
    return {
        "owner": "Yes, Zero. What should we work on?",
        "team": "I recognize you as a colleague. What do you need help with?",
        "client": "Welcome back. Do you want to continue a case?",
    }.get(style, "I don’t have a confirmed identity for this number. How can I help?")
