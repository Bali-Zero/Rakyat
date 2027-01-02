"""
Invoice Automation Service.

Orchestrates the complete invoice workflow:
1. Generate invoice PDF locally
2. Send invoice via Zoho Email to client
3. Send notification email to Asya (accounting)
4. Upload PDF to Google Drive (backup)
5. Update practice with invoice details
"""

import asyncio
import base64
import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape as _esc
from typing import Any, Literal

import asyncpg
import httpx
from googleapiclient.errors import HttpError as GoogleHttpError

from backend.app.core.config import settings
from backend.app.utils.logging_utils import get_logger
from backend.core.cache import invalidate_crm_stats
from backend.security.pii_log_identifier import redact_identifier_for_log
from backend.services.integrations.service_account_drive_service import ServiceAccountDriveService
from backend.services.invoicing.accounting import ACCOUNTING_EMAIL
from backend.services.invoicing.client_email_outcome import (
    activity_description,
    client_email_outcome,
)
from backend.services.invoicing.entities import (
    DEFAULT_ENTITY_KEY,
    ENTITIES,
    InvoiceEntity,
    resolve_invoice_entity,
)
from backend.services.invoicing.invoice_company import fetch_bill_to
from backend.services.invoicing.invoice_generator import InvoiceGenerator
from backend.services.invoicing.pph import PphWithholding, pph_from_metadata, pph_on_record
from backend.services.notifications.email_audit import (
    EmailNotDelivered,
    format_send_error,
    log_email_attempt,
    notify_email_failure_critical,
    raise_if_not_delivered,
    record_email_result,
)
from backend.services.notifications.email_branding import team_email_html
from backend.services.notifications.email_http import get_email_client
from backend.services.notifications.practice_contact import team_contact

logger = get_logger(__name__)

# CC on all invoice emails: accounting (Antonello 2026-06-17 — dropped
# zero@ so the owner inbox no longer receives every single invoice;
# accounting owns invoices, the assigned lead is appended separately).
INVOICE_CC_EMAILS = [ACCOUNTING_EMAIL]

# Internal email API (sender is always zantara@balizero.com)
_EMAIL_API_URL = os.getenv(
    "INTERNAL_EMAIL_API_URL",
    "https://nuzantara-rag.fly.dev/api/notifications/send-email",
)
_EMAIL_API_KEY = os.getenv("NUZANTARA_API_KEY", "")

_RESOLUTION_REASONS = frozenset(
    {
        "lookup_failed",
        "issuer_schema_missing",
        "practice_missing",
        "invalid_lookup_result",
        "invalid_routing_timestamp",
        "invalid_practice_type_code",
        "unknown_stored_issuer",
        "incomplete_stored_issuer",
        "invalid_stored_binding",
        "default_entity_invalid",
        "ambiguous_legacy_metadata",
        "orphaned_issuer_metadata",
    }
)
_PERSISTENCE_REASONS = frozenset(
    {"issuer_conflict", "invalid_persisted_binding", "invoice_amount_changed", "write_failed"}
)
_INVOICE_AMOUNT_MESSAGES = {
    "invoice_discount_exceeds_price": (
        "invoice_discount_exceeds_price: the discount is above the Quoted Price."
        " Correct the Quoted Price or the discount, then generate the invoice again."
    ),
    "invoice_total_zero": (
        "invoice_total_zero: the invoice total would be 0."
        " Correct the Quoted Price or the discount, then generate the invoice again."
    ),
}
INVOICE_AMOUNT_ERROR_CODES = frozenset(_INVOICE_AMOUNT_MESSAGES)


class InvoiceIssuerResolutionError(RuntimeError):
    def __init__(self, reason: str) -> None:
        if reason not in _RESOLUTION_REASONS:
            raise ValueError("invalid issuer resolution reason")
        self.reason = reason
        super().__init__(reason)


class InvoiceIssuerPersistenceError(RuntimeError):
    def __init__(self, reason: str, sqlstate: str | None = None) -> None:
        if reason not in _PERSISTENCE_REASONS:
            raise ValueError("invalid issuer persistence reason")
        self.reason = reason
        self.sqlstate = (
            sqlstate
            if isinstance(sqlstate, str) and re.fullmatch(r"[0-9A-Z]{5}", sqlstate)
            else None
        )
        super().__init__(reason)


class InvoiceAmountError(ValueError):
    """The practice's price and discount leave nothing valid to invoice (DAI-177)."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(_INVOICE_AMOUNT_MESSAGES[code])


def _invoice_amounts(quoted_value: Any, discount_value: Any) -> tuple[float, float]:
    """Return (quoted, discount), refusing a total of 0 or below instead of capping it."""
    quoted = float(quoted_value or 0)
    discount = max(0.0, float(discount_value or 0))
    if discount > quoted:
        raise InvoiceAmountError("invoice_discount_exceeds_price")
    if discount == quoted:
        raise InvoiceAmountError("invoice_total_zero")
    return quoted, discount


@dataclass(frozen=True)
class InvoiceIssuerDecision:
    entity: InvoiceEntity
    routed_at: datetime
    lookup_at: datetime
    source: Literal["new", "stored", "legacy_row", "legacy_documents"]
    # The number this practice already has when the run starts: invoices.invoice_number, else
    # practices.documents.invoice.invoice_number, None when neither is a non-empty string.
    # A regeneration keeps it (what the client quoted).
    existing_invoice_number: str | None = None


_INVOICE_UPSERT_SQL = """
INSERT INTO invoices AS existing (
    practice_id, client_id, invoice_number, invoice_source, amount_idr,
    discount_amount_idr, drive_file_id, drive_web_link, email_sent_to_client,
    accounting_notified, generated_at, issuer_entity_key, issuer_routed_at
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
ON CONFLICT (practice_id) DO UPDATE SET
    invoice_number = EXCLUDED.invoice_number, invoice_source = EXCLUDED.invoice_source,
    amount_idr = EXCLUDED.amount_idr, discount_amount_idr = EXCLUDED.discount_amount_idr,
    drive_file_id = EXCLUDED.drive_file_id, drive_web_link = EXCLUDED.drive_web_link,
    email_sent_to_client = EXCLUDED.email_sent_to_client,
    accounting_notified = EXCLUDED.accounting_notified, generated_at = EXCLUDED.generated_at,
    issuer_entity_key = COALESCE(existing.issuer_entity_key, EXCLUDED.issuer_entity_key),
    issuer_routed_at = CASE WHEN existing.issuer_entity_key IS NULL THEN EXCLUDED.issuer_routed_at ELSE existing.issuer_routed_at END,
    updated_at = NOW()
WHERE (existing.issuer_entity_key IS NULL AND existing.issuer_routed_at IS NULL AND EXCLUDED.issuer_entity_key = $14)
   OR (existing.issuer_entity_key = EXCLUDED.issuer_entity_key AND existing.issuer_routed_at IS NOT NULL)
RETURNING issuer_entity_key, issuer_routed_at
"""

_INVOICE_UPSERT_PRE158_SQL = """
INSERT INTO invoices AS existing (practice_id, client_id, invoice_number, invoice_source, amount_idr,
    drive_file_id, drive_web_link, email_sent_to_client, accounting_notified, generated_at,
    issuer_entity_key, issuer_routed_at)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
ON CONFLICT (practice_id) DO UPDATE SET
    invoice_number = EXCLUDED.invoice_number, invoice_source = EXCLUDED.invoice_source,
    amount_idr = EXCLUDED.amount_idr, drive_file_id = EXCLUDED.drive_file_id,
    drive_web_link = EXCLUDED.drive_web_link, email_sent_to_client = EXCLUDED.email_sent_to_client,
    accounting_notified = EXCLUDED.accounting_notified, generated_at = EXCLUDED.generated_at,
    issuer_entity_key = COALESCE(existing.issuer_entity_key, EXCLUDED.issuer_entity_key),
    issuer_routed_at = CASE WHEN existing.issuer_entity_key IS NULL THEN EXCLUDED.issuer_routed_at ELSE existing.issuer_routed_at END,
    updated_at = NOW()
WHERE (existing.issuer_entity_key IS NULL AND existing.issuer_routed_at IS NULL AND EXCLUDED.issuer_entity_key = $13)
   OR (existing.issuer_entity_key = EXCLUDED.issuer_entity_key AND existing.issuer_routed_at IS NOT NULL)
RETURNING issuer_entity_key, issuer_routed_at
"""

# K127: _INVOICE_UPSERT_SQL plus invoices.pph_expected_idr ($15, migration 238), in the
# INSERT and in DO UPDATE so a PPh cleared on the process is reset to 0 on re-issue.
# Used only for a process that has or had a PPh (see _persist_invoice); on 42703 the
# write falls back to the two variants above, exactly as a process without PPh.
_INVOICE_UPSERT_PPH_SQL = """
INSERT INTO invoices AS existing (
    practice_id, client_id, invoice_number, invoice_source, amount_idr,
    discount_amount_idr, drive_file_id, drive_web_link, email_sent_to_client,
    accounting_notified, generated_at, issuer_entity_key, issuer_routed_at, pph_expected_idr
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $15)
ON CONFLICT (practice_id) DO UPDATE SET
    invoice_number = EXCLUDED.invoice_number, invoice_source = EXCLUDED.invoice_source,
    amount_idr = EXCLUDED.amount_idr, discount_amount_idr = EXCLUDED.discount_amount_idr,
    pph_expected_idr = EXCLUDED.pph_expected_idr,
    drive_file_id = EXCLUDED.drive_file_id, drive_web_link = EXCLUDED.drive_web_link,
    email_sent_to_client = EXCLUDED.email_sent_to_client,
    accounting_notified = EXCLUDED.accounting_notified, generated_at = EXCLUDED.generated_at,
    issuer_entity_key = COALESCE(existing.issuer_entity_key, EXCLUDED.issuer_entity_key),
    issuer_routed_at = CASE WHEN existing.issuer_entity_key IS NULL THEN EXCLUDED.issuer_routed_at ELSE existing.issuer_routed_at END,
    updated_at = NOW()
WHERE (existing.issuer_entity_key IS NULL AND existing.issuer_routed_at IS NULL AND EXCLUDED.issuer_entity_key = $14)
   OR (existing.issuer_entity_key = EXCLUDED.issuer_entity_key AND existing.issuer_routed_at IS NOT NULL)
RETURNING issuer_entity_key, issuer_routed_at
"""


def _row_pph(practice_row: Any, practice_id: int) -> tuple[PphWithholding | None, bool]:
    """The PPh on a practice row, and whether the process has or ever had one.

    Rows read without ``metadata`` have none. ``metadata.pph_log`` survives a cleared
    PPh, so a re-issue after clearing still resets ``invoices.pph_expected_idr``.
    """
    try:
        metadata = practice_row.get("metadata")
    except (AttributeError, KeyError, TypeError):
        return None, False
    return pph_from_metadata(metadata, practice_id=practice_id), pph_on_record(metadata)


# Pauses before the 2nd and 3rd attempt to store a failed run (3 attempts in all).
_FAILURE_RECORD_BACKOFF: tuple[float, ...] = (0.5, 2.0, 0.0)

# The row is inserted only while no row of this practice already carries the run marker
# "(run <run_id>)" in its description: a retry after a lost acknowledgement, or a replay of a
# buffered line, adds nothing twice. The key is the marker, never the description text: a
# replayed line has no PDF refusal detail, so its description differs from the original's.
_FAILURE_INSERT_SQL = """
INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description)
SELECT $1::text, $2::integer, $3::text, $4::text, $5::text
WHERE NOT EXISTS (
    SELECT 1 FROM activity_log
    WHERE entity_type = 'practice'
      AND entity_id = $2::integer
      AND action = 'invoice_run_failed'
      AND position($6::text in description) > 0
)
"""

# Two processes (or two workers) can each see the run marker absent: NOT EXISTS alone is not
# serialised. The check and the insert therefore run in ONE transaction on ONE connection, after
# a transaction-scoped advisory lock keyed on the marker (released at commit or rollback); under
# READ COMMITTED the insert that waited sees the other process's committed row.
_FAILURE_RECORD_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended($1::text, $2::bigint))"
_FAILURE_RECORD_LOCK_SEED = 0x1D2C0FA11  # module-own seed: shares no lock space with others

# Recovery buffer for a run failure the database refused to take (ids and codes only), on the
# api process's persistent volume (same root as services/observability/llm_cost_recorder.py).
# One file per failure: written whole under a temp name, then renamed to ``<run_id>.json``, so a
# record is either absent or complete. Nothing in this module ever deletes a file: a replayed
# record moves from ``pending/`` to ``replayed/``.
_FAILURE_DIR_NAME = "invoice_run_failures"
_FAILURE_TEMP_PREFIX = ".tmp-"
_FAILURE_REPLAY_PERFORMED_BY = "invoice_run_replay"
# Serialises the replays of ONE process (two replays at once would still insert once, by the run
# marker). Module level on purpose, so every service instance of the process shares it.
_failure_replay_lock = asyncio.Lock()


def _failure_root() -> str:
    return os.path.join(os.getenv("INVOICE_RUN_FAILURE_JSONL_ROOT", "/data"), _FAILURE_DIR_NAME)


def _run_marker(run_id: str) -> str:
    """The exact marker every failure description ends with; the dedup key of one run."""
    return f"(run {run_id})"


def _clean_number(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _failure_description(
    code: str,
    *,
    mail: bool,
    stored: bool,
    run_id: str,
    detail: str = "",
    invoice_number: str | None = None,
) -> str:
    """What is known about a failed run; it says "no invoice" only when nothing could have happened."""
    if mail or stored:
        # Never claim "nothing happened" and never point at regenerate: a second run
        # would mail and store a second invoice.
        maybe = []
        if stored:
            maybe.append("the invoice may already be stored")
        if mail:
            maybe.append("the client may already have received the invoice mail")
        number = f" Invoice number of this run: {invoice_number}." if invoice_number else ""
        return (
            f"Automatic invoice run failed: {code}. The run did not complete, "
            f"{' and '.join(maybe)}. Check the practice invoice and the client mail log "
            f"before regenerating.{number} {_run_marker(run_id)}"
        )
    return (
        f"Automatic invoice run failed: {code}{detail}. "
        f"No invoice was issued; fix the record and use regenerate. {_run_marker(run_id)}"
    )


def _fsync_directory(directory: str) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_failure_file(root: str, run_id: str, payload: str) -> None:
    """Store one failure record atomically (runs in a thread, never on the event loop).

    Temp file in ``pending/``, whole payload (short writes completed), fsync, rename to
    ``<run_id>.json``, fsync of the directory. A step failing before the rename leaves at most a
    ``.tmp-*`` file, which replay ignores; a directory-fsync failure after the rename leaves a
    whole pending ``<run_id>.json``, which replay reads. Nothing is removed here.
    """
    pending = os.path.join(root, "pending")
    os.makedirs(pending, exist_ok=True)
    os.makedirs(os.path.join(root, "replayed"), exist_ok=True)
    temp_path = os.path.join(pending, f"{_FAILURE_TEMP_PREFIX}{run_id}-{uuid.uuid4().hex}")
    data = memoryview(payload.encode("utf-8"))
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
    try:
        # os.write may take fewer bytes than asked: write until the whole record is in.
        while data:
            written = os.write(fd, data)
            if written <= 0:
                raise OSError("short write")
            data = data[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temp_path, os.path.join(pending, f"{run_id}.json"))
    _fsync_directory(pending)


def _log_replay_item_failed(step: str, name: str, exc: BaseException) -> None:
    """One line per failed pending file: step, exception TYPE, a hash of the basename. No text.

    The basename is ``<run_id>.json`` (a uuid hex), ids only; it is hashed anyway so a stray
    file name can never carry anything into a log.
    """
    logger.error(
        "invoice_run_failure_replay_item_failed",
        extra={
            "context": {
                "event": "invoice_run_failure_replay_item_failed",
                "step": step,
                "exception_type": type(exc).__name__,
                "file_hash": hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:16],
            }
        },
    )


def _read_pending_failures(root: str) -> list[tuple[str, str | None]]:
    """``(name, text)`` of every pending record in name order; ``.tmp-*`` files are skipped."""
    pending = os.path.join(root, "pending")
    try:
        names = sorted(os.listdir(pending))
    except FileNotFoundError:
        return []
    records: list[tuple[str, str | None]] = []
    for name in names:
        if name.startswith(_FAILURE_TEMP_PREFIX) or not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(pending, name), encoding="utf-8") as handle:
                records.append((name, handle.read()))
        except (OSError, UnicodeDecodeError) as exc:
            # Unreadable: stays pending. ``None`` text tells the replay to log the read step.
            records.append((name, None))
            _log_replay_item_failed("read", name, exc)
    return records


def _mark_failure_replayed(root: str, name: str) -> None:
    """Move a replayed record out of ``pending/`` (a rename; nothing is deleted)."""
    replayed = os.path.join(root, "replayed")
    os.makedirs(replayed, exist_ok=True)
    os.replace(os.path.join(root, "pending", name), os.path.join(replayed, name))
    _fsync_directory(replayed)


async def _thread_held_through_cancel(function: Any, *args: Any) -> Any:
    """Run blocking file I/O in a thread; a cancellation waits for the thread to finish.

    A replay holds ``_failure_replay_lock``: it must not be released while the worker thread
    still reads or moves a record.
    """
    task = asyncio.ensure_future(asyncio.to_thread(function, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        while not task.done():
            try:
                await asyncio.wait({task})
            except asyncio.CancelledError:
                continue
        if not task.cancelled():
            task.exception()  # consumed: the cancellation is what propagates
        raise


def _documents_invoice_number(documents: Any) -> str | None:
    """practices.documents.invoice.invoice_number when it is a non-empty string, else None.

    ``documents`` arrives as a dict or as a JSON string (twice encoded at worst); anything else,
    a list included, carries no number. Never raises: this only looks for a number.
    """
    value = documents
    try:
        for _ in range(2):
            if isinstance(value, str):
                value = json.loads(value)
            else:
                break
    except (TypeError, ValueError, RecursionError):
        return None
    invoice = value.get("invoice") if isinstance(value, dict) else None
    number = invoice.get("invoice_number") if isinstance(invoice, dict) else None
    return number if isinstance(number, str) and number.strip() else None


def _uncertainty(
    progress: dict[str, bool], invoice_number: str | None = None
) -> dict[str, bool | str]:
    """The flags a failure result carries: only what can no longer be ruled out.

    Once the run has decided its number, a failure carries it too: it may already be in a mail.
    """
    flags: dict[str, bool | str] = {}
    if invoice_number:
        flags["invoice_number"] = invoice_number
    if progress.get("mail_requested"):
        flags["delivery_may_have_occurred"] = True
    if progress.get("invoice_may_be_persisted"):
        flags["invoice_may_be_persisted"] = True
    return flags


class InvoiceAutomationService:
    """Handles automated invoice generation and distribution via Zoho Email or SMTP fallback."""

    def __init__(self, db_pool: asyncpg.Pool) -> None:
        self.db_pool = db_pool
        self.drive_service = ServiceAccountDriveService()
        self.invoice_generator = InvoiceGenerator()

    async def trigger_on_sending_invoice(
        self,
        practice_id: int,
        triggered_by: str,
    ) -> dict[str, Any]:
        """
        Main trigger function when practice status changes to 'sending_invoice'.

        This function:
        1. Fetches practice and client details
        2. Generates invoice PDF locally
        3. Sends invoice via Zoho Email to client
        4. Sends notification email to Asya (accounting)
        5. Uploads backup PDF to Google Drive
        6. Updates practice with invoice info

        Args:
            practice_id: ID of the practice
            triggered_by: Email of user who triggered the status change

        Returns:
            dict with results of all operations
        """
        logger.info("Invoice automation triggered for practice %s by %s", practice_id, triggered_by)
        invoice_attempt_id = uuid.uuid4().hex
        email_sent = accounting_notified = drive_uploaded = email_attempted = False
        issuer_decision: InvoiceIssuerDecision | None = None
        invoice_number: str | None = None
        # What a failure can no longer rule out: the client mail request was made, or the
        # invoices write was about to be issued (set inside _persist_invoice, before it).
        progress: dict[str, bool] = {"mail_requested": False, "invoice_may_be_persisted": False}

        try:
            # Step 1: Fetch practice and client data
            practice_data = await self._fetch_practice_data(practice_id)
            if not practice_data:
                logger.error("Practice %s not found", practice_id)
                return {"success": False, "error": "Practice not found"}

            # DAI-177: decided before the issuer, the PDF or any email.
            quoted_price_float, discount_amount_float = _invoice_amounts(
                practice_data.get("quoted_price"), practice_data.get("discount_amount")
            )

            client_data = await self._fetch_client_data(practice_data["client_id"])
            if not client_data:
                logger.error(f"Client {practice_data['client_id']} not found")
                return {"success": False, "error": "Client not found"}

            bill_to = await self._fetch_bill_to(practice_data.get("invoice_company_id"))

            issuer_decision = await self._resolve_issuer(
                practice_id, practice_data.get("practice_type_code")
            )
            logger.info(
                "invoice_issuer_selected",
                extra={
                    "context": {
                        "event": "invoice_issuer_selected",
                        "invoice_attempt_id": invoice_attempt_id,
                        "issuer_entity_key": issuer_decision.entity.key,
                        "issuer_routed_at": issuer_decision.routed_at.isoformat(),
                        "source": issuer_decision.source,
                    }
                },
            )

            # Step 2: Generate invoice PDF locally
            logger.info("Generating invoice PDF for practice %s", practice_id)
            try:
                # ONE number for the whole run: the stored one when the practice already has
                # one (a regeneration keeps what the client quoted), else minted here, once.
                # The PDF, the upsert, both mails, the log, the Drive name and the documents
                # row all take this value; the generator never mints its own.
                invoice_number = (
                    issuer_decision.existing_invoice_number
                    or self.invoice_generator.generate_invoice_number(practice_id)
                )

                # Discount fields — added migration 158 (2026-05-06).
                # Optional and default 0/None for legacy rows that predate
                # the columns. The generator handles 0 as "no discount" so
                # the existing visual stays untouched for non-discounted
                # invoices.
                discount_reason_value = practice_data.get("discount_reason")
                dpp_float = quoted_price_float - discount_amount_float
                # K127: optional PPh chosen by the tax team (practices.metadata.pph).
                # The client transfers DPP - PPh, so that is TOTAL DUE and the email
                # amount. invoices.amount_idr stays the gross DPP and the PPh goes to
                # invoices.pph_expected_idr (see _persist_invoice).
                pph = pph_from_metadata(practice_data.get("metadata"), practice_id=practice_id)
                pph_amount = pph.amount_on(dpp_float) if pph else 0
                final_amount_float = dpp_float - pph_amount
                # The amounts the PDF and the mails are built from. The persist stores
                # these and refuses when the live row no longer matches them.
                run_amounts = (quoted_price_float, discount_amount_float, pph_amount)

                pdf_bytes = self.invoice_generator.generate(
                    practice_id=practice_id,
                    client_name=client_data["full_name"],
                    client_email=client_data.get("email"),
                    client_phone=client_data.get("phone"),
                    client_address=client_data.get("address"),
                    practice_type=(
                        practice_data.get("practice_type_name")
                        or practice_data.get("practice_type_code")
                        or "SERVICE"
                    ),
                    practice_description=practice_data.get("notes", "Professional Services"),
                    quoted_price=float(practice_data.get("quoted_price", 0)),
                    discount_amount=discount_amount_float,
                    discount_reason=discount_reason_value,
                    entity=issuer_decision.entity,
                    **bill_to,
                    pph_label=pph.label if pph else None,
                    pph_amount=float(pph_amount),
                    invoice_number=invoice_number,
                )

                filename = f"Invoice_{invoice_number}.pdf"
                logger.info("PDF generated: %s", filename)

            except (OSError, ValueError, KeyError) as pdf_error:
                logger.warning("Failed to generate PDF: %s", pdf_error)
                return {
                    "success": False,
                    "error": f"PDF generation failed: {pdf_error}",
                    **_uncertainty(progress, invoice_number),
                }
            except Exception as pdf_error:
                logger.exception("Unexpected error generating PDF for practice %s", practice_id)
                return {
                    "success": False,
                    "error": f"PDF generation failed: {pdf_error}",
                    **_uncertainty(progress, invoice_number),
                }

            # Step 3: Send invoice email to client
            # Audit bug #9: failure now persists to email_send_log AND
            # pages the owner via Telegram when the client email is lost —
            # previously AR aging started silently with email_sent=False
            # only visible during Asya's manual ledger review.
            email_sent = False
            email_attempted = bool(client_data.get("email"))
            if email_attempted:
                audit_row_id = await log_email_attempt(
                    self.db_pool,
                    email_type="invoice_client",
                    to_email=client_data["email"],
                    subject=f"Invoice {invoice_number} from Bali Zero",
                    practice_id=practice_id,
                    client_id=client_data["id"],
                )
                progress["mail_requested"] = True
                team_member_email = team_contact(practice_data)
                if not team_member_email:
                    logger.warning(
                        "Invoice email: no team address for practice %s: no team copy", practice_id
                    )
                try:
                    await self._send_invoice_email_to_client(
                        client_email=client_data["email"],
                        client_name=client_data["full_name"],
                        invoice_number=invoice_number,
                        pdf_bytes=pdf_bytes,
                        filename=filename,
                        amount=final_amount_float,
                        triggered_by=triggered_by,
                        team_member_email=team_member_email,
                    )
                    email_sent = True
                    await record_email_result(
                        self.db_pool,
                        audit_row_id,
                        status="sent",
                        provider="brevo",
                    )
                    logger.info(f"Invoice email sent to client {client_data['id']}")
                except Exception as email_error:
                    err_msg = format_send_error(email_error)
                    logger.warning(
                        f"Failed to send invoice email to client {client_data['id']}: {type(email_error).__name__}",
                    )
                    await record_email_result(
                        self.db_pool,
                        audit_row_id,
                        status="failed",
                        provider="brevo",
                        error_message=err_msg,
                    )
                    notify_email_failure_critical(
                        email_type="invoice_client",
                        to_email=client_data["email"],
                        subject=f"Invoice {invoice_number}",
                        practice_id=practice_id,
                        error=err_msg,
                    )
            else:
                logger.warning(f"Client {client_data['id']} has no email, skipping email")

            # Step 4: Send notification email to Asya (accounting)
            asya_notified = False
            try:
                await self._send_accounting_notification(
                    client_data=client_data,
                    practice_data=practice_data,
                    invoice_number=invoice_number,
                    pdf_bytes=pdf_bytes,
                    filename=filename,
                    entity=issuer_decision.entity,
                    amount=final_amount_float,
                    client_email_status=client_email_outcome(email_sent, email_attempted),
                )
                asya_notified = True
                accounting_notified = True
                logger.info("Accounting notification sent to %s", ACCOUNTING_EMAIL)
            except httpx.HTTPStatusError as notify_error:
                logger.warning(
                    f"Email API returned {notify_error.response.status_code} "
                    f"sending accounting notification for practice {practice_id}",
                )
            except httpx.HTTPError as notify_error:
                logger.warning(
                    "Failed to notify accounting for practice %s: %s",
                    practice_id,
                    type(notify_error).__name__,
                )
            except EmailNotDelivered as notify_error:
                logger.warning(
                    "Accounting notification for practice %s was not delivered: %s",
                    practice_id,
                    type(notify_error).__name__,
                )
            except Exception as notify_error:
                logger.error(
                    "Unexpected error sending accounting notification for practice %s: %s",
                    practice_id,
                    type(notify_error).__name__,
                )

            # Step 5: Upload backup PDF to Google Drive
            logger.info("Uploading invoice backup to Google Drive")
            drive_file_id = None
            drive_web_link = None
            try:
                upload_result = await self.drive_service.upload_file_to_folder(
                    folder_id=practice_data.get("client_drive_folder_id"),
                    file_content=pdf_bytes,
                    file_name=filename,
                    mime_type="application/pdf",
                )
                drive_file_id = upload_result.get("id")
                drive_web_link = upload_result.get("webViewLink")
                drive_uploaded = True
                logger.info("Invoice backup uploaded to Drive: %s", drive_file_id)
            except GoogleHttpError as drive_error:
                logger.warning(
                    f"Google Drive API error uploading invoice backup: "
                    f"{drive_error.status_code} {drive_error.reason}",
                )
            except OSError as drive_error:
                logger.warning("Network error uploading invoice backup to Drive: %s", drive_error)
            except Exception:
                logger.exception("Unexpected error uploading invoice backup to Drive")
                # Continue even if Drive upload fails

            # Step 6: Update practice with invoice details
            invoice_info = {
                "invoice_number": invoice_number,
                "invoice_generated_at": datetime.now(tz=timezone.utc).isoformat(),
                "invoice_drive_id": drive_file_id,
                "invoice_drive_link": drive_web_link,
                "email_attempted": email_attempted,
                "email_sent": email_sent,
                "accounting_notified": asya_notified,
                "source": "local_pdf",
            }
            if pph:
                # Snapshot of the withholding printed on this PDF. invoices has no
                # jsonb column, so it lives with the rest of the invoice in
                # practices.documents.invoice.
                invoice_info["pph"] = {
                    "dpp": round(dpp_float),
                    "pph_type": pph.type,
                    "pph_rate": float(pph.rate_percent),
                    "pph_amount": pph_amount,
                }

            await self._update_practice_with_invoice(
                practice_id=practice_id,
                invoice_info=invoice_info,
                triggered_by=triggered_by,
                issuer_decision=issuer_decision,
                invoice_attempt_id=invoice_attempt_id,
                run_amounts=run_amounts,
                progress=progress,
            )

            if email_sent:
                await self._record_invoice_sent_on_client_timeline(
                    practice_data=practice_data,
                    invoice_number=invoice_number,
                    triggered_by=triggered_by,
                )

            logger.info("Invoice automation completed successfully for practice %s", practice_id)

            return {
                "success": True,
                "invoice_number": invoice_number,
                "drive_file_id": drive_file_id,
                "drive_link": drive_web_link,
                "email_attempted": email_attempted,
                "email_sent": email_sent,
                "accounting_notified": asya_notified,
            }

        except InvoiceAmountError as error:
            logger.error("Invoice refused for practice %s: %s", practice_id, error.code)
            return {
                "success": False,
                "error": str(error),
                "error_code": error.code,
                **_uncertainty(progress, invoice_number),
            }
        except InvoiceIssuerResolutionError as error:
            logger.error(
                "invoice_issuer_resolution_failed",
                extra={
                    "context": {
                        "event": "invoice_issuer_resolution_failed",
                        "invoice_attempt_id": invoice_attempt_id,
                        "reason": error.reason,
                        "exception_type": type(error).__name__,
                    }
                },
            )
            return {
                "success": False,
                "error": f"Invoice issuer resolution failed: {error.reason}",
                "error_code": "invoice_issuer_resolution_failed",
                **_uncertainty(progress, invoice_number),
            }
        except InvoiceIssuerPersistenceError as error:
            decision = issuer_decision
            context = {
                "event": "invoice_issuer_persistence_failed",
                "invoice_attempt_id": invoice_attempt_id,
                "issuer_entity_key": decision.entity.key if decision else None,
                "issuer_routed_at": decision.routed_at.isoformat() if decision else None,
                "source": decision.source if decision else None,
                "reason": error.reason,
                "exception_type": type(error).__name__,
                "sqlstate": error.sqlstate,
                "email_attempted": email_attempted,
                "email_sent": email_sent,
                "accounting_notified": accounting_notified,
                "drive_uploaded": drive_uploaded,
                "delivery_may_have_occurred": True,
                "invoice_number": invoice_number,
            }
            logger.critical("invoice_issuer_persistence_failed", extra={"context": context})
            return {
                "success": False,
                "error": f"Invoice issuer persistence failed: {error.reason}",
                "error_code": "invoice_issuer_persistence_failed",
                **_uncertainty(progress, invoice_number),
                "delivery_may_have_occurred": True,
            }
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as error:
            logger.warning(
                f"Invoice automation failed for practice {practice_id} "
                f"({type(error).__name__}): {error}",
            )
            return {"success": False, "error": str(error), **_uncertainty(progress, invoice_number)}
        except Exception as error:
            logger.exception("Unexpected error in invoice automation for practice %s", practice_id)
            return {"success": False, "error": str(error), **_uncertainty(progress, invoice_number)}

    async def run_automatic_invoice(self, practice_id: int, triggered_by: str) -> dict[str, Any]:
        """Background entry of the automatic run: a failure is never only a returned dict.

        Every ``success: False`` result and every exception becomes an error log with
        the code and the practice id, and a durable ``activity_log`` row on the practice
        (``invoice_run_failed``, once per run: the description carries the run id),
        listed on the admin Team Activity screen. When the database refuses the row, a
        file (ids and codes only) is buffered on the api volume and replayed later.
        Nothing is sent outside.
        """
        run_id = uuid.uuid4().hex
        try:
            result = await self.trigger_on_sending_invoice(practice_id, triggered_by)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Ids and codes only: the exception text can carry client data.
            logger.error(
                "invoice_run_raised",
                extra={
                    "context": {
                        "event": "invoice_run_raised",
                        "practice_id": practice_id,
                        "error_code": "invoice_run_raised",
                        "exception_type": type(exc).__name__,
                    }
                },
            )
            # Where the run stopped is unknown: assume the worst, never "nothing happened".
            result = {
                "success": False,
                "error": type(exc).__name__,
                "error_code": "invoice_run_raised",
                "delivery_may_have_occurred": True,
                "invoice_may_be_persisted": True,
            }
        if not result.get("success") and not await self._record_run_failure(
            practice_id, triggered_by, result, run_id
        ):
            result["failure_recorded"] = False
        return result

    async def _insert_failure_row(
        self, practice_id: int, performed_by: str, description: str, run_id: str
    ) -> None:
        marker = _run_marker(run_id)
        async with self.db_pool.acquire() as conn:
            async with conn.transaction():
                await conn.fetchval(_FAILURE_RECORD_LOCK_SQL, marker, _FAILURE_RECORD_LOCK_SEED)
                await conn.execute(
                    _FAILURE_INSERT_SQL,
                    "practice",
                    practice_id,
                    "invoice_run_failed",
                    performed_by,
                    description,
                    marker,
                )

    @classmethod
    async def replay_pending_failures(cls, db_pool: Any) -> None:
        """Startup entry: replay the buffer once (best effort, never raises but on cancel).

        Only the pool is needed, so the Drive and generator collaborators are not built.
        """
        service = cls.__new__(cls)
        service.db_pool = db_pool
        await service._replay_pending_failures()

    async def _replay_pending_failures(self) -> None:
        """Insert the pending failure files (idempotent), then move them to ``replayed/``.

        A file that cannot be parsed or inserted stays in ``pending/`` and blocks nothing. A
        replay error never reaches the caller; cancellation does.
        """
        try:
            async with _failure_replay_lock:
                root = _failure_root()
                records = await _thread_held_through_cancel(_read_pending_failures, root)
                for name, text in records:
                    if text is None:
                        continue  # unreadable: the read step already logged it
                    step = "parse"
                    try:
                        entry = json.loads(text)
                        replay_run_id = str(entry["run_id"])
                        practice_id = entry["practice_id"]
                        if not isinstance(practice_id, int) or isinstance(practice_id, bool):
                            raise ValueError
                        description = _failure_description(
                            str(entry["error_code"]),
                            mail=bool(entry.get("delivery_may_have_occurred")),
                            stored=bool(entry.get("invoice_may_be_persisted")),
                            run_id=replay_run_id,
                            invoice_number=_clean_number(entry.get("invoice_number")),
                        )
                        step = "insert"
                        await self._insert_failure_row(
                            practice_id, _FAILURE_REPLAY_PERFORMED_BY, description, replay_run_id
                        )
                        step = "move"
                        await _thread_held_through_cancel(_mark_failure_replayed, root, name)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        _log_replay_item_failed(step, name, exc)
                        continue
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(
                "invoice_run_failure_replay_failed",
                extra={
                    "context": {
                        "event": "invoice_run_failure_replay_failed",
                        "exception_type": type(exc).__name__,
                    }
                },
            )

    async def _buffer_failure(
        self,
        practice_id: int,
        triggered_by: str,
        code: str,
        mail: bool,
        stored: bool,
        run_id: str,
        invoice_number: str | None = None,
    ) -> bool:
        """Store the failure as one file: ids, codes, flags and the run's invoice number.

        No text, no address. The number is only there when the run had decided one.
        """
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id,
            "practice_id": practice_id,
            "error_code": code,
            "delivery_may_have_occurred": mail,
            "invoice_may_be_persisted": stored,
            "triggered_by_kind": "user" if "@" in (triggered_by or "") else "system",
        }
        if invoice_number:
            entry["invoice_number"] = invoice_number
        payload = json.dumps(entry, ensure_ascii=False)
        try:
            await _thread_held_through_cancel(_write_failure_file, _failure_root(), run_id, payload)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error(
                "invoice_run_failure_unrecorded",
                extra={
                    "context": {
                        "event": "invoice_run_failure_unrecorded",
                        "practice_id": practice_id,
                        "error_code": code,
                        "exception_type": type(exc).__name__,
                    }
                },
            )
            return False
        logger.error(
            "invoice_run_failure_buffered",
            extra={
                "context": {
                    "event": "invoice_run_failure_buffered",
                    "practice_id": practice_id,
                    "error_code": code,
                }
            },
        )
        return True

    async def _record_run_failure(
        self, practice_id: int, triggered_by: str, result: dict[str, Any], run_id: str
    ) -> bool:
        """Log and store the failure; False when neither the row nor the buffer took it."""
        error = str(result.get("error") or "")
        code = result.get("error_code")
        if not code:
            if error.startswith("PDF generation failed"):
                code = "invoice_pdf_failed"
            elif error == "Practice not found":
                code = "practice_not_found"
            elif error == "Client not found":
                code = "client_not_found"
            else:
                code = "invoice_run_failed"
        logger.error(
            "invoice_run_failed",
            extra={
                "context": {
                    "event": "invoice_run_failed",
                    "practice_id": practice_id,
                    "error_code": code,
                }
            },
        )
        mail = bool(result.get("delivery_may_have_occurred"))
        stored = bool(result.get("invoice_may_be_persisted"))
        # Only the generator's refusal text is kept, cut to 300 characters and only for a PDF
        # failure with nothing sent or stored. It is the exception message as the generator
        # produced it and is not scrubbed: it is not guaranteed free of the buyer's details.
        detail = (
            f" ({error[:300]})" if code == "invoice_pdf_failed" and not (mail or stored) else ""
        )
        number = _clean_number(result.get("invoice_number"))
        description = _failure_description(
            code, mail=mail, stored=stored, run_id=run_id, detail=detail, invoice_number=number
        )
        # Earlier buffered failures first; whatever happens there never blocks this one.
        await self._replay_pending_failures()
        for attempt, pause in enumerate(_FAILURE_RECORD_BACKOFF):
            try:
                await self._insert_failure_row(practice_id, triggered_by, description, run_id)
                return True
            except asyncio.CancelledError:
                raise
            except Exception:
                if attempt < len(_FAILURE_RECORD_BACKOFF) - 1:
                    await asyncio.sleep(pause)
        # The database refused every attempt: keep a durable file for the next replay.
        return await self._buffer_failure(
            practice_id, triggered_by, code, mail, stored, run_id, invoice_number=number
        )

    async def _send_invoice_email_to_client(
        self,
        client_email: str,
        client_name: str,
        invoice_number: str,
        pdf_bytes: bytes,
        filename: str,
        amount: float,
        triggered_by: str | None = None,
        team_member_email: str | None = None,
    ) -> bool:
        """Send invoice email to client via internal email API (sender: zantara@balizero.com)."""
        subject = f"Invoice {invoice_number} from Bali Zero"
        # The Bali Zero logo lives on the invoice PDF attachment (top-right,
        # rendered by invoice_generator.py), NOT in the email body — Antonello
        # 2026-06-17: "hai fatto html sul messaggio email, non su allegato".
        body_html = (
            f"<p>Dear {_esc(client_name, quote=True)},</p>"
            f"<p>Thank you for choosing Bali Zero for your business in Indonesia.</p>"
            f"<p>Please find your invoice attached to this email.</p>"
            f"<p><b>Invoice Details:</b><br>"
            f"Invoice Number: {_esc(invoice_number, quote=True)}<br>"
            f"Amount Due: IDR {amount:,.0f}<br>"
            f"Payment Terms: Net 2 days</p>"
            f"<p>Payment can be made via bank transfer to the details provided on the invoice.</p>"
            f"<p>We look forward to serving you!</p>"
            f"<p>Best regards,<br>Zantara — Bali Zero Team</p>"
            f"<hr><small>For support: {_esc(ACCOUNTING_EMAIL, quote=True)} | WhatsApp: "
            f"{_esc(str(settings.CLIENT_CONTACT_WHATSAPP), quote=True)}</small>"
        )

        cc_emails = list(INVOICE_CC_EMAILS)
        if (
            team_member_email
            and team_member_email not in cc_emails
            and team_member_email != client_email
        ):
            cc_emails.append(team_member_email)
        if triggered_by and triggered_by not in cc_emails and triggered_by != client_email:
            cc_emails.append(triggered_by)

        pdf_b64 = base64.b64encode(pdf_bytes).decode()
        payload: dict[str, Any] = {
            "to": client_email,
            "subject": subject,
            "body": body_html,
            "cc": ", ".join(cc_emails),
            "attachments": [{"name": filename, "content": pdf_b64}],
            # Context for the endpoint's @balizero.com CC hard rule
            # (Antonello 2026-06-17): invoice → asya@ accounting.
            "email_type": "invoice_client",
            "assigned_to": team_member_email,
        }
        client = await get_email_client()
        response = await client.post(
            _EMAIL_API_URL,
            headers={"X-API-Key": _EMAIL_API_KEY},
            json=payload,
        )
        response.raise_for_status()
        # The endpoint answers 200 when every provider failed: its body says so.
        raise_if_not_delivered(response)

        logger.info(
            "Invoice email sent to %s from zantara@ (cc count: %s)",
            redact_identifier_for_log(client_email),
            len(cc_emails),
        )
        return True

    async def _send_accounting_notification(
        self,
        client_data: dict,
        practice_data: dict,
        invoice_number: str,
        pdf_bytes: bytes,
        filename: str,
        entity: InvoiceEntity,
        amount: float,
        client_email_status: str = "sent",
    ) -> bool:
        """Send notification email to accounting (Asya) via internal email API.

        ``client_email_status`` says what really happened to the client's own mail:
        "sent", "failed" (the send raised) or "no_email" (the client has no address).
        The text never claims the client was emailed unless it was.
        """
        subject = f"[TEAM] New Invoice {invoice_number} - {client_data['full_name']}"
        name = client_data["full_name"]
        name_html = _esc(name, quote=True)
        if client_email_status == "no_email":
            intro = (
                f"Hi Asya — a new invoice has been generated for {name_html}. The client has NO email "
                "address on file, so the invoice was NOT emailed to them. PDF attached."
            )
            first_step = (
                "Send the invoice to the client yourself: contact them by WhatsApp or another "
                "channel (they were not emailed) and follow up on payment"
            )
        elif client_email_status == "failed":
            intro = (
                f"Hi Asya — a new invoice has been generated for {name_html}, but the email to the "
                "client FAILED, so they have NOT received it. PDF attached."
            )
            first_step = (
                "Send the invoice to the client yourself by WhatsApp or another channel "
                "(the automatic email failed) and follow up on payment"
            )
        else:
            intro = (
                f"Hi Asya — a new invoice has been generated and sent to {name_html}. PDF attached."
            )
            first_step = "Reach out to the client via WhatsApp for payment follow-up"
        body_html = team_email_html(
            title=f"New Invoice {_esc(invoice_number, quote=True)}",
            intro=intro,
            meta_rows=[
                ("Client", name_html),
                (
                    "Email",
                    _esc(client_data.get("email") or "— (no email on file)", quote=True),
                ),
                ("Practice", _esc(f"#{practice_data['id']}", quote=True)),
                ("Issuing Company", _esc(str(entity.company_name), quote=True)),
                ("Bank Name", _esc(str(entity.bank_name), quote=True)),
                ("Amount", f"IDR {amount:,.0f}"),
            ],
            body_html=(
                "<b>Next steps:</b>"
                "<ol style='margin:6px 0 4px 18px;padding:0;'>"
                f"<li>{first_step}</li>"
                "<li>Keep an eye on our bank account</li>"
                "<li>Once payment comes through, confirm it on the "
                "<a href='https://kita.balizero.com/accounting'>Accounting page</a>, "
                "then move the practice to ON PROCESS</li>"
                "</ol>"
            ),
            cta_label="Open practice in CRM",
            # int(): the practice id is an integer key, so only digits can reach the href.
            cta_url=f"https://kita.balizero.com/process/{int(practice_data['id'])}",
            signature="Zantara CRM",
        )

        pdf_b64 = base64.b64encode(pdf_bytes).decode()
        payload: dict[str, Any] = {
            "to": ACCOUNTING_EMAIL,
            "subject": subject,
            "body": body_html,
            "attachments": [{"name": filename, "content": pdf_b64}],
        }
        client = await get_email_client()
        response = await client.post(
            _EMAIL_API_URL,
            headers={"X-API-Key": _EMAIL_API_KEY},
            json=payload,
        )
        response.raise_for_status()
        raise_if_not_delivered(response)

        logger.info("Accounting notification sent to %s from zantara@", ACCOUNTING_EMAIL)
        return True

    async def _record_invoice_sent_on_client_timeline(
        self, practice_data: dict, invoice_number: str, triggered_by: str | None
    ) -> None:
        """Client-visible "Invoice sent" entry, written ONLY after the client mail really went out.

        The status move writes "Invoice being prepared" before this automation runs; on no_email
        or failed nothing client-visible is added (the team and accounting notices cover those).
        Best effort: a missing table or a write error never fails the invoice flow.
        """
        if practice_data.get("client_visible") is False or practice_data.get("client_id") is None:
            return
        try:
            async with self.db_pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO timeline_events (
                        client_id, practice_id, event_type, title, description,
                        event_date, client_visible, color, created_by
                    )
                    VALUES ($1, $2, 'payment_due', 'Invoice sent', $3, NOW(), true, 'warning', $4)
                    """,
                    practice_data["client_id"],
                    practice_data["id"],
                    f"Invoice {invoice_number}",
                    triggered_by,
                )
        except Exception as exc:
            if getattr(exc, "sqlstate", None) != "42P01":
                logger.warning(
                    "Could not write the invoice-sent timeline entry for practice %s: %s",
                    practice_data.get("id"),
                    type(exc).__name__,
                )

    async def _fetch_practice_data(self, practice_id: int) -> dict | None:
        """Fetch practice data from database."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT
                    p.*,
                    pt.code as practice_type_code,
                    pt.name as practice_type_name,
                    c.google_drive_folder_id as client_drive_folder_id
                FROM practices p
                LEFT JOIN practice_types pt ON p.practice_type_id = pt.id
                LEFT JOIN clients c ON p.client_id = c.id
                WHERE p.id = $1
                """,
                practice_id,
            )
            return dict(row) if row else None

    async def _resolve_issuer(
        self, practice_id: int, practice_type_code: str | None
    ) -> InvoiceIssuerDecision:
        try:
            async with self.db_pool.acquire() as conn:
                row = await conn.fetchrow(
                    """SELECT NOW() AS db_now, p.id IS NOT NULL AS practice_exists,
                    i.practice_id IS NOT NULL AS invoice_row_exists, i.issuer_entity_key,
                    i.issuer_routed_at, p.documents AS practice_documents,
                    i.invoice_number AS existing_invoice_number
                    FROM (SELECT $1::integer AS practice_id) AS requested
                    LEFT JOIN public.practices AS p ON p.id = requested.practice_id
                    LEFT JOIN public.invoices AS i ON i.practice_id = requested.practice_id""",
                    practice_id,
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            state = getattr(exc, "sqlstate", None)
            raise InvoiceIssuerResolutionError(
                "issuer_schema_missing" if state == "42703" else "lookup_failed"
            ) from None
        if row is None:
            raise InvoiceIssuerResolutionError("invalid_lookup_result")
        data = dict(row)
        if data.get("practice_exists") is not True:
            raise InvoiceIssuerResolutionError("practice_missing")
        lookup_at = data.get("db_now")
        if (
            not isinstance(lookup_at, datetime)
            or lookup_at.tzinfo is None
            or lookup_at.utcoffset() is None
        ):
            raise InvoiceIssuerResolutionError("invalid_routing_timestamp")
        row_exists = data.get("invoice_row_exists")
        if not isinstance(row_exists, bool):
            raise InvoiceIssuerResolutionError("invalid_lookup_result")
        key, routed_at = data.get("issuer_entity_key"), data.get("issuer_routed_at")
        stored_number = data.get("existing_invoice_number")
        existing_number = (
            stored_number if isinstance(stored_number, str) and stored_number.strip() else None
        ) or _documents_invoice_number(data.get("practice_documents"))
        if row_exists:
            if key is None and routed_at is None:
                entity = ENTITIES.get(DEFAULT_ENTITY_KEY)
                if entity is None or entity.missing_fields():
                    raise InvoiceIssuerResolutionError("default_entity_invalid")
                return InvoiceIssuerDecision(
                    entity, lookup_at, lookup_at, "legacy_row", existing_number
                )
            if not isinstance(key, str) or not key.strip() or routed_at is None:
                raise InvoiceIssuerResolutionError("invalid_stored_binding")
            if (
                not isinstance(routed_at, datetime)
                or routed_at.tzinfo is None
                or routed_at.utcoffset() is None
            ):
                raise InvoiceIssuerResolutionError("invalid_stored_binding")
            entity = ENTITIES.get(key)
            if entity is None:
                raise InvoiceIssuerResolutionError("unknown_stored_issuer")
            if entity.missing_fields():
                raise InvoiceIssuerResolutionError("incomplete_stored_issuer")
            return InvoiceIssuerDecision(entity, routed_at, lookup_at, "stored", existing_number)
        marker = self._legacy_invoice_marker(data.get("practice_documents"))
        if marker == "orphaned":
            raise InvoiceIssuerResolutionError("orphaned_issuer_metadata")
        if marker == "legacy":
            entity = ENTITIES.get(DEFAULT_ENTITY_KEY)
            if entity is None or entity.missing_fields():
                raise InvoiceIssuerResolutionError("default_entity_invalid")
            return InvoiceIssuerDecision(
                entity, lookup_at, lookup_at, "legacy_documents", existing_number
            )
        try:
            entity = resolve_invoice_entity(practice_type_code, lookup_at)
        except TypeError:
            raise InvoiceIssuerResolutionError("invalid_practice_type_code") from None
        except (ValueError, KeyError):
            raise InvoiceIssuerResolutionError("default_entity_invalid") from None
        return InvoiceIssuerDecision(entity, lookup_at, lookup_at, "new", existing_number)

    @staticmethod
    def _legacy_invoice_marker(documents: Any) -> Literal["none", "legacy", "orphaned"]:
        value = documents
        try:
            for _ in range(2):
                if isinstance(value, str):
                    value = json.loads(value)
                else:
                    break
        except (TypeError, json.JSONDecodeError):
            raise InvoiceIssuerResolutionError("ambiguous_legacy_metadata") from None
        # practices.documents is a JSON LIST of document dicts in production (intake writer,
        # CRM add-document route), '[]' by default. The invoice marker is only ever a dict key,
        # so a list of any content carries no marker, same as NULL. Anything else that is not
        # an object stays ambiguous and fails closed.
        if value is None or isinstance(value, list):
            return "none"
        if not isinstance(value, dict):
            raise InvoiceIssuerResolutionError("ambiguous_legacy_metadata")
        if not value or "invoice" not in value:
            return "none"
        invoice = value["invoice"]
        if invoice is None:
            return "legacy"
        if not isinstance(invoice, dict):
            raise InvoiceIssuerResolutionError("ambiguous_legacy_metadata")
        if "issuer_entity_key" in invoice or "issuer_routed_at" in invoice:
            return "orphaned"
        return "legacy"

    async def _fetch_bill_to(self, company_id: int | None) -> dict[str, str | None]:
        if company_id is None:
            return {}
        async with self.db_pool.acquire() as conn:
            return await fetch_bill_to(conn, company_id) or {}

    async def _fetch_client_data(self, client_id: int) -> dict | None:
        """Fetch client data from database."""
        async with self.db_pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT id, full_name, email, phone, address, nationality
                FROM clients
                WHERE id = $1
                """,
                client_id,
            )
            return dict(row) if row else None

    async def _update_practice_with_invoice(
        self,
        practice_id: int,
        invoice_info: dict,
        triggered_by: str,
        *,
        issuer_decision: InvoiceIssuerDecision,
        invoice_attempt_id: str,
        run_amounts: tuple[float, float, Any] | None = None,
        progress: dict[str, bool] | None = None,
    ) -> None:
        """Persist the invoice; any database failure is a loud persistence error."""
        try:
            await self._persist_invoice(
                practice_id,
                invoice_info,
                triggered_by,
                issuer_decision=issuer_decision,
                invoice_attempt_id=invoice_attempt_id,
                run_amounts=run_amounts,
                progress=progress,
            )
        except (asyncio.CancelledError, InvoiceIssuerPersistenceError):
            raise
        except Exception as exc:
            raise InvoiceIssuerPersistenceError(
                "write_failed", getattr(exc, "sqlstate", None)
            ) from None

    async def _persist_invoice(
        self,
        practice_id: int,
        invoice_info: dict,
        triggered_by: str,
        *,
        issuer_decision: InvoiceIssuerDecision,
        invoice_attempt_id: str,
        run_amounts: tuple[float, float, Any] | None = None,
        progress: dict[str, bool] | None = None,
    ) -> None:
        """Update practice with invoice information (dual-write: JSONB + invoices table).

        ``run_amounts`` is (quoted, discount, PPh) as the run built the PDF and the mails
        from them. The row is stored only while it still says the same; otherwise the
        persist is refused, since the client was told other amounts.
        """
        async with self.db_pool.acquire() as conn:
            # ── 1. Fetch practice for amount + client_id + discount ───────────
            # Defensive try/except keeps the dual-write working on databases
            # that have not yet applied migration 158.
            try:
                practice_row = await conn.fetchrow(
                    "SELECT client_id, quoted_price, discount_amount, metadata"
                    " FROM practices WHERE id = $1",
                    practice_id,
                )
            except Exception as fetch_exc:
                if getattr(fetch_exc, "sqlstate", None) == "42703":
                    practice_row = await conn.fetchrow(
                        "SELECT client_id, quoted_price, metadata FROM practices WHERE id = $1",
                        practice_id,
                    )
                else:
                    raise

            if not practice_row:
                raise InvoiceIssuerPersistenceError("write_failed")
            generated_at = None
            if invoice_info.get("invoice_generated_at"):
                try:
                    generated_at = datetime.fromisoformat(invoice_info["invoice_generated_at"])
                except (TypeError, ValueError):
                    pass
            quoted = float(practice_row["quoted_price"] or 0)
            try:
                discount = float(practice_row.get("discount_amount") or 0)
            except (AttributeError, KeyError, TypeError):
                discount = 0.0
            try:
                quoted, discount = _invoice_amounts(quoted, discount)
            except InvoiceAmountError as error:
                # The row changed after the check at the start of the run.
                raise InvoiceIssuerPersistenceError("invoice_amount_changed") from error
            # amount_idr stores the post-discount total (DPP): gross, with or without
            # PPh. discount_amount_idr mirrors the discount. A PPh the client withholds
            # (K127) goes to pph_expected_idr (migration 238), the accounting contract:
            # the matcher reads a transfer of amount_idr - pph_expected_idr as "net of
            # PPh" (services/accounting/matcher.py _amount_signals) and outstanding is
            # amount_idr - pph_expected_idr - paid. TOTAL DUE on the PDF is that net.
            pph, pph_tracked = _row_pph(practice_row, practice_id)
            pph_expected = pph.amount_on(quoted - discount) if pph else 0
            if run_amounts is not None and (quoted, discount, pph_expected) != tuple(run_amounts):
                # Amounts, PPh or discount moved between the PDF and the persist.
                raise InvoiceIssuerPersistenceError("invoice_amount_changed")
            args = (
                practice_id,
                practice_row["client_id"],
                invoice_info.get("invoice_number") or None,
                invoice_info.get("source", "local_pdf"),
                quoted - discount,
                discount,
                invoice_info.get("invoice_drive_id") or None,
                invoice_info.get("invoice_drive_link") or None,
                bool(invoice_info.get("email_sent", False)),
                bool(invoice_info.get("accounting_notified", False)),
                generated_at,
                issuer_decision.entity.key,
                issuer_decision.routed_at,
                DEFAULT_ENTITY_KEY,
            )
            if progress is not None:
                # Before the first statement that can commit: a write whose acknowledgement
                # is lost may still have been applied.
                progress["invoice_may_be_persisted"] = True
            pph_written = False
            if pph_tracked:
                # A process that has (or had) a PPh also writes pph_expected_idr. A
                # process that never had one keeps the write below unchanged, so its
                # pph_expected_idr stays the column default 0.
                try:
                    persisted = await conn.fetchrow(_INVOICE_UPSERT_PPH_SQL, *args, pph_expected)
                    pph_written = True
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if getattr(exc, "sqlstate", None) != "42703":
                        raise InvoiceIssuerPersistenceError(
                            "write_failed", getattr(exc, "sqlstate", None)
                        ) from None
                    logger.warning(
                        "invoices.pph_expected_idr missing (migration 238): practice %s "
                        "invoiced without its PPh of %s IDR recorded",
                        practice_id,
                        pph_expected,
                    )
            if not pph_written:
                try:
                    persisted = await conn.fetchrow(_INVOICE_UPSERT_SQL, *args)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if getattr(exc, "sqlstate", None) != "42703":
                        raise InvoiceIssuerPersistenceError(
                            "write_failed", getattr(exc, "sqlstate", None)
                        ) from None
                    # Fallback for databases without migration 158 (discount_amount_idr).
                    pre158_args = (*args[:5], *args[6:])
                    try:
                        persisted = await conn.fetchrow(_INVOICE_UPSERT_PRE158_SQL, *pre158_args)
                    except asyncio.CancelledError:
                        raise
                    except Exception as fallback_exc:
                        raise InvoiceIssuerPersistenceError(
                            "write_failed", getattr(fallback_exc, "sqlstate", None)
                        ) from None
            if persisted is None or persisted["issuer_entity_key"] != issuer_decision.entity.key:
                raise InvoiceIssuerPersistenceError("issuer_conflict")
            persisted_at = persisted["issuer_routed_at"]
            if (
                not isinstance(persisted_at, datetime)
                or persisted_at.tzinfo is None
                or persisted_at.utcoffset() is None
            ):
                raise InvoiceIssuerPersistenceError("invalid_persisted_binding")

            # ── 2. JSONB write (backward compat — kept until Sprint 3 cleanup) ─
            existing_docs = await conn.fetchval(
                "SELECT documents FROM practices WHERE id = $1",
                practice_id,
            )

            documents: dict = {}
            existing_list = False
            if existing_docs:
                if isinstance(existing_docs, str):
                    try:
                        docs_str = existing_docs.strip()
                        if docs_str:
                            parsed = json.loads(docs_str)
                            if isinstance(parsed, str):
                                parsed = json.loads(parsed)
                            if isinstance(parsed, list):
                                existing_list = bool(parsed)
                            documents = parsed if isinstance(parsed, dict) else {}
                    except (json.JSONDecodeError, TypeError):
                        documents = {}
                elif isinstance(existing_docs, dict):
                    documents = existing_docs
                elif isinstance(existing_docs, list):
                    existing_list = True

            if existing_list:
                # Non-empty document list: keep it. The invoices row above is the source
                # of truth; never replace the client's documents with the invoice dict.
                logger.info(
                    "Practice %s documents is a non-empty list; skipping JSONB invoice write",
                    practice_id,
                )
            else:
                documents["invoice"] = invoice_info
                documents["invoice"]["issuer_entity_key"] = persisted["issuer_entity_key"]
                documents["invoice"]["issuer_routed_at"] = persisted_at.isoformat()

                # payment_status is NOT reset here: FE ciclo is unpaid→partial→paid
                # (no 'pending' state). Keep whatever value was set before.
                # Pass dict directly — the api pool's jsonb codec encodes once
                # via json.dumps. Double-encoding (calling json.dumps here AND
                # letting the codec re-encode) was the root cause of the
                # discount_log audit trail landing as a JSONB string scalar in
                # production (observed 2026-05-06 on practice_id=390).
                # The array guard closes the race with a list writer: never replace
                # a non-empty array that appeared after the read above.
                await conn.execute(
                    """
                    UPDATE practices
                    SET documents = $1, updated_at = NOW()
                    WHERE id = $2
                      AND CASE WHEN jsonb_typeof(documents) = 'array'
                               THEN jsonb_array_length(documents) = 0
                               ELSE TRUE END
                    """,
                    documents,
                    practice_id,
                )
            await invalidate_crm_stats()  # F32

            # ── 4. Activity log ───────────────────────────────────────────────
            await conn.execute(
                """
                INSERT INTO activity_log (
                    entity_type, entity_id, action, performed_by, description
                ) VALUES ($1, $2, $3, $4, $5)
                """,
                "practice",
                practice_id,
                "invoice_generated",
                triggered_by,
                activity_description(
                    invoice_info["invoice_number"],
                    client_email_outcome(
                        bool(invoice_info.get("email_sent")),
                        bool(invoice_info.get("email_attempted")),
                    ),
                ),
            )

        logger.info("Practice %s updated with invoice information", practice_id)

    async def regenerate_invoice(
        self,
        practice_id: int,
        triggered_by: str,
    ) -> dict[str, Any]:
        """
        Manually regenerate and resend invoice for a practice.

        Useful if:
        - Client lost the invoice email
        - Need to send updated version
        - Previous automation failed
        """
        logger.info("Manual invoice regeneration requested for practice %s", practice_id)
        return await self.trigger_on_sending_invoice(practice_id, triggered_by)
