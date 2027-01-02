"""Post-commit delivery of intake documents to the canonical Kita CRM path."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import asyncpg

# The canonical projection is SHARED with the CRM dedup and every phone writer
# (backend.phone_lock) — "the same phone" has exactly one definition, so the
# round-9 F13 parity requirement holds by construction, not by mirroring.
from backend.phone_lock import (
    phone_core as _phone_core,  # noqa: F401 — re-exported for tests/siblings
)
from backend.phone_lock import phone_value_state
from backend.services.intake import crm_push
from backend.services.intake import writer as intake_writer
from backend.services.intake.client_enricher import _unwrap

logger = logging.getLogger("zantara.intake.crm_delivery")


def crm_write_key_from_env() -> str | None:
    """Return the scoped service-write key for headless intake delivery, if set."""
    for name in ("INTAKE_CRM_PUSH_WRITE_KEY", "WA_MIRROR_CRM_WRITE_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return None


def _raw_phone_state(raw: object) -> tuple[str, str | None]:
    """Classify the raw ``phone`` column for the consistency gate.

    Returns ``('absent', None)`` when the value is empty or contains no digits
    at all (free-text garbage is not a phone CLAIM); ``('usable', core)`` when
    it yields a valid core; ``('unusable', None)`` when digits are present but
    below the core threshold — a present-but-garbage phone claim that CANNOT
    cross-check the normalized value, so resolution must fail closed rather
    than trust a possibly-stale phone_normalized (Codex round 10, F11 gap 1
    residual: a raw ``"12345"`` must not be treated as raw-absent).
    """
    # Round 15, F23: delegate to THE shared primitive — this gate and the
    # upload ownership gate must classify absent/unusable identically, and a
    # second local copy is exactly the drift twin that bit here.
    return phone_value_state(raw)


# Sole-owner gate over BOTH phone columns (Codex round-8, F11 gaps): historical
# rows carry stale/missing phone_normalized (the CRM dedup code coalesces raw
# `phone` for the same reason), and ARCHIVED rows count too — the Fly resolver
# searches archived rows and can restore one, so a soft-deleted local duplicate
# is still a reachable wrong-attach vector. Comparison is on the CORE (trunk/
# country prefix stripped, mirroring ``_phone_core``): ``0812…`` and ``62812…``
# are the same owner (round-9 F13). $2 is the selected client's core.
_PHONE_DUP_OWNERS_SQL = """
SELECT COUNT(*) FROM (
  SELECT regexp_replace(COALESCE(phone_normalized, ''), '[^0-9]', '', 'g') AS dn,
         regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g') AS dr,
         regexp_replace(COALESCE(whatsapp, ''), '[^0-9]', '', 'g') AS dw
    FROM clients
   WHERE id <> $1
) t
 WHERE CASE WHEN t.dn LIKE '62%' THEN substr(t.dn, 3)
            WHEN t.dn LIKE '0%'  THEN substr(t.dn, 2)
            ELSE t.dn END = $2
    OR CASE WHEN t.dr LIKE '62%' THEN substr(t.dr, 3)
            WHEN t.dr LIKE '0%'  THEN substr(t.dr, 2)
            ELSE t.dr END = $2
    OR CASE WHEN t.dw LIKE '62%' THEN substr(t.dw, 3)
            WHEN t.dw LIKE '0%'  THEN substr(t.dw, 2)
            ELSE t.dw END = $2
"""
# ^ Round 16, F24: whatsapp is the THIRD ownership column (the Fly resolver
# and the dedup/upload gates all search it) — a co-owner known only by
# whatsapp was invisible to this sole-owner gate, and on Fly that same core
# can legitimately resolve to THAT client: the exact wrong-attach vector the
# gate exists to close. The W89 writer audit covered writers; this gate is a
# READER and needed the same third leg.


def _resolution_anchor(
    norm_val: object, raw_val: object, wa_val: object
) -> tuple[str | None, str | None, str | None]:
    """Round 17, F26: ONE coherent resolution core across all three
    ownership columns. F24 made whatsapp a VETO (a whatsapp-only co-owner
    blocks delivery) but the resolution ANCHOR still came exclusively from
    ``phone_normalized`` — a client whose only phone-ish value is whatsapp
    could never deliver at all (fail-closed but unusable, the same
    functional-gap shape F25 fixed on the upload side).

    Returns ``(reason, core, digits)``:

    - any phone-ish column in state 'unusable' → ``("unusable_phone_column:
      <cols>", None, None)`` — garbage digits cannot cross-check anything;
    - two usable cores that diverge → ``("phone_columns_diverged", None,
      None)`` — no value can prove the identity;
    - zero usable cores → ``(None, None, None)`` — plain no-phone card,
      silent fail-closed as before;
    - else ``(None, core, digits)`` where ``digits`` is the digit
      projection of the FIRST source (normalized → phone → whatsapp) whose
      core equals the anchor — the exact-digits advisory-lock key keeps
      converging with upsert-by-phone's legacy lock on that same string.
    """
    cols = (
        ("phone_normalized", norm_val),
        ("phone", raw_val),
        ("whatsapp", wa_val),
    )
    states = [(name, val, *_raw_phone_state(val)) for name, val in cols]
    unusable = [name for name, _v, state, _c in states if state == "unusable"]
    if unusable:
        return f"unusable_phone_column:{','.join(unusable)}", None, None
    cores = {c for _n, _v, state, c in states if state == "usable"}
    if len(cores) > 1:
        return "phone_columns_diverged", None, None
    if not cores:
        return None, None, None
    core = next(iter(cores))
    for _name, val, state, c in states:
        if state == "usable" and c == core:
            return None, core, re.sub(r"[^0-9]", "", str(val))
    return None, None, None  # unreachable — a usable state implies a core


def _delivery_client_visible(
    plan: intake_writer.CommitPlan, payload: dict[str, Any]
) -> bool | None:
    """Explicit visibility to send with the upload, or None = send nothing.

    ``plan_commit`` stamps ``payload['client_visible']`` for a staff-only tag
    (``recovery-v1``). The tag is re-derived here as well, so a plan assembled
    without that key (a script, a test) still delivers staff-only: this leg is
    the one that creates the row the client portal reads.
    """
    visible = payload.get("client_visible")
    if visible is None:
        visible = intake_writer.explicit_client_visible(plan.pipeline_version)
    return visible


async def _resolve_and_push_locked(
    *,
    pool: asyncpg.Pool,
    plan: intake_writer.CommitPlan,
    payload: dict[str, Any],
    queue_id: int | None,
    blob_path: str,
    mime_type: str | None,
    bearer_token: str | None,
    crm_write_key: str | None,
) -> crm_push.CrmPushResult:
    """Resolve the Fly identity and upload.

    A card mirrored from Kita is delivered to the live client with its uuid: no phone takes
    part. The rest of this text is about a card that exists only on Pro, resolved by phone
    while holding the LOCAL phone lock.

    Identity resolution is keyed on the SELECTED client's own canonical phone —
    NEVER the transport sender phone (Codex round 6, F5): a forwarder A can send
    B's document; after the reviewer assigns it to B, resolving Fly by A's phone
    would deliver B's PII to A. The committed ``plan.client_id`` is the reviewed
    identity ground truth; if that client has no phone on the local card,
    delivery fails CLOSED (identity_unresolved) rather than guessing. The name
    is used ONLY to label a fresh Fly lead (placeholder "Lead +" names skipped).

    The whole resolve→push sequence runs inside ONE local transaction holding
    ``pg_advisory_xact_lock(hashtext(<digits>))`` — the SAME key the
    upsert-by-phone endpoint takes — so lock-respecting local phone writers are
    serialized against the cross-DB resolution window (Codex round 8, F12).
    Writers that bypass the lock (direct UPDATEs) are caught best-effort by the
    post-upload divergence re-check, which flags the delivery for HITL review.

    The sole-owner gate (round 7 F11, widened round 8): the selected client
    must be the ONLY row — live or archived — owning the digits across BOTH
    ``phone_normalized`` and raw ``phone``. Any other owner → no resolution
    phone → delivery fails CLOSED. Digits-canonical comparison is stricter
    than Fly's exact-string match on purpose: formatting variants of the same
    number also fail closed. (Duplicate-phone groups are a real population:
    migration 246 recorded 622 at authoring; 41 in the post-dedup dev book,
    probed 2026-07-19; the schema deliberately has no uniqueness constraint.)
    """
    resolution_phone: str | None = None
    client_full_name: str | None = None
    phone_digits: str | None = None
    phone_core: str | None = None
    async with pool.acquire() as conn:
        async with conn.transaction():
            confirmed_id = confirmed_uuid = None
            holder = payload.get("kita_holder")  # a KITAS carries its own confirmation, below
            if plan.client_id is not None and holder is None:
                card_uuid = await conn.fetchval(
                    "SELECT uuid FROM clients WHERE id = $1 AND deleted_at IS NULL",
                    int(plan.client_id),
                )
                if card_uuid is not None:
                    kita = await crm_push.resolve_client_uuid(
                        str(card_uuid), service_key=crm_write_key
                    )
                    if kita["state"] == "unavailable":
                        return crm_push.CrmPushResult(
                            ok=False,
                            status="unreachable",
                            detail="Kita client lookup unavailable; retry delivery",
                        )
                    if confirmed_id := kita.get("id"):
                        confirmed_uuid = str(card_uuid)
            if plan.client_id is not None and holder is None and confirmed_id is None:
                crow = await conn.fetchrow(
                    "SELECT full_name, phone_normalized, phone, whatsapp "
                    "FROM clients WHERE id = $1",
                    int(plan.client_id),
                )
                if crow is not None:
                    _name = (crow["full_name"] or "").strip()
                    if _name and not _name.lower().startswith("lead "):
                        client_full_name = _name
                    # Round-9/10 F11 gap 1 + round-16 F24 + round-17 F26:
                    # the selected client's OWN card must be internally
                    # consistent, and the resolution ANCHOR is the single
                    # coherent core across ALL THREE ownership columns —
                    # not phone_normalized alone (a whatsapp-only client
                    # must be able to deliver; any unusable column or core
                    # divergence still fails closed).
                    reason, anchor_core, anchor_digits = _resolution_anchor(
                        crow["phone_normalized"], crow["phone"], crow["whatsapp"]
                    )
                    if reason is not None:
                        logger.warning(
                            "intake.delivery.local_phone_ambiguous queue=%s client=%s "
                            "reason=%s",
                            queue_id,
                            plan.client_id,
                            reason,
                        )
                    elif anchor_core is not None and anchor_digits:
                        # Two lock keys, lexicographic order (digits key sorts
                        # before 'phonecore:…' — deadlock-safe total order shared
                        # by every participant): the exact-digits key converges
                        # with upsert-by-phone's legacy lock; the canonical
                        # 'phonecore:' key converges with prefix-variant writers
                        # (PATCH phone updates, 0812… payloads) — round-9 F12/F13.
                        for _key in sorted([anchor_digits, f"phonecore:{anchor_core}"]):
                            await conn.execute(
                                "SELECT pg_advisory_xact_lock(hashtext($1))", _key
                            )
                        # Re-read ALL THREE columns under the lock (pre-lock
                        # reads may be stale) and re-derive the anchor with
                        # the SAME oracle: any new inconsistency, or an
                        # anchor that moved, fails closed.
                        fresh = await conn.fetchrow(
                            "SELECT phone_normalized, phone, whatsapp "
                            "FROM clients WHERE id = $1",
                            int(plan.client_id),
                        )
                        _f_reason, _f_core, _f_digits = (
                            _resolution_anchor(
                                fresh["phone_normalized"],
                                fresh["phone"],
                                fresh["whatsapp"],
                            )
                            if fresh is not None
                            else ("row_gone", None, None)
                        )
                        stable = (
                            _f_reason is None
                            and _f_core == anchor_core
                            and _f_digits == anchor_digits
                        )
                        dup_owners = 0
                        if stable:
                            dup_owners = await conn.fetchval(
                                _PHONE_DUP_OWNERS_SQL, int(plan.client_id), anchor_core
                            )
                        if stable and not dup_owners:
                            resolution_phone = anchor_digits
                            phone_digits = anchor_digits
                            phone_core = anchor_core
                        else:
                            logger.warning(
                                "intake.delivery.local_phone_ambiguous queue=%s client=%s "
                                "shared_with=%s stable=%s",
                                queue_id,
                                plan.client_id,
                                dup_owners,
                                stable,
                            )
            if payload.get("family_member_id") is not None and confirmed_id is None:
                # The relative's id is Kita's and belongs to one card: never found by phone.
                return crm_push.CrmPushResult(
                    ok=False,
                    status="identity_unresolved",
                    detail="a relative's document needs the client card confirmed by Kita",
                )
            practice_uuid = None
            if plan.practice_id is not None:
                practice_uuid = await conn.fetchval(
                    "SELECT uuid FROM practices WHERE id = $1 AND client_id = $2 FOR SHARE",
                    plan.practice_id,
                    plan.client_id,
                )
                if practice_uuid is None:
                    return crm_push.CrmPushResult(
                        ok=False,
                        status="practice_identity_unresolved",
                        detail="local practice has no verified canonical identity for this client",
                    )

            plan_company_id = getattr(plan, "company_id", None)
            if plan.client_id is None and plan_company_id is not None:
                await conn.execute(
                    "SELECT pg_advisory_xact_lock(742018, $1)",
                    int(plan_company_id),
                )
                company_uuid = await conn.fetchval(
                    "SELECT uuid FROM companies WHERE id = $1 AND COALESCE(status, '') != 'deleted' FOR SHARE",
                    int(plan_company_id),
                )
                if company_uuid is None:
                    return crm_push.CrmPushResult(
                        ok=False,
                        status="company_identity_unresolved",
                        detail="local company has no verified canonical UUID",
                    )
                return await crm_push.push_committed_company_document(
                    bearer_token=bearer_token,
                    crm_write_key=crm_write_key,
                    company_id=int(plan_company_id),
                    company_uuid=str(company_uuid),
                    file_name=payload.get("file_name") or os.path.basename(blob_path),
                    document_type=payload.get("document_type") or "unknown",
                    document_category=payload.get("document_category"),
                    document_number=payload.get("document_number"),
                    blob_path=blob_path,
                    mime_type=mime_type,
                    expiry_date=payload.get("expiry_date"),
                    notes=payload.get("notes"),
                    client_visible=_delivery_client_visible(plan, payload),
                    intake_idempotency_key=getattr(plan, "idempotency_key", None),
                )

            company_uuid = None
            if plan_company_id is not None and plan.client_id is not None:
                company_uuid = await conn.fetchval(
                    """
                    SELECT c.uuid
                    FROM companies c
                    JOIN client_company_links l ON l.company_id = c.id
                    WHERE c.id = $1 AND l.client_id = $2 AND COALESCE(c.status, '') != 'deleted'
                    FOR SHARE OF c
                    """,
                    int(plan_company_id),
                    int(plan.client_id),
                )
                if company_uuid is None:
                    return crm_push.CrmPushResult(
                        ok=False,
                        status="company_identity_unresolved",
                        detail="local company has no verified canonical UUID for this client",
                    )

            if holder is not None:
                selected_uuid = await conn.fetchval(
                    "SELECT uuid FROM clients WHERE id = $1 AND deleted_at IS NULL FOR SHARE",
                    plan.client_id,
                )
                fields = payload.get("extracted_fields") or {}
                name = _unwrap(fields.get("name"))
                passport = _unwrap(fields.get("passport_no"))
                live, _ = await crm_push.find_kitas_holder(
                    conn,
                    str(name or ""),
                    str(passport or ""),
                    _unwrap(fields.get("dob")),
                    service_key=crm_write_key,
                )
                if live.get("state") == "unavailable":
                    return crm_push.CrmPushResult(
                        ok=False,
                        status="holder_lookup_unavailable",
                        detail="Kita lookup unavailable; retry delivery of this approved document",
                    )
                if (
                    live.get("state") != "exact"
                    or live != holder
                    or not selected_uuid
                    or str(selected_uuid) != live["uuid"]
                ):
                    return crm_push.CrmPushResult(
                        ok=False,
                        status="identity_unresolved",
                        detail="approved holder no longer agrees with selected local and Kita records",
                    )
                confirmed_id, confirmed_uuid = live["id"], live["uuid"]

            push = await crm_push.push_committed_document(
                confirmed_kita_client_id=confirmed_id,
                confirmed_kita_client_uuid=confirmed_uuid,
                bearer_token=bearer_token,
                crm_write_key=crm_write_key,
                client_id=int(plan.client_id),  # type: ignore[arg-type]  # committed means non-None
                practice_uuid=str(practice_uuid) if practice_uuid is not None else None,
                company_id=plan_company_id,
                company_uuid=str(company_uuid) if company_uuid is not None else None,
                intake_idempotency_key=getattr(plan, "idempotency_key", None),
                document_type=payload.get("document_type") or "unknown",
                document_category=payload.get("document_category"),
                file_name=payload.get("file_name") or os.path.basename(blob_path),
                blob_path=blob_path,
                mime_type=mime_type,
                expiry_date=payload.get("expiry_date"),
                notes=payload.get("notes"),
                sender_phone=resolution_phone,
                client_full_name=client_full_name,
                client_visible=_delivery_client_visible(plan, payload),
                family_member_id=payload.get("family_member_id"),
            )
            if phone_digits is not None and phone_core is not None:
                # Divergence detection for lock-BYPASSING writers: if ownership
                # changed between the gate and the upload, the upload may have
                # landed on a resolution that no longer holds — it cannot be
                # unwound here, so flag loudly for HITL review (ids only).
                fresh = await conn.fetchrow(
                    "SELECT phone_normalized, phone, whatsapp "
                    "FROM clients WHERE id = $1",
                    int(plan.client_id),
                )
                dup_after = await conn.fetchval(
                    _PHONE_DUP_OWNERS_SQL, int(plan.client_id), phone_core
                )
                # Round 16 F24 residual + round 17 F26: the self-consistency
                # re-check re-derives the anchor with the SAME three-column
                # oracle — any new unusable/divergent column, or an anchor
                # that moved core or digits, flags the delivery.
                _r_reason, _r_core, _r_digits = (
                    _resolution_anchor(
                        fresh["phone_normalized"], fresh["phone"], fresh["whatsapp"]
                    )
                    if fresh is not None
                    else ("row_gone", None, None)
                )
                changed = (
                    _r_reason is not None
                    or _r_core != phone_core
                    or _r_digits != phone_digits
                )
                if changed or dup_after:
                    logger.error(
                        "intake.delivery.phone_owner_diverged_post_upload queue=%s "
                        "client=%s push_status=%s — review this delivery",
                        queue_id,
                        plan.client_id,
                        push.status,
                    )
    return push


def _verify_blob_file_sha256(blob_path: str, expected_sha256: str) -> bool:
    """Verify on-disk blob matches expected SHA-256 when present on disk."""
    path = Path(blob_path)
    if not path.is_file():
        return True
    actual = hashlib.sha256(path.read_bytes()).hexdigest().lower()
    return actual == expected_sha256


async def deliver_committed_to_crm(
    *,
    pool: asyncpg.Pool,
    queue_id: int | None,
    plan: intake_writer.CommitPlan,
    result: intake_writer.CommitResult,
    bearer_token: str | None = None,
    crm_write_key: str | None = None,
    expected_blob_path: str | None = None,
    expected_blob_hash: str | None = None,
) -> dict[str, Any]:
    """Best-effort delivery of a COMMITTED local intake document to Kita.

    Runs AFTER the local commit transaction succeeded. The local Pro commit stays
    final; this service only pushes the original blob to Fly/Drive and annotates
    local bookkeeping with the delivery result. It never raises for delivery
    failures.
    """
    if not crm_push.push_enabled():
        return {"status": "disabled"}

    if crm_write_key is None:
        crm_write_key = crm_write_key_from_env()

    blob_path: str | None = None
    q_blob_hash: str | None = None
    mime_type: str | None = None
    already: asyncpg.Record | None = None
    already_company: asyncpg.Record | None = None
    company_doc_id = getattr(result, "company_doc_id", None)
    payload = plan.payload
    try:
        async with pool.acquire() as conn:
            if queue_id is not None:
                qrow = await conn.fetchrow(
                    """
                    SELECT q.blob_path, q.blob_hash, di.mime_type
                    FROM intake_queue q
                    LEFT JOIN document_instances di ON di.id = q.instance_id
                    WHERE q.id = $1
                    """,
                    queue_id,
                )
                if qrow is not None:
                    qrow_dict = dict(qrow)
                    blob_path = qrow_dict.get("blob_path")
                    q_blob_hash = qrow_dict.get("blob_hash")
                    mime_type = qrow_dict.get("mime_type")
            if result.doc_id is not None:
                already = await conn.fetchrow(
                    "SELECT file_id, file_url FROM documents WHERE id = $1", result.doc_id
                )
            if company_doc_id is not None:
                already_company = await conn.fetchrow(
                    "SELECT google_drive_file_id, google_drive_file_url "
                    "FROM company_documents WHERE id = $1",
                    company_doc_id,
                )

        has_client_drive = (result.doc_id is None) or (
            already is not None and bool(already["file_id"] or already["file_url"])
        )
        has_company_drive = (company_doc_id is None) or (
            already_company is not None
            and bool(
                already_company["google_drive_file_id"]
                or already_company["google_drive_file_url"]
            )
        )
        any_local_row = (result.doc_id is not None) or (company_doc_id is not None)
        if any_local_row and has_client_drive and has_company_drive:
            push = crm_push.CrmPushResult(
                ok=False,
                status="already_delivered",
                file_id=(
                    already["file_id"]
                    if already is not None and already["file_id"]
                    else (already_company["google_drive_file_id"] if already_company else None)
                ),
                file_url=(
                    already["file_url"]
                    if already is not None and already["file_url"]
                    else (already_company["google_drive_file_url"] if already_company else None)
                ),
                detail="local document row(s) already have a Drive file - skipping re-upload",
            )
        elif not blob_path:
            push = crm_push.CrmPushResult(
                ok=False, status="missing_blob", detail="no blob_path on intake_queue row"
            )
        elif expected_blob_path is not None and blob_path != expected_blob_path:
            push = crm_push.CrmPushResult(
                ok=False,
                status="blob_mismatch",
                detail="intake_queue.blob_path diverged from approved commit snapshot",
            )
        elif (
            expected_blob_hash is not None
            and q_blob_hash is not None
            and str(q_blob_hash).strip().lower() != expected_blob_hash.strip().lower()
        ):
            push = crm_push.CrmPushResult(
                ok=False,
                status="blob_mismatch",
                detail="intake_queue.blob_hash diverged from approved commit snapshot",
            )
        elif (
            expected_blob_hash
            and len(expected_blob_hash.strip()) == 64
            and not await asyncio.to_thread(
                _verify_blob_file_sha256,
                blob_path,
                expected_blob_hash.strip().lower(),
            )
        ):
            push = crm_push.CrmPushResult(
                ok=False,
                status="blob_mismatch",
                detail="blob sha256 diverged from approved commit snapshot",
            )
        else:
            push = await _resolve_and_push_locked(
                pool=pool,
                plan=plan,
                payload=payload,
                queue_id=queue_id,
                blob_path=blob_path,
                mime_type=mime_type,
                bearer_token=bearer_token,
                crm_write_key=crm_write_key,
            )
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as exc:
        # The text of a database or file error can quote a stored value or a path, so the
        # log line and the stored detail name the error's type and nothing of its text.
        logger.warning(
            "intake.crm_delivery.db_error proposal=%s err=%s",
            plan.proposal_id,
            type(exc).__name__,
        )
        push = crm_push.CrmPushResult(
            ok=False,
            status="error",
            detail=f"{type(exc).__name__}: delivery could not be completed",
        )

    crm_info: dict[str, Any] = {
        "status": push.status,
        "fly_doc_id": push.fly_doc_id,
        "file_url": push.file_url,
    }
    if push.fly_company_doc_id is not None:
        crm_info["fly_company_doc_id"] = push.fly_company_doc_id
    if push.detail:
        crm_info["detail"] = push.detail

    if push.status in {
        "identity_unresolved",
        "practice_identity_unresolved",
        "company_identity_unresolved",
    }:
        # Distinct, greppable marker (round-5 F8): the document IS committed
        # locally but could not be delivered to Kita because no unambiguous
        # Fly identity exists (no phone / shared phone / no service key / missing UUID).
        logger.warning(
            "intake.delivery.identity_unresolved queue=%s doc=%s client=%s company=%s detail=%s",
            queue_id,
            result.doc_id,
            plan.client_id,
            getattr(plan, "company_id", None),
            push.detail,
        )

    try:
        async with pool.acquire() as conn:
            if push.ok and result.doc_id is not None:
                await conn.execute(
                    """
                    UPDATE documents
                       SET file_id = COALESCE($2, file_id),
                           file_url = COALESCE($3, file_url),
                           google_drive_file_url = COALESCE($3, google_drive_file_url),
                           storage_type = 'google_drive',
                           updated_at = NOW()
                     WHERE id = $1
                    """,
                    result.doc_id,
                    push.file_id,
                    push.file_url,
                )
            if push.ok and company_doc_id is not None:
                await conn.execute(
                    """
                    UPDATE company_documents
                       SET google_drive_file_id = COALESCE($2, google_drive_file_id),
                           google_drive_file_url = COALESCE($3, google_drive_file_url),
                           updated_at = NOW()
                     WHERE id = $1
                    """,
                    company_doc_id,
                    push.file_id,
                    push.file_url,
                )
            if result.audit_id is not None:
                await conn.execute(
                    """
                    UPDATE intake_commit_audit
                       SET plan = COALESCE(plan, '{}'::jsonb) || $2::text::jsonb
                     WHERE id = $1
                    """,
                    result.audit_id,
                    json.dumps({"crm_push": crm_info}),
                )
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as exc:
        logger.error(
            "intake.crm_delivery.bookkeeping_failed proposal=%s err=%s",
            plan.proposal_id,
            type(exc).__name__,
        )

    if not push.ok and push.status not in ("disabled", "already_delivered"):
        logger.warning(
            "intake.crm_delivery.failed proposal=%s doc=%s company_doc=%s status=%s detail=%s",
            plan.proposal_id,
            result.doc_id,
            company_doc_id,
            push.status,
            push.detail,
        )
    return crm_info
