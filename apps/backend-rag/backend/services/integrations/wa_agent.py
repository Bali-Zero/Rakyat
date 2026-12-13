"""Conversation style for the public WhatsApp worker. Never an access decision."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
from functools import lru_cache
from typing import Any, Literal

from backend.services.integrations import wa_dialogue
from backend.services.misc.pricing_intent import has_pricing_intent
from backend.services.rag.agentic.query_planner import QueryDomain, QueryPlanner

Style = Literal["neutral", "lead", "client", "team", "owner"]
logger = logging.getLogger(__name__)

# Return aggregate counts only. Portal accounts also live in team_members.
# A single SELECT gives both classifications the same database snapshot.
_COUNTS = r"""
WITH roster AS (
    SELECT lower(btrim(role)) AS kind, linked_client_id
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
    number = _digits(phone or "").removeprefix("+")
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


# The current message always wins. Supply a *topic*, never a previous answer,
# inferred relationship, permit number or a claim about the customer's case.
_SERVICES = frozenset(
    {
        "KITAS",
        "KITAP",
        "RPTKA",
        "NPWP",
        "PT PMA",
        "NIB",
        "OSS",
        "KBLI",
        "PPN",
        "SPT",
        "Hak Pakai",
        "HGB",
        "Hak Milik",
    }
)


def _label(name: str) -> str:
    tax = re.fullmatch(r"pph\s*([0-9]{1,2})", name, re.I)
    return f"PPh {tax[1]}" if tax else name


def _supported(name: str) -> bool:
    return name in _SERVICES or bool(re.fullmatch(r"PPh [0-9]{1,2}", name))


_RESET = re.compile(
    r"\b(?:cambi\w* (?:tema|argomento)|parliamo di altro|altra (?:domanda|cosa)|nuov[oa] (?:domanda|argomento)|"
    r"unrelated|different (?:topic|question)|new (?:topic|question)|something else|"
    r"ganti topik|pertanyaan lain)\b",
    re.I,
)


def _recent_topic(history: list[dict[str, str]], planner: QueryPlanner) -> str | None:
    """Require a user-selected subject and a contiguous sequence of relevant replies."""
    required = None
    for length in range(len(history), max(1, len(history) - 8), -2):
        turns = history[:length]
        pair = wa_dialogue._pair(turns)
        if not pair:
            return None
        if wa_dialogue._active_request(turns):
            return "KITAS" if required in (None, "KITAS") else None
        user, reply = pair
        if _RESET.search(user) or wa_dialogue._negative(user):
            return None
        if wa_dialogue._NO_PERMIT.search(reply) or wa_dialogue._SWITCH.search(reply):
            return None
        before, after = planner.plan(user), planner.plan(reply)
        subjects = {_label(e.name) for e in before.entities}
        confirmed = {_label(e.name) for e in after.entities}
        if "KITAS" in confirmed and wa_dialogue._PAPERWORK.search(reply):
            confirmed -= {"NIB", "RPTKA", "IMTA", "CV"}
        if not subjects and before.domain == QueryDomain.TAX and confirmed == {"NPWP"}:
            subjects = {"NPWP"}
        if not subjects and before.domain == QueryDomain.GENERAL:
            if len(confirmed) == 1 and all(_supported(item) for item in confirmed):
                candidate = next(iter(confirmed))
                if required and candidate != required:
                    return None
                required = candidate
                continue
            if confirmed <= {"CV"} and wa_dialogue._PAPERWORK.search(reply):
                continue
        if len(subjects) != 1:
            return None
        topic = next(iter(subjects))
        if not _supported(topic):
            code = exact_catalogue_code(user)
            if code is not None and code == exact_catalogue_code(reply) and not required:
                return f"KBLI {code}"
            return None
        if required and topic != required:
            return None
        if not confirmed and "?" in reply and after.domain == QueryDomain.GENERAL:
            return topic
        if topic == "KITAS":
            if confirmed == subjects and not (
                wa_dialogue._OTHER.search(reply)
                or wa_dialogue._ALTERNATIVE.search(reply)
                or wa_dialogue._ALTERNATIVE.search(user)
            ):
                return topic
            return wa_dialogue._topic(user, reply)
        if confirmed == subjects or (topic == "NIB" and confirmed == {"NIB", "OSS"}):
            return topic
        return None
    return None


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


# Grammatical references, independent of the product. GENERAL is also
# the planner's default for brand-new, unrecognised subjects.
_REFERENCE = re.compile(
    r"\b(?:quell[oaie]|quest[oaie]|stess[oaie]|farl[oaie]|anche|invece|altre|cos'altro|"
    r"it|that|those|their|them|this|these|same|else|itu|tadi|tersebut|lewat)\b"
    r"|^(?:è |e se |e (?:in |per |dal |quali |le |i )|in quant[ie] |no aspetta|lasciamo stare|"
    r"what about|how about|and |kalau )",
    re.I,
)

_PRICE_WORDS = frozenset(
    "what are is the its it that this for and fees fee cost costs how much price total all in "
    "quanto costa il prezzo i costi e le tariffe totale berapa biaya biayanya harga harganya dan".split()
)


def plan_question(query: str, history: list[dict[str, str]]) -> str:
    """Ground an open-ended continuation without a model call or copying previous text."""
    if not history or len(query) > 240 or _RESET.search(query):
        return query
    planner = QueryPlanner()
    current = planner.plan(query)
    if current.entities or current.domain not in (QueryDomain.GENERAL, QueryDomain.PRICING):
        return query
    pricing = has_pricing_intent(query) or current.domain == QueryDomain.PRICING
    if pricing:
        # Only an entirely subject-free price request can borrow a service.
        # A price classifier can outscore a new product such as a tourist visa.
        if not set(re.findall(r"\w+", query.casefold())) <= _PRICE_WORDS:
            return query
    elif not _REFERENCE.search(query.strip()):
        return query
    topic = _recent_topic(history, planner)
    if pricing:
        return f"{query} ({topic})" if topic and not topic.startswith("KBLI") else query
    return f"{query}\n[Previous topic: {topic}]" if topic else query


def exact_catalogue_code(query: str) -> str | None:
    """Do not mistake a standalone amount, postal code or comparison for an exact lookup."""
    codes = set(re.findall(r"\bKBLI\s*([0-9]{5})\b", query, re.I))
    if len(codes) == 1 and set(re.findall(r"\b[0-9]{5}\b", query)) <= codes:
        return next(iter(codes))
    return None


@lru_cache(maxsize=1)
def _catalogue() -> Any:
    from backend.services.rag.agentic.tools import KBLICanonicalLookupTool

    return KBLICanonicalLookupTool()


async def catalogue_evidence(code: str) -> str | None:
    """Read only the public projection of the canonical record. Never substitute a neighbour."""
    try:
        async with asyncio.timeout(2):
            tool = await asyncio.to_thread(_catalogue)
            result = json.loads(await tool.execute(code=code))
        if result.get("found") is True and result.get("code") == code and result.get("title"):
            return json.dumps(result, ensure_ascii=False, sort_keys=True)
        if result.get("reason") == "CODE_NOT_IN_KBLI_2025_CANONICAL" and result.get("code") == code:
            return ""
    except Exception:
        logger.warning("wa_agent: exact catalogue unavailable")
    return None
