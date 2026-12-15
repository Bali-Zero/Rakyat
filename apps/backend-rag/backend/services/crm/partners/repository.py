# backend/services/crm/partners/repository.py
# CATA-5: Production has NO `users` table. Team identity lives in
# team_members(id VARCHAR) with email-like string IDs. All user/actor
# identifier params use str (not UUID). Partner-entity IDs stay UUID.
from __future__ import annotations

import json
import logging
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

from backend.app.utils.service_accounts import NON_TEAM_ROLES
from backend.services.crm.partners.models import (
    CommissionEntryType,
    CommissionStatus,
    CommissionType,
    EntityType,
    Partner,
    PartnerAuditLogEntry,
    PartnerCommission,
    PartnerReferral,
    RuleSource,
    WithholdingCategory,
)
from backend.services.crm.welcome.log_facts import (
    COMMISSION_ENTRY_TYPES,
    COMMISSION_STATUSES,
    choice_fact,
    uuid_fact,
)

logger = logging.getLogger(__name__)

# How long a flush owns the rows it claimed (a batch of 50 sends can take 25 min).
OUTBOX_LEASE_MINUTES = 30

# Commission state machine.
# Source of truth: docs/superpowers/specs/2026-04-20-crm-partners-module.md §3.3 + §4.4.
# v1 terminal states: paid, offset_applied, waived, repaid.
_ALLOWED_TRANSITIONS: dict[CommissionStatus, set[CommissionStatus]] = {
    "accrued": {"approved"},
    "approved": {"paid"},
    "paid": set(),
    "clawback_pending": {"offset_applied", "waived", "repaid"},
    "offset_applied": set(),
    "waived": set(),
    "repaid": set(),
}


def _audit_value(value: Any) -> str:
    """What json cannot write by itself, as text. A Decimal keeps its exact digits."""
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} cannot be written in an audit row")


# Identifiers the audit trail must not keep in the clear: a corrected or emptied value would
# otherwise outlive the partner row. Number-like ones keep their last 4 characters; the
# holder name and the fiscal address are free text, so they only record that they changed.
_AUDIT_MASKED_TAIL_FIELDS = frozenset(
    {"nik", "npwp", "bank_account_number", "iban", "ewallet_number"}
)
_AUDIT_MARKED_FIELDS = frozenset({"bank_account_holder", "fiscal_address"})
AUDIT_SENSITIVE_FIELDS = _AUDIT_MASKED_TAIL_FIELDS | _AUDIT_MARKED_FIELDS
_AUDIT_MASK = "\u2022\u2022\u2022\u2022"
_AUDIT_CHANGED_MARKER = "[changed]"


def _audit_mask(field: str, value: Any) -> Any:
    """The audit form of one field: None stays None (set/cleared stays readable)."""
    if value is None:
        return None
    if field in _AUDIT_MARKED_FIELDS:
        return _AUDIT_CHANGED_MARKER
    if field in _AUDIT_MASKED_TAIL_FIELDS:
        digits = str(value).replace(" ", "")
        return _AUDIT_MASK + digits[-4:] if len(digits) > 4 else _AUDIT_MASK
    return value


def _audit_json(snapshot: dict | None) -> str | None:
    """The before or the after of an audit row, as JSON text, sensitive fields masked."""
    if not snapshot:
        return None
    masked = {k: _audit_mask(k, v) for k, v in snapshot.items()}
    return json.dumps(masked, default=_audit_value)


_PARTNER_UPDATABLE_COLS = {
    "full_name",
    "work_role",
    "company_name",
    "office_address",
    "email",
    "phone",
    "preferred_language",
    "entity_type",
    "npwp",
    "nik",
    "tax_withholding_category",
    "fiscal_address",
    "bank_name",
    "bank_account_holder",
    "bank_account_number",
    "ewallet_type",
    "ewallet_number",
    "payment_currency",
    "iban",
    "payment_notes",
    "default_commission_type",
    "default_commission_value",
    "pdp_consent_at",
    "pdp_consent_version",
    "terms_accepted_at",
    "terms_version",
}
# NB: onboarding_status, assigned_to, welcome_email_sent_at are ONLY settable
# via their dedicated methods (activate_partner, reactivate_partner,
# reassign_partner, mark_welcome_sent).


class PartnersRepository:
    """SQL layer. No business logic, no audit writes, no event emission."""

    def __init__(self, conn: asyncpg.Connection):
        self.conn = conn

    # ── Partner CRUD ────────────────────────────────────────────────────

    async def insert_partner(
        self,
        *,
        full_name: str,
        email: str,
        entity_type: EntityType,
        # CATA-5: assigned_to and created_by are team_members.id (VARCHAR string IDs)
        assigned_to: str | None = None,
        created_by: str | None = None,
        **optional: Any,
    ) -> UUID:
        await self._assert_email_is_not_internal(email)
        cols = ["full_name", "email", "entity_type", "assigned_to", "created_by"]
        vals: list[Any] = [full_name, email, entity_type, assigned_to, created_by]
        for k, v in optional.items():
            if k not in _PARTNER_UPDATABLE_COLS:
                raise ValueError(f"Field {k!r} is not insertable via insert_partner")
            cols.append(k)
            vals.append(v)
        placeholders = ", ".join(f"${i + 1}" for i in range(len(vals)))
        sql = f"INSERT INTO partners ({', '.join(cols)}) VALUES ({placeholders}) RETURNING id"
        row = await self.conn.fetchrow(sql, *vals)
        logger.debug("insert_partner id=%s", uuid_fact(row["id"]))
        return row["id"]

    async def _assert_email_is_not_internal(self, email: str) -> None:
        """Reject partner emails that match an active staff member.

        CATA-5: Queries team_members table (not users — which doesn't exist in
        production). team_members.active guards deactivated members.
        team_members.role holds job titles in production, and the table also
        holds client-portal, monitoring and partner-portal accounts. Those
        non-team roles (service_accounts.NON_TEAM_ROLES) never block; every
        other role, NULL or unknown included, counts as staff (fail closed).
        group_staff is deliberately not exempt: it is a colleague's HR card,
        kept inactive by invariant. Emails compare trimmed and lower-cased.

        KNOWN RACE: This is a SELECT-then-INSERT pattern without a cross-table
        DB constraint. A concurrent INSERT into team_members between this check
        and the partners INSERT would slip through. v2 should add a SERIALIZABLE
        transaction wrapper or a cross-table unique trigger. For v1 the race
        window is narrow and acceptable (rare admin operation concurrent with
        partner onboarding).
        """
        row = await self.conn.fetchrow(
            "SELECT 1 FROM team_members "
            "WHERE lower(btrim(email)) = lower(btrim($1)) "
            "AND coalesce(lower(btrim(role)), '') <> ALL($2::text[]) AND active = TRUE",
            email,
            sorted(NON_TEAM_ROLES),
        )
        if row is not None:
            raise ValueError(f"email belongs to an active staff member: {email!r}")

    async def get_partner(self, partner_id: UUID) -> Partner | None:
        row = await self.conn.fetchrow("SELECT * FROM partners WHERE id = $1", partner_id)
        return self._row_to_partner(row) if row else None

    async def get_commission_pair_for_update(self, partner_id: UUID) -> tuple[str, Decimal] | None:
        """The stored (kind, value) of a partner's default commission, row-locked.

        Call inside the transaction that writes the partner.
        """
        row = await self.conn.fetchrow(
            "SELECT default_commission_type, default_commission_value "
            "FROM partners WHERE id = $1 FOR UPDATE",
            partner_id,
        )
        if row is None:
            return None
        return row["default_commission_type"], row["default_commission_value"]

    async def list_partners(
        self,
        *,
        # CATA-5: assigned_to is team_members.id (VARCHAR string ID)
        assigned_to: str | None = None,
        onboarding_status: str | None = None,
        orphaned: bool = False,
        search: str | None = None,
        limit: int = 200,
    ) -> list[Partner]:
        where, args = ["TRUE"], []
        if assigned_to is not None:
            args.append(assigned_to)
            where.append(f"assigned_to = ${len(args)}")
        if onboarding_status is not None:
            args.append(onboarding_status)
            where.append(f"onboarding_status = ${len(args)}")
        if orphaned:
            where.append("assigned_to IS NULL")
        if search:
            args.append(f"%{search}%")
            where.append(
                f"(full_name ILIKE ${len(args)} OR email ILIKE ${len(args)} OR company_name ILIKE ${len(args)})"
            )
        args.append(limit)
        sql = f"SELECT * FROM partners WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ${len(args)}"
        rows = await self.conn.fetch(sql, *args)
        return [self._row_to_partner(r) for r in rows]

    async def update_partner(self, partner_id: UUID, **fields: Any) -> None:
        if not fields:
            raise ValueError("update_partner requires at least one field")
        bad = set(fields) - _PARTNER_UPDATABLE_COLS
        if bad:
            raise ValueError(f"Non-updatable fields: {bad}")
        if "email" in fields:
            await self._assert_email_is_not_internal(fields["email"])
        sets = [f"{k} = ${i + 2}" for i, k in enumerate(fields)]
        sets.append("updated_at = now()")
        sql = f"UPDATE partners SET {', '.join(sets)} WHERE id = $1"
        await self.conn.execute(sql, partner_id, *fields.values())

    async def activate_partner(self, partner_id: UUID) -> bool:
        # Returns True when the guarded UPDATE changed a row, False when the
        # partner was not 'pending_approval' (be-crm-q14b): the caller decides
        # the answer from the write, not from a separate read.
        result = await self.conn.execute(
            "UPDATE partners SET onboarding_status = 'active', updated_at = now() "
            "WHERE id = $1 AND onboarding_status = 'pending_approval'",
            partner_id,
        )
        # asyncpg returns "UPDATE <n>"
        return int(result.split()[-1]) > 0

    async def reactivate_partner(self, partner_id: UUID) -> bool:
        """Q31 (2026-12-15): flip 'inactive' back to 'active', admin-only caller.

        Mirrors deactivate_partner's columns: it clears deactivated_at, the
        stamp deactivate writes. Returns True when the guarded UPDATE changed
        a row ('inactive' → 'active'), False otherwise.
        """
        result = await self.conn.execute(
            "UPDATE partners SET onboarding_status = 'active', deactivated_at = NULL, "
            "updated_at = now() WHERE id = $1 AND onboarding_status = 'inactive'",
            partner_id,
        )
        # asyncpg returns "UPDATE <n>"
        return int(result.split()[-1]) > 0

    async def deactivate_partner(self, partner_id: UUID) -> None:
        await self.conn.execute(
            "UPDATE partners SET onboarding_status = 'inactive', deactivated_at = now(), "
            "updated_at = now() WHERE id = $1",
            partner_id,
        )

    async def reassign_partner(self, partner_id: UUID, new_user_id: str | None) -> None:
        # CATA-5: new_user_id is team_members.id (VARCHAR string ID)
        await self.conn.execute(
            "UPDATE partners SET assigned_to = $2, updated_at = now() WHERE id = $1",
            partner_id,
            new_user_id,
        )

    async def orphan_partners_of_user(self, user_id: str) -> int:
        # CATA-5: user_id is team_members.id (VARCHAR string ID)
        result = await self.conn.execute(
            "UPDATE partners SET assigned_to = NULL, updated_at = now() WHERE assigned_to = $1",
            user_id,
        )
        # asyncpg returns "UPDATE <n>"
        return int(result.split()[-1])

    async def mark_welcome_sent(self, partner_id: UUID) -> None:
        await self.conn.execute(
            "UPDATE partners SET welcome_email_sent_at = now() "
            "WHERE id = $1 AND welcome_email_sent_at IS NULL",
            partner_id,
        )

    # ── Referrals ───────────────────────────────────────────────────────

    async def insert_referral(
        self,
        *,
        partner_id: UUID,
        practice_id: int,
        # CATA-5: referred_by_user_id is team_members.id (VARCHAR string ID)
        referred_by_user_id: str | None = None,
        share_percent: Decimal = Decimal("100.00"),
        notes: str | None = None,
    ) -> UUID:
        row = await self.conn.fetchrow(
            """
            INSERT INTO partner_referrals
                (partner_id, practice_id, share_percent, referred_by_user_id, notes)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
            """,
            partner_id,
            practice_id,
            share_percent,
            referred_by_user_id,
            notes,
        )
        return row["id"]

    async def get_referral_by_practice(self, practice_id: int) -> PartnerReferral | None:
        row = await self.conn.fetchrow(
            "SELECT * FROM partner_referrals WHERE practice_id = $1", practice_id
        )
        return self._row_to_referral(row) if row else None

    async def list_referrals_for_partner(self, partner_id: UUID) -> list[PartnerReferral]:
        rows = await self.conn.fetch(
            "SELECT * FROM partner_referrals WHERE partner_id = $1 ORDER BY referred_at DESC",
            partner_id,
        )
        return [self._row_to_referral(r) for r in rows]

    async def update_referral_partner(self, referral_id: UUID, new_partner_id: UUID) -> None:
        await self.conn.execute(
            "UPDATE partner_referrals SET partner_id = $2 WHERE id = $1",
            referral_id,
            new_partner_id,
        )

    async def delete_referral(self, referral_id: UUID) -> None:
        # Referrals are deletable ONLY before any commission is accrued against them.
        row = await self.conn.fetchrow(
            "SELECT 1 FROM partner_commissions WHERE referral_id = $1 LIMIT 1",
            referral_id,
        )
        if row is not None:
            raise RuntimeError("Cannot delete referral with commissions recorded")
        try:
            await self.conn.execute("DELETE FROM partner_referrals WHERE id = $1", referral_id)
        except asyncpg.ForeignKeyViolationError as e:
            # Race: commission inserted between our SELECT and DELETE.
            raise RuntimeError("Cannot delete referral with commissions recorded") from e

    # ── Commissions (append-only) ───────────────────────────────────────

    async def insert_commission(
        self,
        *,
        partner_id: UUID,
        entry_type: CommissionEntryType,
        base_amount_idr: Decimal,
        commission_type_snapshot: CommissionType,
        commission_value_snapshot: Decimal,
        gross_amount_idr: Decimal,
        net_amount_idr: Decimal,
        idempotency_key: str,
        referral_id: UUID | None = None,
        practice_id: int | None = None,
        related_commission_id: UUID | None = None,
        rule_source: RuleSource = "partner_default",
        # CATA-5: assigned_to_snapshot is team_members.id (VARCHAR string ID)
        assigned_to_snapshot: str | None = None,
        withholding_category: WithholdingCategory = "tbd",
        withholding_rate: Decimal = Decimal("0.0"),
        withholding_amount_idr: Decimal = Decimal("0.0"),
        status: CommissionStatus = "accrued",
        eligible_for_approval_at: Any = None,
        manual_override_reason: str | None = None,
        clawback_reason: str | None = None,
    ) -> UUID:
        row = await self.conn.fetchrow(
            """
            INSERT INTO partner_commissions (
                partner_id, entry_type, referral_id, practice_id, related_commission_id,
                base_amount_idr, commission_type_snapshot, commission_value_snapshot,
                rule_source, assigned_to_snapshot,
                gross_amount_idr, withholding_category, withholding_rate,
                withholding_amount_idr, net_amount_idr,
                status, eligible_for_approval_at,
                manual_override_reason, clawback_reason, idempotency_key
            )
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,
                    COALESCE($17, now()),$18,$19,$20)
            RETURNING id
            """,
            partner_id,
            entry_type,
            referral_id,
            practice_id,
            related_commission_id,
            base_amount_idr,
            commission_type_snapshot,
            commission_value_snapshot,
            rule_source,
            assigned_to_snapshot,
            gross_amount_idr,
            withholding_category,
            withholding_rate,
            withholding_amount_idr,
            net_amount_idr,
            status,
            eligible_for_approval_at,
            manual_override_reason,
            clawback_reason,
            idempotency_key,
        )
        logger.debug(
            "insert_commission id=%s partner=%s type=%s status=%s",
            uuid_fact(row["id"]),
            uuid_fact(partner_id),
            choice_fact(entry_type, COMMISSION_ENTRY_TYPES),
            choice_fact(status, COMMISSION_STATUSES),
        )
        return row["id"]

    async def get_commission(self, commission_id: UUID) -> PartnerCommission | None:
        row = await self.conn.fetchrow(
            "SELECT * FROM partner_commissions WHERE id = $1", commission_id
        )
        return self._row_to_commission(row) if row else None

    async def get_commission_for_update(self, commission_id: UUID) -> PartnerCommission | None:
        """Read a commission and hold its row lock until the caller's transaction ends."""
        row = await self.conn.fetchrow(
            "SELECT * FROM partner_commissions WHERE id = $1 FOR UPDATE", commission_id
        )
        return self._row_to_commission(row) if row else None

    async def transaction_isolation(self) -> str:
        """Isolation level of the transaction the connection is currently in."""
        return await self.conn.fetchval("SELECT current_setting('transaction_isolation')")

    async def sum_active_clawbacks(self, commission_id: UUID) -> Decimal:
        """Total magnitude (positive) of the clawbacks issued against a commission.

        Waived clawbacks are not owed, so they do not count; pending and offset ones do.
        """
        total = await self.conn.fetchval(
            "SELECT COALESCE(SUM(-net_amount_idr), 0) FROM partner_commissions "
            "WHERE related_commission_id = $1 AND entry_type = 'clawback' AND status <> 'waived'",
            commission_id,
        )
        return Decimal(total)

    async def list_commissions_for_partner(
        self,
        partner_id: UUID,
        *,
        status: CommissionStatus | None = None,
    ) -> list[PartnerCommission]:
        args: list[Any] = [partner_id]
        where = "partner_id = $1"
        if status is not None:
            args.append(status)
            where += f" AND status = ${len(args)}"
        sql = f"SELECT * FROM partner_commissions WHERE {where} ORDER BY created_at DESC"
        rows = await self.conn.fetch(sql, *args)
        return [self._row_to_commission(r) for r in rows]

    async def list_pending_clawbacks(self, partner_id: UUID) -> list[PartnerCommission]:
        rows = await self.conn.fetch(
            "SELECT * FROM partner_commissions WHERE partner_id = $1 AND status = 'clawback_pending' "
            "ORDER BY accrued_at ASC",
            partner_id,
        )
        return [self._row_to_commission(r) for r in rows]

    async def update_commission_status(
        self,
        commission_id: UUID,
        new_status: CommissionStatus,
        *,
        # CATA-5: approved_by and paid_by are team_members.id (VARCHAR string IDs)
        approved_by: str | None = None,
        paid_by: str | None = None,
        paid_via: str | None = None,
        payment_reference: str | None = None,
        payment_proof_url: str | None = None,
        receipt_type: str | None = None,
        receipt_file_url: str | None = None,
        waiver_reason: str | None = None,
    ) -> None:
        current = await self.get_commission(commission_id)
        if current is None:
            raise ValueError(f"Commission {commission_id} not found")
        if new_status not in _ALLOWED_TRANSITIONS.get(current.status, set()):
            raise ValueError(f"Disallowed transition: {current.status!r} -> {new_status!r}")
        logger.debug(
            "update_commission_status id=%s %s->%s",
            uuid_fact(commission_id),
            choice_fact(current.status, COMMISSION_STATUSES),
            choice_fact(new_status, COMMISSION_STATUSES),
        )
        fragments, args = ["status = $2"], [commission_id, new_status]
        if new_status == "approved":
            fragments += ["approved_at = now()", f"approved_by = ${len(args) + 1}"]
            args.append(approved_by)
        if new_status == "paid":
            fragments += [
                "paid_at = now()",
                f"paid_by = ${len(args) + 1}",
                f"paid_via = ${len(args) + 2}",
                f"payment_reference = ${len(args) + 3}",
                f"payment_proof_url = ${len(args) + 4}",
                f"receipt_type = ${len(args) + 5}",
                f"receipt_file_url = ${len(args) + 6}",
            ]
            args += [
                paid_by,
                paid_via,
                payment_reference,
                payment_proof_url,
                receipt_type,
                receipt_file_url,
            ]
        if new_status == "waived":
            fragments += [f"waiver_reason = ${len(args) + 1}"]
            args.append(waiver_reason)
        # CRIT-1: Add WHERE status = old_status to detect concurrent mutations.
        # If another process already transitioned this commission between our
        # get_commission read and this UPDATE, the row count will be 0 and we
        # raise RuntimeError rather than silently succeeding on a stale read.
        old_status_placeholder = f"${len(args) + 1}"
        args.append(current.status)
        sql = (
            f"UPDATE partner_commissions SET {', '.join(fragments)} "
            f"WHERE id = $1 AND status = {old_status_placeholder}"
        )
        result = await self.conn.execute(sql, *args)
        # asyncpg returns "UPDATE <n>"; 0 rows = concurrent change detected.
        if not result.endswith(" 1"):
            raise RuntimeError(
                f"Concurrent status change detected on commission {commission_id}: "
                f"expected status={current.status!r} but UPDATE affected no rows. "
                f"The commission may have been modified by a concurrent request."
            )

    async def mark_commission_email_sent(self, commission_id: UUID) -> None:
        await self.conn.execute(
            "UPDATE partner_commissions SET commission_email_sent_at = now() "
            "WHERE id = $1 AND commission_email_sent_at IS NULL",
            commission_id,
        )

    async def delete_commission(self, commission_id: UUID) -> None:
        raise RuntimeError("partner_commissions is append-only; delete is forbidden")

    # ── Email outbox (CRIT-2) ───────────────────────────────────────────

    async def insert_email_outbox(
        self,
        *,
        email_type: str,
        partner_id: UUID,
        commission_id: UUID | None,
        to_email: str,
        cc_emails: list[str] | None,
        subject: str,
        body_markdown: str,
        idempotency_key: str,
        # CATA-5: created_by is team_members.id (VARCHAR string ID)
        created_by: str | None = None,
    ) -> UUID:
        """Enqueue an email send. Idempotent via idempotency_key.

        Intended to be called INSIDE the same transaction that performs the
        state change that triggers the email. That way, email delivery cannot
        diverge from the business state (CRIT-2).
        """
        row = await self.conn.fetchrow(
            """
            INSERT INTO partner_email_outbox (
                email_type, partner_id, commission_id,
                to_email, cc_emails, subject, body_markdown,
                idempotency_key, created_by
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id
            """,
            email_type,
            partner_id,
            commission_id,
            to_email,
            cc_emails or [],
            subject,
            body_markdown,
            idempotency_key,
            created_by,
        )
        if row is None:
            # Already enqueued (ON CONFLICT DO NOTHING hit). Return existing id.
            existing = await self.conn.fetchrow(
                "SELECT id FROM partner_email_outbox WHERE idempotency_key = $1",
                idempotency_key,
            )
            return existing["id"]
        return row["id"]

    async def claim_pending_outbox(
        self, limit: int = 50, lease_minutes: int = OUTBOX_LEASE_MINUTES
    ) -> list[dict]:
        """Atomically lease due outbox rows (the oldest are picked, order of return is not kept).

        The rows stay ``pending`` (the status CHECK has no in-flight state) but
        their ``next_retry_at`` is pushed ``lease_minutes`` ahead in the same
        statement that selects them (FOR UPDATE SKIP LOCKED), so a concurrent
        flush cannot take a row this one is sending. A row that is neither
        marked sent nor retried (crash, bookkeeping failure) becomes due again
        when the lease expires. Each claimed row carries its partner's current
        ``onboarding_status``, read in the same statement.
        """
        rows = await self.conn.fetch(
            """
            WITH claimed AS (
                UPDATE partner_email_outbox
                SET next_retry_at = now() + make_interval(mins => $2)
                WHERE id IN (
                    SELECT id FROM partner_email_outbox
                    WHERE status = 'pending' AND next_retry_at <= now()
                    ORDER BY next_retry_at ASC
                    LIMIT $1
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING id, email_type, partner_id, commission_id,
                          to_email, cc_emails, subject, body_markdown,
                          attempts, next_retry_at
            )
            SELECT c.id, c.email_type, c.partner_id, c.commission_id,
                   c.to_email, c.cc_emails, c.subject, c.body_markdown,
                   c.attempts, c.next_retry_at, p.onboarding_status
            FROM claimed c
            JOIN partners p ON p.id = c.partner_id
            """,
            limit,
            lease_minutes,
        )
        return [dict(r) for r in rows]

    async def mark_outbox_sent(self, outbox_id: UUID) -> None:
        """Mark a pending outbox row as successfully sent."""
        await self.conn.execute(
            "UPDATE partner_email_outbox "
            "SET status='sent', sent_at=now(), last_error=NULL "
            "WHERE id = $1 AND status = 'pending'",
            outbox_id,
        )

    async def mark_outbox_dead_letter(self, outbox_id: UUID, reason: str) -> None:
        """Move a pending outbox row to failed_dlq without changing attempts or sent_at."""
        await self.conn.execute(
            "UPDATE partner_email_outbox "
            "SET status='failed_dlq', last_error=$2, sent_at=NULL "
            "WHERE id = $1 AND status = 'pending'",
            outbox_id,
            reason,
        )

    async def requeue_failed_outbox(self, outbox_id: UUID) -> bool:
        """Put a dead-lettered row back in the queue. True when a row changed."""
        row = await self.conn.fetchrow(
            "UPDATE partner_email_outbox "
            "SET status='pending', attempts=0, next_retry_at=now() "
            "WHERE id = $1 AND status = 'failed_dlq' "
            "RETURNING id",
            outbox_id,
        )
        return row is not None

    async def mark_outbox_retry(self, outbox_id: UUID, error: str) -> None:
        """Record a transient failure and apply exponential backoff.

        Backoff schedule (by attempt count after increment):
          1st failure → retry in  1 min
          2nd failure → retry in  5 min
          3rd failure → retry in 30 min
          4th failure → retry in  2 h
          5th+ failure → failed_dlq (no further retries)

        Only a row that is still pending is touched.
        """
        row = await self.conn.fetchrow(
            "SELECT attempts FROM partner_email_outbox WHERE id = $1 AND status = 'pending'",
            outbox_id,
        )
        if row is None:
            return
        attempts = row["attempts"] + 1
        if attempts >= 5:
            await self.conn.execute(
                "UPDATE partner_email_outbox "
                "SET status='failed_dlq', attempts=$2, last_error=$3, next_retry_at=now() "
                "WHERE id = $1 AND status = 'pending'",
                outbox_id,
                attempts,
                error,
            )
            return

        backoff_minutes = {1: 1, 2: 5, 3: 30, 4: 120}[attempts]
        await self.conn.execute(
            f"UPDATE partner_email_outbox "
            f"SET status='pending', attempts=$2, last_error=$3, "
            f"next_retry_at=now() + interval '{backoff_minutes} minutes' "
            f"WHERE id = $1 AND status = 'pending'",
            outbox_id,
            attempts,
            error,
        )

    # ── Audit log ───────────────────────────────────────────────────────

    async def insert_audit(
        self,
        *,
        partner_id: UUID,
        action: str,
        # CATA-5: actor_user_id is team_members.id (VARCHAR string ID)
        actor_user_id: str | None = None,
        before: dict | None = None,
        after: dict | None = None,
        reason: str | None = None,
    ) -> None:
        await self.conn.execute(
            """
            INSERT INTO partner_audit_log
                (partner_id, actor_user_id, action, before_json, after_json, reason)
            VALUES ($1, $2, $3, $4, $5, $6)
            """,
            partner_id,
            actor_user_id,
            action,
            _audit_json(before),
            _audit_json(after),
            reason,
        )

    async def list_audit_for_partner(self, partner_id: UUID) -> list[PartnerAuditLogEntry]:
        rows = await self.conn.fetch(
            "SELECT * FROM partner_audit_log WHERE partner_id = $1 ORDER BY at DESC",
            partner_id,
        )
        return [
            PartnerAuditLogEntry(
                id=r["id"],
                partner_id=r["partner_id"],
                actor_user_id=r["actor_user_id"],
                action=r["action"],
                before_json=json.loads(r["before_json"]) if r["before_json"] else None,
                after_json=json.loads(r["after_json"]) if r["after_json"] else None,
                reason=r["reason"],
                at=r["at"],
            )
            for r in rows
        ]

    # ── Row mappers ─────────────────────────────────────────────────────

    @staticmethod
    def _row_to_partner(row: asyncpg.Record) -> Partner:
        return Partner(**dict(row))

    @staticmethod
    def _row_to_referral(row: asyncpg.Record) -> PartnerReferral:
        return PartnerReferral(**dict(row))

    @staticmethod
    def _row_to_commission(row: asyncpg.Record) -> PartnerCommission:
        return PartnerCommission(**dict(row))
