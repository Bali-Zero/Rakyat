"""FASE 5B — Document-intake CRM writer (DRY-RUN by default).

This module is the COMMIT half of FASE 5: given a human-approved (or
auto-attach-eligible) ``document_routing_proposal`` it plans, and conditionally
executes, the writes that attach the intake document to the CRM
(``documents`` + ``practices.documents[]`` + audit).

FASE 5B contract
----------------
* ``INTAKE_WRITER_ENABLED`` defaults to **OFF**. With the flag OFF the writer is
  in **dry-run**: :func:`execute_commit` builds the full plan, logs it, records a
  single ``intake_commit_audit(dry_run=true)`` row and writes **NOTHING** to the
  CRM (no ``documents`` INSERT, no ``practices`` UPDATE), and never advances the
  proposal/queue to a terminal state (P0#9).
* The real-write path (``dry_run=False``) is fully written here so FASE 5C only
  flips the flag — but in 5B it is unreachable: calling it with the flag OFF
  raises ``WriterDisabledError`` BEFORE touching the CRM.

Panel 4-LLM P0 incorporated (06-fase5-hitl-writer-design §8). Each P0 is tagged
inline where it is enforced:

* **P0#1** idempotency_key is INTAKE-INSTANCE based
  (``sha256(source|source_ref|blob_hash|doc_index|pipeline_version)``), NOT
  content based; UNIQUE per ``(client_id, key)`` — never global on content. See
  :func:`compute_idempotency_key` + migration 217.
* **P0#2** the real INSERT is an UPSERT that ALWAYS returns the canonical doc_id
  (``ON CONFLICT … DO UPDATE … RETURNING id``); a NULL return aborts the rest.
* **P0#3** in-TX re-validation on the CURRENT db state: client exists & not
  soft-deleted; ``practice.client_id == client_id``;
  ``family_member.client_id == client_id``; the proposal target still matches the
  approval. A failing check → the plan is ``blocked`` and nothing executes.
* **P0#5** ``claim_token`` + non-expired lease are required to approve.
* **P0#6** practice dual-link: ``SELECT practices … FOR UPDATE`` + membership
  dedup by document id (planned; executed only in the real path).
* **P0#8** :func:`write_client_document` is PURE-DB: NO OCR dispatch, NO portal
  notify, NO cache invalidation inside the TX, and it NEVER resets
  ``ocr_status`` from completed→pending (it preserves the FASE-3 OCR). All
  side-effects are post-commit / out of scope of 5B.
* **P0#9** dry-run writes ONLY the audit row, never a terminal proposal/queue
  state.

PII / Symbiosis Law 2: everything runs against the LOCAL Postgres only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import asyncpg

from backend.core.cache import invalidate_crm_stats
from backend.services.documents.drive_address import address_drive_ids
from backend.services.intake.client_enricher import (
    _IDENTITY_FILL_ONLY_COLUMNS,
    ENRICHMENT_MAP,
    _normalize_for_promotion,
    _unwrap,
    enrich_client_from_extracted_fields,
)
from backend.services.intake.closed_taxonomy import COMPLETE_DOCUMENT_CATEGORY_MAP
from backend.services.intake.enqueue import PIPELINE_VERSION
from backend.services.intake.kitas_holder import PERMIT_DOC_TYPES
from backend.services.intake.own_invoice import prints_our_invoice

logger = logging.getLogger("zantara.intake.writer")

DOCUMENT_CATEGORY_MAP = dict(COMPLETE_DOCUMENT_CATEGORY_MAP)

# Pipeline tags whose documents are written STAFF-ONLY: ``documents.client_visible``
# is set to false in the SAME INSERT (locally here, and on the CRM through the
# delivery leg), so the row is born hidden from the client portal and the staff
# toggle opens it after review. Exact tag or batch-qualified ``tag:batch`` (the
# same exact-or-separator rule as routing's auto-attach suppression, never a
# bare prefix). ``recovery-v1`` = the client-document-recovery producer.
STAFF_ONLY_PIPELINE_VERSIONS: frozenset[str] = frozenset({"recovery-v1"})


def explicit_client_visible(pipeline_version: str | None) -> bool | None:
    """The visibility a pipeline tag demands, or ``None`` = no opinion.

    ``None`` means the INSERT does not name ``client_visible`` and the column
    default applies, exactly as before this existed — every tag outside
    :data:`STAFF_ONLY_PIPELINE_VERSIONS` behaves that way.
    """
    pv = pipeline_version or ""
    if any(pv == tag or pv.startswith(tag + ":") for tag in STAFF_ONLY_PIPELINE_VERSIONS):
        return False
    return None


# --------------------------------------------------------------------------- #
# Feature flag (P0 guardrail §6a) — DEFAULT OFF.
# --------------------------------------------------------------------------- #
def writer_enabled() -> bool:
    """True only if INTAKE_WRITER_ENABLED is explicitly truthy.

    Read at call time (not import time) so tests / 5C can flip it per-process.
    Default OFF: in FASE 5B this stays False and the real-write path is unreachable.
    """
    return os.environ.get("INTAKE_WRITER_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class WriterDisabledError(RuntimeError):
    """Raised if a real (dry_run=False) commit is attempted while the flag is OFF."""


def log_writer_status() -> None:
    """Emit a one-line status at app startup so the flag state is never silent.

    Call once from the app lifespan. When the flag is ON this logs a WARNING — a
    real-commit writer touching production CRM should be loud in the logs, not a
    quiet default. When OFF it logs an INFO confirming dry-run (the safe state).
    """
    if writer_enabled():
        logger.warning(
            "INTAKE WRITER ENABLED — real CRM commits are ACTIVE "
            "(INTAKE_WRITER_ENABLED is truthy). approve will write documents + "
            "advance proposals to 'routed'. This is FASE 5C go-live state."
        )
    else:
        logger.info(
            "intake writer DRY-RUN (INTAKE_WRITER_ENABLED off) — approve simulates, "
            "writes only an audit row, never touches the CRM."
        )


# --------------------------------------------------------------------------- #
# Plan / result value objects
# --------------------------------------------------------------------------- #
@dataclass
class WriteOp:
    """One concrete write the commit WOULD perform (table + verb + values)."""

    table: str
    verb: str  # INSERT | UPDATE | UPSERT | APPEND_JSON
    values: dict[str, Any]
    note: str | None = None


@dataclass
class CommitPlan:
    """The full, structured plan of what an approve would write — no execution.

    ``blocked`` + ``block_reasons`` carry the P0#3 in-validation verdict computed
    against the CURRENT db state. A blocked plan must NOT be executed.
    """

    proposal_id: int
    queue_id: int | None
    client_id: int | None
    practice_id: int | None
    decision: str | None
    doc_type: str | None
    committed_by: str
    idempotency_key: str
    payload: dict[str, Any]
    ops: list[WriteOp] = field(default_factory=list)
    blocked: bool = False
    block_reasons: list[str] = field(default_factory=list)
    # If an identical (client_id, idempotency_key) document already exists, the
    # real path is a no-op returning this id (idempotency). Surfaced in the plan.
    existing_doc_id: int | None = None
    # Local-only learning evidence.  These values let the real commit write one
    # structured feedback row per approved/corrected field without re-reading or
    # reconstructing the AI proposal after it has advanced to a terminal state.
    source: str = "unknown"
    blob_hash: str = ""
    pipeline_version: str = PIPELINE_VERSION
    original_fields: dict[str, Any] = field(default_factory=dict)
    human_field_overrides: dict[str, Any] = field(default_factory=dict)
    original_client_id: int | None = None
    entity_confidence: float | None = None
    extraction_model: str | None = None
    validation_passed: bool | None = None
    company_id: int | None = None
    original_company_id: int | None = None
    existing_company_doc_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class CommitResult:
    """Outcome of :func:`execute_commit`.

    In 5B (dry-run) ``dry_run=True``, ``doc_id=None``, ``would_write`` echoes the
    planned ops, and ``audit_id`` points at the single ``intake_commit_audit`` row.
    """

    proposal_id: int
    dry_run: bool
    outcome: str  # dry_run | blocked | committed | failed | rolled_back
    doc_id: int | None = None
    practice_id: int | None = None
    audit_id: int | None = None
    would_write: list[dict[str, Any]] = field(default_factory=list)
    block_reasons: list[str] = field(default_factory=list)
    error: str | None = None
    company_id: int | None = None
    company_doc_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- #
# P0#1 — intake-instance idempotency key
# --------------------------------------------------------------------------- #
def compute_idempotency_key(
    source: str,
    source_ref: str,
    blob_hash: str,
    doc_index: int,
    pipeline_version: str,
) -> str:
    """Stable per-INTAKE-INSTANCE key.

    P0#1: keyed on the intake instance (source + source_ref + blob + doc_index +
    pipeline_version), NOT on content alone. The SAME physical blob ingested for
    two different clients produces the SAME hash here ONLY when source/source_ref
    coincide — and the UNIQUE index is ``(client_id, key)``, so even an identical
    key across clients can never collide. ``content_hash`` stays evidence-of-
    duplicate, never identity-of-commit.
    """
    raw = f"{source}|{source_ref}|{blob_hash}|{doc_index}|{pipeline_version}"
    return "ik:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Small JSONB coercion helper (asyncpg already returns dict for jsonb).
# --------------------------------------------------------------------------- #
def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _coerce_optional_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]+", value.strip()):
        return int(value.strip())
    return None


_DEFAULT_DOC_NUMBER_KEYS: tuple[str, ...] = (
    "document_number",
    "nib",
    "npwp",
    "npwp_number",
    "akta_number",
    "sk_number",
    "passport_number",
    "kitas_number",
)
_DOC_NUMBER_KEYS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "nib": ("document_number", "nib"),
    "oss": ("document_number", "nib"),
    "oss_certificate": ("document_number", "nib"),
    "npwp": ("document_number", "npwp", "npwp_number"),
    "npwp_company": ("document_number", "npwp", "npwp_number"),
    "skt": ("document_number", "npwp", "npwp_number"),
    "akta_pendirian": ("document_number", "akta_number"),
    "profil_perseroan": ("document_number", "akta_number"),
    "sk_kemenkumham": ("document_number", "sk_number"),
    "passport": ("document_number", "passport_number"),
    "itas": ("document_number", "kitas_number"),
    "kitas": ("document_number", "kitas_number"),
    "itap": ("document_number", "kitas_number"),
    "itk": ("document_number", "kitas_number"),
    "merp": ("document_number", "kitas_number"),
}


def _extract_document_number(
    fields: dict[str, Any],
    doc_type: str | None = None,
) -> str | None:
    keys = _DOC_NUMBER_KEYS_BY_TYPE.get(
        (doc_type or "").strip().lower(),
        _DEFAULT_DOC_NUMBER_KEYS,
    )
    for key in keys:
        val = _unwrap(fields.get(key))
        if val is not None and str(val).strip():
            return str(val).strip()[:120]
    return None


# --------------------------------------------------------------------------- #
# Document payload derivation (read-only — what create_document would receive)
# --------------------------------------------------------------------------- #
def _document_payload(
    routing: dict[str, Any],
    stage_output: dict[str, Any],
    source_ref: str,
) -> dict[str, Any]:
    """Derive the DocumentCreate-equivalent payload from the proposal/queue.

    Mirrors the columns ``create_document`` writes (crm_enhanced_documents.py),
    minus the user-supplied bits we don't have for an automated intake. Values are
    best-effort; the human can override final_fields in the approve body.
    """
    doc_type = routing.get("doc_type") or stage_output.get("doc_type") or "unknown"
    fields = routing.get("fields")
    if not isinstance(fields, dict):
        extract = stage_output.get("extract")
        fields = extract.get("fields") if isinstance(extract, dict) else {}
        if not isinstance(fields, dict):
            fields = {}

    category = DOCUMENT_CATEGORY_MAP.get(doc_type)

    file_name = stage_output.get("file_name") or f"{doc_type}-{source_ref}"

    return {
        "document_type": doc_type,
        "document_category": category,
        "document_number": _extract_document_number(fields, doc_type=doc_type),
        "file_name": file_name,
        "file_id": stage_output.get("file_id"),
        "file_url": stage_output.get("file_url"),
        "google_drive_file_url": stage_output.get("google_drive_file_url"),
        "expiry_date": None,
        "notes": f"intake:{source_ref}",
        "family_member_id": None,
        # ocr_status preserved (P0#8): FASE-3 already OCR'd; do NOT reset to pending.
        "ocr_status": "completed",
        "extracted_fields": fields,
    }


async def _company_documents_columns(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = 'company_documents' "
        "AND (table_schema = current_schema() OR table_schema LIKE 'pg_temp%')"
    )
    return {str(r["column_name"]) for r in rows}


def _intake_company_marker(idempotency_key: str) -> str:
    return f"[intake_key:{idempotency_key}]"


async def _probe_existing_company_document(
    conn: asyncpg.Connection,
    company_id: int,
    idempotency_key: str,
) -> int | None:
    cols = await _company_documents_columns(conn)
    if "intake_idempotency_key" in cols:
        row_id = await conn.fetchval(
            """
            SELECT id FROM company_documents
            WHERE company_id = $1 AND intake_idempotency_key = $2
            ORDER BY id ASC LIMIT 1
            """,
            company_id,
            idempotency_key,
        )
        return int(row_id) if row_id is not None else None
    marker = _intake_company_marker(idempotency_key)
    row_id = await conn.fetchval(
        """
        SELECT id FROM company_documents
        WHERE company_id = $1 AND position($2 in COALESCE(notes, '')) > 0
        ORDER BY id ASC LIMIT 1
        """,
        company_id,
        marker,
    )
    return int(row_id) if row_id is not None else None


# --------------------------------------------------------------------------- #
# plan_commit — build the plan + P0#3 in-TX validation (NO execution)
# --------------------------------------------------------------------------- #
KITAS_TARGET_CONFLICT = "KITAS holder differs from the selected client. Select the holder's record in Kita."
KITAS_EVIDENCE_CONFLICT = "KITAS holder details changed. Reconcile the name and passport with Kita before approving."
KITAS_LOOKUP_UNAVAILABLE = "Kita is unavailable. Retry KITAS approval after the identity lookup recovers."


def _holder_fields(fields: dict[str, Any]) -> tuple[str, str]:
    name = _unwrap(fields.get("name"))
    number = _unwrap(fields.get("passport_no"))
    return (name if isinstance(name, str) else "", number if isinstance(number, str) else "")


async def _check_kitas_review_target(plan: CommitPlan, conn: asyncpg.Connection) -> str | None:
    """Bind the filing target to the verified holder before either CRM is written."""
    confirmed = plan.payload.get("kita_holder")
    if not confirmed and (plan.doc_type or "").strip().lower() not in PERMIT_DOC_TYPES:
        return None
    from backend.services.intake.crm_push import find_kitas_holder, lookup_kitas_holder

    original = _holder_fields(plan.original_fields)
    reviewed = _holder_fields(plan.payload["extracted_fields"])
    if not confirmed and original != reviewed and all(original):
        # A reviewer edit cannot erase a holder who now exists in canonical Kita.
        previous = await lookup_kitas_holder(*original)
        if previous["state"] == "unavailable":
            return KITAS_LOOKUP_UNAVAILABLE
        if previous["state"] == "exact":
            confirmed = previous
    from backend.services.intake.family_attach import CARD_ACTOR

    # A relative's permit, or one filed by name and birth date, goes on only when Kita can be asked
    # and knows no holder of the number.
    relative = plan.payload.get("family_member_id") is not None or plan.committed_by == CARD_ACTOR
    if not all(reviewed):
        return KITAS_EVIDENCE_CONFLICT if confirmed or relative else None
    born = _unwrap(plan.payload["extracted_fields"].get("dob"))
    current, _ = await find_kitas_holder(conn, *reviewed, born)
    if current["state"] == "unavailable":
        return KITAS_LOOKUP_UNAVAILABLE
    if confirmed and current != confirmed:
        return KITAS_EVIDENCE_CONFLICT
    if current["state"] != "exact":
        return KITAS_EVIDENCE_CONFLICT if relative and current["state"] != "not_found" else None
    # Lock the local identity through the transaction that files the document.
    selected_uuid = await conn.fetchval(
        "SELECT uuid FROM clients WHERE id = $1 AND deleted_at IS NULL FOR NO KEY UPDATE",
        plan.client_id,
    )
    if selected_uuid is None or str(selected_uuid) != current["uuid"]:
        return KITAS_TARGET_CONFLICT
    plan.payload["kita_holder"] = current
    return None


async def plan_commit(
    proposal: dict[str, Any] | asyncpg.Record,
    conn: asyncpg.Connection,
    *,
    committed_by: str,
    override_client_id: int | None = None,
    client_explicit: bool = False,
    override_practice_id: int | None = None,
    practice_explicit: bool = False,
    override_company_id: int | None = None,
    company_explicit: bool = False,
    final_fields: dict[str, Any] | None = None,
    locked_queue: dict[str, Any] | asyncpg.Record | None = None,
    family_member_id: int | None = None,
) -> CommitPlan:
    """Build the structured write-plan for a proposal — and validate it.

    READ-ONLY: issues only SELECTs (incl. ``FOR UPDATE`` on the practice the plan
    targets, which is correct — the caller is already inside the commit TX and the
    lock is part of the plan; in 5B the TX rolls back so nothing persists).

    ``override_client_id`` / ``override_practice_id`` / ``override_company_id``
    let the HITL reviewer redirect the attach (decision-level correction, design
    §5). ``client_explicit=True`` / ``practice_explicit=True`` /
    ``company_explicit=True`` mean the reviewer DELIBERATELY chose the value —
    including ``None`` — which must NOT fall back to routing's hint.
    ``final_fields`` are the human-edited extracted fields.
    """
    p = dict(proposal)
    proposal_id = p["id"]
    queue_id = p.get("queue_id")
    routing = _as_dict(p.get("routing"))
    entity_resolution = _as_dict(p.get("entity_resolution"))
    decision = entity_resolution.get("decision") or routing.get("decision")

    # Queue context (source/source_ref/blob_hash/pipeline_version/stage_output).
    qrow: Any = locked_queue
    if qrow is None and queue_id is not None:
        qrow = await conn.fetchrow(
            """
            SELECT id, source, source_ref, blob_hash, pipeline_version, stage_output
            FROM intake_queue WHERE id = $1
            """,
            queue_id,
        )
    stage_output = _as_dict(qrow["stage_output"]) if qrow else {}
    source = (qrow["source"] if qrow else None) or "unknown"
    source_ref = (qrow["source_ref"] if qrow else None) or str(proposal_id)
    blob_hash = (qrow["blob_hash"] if qrow else None) or ""
    pipeline_version = (
        (qrow["pipeline_version"] if qrow else None)
        or p.get("pipeline_version")
        or PIPELINE_VERSION
    )
    doc_index = int(p.get("doc_index") or 0)

    # Target client & company: explicit override (human chose) wins, else routing's target.
    original_client_id = _coerce_optional_int(routing.get("client_id"))
    if client_explicit:
        client_id = _coerce_optional_int(override_client_id)
    else:
        client_id = (
            _coerce_optional_int(override_client_id)
            if override_client_id is not None
            else original_client_id
        )
    if practice_explicit:
        practice_id = _coerce_optional_int(override_practice_id)
    else:
        practice_id = (
            _coerce_optional_int(override_practice_id)
            if override_practice_id is not None
            else _coerce_optional_int(routing.get("practice_id"))
        )
    original_company_id = _coerce_optional_int(routing.get("company_id"))
    if company_explicit:
        company_id = _coerce_optional_int(override_company_id)
    elif override_company_id is not None:
        company_id = _coerce_optional_int(override_company_id)
    elif client_explicit and client_id != original_client_id:
        # Reassigning to a different client (or standalone clearing) drops any
        # stale company_id routed for the original target unless explicitly kept.
        company_id = None
    else:
        company_id = original_company_id

    payload = _document_payload(routing, stage_output, source_ref)
    holder = _as_dict(entity_resolution.get("reason")).get("kita_holder")
    if isinstance(holder, dict) and holder.get("state") == "exact":
        payload["kita_holder"] = holder
    original_fields = payload.get("extracted_fields")
    if not isinstance(original_fields, dict):
        original_fields = {}
    else:
        original_fields = dict(original_fields)
    human_field_overrides = dict(final_fields or {})
    payload["practice_id"] = practice_id
    payload["company_id"] = company_id
    if family_member_id is not None:
        payload["family_member_id"] = family_member_id
    explicit_visible = explicit_client_visible(str(pipeline_version))
    if explicit_visible is not None:
        payload["client_visible"] = explicit_visible
    if human_field_overrides:
        payload["extracted_fields"] = {
            **original_fields,
            **human_field_overrides,
        }
        overridden_doc_num = _extract_document_number(
            payload["extracted_fields"],
            doc_type=payload.get("document_type"),
        )
        if overridden_doc_num is not None:
            payload["document_number"] = overridden_doc_num

    extract_output = _as_dict(stage_output.get("extract"))
    validate_output = _as_dict(stage_output.get("validate"))
    validation_value = validate_output.get("valid")
    validation_passed = validation_value if isinstance(validation_value, bool) else None

    idem_key = compute_idempotency_key(source, source_ref, blob_hash, doc_index, pipeline_version)

    plan = CommitPlan(
        proposal_id=proposal_id,
        queue_id=queue_id,
        client_id=client_id,
        practice_id=practice_id,
        decision=decision,
        doc_type=payload["document_type"],
        committed_by=committed_by,
        idempotency_key=idem_key,
        payload=payload,
        source=str(source),
        blob_hash=str(blob_hash),
        pipeline_version=str(pipeline_version),
        original_fields=original_fields,
        human_field_overrides=human_field_overrides,
        original_client_id=_coerce_optional_int(routing.get("client_id")),
        entity_confidence=(
            float(entity_resolution["score"])
            if isinstance(entity_resolution.get("score"), (int, float))
            and not isinstance(entity_resolution.get("score"), bool)
            else None
        ),
        extraction_model=(
            str(extract_output["extraction_model"])
            if extract_output.get("extraction_model")
            else None
        ),
        validation_passed=validation_passed,
        company_id=company_id,
        original_company_id=original_company_id,
    )

    reasons: list[str] = []
    # Every gate that files by itself comes through here. A person may still file it, and is
    # "system:hitl" when the session has no address.
    by_itself = str(committed_by).startswith("system:") and committed_by != "system:hitl"
    # Asked of the text that was read and not of the mark on the proposal, which can be older than
    # the rule.
    if by_itself and prints_our_invoice(_as_dict(stage_output.get("classify"))):
        reasons.append("an invoice of ours is nobody's document")

    # --- P0#3 in-TX validation against CURRENT db state ---------------------- #
    if client_id is None and company_id is None:
        reasons.append("no_target_client (decision requires human to pick a client or company)")
    if client_id is not None:
        crow = await conn.fetchrow("SELECT id, deleted_at FROM clients WHERE id = $1", client_id)
        if crow is None:
            reasons.append(f"client {client_id} does not exist")
        elif crow["deleted_at"] is not None:
            reasons.append(f"client {client_id} is soft-deleted (deleted_at set)")
    elif practice_id is not None:
        reasons.append(f"practice {practice_id} requires a target client_id")

    # practice.client_id must match the target client (cross-client orphan guard).
    if practice_id is not None and client_id is not None:
        prow = await conn.fetchrow(
            "SELECT id, client_id, documents FROM practices WHERE id = $1 FOR UPDATE",
            practice_id,
        )
        if prow is None:
            reasons.append(f"practice {practice_id} does not exist")
        elif prow["client_id"] != client_id:
            reasons.append(
                f"practice {practice_id}.client_id={prow['client_id']} != target client {client_id}"
            )

    # Company target validation (+ link check when combined with client_id).
    if company_id is not None:
        comprow = await conn.fetchrow(
            "SELECT id, status FROM companies WHERE id = $1",
            company_id,
        )
        if comprow is None:
            reasons.append(f"company {company_id} does not exist")
        elif str(comprow["status"] or "").lower() == "deleted":
            reasons.append(f"company {company_id} is deleted")
        elif client_id is not None:
            link_row = await conn.fetchrow(
                """
                SELECT 1 AS ok
                FROM client_company_links
                WHERE client_id = $1 AND company_id = $2
                LIMIT 1
                """,
                client_id,
                company_id,
            )
            if link_row is None:
                reasons.append(f"company {company_id} is not linked to client {client_id}")

    # family_member (if any) must belong to the client.
    fam_id = payload.get("family_member_id")
    if fam_id is not None and client_id is not None:
        frow = await conn.fetchrow(
            "SELECT client_id FROM client_family_members WHERE id = $1", fam_id
        )
        if frow is None or frow["client_id"] != client_id:
            reasons.append(f"family_member {fam_id} does not belong to client {client_id}")

    # Proposal must still be in a claimable/approvable state (not already terminal).
    cur_status = p.get("status")
    if cur_status not in ("review_pending", "review_claimed"):
        reasons.append(f"proposal status '{cur_status}' is not approvable")

    # Delivery locks the practice/company before the client. Keep that order here.
    holder_issue = await _check_kitas_review_target(plan, conn)
    if holder_issue:
        reasons.append(holder_issue)

    # Idempotency probe(s)
    if client_id is not None:
        exrow = await conn.fetchrow(
            """
            SELECT id FROM documents
            WHERE client_id = $1 AND intake_idempotency_key = $2
            """,
            client_id,
            idem_key,
        )
        if exrow is not None:
            plan.existing_doc_id = exrow["id"]
    if company_id is not None and not reasons:
        plan.existing_company_doc_id = await _probe_existing_company_document(
            conn, company_id, idem_key
        )

    plan.blocked = bool(reasons)
    plan.block_reasons = reasons

    # --- Build the would-write ops (only meaningful when not blocked) -------- #
    if not plan.blocked:
        if client_id is not None:
            if plan.existing_doc_id is not None:
                plan.ops.append(
                    WriteOp(
                        table="documents",
                        verb="UPSERT",
                        values={
                            "client_id": client_id,
                            "intake_idempotency_key": idem_key,
                            "existing_doc_id": plan.existing_doc_id,
                        },
                        note="idempotent: document already exists for (client, key) → no-op, reuse doc_id",
                    )
                )
            else:
                plan.ops.append(
                    WriteOp(
                        table="documents",
                        verb="UPSERT",
                        values={
                            "client_id": client_id,
                            "document_type": payload["document_type"],
                            "document_category": payload["document_category"],
                            "file_name": payload["file_name"],
                            "file_id": payload["file_id"],
                            "practice_id": practice_id,
                            "status": "received",
                            "storage_type": "google_drive",
                            "ocr_status": "completed",  # P0#8: preserve FASE-3 OCR
                            "intake_idempotency_key": idem_key,
                            "intake_proposal_id": proposal_id,
                            **(
                                {"client_visible": explicit_visible}
                                if explicit_visible is not None
                                else {}
                            ),
                        },
                        note="INSERT … ON CONFLICT (client_id, intake_idempotency_key) DO UPDATE RETURNING id (P0#2 always returns doc_id)",
                    )
                )
        if company_id is not None:
            if plan.existing_company_doc_id is not None:
                plan.ops.append(
                    WriteOp(
                        table="company_documents",
                        verb="UPSERT",
                        values={
                            "company_id": company_id,
                            "intake_idempotency_key": idem_key,
                            "existing_company_doc_id": plan.existing_company_doc_id,
                        },
                        note="idempotent: company document already exists for (company, key) → reuse id",
                    )
                )
            else:
                plan.ops.append(
                    WriteOp(
                        table="company_documents",
                        verb="UPSERT",
                        values={
                            "company_id": company_id,
                            "document_type": payload["document_type"],
                            "document_subtype": payload["document_category"],
                            "document_number": payload.get("document_number"),
                            "file_name": payload["file_name"],
                            "google_drive_file_id": payload["file_id"],
                            "status": "active",
                            "storage_type": "google_drive",
                            "intake_idempotency_key": idem_key,
                            "intake_proposal_id": proposal_id,
                            **(
                                {"client_visible": explicit_visible}
                                if explicit_visible is not None
                                else {}
                            ),
                        },
                        note="schema-aware UPSERT into company_documents",
                    )
                )
        if practice_id is not None and client_id is not None:
            plan.ops.append(
                WriteOp(
                    table="practices.documents[]",
                    verb="APPEND_JSON",
                    values={
                        "practice_id": practice_id,
                        "name": payload["document_type"],
                        "file_id": payload["file_id"],
                        "uploaded_by": committed_by,
                        "status": "received",
                    },
                    note="SELECT … FOR UPDATE + dedup by file_id/doc_id (P0#6)",
                )
            )
        plan.ops.append(
            WriteOp(
                table="intake_corrections",
                verb="INSERT",
                values={
                    "queue_id": queue_id,
                    "decision": decision,
                    "outcome": "approved|corrected|auto_committed",
                    "verified_by": committed_by,
                    "fields_observed": sorted(set(original_fields) | set(human_field_overrides)),
                },
                note=(
                    "one idempotent row per non-null approved/corrected field + "
                    "decision-level __entity__ if client overridden (design §5)"
                ),
            )
        )

    return plan


# --------------------------------------------------------------------------- #
# Structured HITL evidence — local-only learning loop (FASE 4.5 / 5C).
# --------------------------------------------------------------------------- #
def _field_value_and_confidence(raw: Any) -> tuple[Any, float | None]:
    """Unwrap the extractor's ``{value, confidence, source_page}`` field shape."""
    if not isinstance(raw, dict) or "value" not in raw:
        return raw, None
    confidence = raw.get("confidence")
    return raw.get("value"), (
        float(confidence)
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
        else None
    )


def _normalise_feedback_value(value: Any) -> Any:
    """Normalise harmless formatting before deciding approved vs corrected."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return [_normalise_feedback_value(item) for item in value]
    if isinstance(value, dict):
        return {
            str(key): _normalise_feedback_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    return value


def _feedback_text(value: Any) -> str | None:
    """Serialize one local-only feedback value deterministically into TEXT."""
    value = _normalise_feedback_value(value)
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _correction_evidence_rows(
    plan: CommitPlan,
    *,
    advance_to: str,
) -> list[dict[str, Any]]:
    """Build field-level ground truth for a successful human or auto commit.

    Null fields that nobody touched are excluded: counting them as successes
    would inflate accuracy even when the model simply missed information.  A
    human override to/from null is still recorded because it is explicit.
    """
    is_auto = advance_to == "auto_routed"
    field_names = sorted(set(plan.original_fields) | set(plan.human_field_overrides))
    rows: list[dict[str, Any]] = []
    for field_name in field_names:
        ai_value, ai_confidence = _field_value_and_confidence(plan.original_fields.get(field_name))
        explicitly_overridden = field_name in plan.human_field_overrides
        if explicitly_overridden:
            human_value, _ = _field_value_and_confidence(plan.human_field_overrides[field_name])
        else:
            human_value = ai_value

        if ai_value is None and human_value is None and not explicitly_overridden:
            continue

        if is_auto:
            outcome = "auto_committed"
        elif _normalise_feedback_value(ai_value) == _normalise_feedback_value(human_value):
            outcome = "approved"
        else:
            outcome = "corrected"
        rows.append(
            {
                "field_name": str(field_name),
                "ai_value": _feedback_text(ai_value),
                "human_value": _feedback_text(human_value),
                "ai_confidence": ai_confidence,
                "outcome": outcome,
                "model_id": plan.extraction_model,
                "stage": "extract",
                "rule_passed": plan.validation_passed,
            }
        )

    # Decision-level entity correction is the highest-value routing signal.
    if not is_auto and plan.original_client_id != plan.client_id:
        rows.append(
            {
                "field_name": "__entity__",
                "ai_value": _feedback_text(plan.original_client_id),
                "human_value": _feedback_text(plan.client_id),
                "ai_confidence": plan.entity_confidence,
                "outcome": "corrected",
                "model_id": "entity-resolution",
                "stage": "route",
                "rule_passed": None,
            }
        )
    if not is_auto and plan.original_company_id != plan.company_id:
        rows.append(
            {
                "field_name": "__company__",
                "ai_value": _feedback_text(plan.original_company_id),
                "human_value": _feedback_text(plan.company_id),
                "ai_confidence": plan.entity_confidence,
                "outcome": "corrected",
                "model_id": "entity-resolution",
                "stage": "route",
                "rule_passed": None,
            }
        )

    # Preserve a document-level denominator even for an intentionally fieldless
    # proposal (for example an unknown document routed manually).
    if not rows:
        rows.append(
            {
                "field_name": "__document__",
                "ai_value": _feedback_text(plan.doc_type),
                "human_value": _feedback_text(plan.doc_type),
                "ai_confidence": None,
                "outcome": "auto_committed" if is_auto else "approved",
                "model_id": plan.extraction_model,
                "stage": "route",
                "rule_passed": plan.validation_passed,
            }
        )
    return rows


async def _record_commit_corrections(
    conn: asyncpg.Connection,
    plan: CommitPlan,
    *,
    advance_to: str,
) -> int:
    """Persist idempotent field feedback in the same transaction as the commit."""
    if plan.queue_id is None or re.fullmatch(r"[0-9a-fA-F]{64}", plan.blob_hash) is None:
        logger.warning(
            "intake.corrections.skipped proposal=%s queue=%s invalid_evidence_key",
            plan.proposal_id,
            plan.queue_id,
        )
        return 0

    inserted = 0
    for row in _correction_evidence_rows(plan, advance_to=advance_to):
        correction_id = await conn.fetchval(
            """
            INSERT INTO intake_corrections (
                queue_id, blob_hash, doc_type, field_name, source,
                ai_value, human_value, ai_confidence, outcome,
                model_id, model_version, stage, rule_passed, verified_by
            )
            SELECT $1, $2::char(64), $3, $4, $5,
                   $6, $7, $8, $9,
                   $10, $11, $12, $13, $14
            WHERE NOT EXISTS (
                SELECT 1
                FROM intake_corrections
                WHERE queue_id = $1
                  AND field_name = $4
                  AND outcome = $9
                  AND ai_value IS NOT DISTINCT FROM $6
                  AND human_value IS NOT DISTINCT FROM $7
                  AND model_version IS NOT DISTINCT FROM $11
            )
            RETURNING id
            """,
            plan.queue_id,
            plan.blob_hash.lower(),
            plan.doc_type or "unknown",
            row["field_name"],
            (plan.source or "unknown")[:8],
            row["ai_value"],
            row["human_value"],
            row["ai_confidence"],
            row["outcome"],
            row["model_id"],
            plan.pipeline_version,
            row["stage"],
            row["rule_passed"],
            plan.committed_by,
        )
        inserted += int(correction_id is not None)

    logger.info(
        "intake.corrections.recorded proposal=%s queue=%s inserted=%d",
        plan.proposal_id,
        plan.queue_id,
        inserted,
    )
    return inserted


# --------------------------------------------------------------------------- #
# write_client_document — PURE-DB writer (P0#8). Real path only (5C).
# --------------------------------------------------------------------------- #
def confine_addresses(
    payload: dict[str, Any], proposal_id: int | None = None
) -> tuple[str | None, str | None]:
    """Return the payload's ``(file_url, google_drive_file_url)`` confined to its file.

    An address that names a Drive id other than the payload's own non-empty
    ``file_id``, or any Drive id when there is no ``file_id``, is dropped (None).
    An address naming no Drive id is kept. No Drive call: the writers run inside
    the commit transaction.
    """
    file_id = payload.get("file_id")
    confined: list[str | None] = []
    for name in ("file_url", "google_drive_file_url"):
        address = payload.get(name)
        runs = address_drive_ids(address)
        if runs and (not file_id or any(run != file_id for run in runs)):
            logger.warning("intake address dropped: proposal=%s field=%s", proposal_id, name)
            address = None
        confined.append(address)
    return confined[0], confined[1]


async def write_client_document(
    conn: asyncpg.Connection,
    client_id: int,
    payload: dict[str, Any],
    *,
    proposal_id: int | None,
    idempotency_key: str,
    registration_source: str = "intake",
) -> int:
    """Pure-DB document writer — extracted from create_document, side-effects removed.

    P0#8: NO OCR dispatch, NO portal notify, NO cache invalidation here (those are
    post-commit / non-transactional). NEVER resets ocr_status from completed→pending.
    P0#2: UPSERT on (client_id, intake_idempotency_key) ALWAYS RETURNING the canonical
    doc_id; a re-commit of the same intake instance is a no-op that returns the same id.

    Intake commits retain their feature flag. Operator repairs may supply a null
    proposal only with explicit hidden, OCR-skipped repair provenance.
    """
    if proposal_id is None:
        provenance = _as_dict(payload.get("notes"))
        if (
            registration_source != "drive-repair-v1"
            or provenance.get("source") != registration_source
            or re.fullmatch(r"[0-9a-f]{64}", str(provenance.get("evidence_sha256", ""))) is None
            or not provenance.get("original_parent_id")
            or not (
                (provenance.get("move_status") == "pending" and provenance.get("planned_target_id"))
                or (
                    provenance.get("move_status") == "not_planned"
                    and provenance.get("planned_target_id") is None
                )
            )
            or payload.get("client_visible") is not False
            or payload.get("ocr_status") != "skipped"
        ):
            raise ValueError("REPAIR_PROVENANCE_REQUIRED")
    # ocr_status column may not exist in every environment (absent in nuzantara_dev).
    has_ocr = await conn.fetchval(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_name='documents' AND column_name='ocr_status'"
    )
    if proposal_id is None and not has_ocr:
        raise ValueError("REPAIR_OCR_SCHEMA_REQUIRED")
    # Explicit visibility: None = the column is not named, so the database
    # DEFAULT applies exactly as before. A value is written in this SAME INSERT.
    # ON CONFLICT below leaves an existing row alone: a re-commit never
    # re-publishes a hidden row, nor hides one that staff opened.
    client_visible = payload.get("client_visible")
    visible_column = "" if client_visible is None else ", client_visible"
    visible_args = [] if client_visible is None else [bool(client_visible)]
    file_url, google_drive_file_url = confine_addresses(payload, proposal_id)
    if has_ocr:
        visible_value = "" if client_visible is None else ", $14"
        doc_id = await conn.fetchval(
            f"""
            INSERT INTO documents (
                client_id, document_type, document_category,
                file_name, file_id, file_url, google_drive_file_url,
                notes, family_member_id, practice_id,
                status, storage_type, ocr_status,
                intake_idempotency_key, intake_proposal_id{visible_column}
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'received','google_drive',$11,$12,$13{visible_value})
            ON CONFLICT (client_id, intake_idempotency_key)
                WHERE intake_idempotency_key IS NOT NULL
            DO UPDATE SET updated_at = now()
            RETURNING id
            """,
            client_id,
            payload["document_type"],
            payload.get("document_category"),
            payload.get("file_name"),
            payload.get("file_id"),
            file_url,
            google_drive_file_url,
            payload.get("notes"),
            payload.get("family_member_id"),
            payload.get("practice_id"),
            payload.get("ocr_status", "completed"),  # preserve FASE-3 OCR (P0#8)
            idempotency_key,
            proposal_id,
            *visible_args,
        )
    else:
        visible_value = "" if client_visible is None else ", $13"
        doc_id = await conn.fetchval(
            f"""
            INSERT INTO documents (
                client_id, document_type, document_category,
                file_name, file_id, file_url, google_drive_file_url,
                notes, family_member_id, practice_id,
                status, storage_type,
                intake_idempotency_key, intake_proposal_id{visible_column}
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,'received','google_drive',$11,$12{visible_value})
            ON CONFLICT (client_id, intake_idempotency_key)
                WHERE intake_idempotency_key IS NOT NULL
            DO UPDATE SET updated_at = now()
            RETURNING id
            """,
            client_id,
            payload["document_type"],
            payload.get("document_category"),
            payload.get("file_name"),
            payload.get("file_id"),
            file_url,
            google_drive_file_url,
            payload.get("notes"),
            payload.get("family_member_id"),
            payload.get("practice_id"),
            idempotency_key,
            proposal_id,
            *visible_args,
        )
    if doc_id is None:  # P0#2: must always return a canonical id
        raise RuntimeError("write_client_document: UPSERT returned no doc_id")
    return int(doc_id)


async def _has_company_intake_unique_index(conn: asyncpg.Connection) -> bool:
    """True only if ``company_documents`` has the exact partial unique index required by ON CONFLICT."""
    rows = await conn.fetch(
        """
        SELECT pg_get_expr(i.indpred, i.indrelid) AS pred,
               ARRAY(
                   SELECT a.attname::text
                   FROM unnest(i.indkey) WITH ORDINALITY AS k(attnum, ord)
                   JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = k.attnum
                   ORDER BY k.ord
               ) AS cols
        FROM pg_index i
        JOIN pg_class t ON t.oid = i.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        WHERE t.relname = 'company_documents'
          AND (n.nspname = current_schema() OR n.nspname LIKE 'pg_temp%')
          AND i.indisunique
          AND i.indisvalid
        """
    )
    for row in rows:
        cols = list(row["cols"] or [])
        pred_norm = " ".join(str(row["pred"] or "").lower().split())
        if cols == ["company_id", "intake_idempotency_key"] and (
            "intake_idempotency_key is not null" in pred_norm
        ):
            return True
    return False


async def write_company_document(
    conn: asyncpg.Connection,
    company_id: int,
    payload: dict[str, Any],
    *,
    proposal_id: int | None,
    idempotency_key: str,
    committed_by: str,
) -> int:
    """Pure-DB writer for ``company_documents``, schema-aware across dev and PROD.

    PROD carries 38 columns (including ``intake_idempotency_key``,
    ``intake_proposal_id``, ``ocr_status``, ``storage_type``, and
    ``client_visible``), whereas ``nuzantara_dev`` / ``nuzantara_test`` carry
    the 25 base columns. Concurrent commits serialize on an advisory transaction
    lock keyed by ``(company_id, idempotency_key)``, falling back to the
    ``[intake_key:...]`` marker in ``notes`` when ``intake_idempotency_key`` is
    absent.
    """
    cols = await _company_documents_columns(conn)
    has_idem_idx = False
    if "intake_idempotency_key" in cols:
        has_idem_idx = await _has_company_intake_unique_index(conn)

    await conn.execute(
        "SELECT pg_advisory_xact_lock(742019, hashtext($1))",
        f"{company_id}:{idempotency_key}",
    )
    existing_id = await _probe_existing_company_document(conn, company_id, idempotency_key)
    if existing_id is not None:
        return existing_id

    raw_notes = payload.get("notes")
    if "intake_idempotency_key" in cols:
        notes_value = raw_notes
    else:
        marker = _intake_company_marker(idempotency_key)
        notes_value = f"{raw_notes} {marker}".strip() if raw_notes else marker

    file_url, google_drive_file_url = confine_addresses(payload, proposal_id)
    col_values: list[tuple[str, Any]] = [
        ("company_id", company_id),
        ("document_type", payload["document_type"]),
        ("file_name", payload.get("file_name")),
        ("google_drive_file_id", payload.get("file_id")),
        ("google_drive_file_url", google_drive_file_url or file_url),
        ("notes", notes_value),
        ("uploaded_by", committed_by),
        ("status", "active"),
        ("is_verified", False),
    ]
    if "document_subtype" in cols:
        col_values.append(("document_subtype", payload.get("document_category")))
    if "document_number" in cols:
        col_values.append(("document_number", payload.get("document_number")))
    if "storage_type" in cols:
        col_values.append(("storage_type", "google_drive"))
    if "ocr_status" in cols:
        col_values.append(("ocr_status", payload.get("ocr_status", "completed")))
    if "intake_idempotency_key" in cols:
        col_values.append(("intake_idempotency_key", idempotency_key))
    if "intake_proposal_id" in cols and proposal_id is not None:
        col_values.append(("intake_proposal_id", proposal_id))
    if "client_visible" in cols and payload.get("client_visible") is not None:
        col_values.append(("client_visible", bool(payload["client_visible"])))

    col_parts = [name for name, _ in col_values]
    ph_parts = [f"${i}" for i in range(1, len(col_values) + 1)]
    if "created_at" in cols:
        col_parts.append("created_at")
        ph_parts.append("now()")
    if "updated_at" in cols:
        col_parts.append("updated_at")
        ph_parts.append("now()")
    col_sql = ", ".join(col_parts)
    ph_sql = ", ".join(ph_parts)
    args = [val for _, val in col_values]

    conflict_sql = ""
    if "intake_idempotency_key" in cols and has_idem_idx:
        update_expr = (
            "updated_at = now()" if "updated_at" in cols else "status = company_documents.status"
        )
        conflict_sql = (
            "\n            ON CONFLICT (company_id, intake_idempotency_key)"
            "\n                WHERE intake_idempotency_key IS NOT NULL"
            f"\n            DO UPDATE SET {update_expr}"
        )

    company_doc_id = await conn.fetchval(
        f"""
        INSERT INTO company_documents ({col_sql})
        VALUES ({ph_sql}){conflict_sql}
        RETURNING id
        """,
        *args,
    )
    if company_doc_id is None:
        raise RuntimeError("write_company_document: INSERT returned no company_doc_id")
    return int(company_doc_id)


# --------------------------------------------------------------------------- #
# execute_commit — dry-run (5B) or real (5C, flag-gated)
# --------------------------------------------------------------------------- #
async def execute_commit(
    plan: CommitPlan,
    conn: asyncpg.Connection,
    *,
    dry_run: bool = True,
    advance_from: str = "review_claimed",
    advance_to: str = "routed",
    enrich: bool = True,
) -> CommitResult:
    """Execute (or simulate) the commit plan.

    dry_run=True (FASE 5B default): logs the plan, writes ONE
    ``intake_commit_audit(dry_run=true)`` row, and returns without touching the CRM.
    Never advances the proposal/queue to a terminal state (P0#9).

    dry_run=False (FASE 5C): requires INTAKE_WRITER_ENABLED — otherwise raises
    WriterDisabledError BEFORE any write. The real atomic path is implemented but
    NOT exercised in 5B.

    ``advance_from`` / ``advance_to`` select the proposal transition on a real
    commit: the human approve path uses the defaults (``review_claimed`` →
    ``routed``); the LEVA-2 auto-attach path passes ``review_pending`` →
    ``auto_routed`` (a never-claimed proposal committed by the system).
    """
    would_write = [op.__dict__ for op in plan.ops]

    # Blocked plan (P0#3): record + refuse, regardless of dry/real.
    if plan.blocked:
        audit_id = await _write_audit(
            conn,
            plan,
            dry_run=dry_run,
            outcome="blocked",
            doc_id=None,
            error="; ".join(plan.block_reasons),
        )
        logger.warning(
            "intake.writer.blocked proposal=%s reasons=%s",
            plan.proposal_id,
            plan.block_reasons,
        )
        return CommitResult(
            proposal_id=plan.proposal_id,
            dry_run=dry_run,
            outcome="blocked",
            audit_id=audit_id,
            would_write=would_write,
            block_reasons=plan.block_reasons,
            company_id=plan.company_id,
        )

    if dry_run:
        audit_id = await _write_audit(conn, plan, dry_run=True, outcome="dry_run", doc_id=None)
        logger.info(
            "intake.writer.DRY_RUN proposal=%s client=%s company=%s practice=%s doc_type=%s ops=%d "
            "(would write, NOTHING committed)",
            plan.proposal_id,
            plan.client_id,
            plan.company_id,
            plan.practice_id,
            plan.doc_type,
            len(plan.ops),
        )
        return CommitResult(
            proposal_id=plan.proposal_id,
            dry_run=True,
            outcome="dry_run",
            audit_id=audit_id,
            would_write=would_write,
            company_id=plan.company_id,
        )

    # --- REAL path (FASE 5C) — flag-gated, NOT reachable in 5B -------------- #
    if not writer_enabled():
        raise WriterDisabledError(
            "INTAKE_WRITER_ENABLED is OFF — real CRM commit refused (FASE 5B is dry-run only)."
        )

    # The real atomic TX (5C). The caller MUST wrap this in `async with
    # conn.transaction()` — every write below (document UPSERT, practice append,
    # proposal advancement, audit row) lands in the SAME transaction. If ANY step
    # raises, the enclosing transaction unwinds ALL of them atomically: no orphan
    # document without a routed proposal, no routed proposal without its document
    # (panel Q3 — the load-bearing failure mode). We re-raise (never swallow) so the
    # caller's `transaction()` rolls back; the audit `failed` row below is written on
    # a SEPARATE connection so it survives the rollback as forensic evidence.
    try:
        doc_id: int | None = None
        if plan.client_id is not None:
            doc_id = await write_client_document(
                conn,
                plan.client_id,
                plan.payload,
                proposal_id=plan.proposal_id,
                idempotency_key=plan.idempotency_key,
            )
            if plan.practice_id is not None:
                await _append_practice_document(conn, plan, doc_id)

        company_doc_id: int | None = None
        if plan.company_id is not None:
            company_doc_id = await write_company_document(
                conn,
                plan.company_id,
                plan.payload,
                proposal_id=plan.proposal_id,
                idempotency_key=plan.idempotency_key,
                committed_by=plan.committed_by,
            )

        # Client-card enrichment — in the SAME TX as the document write. The passport
        # number/expiry, KITAS expiry, NPWP, NIB etc. extracted by FASE-3 feed the
        # client's profile (renewal-alert clock, identity fields). Conservative:
        # skips archive-only (client_id None), unknown doc_types, and absent fields.
        enriched: dict[str, Any] = {}
        # A relative's paper says nothing of the client: none of it goes on the card.
        if plan.client_id is not None and enrich and plan.payload.get("family_member_id") is None:
            try:
                async with conn.transaction():
                    enriched = await enrich_client_from_extracted_fields(
                        conn,
                        plan.client_id,
                        plan.doc_type,
                        plan.payload.get("extracted_fields"),
                    )
            except Exception:
                logger.warning(
                    "intake.writer: client enrichment failed for proposal=%s client=%s — "
                    "document commit proceeds without card update",
                    plan.proposal_id,
                    plan.client_id,
                    exc_info=True,
                )
                enriched = {}
        # F1 fill-only conflicts (client_enricher.py): surface loudly — the doc
        # carried an identifier that disagrees with the client's card and was
        # deliberately NOT written. Column names only, never the values (Law 2).
        skipped_conflicts = enriched.pop("_skipped_conflicts", None)
        if skipped_conflicts:
            logger.warning(
                "intake.writer.enrichment_conflict_skipped proposal=%s columns=%s",
                plan.proposal_id,
                skipped_conflicts,
            )
        enriched_columns = sorted(enriched.keys()) if enriched else None
        # Learning evidence is part of the same atomic commit: a document cannot
        # become routed without also contributing its approved/corrected labels.
        # The INSERT is idempotent, so re-committing the same intake instance does
        # not inflate the measured acceptance rate.
        correction_count = await _record_commit_corrections(
            conn,
            plan,
            advance_to=advance_to,
        )
        # Proposal advancement to the terminal state — in the SAME TX as the
        # writes. P0#9 inverse: the DRY-RUN path never advances; the REAL path advances
        # exactly once, atomically with the document it routed. ``advance_from``/
        # ``advance_to`` distinguish human (review_claimed→routed) from auto-attach
        # (review_pending→auto_routed).
        await advance_proposal(
            conn, plan.proposal_id, from_status=advance_from, target_status=advance_to
        )
        audit_id = await _write_audit(
            conn,
            plan,
            dry_run=False,
            outcome="committed",
            doc_id=doc_id,
            enriched_columns=enriched_columns,
            company_doc_id=company_doc_id,
        )
        logger.info(
            "intake.writer.COMMITTED proposal=%s client=%s doc=%s company=%s company_doc=%s "
            "practice=%s enriched=%s corrections=%d (real write)",
            plan.proposal_id,
            plan.client_id,
            doc_id,
            plan.company_id,
            company_doc_id,
            plan.practice_id,
            sorted(enriched.keys()) if enriched else [],
            correction_count,
        )
        return CommitResult(
            proposal_id=plan.proposal_id,
            dry_run=False,
            outcome="committed",
            doc_id=doc_id,
            practice_id=plan.practice_id,
            audit_id=audit_id,
            would_write=would_write,
            company_id=plan.company_id,
            company_doc_id=company_doc_id,
        )
    except Exception as exc:
        # The enclosing transaction WILL roll back doc/practice/proposal/audit. Surface
        # the failure loudly; the caller decides whether to record a forensic `failed`
        # audit row out-of-band (it cannot live in this TX — it would roll back too).
        logger.error("intake.writer.failed proposal=%s err=%s", plan.proposal_id, exc)
        raise


def _load_json_list(value: Any) -> list[Any]:
    """Decode a jsonb column to a Python list, codec-agnostic.

    asyncpg returns jsonb as a decoded object ONLY if the pool registered a json
    codec; on a plain pool (the production backend pool + the test pool) it returns
    the raw TEXT. ``list("[]")`` would then iterate characters — the double-encoding
    trap (see cicatrix discovery_jsonb_double_encoding_systemic). Always parse a str.
    """
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _is_json_object(value: Any) -> bool:
    """True when a jsonb cell holds a JSON object (e.g. an issued invoice).

    ``practices.documents`` starts as a list, but issuing an invoice replaces it
    with ``{"invoice": ...}`` (``invoice_service.py``). Decoding a raw ``str``
    first (as :func:`_load_json_list` does) keeps codec and codec-less pools
    honest: an object must never be flattened to ``[]`` and overwritten.
    """
    if isinstance(value, dict):
        return True
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, str):
                parsed = json.loads(parsed)
            return isinstance(parsed, dict)
        except (ValueError, TypeError):
            return False
    return False


async def _append_practice_document(
    conn: asyncpg.Connection, plan: CommitPlan, doc_id: int
) -> None:
    """P0#6: FOR UPDATE the practice, dedup membership by file_id, append. (5C path.)

    ``practices.documents`` has two shapes: the membership list, or the
    ``{"invoice": ...}`` object written when an invoice is issued. When the
    practice holds an object, leave ``practices.documents`` untouched (no UPDATE
    on ``practices``), reconcile the document-to-practice link on
    ``documents.practice_id`` in the same transaction, and call
    ``invalidate_crm_stats()`` before returning. Because :func:`write_client_document`
    resolves ``ON CONFLICT (client_id, intake_idempotency_key)`` with ``DO UPDATE``
    on ``updated_at`` only, an existing ``documents`` row may still hold
    ``practice_id IS NULL`` (set to ``plan.practice_id`` here) or another practice
    (raises ``RuntimeError`` so the whole commit rolls back instead of silently
    losing the link). The link is also recorded on ``intake_commit_audit.practice_id``.
    """
    prow = await conn.fetchrow(
        "SELECT documents FROM practices WHERE id = $1 FOR UPDATE", plan.practice_id
    )
    if prow is None:
        raise RuntimeError(f"practice {plan.practice_id} vanished mid-TX")
    if _is_json_object(prow["documents"]):
        drow = await conn.fetchrow("SELECT practice_id FROM documents WHERE id = $1", doc_id)
        if drow is None:
            raise RuntimeError(f"document {doc_id} vanished mid-TX")
        linked_practice_id = drow["practice_id"]
        if linked_practice_id is None:
            await conn.execute(
                "UPDATE documents SET practice_id=$2,updated_at=now() "
                "WHERE id=$1 AND practice_id IS NULL",
                doc_id,
                plan.practice_id,
            )
        elif linked_practice_id != plan.practice_id:
            raise RuntimeError(
                f"document {doc_id} linked to practice {linked_practice_id}, "
                f"not {plan.practice_id} mid-TX"
            )
        await invalidate_crm_stats()  # F32
        return
    documents = _load_json_list(prow["documents"])
    file_id = plan.payload.get("file_id")
    if any(isinstance(d, dict) and d.get("drive_file_id") == file_id for d in documents):
        return  # already linked — idempotent
    documents.append(
        {
            "name": plan.payload["document_type"],
            "drive_file_id": file_id,
            "uploaded_by": plan.committed_by,
            "status": "received",
            "doc_id": doc_id,
        }
    )
    # ::text::jsonb — the app pools DO register a jsonb codec (encoder=json.dumps,
    # app/core/database.py) despite the stale claim this comment used to make.
    # A param inferred as jsonb would get the pre-serialized string dumped AGAIN
    # and land as a jsonb string scalar (practices.documents had 150 polluted
    # rows, live-probe 2026-07-16). Typing the param as text makes the server
    # parse it into an object; json.dumps stays because a raw list would
    # otherwise need the codec's own encoder, which has no default= handler.
    await conn.execute(
        "UPDATE practices SET documents = $1::text::jsonb, updated_at = NOW() WHERE id = $2",
        json.dumps(documents),
        plan.practice_id,
    )
    await invalidate_crm_stats()  # F32


# --------------------------------------------------------------------------- #
# advance_proposal — terminal state transition (real path only, 5C)
# --------------------------------------------------------------------------- #
async def advance_proposal(
    conn: asyncpg.Connection,
    proposal_id: int,
    *,
    from_status: str = "review_claimed",
    target_status: str = "routed",
) -> None:
    """Move a proposal to its terminal success state and release the claim.

    Called ONLY on the real (dry_run=False) commit path, inside the same TX as the
    document write. Both terminals live in the chk_rp_status CHECK:

    * human approve: ``review_claimed`` → ``routed`` (the default).
    * LEVA-2 auto-attach: ``review_pending`` → ``auto_routed`` (a never-claimed
      proposal the system committed without a human; ``auto_routed`` keeps the
      audit trail able to tell machine commits apart from human ones).

    Idempotent-by-guard: the WHERE only matches a proposal still in ``from_status``,
    so a re-run (or a concurrent winner) is a no-op rather than a double-advance. The
    lease columns are cleared because a terminal proposal is held by no reviewer.
    """
    await conn.execute(
        """
        UPDATE document_routing_proposal
           SET status = $3,
               lease_owner = NULL,
               lease_expires_at = NULL,
               claim_token = NULL
         WHERE id = $1
           AND status = $2
        """,
        proposal_id,
        from_status,
        target_status,
    )


# --------------------------------------------------------------------------- #
# _revert_document_enrichment — CAS de-enrichment on rollback (F2b, design §8)
# --------------------------------------------------------------------------- #
async def _revert_document_enrichment(
    conn: asyncpg.Connection,
    *,
    client_id: int,
    doc_type: str | None,
    extracted_fields: dict[str, Any],
    enriched_columns: list[Any],
) -> list[str]:
    """Revert IDENTIFIER columns a rolled-back document enriched — CAS, never a guess.

    Only touches ``_IDENTITY_FILL_ONLY_COLUMNS`` (passport_number/kitas_number/
    npwp/nib): non-identifier enriched columns (full_name/dates/nationality) are
    intentionally left alone (low mis-attribution risk, higher ambiguity for what
    "revert" even means for a name — out of scope, design doc F2 note).

    CAS semantics: a column is nulled out ONLY if the client's CURRENT value still
    normalizes to what THIS document wrote (``compare-and-swap`` on the value, not
    a blind revert). If a human correction or a later document changed it since,
    that newer truth must survive the rollback — skip with a warning instead.
    """
    identifier_cols = [
        c for c in enriched_columns if isinstance(c, str) and c in _IDENTITY_FILL_ONLY_COLUMNS
    ]
    if not identifier_cols:
        return []

    mapping = ENRICHMENT_MAP.get(doc_type or "") or []
    col_to_extract_key = {column: extract_key for extract_key, column, _coerce in mapping}
    col_to_coerce = {column: coerce for _extract_key, column, coerce in mapping}

    # Schema-drift guard (same pattern as client_enricher): only touch columns
    # that actually exist on THIS database's clients table.
    existing_cols = {
        r["column_name"]
        for r in await conn.fetch(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'clients' AND table_schema = current_schema()"
        )
    }
    fetch_cols = [c for c in (*identifier_cols, "custom_fields") if c in existing_cols]
    if not fetch_cols:
        return []
    row = await conn.fetchrow(
        f"SELECT {', '.join(fetch_cols)} FROM clients WHERE id = $1", client_id
    )
    if row is None:
        return []
    current = dict(row)

    cf = current.get("custom_fields")
    if isinstance(cf, str):
        try:
            cf = json.loads(cf)
        except (ValueError, TypeError):
            cf = {}
    if not isinstance(cf, dict):
        cf = {}
    backfill = cf.get("identity_backfill")
    cf_mutated = False

    reverted: list[str] = []
    set_parts: list[str] = []
    params: list[Any] = []
    idx = 1
    for column in identifier_cols:
        if column not in existing_cols:
            continue
        extract_key = col_to_extract_key.get(column)
        coerce = col_to_coerce.get(column)
        if extract_key is None or coerce is None:
            continue  # doc_type's map no longer carries this column — nothing to compare
        raw = _unwrap(extracted_fields.get(extract_key))
        if raw is None:
            continue
        doc_value = coerce(raw)
        if doc_value is None:
            continue
        current_value = current.get(column)
        if not current_value:
            continue  # already empty — nothing to revert
        if _normalize_for_promotion(current_value) != _normalize_for_promotion(doc_value):
            logger.warning(
                "intake.writer.deenrich_skip client=%s column=%s "
                "— current value no longer matches the rolled-back document "
                "(changed since commit, CAS miss; left untouched)",
                client_id,
                column,
            )
            continue
        set_parts.append(f"{column} = ${idx}")
        params.append(None)
        idx += 1
        reverted.append(column)

        if isinstance(backfill, dict) and isinstance(backfill.get(column), dict):
            backfill[column]["reverted"] = True
            backfill[column]["reverted_at"] = datetime.now(timezone.utc).isoformat()
            cf_mutated = True

    if not set_parts:
        return []

    if cf_mutated and "custom_fields" in existing_cols:
        # ::text::jsonb — same codec-agnostic pattern as client_enricher/writer
        # elsewhere in this module (plain pool has no jsonb codec registered).
        set_parts.append(f"custom_fields = ${idx}::text::jsonb")
        params.append(json.dumps(cf))
        idx += 1

    params.append(client_id)
    await conn.execute(
        f"UPDATE clients SET {', '.join(set_parts)}, updated_at = NOW() WHERE id = ${idx}",
        *params,
    )
    logger.warning(
        "intake.writer.deenriched client=%s columns=%s",
        client_id,
        reverted,
    )
    return reverted


# --------------------------------------------------------------------------- #
# rollback_commit — undo a committed intake instance (panel Q5 hard-prereq, 5C)
# --------------------------------------------------------------------------- #
async def rollback_commit(
    conn: asyncpg.Connection,
    *,
    client_id: int | None = None,
    company_id: int | None = None,
    idempotency_key: str,
    committed_by: str,
) -> CommitResult:
    """Reverse a previously-committed intake instance, identified by its key.

    Supports both client commits (including linked client+company commits) and
    standalone company commits (``client_id=None, company_id=<int>``).

    What it undoes, in ONE transaction (the caller wraps this in
    `async with conn.transaction()`):

    * the ``documents`` row keyed by ``(client_id, intake_idempotency_key)`` — removed;
    * any ``company_documents`` row keyed by ``(company_id, intake_idempotency_key)`` — removed;
    * its membership entry in any ``practices.documents[]`` that linked it (matched by
      the stored ``doc_id``; a practice holding an ``{"invoice": ...}`` object
      instead of a list is left untouched);
    * the originating ``document_routing_proposal`` — moved BACK to a review state so
      a reviewer can re-decide (``'routed'`` -> ``'review_claimed'``,
      ``'auto_routed'`` -> ``'review_pending'``);
    * (F2b) any IDENTIFIER column the rolled-back document's commit enriched onto
      the client's card — CAS-reverted to NULL only if unchanged.

    Idempotent: if no document matches the key, nothing is undone and the result is
    ``outcome='rolled_back', doc_id=None, company_doc_id=None``.
    """
    if client_id is None and company_id is None:
        raise ValueError("rollback_commit requires client_id or company_id")

    doc = None
    if client_id is not None:
        doc = await conn.fetchrow(
            """
            SELECT id, intake_proposal_id, practice_id
            FROM documents
            WHERE client_id = $1 AND intake_idempotency_key = $2
            """,
            client_id,
            idempotency_key,
        )

    doc_id = doc["id"] if doc else None
    proposal_id = doc["intake_proposal_id"] if doc else None
    practice_id = doc["practice_id"] if doc else None
    reverted_columns: list[str] = []

    if client_id is not None:
        audit_row = await conn.fetchrow(
            """
            SELECT proposal_id, plan FROM intake_commit_audit
            WHERE client_id = $1 AND idempotency_key = $2 AND outcome = 'committed'
            ORDER BY id DESC LIMIT 1
            """,
            client_id,
            idempotency_key,
        )
    else:
        audit_row = await conn.fetchrow(
            """
            SELECT client_id, proposal_id, plan FROM intake_commit_audit
            WHERE idempotency_key = $1
              AND outcome = 'committed'
              AND COALESCE((plan->>'company_id')::bigint, -1) = $2
            ORDER BY id DESC LIMIT 1
            """,
            idempotency_key,
            company_id,
        )
        if audit_row is not None:
            linked_cid = (
                audit_row["client_id"]
                if audit_row["client_id"] is not None
                else _coerce_optional_int(_as_dict(audit_row["plan"]).get("client_id"))
            )
            if linked_cid is not None:
                raise ValueError(
                    "Cannot run standalone company rollback on a linked client+company commit; pass client_id"
                )
    audit_plan = _as_dict(audit_row["plan"]) if audit_row is not None else {}
    effective_company_id = (
        company_id if company_id is not None else _coerce_optional_int(audit_plan.get("company_id"))
    )

    company_doc_id: int | None = None
    if effective_company_id is not None:
        company_doc_id = await _probe_existing_company_document(
            conn, effective_company_id, idempotency_key
        )
        if company_doc_id is not None and proposal_id is None:
            comp_cols = await _company_documents_columns(conn)
            if "intake_proposal_id" in comp_cols:
                proposal_id = await conn.fetchval(
                    "SELECT intake_proposal_id FROM company_documents WHERE id = $1",
                    company_doc_id,
                )
            if proposal_id is None and audit_row is not None:
                proposal_id = audit_row["proposal_id"]

    if doc_id is not None:
        # Detach from the practice membership array (match by stored doc_id).
        if practice_id is not None:
            prow = await conn.fetchrow(
                "SELECT documents FROM practices WHERE id = $1 FOR UPDATE", practice_id
            )
            if prow is not None and not _is_json_object(prow["documents"]):
                remaining = [
                    d
                    for d in _load_json_list(prow["documents"])
                    if not (isinstance(d, dict) and d.get("doc_id") == doc_id)
                ]
                await conn.execute(
                    "UPDATE practices SET documents = $1::text::jsonb, updated_at = NOW() WHERE id = $2",
                    json.dumps(remaining),
                    practice_id,
                )
        # Remove the client document itself.
        await conn.execute("DELETE FROM documents WHERE id = $1", doc_id)

    if company_doc_id is not None:
        await conn.execute("DELETE FROM company_documents WHERE id = $1", company_doc_id)

    if (doc_id is not None or company_doc_id is not None) and proposal_id is not None:
        # Re-open the proposal for re-decision. Human approve: 'routed' -> 'review_claimed'.
        # System auto-attach (F2, design doc §8): 'auto_routed' -> 'review_pending'.
        await conn.execute(
            """
            UPDATE document_routing_proposal
               SET status = CASE status
                               WHEN 'routed' THEN 'review_claimed'
                               WHEN 'auto_routed' THEN 'review_pending'
                               ELSE status
                             END
             WHERE id = $1
               AND status IN ('routed', 'auto_routed')
            """,
            proposal_id,
        )

    if doc_id is not None and client_id is not None:
        # F2b de-enrichment: undo the IDENTIFIER columns THIS document's commit wrote
        # onto the client's card.
        if audit_row is None:
            logger.warning(
                "intake.writer.deenrich_skip_legacy client=%s key=%s "
                "(no committed audit row found — nothing known to revert)",
                client_id,
                idempotency_key,
            )
        else:
            enriched_columns = audit_plan.get("enriched_columns")
            if not isinstance(enriched_columns, list) or not enriched_columns:
                logger.warning(
                    "intake.writer.deenrich_skip_legacy client=%s key=%s "
                    "(legacy audit lacks enriched_columns — nothing known to revert)",
                    client_id,
                    idempotency_key,
                )
            else:
                audit_doc_type = audit_plan.get("doc_type")
                payload_obj = audit_plan.get("payload")
                extracted_fields = (
                    payload_obj.get("extracted_fields")
                    if isinstance(payload_obj, dict)
                    and isinstance(payload_obj.get("extracted_fields"), dict)
                    else {}
                )
                reverted_columns = await _revert_document_enrichment(
                    conn,
                    client_id=client_id,
                    doc_type=audit_doc_type if isinstance(audit_doc_type, str) else None,
                    extracted_fields=extracted_fields,
                    enriched_columns=enriched_columns,
                )

    # Forensic audit ONLY when something was actually undone.
    audit_id: int | None = None
    if (doc_id is not None or company_doc_id is not None) and proposal_id is not None:
        rb_plan: dict[str, Any] = {
            "rolled_back_doc_id": doc_id,
            "reverted_enrichment_columns": reverted_columns,
        }
        if company_doc_id is not None:
            rb_plan["company_id"] = effective_company_id
            rb_plan["rolled_back_company_doc_id"] = company_doc_id
        audit_id = await conn.fetchval(
            """
            INSERT INTO intake_commit_audit (
                proposal_id, queue_id, client_id, doc_id, practice_id,
                decision, committed_by, dry_run, outcome, idempotency_key, plan, error
            ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::text::jsonb,$12)
            RETURNING id
            """,
            proposal_id,
            None,
            client_id,
            doc_id,
            practice_id,
            # decision must be NULL or one of the routing decisions (chk_ica_decision);
            # 'rollback' is an OUTCOME, not a decision — recorded via outcome='rolled_back'.
            None,
            committed_by,
            False,
            "rolled_back",
            idempotency_key,
            json.dumps(rb_plan, default=str),
            None,
        )
    logger.warning(
        "intake.writer.ROLLED_BACK client=%s company=%s key=%s doc=%s company_doc=%s "
        "proposal=%s by=%s",
        client_id,
        effective_company_id,
        idempotency_key,
        doc_id,
        company_doc_id,
        proposal_id,
        committed_by,
    )
    return CommitResult(
        proposal_id=proposal_id or 0,
        dry_run=False,
        outcome="rolled_back",
        doc_id=doc_id,
        practice_id=practice_id,
        audit_id=int(audit_id) if audit_id is not None else None,
        company_id=effective_company_id,
        company_doc_id=company_doc_id,
    )


async def _write_audit(
    conn: asyncpg.Connection,
    plan: CommitPlan,
    *,
    dry_run: bool,
    outcome: str,
    doc_id: int | None,
    error: str | None = None,
    enriched_columns: list[str] | None = None,
    company_doc_id: int | None = None,
) -> int:
    """Append one intake_commit_audit row (the ONLY write a 5B dry-run performs).

    ``enriched_columns`` (F2a, design doc §8): the COLUMN NAMES (never values —
    Law 2) the client_enricher actually wrote in this commit, e.g.
    ``["passport_number", "passport_expiry"]``. Only set on a real committed
    outcome. ``rollback_commit`` reads this back to know which identifier
    columns are eligible for CAS de-enrichment (F2b) — a row written before
    this change simply has no ``enriched_columns`` key, which rollback treats
    as "nothing known to revert" (see ``_revert_document_enrichment``).
    """
    payload = plan.to_dict()
    if enriched_columns:
        payload["enriched_columns"] = enriched_columns
    if company_doc_id is not None:
        payload["company_doc_id"] = company_doc_id
    audit_id = await conn.fetchval(
        """
        INSERT INTO intake_commit_audit (
            proposal_id, queue_id, client_id, doc_id, practice_id,
            decision, committed_by, dry_run, outcome, idempotency_key, plan, error
        ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::text::jsonb,$12)
        RETURNING id
        """,
        plan.proposal_id,
        plan.queue_id,
        plan.client_id,
        doc_id,
        plan.practice_id,
        plan.decision,
        plan.committed_by,
        dry_run,
        outcome,
        plan.idempotency_key,
        json.dumps(payload, default=str),
        error,
    )
    return int(audit_id)
