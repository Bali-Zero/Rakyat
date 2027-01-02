"""LEVA 2 — auto-attach double-concordant (FASE 5C extension).

The intake decision matrix (``routing._classify_decision``) already produces
``AUTO_ATTACH`` when a document carries ONE strong identifier (passport / NPWP /
NIB / akta number) that resolves to exactly ONE CRM client, and the route stage
already records ``commit_gate.auto_attach_eligible``. But nothing CONSUMES that
flag: every proposal — AUTO_ATTACH included — is born ``review_pending`` and
waits for a human tap. This module arms the dormant flag (superscar #2,
"esiste ≠ armato": the capability was built but never activated).

The gate is deliberately STRICTER than ``auto_attach_eligible`` alone. A strong
document identifier tells you the document's SUBJECT; it does NOT tell you the
SENDER is that subject. To bypass the human we require a SECOND, independent
signal that agrees: the sender's phone must resolve to the SAME single client.
Two concordant signals (strong-id ⟂ phone) confirm the subject and dissolve the
"sender ≠ subject" risk that keeps phone-only matches in review forever.

Double-concordance gate — ALL must hold:
  1. decision == AUTO_ATTACH                         (single strong identifier)
  2. routing.client_id resolved (not None)           (a concrete target)
  3. sender phone resolves to EXACTLY ONE client     (not 0, not shared)
  4. that phone-client == routing.client_id          (the two signals AGREE)
  5. auto_attach_enabled() killswitch is ON          (default OFF)

When the gate passes, the commit reuses the existing FASE-5 writer machinery
(``plan_commit`` → ``execute_commit``) so the document lands in the SAME precise
CRM destination a human approve would have chosen, with the SAME P0#3 in-TX
revalidation (a stale/soft-deleted client blocks the plan and nothing writes).
The proposal advances ``review_pending`` → ``auto_routed`` (distinct from the
human ``routed`` terminal) and one ``intake_commit_audit`` row records it. Undo
is the existing ``rollback_commit`` — every auto-attach is reversible.

The Pro→Fly DELIVERY leg (placing the file in the client's Drive folder so it is
visible in kita) runs only AFTER the local commit succeeds and reuses the shared
``crm_delivery`` service. Headless delivery authenticates with the scoped
``X-CRM-Write-Key`` bridge; if the key is absent or Fly rejects it, the returned
verdict says so and never claims the document is in Kita.

PII / Symbiosis Law 2: everything here runs against the LOCAL Postgres only.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any

import asyncpg

from backend.services.intake import client_enricher, kitas_holder, permit_pdf
from backend.services.intake import crm_delivery as intake_crm_delivery
from backend.services.intake import writer as intake_writer
from backend.services.intake.routing import (
    _match_sender_phone,
    client_already_has_doc_type,
    names_of_type,
    normalize_sender_phone,
)

logger = logging.getLogger("zantara.intake.auto_attach")

# System actor recorded as ``committed_by`` on auto-attached commits — never a
# human email, so the audit trail and CRM doc clearly attribute the write.
AUTO_ATTACH_ACTOR = "system:auto-attach"
DIRECT_PHONE_AUTO_ATTACH_ACTOR = "system:auto-direct-phone"
NAMEID_AUTO_ATTACH_ACTOR = "system:auto-nameid"

# Terminal status for an auto-committed proposal (migration 234). Distinct from
# the human ``routed`` so reports / undo can target machine commits.
AUTO_ROUTED_STATUS = "auto_routed"

INTERNAL_PHONE_NUMBERS_ENV = "BZ_INTERNAL_PHONE_NUMBERS"
_INTERNAL_PREFIX_SUFFIX = "*"


def _normalize_internal_phone_token(value: object, *, allow_prefix: bool = False) -> str | None:
    normalized = normalize_sender_phone(value)
    if normalized or not allow_prefix:
        return normalized
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits:
        return None
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


def _load_internal_phone_config(raw: str | None) -> tuple[tuple[str, ...], tuple[str, ...]]:
    numbers: list[str] = []
    prefixes: list[str] = []
    for item in (raw or "").split(","):
        token = item.strip()
        if not token:
            continue
        is_prefix = token.endswith(_INTERNAL_PREFIX_SUFFIX)
        if is_prefix:
            token = token[: -len(_INTERNAL_PREFIX_SUFFIX)]
        normalized = _normalize_internal_phone_token(token, allow_prefix=is_prefix)
        if not normalized:
            continue
        if is_prefix:
            prefixes.append(normalized)
        else:
            numbers.append(normalized)
    return (tuple(numbers), tuple(prefixes))


INTERNAL_PHONE_NUMBERS, INTERNAL_PHONE_PREFIXES = _load_internal_phone_config(
    os.environ.get(INTERNAL_PHONE_NUMBERS_ENV)
)


def _internal_phone_config() -> tuple[frozenset[str], frozenset[str]]:
    env_numbers, env_prefixes = _load_internal_phone_config(
        os.environ.get(INTERNAL_PHONE_NUMBERS_ENV)
    )
    return (
        frozenset((*INTERNAL_PHONE_NUMBERS, *env_numbers)),
        frozenset((*INTERNAL_PHONE_PREFIXES, *env_prefixes)),
    )


def _is_internal_sender_phone(sender_phone: str | None) -> bool:
    normalized = normalize_sender_phone(sender_phone)
    if not normalized:
        return False
    numbers, prefixes = _internal_phone_config()
    return normalized in numbers or any(normalized.startswith(prefix) for prefix in prefixes)


def auto_attach_enabled() -> bool:
    """True only if INTAKE_AUTO_ATTACH_ENABLED is explicitly truthy (default OFF).

    Read at call time so ops / tests can flip it per-process. This is the LEVA-2
    killswitch and is INDEPENDENT of ``INTAKE_WRITER_ENABLED``: auto-attach
    ALSO requires the writer flag (it performs a real commit), so BOTH must be
    on for any autonomous CRM write. Default OFF = no autonomous writes.
    """
    return os.environ.get("INTAKE_AUTO_ATTACH_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def direct_phone_auto_attach_enabled() -> bool:
    """True only if direct-chat phone-only auto-catalog is explicitly armed.

    This is intentionally separate from ``INTAKE_AUTO_ATTACH_ENABLED``. Strong ID
    + phone concordance and direct phone-only concordance have different risk
    profiles, so ops can roll them out independently.
    """
    return os.environ.get("INTAKE_DIRECT_PHONE_AUTO_ATTACH_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def nameid_auto_attach_enabled() -> bool:
    """True only if LEVA-3 name-id auto-catalog is explicitly armed (default OFF).

    Third independently-armable gate (after LEVA-2 phone concordance and the
    direct-phone variant): strong document identifier + document subject name,
    for sources that carry NO sender phone at all (Drive/Dropbox bulk — 38 of
    the first 48 eligible historical proposals had no phone to concord with).
    Separate flag because it is a different risk profile: both signals come
    from the document itself, verified against two different CRM fields.
    """
    return os.environ.get("INTAKE_NAMEID_AUTO_ATTACH_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


async def evaluate_concordance(
    conn: asyncpg.Connection,
    *,
    decision: str | None,
    client_id: int | None,
    sender_phone: str | None,
    extracted_name: str | None,
) -> dict[str, Any]:
    """Compute the double-concordance verdict (READ-ONLY — no writes).

    The number and the phone decide, and a name on the document can only stop them: a card can
    hold the passport number of a relative, who writes from the same phone.

    Returns a dict ``{concordant: bool, reason: str, phone_client_id: int|None,
    phone_match_count: int}``. Pure resolution logic so it can be unit-tested and
    logged without committing anything.
    """
    if decision != "AUTO_ATTACH":
        return {
            "concordant": False,
            "reason": f"decision={decision} (not AUTO_ATTACH)",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if client_id is None:
        return {
            "concordant": False,
            "reason": "AUTO_ATTACH but routing.client_id unresolved",
            "phone_client_id": None,
            "phone_match_count": 0,
        }

    phone_matches = await _match_sender_phone(conn, sender_phone)
    n = len(phone_matches)
    if n == 0:
        return {
            "concordant": False,
            "reason": "sender phone matches no CRM client (strong-id only — needs human)",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if n > 1:
        return {
            "concordant": False,
            "reason": f"sender phone shared by {n} clients (ambiguous — needs human)",
            "phone_client_id": None,
            "phone_match_count": n,
        }

    phone_client_id = phone_matches[0]["id"]
    if phone_client_id != client_id:
        return {
            "concordant": False,
            "reason": (
                f"signals DISAGREE: strong-id→client {client_id}, "
                f"phone→client {phone_client_id} (needs human)"
            ),
            "phone_client_id": phone_client_id,
            "phone_match_count": 1,
        }

    if extracted_name:
        client_name = await conn.fetchval(
            "SELECT full_name FROM clients WHERE id = $1 AND deleted_at IS NULL",
            client_id,
        )
        why = _name_conflict(extracted_name, client_name)
        if why:
            return {
                "concordant": False,
                "reason": f"name not concordant: {why}",
                "phone_client_id": phone_client_id,
                "phone_match_count": 1,
            }

    return {
        "concordant": True,
        "reason": "strong-id and sender phone agree on the same single client",
        "phone_client_id": phone_client_id,
        "phone_match_count": 1,
    }


# Re-validation queries for strong-id ownership at COMMIT time — each mirrors the
# matcher's own normalization EXACTLY (routing._match_person_strong), so "still
# owned" means "the matcher would still resolve this value to this client today".
# ``FOR UPDATE`` locks the current owner rows so a concurrent TX cannot move the
# identifier off them until this commit lands (the acquire-new-owner direction is
# closed by the per-value advisory lock below, shared with client_enricher).
_STRONG_ID_REVALIDATORS: dict[str, str] = {
    "passport_number": """
        SELECT id FROM clients
        WHERE deleted_at IS NULL
          AND UPPER(REGEXP_REPLACE(passport_number, '[\\s.\\-/]', '', 'g')) = $1
        ORDER BY id
        FOR UPDATE
    """,
    "kitas_number": """
        SELECT id FROM clients
        WHERE deleted_at IS NULL
          AND UPPER(REGEXP_REPLACE(kitas_number, '[\\s.\\-/]', '', 'g')) = $1
        ORDER BY id
        FOR UPDATE
    """,
    "npwp": """
        SELECT id FROM clients
        WHERE deleted_at IS NULL
          AND npwp IS NOT NULL
          AND REGEXP_REPLACE(npwp, '[^0-9]', '', 'g') = $1
        ORDER BY id
        FOR UPDATE
    """,
}

# The live resolver treats the same NPWP on a company AND a person as a
# cross-table collision → AMBIGUOUS (routing.resolve_entity). Revalidation must
# apply the same semantics: a company that acquired the digits after routing
# invalidates the person match (Codex 2026-07-19 round 3, F1).
_NPWP_COMPANY_COLLISION_SQL = """
    SELECT id FROM companies
    WHERE npwp_company IS NOT NULL
      AND REGEXP_REPLACE(npwp_company, '[^0-9]', '', 'g') = $1
    ORDER BY id
    FOR UPDATE
"""

_STRONG_ID_LOCK_KIND = {
    "passport_number": "passport",
    "kitas_number": "kitas",
    "npwp": "npwp",
}

_ID_NORM_RE = re.compile(r"[\s.\-/]")


def _matched_value_is_valid(method: str, value: str) -> bool:
    """Mirror the matcher's own validity gate on a persisted matched_value.

    A malformed persisted candidate (e.g. a 14-digit npwp stored before the
    m248 exact-length gate existed) would produce NO strong candidate in
    today's matcher — so it must not pass revalidation either (round-3 F4).
    """
    if method == "npwp":
        digits = re.sub(r"[^0-9]", "", value)
        return digits == value and len(digits) in (15, 16)
    # passport_number / kitas_number: matcher compares the separator-stripped,
    # upper-cased projection — a stored matched_value must already BE that
    # normalized form (idempotent), and non-empty.
    norm = _ID_NORM_RE.sub("", value).upper()
    return bool(norm) and norm == value


# The stay permits, and the words under which a card's free text names each family.
_STAY_FAMILIES = {"itk": "itk", "itap": "itap|kitap", "kitap": "itap|kitap"} | dict.fromkeys(
    ("itas", "kitas", "kitas_card"), "itas|kitas"
)


async def _certain_permit(
    conn: asyncpg.Connection,
    client_id: int,
    locked: Any,
    routing: dict[str, Any],
    entity_resolution: dict[str, Any],
) -> dict[str, Any] | None:
    """An original permit PDF that is the card holder's beyond doubt, or None: today's rules.

    What was read must be what is filed, Kita must know one holder, the number must be a verified
    one of this card only, and the file and the book must let us ask whether the card has it.
    """
    extract = intake_writer._as_dict(intake_writer._as_dict(locked["stage_output"]).get("extract"))
    doc_type = extract.get("doc_type")
    holder = intake_writer._as_dict(entity_resolution.get("reason")).get("kita_holder")
    read = _ID_NORM_RE.sub("", str(_extracted_field(locked["stage_output"], "passport_no") or ""))
    read = read.upper()
    if not (
        extract.get("extraction_model") == permit_pdf.MODEL
        and locked["doc_index"] == 0
        and doc_type in _STAY_FAMILIES
        and routing.get("doc_type") == doc_type
        and not isinstance(routing.get("fields"), dict)
        and intake_writer._as_dict(holder).get("state") == "exact"
        and kitas_holder._NUMBER.fullmatch(read)
        and set(re.sub(r"\D", "", read)) != {"0"}  # X0000000 is a placeholder
    ):
        return None
    owners = await conn.fetch(
        r"""SELECT id, coalesce((custom_fields #>> '{identity_backfill,passport_number,verified}')
                   ::boolean, true) AS verified
              FROM clients WHERE deleted_at IS NULL
               AND upper(regexp_replace(passport_number, '[\s.\-/]', '', 'g')) = $1 LIMIT 2""",
        read,
    )
    if [(row["id"], row["verified"]) for row in owners] != [(client_id, True)]:
        return None
    if await _born_on_another_day(conn, client_id, locked["stage_output"]):
        return None
    if not await conn.fetchval(
        "SELECT 1 FROM pg_attribute WHERE attrelid = 'documents'::regclass"
        " AND attname = 'content_hash' AND NOT attisdropped"
    ):
        return None
    try:
        data = await asyncio.to_thread(Path(str(locked["blob_path"])).read_bytes)
    except OSError:
        return None
    return {
        "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
        "blob_hash": locked["blob_hash"],
        "ends": client_enricher._to_date(_extracted_field(locked["stage_output"], "expiry")),
        "family": f"(^|[^a-z])({_STAY_FAMILIES[doc_type]})([^a-z]|$)",
    }


def _another_senders_phone(matches: list[dict[str, Any]], name: object) -> bool:
    """The phone of one client whose name is neither inside the document's nor around it.

    The holder's own card never passes: the gate's name rule puts the two names one in the other.
    """
    if len(matches) != 1:
        return False
    sender, subject = _name_tokens(matches[0].get("name")), _name_tokens(name)
    return not (sender <= subject or subject <= sender)


async def _permit_waits(
    conn: asyncpg.Connection, client_id: int, permit: dict[str, Any]
) -> bool:
    """The card has this file or this paper, or a permit of the family that may be this one."""
    rows = await conn.fetch(
        """
        SELECT lower(d.document_type) AS kind, d.expiry_date, d.content_hash, q.blob_hash,
               p.routing, q.stage_output
        FROM documents d
        LEFT JOIN document_routing_proposal p ON p.id = d.intake_proposal_id
        LEFT JOIN intake_queue q ON q.id = p.queue_id
        WHERE d.client_id = $1
        """,
        client_id,
    )
    if any(
        row["content_hash"] == permit["md5"] or row["blob_hash"] == permit["blob_hash"]
        for row in rows
    ):
        return True
    ends, family = permit["ends"], []
    for row in rows:
        fields = intake_writer._as_dict(row["routing"]).get("fields")
        page = {"extract": {"fields": fields}} if isinstance(fields, dict) else row["stage_output"]
        model = intake_writer._as_dict(intake_writer._as_dict(page).get("extract"))
        saved = client_enricher._to_date(_extracted_field(page, "expiry"))
        kind = row["kind"] or ""
        if ends and kind not in names_of_type("passport") and ends in (row["expiry_date"], saved):
            return True  # the same paper under another label
        if re.search(permit["family"], kind):
            trusted = model.get("extraction_model") == permit_pdf.MODEL
            family.append((row["expiry_date"], saved, trusted))
    if not family:
        return False
    # A model's date counts only when another row of the card has it as its own.
    dated = {own for own, _, _ in family if own}
    days = {own or (saved if trusted or saved in dated else None) for own, saved, trusted in family}
    return ends is None or None in days  # this permit's own day has returned above


async def _same_type_on_profile(
    conn: asyncpg.Connection,
    client_id: int,
    doc_type: str | None,
    permit: dict[str, Any] | None = None,
) -> bool:
    """A second document of a type is for a person: it can be the same one again, or a child's.

    Asked inside the commit TX. Two copies can reach the gates side by side: while one is being
    filed the other is a second document too. The lock is tried and never waited for, so it cannot
    deadlock with the strong-id locks. Without a type nothing can be compared: for a person too.

    A ``_certain_permit`` has its own wall: another permit is not a second one.
    """
    if not (doc_type or "").strip():
        return True
    alone = await conn.fetchval(
        "SELECT pg_try_advisory_xact_lock(hashtextextended($1, 0))",
        f"intake-file:{client_id}:{names_of_type(doc_type)[0]}",
    )
    if not alone:
        return True
    if permit:
        return await _permit_waits(conn, client_id, permit)
    return await client_already_has_doc_type(conn, client_id, doc_type)


async def _strong_id_still_owned(
    conn: asyncpg.Connection,
    entity_resolution: dict[str, Any],
    client_id: int,
) -> tuple[bool, str]:
    """Re-verify, inside the commit TX, that the proposal's strong-id evidence
    STILL resolves uniquely to the target client.

    A persisted proposal can be arbitrarily stale: ``ON CONFLICT DO NOTHING``
    preserves an old row over a fresh re-resolution, and the backlog bridge
    selects eligible proposals with no freshness bound (Codex 2026-07-19). If
    the CRM was corrected meanwhile (the id moved to another client, became a
    duplicate, or now collides with a company book entry), committing on the
    stored candidate would be a WRONG attach. Fail-closed: a proposal whose
    candidates carry no revalidatable strong-id (pre-m248 shape, no
    ``matched_value``) goes to a human instead.
    """
    cands = entity_resolution.get("candidates") or []
    strong = [
        c
        for c in cands
        if isinstance(c, dict)
        and c.get("table") == "clients"
        and c.get("method") in _STRONG_ID_REVALIDATORS
    ]
    if not strong:
        return (
            False,
            "no revalidatable strong-id candidate on the proposal "
            "(stale/pre-m248 shape) — needs human",
        )
    # Deterministic lock order across candidates, keyed on the CANONICAL
    # (kind, projected value) — the same ordering the enricher uses — so two
    # multi-value transactions can never interleave AB-BA.
    strong.sort(
        key=lambda c: (
            _STRONG_ID_LOCK_KIND[c["method"]],
            client_enricher.strong_id_lock_value(
                _STRONG_ID_LOCK_KIND[c["method"]], str(c.get("matched_value"))
            ),
        )
    )
    for c in strong:
        method = c["method"]
        value = c.get("matched_value")
        if not value:
            return (
                False,
                f"strong-id candidate (method={method}) lacks "
                "matched_value — cannot re-verify ownership, needs human",
            )
        value = str(value)
        if not _matched_value_is_valid(method, value):
            return (
                False,
                f"strong-id candidate (method={method}) carries a value the "
                "matcher would reject today (malformed/pre-gate) — needs human",
            )
        # Serialize with every other verifier/writer of this value (enricher
        # takes the same lock before writing the column).
        await client_enricher.acquire_strong_id_lock(
            conn, _STRONG_ID_LOCK_KIND[method], value
        )
        rows = await conn.fetch(_STRONG_ID_REVALIDATORS[method], value)
        owners = [r["id"] for r in rows]
        if owners != [client_id]:
            return (
                False,
                f"strong-id ownership changed since routing: method={method} "
                f"now resolves to {len(owners)} client(s), not the routed one — needs human",
            )
        if method == "npwp":
            company_rows = await conn.fetch(_NPWP_COMPANY_COLLISION_SQL, value)
            if company_rows:
                return (
                    False,
                    "npwp now collides with the company book "
                    f"({len(company_rows)} companies) — resolver semantics say "
                    "AMBIGUOUS, needs human",
                )
    return (True, "strong-id ownership re-verified in-TX")


_MISSING = object()


def _fresh_vs_locked_divergence(
    payload: dict[str, Any],
    locked_decision: str | None,
    locked_client_id: int | None,
) -> str | None:
    """Detect a caller payload (the FRESH resolution) disagreeing with the
    persisted row the gate is about to trust.

    The post-route hook passes the fresh in-memory proposal; when
    ``ON CONFLICT DO NOTHING`` preserved an OLD row, the two can name different
    decisions or clients. Either direction of trust would be wrong — divergence
    means the resolution is contested, so a human decides. Only callers that
    pass NO fresh resolution at all (``{"id": ...}``) skip this check: an
    explicit ``client_id=None`` in a present routing payload is a REAL fresh
    value (an unresolved target) and participates in the comparison
    (round-3 F3).
    """
    fresh_routing = intake_writer._as_dict(payload.get("routing"))
    fresh_entity = intake_writer._as_dict(payload.get("entity_resolution"))
    if not fresh_routing and not fresh_entity:
        return None  # id-only caller: nothing fresh to compare

    fresh_decision: Any = _MISSING
    if fresh_entity and "decision" in fresh_entity:
        fresh_decision = fresh_entity["decision"]
    elif fresh_routing and "decision" in fresh_routing:
        fresh_decision = fresh_routing["decision"]
    fresh_client: Any = _MISSING
    if fresh_routing and "client_id" in fresh_routing:
        fresh_client = fresh_routing["client_id"]

    if fresh_decision is not _MISSING and fresh_decision != locked_decision:
        return (
            f"fresh resolution decision={fresh_decision} diverges from persisted "
            f"row decision={locked_decision} (stale proposal) — needs human"
        )
    if fresh_client is not _MISSING and fresh_client != locked_client_id:
        return (
            f"fresh resolution client={fresh_client} diverges from persisted "
            f"row client={locked_client_id} (stale proposal) — needs human"
        )
    return None


def _as_reason_text(reason: Any) -> str:
    if isinstance(reason, dict):
        return str(reason.get("reason") or "")
    return str(reason or "")


def _has_subject_mismatch(reason: Any) -> bool:
    return isinstance(reason, dict) and bool(reason.get("sender_subject_mismatch"))


# Volumetric anti-funnel thresholds: a single sender phone that has produced many
# documents spanning many distinct doc types is a TRANSIT/AGENCY funnel (one phone
# forwarding for many people), NOT a single client. Lived example: a phone with 51
# documents across 8 doc types resolving to one client_id. Auto-attaching those
# mis-attributes N people's PII to 1 client. Defaults overridable via env.
_FUNNEL_MIN_DOCS = int(os.getenv("INTAKE_FUNNEL_MIN_DOCS", "8") or "8")
_FUNNEL_MIN_DISTINCT_TYPES = int(os.getenv("INTAKE_FUNNEL_MIN_DISTINCT_TYPES", "5") or "5")

_NAME_NOISE = re.compile(r"[^a-z0-9\s]+")
_TITLES = frozenset({"mr", "mrs", "ms", "miss", "mstr", "dr"})
# Words that many names share: particles, Balinese birth-order and caste names, company forms.
# They have to match like the others, but prove nothing.
_COMMON_WORDS = frozenset(
    "abu al ap bin binte binti bt da dal dalla das de degli del della den der di do dos du el ibn "
    "la las le los san santa st te ten ter van vander von zu "
    "agung anak ayu bagus cokorda desak dewa dewi gde gede gusti ida kadek ketut komang luh made "
    "ngurah ni nengah nyoman putu sang si wayan "
    "co corp cv gmbh inc limited llc ltd pma pt pte pty sa sdn bhd spa srl tbk".split()
)
# A list, a dict, a name per line, "A & B" or "A dan B": more than one person.
_SEVERAL_NAMES = re.compile(r"[\[{&;|\n•]|//|\band\b|\S\s+dan\s", re.I)


# Latin letters that do not come apart into a letter and an accent, as passports spell them.
_LETTERS = {"ł": "l", "ø": "oe", "œ": "oe", "æ": "ae", "đ": "d", "ð": "d", "þ": "th", "ß": "ss"}
_LATIN = str.maketrans(_LETTERS | {k.upper(): v for k, v in _LETTERS.items() if k != "ß"})


def _plain(value: object) -> str:
    return unicodedata.normalize("NFKD", str(value or "").translate(_LATIN))


def _name_tokens(value: object) -> frozenset[str]:
    """The words of a name, lowercase, without accents, titles and single letters.

    Order does not count: passports and tickets put the family name first.
    """
    text = _plain(value).encode("ascii", "ignore").decode()
    words = _NAME_NOISE.sub(" ", text.lower()).split()
    return frozenset(word for word in words if len(word) >= 2 and word not in _TITLES)


def _several_people(name: object) -> bool:
    """"SURNAME, GIVEN NAMES" is one person; two whole names, or three pieces, are not."""
    text = str(name or "").strip()
    pieces = [words for piece in re.split(r"[,/]", text) if (words := _name_tokens(piece))]
    return (
        bool(_SEVERAL_NAMES.search(text))
        or len(pieces) > 2
        or (len(pieces) == 2 and min(len(words) for words in pieces) > 1)
    )


def _in_another_alphabet(name: object) -> bool:
    """A letter that the comparison would lose: it could be another name, or another person."""
    return any(char.isalpha() and not char.isascii() for char in _plain(name))


def _extracted_field(stage_output: Any, name: str) -> Any:
    """One value the reader found, out of its {"value", "confidence", "source_page"} wrapping."""
    extract = intake_writer._as_dict(intake_writer._as_dict(stage_output).get("extract"))
    value = intake_writer._as_dict(extract.get("fields")).get(name)
    return value.get("value") if isinstance(value, dict) else value


def _extracted_subject_name(stage_output: Any) -> str | None:
    """The name on the document (passport, kitas, birth_certificate), or None when none was read.

    Without it the gate abstains, because the subject is unverifiable.
    """
    return str(_extracted_field(stage_output, "name") or "").strip() or None


async def _born_on_another_day(
    conn: asyncpg.Connection, client_id: int, stage_output: Any
) -> bool:
    """The document and the card both have a birth date, and not the same one.

    A phone and a name do not tell a father from the son named after him. A date that cannot be
    compared (a list, a month in letters) is not the same one.
    """
    read = _extracted_field(stage_output, "dob")
    card = await conn.fetchval("SELECT date_of_birth FROM clients WHERE id = $1", client_id)
    return bool(read and card and client_enricher._to_date(read) != card)


def _name_conflict(extracted_name: object, client_name: object) -> str | None:
    """Why the name on the document is not the client's, or None when it is.

    One name must contain the other whole, with at least two words that tell people apart: a
    passport adds middle names to a card, and a card adds them to a ticket. Half of the words was
    enough before, and that filed relatives on each other's card, because the family name is half
    of a short name. One word, several people, a nickname, a misspelling or another alphabet is a
    question for a person.
    """
    document, client = _name_tokens(extracted_name), _name_tokens(client_name)
    if not document:
        return "document carries no extractable subject name"
    if not client:
        return "resolved client has no name to verify against"
    if _several_people(extracted_name) or _several_people(client_name):
        return "more than one name on the document or on the card"
    if _in_another_alphabet(extracted_name) or _in_another_alphabet(client_name):
        return "a name is written in another alphabet"
    shared = document & client
    if shared in (document, client) and len(shared - _COMMON_WORDS) >= 2:
        return None
    return "document subject name does not match client"


async def evaluate_direct_phone_concordance(
    conn: asyncpg.Connection,
    *,
    decision: str | None,
    client_id: int | None,
    doc_type: str | None,
    sender_phone: str | None,
    source_context: dict[str, Any] | None,
    reason: Any,
    extracted_name: str | None = None,
) -> dict[str, Any]:
    """Gate direct-chat phone-only proposals before autonomous cataloging.

    This does NOT change FASE-4's decision matrix: sender-phone-only remains a
    ``LINK_CANDIDATE``. The extra gate is a post-routing opt-in for the WA Mirror
    direct-chat case where the transport policy says the sender phone is the
    client identity, the doc type maps to a known Kita category, and a fresh phone
    lookup still resolves to the same single client.
    """
    if decision != "LINK_CANDIDATE":
        return {
            "concordant": False,
            "reason": f"decision={decision} (not LINK_CANDIDATE)",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if client_id is None:
        return {
            "concordant": False,
            "reason": "LINK_CANDIDATE but routing.client_id unresolved",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if not doc_type or doc_type not in intake_writer.DOCUMENT_CATEGORY_MAP:
        return {
            "concordant": False,
            "reason": f"doc_type={doc_type or 'missing'} has no Kita category",
            "phone_client_id": None,
            "phone_match_count": 0,
        }

    source_context = source_context or {}
    if source_context.get("chat_type") != "direct":
        return {
            "concordant": False,
            "reason": "not a WA direct-chat document",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if source_context.get("routing_identity_policy") != "sender_phone_enabled":
        return {
            "concordant": False,
            "reason": "sender phone is not enabled as the routing identity policy",
            "phone_client_id": None,
            "phone_match_count": 0,
        }

    reason_text = _as_reason_text(reason)
    if not reason_text.startswith("sender phone"):
        return {
            "concordant": False,
            "reason": f"reason={reason_text or 'missing'} is not sender-phone based",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if _has_subject_mismatch(reason):
        return {
            "concordant": False,
            "reason": "sender phone matched a forwarder, not the document subject",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if _is_internal_sender_phone(sender_phone):
        return {
            "concordant": False,
            "reason": "sender phone is internal-number/operator relay (never client concordance)",
            "phone_client_id": None,
            "phone_match_count": 0,
        }

    phone_matches = await _match_sender_phone(conn, sender_phone)
    n = len(phone_matches)
    if n == 0:
        return {
            "concordant": False,
            "reason": "sender phone matches no current CRM client",
            "phone_client_id": None,
            "phone_match_count": 0,
        }
    if n > 1:
        return {
            "concordant": False,
            "reason": f"sender phone shared by {n} clients",
            "phone_client_id": None,
            "phone_match_count": n,
        }

    phone_client_id = phone_matches[0]["id"]
    if phone_client_id != client_id:
        return {
            "concordant": False,
            "reason": (
                f"signals DISAGREE: routing.client_id={client_id}, "
                f"phone→client {phone_client_id}"
            ),
            "phone_client_id": phone_client_id,
            "phone_match_count": 1,
        }

    # Anti-funnel volumetric guard. A sender phone that has produced many docs of
    # many distinct types is a transit/agency funnel forwarding for many people,
    # not a single client — even though it "resolves to one client_id". Keep these
    # in human review so N people's PII is not collapsed onto 1 client.
    funnel = await conn.fetchrow(
        """
        SELECT count(*) AS docs,
               count(DISTINCT p.routing->>'doc_type') AS distinct_types
        FROM document_routing_proposal p
        JOIN intake_queue q ON q.id = p.queue_id
        WHERE q.sender_phone IS NOT NULL
          AND regexp_replace(q.sender_phone, '[^0-9]', '', 'g')
              = regexp_replace($1, '[^0-9]', '', 'g')
          AND p.entity_resolution->>'decision' = 'LINK_CANDIDATE'
        """,
        sender_phone or "",
    )
    if funnel is not None and (
        funnel["docs"] >= _FUNNEL_MIN_DOCS
        and funnel["distinct_types"] >= _FUNNEL_MIN_DISTINCT_TYPES
    ):
        return {
            "concordant": False,
            "reason": (
                f"sender phone is a funnel/transit: {funnel['docs']} docs across "
                f"{funnel['distinct_types']} doc types (not a single client)"
            ),
            "phone_client_id": phone_client_id,
            "phone_match_count": 1,
        }

    # Name-concordance — "the phone proposes, the document content disposes".
    # The phone tells you the LATTER; the name extracted from the document tells
    # you the SUBJECT. Auto-attach only when both agree. If the document carries
    # no extractable name (ktp/bank_statement/payment_receipt) we cannot verify
    # the subject → abstain to review. This is the structural cure for the
    # operator-/funnel-forwarding mis-attribution class.
    client_name = await conn.fetchval(
        "SELECT full_name FROM clients WHERE id = $1 AND deleted_at IS NULL",
        phone_client_id,
    )
    why = _name_conflict(extracted_name, client_name)
    if why:
        return {
            "concordant": False,
            "reason": f"name not concordant: {why}",
            "phone_client_id": phone_client_id,
            "phone_match_count": 1,
        }

    return {
        "concordant": True,
        "reason": (
            "direct WA sender phone resolves to the same single routed client "
            "and document subject name matches"
        ),
        "phone_client_id": phone_client_id,
        "phone_match_count": 1,
    }


async def evaluate_nameid_concordance(
    conn: asyncpg.Connection,
    *,
    decision: str | None,
    client_id: int | None,
    sender_phone: str | None,
    extracted_name: str | None,
    certain_permit: bool = False,
) -> dict[str, Any]:
    """LEVA-3 gate: strong-id + document-subject-name concordance, no-phone sources only.

    Built for sources where the phone leg of LEVA 2 is structurally absent
    (Drive/Dropbox bulk, scans with no transport sender). Two independent
    signals are still required: the document's strong identifier resolves to
    exactly ONE client (decision==AUTO_ATTACH) AND the OCR-extracted subject
    name is that client's CRM name (``_name_conflict``, the same rule the
    direct-phone gate uses).

    A sender phone that resolves to ANY client makes this gate abstain:
    every present-phone verdict (agree / disagree / shared) belongs to LEVA 2,
    and name evidence must never overrule a phone signal. The one exception is a
    ``certain_permit`` sent by somebody else (``_another_senders_phone``). READ-ONLY.
    """
    if decision != "AUTO_ATTACH":
        return {"concordant": False, "reason": f"decision={decision} (not AUTO_ATTACH)"}
    if client_id is None:
        return {"concordant": False, "reason": "AUTO_ATTACH but routing.client_id unresolved"}

    phone_matches = await _match_sender_phone(conn, sender_phone)
    if phone_matches and not (
        certain_permit and _another_senders_phone(phone_matches, extracted_name)
    ):
        return {
            "concordant": False,
            "reason": (
                f"sender phone resolves to {len(phone_matches)} CRM client(s) — "
                "phone concordance (LEVA 2) owns this case; name evidence never overrules it"
            ),
        }

    client_name = await conn.fetchval(
        "SELECT full_name FROM clients WHERE id = $1 AND deleted_at IS NULL",
        client_id,
    )
    why = _name_conflict(extracted_name, client_name)
    if why:
        return {"concordant": False, "reason": f"name not concordant: {why}"}

    return {
        "concordant": True,
        "reason": (
            "no phone signal counts against it; strong-id resolves to a single "
            "client and document subject name matches"
        ),
    }


async def _lock_queue_row(conn: asyncpg.Connection, proposal_id: int) -> None:
    """The queue row first, then the proposal: the order of every script that locks both.

    Not ``FOR UPDATE``: a person's approval holds the proposal and then writes rows that point to
    the queue row, which that lock would stop.
    """
    await conn.execute(
        """
        SELECT 1 FROM intake_queue
        WHERE id = (SELECT queue_id FROM document_routing_proposal WHERE id = $1)
        FOR NO KEY UPDATE
        """,
        proposal_id,
    )


async def try_auto_attach(
    proposal: dict[str, Any] | asyncpg.Record,
    pool: asyncpg.Pool,
    *,
    sender_phone: str | None,
) -> dict[str, Any]:
    """Public LEVA-2 gate — see :func:`_try_auto_attach_inner` for the logic.

    The only added behavior: a strong-id advisory-lock wait exceeding its bound
    (round-5 F9) surfaces as a BENIGN skip instead of an exception — the value
    is contended by a concurrent TX, the proposal stays review_pending, and no
    worker retry attempt is burned on what is ordinary lock contention.
    """
    proposal_id = dict(proposal).get("id")
    try:
        return await _try_auto_attach_inner(proposal, pool, sender_phone=sender_phone)
    except client_enricher.StrongIdLockBusy:
        logger.info(
            "auto_attach.skip proposal=%s reason=strong-id advisory lock busy "
            "(bounded wait exceeded — will be re-evaluated later)",
            proposal_id,
        )
        return {
            "committed": False,
            "skipped": "strong_id_lock_busy",
            "proposal_id": proposal_id,
        }


async def _try_auto_attach_inner(
    proposal: dict[str, Any] | asyncpg.Record,
    pool: asyncpg.Pool,
    *,
    sender_phone: str | None,
) -> dict[str, Any]:
    """Attempt a double-concordant auto-attach for one review_pending proposal.

    Idempotent + safe-by-default. Returns a verdict dict; ``committed`` is True
    ONLY when a real CRM write happened. No-ops (returning committed=False with a
    reason) when: the killswitch is off, the writer flag is off, the gate fails,
    the proposal is no longer review_pending, or the plan is blocked by P0#3
    revalidation. NEVER raises on a benign skip — only a genuine DB/commit fault
    propagates (so the worker's retry/DLQ machinery sees it).
    """
    p = dict(proposal)
    proposal_id = p["id"]

    if not auto_attach_enabled():
        return {"committed": False, "skipped": "killswitch_off", "proposal_id": proposal_id}
    if not intake_writer.writer_enabled():
        # Auto-attach performs a REAL commit; without the writer flag it would be
        # a dry-run that never advances — pointless and confusing. Treat as off.
        return {"committed": False, "skipped": "writer_off", "proposal_id": proposal_id}

    async with pool.acquire() as conn:
        # Lock FIRST, evaluate from the PERSISTED row (same shape as LEVA-3): the
        # caller's payload may diverge from the surviving proposal (ON CONFLICT
        # rework can keep a row whose routing targets a different client than the
        # fresh in-memory resolution). Concordance proven against the payload but
        # committed against the row would attach the wrong client — so both the
        # gate inputs and the commit read the same locked truth (Codex 2026-07-19).
        async with conn.transaction():
            # Re-read FOR UPDATE so a human who claimed/approved it meanwhile wins
            # the race (we must NOT auto-commit a proposal already being handled).
            await _lock_queue_row(conn, proposal_id)
            locked = await conn.fetchrow(
                """
                SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                       p.entity_resolution, p.routing, p.commit_gate, q.stage_output
                FROM document_routing_proposal p
                JOIN intake_queue q ON q.id = p.queue_id
                WHERE p.id = $1
                FOR UPDATE OF p
                """,
                proposal_id,
            )
            if locked is None:
                return {"committed": False, "skipped": "not_found", "proposal_id": proposal_id}
            if locked["status"] != "review_pending":
                return {
                    "committed": False,
                    "skipped": "not_review_pending",
                    "status": locked["status"],
                    "proposal_id": proposal_id,
                }

            routing = intake_writer._as_dict(locked["routing"])
            entity_resolution = intake_writer._as_dict(locked["entity_resolution"])
            decision = entity_resolution.get("decision") or routing.get("decision")
            client_id = routing.get("client_id")

            divergence = _fresh_vs_locked_divergence(p, decision, client_id)
            if divergence:
                logger.info(
                    "auto_attach.skip proposal=%s reason=%s", proposal_id, divergence
                )
                return {
                    "committed": False,
                    "skipped": "stale_row_divergence",
                    "reason": divergence,
                    "proposal_id": proposal_id,
                }

            verdict = await evaluate_concordance(
                conn,
                decision=decision,
                client_id=client_id,
                sender_phone=sender_phone,
                extracted_name=_extracted_subject_name(locked["stage_output"]),
            )
            if not verdict["concordant"]:
                logger.info(
                    "auto_attach.skip proposal=%s reason=%s", proposal_id, verdict["reason"]
                )
                return {
                    "committed": False,
                    "skipped": "not_concordant",
                    "reason": verdict["reason"],
                    "proposal_id": proposal_id,
                }

            owned, own_reason = await _strong_id_still_owned(
                conn, entity_resolution, client_id
            )
            if not owned:
                logger.info(
                    "auto_attach.skip proposal=%s reason=%s", proposal_id, own_reason
                )
                return {
                    "committed": False,
                    "skipped": "strong_id_stale",
                    "reason": own_reason,
                    "proposal_id": proposal_id,
                }

            if await _same_type_on_profile(conn, client_id, routing.get("doc_type")):
                return {
                    "committed": False,
                    "skipped": "same_type_on_profile",
                    "proposal_id": proposal_id,
                }

            plan = await intake_writer.plan_commit(
                locked, conn, committed_by=AUTO_ATTACH_ACTOR
            )
            if plan.blocked:
                # P0#3 revalidation failed (e.g. client soft-deleted since routing).
                # Leave the proposal review_pending for a human; nothing written.
                logger.warning(
                    "auto_attach.blocked proposal=%s reasons=%s",
                    proposal_id, plan.block_reasons,
                )
                # execute_commit on a blocked plan writes only the forensic audit row.
                result = await intake_writer.execute_commit(plan, conn, dry_run=False)
                return {
                    "committed": False,
                    "skipped": "plan_blocked",
                    "block_reasons": plan.block_reasons,
                    "proposal_id": proposal_id,
                    "result": result.to_dict(),
                }

            result = await intake_writer.execute_commit(
                plan,
                conn,
                dry_run=False,
                advance_from="review_pending",
                advance_to=AUTO_ROUTED_STATUS,
            )

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool,
            queue_id=plan.queue_id,
            plan=plan,
            result=result,
        )
    logger.info(
        "auto_attach.%s proposal=%s client=%s doc=%s phone_client=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id, client_id, result.doc_id, verdict["phone_client_id"],
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "client_id": client_id,
        "doc_id": result.doc_id,
        "status": AUTO_ROUTED_STATUS if committed else None,
        "delivery": delivery or {"status": "not_committed"},
        "result": result.to_dict(),
    }


async def try_direct_phone_auto_attach(
    proposal: dict[str, Any] | asyncpg.Record,
    pool: asyncpg.Pool,
    *,
    sender_phone: str | None,
    source_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attempt opt-in auto-catalog for a direct WA phone-only LINK_CANDIDATE."""
    p = dict(proposal)
    proposal_id = p["id"]

    if not direct_phone_auto_attach_enabled():
        return {
            "committed": False,
            "skipped": "direct_phone_killswitch_off",
            "proposal_id": proposal_id,
        }
    if not intake_writer.writer_enabled():
        return {"committed": False, "skipped": "writer_off", "proposal_id": proposal_id}

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _lock_queue_row(conn, proposal_id)
            locked = await conn.fetchrow(
                """
                SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                       p.entity_resolution, p.routing, p.commit_gate,
                       q.sender_phone, q.source_context, q.stage_output
                FROM document_routing_proposal p
                JOIN intake_queue q ON q.id = p.queue_id
                WHERE p.id = $1
                FOR UPDATE OF p
                """,
                proposal_id,
            )
            if locked is None:
                return {"committed": False, "skipped": "not_found", "proposal_id": proposal_id}
            if locked["status"] != "review_pending":
                return {
                    "committed": False,
                    "skipped": "not_review_pending",
                    "status": locked["status"],
                    "proposal_id": proposal_id,
                }

            routing = intake_writer._as_dict(locked["routing"])
            entity_resolution = intake_writer._as_dict(locked["entity_resolution"])
            locked_context = intake_writer._as_dict(
                locked["source_context"] if source_context is None else source_context
            )
            verdict = await evaluate_direct_phone_concordance(
                conn,
                decision=entity_resolution.get("decision") or routing.get("decision"),
                client_id=routing.get("client_id"),
                doc_type=routing.get("doc_type"),
                sender_phone=sender_phone or locked["sender_phone"],
                source_context=locked_context,
                reason=entity_resolution.get("reason"),
                extracted_name=_extracted_subject_name(locked["stage_output"]),
            )
            if not verdict["concordant"]:
                logger.info(
                    "direct_phone_auto_attach.skip proposal=%s reason=%s",
                    proposal_id,
                    verdict["reason"],
                )
                return {
                    "committed": False,
                    "skipped": "not_concordant",
                    "reason": verdict["reason"],
                    "proposal_id": proposal_id,
                }

            if await _born_on_another_day(conn, routing["client_id"], locked["stage_output"]):
                return {
                    "committed": False,
                    "skipped": "birth_date_differs",
                    "proposal_id": proposal_id,
                }

            if await _same_type_on_profile(conn, routing["client_id"], routing.get("doc_type")):
                return {
                    "committed": False,
                    "skipped": "same_type_on_profile",
                    "proposal_id": proposal_id,
                }

            plan = await intake_writer.plan_commit(
                locked, conn, committed_by=DIRECT_PHONE_AUTO_ATTACH_ACTOR
            )
            if plan.blocked:
                logger.warning(
                    "direct_phone_auto_attach.blocked proposal=%s reasons=%s",
                    proposal_id,
                    plan.block_reasons,
                )
                result = await intake_writer.execute_commit(plan, conn, dry_run=False)
                return {
                    "committed": False,
                    "skipped": "plan_blocked",
                    "block_reasons": plan.block_reasons,
                    "proposal_id": proposal_id,
                    "result": result.to_dict(),
                }

            result = await intake_writer.execute_commit(
                plan,
                conn,
                dry_run=False,
                advance_from="review_pending",
                advance_to=AUTO_ROUTED_STATUS,
            )

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool,
            queue_id=plan.queue_id,
            plan=plan,
            result=result,
        )
    logger.info(
        "direct_phone_auto_attach.%s proposal=%s client=%s doc=%s phone_client=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id,
        routing.get("client_id"),
        result.doc_id,
        verdict["phone_client_id"],
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "client_id": routing.get("client_id"),
        "doc_id": result.doc_id,
        "status": AUTO_ROUTED_STATUS if committed else None,
        "delivery": delivery or {"status": "not_committed"},
        "result": result.to_dict(),
    }


async def try_nameid_auto_attach(
    proposal: dict[str, Any] | asyncpg.Record,
    pool: asyncpg.Pool,
) -> dict[str, Any]:
    """Public LEVA-3 gate — see :func:`_try_nameid_auto_attach_inner`.

    Same benign-skip contract as :func:`try_auto_attach` for a bounded
    advisory-lock wait (round-5 F9).
    """
    proposal_id = dict(proposal).get("id")
    try:
        return await _try_nameid_auto_attach_inner(proposal, pool)
    except client_enricher.StrongIdLockBusy:
        logger.info(
            "nameid_auto_attach.skip proposal=%s reason=strong-id advisory lock busy "
            "(bounded wait exceeded — will be re-evaluated later)",
            proposal_id,
        )
        return {
            "committed": False,
            "skipped": "strong_id_lock_busy",
            "proposal_id": proposal_id,
        }


async def _try_nameid_auto_attach_inner(
    proposal: dict[str, Any] | asyncpg.Record,
    pool: asyncpg.Pool,
) -> dict[str, Any]:
    """Attempt opt-in LEVA-3 auto-catalog for a no-phone AUTO_ATTACH proposal.

    Same idempotent, safe-by-default contract as :func:`try_auto_attach`:
    ``committed`` is True ONLY when a real CRM write happened; every benign
    skip returns a reason instead of raising; the FOR UPDATE re-read means a
    human (or LEVA 2) that handled the proposal meanwhile wins the race; a
    blocked plan writes only the forensic audit row and leaves the proposal
    in review. Commits are attributed to ``system:auto-nameid`` and remain
    reversible via the existing ``rollback_commit``.
    """
    p = dict(proposal)
    proposal_id = p["id"]

    if not nameid_auto_attach_enabled():
        return {
            "committed": False,
            "skipped": "nameid_killswitch_off",
            "proposal_id": proposal_id,
        }
    if not intake_writer.writer_enabled():
        return {"committed": False, "skipped": "writer_off", "proposal_id": proposal_id}

    async with pool.acquire() as conn:
        async with conn.transaction():
            await _lock_queue_row(conn, proposal_id)
            locked = await conn.fetchrow(
                """
                SELECT p.id, p.queue_id, p.doc_index, p.pipeline_version, p.status,
                       p.entity_resolution, p.routing, p.commit_gate,
                       q.sender_phone, q.stage_output, q.blob_path, q.blob_hash
                FROM document_routing_proposal p
                JOIN intake_queue q ON q.id = p.queue_id
                WHERE p.id = $1
                FOR UPDATE OF p
                """,
                proposal_id,
            )
            if locked is None:
                return {"committed": False, "skipped": "not_found", "proposal_id": proposal_id}
            if locked["status"] != "review_pending":
                return {
                    "committed": False,
                    "skipped": "not_review_pending",
                    "status": locked["status"],
                    "proposal_id": proposal_id,
                }

            routing = intake_writer._as_dict(locked["routing"])
            entity_resolution = intake_writer._as_dict(locked["entity_resolution"])
            locked_decision = entity_resolution.get("decision") or routing.get("decision")
            locked_client_id = routing.get("client_id")

            divergence = _fresh_vs_locked_divergence(p, locked_decision, locked_client_id)
            if divergence:
                logger.info(
                    "nameid_auto_attach.skip proposal=%s reason=%s", proposal_id, divergence
                )
                return {
                    "committed": False,
                    "skipped": "stale_row_divergence",
                    "reason": divergence,
                    "proposal_id": proposal_id,
                }

            permit = None
            if locked_client_id is not None:
                permit = await _certain_permit(
                    conn, locked_client_id, locked, routing, entity_resolution
                )
            verdict = await evaluate_nameid_concordance(
                conn,
                certain_permit=permit is not None,
                decision=locked_decision,
                client_id=locked_client_id,
                sender_phone=locked["sender_phone"],
                extracted_name=_extracted_subject_name(locked["stage_output"]),
            )
            if not verdict["concordant"]:
                logger.info(
                    "nameid_auto_attach.skip proposal=%s reason=%s",
                    proposal_id,
                    verdict["reason"],
                )
                return {
                    "committed": False,
                    "skipped": "not_concordant",
                    "reason": verdict["reason"],
                    "proposal_id": proposal_id,
                }

            owned, own_reason = await _strong_id_still_owned(
                conn, entity_resolution, locked_client_id
            )
            if not owned:
                logger.info(
                    "nameid_auto_attach.skip proposal=%s reason=%s", proposal_id, own_reason
                )
                return {
                    "committed": False,
                    "skipped": "strong_id_stale",
                    "reason": own_reason,
                    "proposal_id": proposal_id,
                }

            if await _same_type_on_profile(
                conn, locked_client_id, routing.get("doc_type"), permit
            ):
                return {
                    "committed": False,
                    "skipped": "same_type_on_profile",
                    "proposal_id": proposal_id,
                }

            # The routing proposes the client's newest open case: a certain permit, often an older
            # one, is not known to be its result, so it goes on the card with no case.
            plan = await intake_writer.plan_commit(
                locked,
                conn,
                committed_by=NAMEID_AUTO_ATTACH_ACTOR,
                practice_explicit=permit is not None,
            )
            if plan.blocked:
                logger.warning(
                    "nameid_auto_attach.blocked proposal=%s reasons=%s",
                    proposal_id,
                    plan.block_reasons,
                )
                result = await intake_writer.execute_commit(plan, conn, dry_run=False)
                return {
                    "committed": False,
                    "skipped": "plan_blocked",
                    "block_reasons": plan.block_reasons,
                    "proposal_id": proposal_id,
                    "result": result.to_dict(),
                }

            result = await intake_writer.execute_commit(
                plan,
                conn,
                dry_run=False,
                advance_from="review_pending",
                advance_to=AUTO_ROUTED_STATUS,
                # Kita reads such a permit itself and keeps the card's dates under its own rules.
                enrich=permit is None,
            )

    committed = result.outcome == "committed"
    delivery = None
    if committed:
        delivery = await intake_crm_delivery.deliver_committed_to_crm(
            pool=pool,
            queue_id=plan.queue_id,
            plan=plan,
            result=result,
        )
    logger.info(
        "nameid_auto_attach.%s proposal=%s client=%s doc=%s",
        "COMMITTED" if committed else result.outcome,
        proposal_id,
        routing.get("client_id"),
        result.doc_id,
    )
    return {
        "committed": committed,
        "outcome": result.outcome,
        "proposal_id": proposal_id,
        "client_id": routing.get("client_id"),
        "doc_id": result.doc_id,
        "status": AUTO_ROUTED_STATUS if committed else None,
        "delivery": delivery or {"status": "not_committed"},
        "result": result.to_dict(),
    }
