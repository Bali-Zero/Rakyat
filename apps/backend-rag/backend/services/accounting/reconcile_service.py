"""Reconciliation confirm service — the single writer of payment state.

When Asya confirms a match, this is the ONLY path that mutates
practices.payment_status / paid_amount (superscar #9: never a side-channel).
Everything happens in one transaction:
  1. update practices (payment_status, paid_amount) — same columns the CRM PATCH uses
  2. fill invoices (paid_date, payment_method, payment_reference, paid_amount_idr)
  3. mark bank_transactions reconciled (4-state) + link practice/invoice
  4. insert a weekly_cashout row (the money-log, with price decomposition)
  5. insert an immutable reconciliation_log row (audit)
Then invalidate the same cache keys the CRM uses.

Cash-basis, IDR. The accountant has already chosen the match; this records it.

Undo (owner decision 2026-12-01, replacing owner rule (b), "the same WITA day"): a confirmation,
a bank transfer's or a cash receipt's, is taken back ANY day; an older one (not of today) reverts
money only and is refused when it started the case (the team has worked on it since). undo_position is the one read-only decision; undo_confirmation takes the
same decision under its locks. Every undo is recorded (append-only), never erased.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

import asyncpg

from backend.services.accounting.companies import company_key_for_account, company_key_for_issuer
from backend.services.accounting.invoice_balance import PAID_IDR_SQL, invoice_balance_idr
from backend.services.accounting.matcher import (
    EXACT_TOLERANCE_IDR,
    PPH23_RATE,
    fx_tolerance_idr,
    matches_net_of_withholding,
)
from backend.services.invoicing.entities import ENTITIES

logger = logging.getLogger(__name__)

# invoices.payment_reference is VARCHAR(120) (migration 238). The page sends the whole bank line,
# which can be longer (140 characters in production on 2026-12-02): the invoice keeps the first
# 120, the whole line stays on the bank transaction the confirmation links.
PAYMENT_REFERENCE_MAX = 120

# The values weekly_cashout.payment_method accepts: CHECK ck_cashout_payment_method,
# migration 238_accounting_asya.sql. Anything else would reach the CHECK and come back as a 500.
PAYMENT_METHODS = ("cash", "bank_transfer", "card")

# The largest money argument a confirmation takes: far above any real invoice, far below BIGINT.
MONEY_MAX_IDR = 10**15

# Mirrors crm_practices PAYMENT_STATUS_VALUES — keep in sync.
PAYMENT_STATUS_VALUES = ("unpaid", "partial", "paid")

# Migration 125 binds one invoice to each billed practice. A legacy payment can
# live on either record. Never subtract it twice when they both carry it.
INVOICE_BALANCE_SQL = f"""
    i.amount_idr - COALESCE(i.pph_expected_idr, 0)
    - {PAID_IDR_SQL}
"""

_CASH_APPLIED = """
    SELECT COALESCE(sum(amount_idr), 0) FROM weekly_cashout
    WHERE linked_practice_id=$1 AND direction='in' AND type='invoice_payment'
      AND payment_method='cash' AND reversed_by_id IS NULL
"""

# The refusal of a confirmation on a paid case whose invoice has no room left for it.
INVOICE_ALREADY_PAID = "The invoice is already paid: this payment would exceed its amount."

# The note of a confirmation recorded in historical mode: a payment that arrived in the past,
# reconciled now. The practice listener sends no email for the change it made.
HISTORICAL_NOTE = "historical: recorded without notifications"

# What a cash receipt's before_state keeps besides the dates: the invoice's paid amount and the
# case's paid amount before it. They can differ (the receipt normalises both to the larger), so an
# undo puts both back exactly instead of subtracting the receipt.
_CASH_PRIOR_KEYS = ("invoice_paid_amount_idr", "practice_paid_amount")

# A standing confirmation: a confirmation log row (it names a case, and its note is none or the
# historical one) that nothing reverses. Written for an alias `r` over reconciliation_log.
STANDING_CONFIRMATION_SQL = f"""
    r.reversal_of_id IS NULL AND r.practice_id IS NOT NULL
    AND (r.note IS NULL OR r.note = '{HISTORICAL_NOTE}')
    AND NOT EXISTS (SELECT 1 FROM reconciliation_log u WHERE u.reversal_of_id = r.id)
"""

# What a transfer has already applied: the sum of its standing confirmations, derived from the
# log and never stored. A scalar subquery over an alias `bt` of bank_transactions, so every
# reader (confirm, inbox, done today) reads the amount one way. Remaining = amount_idr - this.
TRANSFER_APPLIED_SQL = f"""(
    SELECT COALESCE(SUM(r.amount_applied_idr), 0)::bigint FROM reconciliation_log r
    WHERE r.bank_txn_id = bt.id AND {STANDING_CONFIRMATION_SQL}
)"""


@dataclass
class ConfirmResult:
    practice_id: int
    invoice_id: int | None
    cashout_id: int
    reconciliation_log_id: int
    status_before: str | None
    status_after: str


class ReconcileError(Exception):
    """Raised on an invalid confirm request (bad status, missing practice).

    `code` is an optional stable snake_case word (not_confirmed, nothing_to_undo,
    newer_entry_first, link_reopened_since, started_case, undo_not_recordable, ...) that a
    screen can branch on; the text stays the human message.
    """

    def __init__(self, message: str = "", code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


async def _transfer_company(conn: asyncpg.Connection, bank_txn_id: int) -> str:
    """The company that owns the account a transfer reached; refuses an account no company owns."""
    account = await conn.fetchval(
        "SELECT bs.account_number FROM bank_transactions bt"
        " JOIN bank_statements bs ON bs.id = bt.statement_id WHERE bt.id = $1",
        bank_txn_id,
    )
    company = company_key_for_account(account)
    if company is None:
        raise ReconcileError(
            f"bank transaction {bank_txn_id} reached an account no issuing company owns"
        )
    return company


def _require_issuer(company: str, issuer_entity_key: str | None, bank_txn_id: int, invoice_id: int) -> None:
    """Owner rule d: a transfer into one company's account never settles another company's invoice.

    confirm_payment lifts it for a named invoice on the accountant's explicit word (other_company);
    a link never does.
    """
    if company_key_for_issuer(issuer_entity_key) != company:
        raise ReconcileError(
            f"invoice {invoice_id} was issued by another company than the owner of the account"
            f" bank transaction {bank_txn_id} reached"
        )


# What the CRM writes when a case enters On Process by hand (crm_practices STATUS_TIMELINE_EVENTS
# and its activity row): the client's timeline entry and the card's status history.
START_TIMELINE_EVENT = ("milestone", "Application in process", "info")
_UNDEFINED_TABLE = "42P01"


async def _record_start(
    conn: asyncpg.Connection, prac: asyncpg.Record, by: str, *, paid_invoice_id: int | None = None
) -> None:
    """Record one start. A separate Accounting start identifies its settled invoice."""
    # As the CRM PATCH: bool(client_visible), so a NULL visibility writes no entry.
    if prac["client_id"] is not None and bool(prac["client_visible"]):
        event_type, title, color = START_TIMELINE_EVENT
        try:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO timeline_events (
                        client_id, practice_id, event_type, title, description,
                        event_date, client_visible, color, created_by
                    )
                    VALUES ($1, $2, $3, $4, $5, NOW(), true, $6, $7)
                    """,
                    prac["client_id"],
                    prac["id"],
                    event_type,
                    title,
                    prac["client_summary"] or "Status: on_process",
                    color,
                    by,
                )
        except asyncpg.PostgresError as exc:
            if getattr(exc, "sqlstate", None) != _UNDEFINED_TABLE:
                raise
    await conn.execute(
        """
        INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description, changes)
        VALUES ('practice', $1, 'updated', $2, 'Updated: status', $3)
        """,
        prac["id"],
        by,
        {"status": "on_process"} if paid_invoice_id is None else {
            "status": "on_process", "source": "accounting_paid_start", "invoice_id": paid_invoice_id,
        },
    )


def _iso(value: date | datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _iso_week_label(d: date) -> str:
    """A human week label like Asya's tabs, derived from ISO week."""
    iso = d.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


async def confirm_payment(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int | None,
    practice_id: int,
    invoice_id: int | None,
    amount_applied_idr: int,
    new_status: str,
    confirmed_by: str,
    payment_method: str = "bank_transfer",
    payment_reference: str | None = None,
    pph_withheld_idr: int = 0,
    bank_fee_idr: int = 0,
    # price decomposition (Asya's sheet) — optional, defaults to 0
    pnbp_idr: int = 0,
    urgent_idr: int = 0,
    rptka_imta_idr: int = 0,
    margin_idr: int = 0,
    movement_date: date | None = None,
    historical: bool = False,
    other_company: bool = False,
    prior_recorded_idr: int | None = None,
    seen_balance_idr: int | None = None,
) -> ConfirmResult:
    """Confirm a payment match in one transaction. Returns the audit ids.

    `new_status` must be one of PAYMENT_STATUS_VALUES. `amount_applied_idr` is
    what actually landed (net of withholding/fees); the gross is recorded via
    the decomposition + pph/fee fields. On the bank path it is at most what is left of the
    transfer (TRANSFER_APPLIED_SQL); the transfer becomes `matched` only when that leaves
    nothing (within the matcher's tolerance), else it stays `unmatched`, ids NULL. `historical` records the same rows and
    marks the audit row with HISTORICAL_NOTE, so no email follows the change
    (see recorded_without_notifications). A historical confirmation runs in a transaction of
    its own: the listener recognises its change by the transaction's instant, which another
    change made in the same transaction would share.
    """
    if new_status not in PAYMENT_STATUS_VALUES:
        raise ReconcileError(
            f"new_status must be one of {PAYMENT_STATUS_VALUES}, got {new_status!r}"
        )
    if historical and conn.is_in_transaction():
        raise ReconcileError(
            "a historical confirmation runs in a transaction of its own, not inside another"
        )
    if payment_method not in PAYMENT_METHODS:
        raise ReconcileError(f"payment_method must be one of {PAYMENT_METHODS}")
    if amount_applied_idr <= 0:
        raise ReconcileError("The amount to apply must be more than zero.")
    deductions = (pph_withheld_idr, bank_fee_idr, pnbp_idr, urgent_idr, rptka_imta_idr, margin_idr)
    if any(value < 0 for value in deductions):
        raise ReconcileError("Withholding, fee and price parts cannot be negative.")
    if any(value > MONEY_MAX_IDR for value in (amount_applied_idr, *deductions)):
        raise ReconcileError("An amount is larger than the system accepts.")
    if payment_reference is not None:
        payment_reference = payment_reference[:PAYMENT_REFERENCE_MAX]

    # D4 guard: the price decomposition must reconcile to the recorded final
    # price. final_price_idr is computed below as the sum; if the caller also
    # supplied a decomposition, an internally inconsistent row is a real bug.
    decomposition_sum = pnbp_idr + urgent_idr + rptka_imta_idr + margin_idr
    if decomposition_sum > 0 and amount_applied_idr > 0 and decomposition_sum != amount_applied_idr:
        # not fatal (amount may be net of withholding/fees), but warn loudly
        logger.warning(
            "reconcile: decomposition sum %s != amount_applied %s (practice=%s) — "
            "expected if PPh/fee withheld (pph=%s fee=%s)",
            decomposition_sum, amount_applied_idr, practice_id, pph_withheld_idr, bank_fee_idr,
        )

    # D5 guard: a 'paid' status with an amount far below a single invoice is a
    # likely fat-finger — surface it (the accountant still owns the decision).
    if new_status == "paid" and invoice_id is not None:
        logger.info(
            "reconcile: marking practice %s PAID via invoice %s for %s IDR by %s",
            practice_id, invoice_id, amount_applied_idr, confirmed_by,
        )

    async with conn.transaction():
        # 0. A bank transaction is confirmed as a payment at most once: lock its row FIRST,
        #    so a concurrent confirmation of the same row waits and then sees it matched.
        if bank_txn_id is not None:
            bank = await conn.fetchrow(
                "SELECT direction, reconciled_status, amount_idr FROM bank_transactions"
                " WHERE id = $1 FOR UPDATE",
                bank_txn_id,
            )
            if bank is None:
                raise ReconcileError(f"bank transaction {bank_txn_id} not found")
            if bank["direction"] != "credit":
                raise ReconcileError(f"bank transaction {bank_txn_id} is not a credit")
            if bank["reconciled_status"] != "unmatched":
                raise ReconcileError(f"bank transaction {bank_txn_id} is not unmatched")
            # A transfer is applied in parts, never beyond what is left of it: the excess of an
            # overpayment stays in the inbox to be matched.
            # Read once the lock is held, in a statement of its own: its snapshot then counts a
            # confirmation that committed while this one waited (a partly applied transfer stays
            # `unmatched`, so nothing on the locked row itself would show it).
            applied = await conn.fetchval(
                f"SELECT {TRANSFER_APPLIED_SQL} FROM bank_transactions bt WHERE bt.id = $1",
                bank_txn_id,
            )
            remaining = Decimal(bank["amount_idr"]) - Decimal(applied)
            if amount_applied_idr > remaining:
                raise ReconcileError(
                    f"bank transaction {bank_txn_id} has only {remaining} left to apply,"
                    f" not {amount_applied_idr}"
                )

        # 1. Read current practice state (lock the row) — verify it exists.
        prac = await conn.fetchrow(
            "SELECT id, payment_status, paid_amount, status, client_id, client_visible,"
            " client_summary, start_date FROM practices WHERE id = $1 FOR UPDATE",
            practice_id,
        )
        if prac is None:
            raise ReconcileError(f"practice {practice_id} not found")
        status_before = prac["payment_status"]
        # Owner rule (a): paid in full, a case waiting for payment starts. A historical
        # confirmation never moves the case: the listener recognises it only while the
        # case's status is unchanged, and an old payment must not email anyone.
        starts = not historical and new_status == "paid" and case_waits_for_payment(prac["status"])
        prior_paid = int(prac["paid_amount"] or 0)
        if prior_recorded_idr is not None:
            prior_paid = max(prior_paid, prior_recorded_idr)
        new_paid = prior_paid + amount_applied_idr

        # 1b. A given invoice must exist and belong to this practice, before any write.
        invoice_amount = None
        invoice_issuer = None
        invoice_paid_date = None
        invoice_paid_amount = None
        if invoice_id is not None:
            inv = await conn.fetchrow(
                "SELECT i.practice_id, i.amount_idr, i.issuer_entity_key, i.paid_date, i.paid_amount_idr,"
                f" COALESCE(i.pph_expected_idr, 0) AS pph_expected_idr, {PAID_IDR_SQL} AS paid_idr"
                " FROM invoices i"
                " LEFT JOIN practices p ON p.id = i.practice_id WHERE i.id = $1 FOR SHARE OF i",
                invoice_id,
            )
            if inv is None:
                raise ReconcileError(f"invoice {invoice_id} not found")
            if inv["practice_id"] != practice_id:
                raise ReconcileError(
                    f"invoice {invoice_id} does not belong to practice {practice_id}"
                )
            invoice_amount = inv["amount_idr"]
            invoice_issuer = inv["issuer_entity_key"]
            invoice_paid_date = inv["paid_date"]
            invoice_paid_amount = inv["paid_amount_idr"]
            if invoice_amount is not None and not Decimal(invoice_amount).is_finite():
                raise ReconcileError(f"invoice {invoice_id} has no usable amount")

            if seen_balance_idr is not None and seen_balance_idr != invoice_balance_idr(
                invoice_amount, inv["paid_idr"], inv["pph_expected_idr"]
            ):
                raise ReconcileError(
                    "The invoice balance changed since you opened the list.", "invoice_changed"
                )

        # 1b'. With no transfer there is no bank row to bound the amount, so the case and the
        #      invoice do it: at most what is left to pay on the invoice (the balance record_cash
        #      reads, with the same SQL), and nothing on a case already paid in full.
        if bank_txn_id is None:
            if invoice_id is None:
                if status_before == "paid":
                    raise ReconcileError("The case is already paid.")
            else:
                balance = await conn.fetchval(
                    f"SELECT {INVOICE_BALANCE_SQL} FROM invoices i JOIN practices p"
                    " ON p.id=i.practice_id WHERE i.id=$1",
                    invoice_id,
                )
                if balance is None or not Decimal(balance).is_finite():
                    raise ReconcileError(f"invoice {invoice_id} has no usable amount")
                if balance <= 0:
                    raise ReconcileError(INVOICE_ALREADY_PAID)
                if amount_applied_idr > balance:
                    raise ReconcileError("The amount exceeds the current invoice balance.")

        # 1c. A transfer settles only invoices of the company whose account it reached; with no
        #     invoice named, every invoice of the practice, and a practice with none is refused.
        #     The accountant's explicit word (other_company) admits a NAMED invoice of another of
        #     our registered companies, and nothing else: the money stays on the receiving account
        #     and Done today derives the mark from the rows. Nothing extra is written for it.
        if bank_txn_id is not None:
            company = await _transfer_company(conn, bank_txn_id)
            if invoice_id is not None:
                admitted = other_company and company_key_for_issuer(invoice_issuer) in ENTITIES
                if not admitted:
                    _require_issuer(company, invoice_issuer, bank_txn_id, invoice_id)
            else:
                issued = await conn.fetch(
                    "SELECT id, issuer_entity_key FROM invoices WHERE practice_id = $1 ORDER BY id FOR SHARE",
                    practice_id,
                )
                if not issued:
                    raise ReconcileError(
                        f"practice {practice_id} has no invoice for bank transaction {bank_txn_id} to settle"
                    )
                for row in issued:
                    _require_issuer(company, row["issuer_entity_key"], bank_txn_id, row["id"])

            if await conn.fetchval(_CASH_APPLIED, practice_id):
                balance = await conn.fetchval(
                    f"SELECT {INVOICE_BALANCE_SQL} FROM invoices i JOIN practices p"
                    " ON p.id=i.practice_id WHERE p.id=$1", practice_id,
                )
                if status_before == "paid" or balance is None or amount_applied_idr > balance:
                    raise ReconcileError("Cash is already recorded. This payment exceeds the remaining balance.")

            # 1d. On a case already paid a confirmation obeys the ceiling a link obeys: what is
            #     attached to the invoice (transfers linked or confirmed) plus this payment may not
            #     pass the invoice's amount by more than the FX band. The page offers such an
            #     invoice only as a link; a list read before the other payment still offers a
            #     confirmation, and without this the invoice was paid twice.
            if invoice_id is not None and invoice_amount is not None and status_before == "paid":
                position = await link_position(
                    conn,
                    invoice_id=invoice_id,
                    practice_id=practice_id,
                    invoice_amount=Decimal(invoice_amount),
                    transfer_idr=Decimal(amount_applied_idr),
                )
                if not position.allowed:
                    raise ReconcileError(INVOICE_ALREADY_PAID)

        # 2. Update practices — SAME columns/path the CRM PATCH writes (superscar #9).
        #    The invoice amount fills actual_price only while it is still NULL. A case that
        #    starts moves in the SAME statement, so the listener sees payment and start as one
        #    change and sends only the payment emails (the start mail is skipped when paid).
        if starts:
            await conn.execute(
                """
                UPDATE practices
                SET payment_status = $1, paid_amount = $2,
                    actual_price = COALESCE(actual_price, $4),
                    status = 'on_process', start_date = COALESCE(start_date, NOW()),
                    updated_at = now()
                WHERE id = $3
                """,
                new_status,
                new_paid,
                practice_id,
                invoice_amount,
            )
            await _record_start(conn, prac, confirmed_by)
        else:
            await conn.execute(
                """
                UPDATE practices
                SET payment_status = $1, paid_amount = $2,
                    actual_price = COALESCE(actual_price, $4),
                    updated_at = now()
                WHERE id = $3
                """,
                new_status,
                new_paid,
                practice_id,
                invoice_amount,
            )

        # 3. Fill invoice payment fields, if an invoice is linked. The invoice was paid when the
        #    money landed: the transfer's date when it is known (a statement row has a date only,
        #    so midnight UTC whatever the session time zone: the same calendar day in UTC, where
        #    production reports group by month, and in Bali), the confirmation time otherwise.
        #    An invoice paid in parts is paid on its LATEST part: an older transfer confirmed
        #    after a newer one, confirmed or linked, keeps the newer date (link_recorded does
        #    the same).
        if invoice_id is not None:
            await conn.execute(
                """
                UPDATE invoices
                SET paid_date = GREATEST(
                        paid_date, COALESCE(($5::date)::timestamp AT TIME ZONE 'UTC', now())
                    ),
                    payment_method = $1,
                    payment_reference = $2,
                    paid_amount_idr = GREATEST(COALESCE(paid_amount_idr, 0), $6::bigint) + $3
                WHERE id = $4
                """,
                payment_method,
                payment_reference,
                amount_applied_idr,
                invoice_id,
                movement_date,
                prior_recorded_idr,
            )

        # 4. Mark the bank transaction reconciled + link: only once its last part is applied
        #    (within the matcher's tolerance). A partly applied transfer stays `unmatched`, ids NULL.
        if bank_txn_id is not None and remaining - amount_applied_idr <= EXACT_TOLERANCE_IDR:
            await conn.execute(
                """
                UPDATE bank_transactions
                SET reconciled_status = 'matched',
                    matched_practice_id = $1,
                    matched_invoice_id = $2
                WHERE id = $3
                """,
                practice_id,
                invoice_id,
                bank_txn_id,
            )

        # 5. Insert the money-log row (weekly_cashout) with decomposition.
        if movement_date is not None:
            week = _iso_week_label(movement_date)
            cashout_id = await conn.fetchval(
                """
                INSERT INTO weekly_cashout
                    (movement_date, week_label, direction, type, amount_idr,
                     pnbp_idr, urgent_idr, rptka_imta_idr, margin_idr, final_price_idr,
                     pph_withheld_idr, bank_fee_idr,
                     linked_practice_id, linked_invoice_id, linked_bank_txn_id,
                     payment_method, recorded_by, recorded_at)
                VALUES ($1, $2, 'in', 'invoice_payment', $3,
                        $4, $5, $6, $7, $8,
                        $9, $10,
                        $11, $12, $13,
                        $14, $15, now())
                RETURNING id
                """,
                movement_date,
                week,
                amount_applied_idr,
                pnbp_idr,
                urgent_idr,
                rptka_imta_idr,
                margin_idr,
                pnbp_idr + urgent_idr + rptka_imta_idr + margin_idr,
                pph_withheld_idr,
                bank_fee_idr,
                practice_id,
                invoice_id,
                bank_txn_id,
                payment_method,
                confirmed_by,
            )
        else:
            cashout_id = await conn.fetchval(
                """
                INSERT INTO weekly_cashout
                    (movement_date, week_label, direction, type, amount_idr,
                     pnbp_idr, urgent_idr, rptka_imta_idr, margin_idr, final_price_idr,
                     pph_withheld_idr, bank_fee_idr,
                     linked_practice_id, linked_invoice_id, linked_bank_txn_id,
                     payment_method, recorded_by, recorded_at)
                VALUES (CURRENT_DATE, NULL, 'in', 'invoice_payment', $1,
                        $2, $3, $4, $5, $6,
                        $7, $8,
                        $9, $10, $11,
                        $12, $13, now())
                RETURNING id
                """,
                amount_applied_idr,
                pnbp_idr,
                urgent_idr,
                rptka_imta_idr,
                margin_idr,
                pnbp_idr + urgent_idr + rptka_imta_idr + margin_idr,
                pph_withheld_idr,
                bank_fee_idr,
                practice_id,
                invoice_id,
                bank_txn_id,
                payment_method,
                confirmed_by,
            )

        # 6. Immutable audit row.
        recon_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, invoice_ids, practice_id, cashout_id, confirmed_by,
                 confirmed_at, status_before, status_after, amount_applied_idr,
                 pph_delta_idr, bank_fee_delta_idr, note, before_state)
            VALUES ($1, $2, $3, $4, $5, now(), $6, $7, $8, $9, $10, $11, $12)
            RETURNING id
            """,
            bank_txn_id,
            # A list, never json.dumps(...): the pool's jsonb codec encodes it, and a
            # pre-encoded string would be stored as a JSON string scalar (core/pg_json_codec.py).
            [invoice_id] if invoice_id is not None else [],
            practice_id,
            cashout_id,
            confirmed_by,
            status_before,
            new_status,
            amount_applied_idr,
            pph_withheld_idr,
            bank_fee_idr,
            HISTORICAL_NOTE if historical else None,
            # What this confirmation overwrites and an undo of today puts back (373).
            {
                "invoice_paid_date": _iso(invoice_paid_date),
                "start_date": _iso(prac["start_date"]),
                **(
                    {
                        # A cash receipt (no transfer): both prior amounts, for an exact undo.
                        "invoice_paid_amount_idr": str(Decimal(invoice_paid_amount or 0)),
                        "practice_paid_amount": str(Decimal(prac["paid_amount"] or 0)),
                    }
                    if bank_txn_id is None
                    else {}
                ),
            },
        )

    logger.info(
        "Reconcile confirm: practice=%s invoice=%s %s->%s amount=%s by=%s recon=%s historical=%s",
        practice_id, invoice_id, status_before, new_status, amount_applied_idr,
        confirmed_by, recon_id, historical,
    )
    return ConfirmResult(
        practice_id=practice_id,
        invoice_id=invoice_id,
        cashout_id=cashout_id,
        reconciliation_log_id=recon_id,
        status_before=status_before,
        status_after=new_status,
    )


async def recorded_without_notifications(
    pool: asyncpg.Pool,
    practice_id: int,
    change_ts: str | int | None,
    payment_before: str | None,
    payment_after: str | None,
) -> bool:
    """Whether the practice change stamped `change_ts` was made by a historical confirmation or
    by an undo (owner rule b): neither emails anyone.

    The practice trigger stamps its payload with EXTRACT(EPOCH FROM NOW()) and confirm_payment
    writes its audit row with confirmed_at = now() in the same transaction, so both carry the
    same instant. `change_ts` is that stamp as the payload's TEXT (a float would round the
    microseconds). The audit row must also record the same payment transition as the change:
    the instant names a transaction, the transition names the change inside it. No stamp: an
    ordinary change.
    """
    if change_ts is None:
        return False
    return bool(
        await pool.fetchval(
            """
            SELECT EXISTS (
                SELECT 1 FROM reconciliation_log
                WHERE practice_id = $1 AND note = ANY($2::text[])
                  AND extract(epoch FROM confirmed_at) = $3::numeric
                  AND status_before IS NOT DISTINCT FROM $4::text
                  AND status_after IS NOT DISTINCT FROM $5::text
            )
            """,
            practice_id,
            [HISTORICAL_NOTE, UNDO_NOTE],
            str(change_ts),
            payment_before,
            payment_after,
        )
    )


async def linked_with_emails(
    pool: asyncpg.Pool, practice_id: int, change_ts: str | int | None
) -> bool:
    """Whether the practice change stamped `change_ts` is the start of a waiting case made by a link
    the accountant answered Yes (LINK_EMAILS_NOTE), and the case is still not told of its payment:
    its payment did not move, so the listener sends the 'payment received' emails on the start.

    link_recorded writes its log row and the start in one transaction, so both carry the instant
    recorded_without_notifications reads. Not told is read again here, when the listener sends:
    a payment recorded by hand just before the link may have had its emails sent since the link
    read it (the listener handles a practice's changes one at a time, in order). No stamp: an
    ordinary change.
    """
    if change_ts is None:
        return False
    return bool(
        await pool.fetchval(
            f"""
            SELECT EXISTS (
                SELECT 1 FROM reconciliation_log
                WHERE practice_id = $1 AND note = $2
                  AND extract(epoch FROM confirmed_at) = $3::numeric
            ) AND NOT ({_PAYMENT_EMAILED_SQL})
            """,
            practice_id,
            LINK_EMAILS_NOTE,
            str(change_ts),
        )
    )


async def client_told_today(
    pool: asyncpg.Pool, practice_id: int, to_email: str, subject: str
) -> bool:
    """Whether this same 'payment received' email (practice, address, subject) went out to the
    client, or may have, in the last 24 hours.

    A payment recorded, undone and recorded again is one payment for the client. Another address or
    another service name makes another email, and after a day a new payment is told again.
    """
    return bool(
        await pool.fetchval(
            f"""
            SELECT EXISTS (
                SELECT 1 FROM email_send_log
                WHERE practice_id = $1 AND email_type = 'payment_client'
                  AND lower(to_email) = lower($2) AND subject = $3
                  AND created_at > now() - interval '24 hours'
                  AND {_TOLD_SQL}
            )
            """,
            practice_id,
            to_email,
            subject[:500],
        )
    )


# ── Actions that record no payment: link to a recorded payment, ignore, reopen ───────────
#
# Each one is one transaction that locks the bank transaction row FIRST (as confirm_payment
# does) and checks its own preconditions on the rows it holds. None of them writes a payment to
# practices; a link that covers the invoice starts a case still waiting for it. A link also writes the invoice's paid date and one cash-out row (owner rule e);
# reopening that link reverses the row and recomputes the date. Ignore writes neither. A
# refusal carries fixed text and ids: which precondition failed and the ids involved,
# nothing else of a row.

LINK_NOTE = "linked to a payment already recorded; added to the cash-out"
# A link that started a waiting case after the accountant answered Yes to the 'payment received'
# question: the practice listener reads it at the instant of the start and sends the payment emails
# (linked_with_emails). It begins as LINK_NOTE does, for the readers of that prefix.
LINK_EMAILS_NOTE = f"{LINK_NOTE}; the case started with the payment emails"
# The refusal of a link that would start a waiting case, sent with no answer to that question.
LINK_ASKS_EMAILS = (
    "This link would start the case: say whether to send the 'payment received' emails."
)
REOPEN_NOTE = "reopened; no money moved"
REOPEN_REVERSED_NOTE = "reopened; the link's cash-out row reversed"
REVERSAL_DESCRIPTION = "reversal of cash-out row {id}: link reopened"
REASON_MIN_LEN = 3
REASON_MAX_LEN = 200
REASON_REFUSAL = f"reason must be {REASON_MIN_LEN} to {REASON_MAX_LEN} printable characters"


@dataclass
class ActionResult:
    bank_txn_id: int | None  # None: an undone cash receipt has no transfer
    reconciled_status: str
    reconciliation_log_id: int


async def _lock_bank_row(conn: asyncpg.Connection, bank_txn_id: int) -> asyncpg.Record:
    """First statement of every action: lock the bank transaction, refuse if it is missing."""
    bank = await conn.fetchrow(
        "SELECT direction, reconciled_status, amount_idr, txn_date, matched_practice_id,"
        " matched_invoice_id FROM bank_transactions WHERE id = $1 FOR UPDATE",
        bank_txn_id,
    )
    if bank is None:
        raise ReconcileError(f"bank transaction {bank_txn_id} not found", "not_found")
    return bank


async def _refuse_if_applied(conn: asyncpg.Connection, bank_txn_id: int) -> None:
    """A partly applied transfer is `unmatched` yet money was recorded against it: it is neither
    linked nor ignored until its confirmations are undone. Called with the bank row locked, as a
    statement of its own, so a confirmation that committed while the caller waited is seen."""
    applied = await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM reconciliation_log r"
        f" WHERE r.bank_txn_id = $1 AND {STANDING_CONFIRMATION_SQL})",
        bank_txn_id,
    )
    if applied is True:
        raise ReconcileError(
            f"bank transaction {bank_txn_id} has confirmations: undo its confirmations first"
        )


# What is attached to one invoice: bank transfers linked or matched to it (what of each is not
# applied elsewhere) plus confirmations applied here. $1 invoice id, $2 its practice id. The one
# query behind the link ceiling, read by link_recorded and by the candidate list.
_ATTACHED_SQL = f"""
    SELECT COALESCE((
        SELECT SUM(GREATEST(bt.amount_idr - COALESCE((
            SELECT SUM(r.amount_applied_idr) FROM reconciliation_log r
            WHERE r.bank_txn_id = bt.id AND {STANDING_CONFIRMATION_SQL}
              AND NOT COALESCE((r.invoice_ids->>0)::bigint = $1
                                OR (r.invoice_ids->>0 IS NULL AND r.practice_id = $2),
                               false)
        ), 0), 0))
        FROM bank_transactions bt
        WHERE bt.reconciled_status IN ('matched', 'manual')
          AND (bt.matched_invoice_id = $1
               OR (bt.matched_invoice_id IS NULL AND bt.matched_practice_id = $2))
    ), 0) + COALESCE((
        SELECT SUM(r.amount_applied_idr)
        FROM reconciliation_log r
        JOIN bank_transactions bt ON bt.id = r.bank_txn_id
        WHERE {STANDING_CONFIRMATION_SQL}
          AND COALESCE((r.invoice_ids->>0)::bigint = $1
                        OR (r.invoice_ids->>0 IS NULL AND r.practice_id = $2),
                       false)
          AND NOT COALESCE(bt.reconciled_status IN ('matched', 'manual')
                           AND (bt.matched_invoice_id = $1
                                OR (bt.matched_invoice_id IS NULL
                                    AND bt.matched_practice_id = $2)),
                           false)
    ), 0)
"""

# What the standing links of one invoice discarded: a link is credited at most what was left, so
# its transfer can be larger than its cash-out row. _ATTACHED_SQL counts the transfers (what is
# consumed); the cap and the "already covered" refusal read what was CREDITED, which is the
# attached sum less this. $1 invoice id, $2 its practice id. A reopened link has no standing row.
_DISCARDED_SQL = """
    SELECT COALESCE(SUM(GREATEST(bt.amount_idr - c.amount_idr, 0)), 0)
    FROM bank_transactions bt
    JOIN weekly_cashout c ON c.linked_bank_txn_id = bt.id AND c.linked_invoice_id = $1
     AND c.direction = 'in' AND c.type = 'invoice_payment' AND c.payment_method = 'bank_transfer'
     AND c.reversed_by_id IS NULL
    WHERE bt.reconciled_status = 'manual'
      AND (bt.matched_invoice_id = $1
           OR (bt.matched_invoice_id IS NULL AND bt.matched_practice_id = $2))
"""

# The recorded withholding of an invoice; the column is read by name so a database without it
# (an older schema) reads 0.
_PPH_EXPECTED_SQL = (
    "SELECT COALESCE((to_jsonb(i)->>'pph_expected_idr')::numeric, 0) FROM invoices i WHERE i.id = $1"
)

# Whether a row of email_send_log went out, or may have: told means "went out, or may have". Read by
# _PAYMENT_EMAILED_SQL below and by client_told_today. Counted, by email_send_log.status:
#   sent             it went out.
#   sending          the attempt is under way, outcome unknown.
#   retry_scheduled  the retry worker claimed a failed row: its retry is in flight (the claim marks a
#                    whole batch before it sends the first), so the case must not read "not told".
#   failed           with retry_after set: its retry will tell.
#   failed, escalated, superseded
#                    with a 'stale_sending:' reason: the stale monitor found the row left
#                    'sending', so it most likely went out. Escalation keeps that text, and so does
#                    a failed retry that supersedes the original (the monitor writes
#                    'stale_sending: superseded_by_retry'): the doubt outlives the whole chain.
# Not counted: a final failure ('failed' with no retry_after, 'escalated', both not stale), and a
# 'superseded' original whose origin was a definite failure (its retry row speaks for it), and
# 'skipped_idempotent'. Nobody was told by those, and a Yes link may tell. email_send_log has no
# column linking a retry to its original: the text is the only trace.
_TOLD_SQL = """(status IN ('sent', 'sending', 'retry_scheduled')
               OR (status = 'failed' AND retry_after IS NOT NULL)
               OR (status IN ('failed', 'escalated', 'superseded')
                   AND starts_with(error_message, 'stale_sending:')))"""
# Whether a 'payment received' email (the listener's pair, client and team) told a case. A case told
# once is not asked about again by a link; the inbox (link_asks_emails), link_recorded and the
# listener (linked_with_emails) all read this one SQL. $1 practice id.
_PAYMENT_EMAILED_SQL = f"""
    SELECT EXISTS (
        SELECT 1 FROM email_send_log
        WHERE practice_id = $1 AND email_type IN ('payment_client', 'payment_team')
          AND {_TOLD_SQL}
    )
"""


@dataclass
class LinkPosition:
    """What linking one transfer to one invoice would do: the one decision of link_recorded.

    The FX difference is never stored: it is derived here, from the invoice and the money
    attached to it, each time it is shown.
    """

    allowed: bool  # exactly what link_recorded decides, the cash branch included
    excess_idr: int | None  # when not allowed: by how much the link exceeds its ceiling
    fx_idr: int | None  # when allowed: received - invoice, if an FX difference (not withholding)
    attached_idr: Decimal  # what the attached-money query read: link_recorded's rule (a) counts it
    cash_idr: Decimal  # the cash already recorded on the practice


async def link_position(
    conn: asyncpg.Connection,
    *,
    invoice_id: int,
    practice_id: int,
    invoice_amount: Decimal,
    transfer_idr: Decimal,
) -> LinkPosition:
    attached = Decimal(await conn.fetchval(_ATTACHED_SQL, invoice_id, practice_id))
    # What was credited, not what was received: the part a link discarded is not credited again.
    attached -= Decimal(await conn.fetchval(_DISCARDED_SQL, invoice_id, practice_id))
    cash = await conn.fetchval(_CASH_APPLIED, practice_id)
    total = Decimal(transfer_idr) + attached
    # Non-cash: the exchange rate and bank charges are accepted, more or less, within the FX
    # band of the invoice (matcher.fx_tolerance_idr).
    band = fx_tolerance_idr(invoice_amount)
    ceiling = Decimal(invoice_amount) + band
    pph = Decimal(await conn.fetchval(_PPH_EXPECTED_SQL, invoice_id) or 0)
    if cash:
        # A bank link accounts for previously recorded non-cash money only.
        ceiling = Decimal(invoice_amount) - pph - cash
    elif (
        await conn.fetchval("SELECT payment_status FROM practices WHERE id = $1", practice_id)
        == "paid"
        and (Decimal(invoice_amount) - attached).to_integral_value(rounding=ROUND_FLOOR) < 1
    ):
        # Already covered (a case already paid): less than one whole rupiah is left to credit, so
        # the room above the invoice is closed, the FX band included. With a whole rupiah or more
        # left the band stays, and the link is credited at most what is left.
        ceiling = attached
    if total > ceiling:
        return LinkPosition(
            allowed=False,
            excess_idr=int((total - ceiling).to_integral_value(rounding=ROUND_CEILING)),
            fx_idr=None,
            attached_idr=attached,
            cash_idr=Decimal(cash or 0),
        )
    difference = int((total - Decimal(invoice_amount)).to_integral_value())
    is_fx = (
        not cash
        and EXACT_TOLERANCE_IDR < abs(difference) <= band
        and not matches_net_of_withholding(int(total), int(invoice_amount), int(pph))
    )
    return LinkPosition(
        allowed=True,
        excess_idr=None,
        fx_idr=difference if is_fx else None,
        attached_idr=attached,
        cash_idr=Decimal(cash or 0),
    )


async def link_outcome(
    conn: asyncpg.Connection, *, invoice_id: int, practice_id: int, transfer_idr: int
) -> LinkPosition | None:
    """What linking `transfer_idr` to the invoice would do, or None when it has no usable amount."""
    amount = await conn.fetchval("SELECT amount_idr FROM invoices WHERE id = $1", invoice_id)
    if amount is None or not Decimal(amount).is_finite():
        return None
    return await link_position(
        conn,
        invoice_id=invoice_id,
        practice_id=practice_id,
        invoice_amount=Decimal(amount),
        transfer_idr=Decimal(transfer_idr),
    )


def case_waits_for_payment(status: str | None) -> bool:
    """Owner rule (a), one definition: a case in sending_invoice waits for its payment to start.

    confirm_payment and _link_starts start a case by it, and the candidate payload (case_waits)
    tells the page whether an old payment leaves a waiting case where it is.
    """
    return status == "sending_invoice"


async def _paid_start_evidence(
    conn: asyncpg.Connection, practice_id: int, *, lock: bool
) -> tuple[asyncpg.Record, str] | None:
    """A paid label alone is insufficient. Read the receipts after taking the practice lock.

    Confirmation, Undo and reopening a link all serialize on this practice. Never acquire a
    transfer lock here (those writers take the transfer first). Migration 125 makes the
    invoice unique per practice.
    """
    row = await conn.fetchrow(
        """
        SELECT p.id, p.client_id, p.client_visible, p.client_summary, p.updated_at,
               i.id AS invoice_id, i.invoice_number, i.amount_idr,
               COALESCE(i.pph_expected_idr, 0) AS withheld,
               p.paid_amount, i.paid_amount_idr
        FROM practices p JOIN invoices i ON i.practice_id=p.id AND i.client_id=p.client_id
        WHERE p.id=$1 AND p.status='sending_invoice' AND p.payment_status='paid'
        """ + (" FOR UPDATE OF p FOR SHARE OF i" if lock else ""),
        practice_id,
    )
    if not row or not row["invoice_number"]:
        return None
    # Credit only a standing confirmation (including split transfers and cash) or a
    # standing link to this invoice. Never add the transfer again to its cash book row.
    receipts = await conn.fetch(
        f"""
        SELECT w.id, w.amount_idr, w.payment_method
        FROM weekly_cashout w
        WHERE w.linked_practice_id=$1 AND w.linked_invoice_id=$2
          AND w.direction='in' AND w.type='invoice_payment' AND w.reversed_by_id IS NULL
          AND (EXISTS (
              SELECT 1 FROM reconciliation_log r
              WHERE r.cashout_id=w.id AND r.practice_id=$1 AND r.invoice_ids->>0=$2::bigint::text
                AND r.bank_txn_id IS NOT DISTINCT FROM w.linked_bank_txn_id
                AND r.amount_applied_idr=w.amount_idr AND {STANDING_CONFIRMATION_SQL}
          ) OR EXISTS (
              SELECT 1 FROM bank_transactions b
              WHERE b.id=w.linked_bank_txn_id AND b.reconciled_status='manual'
                AND b.direction='credit' AND b.matched_invoice_id=$2 AND b.matched_practice_id=$1
          ))
        ORDER BY w.id
        """,
        practice_id, row["invoice_id"],
    )
    amount, withheld = Decimal(row["amount_idr"] or 0), Decimal(row["withheld"])
    if not amount.is_finite() or not withheld.is_finite() or not 0 <= withheld < amount:
        return None
    if not receipts or any(r["amount_idr"] <= 0 for r in receipts):
        return None
    credited = sum(r["amount_idr"] for r in receipts)
    # Never stack a bank difference on top of withholding. A cash receipt is exact.
    bank_only = all(r["payment_method"] == "bank_transfer" for r in receipts)
    band = fx_tolerance_idr(amount) if bank_only and amount > EXACT_TOLERANCE_IDR else 0

    def settled(value: Decimal) -> bool:
        return value > 0 and (
            abs(value - amount) <= band
            or (withheld > 0 and value == amount - withheld)
        )

    recorded = [Decimal(row[field] or 0) for field in ("paid_amount", "paid_amount_idr")]
    if not all(v.is_finite() and v >= 0 for v in recorded):
        return None
    if not settled(Decimal(credited)) or not settled(max(recorded)):
        return None
    # Bind confirmation to the case, invoice and exact receipts that were on the screen.
    snapshot = (tuple(row), [tuple(r) for r in receipts])
    return row, hashlib.sha256(repr(snapshot).encode()).hexdigest()


async def paid_start_review(conn: asyncpg.Connection, practice_id: int) -> dict | None:
    evidence = await _paid_start_evidence(conn, practice_id, lock=False)
    if not evidence:
        return None
    row, key = evidence
    return {
        "practice_id": practice_id, "client_id": row["client_id"],
        "invoice_number": row["invoice_number"], "review_key": key,
    }


async def start_paid_case(
    conn: asyncpg.Connection, practice_id: int, review_key: str, actor: str
) -> None:
    """Advance only the case. A separate start never confirms, undoes or re-links money."""
    async with conn.transaction():
        evidence = await _paid_start_evidence(conn, practice_id, lock=True)
        if not evidence or evidence[1] != review_key:
            raise ReconcileError("The case or its payment changed. Reload the case.", "start_changed")
        row, _ = evidence
        await conn.execute(
            "UPDATE practices SET status='on_process', start_date=COALESCE(start_date, CURRENT_DATE),"
            " updated_at=now() WHERE id=$1",
            practice_id,
        )
        await _record_start(conn, row, actor, paid_invoice_id=row["invoice_id"])


async def _link_starts(
    conn: asyncpg.Connection,
    *,
    practice_status: str | None,
    invoice_id: int,
    invoice_amount: Decimal,
    transfer_idr: Decimal,
    pos: LinkPosition,
) -> bool:
    """Owner rule (a): whether this link proves the recorded payment of a waiting case in full.

    A case that waits is paid on paper only until Accounting proves the whole invoice: this
    transfer, what is already attached and the cash cover it, net of its PPh (the recorded one,
    else the rate the matcher reads a net transfer by), within the matcher's tolerance.
    """
    if not case_waits_for_payment(practice_status):
        return False
    pph = await conn.fetchval(
        "SELECT pph_expected_idr FROM invoices WHERE id = $1", invoice_id
    ) or round(Decimal(invoice_amount) * Decimal(str(PPH23_RATE)))
    proved = Decimal(transfer_idr) + pos.attached_idr + pos.cash_idr
    return proved >= Decimal(invoice_amount) - Decimal(pph) - EXACT_TOLERANCE_IDR


async def link_asks_emails(
    conn: asyncpg.Connection,
    *,
    practice_id: int,
    invoice_id: int,
    transfer_idr: int,
    pos: LinkPosition,
) -> bool:
    """Whether linking `transfer_idr` to the invoice asks the 'payment received' question, read as
    link_recorded reads it: the link is allowed, it starts a waiting case whose payment is recorded
    (rule a), and no payment email went out for that case. `pos` is link_outcome's answer."""
    if not pos.allowed:
        return False
    row = await conn.fetchrow(
        "SELECT p.status, p.payment_status, i.amount_idr FROM practices p"
        " JOIN invoices i ON i.practice_id = p.id WHERE p.id = $1 AND i.id = $2",
        practice_id,
        invoice_id,
    )
    if row is None or row["payment_status"] != "paid" or row["amount_idr"] is None:
        return False
    if not await _link_starts(
        conn,
        practice_status=row["status"],
        invoice_id=invoice_id,
        invoice_amount=Decimal(row["amount_idr"]),
        transfer_idr=Decimal(transfer_idr),
        pos=pos,
    ):
        return False
    return not await conn.fetchval(_PAYMENT_EMAILED_SQL, practice_id)


async def link_recorded(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int,
    practice_id: int,
    invoice_id: int,
    linked_by: str,
    send_emails: bool | None = None,
) -> ActionResult:
    """Link an unmatched credit to the invoice of a payment already recorded.

    The case's payment is not changed: it was recorded by hand. Owner rule (e): the transfer
    enters the cash-out (one `invoice_payment` row on its own date) and dates the invoice
    paid (the latest of its date and any date already there).

    Owner rule (a): a case still in sending_invoice starts once its recorded payment is proved in
    full, as confirm_payment starts one: this transfer, what is already attached and the cash
    cover the invoice (net of its PPh, within the matcher's tolerance). A link of one part leaves
    the case waiting. Its payment does not move, so no payment email follows by itself. When no
    'payment received' email ever went out for the case (its payment was recorded without them),
    the link asks the question Confirm asks (owner 2026-12-06): `send_emails` True starts the case
    and the listener sends the payment emails (LINK_EMAILS_NOTE); False, an old payment, leaves it
    waiting, as a confirmation without emails does; None is refused (link_asks_emails), writing
    nothing. A case already told of its payment starts with no question and no email.

    Locks the bank transaction first and the practice second (FOR UPDATE, the statement
    confirm_payment uses), then reads the invoice under a share lock, so its amount cannot change
    under the ceiling: two links to one invoice
    name the same practice, and a link and a confirm queue on it instead of deadlocking.
    """
    async with conn.transaction():
        bank = await _lock_bank_row(conn, bank_txn_id)
        if bank["direction"] != "credit":
            raise ReconcileError(f"bank transaction {bank_txn_id} is not a credit")
        if bank["reconciled_status"] != "unmatched":
            raise ReconcileError(f"bank transaction {bank_txn_id} is not unmatched")
        await _refuse_if_applied(conn, bank_txn_id)

        prac = await conn.fetchrow(
            "SELECT id, payment_status, status, client_id, client_visible, client_summary"
            " FROM practices WHERE id = $1 FOR UPDATE",
            practice_id,
        )
        if prac is None:
            raise ReconcileError(f"practice {practice_id} not found")
        if prac["payment_status"] != "paid":
            raise ReconcileError(f"practice {practice_id} has no recorded payment")

        inv = await conn.fetchrow(
            "SELECT practice_id, amount_idr, issuer_entity_key FROM invoices WHERE id = $1 FOR SHARE",
            invoice_id,
        )
        if inv is None:
            raise ReconcileError(f"invoice {invoice_id} not found")
        if inv["practice_id"] != practice_id:
            raise ReconcileError(f"invoice {invoice_id} does not belong to practice {practice_id}")
        invoice_amount = inv["amount_idr"]
        if invoice_amount is None or not Decimal(invoice_amount).is_finite():
            raise ReconcileError(f"invoice {invoice_id} has no usable amount")
        _require_issuer(
            await _transfer_company(conn, bank_txn_id), inv["issuer_entity_key"], bank_txn_id, invoice_id
        )

        # The ceiling (link_position): what is already attached to this invoice plus this transfer
        # may not exceed the invoice's exact amount (cents included) by more than the FX band.
        pos = await link_position(
            conn,
            invoice_id=invoice_id,
            practice_id=practice_id,
            invoice_amount=Decimal(invoice_amount),
            transfer_idr=Decimal(bank["amount_idr"]),
        )
        # Rounded down: the invoice is credited at most what was left to cover. The few thousand
        # rupiah above it are the FX difference; the transfer closes (manual) all the same.
        left = max(Decimal(invoice_amount) - pos.attached_idr - pos.cash_idr, Decimal(0))
        credited = int(min(Decimal(bank["amount_idr"]), left.to_integral_value(rounding=ROUND_FLOOR)))
        if not pos.allowed or credited < 1:
            raise ReconcileError(
                f"bank transaction {bank_txn_id} would exceed the amount of invoice {invoice_id}"
            )

        # Rule (a), and the question it asks when nobody was told of the payment yet.
        starts = await _link_starts(
            conn,
            practice_status=prac["status"],
            invoice_id=invoice_id,
            invoice_amount=Decimal(invoice_amount),
            transfer_idr=Decimal(bank["amount_idr"]),
            pos=pos,
        )
        asks = starts and not await conn.fetchval(_PAYMENT_EMAILED_SQL, practice_id)
        if asks:
            if send_emails is None:
                raise ReconcileError(LINK_ASKS_EMAILS, "link_asks_emails")
            starts = send_emails

        await conn.execute(
            """
            UPDATE bank_transactions
            SET reconciled_status = 'manual',
                matched_practice_id = $1,
                matched_invoice_id = $2
            WHERE id = $3
            """,
            practice_id,
            invoice_id,
            bank_txn_id,
        )
        txn_date = bank["txn_date"]
        # Midnight UTC of the statement date, as confirm_payment stores it.
        await conn.execute(
            "UPDATE invoices SET paid_date = GREATEST(paid_date, ($1::date)::timestamp AT TIME ZONE 'UTC')"
            " WHERE id = $2",
            txn_date,
            invoice_id,
        )
        cashout_id = await conn.fetchval(
            """
            INSERT INTO weekly_cashout
                (movement_date, week_label, direction, type, amount_idr,
                 linked_practice_id, linked_invoice_id, linked_bank_txn_id,
                 payment_method, recorded_by, recorded_at)
            VALUES ($1, $2, 'in', 'invoice_payment', $3, $4, $5, $6, 'bank_transfer', $7, now())
            RETURNING id
            """,
            txn_date,
            _iso_week_label(txn_date),
            credited,
            practice_id,
            invoice_id,
            bank_txn_id,
            linked_by,
        )
        log_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, invoice_ids, practice_id, cashout_id, confirmed_by, confirmed_at,
                 status_before, status_after, amount_applied_idr, note)
            VALUES ($1, $2, $3, $4, $5, now(), 'paid', 'paid', 0, $6)
            RETURNING id
            """,
            bank_txn_id,
            [invoice_id],  # a list: see confirm_payment
            practice_id,
            cashout_id,
            linked_by,
            LINK_EMAILS_NOTE if asks and starts else LINK_NOTE,
        )
        if starts:
            await conn.execute(
                "UPDATE practices SET status = 'on_process',"
                " start_date = COALESCE(start_date, NOW()), updated_at = now() WHERE id = $1",
                practice_id,
            )
            await _record_start(conn, prac, linked_by)
    logger.info(
        "Reconcile link: bank_txn=%s practice=%s recon=%s started=%s asked=%s",
        bank_txn_id, practice_id, log_id, starts, asks,
    )
    return ActionResult(bank_txn_id, "manual", log_id)


async def ignore_transaction(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int,
    reason: str,
    ignored_by: str,
) -> ActionResult:
    """Mark an unmatched transfer (credit or debit) as not a client payment. Moves no money."""
    # every run of whitespace becomes one space, the ends are trimmed: that text is judged and stored
    reason = " ".join(reason.split())
    if not REASON_MIN_LEN <= len(reason) <= REASON_MAX_LEN or not reason.isprintable():
        raise ReconcileError(REASON_REFUSAL)
    async with conn.transaction():
        bank = await _lock_bank_row(conn, bank_txn_id)
        if bank["reconciled_status"] != "unmatched":
            raise ReconcileError(f"bank transaction {bank_txn_id} is not unmatched")
        await _refuse_if_applied(conn, bank_txn_id)

        await conn.execute(
            """
            UPDATE bank_transactions
            SET reconciled_status = 'ignored',
                matched_practice_id = NULL,
                matched_invoice_id = NULL
            WHERE id = $1
            """,
            bank_txn_id,
        )
        log_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, confirmed_by, confirmed_at, amount_applied_idr, note)
            VALUES ($1, $2, now(), 0, $3)
            RETURNING id
            """,
            bank_txn_id,
            ignored_by,
            reason,
        )
    logger.info("Reconcile ignore: bank_txn=%s recon=%s", bank_txn_id, log_id)
    return ActionResult(bank_txn_id, "ignored", log_id)


async def set_aside_transaction(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int,
    reason: str,
    set_by: str,
) -> ActionResult:
    """Put a credit that is `unmatched` or `ignored` in the set-aside place (the sales agent's
    clients' transfers). Moves no money; an ignored transfer moves in one step."""
    reason = " ".join(reason.split())
    if not REASON_MIN_LEN <= len(reason) <= REASON_MAX_LEN or not reason.isprintable():
        raise ReconcileError(REASON_REFUSAL)
    async with conn.transaction():
        bank = await _lock_bank_row(conn, bank_txn_id)
        status_before = bank["reconciled_status"]
        if status_before not in ("unmatched", "ignored"):
            raise ReconcileError(
                f"bank transaction {bank_txn_id} is not unmatched or ignored", "not_set_asideable"
            )
        if bank["direction"] != "credit":
            raise ReconcileError(
                f"bank transaction {bank_txn_id} is not a credit", "not_set_asideable"
            )
        await _refuse_if_applied(conn, bank_txn_id)

        await conn.execute(
            """
            UPDATE bank_transactions
            SET reconciled_status = 'set_aside',
                matched_practice_id = NULL,
                matched_invoice_id = NULL
            WHERE id = $1
            """,
            bank_txn_id,
        )
        log_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, confirmed_by, confirmed_at, status_before, status_after,
                 amount_applied_idr, note)
            VALUES ($1, $2, now(), $3, 'set_aside', 0, $4)
            RETURNING id
            """,
            bank_txn_id,
            set_by,
            status_before,
            reason,
        )
    logger.info("Reconcile set aside: bank_txn=%s recon=%s", bank_txn_id, log_id)
    return ActionResult(bank_txn_id, "set_aside", log_id)


# The paid date an invoice keeps: the latest movement date of its cash-out rows still standing.
_STANDING_PAID_DATE = """
    SELECT (max(wc.movement_date))::timestamp AT TIME ZONE 'UTC'
    FROM weekly_cashout wc
    WHERE wc.linked_invoice_id = $1 AND wc.type = 'invoice_payment'
      AND wc.reversed_by_id IS NULL
"""
_SET_STANDING_PAID_DATE = "UPDATE invoices SET paid_date = (" + _STANDING_PAID_DATE + ") WHERE id = $1"


async def _reverse_cashout_row(
    conn: asyncpg.Connection, row_id: int, description: str, by: str
) -> int:
    """Append-only reversal of one cash-out row: a copy marked as its reversal, the two pointing
    at each other, so every reader of the cash-out leaves both out. Returns the copy's id."""
    reversal_id = await conn.fetchval(
        """
        INSERT INTO weekly_cashout
            (movement_date, week_label, direction, type, amount_idr,
             pnbp_idr, urgent_idr, rptka_imta_idr, margin_idr, final_price_idr,
             original_currency, original_amount, fx_rate, fx_date,
             pph_withheld_idr, bank_fee_idr,
             linked_practice_id, linked_invoice_id, linked_bank_txn_id,
             category, description, counterparty, payment_method,
             recorded_by, recorded_at, reversed_by_id)
        SELECT movement_date, week_label, direction, type, amount_idr,
               pnbp_idr, urgent_idr, rptka_imta_idr, margin_idr, final_price_idr,
               original_currency, original_amount, fx_rate, fx_date,
               pph_withheld_idr, bank_fee_idr,
               linked_practice_id, linked_invoice_id, linked_bank_txn_id,
               category, $2, counterparty, payment_method,
               $3, now(), id
        FROM weekly_cashout WHERE id = $1
        RETURNING id
        """,
        row_id,
        description,
        by,
    )
    await conn.execute(
        "UPDATE weekly_cashout SET reversed_by_id = $1 WHERE id = $2", reversal_id, row_id
    )
    return reversal_id


async def reopen_transaction(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int,
    reopened_by: str,
) -> ActionResult:
    """Put a linked (`manual`), `ignored` or `set_aside` transfer back to `unmatched`.

    A `matched` row is never reopened here: money was recorded for it. A link that wrote a
    cash-out row (owner rule e) gets it reversed, append-only: a copy marked as its reversal,
    the two pointing at each other so every reader of the cash-out leaves both out; the
    invoice's paid date becomes the latest date of its cash-out rows still standing, or none.
    Locks the bank transaction, then the practice, then the cash-out row, then the invoice:
    the order link_recorded and confirm_payment take, so the paid date is recomputed only after
    a link or confirmation in flight on the same practice has committed.
    """
    async with conn.transaction():
        bank = await _lock_bank_row(conn, bank_txn_id)
        if bank["reconciled_status"] not in ("manual", "ignored", "set_aside"):
            raise ReconcileError(f"bank transaction {bank_txn_id} is not manual or ignored")

        written: list[asyncpg.Record] = []
        if bank["reconciled_status"] == "manual":
            if bank["matched_practice_id"] is not None:
                await conn.execute(
                    "SELECT 1 FROM practices WHERE id = $1 FOR UPDATE", bank["matched_practice_id"]
                )
            written = await conn.fetch(
                "SELECT id, linked_invoice_id FROM weekly_cashout"
                " WHERE linked_bank_txn_id = $1 AND type = 'invoice_payment' AND reversed_by_id IS NULL"
                " ORDER BY id FOR UPDATE",
                bank_txn_id,
            )
        reversal_id = None
        for row in written:
            reversal_id = await _reverse_cashout_row(
                conn, row["id"], REVERSAL_DESCRIPTION.format(id=row["id"]), reopened_by
            )

        # Safe to read now: every writer of this bank transaction's log rows holds its lock.
        latest = await conn.fetchval(
            "SELECT id FROM reconciliation_log WHERE bank_txn_id = $1 ORDER BY id DESC LIMIT 1",
            bank_txn_id,
        )
        await conn.execute(
            """
            UPDATE bank_transactions
            SET reconciled_status = 'unmatched',
                matched_practice_id = NULL,
                matched_invoice_id = NULL
            WHERE id = $1
            """,
            bank_txn_id,
        )
        for invoice_id in sorted({r["linked_invoice_id"] for r in written} - {None}):
            await conn.execute(_SET_STANDING_PAID_DATE, invoice_id)
        log_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, cashout_id, confirmed_by, confirmed_at, amount_applied_idr,
                 reversal_of_id, note)
            VALUES ($1, $2, $3, now(), 0, $4, $5)
            RETURNING id
            """,
            bank_txn_id,
            reversal_id,
            reopened_by,
            latest,
            REOPEN_REVERSED_NOTE if written else REOPEN_NOTE,
        )
    logger.info("Reconcile reopen: bank_txn=%s recon=%s", bank_txn_id, log_id)
    return ActionResult(bank_txn_id, "unmatched", log_id)


# The note an undo's log row carries. The text predates the owner decision of 2026-12-01 (an undo
# was then limited to the day of the confirmation) and stays as it is: rows already written carry
# it, and recorded_without_notifications recognises an undo by it.
UNDO_NOTE = "confirmation undone the same day"
UNDO_REVERSAL_DESCRIPTION = "reversal of cash-out row {id}: confirmation undone"
_UNDO_TZ = "Asia/Makassar"


@dataclass
class UndoPosition:
    """The one decision of an undo of a confirmation: what undo_confirmation decides under its locks.

    `code` is a stable snake_case word a screen can branch on; `reason` is the text a refusal
    carries. Both are None when the undo is allowed.
    """

    allowed: bool
    code: str | None
    reason: str | None


def _refused(code: str, reason: str) -> UndoPosition:
    return UndoPosition(allowed=False, code=code, reason=reason)


async def _undo_verdict(
    conn: asyncpg.Connection, log_id: int
) -> tuple[UndoPosition, dict | None]:
    """Read-only decision of an undo of the confirmation `log_id`, with what the undo then needs.

    Takes no lock and writes nothing: undo_confirmation calls it once it holds its locks, so what
    it reads cannot move; undo_position calls it bare, for a screen. The rules are the ones of
    owner rule (b) minus its day limit (owner decision 2026-12-01): a standing confirmation, the
    newest of its transfer (of a closed transfer the newest log row too), on a single invoice,
    recorded with its before_state, with no later entry on its case, its payment status still the
    one it set, no link of the case reopened since, a case it started still on_process. An
    older confirmation (not of today) takes back MONEY only: one that started the case is
    refused (started_case), the team having worked on it since.
    """
    log = await conn.fetchrow(
        "SELECT r.id, r.bank_txn_id, r.invoice_ids, r.practice_id, r.cashout_id, r.confirmed_at,"
        " r.status_before, r.status_after, r.amount_applied_idr, r.before_state,"
        f" (r.confirmed_at AT TIME ZONE '{_UNDO_TZ}')::date"
        f" = (now() AT TIME ZONE '{_UNDO_TZ}')::date AS today,"
        f" to_char(r.confirmed_at AT TIME ZONE '{_UNDO_TZ}', 'YYYY-MM-DD') AS confirmed_day,"
        f" ({STANDING_CONFIRMATION_SQL}) AS standing"
        " FROM reconciliation_log r WHERE r.id = $1",
        log_id,
    )
    if log is None:
        return _refused("not_found", f"confirmation {log_id} not found"), None
    bank_txn_id = log["bank_txn_id"]
    subject = f"bank transaction {bank_txn_id}" if bank_txn_id is not None else f"cash receipt {log_id}"
    if not log["standing"]:
        return _refused("not_confirmed", f"{subject} is not confirmed"), None
    if bank_txn_id is not None:
        bank = await conn.fetchrow(
            "SELECT reconciled_status, matched_practice_id FROM bank_transactions WHERE id = $1",
            bank_txn_id,
        )
        if bank is None:
            return _refused("not_found", f"bank transaction {bank_txn_id} not found"), None
        if bank["reconciled_status"] not in ("matched", "unmatched"):
            return _refused("not_confirmed", f"{subject} is not confirmed"), None
        newest = await conn.fetchval(
            "SELECT max(r.id) FROM reconciliation_log r"
            f" WHERE r.bank_txn_id = $1 AND {STANDING_CONFIRMATION_SQL}",
            bank_txn_id,
        )
        if newest != log_id:
            return _refused(
                "newer_entry_first", f"{subject} has a newer confirmation: undo it first"
            ), None
        if bank["reconciled_status"] == "matched" and (
            log["practice_id"] != bank["matched_practice_id"]
            or log_id
            != await conn.fetchval(
                "SELECT max(id) FROM reconciliation_log WHERE bank_txn_id = $1", bank_txn_id
            )
        ):
            return _refused("nothing_to_undo", f"{subject} has no confirmation to undo"), None
    else:
        method = (
            await conn.fetchval(
                "SELECT payment_method FROM weekly_cashout WHERE id = $1", log["cashout_id"]
            )
            if log["cashout_id"] is not None
            else None
        )
        if method != "cash":
            return _refused(
                "not_undoable_here",
                f"{subject} was recorded neither against a transfer nor as cash: it cannot be undone here",
            ), None
        cash_before = log["before_state"]
        if isinstance(cash_before, str):
            cash_before = json.loads(cash_before)
        if not isinstance(cash_before, dict) or any(
            cash_before.get(k) is None for k in _CASH_PRIOR_KEYS
        ):
            # Recorded before both prior amounts were kept: they may have differed, so the
            # amounts to put back are not known.
            return _refused(
                "undo_not_recordable",
                f"{subject} was confirmed before its undo could be recorded: it cannot be undone",
            ), None
    if len(log["invoice_ids"] or []) > 1:
        return _refused("nothing_to_undo", f"{subject} has no confirmation to undo"), None
    before = log["before_state"]
    if isinstance(before, str):
        before = json.loads(before)
    if not isinstance(before, dict):
        return _refused(
            "undo_not_recordable",
            f"{subject} was confirmed before its undo could be recorded: it cannot be undone",
        ), None
    practice_id = log["practice_id"]
    prac = await conn.fetchrow(
        "SELECT payment_status, paid_amount, status, start_date FROM practices WHERE id = $1",
        practice_id,
    )
    if prac is None:
        return _refused("practice_not_found", f"practice {practice_id} not found"), None
    later = await conn.fetchval(
        """
        SELECT count(*) FROM reconciliation_log r
        WHERE r.practice_id = $1 AND r.id > $2 AND r.reversal_of_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM reconciliation_log u WHERE u.reversal_of_id = r.id)
        """,
        practice_id,
        log_id,
    )
    if later or (prac["payment_status"] or "unpaid") != log["status_after"]:
        return _refused(
            "newer_entry_first",
            f"practice {practice_id} has changed since this confirmation: undo the newer one first",
        ), None
    # A link of the case reopened after this confirmation, earlier or newer than it: a reopen
    # recomputes the invoice's paid date from the cash-out rows still standing, so the
    # before_state no longer says what the date would be without this confirmation. A reopen's
    # own log row carries no practice: reach it through the row it reverses.
    reopened_since = await conn.fetchval(
        """
        SELECT count(*) FROM reconciliation_log r
        JOIN reconciliation_log o ON o.id = r.reversal_of_id
        WHERE o.practice_id = $1 AND r.id > $2 AND r.note = ANY($3::text[])
        """,
        practice_id,
        log_id,
        [REOPEN_NOTE, REOPEN_REVERSED_NOTE],
    )
    if reopened_since:
        return _refused(
            "link_reopened_since",
            f"practice {practice_id} had a link reopened after this confirmation: it cannot be undone",
        ), None
    started = bool(
        await conn.fetchval(
            "SELECT 1 FROM activity_log WHERE entity_type = 'practice' AND entity_id = $1"
            " AND description = 'Updated: status' AND changes->>'status' = 'on_process'"
            " AND performed_at = $2",
            practice_id,
            log["confirmed_at"],
        )
    )
    if started and not log["today"]:
        # The team has been working on a case a payment started: only the money of an older
        # confirmation is taken back here, never the case's status.
        return _refused(
            "started_case",
            f"this payment started the case on {log['confirmed_day']}: the team has been working"
            " on it since, so it cannot be undone here",
        ), None
    if started and prac["status"] != "on_process":
        return _refused(
            "started_case_moved_on",
            f"practice {practice_id} has moved on since this confirmation started it",
        ), None
    return UndoPosition(True, None, None), {"log": log, "before": before, "started": started}


async def undo_position(conn: asyncpg.Connection, *, log_id: int) -> UndoPosition:
    """Whether the confirmation `log_id` can be undone now, with the code and reason when not.

    Read-only, no locks and no writes: for a screen. undo_confirmation decides the same way under
    its locks, so the two agree unless a writer commits in between.
    """
    position, _ = await _undo_verdict(conn, log_id)
    return position


async def undo_confirmation(
    conn: asyncpg.Connection,
    *,
    bank_txn_id: int | None = None,
    log_id: int | None = None,
    undone_by: str,
) -> ActionResult:
    """Take a confirmation back, any day, money only once it is not of today; in one transaction.

    Owner decision 2026-12-01 (it replaces owner rule (b), "the same WITA day"): the accountant
    undoes a confirmation, a bank transfer's or a cash receipt's, on any day. A confirmation of today
    keeps the rules it always had (a case it started goes back to sending_invoice). An older one
    only reverts money, never the case's status: one that started the case is refused with code
    started_case. A cash receipt's undo puts back both prior amounts its before_state kept. The
    undo is recorded, never erased: a log row marks it as the confirmation's reversal.

    Name the transfer (`bank_txn_id`: its newest standing confirmation; of a partly applied transfer,
    unmatched, the applications unwind last-first) or the confirmation (`log_id`: a transfer's or a
    cash receipt's, whose log row has no transfer). The decision is undo_position's, taken under
    the locks. Everything the confirmation wrote goes back: the transfer is unmatched again, its
    cash-out row is reversed (append-only, as a reopened link's), the invoice loses the amount and
    gets back the paid date the confirmation found (its before_state, 373; a confirmation without
    one is refused), the case gets its payment status and paid amount back. A case the
    confirmation started (rule a) goes back to sending_invoice, its start date cleared when the
    confirmation set it and nobody changed it since, the client timeline entry hidden, and an
    activity row says so. The listener reads the undo's log row as it reads a historical
    confirmation, so even an undo that gives a case back its paid status emails nobody; it runs
    in a transaction of its own for the same reason: the listener recognises it by the
    transaction's instant. Locks in the confirm order: the bank transaction (none for cash), the
    practice, the cash-out row, the invoice.
    """
    if (bank_txn_id is None) == (log_id is None):
        raise ReconcileError("name the transfer or the confirmation to undo, not both", "bad_request")
    if conn.is_in_transaction():
        raise ReconcileError(
            "an undo runs in a transaction of its own, not inside another", "nested_transaction"
        )
    async with conn.transaction():
        if log_id is not None:
            named = await conn.fetchrow(
                "SELECT bank_txn_id FROM reconciliation_log WHERE id = $1", log_id
            )
            if named is None:
                raise ReconcileError(f"confirmation {log_id} not found", "not_found")
            bank_txn_id = named["bank_txn_id"]
        if bank_txn_id is not None:
            bank = await _lock_bank_row(conn, bank_txn_id)
            if bank["reconciled_status"] not in ("matched", "unmatched"):
                raise ReconcileError(
                    f"bank transaction {bank_txn_id} is not confirmed", "not_confirmed"
                )
            if log_id is None:
                # Safe to read now: every writer of this transfer's log rows holds its lock.
                log_id = await conn.fetchval(
                    "SELECT r.id FROM reconciliation_log r"
                    f" WHERE r.bank_txn_id = $1 AND {STANDING_CONFIRMATION_SQL}"
                    " ORDER BY r.id DESC LIMIT 1",
                    bank_txn_id,
                )
                if log_id is None:
                    if bank["reconciled_status"] == "unmatched":
                        raise ReconcileError(
                            f"bank transaction {bank_txn_id} is not confirmed", "not_confirmed"
                        )
                    raise ReconcileError(
                        f"bank transaction {bank_txn_id} has no confirmation to undo",
                        "nothing_to_undo",
                    )
        practice_id = await conn.fetchval(
            "SELECT practice_id FROM reconciliation_log WHERE id = $1", log_id
        )
        if practice_id is not None:
            await conn.fetchval("SELECT id FROM practices WHERE id = $1 FOR UPDATE", practice_id)
        position, found = await _undo_verdict(conn, log_id)
        if not position.allowed:
            raise ReconcileError(position.reason or "", position.code)
        log, before, started = found["log"], found["before"], found["started"]

        reversal_id = None
        if log["cashout_id"] is not None:
            standing = await conn.fetchval(
                "SELECT id FROM weekly_cashout WHERE id = $1 AND reversed_by_id IS NULL FOR UPDATE",
                log["cashout_id"],
            )
            if standing is not None:
                reversal_id = await _reverse_cashout_row(
                    conn, standing, UNDO_REVERSAL_DESCRIPTION.format(id=standing), undone_by
                )
        amount = int(log["amount_applied_idr"] or 0)
        cash = bank_txn_id is None
        # A bank undo takes the amount off; a cash undo puts both prior amounts back exactly.
        invoice_paid = (
            "$2::numeric" if cash else "GREATEST(COALESCE(paid_amount_idr, 0) - $2, 0)"
        )
        practice_paid = "$3::numeric" if cash else "GREATEST(COALESCE(paid_amount, 0) - $3, 0)"
        invoice_arg = Decimal(before["invoice_paid_amount_idr"]) if cash else amount
        practice_arg = Decimal(before["practice_paid_amount"]) if cash else amount
        for invoice_id in sorted(set(log["invoice_ids"] or [])):
            await conn.execute("SELECT 1 FROM invoices WHERE id = $1 FOR UPDATE", invoice_id)
            await conn.execute(
                f"UPDATE invoices SET paid_amount_idr = {invoice_paid},"
                " paid_date = $3::text::timestamptz WHERE id = $1",
                invoice_id,
                invoice_arg,
                before.get("invoice_paid_date"),
            )
        if bank_txn_id is not None:
            await conn.execute(
                """
                UPDATE bank_transactions
                SET reconciled_status = 'unmatched',
                    matched_practice_id = NULL,
                    matched_invoice_id = NULL
                WHERE id = $1
                """,
                bank_txn_id,
            )
        if started:
            await conn.execute(
                f"""
                UPDATE practices
                SET payment_status = $2, paid_amount = {practice_paid},
                    status = 'sending_invoice',
                    start_date = CASE WHEN $5::text IS NULL
                                       AND start_date = ($4::timestamptz)::date THEN NULL
                                      ELSE start_date END,
                    updated_at = now()
                WHERE id = $1
                """,
                practice_id,
                log["status_before"],
                practice_arg,
                log["confirmed_at"],
                before.get("start_date"),
            )
            await _record_unstart(conn, practice_id, log["confirmed_at"], undone_by)
        else:
            await conn.execute(
                f"""
                UPDATE practices
                SET payment_status = $2, paid_amount = {practice_paid},
                    updated_at = now()
                WHERE id = $1
                """,
                practice_id,
                log["status_before"],
                practice_arg,
            )
        new_log_id = await conn.fetchval(
            """
            INSERT INTO reconciliation_log
                (bank_txn_id, invoice_ids, practice_id, cashout_id, confirmed_by, confirmed_at,
                 status_before, status_after, amount_applied_idr, reversal_of_id, note)
            VALUES ($1, $2, $3, $4, $5, now(), $6, $7, $8, $9, $10)
            RETURNING id
            """,
            bank_txn_id,
            list(log["invoice_ids"] or []),  # a list: see confirm_payment
            practice_id,
            reversal_id,
            undone_by,
            log["status_after"],
            log["status_before"],
            amount,
            log["id"],
            UNDO_NOTE,
        )
    logger.info(
        "Reconcile undo: bank_txn=%s practice=%s undone=%s recon=%s started=%s",
        bank_txn_id, practice_id, log["id"], new_log_id, started,
    )
    return ActionResult(bank_txn_id, "unmatched", new_log_id)


async def _record_unstart(
    conn: asyncpg.Connection, practice_id: int, started_at: datetime, by: str
) -> None:
    """The start an undone confirmation made is taken back where the client could see it: its
    timeline entry is hidden (kept, never deleted), and an activity row records the move back,
    as the CRM records a status change made by hand."""
    try:
        async with conn.transaction():
            await conn.execute(
                "UPDATE timeline_events SET client_visible = false WHERE practice_id = $1"
                " AND event_type = $2 AND title = $3 AND event_date = $4",
                practice_id,
                START_TIMELINE_EVENT[0],
                START_TIMELINE_EVENT[1],
                started_at,
            )
    except asyncpg.PostgresError as exc:
        if getattr(exc, "sqlstate", None) != _UNDEFINED_TABLE:
            raise
    await conn.execute(
        """
        INSERT INTO activity_log (entity_type, entity_id, action, performed_by, description, changes)
        VALUES ('practice', $1, 'updated', $2, 'Updated: status', $3)
        """,
        practice_id,
        by,
        {"status": "sending_invoice"},
    )
