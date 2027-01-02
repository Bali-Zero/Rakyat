"""Document-intake entity-resolution + routing proposal (FASE 4).

Replaces the FASE-3 ``_route_stage_stub`` with REAL entity-resolution and a
routing proposal. **READ-ONLY w.r.t. the CRM**: this module reads
``clients`` / ``companies`` / ``client_company_links`` / ``practices`` to find
candidate matches for the extracted document, but the ONLY structured write it
performs is a single ``document_routing_proposal`` row (a *proposal* a human
approves in FASE-5). It NEVER INSERTs/UPDATEs clients, companies, practices or
documents — attaching the document to a client is FASE-5 (HITL + writer).

PII / Symbiosis Law 2: all matching runs against the LOCAL Postgres only. Zero
cloud, zero third-party endpoints.

Reuse (reuse-first discipline)
------------------------------
* ``backend.services.crm.client_core.validate_passport`` — passport-number normaliser
  (upper-case + format guard), reused so the document identifier is normalised
  the same way the CRM stores/validates it.
* The pg_trgm ``%`` / ``similarity()`` fuzzy-name + ambiguity-margin cascade is
  lifted from the proven ``services/wa_copilot/identity_resolver.py`` (same
  thresholds: apply >= 0.70, review band 0.40-0.70, ambiguity margin 0.15).

Why not splink
--------------
``splink`` (DuckDB probabilistic ER, cited in spec 05e as a reuse candidate) is
NOT installed and is not warranted here: the document identifiers we match on
(passport_no, npwp, nib, akta number) are quasi-unique keys — an *exact* lookup
resolves the AUTO_ATTACH case deterministically, and pg_trgm covers the residual
fuzzy-name case natively in-DB. Adding a DuckDB-backed ER engine would be a heavy
new dependency for zero marginal precision on this key-driven problem. If a future
FASE needs many-field probabilistic linkage (e.g. dedup across noisy CRM rows),
revisit splink then.

Decision matrix (C4)
--------------------
* ``AUTO_ATTACH``    — exactly one candidate via a STRONG identifier
  (passport / npwp / nib / akta number) → high confidence, no human needed.
  EXCEPTION (GATE-11): a person-strong match whose ``passport_number`` /
  ``kitas_number`` was written by the unverified identity-backfill batch
  (``clients.custom_fields.identity_backfill.<column>.verified == false``)
  degrades to ``LINK_CANDIDATE`` — an unconfirmed backfilled id must never
  trigger a confident auto-attach on its own (error-contagion / MDM anti-
  cascade, 2026-07-18).
* ``LINK_CANDIDATE`` — a single probable match via the sender-phone signal
  (m225, conf ~0.90 — phones can be shared by spouse/agent so never auto) or
  via fuzzy name only (no strong identifier) → human confirmation recommended.
* ``AMBIGUOUS``      — >= 2 plausible candidates (homonyms!), a strong-identifier
  collision, OR a sender-phone match whose OCR subject name DISAGREES with the
  matched client (sender ≠ subject: the phone matched the FORWARDER, not the
  document holder — reason carries ``sender_subject_mismatch: true``) → human
  review mandatory, never one-click attach.
* ``NO_MATCH``       — no candidate at all → potential new client, human review.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from typing import Any

import asyncpg

from backend.services.intake.enqueue import PIPELINE_VERSION
from backend.services.intake.kitas_holder import PERMIT_DOC_TYPES
from backend.services.intake.own_invoice import own_invoice_number

logger = logging.getLogger("zantara.intake.routing")

# SSOT: the pipeline version is defined ONCE in enqueue.PIPELINE_VERSION and
# imported everywhere. Historically routing defined its own "v1" while enqueue
# used "intake-v1" — a silent drift that made routing_key
# (= sha256(queue_id|doc_index|pipeline_version)) diverge between the row that
# was enqueued and the route stage that should match it. A re-process that
# bumped the version on the queue row but left a reader on the old constant
# produced orphaned/duplicate proposals. Keep this an ALIAS, never a literal.
PIPELINE_VERSION_DEFAULT = PIPELINE_VERSION

# Pipeline tags whose reroutes must NEVER auto-attach. Checked at the single
# gate chokepoint in ``_try_auto_attach_after_route``.
#   * ``v2.3-drive-autocreate`` — drive contact auto-create batches: the cards
#     are minted FROM these docs, so gate "corroboration" against them would be
#     circular (design gate 2026-07-19 R3-6).
#   * ``recovery-v1`` — the client-document-recovery producer: its commit is an
#     explicit producer step taken only for rows that pass the producer's own
#     strong-id gate, never an engine decision.
AUTO_ATTACH_SUPPRESSED_PIPELINE_VERSIONS = frozenset({"v2.3-drive-autocreate", "recovery-v1"})


def _pipeline_version_suppressed(pv: str) -> bool:
    """True for a suppressed tag, exact OR batch-qualified (``tag:batch``).

    The autocreate program stamps ``v2.3-drive-autocreate:<batch_id>`` so a
    reroute generation is attributable to ONE batch (gate R10-2: a global
    tag made two invocations indistinguishable to the rollback CAS). The
    ``:`` separator is required — ``v2.3-drive-autocreate-other`` is NOT
    suppressed (guard family #3: exact-or-separator, never bare prefix).
    """
    return any(pv == p or pv.startswith(p + ":") for p in AUTO_ATTACH_SUPPRESSED_PIPELINE_VERSIONS)


# --- Decision-matrix C4 outcomes ---
DECISION_AUTO_ATTACH = "AUTO_ATTACH"
DECISION_LINK_CANDIDATE = "LINK_CANDIDATE"
DECISION_AMBIGUOUS = "AMBIGUOUS"
DECISION_NO_MATCH = "NO_MATCH"

# --- Thresholds (mirror wa_copilot/identity_resolver) ---
FUZZY_APPLY_THRESHOLD = 0.70  # sim >= this on a SINGLE name match → LINK_CANDIDATE
FUZZY_REVIEW_LOW = 0.40  # below this → ignore the fuzzy candidate entirely
AMBIGUITY_MARGIN = 0.15  # top1 - top2 < margin → AMBIGUOUS (homonyms)

# Confidence assigned to a strong-identifier exact match.
CONF_STRONG_EXACT = 0.99

# --- LEVA 1: noise pre-filter → quarantine ---------------------------------- #
# A proposal is NOISE (→ status 'quarantine', parked out of the review feed) when
# the document classified as 'unknown' AND OCR produced effectively no legible
# text: nothing classified it AND nothing is readable. This is the empty-OCR
# class that poisoned 782 review_pending rows in the 2026-06-12 backlog run —
# screenshots, blurred photos, stickers, illegible scans. CONSERVATIVE by design:
# an 'unknown' doc that DOES carry text (a real document the classifier merely
# failed to type) stays in normal review — only the genuinely-empty noise is
# parked. Quarantine is consultable and recoverable (never deleted).
#
# Minimum total OCR chars (across all pages) below which an 'unknown' doc is
# noise. 20 mirrors classify._normalize_ocr_text's own legibility floor (a page
# transcript shorter than 20 chars is treated as empty there too).
QUARANTINE_MIN_OCR_CHARS = 20


# Kill-switch: quarantine is ON by default for empty-OCR unknown noise. Set
# INTAKE_QUARANTINE_ENABLED=0/false/no/off (or empty) to disable parking and
# send every proposal to review_pending exactly as before. Read at call time so
# tests/ops can toggle it.
def quarantine_enabled() -> bool:
    """True unless INTAKE_QUARANTINE_ENABLED is explicitly falsy."""
    raw = os.environ.get("INTAKE_QUARANTINE_ENABLED")
    if raw is None:
        return True
    return raw.strip().lower() not in {"", "0", "false", "no", "off"}


def _ocr_char_count(classify_out: dict[str, Any]) -> int:
    """Total legible OCR chars across all pages recorded by the classify stage.

    Reads ``classify.ocr_text_per_page`` (list of ``{"text": str, ...}``) — the
    verbatim transcript the OCR stage stored. Whitespace-only text counts as 0.
    """
    pages = classify_out.get("ocr_text_per_page") or []
    total = 0
    for p in pages:
        if isinstance(p, dict):
            text = p.get("text") or ""
            total += len((text if isinstance(text, str) else "").strip())
    return total


def is_noise_proposal(doc_type: str, classify_out: dict[str, Any]) -> bool:
    """LEVA-1 noise verdict: unknown doc-type AND no legible OCR text.

    Pure function of the classify output (no DB, no re-OCR). Returns True only
    when BOTH hold — an unknown-but-legible document is NOT noise (it may be a
    real doc the classifier failed to type) and must stay in human review.
    """
    if doc_type != "unknown":
        return False
    return _ocr_char_count(classify_out) < QUARANTINE_MIN_OCR_CHARS


# --- LEVA 3: dedup wall — already-on-profile pre-filter ---------------------- #
# The very same file, already filed on the client it is matched to, is a RE-ARRIVAL: it
# must NOT re-enter the /review queue for a human to catalog again. It is born 'duplicate'
# (out of the feed, consultable for audit). This is the wall Zero asked for: "quando
# approviamo non deve arrivare in pending se è già matchato col profilo e i docs su kita".
# Another file of the same type may be a renewed passport, the next permit, the ticket of
# another trip: it stays in the queue, where somebody can see it.
#
# Scoped to TYPED docs only (doc_type != 'unknown'): an unknown doc has no type
# to dedup against, and noise is already handled by LEVA 1.
#
# Kill-switch (default OFF): INTAKE_DEDUP_WALL_ENABLED. Read at call time.
def dedup_wall_enabled() -> bool:
    """True only if INTAKE_DEDUP_WALL_ENABLED is explicitly truthy (default OFF)."""
    return os.environ.get("INTAKE_DEDUP_WALL_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


# The reader and the CRM name these in different ways: a "kitas" a person files becomes "itas".
# The last two are different papers that the CRM keeps under one code, so a card cannot tell them.
_ONE_TYPE = (
    ("itas", "kitas", "kitas_card"),
    ("itap", "kitap"),
    ("e_visa", "evisa", "visa", "visa_kunjungan", "voa"),
    ("birth_cert", "birth_certificate"),
    ("marriage_cert", "marriage_certificate"),
    ("payment_receipt", "receipt"),
    ("nib", "oss", "oss_certificate"),
    ("npwp", "npwp_company"),
    ("health_cert", "medical_insurance"),
    ("akta_pendirian", "profil_perseroan"),
)


def names_of_type(doc_type: str) -> list[str]:
    """Every name under which a document of this type can be on a card."""
    doc_type = doc_type.strip().lower()
    return list(next((names for names in _ONE_TYPE if doc_type in names), (doc_type,)))


async def client_already_has_doc_type(
    conn: asyncpg.Connection, client_id: int | None, doc_type: str
) -> bool:
    """True if ``client_id`` already carries a ``documents`` row of ``doc_type``
    (already filed on their kita profile).

    Another document of the same type may be the one on file (a fresh photo) or not
    (a renewed passport, or the passport of the client's child). Only a person can tell, so
    the auto-attach gates leave it alone.
    Returns False for an unresolved client or an unknown type (nothing to compare).

    NB: the ``documents`` table has NO ``deleted_at`` column (hard-delete only,
    verified 2026-06-21) — do not add a soft-delete filter here.
    """
    if client_id is None or not doc_type or doc_type == "unknown":
        return False
    row = await conn.fetchrow(
        """
        SELECT 1
        FROM documents
        WHERE client_id = $1
          AND document_type = ANY($2::text[])
        LIMIT 1
        """,
        client_id,
        names_of_type(doc_type),
    )
    return row is not None


async def client_already_has_blob(
    conn: asyncpg.Connection,
    client_id: int | None,
    doc_type: str,
    blob_hash: str | None,
) -> bool:
    """True if ``client_id`` already carries a ``documents`` row of ``doc_type``
    that was filed from the very same blob (sha256 of the file's bytes).

    The link is documents.intake_proposal_id -> document_routing_proposal.queue_id
    -> intake_queue.blob_hash: a document the intake committed remembers which
    queue row, hence which bytes, it came from. A document filed any other way
    (staff upload, import, pre-intake) has no such link and is never a match:
    identity cannot be proven, so the row is kept for review.

    NB: ``documents.content_hash`` is not used (the intake book on Pro has no such
    column) and neither is ``deleted_at`` (same book: none), like the type-level
    predicate above. Returns False for an unresolved client, an unknown type or a
    missing hash (nothing to compare).
    """
    if client_id is None or not doc_type or doc_type == "unknown" or not blob_hash:
        return False
    row = await conn.fetchrow(
        """
        SELECT 1
        FROM documents d
        JOIN document_routing_proposal p ON p.id = d.intake_proposal_id
        JOIN intake_queue q ON q.id = p.queue_id
        WHERE d.client_id = $1
          AND d.document_type = ANY($2::text[])
          AND q.blob_hash = $3
        LIMIT 1
        """,
        client_id,
        names_of_type(doc_type),
        blob_hash,
    )
    return row is not None


# Sender-phone exact match (m225). High confidence but NEVER auto-attach: a
# phone can be shared by spouse/agent — the sender is not always the subject.
CONF_PHONE_MATCH = 0.90
# ``reason["sender_phone"]`` when the sender is a team number: the phone was
# not looked up (a forward never names the subject). The number is not stored.
SENDER_PHONE_INTERNAL_IGNORED = "internal_number_ignored"
# Boost applied when sender phone AND fuzzy name agree on the same client.
PHONE_NAME_AGREE_BOOST = 0.05

# Sender != subject guard (forwarder vs document holder).
# When the sender-phone matches a CRM client but the OCR-extracted SUBJECT name
# disagrees with that client, the match is driven by WHO FORWARDED the document,
# not WHOSE document it is (a Bali Zero agent/staffer forwarding a client doc).
# Such a candidate must NOT be presented as a confident one-click LINK_CANDIDATE.
#
# Calibration (live proposals, 2026-06-17):
#   * 12927 Client A  — phone 0.90, fuzzy name sim 0.6154, SAME client id
#       (sender IS the subject, just OCR noise) → must stay LINK_CANDIDATE.
#   * 12693 Client B / 12682 Client C / 16251 Client D —
#       phone 0.90 but the OCR subject name does NOT resolve to the phone client
#       (no corroborating fuzzy candidate ≥ this floor) → flagged & downgraded.
# The trigger is genuine name DISAGREEMENT (different person / no corroboration
# despite a name being present), NEVER merely "name_sim < 1.0": same-client trgm
# agreement at 0.62 passes, a different-person name is flagged.
SENDER_SUBJECT_AGREE_MIN_SIM = 0.45

# Folder-name match (m227). Drive-intake blobs arrive under a per-client folder
# (Dropbox-Intake/<Client Name>/...): the transport layer knows WHICH FOLDER the
# blob came from, like the phone knows who sent it. Human-typed and shared-folder
# prone → slightly below the phone signal and NEVER auto-attach alone.
CONF_FOLDER_MATCH = 0.85

# Doc-types whose subject is a PERSON (match against ``clients``) vs a COMPANY
# (match against ``companies``). canonical_doc_type() upstream already maps
# aliases (paspor->passport, akta->akta_pendirian, ...).
_PERSON_DOC_TYPES = frozenset(
    {
        "passport",
        "npwp",
        "kitas",
        "itk",
        "itas",
        "itap",
        "ktp",
        "visa",
        "family_card",
        "birth_certificate",
        "marriage_certificate",
    }
)
_COMPANY_DOC_TYPES = frozenset({"nib", "akta_pendirian", "profil_perseroan", "sk_kemenkumham"})

# NB: a bare "npwp" doc can be a PERSON npwp or a COMPANY npwp. We try the company
# match first when the npwp resolves a company row, else fall back to person.


# ---------------------------------------------------------------------------
# Field-value extraction helpers (read the FASE-3 extract payload)
# ---------------------------------------------------------------------------


def _field_value(fields: dict[str, Any], name: str) -> Any:
    """Pull a scalar value out of the FASE-3 ``fields`` map.

    extract.py stores each field as ``{"value": v, "confidence": c,
    "source_page": p}``; older/looser payloads may store a bare scalar. A
    ``null``/empty value returns ``None``.
    """
    raw = fields.get(name)
    if isinstance(raw, dict):
        val = raw.get("value")
    else:
        val = raw
    if val is None:
        return None
    if isinstance(val, str) and not val.strip():
        return None
    return val


def _normalize_id(value: Any) -> str | None:
    """Normalise a quasi-unique identifier for exact comparison.

    Strips spaces / dots / dashes (NPWP is often written ``01.234.567.8-901.000``;
    NIB may carry spaces) and upper-cases. Returns None for empties.
    """
    if value is None:
        return None
    s = re.sub(r"[\s.\-/]", "", str(value)).upper()
    return s or None


def _normalize_passport(value):
    """Normalise a passport number: strip separators + upper-case.

    Mirrors backend.services.crm.client_core ClientValidator.validate_passport
    (which upper-cases and guards [A-Z0-9]); we additionally strip separators so a
    document value like "X 123456" matches a stored "X123456".
    """
    norm = _normalize_id(value)
    if not norm:
        return None
    return norm


def _digits_only(value: Any) -> str | None:
    """Digits-only projection (for NPWP/NIB numeric comparison)."""
    if value is None:
        return None
    d = re.sub(r"\D", "", str(value))
    return d or None


def _ascii_digits(value: Any) -> str | None:
    """ASCII-only digit projection — the exact mirror of SQL ``[^0-9]``.

    Python's ``\\d``/``\\D`` are Unicode-aware (Arabic-Indic, full-width and
    Devanagari digits survive :func:`_digits_only`), while Postgres ``\\d`` is
    locale-dependent — comparing the two classes is an environment-dependent
    mismatch. Strong-id npwp matching uses THIS projection on both sides.
    """
    if value is None:
        return None
    d = re.sub(r"[^0-9]", "", str(value))
    return d or None


def _looks_like_company_name(value: str) -> bool:
    """True for common Indonesian company/entity prefixes."""
    normalized = re.sub(r"\s+", " ", value.strip().upper())
    return normalized.startswith(("PT ", "CV ", "UD ", "YAYASAN ", "PT."))


def normalize_sender_phone(value: Any) -> str | None:
    """Normalise a sender phone for ``clients.phone_normalized`` matching.

    Digits-only (strips spaces / ``+`` / separators), Indonesian leading ``0``
    → ``62``, bare ``8…`` → ``62…``, <8 digits rejected. The algorithm MIRRORS
    ``backend.services.crm.client_core.normalize_phone_e164`` (minus the ``+``
    prefix, dropped so callers can probe BOTH ``phone_normalized`` storage
    variants — same dual-form lookup as wa_copilot/identity_resolver).

    Deliberately INLINED, not imported: the client_core import chain pulls
    ``backend.app.core.config.Settings()`` (requires JWT_SECRET_KEY/API_KEYS
    env), which would crash the sovereign-local intake worker at import time.
    Keep in sync with client_core if the E.164 rules ever change.
    """
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) < 8:
        return None
    if digits.startswith("0"):
        digits = "62" + digits[1:]
    elif digits.startswith("8"):
        digits = "62" + digits
    return digits


# ---------------------------------------------------------------------------
# Entity resolution
# ---------------------------------------------------------------------------


async def _match_person_strong(
    conn: asyncpg.Connection, extracted: dict[str, Any]
) -> list[dict[str, Any]]:
    """Strong-identifier match against ``clients`` (passport / kitas / npwp)."""
    candidates: list[dict[str, Any]] = []

    passport = _field_value(extracted, "passport_no") or _field_value(extracted, "passport_number")
    if passport:
        # Normalise the same way the CRM ClientValidator.validate_passport does
        # (upper-case + [A-Z0-9] guard), plus strip separators for robust match.
        norm = _normalize_passport(passport)
        if norm:
            rows = await conn.fetch(
                """
                SELECT id, full_name,
                       coalesce(
                           (custom_fields#>>'{identity_backfill,passport_number,verified}')::boolean,
                           true
                       ) AS id_verified
                FROM clients
                WHERE deleted_at IS NULL
                  AND UPPER(REGEXP_REPLACE(passport_number, '[\\s.\\-/]', '', 'g')) = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "clients",
                        "id": r["id"],
                        "name": r["full_name"],
                        "method": "passport_number",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                        "id_verified": r["id_verified"],
                    }
                )

    kitas = (
        _field_value(extracted, "kitas_no")
        or _field_value(extracted, "kitas_number")
        or _field_value(extracted, "itap_no")
        or _field_value(extracted, "itk_no")
        or _field_value(extracted, "stay_permit_no")
    )
    if kitas:
        norm = _normalize_id(kitas)
        if norm:
            rows = await conn.fetch(
                """
                SELECT id, full_name,
                       coalesce(
                           (custom_fields#>>'{identity_backfill,kitas_number,verified}')::boolean,
                           true
                       ) AS id_verified
                FROM clients
                WHERE deleted_at IS NULL
                  AND UPPER(REGEXP_REPLACE(kitas_number, '[\\s.\\-/]', '', 'g')) = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "clients",
                        "id": r["id"],
                        "name": r["full_name"],
                        "method": "kitas_number",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                        "id_verified": r["id_verified"],
                    }
                )

    npwp = _field_value(extracted, "npwp_number") or _field_value(extracted, "npwp")
    if npwp:
        norm = _ascii_digits(npwp)
        # NPWP is EXACTLY 15 (legacy) or 16 (post-2024 NIK-format) digits.
        # Shorter = partial OCR read; longer = concatenated/garbled OCR —
        # either way an "exact" match on malformed digits is a false strong-id
        # (malformed CRM data can mirror malformed OCR).
        if norm and len(norm) in (15, 16):
            rows = await conn.fetch(
                """
                SELECT id, full_name
                FROM clients
                WHERE deleted_at IS NULL
                  AND npwp IS NOT NULL
                  AND REGEXP_REPLACE(npwp, '[^0-9]', '', 'g') = $1
                ORDER BY id
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "clients",
                        "id": r["id"],
                        "name": r["full_name"],
                        "method": "npwp",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                    }
                )

    return candidates


async def _match_company_strong(
    conn: asyncpg.Connection, extracted: dict[str, Any]
) -> list[dict[str, Any]]:
    """Strong-identifier match against ``companies`` (nib / npwp_company / akta no)."""
    candidates: list[dict[str, Any]] = []

    nib = _field_value(extracted, "nib_number") or _field_value(extracted, "nib")
    if nib:
        norm = _digits_only(nib)
        if norm:
            rows = await conn.fetch(
                """
                SELECT id, company_name
                FROM companies
                WHERE REGEXP_REPLACE(nib, '\\D', '', 'g') = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "companies",
                        "id": r["id"],
                        "name": r["company_name"],
                        "method": "nib",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                    }
                )

    npwp = _field_value(extracted, "npwp_number") or _field_value(extracted, "npwp")
    if npwp:
        norm = _ascii_digits(npwp)
        # Same exact-length gate as the person side (m248): NPWP is 15 or 16
        # digits, period. 14 live companies carry an 11-14-digit npwp_company —
        # a partial OCR fragment exact-matching one of those would become a
        # unique CONF_STRONG_EXACT candidate and, with the decision matrix
        # being method-agnostic, an AUTO_ATTACH.
        if norm and len(norm) in (15, 16):
            rows = await conn.fetch(
                """
                SELECT id, company_name
                FROM companies
                WHERE REGEXP_REPLACE(npwp_company, '[^0-9]', '', 'g') = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "companies",
                        "id": r["id"],
                        "name": r["company_name"],
                        "method": "npwp_company",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                    }
                )

    akta = _field_value(extracted, "akta_pendirian_no")
    if akta:
        norm = _normalize_id(akta)
        if norm:
            rows = await conn.fetch(
                """
                SELECT id, company_name
                FROM companies
                WHERE UPPER(REGEXP_REPLACE(akta_pendirian_no, '[\\s.\\-/]', '', 'g')) = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "companies",
                        "id": r["id"],
                        "name": r["company_name"],
                        "method": "akta_pendirian_no",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                    }
                )

    sk_number = (
        _field_value(extracted, "sk_number")
        or _field_value(extracted, "sk_menhumkam_no")
        or _field_value(extracted, "sk_menkumham_no")
    )
    if sk_number:
        norm = _normalize_id(sk_number)
        if norm:
            rows = await conn.fetch(
                """
                SELECT id, company_name
                FROM companies
                WHERE UPPER(REGEXP_REPLACE(sk_menhumkam_no, '[\\s.\\-/]', '', 'g')) = $1
                """,
                norm,
            )
            for r in rows:
                candidates.append(
                    {
                        "table": "companies",
                        "id": r["id"],
                        "name": r["company_name"],
                        "method": "sk_menhumkam_no",
                        "score": CONF_STRONG_EXACT,
                        "matched_value": norm,
                    }
                )

    return candidates


async def _match_sender_phone(
    conn: asyncpg.Connection, sender_phone: str | None
) -> list[dict[str, Any]]:
    """Exact match of the transport-layer sender phone against ``clients``.

    Matches ``clients.phone_normalized`` in both storage variants (with and
    without the leading ``+`` — same dual lookup as wa_copilot's
    identity_resolver). LIMIT 3: one row is the signal; >1 row means the phone
    is shared (spouse/agent/office line) and the decision matrix degrades it to
    AMBIGUOUS rather than guessing.
    """
    norm = normalize_sender_phone(sender_phone)
    if not norm:
        return []
    rows = await conn.fetch(
        """
        SELECT id, full_name
        FROM clients
        WHERE deleted_at IS NULL
          AND phone_normalized IN ($1, $2)
        ORDER BY id
        LIMIT 3
        """,
        norm,
        "+" + norm,
    )
    return [
        {
            "table": "clients",
            "id": r["id"],
            "name": r["full_name"],
            "method": "sender_phone",
            "score": CONF_PHONE_MATCH,
            "matched_value": norm,
            "basis": "phone",
        }
        for r in rows
    ]


# Cap the folder segments probed per document — bounds the 2×N fuzzy round-trips
# (a Drive path can nest arbitrarily; the client folder is always in the top few).
_MAX_FOLDER_SEGMENTS = 8


def _clean_one_segment(seg: str) -> str | None:
    """Strip human folder decorations from ONE path segment → a matchable name.

    Real Dropbox/Drive folders carry decorations — ``###PERPANJANGAN KITAS
    JOHN DOE###``, ``@arsip Cetak (2027)`` — so drop non-name punctuation and
    parenthetical suffixes, collapse whitespace, reject <3 chars or alpha-less.
    """
    seg = re.sub(r"\([^)]*\)", " ", seg)  # drop parenthetical suffixes
    seg = re.sub(r"[#@_*\[\]{}!]+", " ", seg)  # drop decoration characters
    seg = re.sub(r"\s+", " ", seg).strip()
    # reject <3 chars or alpha-less — Unicode-aware so Cyrillic/Arabic/CJK client
    # names (Russian/Ukrainian clients) are NOT dropped as "alpha-less".
    if len(seg) < 3 or not any(ch.isalpha() for ch in seg):
        return None
    return seg


def _clean_folder_segment(value: Any) -> str | None:
    """Normalise the FIRST path segment of ``source_path`` into a name to match.

    Kept for the Dropbox layout (client folder at the root) and as the single-
    segment helper; Drive's deeper hierarchy is handled by :func:`_folder_segments`.
    """
    if value is None:
        return None
    return _clean_one_segment(str(value).split("/", 1)[0])


def _folder_segments(value: Any) -> list[str]:
    """ALL matchable name-segments of ``source_path`` (folders + filename stem).

    m227 originally inspected only ``source_path.split('/')[0]`` — correct for the
    Dropbox layout where the root IS the client folder, but WRONG for Drive, whose
    roots are staff/category folders (``PEMEGANG KITAS``, ``EXTEND VISA``) and whose
    client folder lives DEEPER. That single-segment blind spot is why ~24k Drive
    docs land 0-candidate despite the folder signal existing. Scanning every segment
    fixes both layouts: the client folder is matched at whatever depth it sits, and
    non-client segments (categories, ``scan``/``kitas``) simply fall below
    FUZZY_APPLY_THRESHOLD. The leaf's file extension is stripped; dedup is
    case-insensitive and order-preserving (shallow→deep).
    """
    if value is None:
        return []
    parts = str(value).split("/")
    if parts:  # strip the file extension on the leaf segment only
        parts[-1] = re.sub(r"\.[A-Za-z0-9]{1,7}$", "", parts[-1])
    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        cleaned = _clean_one_segment(part)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
        if len(out) >= _MAX_FOLDER_SEGMENTS:  # cap the fuzzy round-trips per doc
            break
    return out


async def _match_folder_name(
    conn: asyncpg.Connection, source_path: str | None
) -> list[dict[str, Any]]:
    """Folder-name match (m227): EVERY ``source_path`` segment vs CRM names.

    Fuzzy (pg_trgm) against ``clients.full_name`` AND ``companies.company_name`` for
    each folder segment (m227 fix 2026-07-18: was root-segment-only, blind to Drive's
    deep hierarchy). Only a similarity >= FUZZY_APPLY_THRESHOLD counts as a transport
    hint (a weak folder sim is noise).

    Two-level disambiguation (the AMBIGUITY_MARGIN is a WITHIN-segment tool — scores
    from different segments are not comparable): (1) each segment resolves to ONE
    winner, unless its own top-2 are DISTINCT clients within the margin (a homonym
    folder) → both kept; (2) winners are unioned and deduped by (table, id) keeping the
    best score. If the union names ONE distinct entity → a single CONF_FOLDER_MATCH
    LINK_CANDIDATE; if it names ≥2 DISTINCT entities (homonyms, OR two different client
    folders in one path) → the top-2 are returned so the decision matrix degrades to
    AMBIGUOUS rather than silently picking the higher-scoring segment. Favouring
    AMBIGUOUS (human disambiguates) over a confident single pick is the safe direction
    for a NEVER-auto signal (2026-05-17 identity-hallucination scar; a wrong attach is
    worse than an unattached doc).
    """
    segments = _folder_segments(source_path)
    if not segments:
        return []

    # (1) per-segment winners — the margin disambiguates homonyms WITHIN a segment.
    seg_winners: list[dict[str, Any]] = []
    for name in segments:
        merged = await _match_fuzzy_name(conn, "clients", "full_name", name)
        merged += await _match_fuzzy_name(conn, "companies", "company_name", name)
        usable = [c for c in merged if c["score"] >= FUZZY_APPLY_THRESHOLD]
        if not usable:
            continue
        usable.sort(key=lambda c: c["score"], reverse=True)
        winners = [usable[0]]
        # a homonym folder: two DISTINCT entities matched within the margin → keep both.
        if (
            len(usable) >= 2
            and (usable[1]["table"], usable[1]["id"]) != (usable[0]["table"], usable[0]["id"])
            and usable[0]["score"] - usable[1]["score"] < AMBIGUITY_MARGIN
        ):
            winners.append(usable[1])
        for w in winners:
            ww = dict(w)
            ww["matched_value"] = name
            seg_winners.append(ww)

    # (2) union across segments, dedup by entity keeping the best-scoring segment.
    best: dict[tuple[str, Any], dict[str, Any]] = {}
    for c in seg_winners:
        key = (c["table"], c["id"])
        if key not in best or c["score"] > best[key]["score"]:
            best[key] = c
    if not best:
        return []

    ranked = sorted(best.values(), key=lambda c: c["score"], reverse=True)

    def _as_hint(c: dict[str, Any]) -> dict[str, Any]:
        return {
            "table": c["table"],
            "id": c["id"],
            "name": c["name"],
            "method": "folder_name",
            "score": CONF_FOLDER_MATCH,
            "matched_value": c["matched_value"],
            "basis": "folder",
            "folder_sim": c["score"],
        }

    # ≥2 DISTINCT entities anywhere in the path → AMBIGUOUS (never guess); else single.
    if len(ranked) >= 2:
        return [_as_hint(ranked[0]), _as_hint(ranked[1])]
    return [_as_hint(ranked[0])]


async def _match_fuzzy_name(
    conn: asyncpg.Connection, table: str, name_col: str, name: str
) -> list[dict[str, Any]]:
    """pg_trgm fuzzy match on a name column. Returns top-2 with similarity.

    Reuses the wa_copilot/identity_resolver trgm pattern (``%`` operator + LIMIT 2
    so the caller can apply the ambiguity margin). A deleted client is never a
    candidate: two of them would take both places and hide the live card.
    """
    if not name or len(name.strip()) < 3:
        return []
    live = "AND deleted_at IS NULL" if table == "clients" else ""
    rows = await conn.fetch(
        f"""
        SELECT id, {name_col} AS name, similarity({name_col}, $1) AS sim
        FROM {table}
        WHERE {name_col} %% $1 {live}
        ORDER BY sim DESC
        LIMIT 2
        """.replace("%%", "%"),
        name.strip(),
    )
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "table": table,
                "id": r["id"],
                "name": r["name"],
                "method": f"fuzzy_{name_col}",
                "score": round(float(r["sim"]), 4),
                "matched_value": name.strip(),
            }
        )
    return out


def _classify_decision(
    strong: list[dict[str, Any]],
    fuzzy: list[dict[str, Any]],
    phone: list[dict[str, Any]] | None = None,
    subject_name: str | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Apply the C4 decision matrix to strong + transport-hint + fuzzy lists.

    ``phone`` carries the transport-layer hint candidates — sender-phone (m225)
    or folder-name (m227); each candidate self-describes via its ``basis`` key.
    Precedence: strong document identifiers > transport hint > fuzzy name. The
    hint NEVER yields AUTO_ATTACH on its own (a phone can be shared by
    spouse/agent; a folder can hold a family's documents): alone it is a
    LINK_CANDIDATE; agreeing with the top fuzzy name it is a boosted
    LINK_CANDIDATE; disagreeing, BOTH are surfaced for review; matching >1 row
    it degrades to AMBIGUOUS.

    ``subject_name`` is the OCR-extracted SUBJECT name (person or company) of the
    document, when present. It lets the matrix tell apart two phone-only cases
    that otherwise look identical: (a) the doc carries NO subject name → the
    phone is the only signal, keep the conservative LINK_CANDIDATE; (b) the doc
    DOES carry a subject name but it does NOT corroborate the phone-matched
    client → the phone matched WHO FORWARDED the doc, not whose doc it is
    (sender ≠ subject). Case (b) is flagged ``sender_subject_mismatch`` and
    downgraded to AMBIGUOUS so a human must confirm — never one-click attach.

    Returns ``(decision, candidates, reason)``.
    """
    phone = list(phone or [])
    hint_label = "folder name" if phone and phone[0].get("basis") == "folder" else "sender phone"
    hint_score_key = "folder_score" if hint_label == "folder name" else "phone_score"
    # How to phrase the sender != subject downgrade: a phone names a FORWARDER,
    # a folder names a CARRIER context — both are "who delivered it", not "whose".
    hint_role = "the folder" if hint_label == "folder name" else "the FORWARDER"

    # De-dup strong candidates by (table, id).
    seen: set[tuple[str, int]] = set()
    uniq_strong: list[dict[str, Any]] = []
    for c in strong:
        key = (c["table"], c["id"])
        if key not in seen:
            seen.add(key)
            uniq_strong.append(c)

    # 1) Strong identifier(s) present — the phone signal is IGNORED here: the
    #    document identifier describes the SUBJECT, the phone only the SENDER.
    if uniq_strong:
        if len(uniq_strong) == 1:
            only = uniq_strong[0]
            # GATE-11 (error contagion / MDM anti-cascade, 2026-07-18): an id
            # written by the unverified identity-backfill batch must NOT be
            # able to trigger a confident one-click attach on its own — a
            # wrong fill would otherwise cascade into a wrong attach. `.get`
            # with a True default keeps company-strong candidates and any
            # pre-GATE-11 caller (no "id_verified" key at all) on today's
            # AUTO_ATTACH behavior; only an EXPLICIT False (backfilled,
            # unconfirmed) downgrades to human confirm.
            if only.get("id_verified", True) is False:
                return (
                    DECISION_LINK_CANDIDATE,
                    uniq_strong,
                    {
                        "reason": (
                            "single strong-identifier match on a backfilled-unverified "
                            "id — human confirm required (GATE-11)"
                        ),
                        "method": only["method"],
                        "backfilled_unverified": True,
                    },
                )
            return (
                DECISION_AUTO_ATTACH,
                uniq_strong,
                {
                    "reason": "single strong-identifier match",
                    "method": only["method"],
                },
            )
        # >1 distinct row sharing the same strong identifier = data collision.
        return (
            DECISION_AMBIGUOUS,
            uniq_strong,
            {
                "reason": f"{len(uniq_strong)} rows share a strong identifier (collision)",
            },
        )

    usable = [c for c in fuzzy if c["score"] >= FUZZY_REVIEW_LOW]
    usable.sort(key=lambda c: c["score"], reverse=True)

    # 2) Transport-hint signal — sender phone / folder name (no strong id).
    if phone:
        if len(phone) > 1:
            return (
                DECISION_AMBIGUOUS,
                phone,
                {
                    "reason": f"{len(phone)} clients share the {hint_label}",
                },
            )
        pc = phone[0]
        # Did the document carry a real SUBJECT name to corroborate the hint?
        has_subject_name = bool(subject_name and subject_name.strip())
        if usable:
            top_f = usable[0]
            if (
                top_f["table"] == pc["table"]
                and top_f["id"] == pc["id"]
                and top_f["score"] >= SENDER_SUBJECT_AGREE_MIN_SIM
            ):
                # Hint + name agree on the SAME client (OCR noise tolerated) →
                # boosted candidate. This is the innocence case (e.g. 12927:
                # same client, name_sim 0.62) — must NOT be flagged.
                boosted = dict(pc)
                boosted["score"] = round(
                    min(CONF_STRONG_EXACT - 0.01, pc["score"] + PHONE_NAME_AGREE_BOOST), 4
                )
                boosted["method"] = f"{pc['method']}+{top_f['method']}"
                return (
                    DECISION_LINK_CANDIDATE,
                    [boosted],
                    {
                        "reason": f"{hint_label} and fuzzy name agree on the same client",
                        hint_score_key: pc["score"],
                        "name_sim": top_f["score"],
                    },
                )
            # Hint and name point at DIFFERENT clients (the doc subject is a
            # different person than the sender) → sender ≠ subject. Downgrade to
            # AMBIGUOUS: the phone matched the FORWARDER, not the document holder.
            return (
                DECISION_AMBIGUOUS,
                [pc, top_f],
                {
                    "reason": (
                        f"{hint_label} matched {hint_role}, not the document "
                        f"subject — confirm this is {pc.get('name')}'s document"
                    ),
                    hint_score_key: pc["score"],
                    "name_sim": top_f["score"],
                    "sender_subject_mismatch": True,
                    "subject_name": (subject_name or "").strip() or None,
                },
            )
        if has_subject_name:
            # A subject name WAS extracted but resolved to NO client at all (not
            # even a weak fuzzy hit ≥ 0.40): the named subject is unknown to the
            # CRM while the phone matches the sender → sender ≠ subject again.
            # Flag for human confirmation rather than a confident one-click link.
            return (
                DECISION_AMBIGUOUS,
                [pc],
                {
                    "reason": (
                        f"{hint_label} matched {hint_role}, not the document "
                        f"subject — confirm this is {pc.get('name')}'s document"
                    ),
                    hint_score_key: pc["score"],
                    "sender_subject_mismatch": True,
                    "subject_name": subject_name.strip(),
                },
            )
        # No subject name on the document at all → the phone is the only signal
        # and we cannot prove a mismatch. Keep the conservative LINK_CANDIDATE.
        return (
            DECISION_LINK_CANDIDATE,
            [pc],
            {
                "reason": f"{hint_label} match (no strong identifier, no fuzzy name)",
                hint_score_key: pc["score"],
            },
        )

    # 3) No strong identifier, no transport hint → fuzzy name candidates only.
    if not usable:
        return DECISION_NO_MATCH, [], {"reason": "no strong identifier, no fuzzy name >= 0.40"}

    top = usable[0]

    # >= 2 plausible names within the ambiguity margin → homonym ambiguity.
    if len(usable) >= 2:
        second = usable[1]
        if top["score"] - second["score"] < AMBIGUITY_MARGIN:
            return (
                DECISION_AMBIGUOUS,
                usable[:2],
                {
                    "reason": "homonyms: top-2 fuzzy names within ambiguity margin",
                    "top_sim": top["score"],
                    "second_sim": second["score"],
                },
            )

    # Single clear fuzzy candidate.
    if top["score"] >= FUZZY_APPLY_THRESHOLD:
        return (
            DECISION_LINK_CANDIDATE,
            [top],
            {
                "reason": "single fuzzy name match, no strong identifier",
                "top_sim": top["score"],
            },
        )
    # In review band (0.40-0.70) but below apply → still a (weak) candidate to confirm.
    return (
        DECISION_LINK_CANDIDATE,
        [top],
        {
            "reason": "weak fuzzy name match in review band",
            "top_sim": top["score"],
            "review_band": True,
        },
    )


async def _corroborate_kitas_holder(conn, name, number, strong, decision, candidates, reason):
    from backend.services.intake import crm_push, kitas_holder
    from backend.services.intake.worker import TransientStageError

    canonical = await crm_push.lookup_kitas_holder(name, number)
    state = canonical["state"]
    if state == "unavailable":
        raise TransientStageError("canonical KITAS lookup unavailable")
    if state == "not_found":
        # No new evidence from Kita. Preserve the independent pre-existing route.
        return decision, candidates, {**reason, "kita_holder": canonical}
    if state != "exact":
        return (
            DECISION_AMBIGUOUS,
            candidates,
            {
                "reason": "canonical holder evidence requires review",
                "kita_holder": canonical,
            },
        )

    # Resolve Fly's UUID in the LOCAL namespace. Also detect any other local row
    # claiming the passport, even if the UUID row has a missing/older passport.
    rows = await conn.fetch(
        r"""SELECT id, full_name, uuid, passport_number,
            coalesce((custom_fields #>> '{identity_backfill,passport_number,verified}')::boolean,true) AS id_verified
            FROM clients WHERE deleted_at IS NULL AND (uuid=$2::uuid OR
              upper(regexp_replace(passport_number,'[\s./-]','','g'))=$1) LIMIT 2""",
        number,
        canonical["uuid"],
    )
    if len(rows) == 1:
        row = rows[0]
        local_pp = _normalize_passport(row["passport_number"])
        if (
            str(row["uuid"]) == canonical["uuid"]
            and kitas_holder.name_key(row["full_name"] or "") == kitas_holder.name_key(name)
            and local_pp in (None, number)
            and all(c["table"] == "clients" and c["id"] == row["id"] for c in strong)
        ):
            if local_pp == number:
                hit = {
                    "table": "clients",
                    "id": row["id"],
                    "name": row["full_name"],
                    "method": "passport_number",
                    "score": CONF_STRONG_EXACT,
                    "matched_value": number,
                    "id_verified": row["id_verified"],
                }
                decision, candidates, reason = _classify_decision([hit, *strong], [])
            elif (
                len(candidates) != 1
                or candidates[0]["table"] != "clients"
                or candidates[0]["id"] != row["id"]
            ):
                decision, candidates, reason = (
                    DECISION_LINK_CANDIDATE,
                    [
                        {
                            "table": "clients",
                            "id": row["id"],
                            "name": row["full_name"],
                            "method": "canonical_holder_uuid",
                            "score": CONF_STRONG_EXACT,
                        }
                    ],
                    {"reason": "exact Kita holder, local passport missing; review required"},
                )
            return decision, candidates, {**reason, "kita_holder": canonical}
    # Never hand a Fly primary key to a local writer.
    return (
        DECISION_LINK_CANDIDATE,
        [],
        {
            "reason": "exact Kita holder; local identity needs reconciliation",
            "kita_holder": canonical,
        },
    )


async def resolve_entity(
    extracted_fields: dict[str, Any],
    doc_type: str | None,
    pool: asyncpg.Pool | asyncpg.Connection,
    *,
    sender_phone: str | None = None,
    source_path: str | None = None,
    client_id_hint: int | None = None,
) -> dict[str, Any]:
    """Resolve the document subject against existing CRM rows (READ-ONLY).

    ``sender_phone`` (m225) is the raw transport-layer sender number; it is
    consulted only when no strong document identifier matched, as a
    high-confidence (~0.90) person hint — see :func:`_classify_decision`.
    A team number (``auto_attach._is_internal_sender_phone``) is never looked
    up and disables ``client_id_hint``; ``reason["sender_phone"]`` then reads
    ``SENDER_PHONE_INTERNAL_IGNORED``.
    ``source_path`` (m227) is the Drive-intake folder path relative to the
    watched root (``<Client Name>/file.pdf``); its first segment is consulted
    only when neither a strong identifier nor the phone resolved (~0.85 hint).
    ``client_id_hint`` (P0-3 adversarial-review fix, 2026-07-18) is the
    client_id ``contact_autocreate.resolve_or_create_contact`` already
    resolved from THIS SAME sender_phone at enqueue time — consulted ONLY
    when a fresh ``_match_sender_phone`` lookup above found nothing. That
    happens when the client was created/matched at enqueue time but this
    document's own route pass runs in a way that can't see it via a plain
    phone re-lookup (e.g. a just-auto-created contact whose commit races the
    route pass), or when the hint's origin (contact_autocreate — which ALSO
    checks the team roster before ever setting a hint) diverges from a fresh
    phone lookup. Never a substitute for the internal-forward/group
    suppression sender_phone already goes through: a hint is NEVER stamped
    for those rows in the first place (contact_autocreate's own roster
    check), so consulting it here reintroduces no forwarder risk.

    Returns a dict::

        {
          "decision": "AUTO_ATTACH" | "LINK_CANDIDATE" | "AMBIGUOUS" | "NO_MATCH",
          "candidates": [ {table, id, name, method, score, matched_value}, ... ],
          "reason": {...},
          "subject_kind": "person" | "company" | "unknown",
          "doc_type": <doc_type>,
        }
    """
    dt = (doc_type or "").strip().lower()

    kitas_pair = dt in PERMIT_DOC_TYPES and _field_value(extracted_fields, "passport_no")

    async def _run(conn: asyncpg.Connection) -> dict[str, Any]:
        strong: list[dict[str, Any]] = []
        fuzzy: list[dict[str, Any]] = []
        phone: list[dict[str, Any]] = []
        subject_kind = "unknown"

        # COMPANY-side identifiers (nib/npwp company/akta) — try first when the
        # doc-type is company-ish OR when a company strong-id is present.
        # 'unknown' probes here too (m248): an unclassified doc carrying a
        # company strong-id field must not skip the company book and land on a
        # person by npwp alone — the probe is a no-op without company fields.
        if dt in _COMPANY_DOC_TYPES or dt in {"npwp", "skt", "unknown"}:
            strong += await _match_company_strong(conn, extracted_fields)
            if strong:
                subject_kind = "company"

        # PERSON-side identifiers (passport/kitas/npwp).
        if not strong and (dt in _PERSON_DOC_TYPES or dt == "npwp" or dt == "unknown"):
            # First compute the previously available routes independently of the new pair.
            identifiers = (
                {
                    k: v
                    for k, v in extracted_fields.items()
                    if k not in {"passport_no", "passport_number"}
                }
                if kitas_pair
                else extracted_fields
            )
            strong += await _match_person_strong(conn, identifiers)
            if strong:
                subject_kind = "person"
        elif strong and subject_kind == "company":
            # m248 npwp cross-table collision guard: the same 15/16-digit value
            # on clients.npwp AND companies.npwp_company is a data error (one
            # tax number cannot belong to both books). Company-first must not
            # silently crown the company — surface the person hit too and let
            # the matrix degrade to AMBIGUOUS (>1 distinct strong row).
            company_npwp_vals = {
                c.get("matched_value") for c in strong if c.get("method") == "npwp_company"
            }
            if company_npwp_vals:
                person_hits = await _match_person_strong(conn, extracted_fields)
                collisions = [
                    c
                    for c in person_hits
                    if c.get("method") == "npwp" and c.get("matched_value") in company_npwp_vals
                ]
                if collisions:
                    strong += collisions
                    subject_kind = "unknown"

        # If still nothing strong and doc is company-ish, also try person strong
        # (defensive: a misclassified doc still gets a chance).
        if not strong and dt in _COMPANY_DOC_TYPES:
            strong += await _match_person_strong(conn, extracted_fields)
            if strong:
                subject_kind = "person"

        # Sender-phone signal (m225) — the transport layer knows who SENT the
        # blob. Only consulted when no strong identifier resolved (a strong ID
        # names the SUBJECT; the phone names the SENDER — document wins).
        # A team number (``BZ_INTERNAL_PHONE_NUMBERS``) forwards other people's
        # documents, so it never names the subject: it is not looked up, and
        # neither is a hint derived from it.
        sender_is_internal = False
        if not strong and sender_phone:
            # Local import: ``auto_attach`` imports this module at load time.
            from backend.services.intake.auto_attach import _is_internal_sender_phone

            if _is_internal_sender_phone(sender_phone):
                sender_is_internal = True
            else:
                phone = await _match_sender_phone(conn, sender_phone)
                if phone and subject_kind == "unknown":
                    subject_kind = "person"

        # client_id_hint fallback (P0-3, 2026-07-18) — see docstring above.
        # Only consulted when the fresh sender_phone lookup found NOTHING and
        # the sender is not a team number.
        if not strong and not phone and not sender_is_internal and client_id_hint is not None:
            hint_row = await conn.fetchrow(
                "SELECT id, full_name FROM clients WHERE id = $1 AND deleted_at IS NULL",
                client_id_hint,
            )
            if hint_row is not None:
                phone = [
                    {
                        "table": "clients",
                        "id": hint_row["id"],
                        "name": hint_row["full_name"],
                        "method": "client_id_hint",
                        "score": CONF_PHONE_MATCH,
                        "matched_value": str(client_id_hint),
                        "basis": "phone",
                    }
                ]
                if subject_kind == "unknown":
                    subject_kind = "person"

        # Folder-name signal (m227) — Drive intake knows WHICH FOLDER the blob
        # arrived in (Dropbox-Intake/<Client Name>/...). Consulted only when
        # neither a strong identifier nor the sender phone resolved.
        if not strong and not phone and source_path:
            phone = await _match_folder_name(conn, source_path)
            if phone and subject_kind == "unknown":
                subject_kind = "person" if phone[0]["table"] == "clients" else "company"

        # Fuzzy name fallback (only matters when no strong identifier resolved).
        # ``subject_name`` is the document's OCR-extracted subject (company or
        # person) — passed to the decision matrix so a sender-phone hit whose
        # named subject DISAGREES with the matched client is flagged sender ≠
        # subject (forwarder, not document holder) instead of confident-linked.
        subject_name: str | None = None
        if not strong:
            company_name = _field_value(extracted_fields, "company_name")
            account_holder = _field_value(extracted_fields, "account_holder")
            if (
                not company_name
                and dt == "bank_statement"
                and account_holder
                and _looks_like_company_name(str(account_holder))
            ):
                company_name = account_holder
            person_name = _field_value(extracted_fields, "name") or _field_value(
                extracted_fields, "full_name"
            )
            if dt == "skt" and person_name and _looks_like_company_name(str(person_name)):
                company_name = company_name or person_name
                person_name = None
            if not person_name and dt == "payment_receipt":
                payer_name = _field_value(extracted_fields, "payer_name")
                if payer_name:
                    if _looks_like_company_name(str(payer_name)):
                        company_name = company_name or payer_name
                    else:
                        person_name = payer_name
            if (
                not person_name
                and dt == "bank_statement"
                and account_holder
                and not _looks_like_company_name(str(account_holder))
            ):
                person_name = account_holder
            subject_name = (
                str(company_name) if company_name else (str(person_name) if person_name else None)
            )
            if company_name:
                fuzzy += await _match_fuzzy_name(
                    conn, "companies", "company_name", str(company_name)
                )
                if fuzzy:
                    subject_kind = "company"
            if person_name:
                pf = await _match_fuzzy_name(conn, "clients", "full_name", str(person_name))
                fuzzy += pf
                if pf and subject_kind == "unknown":
                    subject_kind = "person"

        decision, candidates, reason = _classify_decision(
            strong, fuzzy, phone, subject_name=subject_name
        )
        if kitas_pair:
            decision, candidates, reason = await _corroborate_kitas_holder(
                conn,
                str(_field_value(extracted_fields, "name") or ""),
                _normalize_passport(kitas_pair) or "",
                strong,
                decision,
                candidates,
                reason,
            )
            if reason["kita_holder"]["state"] == "exact":
                subject_kind = "person"
        if sender_is_internal:
            reason = {**reason, "sender_phone": SENDER_PHONE_INTERNAL_IGNORED}
        return {
            "decision": decision,
            "candidates": candidates,
            "reason": reason,
            "subject_kind": subject_kind,
            "doc_type": doc_type,
        }

    if isinstance(pool, asyncpg.Connection):
        return await _run(pool)
    async with pool.acquire() as conn:
        return await _run(conn)


# ---------------------------------------------------------------------------
# Routing target (READ-ONLY lookup of owning client + open practice)
# ---------------------------------------------------------------------------


async def _resolve_routing_target(
    conn: asyncpg.Connection, entity: dict[str, Any]
) -> dict[str, Any]:
    """From the resolved entity, derive where the doc WOULD go (no write).

    * client doc → client_id directly.
    * company doc → the company's PRIMARY linked client via client_company_links.
    Then look up the most recent open practice for that client as a routing hint.
    """
    if not entity["candidates"] or entity["decision"] not in (
        DECISION_AUTO_ATTACH,
        DECISION_LINK_CANDIDATE,
    ):
        return {"client_id": None, "company_id": None, "practice_id": None, "practice_hint": None}

    cand = entity["candidates"][0]
    client_id: int | None = None
    company_id: int | None = None

    if cand["table"] == "clients":
        client_id = cand["id"]
    elif cand["table"] == "companies":
        company_id = cand["id"]
        link = await conn.fetchrow(
            """
            SELECT client_id
            FROM client_company_links
            WHERE company_id = $1
            ORDER BY is_primary DESC NULLS LAST, start_date DESC NULLS LAST
            LIMIT 1
            """,
            company_id,
        )
        if link:
            client_id = link["client_id"]

    practice_id = None
    practice_hint = None
    if client_id is not None:
        prow = await conn.fetchrow(
            """
            SELECT id, practice_type_code, status
            FROM practices
            WHERE client_id = $1
              AND status NOT IN ('completed', 'cancelled')
            ORDER BY created_at DESC
            LIMIT 1
            """,
            client_id,
        )
        if prow:
            practice_id = prow["id"]
            practice_hint = {
                "practice_type_code": prow["practice_type_code"],
                "status": prow["status"],
            }

    return {
        "client_id": client_id,
        "company_id": company_id,
        "practice_id": practice_id,
        "practice_hint": practice_hint,
    }


# ---------------------------------------------------------------------------
# Proposal builder
# ---------------------------------------------------------------------------


def _make_routing_key(queue_id: int, doc_index: int, pipeline_version: str) -> str:
    raw = f"{queue_id}|{doc_index}|{pipeline_version}"
    return "rk:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:48]


async def build_routing_proposal(
    queue_id: int,
    extracted: dict[str, Any],
    doc_type: str | None,
    pool: asyncpg.Pool | asyncpg.Connection,
    *,
    doc_index: int = 0,
    pipeline_version: str = PIPELINE_VERSION_DEFAULT,
    sender_phone: str | None = None,
    source_path: str | None = None,
    client_id_hint: int | None = None,
) -> dict[str, Any]:
    """Build (but do NOT persist) the routing proposal payload.

    Returns a dict with the four JSONB columns plus routing_key, ready to INSERT
    into ``document_routing_proposal``.
    """

    async def _run(conn: asyncpg.Connection) -> dict[str, Any]:
        entity = await resolve_entity(
            extracted,
            doc_type,
            conn,
            sender_phone=sender_phone,
            source_path=source_path,
            client_id_hint=client_id_hint,
        )
        target = await _resolve_routing_target(conn, entity)

        decision = entity["decision"]
        requires_human = decision != DECISION_AUTO_ATTACH

        entity_resolution = {
            "decision": decision,
            "subject_kind": entity["subject_kind"],
            "candidates": entity["candidates"],
            "reason": entity["reason"],
            "doc_type": doc_type,
        }
        routing = {
            "client_id": target["client_id"],
            "company_id": target["company_id"],
            "practice_id": target["practice_id"],
            "practice_hint": target["practice_hint"],
            "doc_type": doc_type,
        }
        commit_gate = {
            "requires_human": requires_human,
            "decision": decision,
            "reason": entity["reason"].get("reason"),
            "auto_attach_eligible": decision == DECISION_AUTO_ATTACH
            and target["client_id"] is not None,
            # Consumed as a triage/review readiness signal (`batch_triage`);
            # only the company gate (``company_attach``) files a company document by itself.
            "company_attach_eligible": decision == DECISION_AUTO_ATTACH
            and target["company_id"] is not None,
            "fase": "4-routing",
        }
        return {
            "routing_key": _make_routing_key(queue_id, doc_index, pipeline_version),
            "doc_index": doc_index,
            "pipeline_version": pipeline_version,
            "entity_resolution": entity_resolution,
            "routing": routing,
            "commit_gate": commit_gate,
        }

    if isinstance(pool, asyncpg.Connection):
        return await _run(pool)
    async with pool.acquire() as conn:
        return await _run(conn)


# ---------------------------------------------------------------------------
# Stage handler (replaces FASE-3 _route_stage_stub)
# ---------------------------------------------------------------------------


async def _fetch_stage_output(conn: asyncpg.Connection, queue_id: int) -> dict[str, Any]:
    row = await conn.fetchrow("SELECT stage_output FROM intake_queue WHERE id = $1", queue_id)
    if row is None or row["stage_output"] is None:
        return {}
    so = row["stage_output"]
    if isinstance(so, str):
        try:
            return json.loads(so)
        except json.JSONDecodeError:
            return {}
    return dict(so)


async def backfill_received_by(
    conn: asyncpg.Connection, queue_id: int, client_id: int | None
) -> str | None:
    """Give an owner-less queue row a reviewer: the matched client's consultant.

    Docs from the SHARED business line (``whatsapp-live:*``) and Drive arrive
    with ``received_by IS NULL`` — nobody's dashboard shows them (admin-only
    pool). When routing resolves a client, the most natural reviewer is that
    client's assigned consultant: backfill ``intake_queue.received_by`` with
    ``clients.assigned_to`` so the document lands on THEIR review feed + login
    gate, exactly like a doc received on their own mirrored chat.

    Never overwrites an existing received_by (own-chat receiver wins). Returns
    the backfilled email, or None when nothing was written.
    """
    if client_id is None:
        return None
    row = await conn.fetchrow(
        """
        UPDATE intake_queue q
           SET received_by = lower(c.assigned_to)
          FROM clients c
         WHERE q.id = $1
           AND q.received_by IS NULL
           AND c.id = $2
           AND c.deleted_at IS NULL
           AND c.assigned_to IS NOT NULL
           AND c.assigned_to <> ''
        RETURNING q.received_by
        """,
        queue_id,
        client_id,
    )
    return row["received_by"] if row else None


async def _try_auto_attach_after_route(
    *,
    proposal_id: int | None,
    proposal: dict[str, Any],
    pool: asyncpg.Pool,
    sender_phone: str | None,
    source_context: dict[str, Any] | None,
    effective_status: str,
) -> dict[str, Any] | None:
    """Consume opt-in auto-catalog gates after a reviewable proposal exists.

    The import stays local to avoid a module-load cycle: ``auto_attach`` reuses
    this module's phone matcher. With the default kill-switches OFF this returns
    a no-op verdict and performs no CRM writes.
    """
    if proposal_id is None or effective_status != "review_pending":
        return None
    if (proposal.get("commit_gate") or {}).get("own_invoice"):
        # In review all the same: the parking is off, or an older proposal came back.
        return {"skipped": "own_invoice"}

    # Per-batch suppression (drive contact auto-create, design gate R3-6): a
    # reroute tagged with a suppressed pipeline_version must NEVER evaluate the
    # attach gates, even with every killswitch armed — the batch mints cards
    # FROM these very docs, so a LEVA-3 "corroboration" against them would be
    # circular self-confirmation, not evidence. ``build_routing_proposal`` puts
    # pipeline_version at the TOP LEVEL of the proposal payload (NOT inside
    # the ``routing`` sub-dict — round-4 gate caught the first draft reading a
    # nested shape that does not exist in production); the nested read stays
    # only as tolerance for hand-built payloads.
    _pv = str(
        proposal.get("pipeline_version")
        or (proposal.get("routing") or {}).get("pipeline_version")
        or ""
    )
    if _pipeline_version_suppressed(_pv):
        logger.info(
            "route(FASE4): auto-attach SUPPRESSED for proposal_id=%s (pipeline_version=%s)",
            proposal_id,
            _pv,
        )
        return {"skipped": "suppressed_pipeline_version", "pipeline_version": _pv}

    decision = proposal["entity_resolution"]["decision"]
    from backend.services.intake import company_attach, family_attach
    from backend.services.intake.auto_attach import (
        try_auto_attach,
        try_direct_phone_auto_attach,
        try_nameid_auto_attach,
    )

    if await family_attach.a_person_decided(pool, proposal_id):
        return {"skipped": "a_person_decided", "proposal_id": proposal_id}

    payload = {
        "id": proposal_id,
        "routing": proposal["routing"],
        "entity_resolution": proposal["entity_resolution"],
    }
    if proposal["routing"].get("doc_type") in company_attach.DOC_TYPES:
        # A company's paper is filed on the company or waits for a person, whoever sent it. Only
        # an NPWP that says nothing of a company goes on to the gates below.
        company_verdict = await company_attach.try_company_auto_attach(payload, pool)
        if company_verdict.get("committed") or company_verdict.get("not_for_a_person"):
            return company_verdict
    verdict = None
    if decision == DECISION_AUTO_ATTACH:
        verdict = await try_auto_attach(payload, pool, sender_phone=sender_phone)
        if isinstance(verdict, dict) and verdict.get("skipped") == "not_concordant":
            # LEVA 3 fallback: phone leg absent/unresolvable (Drive/Dropbox).
            # No-op by default (own kill-switch); returns the LEVA-2 verdict
            # unless a real name-id commit happened, so logs keep the primary
            # gate's reason.
            nameid_verdict = await try_nameid_auto_attach(payload, pool)
            if nameid_verdict.get("committed"):
                return nameid_verdict
    elif decision == DECISION_LINK_CANDIDATE:
        verdict = await try_direct_phone_auto_attach(
            payload,
            pool,
            sender_phone=sender_phone,
            source_context=source_context,
        )
    if proposal["routing"].get("doc_type") in family_attach.DOC_TYPES and not (verdict or {}).get(
        "committed"
    ):
        family_verdict = await family_attach.try_family_auto_attach(payload, pool)
        if family_verdict.get("committed"):
            return family_verdict
    return verdict


async def route_stage(job: dict, stage: str, pool: asyncpg.Pool) -> dict:  # noqa: ARG001 — StageHandler contract
    """FASE-4 real ``route`` stage handler.

    Reads the extracted fields from the job's accumulated ``stage_output``,
    resolves the entity, builds the routing proposal, and INSERTs exactly ONE
    ``document_routing_proposal`` row (status ``review_pending``). Idempotent via
    ``ON CONFLICT (routing_key) DO NOTHING``. CRM writes happen only when the
    separate auto-attach kill-switches are both explicitly enabled.

    Owner backfill: when the queue row has no ``received_by`` (shared business
    line / Drive) and routing resolved a client, the client's assigned
    consultant becomes the reviewer (:func:`backfill_received_by`) — every
    matched document lands on a real person's dashboard.
    """
    queue_id = job["id"]

    async with pool.acquire() as conn:
        so = job.get("stage_output")
        if not isinstance(so, dict) or not so:
            so = await _fetch_stage_output(conn, queue_id)
        classify_out = so.get("classify") or {}
        extract_out = so.get("extract") or {}

        doc_type = extract_out.get("doc_type") or classify_out.get("doc_type") or "unknown"
        fields = extract_out.get("fields") or {}

        # The worker's claim RETURNING carries neither sender_phone (m225) nor
        # pipeline_version — read BOTH from the queue row. pipeline_version is
        # LOAD-BEARING for the retroactive reprocess: the bumped value must
        # reach _make_routing_key, else the old routing_key collides and
        # ON CONFLICT silently drops the fresh proposal.
        qrow = await conn.fetchrow(
            "SELECT sender_phone, source_path, pipeline_version, source_context,"
            " client_id_hint, blob_path"
            " FROM intake_queue WHERE id = $1",
            queue_id,
        )
        sender_phone = job.get("sender_phone") or (qrow["sender_phone"] if qrow else None)
        source_path = job.get("source_path") or (qrow["source_path"] if qrow else None)
        source_context = job.get("source_context") or (
            dict(qrow["source_context"])
            if qrow and isinstance(qrow["source_context"], dict)
            else None
        )
        pipeline_version = (
            job.get("pipeline_version")
            or (qrow["pipeline_version"] if qrow else None)
            or PIPELINE_VERSION_DEFAULT
        )
        # P0-3 (adversarial review, 2026-07-18): client_id_hint is stamped at
        # ENQUEUE time by contact_autocreate.resolve_or_create_contact (intake-v2
        # PR-1/PR-2) but was NEVER read anywhere downstream — dead weight on
        # every whatsapp doc. Consult it here as a candidate source, same
        # confidence tier as sender_phone (it IS a sender_phone match, cached at
        # entry time — see resolve_entity's docstring for exactly when this adds
        # signal beyond a fresh sender_phone lookup: mainly a just-auto-created
        # contact whose commit landed in a separate transaction).
        client_id_hint = job.get("client_id_hint") or (qrow["client_id_hint"] if qrow else None)

        proposal = await build_routing_proposal(
            queue_id,
            fields,
            doc_type,
            conn,
            pipeline_version=pipeline_version,
            sender_phone=sender_phone,
            source_path=source_path,
            client_id_hint=client_id_hint,
        )

        # LEVA 1 — noise pre-filter. When the doc is unreadable noise (unknown
        # type + no legible OCR) AND the parking is armed, the proposal is born
        # in 'quarantine' (parked out of the review feed, consultable +
        # recoverable), never review_pending. The verdict is recorded on the
        # commit_gate either way so the reason is auditable.
        noise = is_noise_proposal(doc_type, classify_out)
        proposal["commit_gate"]["noise"] = noise
        # An invoice of ours is parked in the same place: there is nothing to file.
        own_invoice = await asyncio.to_thread(
            own_invoice_number, classify_out, qrow["blob_path"] if qrow else None
        )
        proposal["commit_gate"]["own_invoice"] = own_invoice
        if own_invoice:
            proposal["commit_gate"] |= {
                "auto_attach_eligible": False,
                "company_attach_eligible": False,
            }

        # LEVA 3 — dedup wall (Zero 2026-06-21). The same file, already filed on the resolved
        # client, must NOT re-enter /review for a human to re-catalog: born 'duplicate' (parked,
        # consultable), never review_pending. Only the same BYTES prove it. The same type hid
        # renewed passports, and the same number hid e-visas, which print the passport's. Armed by
        # INTAKE_DEDUP_WALL_ENABLED (default OFF). Noise still wins the 'quarantine' label.
        resolved_client_id = proposal["routing"]["client_id"]
        is_dup = not noise and await client_already_has_blob(
            conn,
            resolved_client_id,
            doc_type,
            await conn.fetchval("SELECT blob_hash FROM intake_queue WHERE id = $1", queue_id),
        )
        proposal["commit_gate"]["dedup_basis"] = "blob_hash"
        proposal["commit_gate"]["dedup_already_on_profile"] = is_dup
        # Anything else of a type the card already has is for a person: the gates ask it again.
        proposal["commit_gate"]["same_type_on_profile"] = await client_already_has_doc_type(
            conn, resolved_client_id, doc_type
        )

        if (noise or own_invoice) and quarantine_enabled():
            initial_status = "quarantine"
        elif is_dup and dedup_wall_enabled():
            initial_status = "duplicate"
        else:
            initial_status = "review_pending"
        effective_status = initial_status

        proposal_id = await conn.fetchval(
            """
            INSERT INTO document_routing_proposal
                (queue_id, doc_index, pipeline_version, routing_key,
                 entity_resolution, routing, commit_gate, status)
            VALUES ($1, $2, $3, $4, $5::jsonb, $6::jsonb, $7::jsonb, $8)
            ON CONFLICT (routing_key) DO NOTHING
            RETURNING id
            """,
            queue_id,
            proposal["doc_index"],
            proposal["pipeline_version"],
            proposal["routing_key"],
            json.dumps(proposal["entity_resolution"]),
            json.dumps(proposal["routing"]),
            json.dumps(proposal["commit_gate"]),
            initial_status,
        )

        if proposal_id is None:
            # Conflict: a proposal with this routing_key already existed.
            existing = await conn.fetchrow(
                "SELECT id, status FROM document_routing_proposal WHERE routing_key = $1",
                proposal["routing_key"],
            )
            proposal_id = existing["id"] if existing else None
            already = True
            if existing is not None:
                effective_status = existing["status"]

            # ANTI-DEADLOCK GUARD (done-deadlock fix). The bare ON CONFLICT DO
            # NOTHING above silently dropped the fresh proposal whenever the key
            # collided. If the surviving row is 'superseded' (a re-process bumped
            # the version, marked the old proposal superseded, but the same key
            # was re-derived) the document would be lost: the queue advances to
            # 'done' while NO live proposal exists, so it never appears in
            # /review and the worker (which only claims non-'done' rows) never
            # revisits it. Revive a superseded survivor back to 'review_pending'
            # so a re-route always leaves a reviewable proposal. 'rejected'/
            # 'routed'/'review_pending'/'review_claimed' are intentional human
            # (or in-flight) states and are left untouched.
            if existing is not None and existing["status"] == "superseded":
                await conn.execute(
                    """
                    UPDATE document_routing_proposal
                       SET status           = 'review_pending',
                           entity_resolution = $2::jsonb,
                           routing           = $3::jsonb,
                           commit_gate       = $4::jsonb,
                           lease_owner       = NULL,
                           lease_expires_at  = NULL,
                           claim_token       = NULL
                     WHERE id = $1
                       AND status = 'superseded'
                    """,
                    proposal_id,
                    json.dumps(proposal["entity_resolution"]),
                    json.dumps(proposal["routing"]),
                    json.dumps(proposal["commit_gate"]),
                )
                effective_status = "review_pending"
                logger.warning(
                    "route(FASE4): revived superseded-orphan proposal_id=%s "
                    "queue=%s back to review_pending (anti-deadlock guard)",
                    proposal_id,
                    queue_id,
                )
        else:
            already = False

        # Owner backfill: a NULL-received_by doc that matched a client goes to
        # that client's consultant dashboard (idempotent: never overwrites).
        backfilled_owner = await backfill_received_by(
            conn, queue_id, proposal["routing"]["client_id"]
        )

    auto_attach_result = await _try_auto_attach_after_route(
        proposal_id=proposal_id,
        proposal=proposal,
        pool=pool,
        sender_phone=sender_phone,
        source_context=source_context,
        effective_status=effective_status,
    )
    auto_attached = bool(auto_attach_result and auto_attach_result.get("committed"))
    return_status = (
        auto_attach_result.get("status")
        if auto_attached and auto_attach_result is not None
        else effective_status
    )
    decision = proposal["entity_resolution"]["decision"]
    logger.info(
        "route(FASE4): job=%s proposal_id=%s decision=%s requires_human=%s "
        "client_id=%s status=%s noise=%s dedup=%s auto_attach=%s",
        queue_id,
        proposal_id,
        decision,
        proposal["commit_gate"]["requires_human"],
        proposal["routing"]["client_id"],
        return_status,
        noise,
        is_dup,
        (
            auto_attach_result.get("outcome") or auto_attach_result.get("skipped")
            if auto_attach_result
            else "not_attempted"
        ),
    )
    return {
        "routed": auto_attached,
        "proposal_id": proposal_id,
        "routing_key": proposal["routing_key"],
        "doc_type": doc_type,
        "decision": decision,
        "requires_human": proposal["commit_gate"]["requires_human"],
        "status": return_status,
        "noise": noise,
        "dedup_already_on_profile": is_dup,
        "idempotent_skip": already,
        "received_by_backfilled": backfilled_owner,
        "auto_attach": auto_attach_result,
        "_metric": {"model": "entity-resolution-fase4", "confidence": 1.0},
    }
