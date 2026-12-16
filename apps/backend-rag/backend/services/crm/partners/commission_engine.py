# backend/services/crm/partners/commission_engine.py
"""
CommissionEngine — pure-calculation + state-machine-transition layer.

Isolation contract: this module is the ONLY place that contains commission
business logic. It calls PartnersRepository directly and must not import
EventBus, FastAPI routers, or any other application-layer component (so it
can be tested with direct asyncpg connections and no side effects).

Business rules source of truth: docs/superpowers/specs/2026-04-20-crm-partners-module.md §4.4
Implementation plan: docs/superpowers/plans/2026-04-20-crm-partners-module.md Task 5

Append-only ledger exceptions (spec §Q9, plan Step 5.2; owner decision Q8, 2026-12-15):
  The partner_commissions table is append-only, with two documented exceptions
  in approve(): reducing net_amount_idr on the incoming accrual row when
  offsetting a pending clawback (search for "spec §Q9"), and recomputing the
  withholding fields of a 'tbd' accrual from the partner's current tax profile
  (search for "Q8" in this file).

Pre-flight note (2026-04-20, outcome c — updated CATA-1):
  accrue_from_practice() reads from the `practices` table, which is the
  real production domain table (not a stub). Column names confirmed from
  migration 075 trigger. Commission inputs (owner decision 2026-11-09):
      date = practices.completion_date,
      base = COALESCE(practices.actual_price, practices.quoted_price), read as IDR
      (practices.currency is ignored: its USD is only the column default).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation
from uuid import UUID

import asyncpg

from backend.services.crm.partners.models import Partner, WithholdingCategory
from backend.services.crm.partners.repository import PartnersRepository
from backend.services.crm.welcome.log_facts import uuid_fact

logger = logging.getLogger(__name__)

# CRIT-7: Withholding rates are now stored in system_settings (not hardcoded).
# See _get_withholding_rate() and _system_setting_decimal() for the lookup.
# Keys in system_settings:
#   partner_withholding_rate_pph21          (default 2.5, percent)
#   partner_withholding_rate_pph23          (default 2.0, percent)
#   partner_withholding_no_npwp_surcharge   (default 20, percent of base rate)
# Rates are Decimal to avoid float rounding errors throughout all math.
# v1 default values — Asya to confirm with tax advisor after first 3 payouts.


class CommissionEngine:
    """Encapsulates all commission accrual, approval, payment, and clawback logic.

    Args:
        conn: A live asyncpg.Connection. The caller is responsible for
              lifecycle (open/close, transaction wrapping if needed).
    """

    def __init__(self, conn: asyncpg.Connection) -> None:
        self.conn = conn
        self.repo = PartnersRepository(conn)

    # ── Accrual ─────────────────────────────────────────────────────────────

    async def accrue_from_practice(
        self,
        practice_id: int,
        partner_id: UUID | None = None,
    ) -> UUID | None:
        """Accrue a commission for a completed+paid practice.

        Reads the practice row, validates status/payment_status, resolves the
        referral and partner, computes gross/withholding/net with snapshot
        semantics, then inserts an 'accrued' commission row.

        Returns:
            The new commission UUID, or None if the practice is not yet eligible
            (not completed, not paid, no referral, or wrong partner_id).

        Idempotency:
            key = f"accrual:{practice_id}:{completion_date.isoformat()}"
            A second call for the same practice+completion_date is a no-op: the
            unique index partner_commissions_idempotency_key_key rejects the insert
            and the repository's UniqueViolationError is caught here (returns None).
        """
        # Step 1: fetch practice — must be completed AND paid.
        # One snapshot for eligibility and amounts. Base = actual_price, else
        # quoted_price (owner decision); the date is completion_date.
        proc = await self.conn.fetchrow(
            """
            SELECT id, status, payment_status,
                   COALESCE(actual_price, quoted_price) AS base_price,
                   completion_date
            FROM practices WHERE id = $1
            """,
            practice_id,
        )
        if proc is None:
            logger.debug("accrue_from_practice: practice %s not found", practice_id)
            return None
        if proc["status"] != "completed" or proc["payment_status"] != "paid":
            logger.debug(
                "accrue_from_practice: practice %s not eligible (status=%s, payment_status=%s)",
                practice_id,
                proc["status"],
                proc["payment_status"],
            )
            return None

        # Step 2: resolve referral.
        referral = await self.repo.get_referral_by_practice(practice_id)
        if referral is None:
            logger.debug("accrue_from_practice: no referral for practice %s", practice_id)
            return None

        # Optional sanity-check: caller can assert which partner should receive the commission.
        if partner_id is not None and referral.partner_id != partner_id:
            logger.warning(
                "accrue_from_practice: partner_id mismatch "
                "(referral.partner_id=%s, caller said %s) — skipping",
                referral.partner_id,
                partner_id,
            )
            return None

        # Step 3: resolve partner for snapshot values.
        partner = await self.repo.get_partner(referral.partner_id)
        if partner is None:
            logger.warning("accrue_from_practice: partner %s not found", referral.partner_id)
            return None

        # Never fall back to now() for the date: it would make the idempotency key unstable.
        if proc["completion_date"] is None:
            logger.warning(
                "accrue_from_practice: practice %s has no completion date - no commission written",
                practice_id,
            )
            return None

        # Step 4: compute amounts (all Decimal, no float).
        # COALESCE(actual_price, quoted_price) is the owner's rule: a 0 actual_price does
        # not fall back to quoted_price.
        if partner.default_commission_type == "percentage":
            if proc["base_price"] is None or proc["base_price"] <= 0:
                logger.warning(
                    "accrue_from_practice: practice %s has no positive commission base "
                    "- no commission written",
                    practice_id,
                )
                return None
            base = Decimal(str(proc["base_price"]))
        else:
            # flat: commission_value is the fixed IDR amount regardless of base;
            # base_amount_idr is NOT NULL, so an absent base is stored as 0.
            base = (
                Decimal(str(proc["base_price"])) if proc["base_price"] is not None else Decimal(0)
            )
        gross = self._compute_gross(
            base, partner.default_commission_type, partner.default_commission_value
        )

        # The guard compares the gross as the ledger will store it: NUMERIC(16,2), rounded
        # half away from zero like PostgreSQL. The amounts passed to the INSERT are unchanged.
        if gross.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) <= 0:
            logger.warning(
                "accrue_from_practice: practice %s computes a commission that is zero at the "
                "stored precision (2 decimals) - no commission written",
                practice_id,
            )
            return None

        # CRIT-7: Resolve rate from system_settings (not hardcoded dict).
        category, rate, withholding, net = await self._compute_withholding(partner, gross)

        # Step 5: resolve cooling-off days from system_settings.
        cooling_days = await self._system_setting_int("partner_accrual_cooling_off_days", 30)
        completion_date: datetime = proc["completion_date"]
        eligible = completion_date + timedelta(days=cooling_days)

        # Idempotency key: unique per practice + completion_date timestamp.
        # If completion_date changes (e.g. re-completion edge case), a new accrual fires.
        key = f"accrual:{practice_id}:{completion_date.isoformat()}"

        try:
            cid = await self.repo.insert_commission(
                partner_id=partner.id,
                entry_type="accrual",
                referral_id=referral.id,
                practice_id=practice_id,
                base_amount_idr=base,
                commission_type_snapshot=partner.default_commission_type,
                commission_value_snapshot=partner.default_commission_value,
                rule_source="partner_default",
                assigned_to_snapshot=partner.assigned_to,
                gross_amount_idr=gross,
                withholding_category=category,
                withholding_rate=rate,
                withholding_amount_idr=withholding,
                net_amount_idr=net,
                status="accrued",
                eligible_for_approval_at=eligible,
                idempotency_key=key,
            )
        except asyncpg.UniqueViolationError:
            logger.info("accrue_from_practice: idempotency hit for key=%s — no-op", key)
            return None

        logger.info(
            "Accrued commission %s for partner %s (gross=%s, net=%s IDR)",
            cid,
            partner.id,
            gross,
            net,
        )
        return cid

    # ── Approve ─────────────────────────────────────────────────────────────

    async def approve(self, commission_id: UUID, *, actor: str) -> None:
        # CATA-5: actor is team_members.id (VARCHAR string ID)
        """Transition a commission from 'accrued' to 'approved'.

        Gates:
          - status must be 'accrued'
          - partner onboarding_status must be 'active' (partner row locked FOR UPDATE)
          - eligible_for_approval_at must be <= now() (cooling-off elapsed)
          - withholding_category must not be 'tbd': a 'tbd' row is first recomputed
            from the partner's current tax profile (owner decision Q8, 2026-12-15);
            if the profile is still 'tbd', approval is refused with nothing written

        Offset logic (spec §4.4 rule 7):
          If the partner has any 'clawback_pending' commissions, the OLDEST
          one is paired with this accrual:
            - clawback transitions to 'offset_applied'
            - this accrual's net_amount_idr is reduced by abs(clawback.net)
          If the clawback magnitude exceeds the accrual's net, no offset is
          applied this round (partial offsets are v2 scope).

        Atomicity (CRIT-1, 2026-04-21):
          The 'tbd' recompute (withholding UPDATE + audit row), the offset block
          (net UPDATE + clawback status transition) and the approve transition
          are wrapped in a single async transaction. Crash
          safety: if any step fails, all writes roll back and the commission
          remains 'accrued'. Concurrent-change protection: update_commission_status
          now includes WHERE status = old_status in the UPDATE and raises
          RuntimeError on 0-row result (concurrent mutation detected).
        """
        # CRIT-1: Wrap the offset + approve transition in a single transaction.
        # The previous implementation did two sequential UPDATEs without a
        # transaction — a crash between them left the ledger inconsistent
        # (accrual net reduced, clawback still 'clawback_pending'). Additionally,
        # concurrent approvals for the same partner could double-apply the same
        # oldest clawback row (update_commission_status uses read-check-write,
        # which is now guarded by a WHERE status = old_status clause in the repo).
        async with self.conn.transaction():
            c = await self.repo.get_commission_for_update(commission_id)
            if c is None:
                raise ValueError(f"Commission not found: {commission_id}")
            if c.status != "accrued":
                raise ValueError(
                    f"cannot approve commission with status {c.status!r} (must be 'accrued')"
                )
            partner_row = await self._require_active_partner_for_update(c.partner_id)
            now = datetime.now(timezone.utc)
            if c.eligible_for_approval_at > now:
                raise ValueError(
                    f"Commission is still within the cooling-off window "
                    f"(eligible at {c.eligible_for_approval_at.isoformat()})"
                )
            if c.withholding_category == "tbd":
                # Q8 (owner decision 2026-12-15): recompute from the partner's
                # current tax profile, read from the row locked FOR UPDATE above,
                # and the unrounded gross rebuilt from the row's own snapshots,
                # as accrual computed it — never from the 2-decimal stored gross.
                if (
                    c.base_amount_idr is None
                    or c.commission_type_snapshot is None
                    or c.commission_value_snapshot is None
                    or not c.base_amount_idr.is_finite()
                    or not c.commission_value_snapshot.is_finite()
                    or c.commission_type_snapshot not in ("percentage", "flat")
                ):
                    raise ValueError("withholding category is tbd — set pph21|pph23|exempt first")
                gross = self._compute_gross(
                    c.base_amount_idr,
                    c.commission_type_snapshot,
                    c.commission_value_snapshot,
                )
                if gross.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) != c.gross_amount_idr:
                    raise ValueError("withholding category is tbd — set pph21|pph23|exempt first")
                category, rate, withholding, net = await self._compute_withholding(
                    Partner(**dict(partner_row)), gross
                )
                if category == "tbd":
                    raise ValueError("withholding category is tbd — set pph21|pph23|exempt first")
                before = {
                    "commission_id": str(c.id),
                    "withholding_category": c.withholding_category,
                    "withholding_rate": c.withholding_rate,
                    "withholding_amount_idr": c.withholding_amount_idr,
                    "net_amount_idr": c.net_amount_idr,
                }
                stored = await self.conn.fetchrow(
                    """
                    UPDATE partner_commissions
                    SET withholding_category = $2,
                        withholding_rate = $3,
                        withholding_amount_idr = $4,
                        net_amount_idr = $5
                    WHERE id = $1 AND status = 'accrued' AND withholding_category = 'tbd'
                    RETURNING withholding_category, withholding_rate, withholding_amount_idr, net_amount_idr
                    """,
                    c.id,
                    category,
                    rate,
                    withholding,
                    net,
                )
                if stored is None:
                    raise RuntimeError(
                        f"Concurrent status change detected on commission {c.id}: "
                        "expected status='accrued' and withholding_category='tbd' "
                        "but UPDATE affected no rows."
                    )
                # Work from the values PostgreSQL stored (NUMERIC scale rounding), as for
                # any ordinary accrued row read back from the ledger.
                c.withholding_category = stored["withholding_category"]
                c.withholding_rate = stored["withholding_rate"]
                c.withholding_amount_idr = stored["withholding_amount_idr"]
                c.net_amount_idr = stored["net_amount_idr"]
                after = {
                    "commission_id": str(c.id),
                    "withholding_category": c.withholding_category,
                    "withholding_rate": c.withholding_rate,
                    "withholding_amount_idr": c.withholding_amount_idr,
                    "net_amount_idr": c.net_amount_idr,
                }
                await self.repo.insert_audit(
                    partner_id=c.partner_id,
                    action="commission_withholding_recomputed",
                    actor_user_id=actor,
                    before=before,
                    after=after,
                    reason="recomputed at approval (tbd)",
                )
                logger.info(
                    "approve: recomputed tbd withholding at approval for commission %s (partner %s)",
                    uuid_fact(commission_id),
                    uuid_fact(c.partner_id),
                )

            pending = await self.repo.list_pending_clawbacks(c.partner_id)
            offset_applied_id: UUID | None = None
            if pending:
                oldest = pending[0]
                # offset_amount is positive (magnitude of the negative clawback).
                offset_amount = -oldest.net_amount_idr
                new_net = c.net_amount_idr - offset_amount

                if new_net <= 0:
                    # Clawback exceeds this accrual — defer to next approval cycle.
                    # Partial offsets require additional policy decisions (v2 scope).
                    logger.info(
                        "approve: clawback %s (magnitude %s) exceeds accrual %s net %s "
                        "— no offset this round",
                        oldest.id,
                        offset_amount,
                        c.id,
                        c.net_amount_idr,
                    )
                else:
                    # LEDGER MUTATION (spec §Q9, plan Step 5.2):
                    # Reduce this accrual's net by the clawback magnitude before
                    # flipping the status to 'approved'. Together with the Q8 'tbd'
                    # recompute above, this is one of the two places where a
                    # pre-existing commission row's net_amount_idr is updated
                    # (all other commission writes go through insert_commission).
                    await self.conn.execute(
                        "UPDATE partner_commissions SET net_amount_idr = $2 WHERE id = $1",
                        c.id,
                        new_net,
                    )
                    await self.repo.update_commission_status(oldest.id, "offset_applied")
                    offset_applied_id = oldest.id
                    logger.info(
                        "approve: offset clawback %s against accrual %s (net reduced %s → %s IDR)",
                        oldest.id,
                        c.id,
                        c.net_amount_idr,
                        new_net,
                    )

            await self.repo.update_commission_status(commission_id, "approved", approved_by=actor)
            if offset_applied_id:
                logger.info(
                    "approve: commission %s approved with clawback %s offset",
                    commission_id,
                    offset_applied_id,
                )
            else:
                logger.info("approve: commission %s approved (no clawback offset)", commission_id)

    # ── Mark paid ───────────────────────────────────────────────────────────

    async def mark_paid(
        self,
        commission_id: UUID,
        *,
        # CATA-5: actor is team_members.id (VARCHAR string ID)
        actor: str,
        paid_via: str,
        payment_reference: str,
        payment_proof_url: str | None = None,
        receipt_type: str | None = None,
        receipt_file_url: str | None = None,
    ) -> None:
        """Transition a commission from 'approved' to 'paid'.

        Refused with ValueError('partner_not_active: ...') when the partner is
        not 'active' (owner decision Q7, 2026-12-15).
        """
        async with self.conn.transaction():
            c = await self.repo.get_commission_for_update(commission_id)
            if c is None:
                raise ValueError(f"Commission not found: {commission_id}")
            if c.status != "approved":
                raise ValueError(
                    f"cannot mark paid commission with status {c.status!r} (must be 'approved')"
                )
            await self._require_active_partner_for_update(c.partner_id)
            await self.repo.update_commission_status(
                commission_id,
                "paid",
                paid_by=actor,
                paid_via=paid_via,
                payment_reference=payment_reference,
                payment_proof_url=payment_proof_url,
                receipt_type=receipt_type,
                receipt_file_url=receipt_file_url,
            )

    # ── Clawback ────────────────────────────────────────────────────────────

    async def clawback(
        self,
        original_commission_id: UUID,
        *,
        # CATA-5: actor is team_members.id (VARCHAR string ID)
        actor: str,
        reason: str,
        amount_idr: Decimal | None = None,
    ) -> UUID:
        """Issue a clawback against an approved or paid commission.

        Inserts a new 'clawback' entry_type row with negative amounts and
        status 'clawback_pending' (or 'waived' if the auto-writeoff threshold
        is configured and the amount is below it).

        Idempotency: NOT idempotent — each call inserts a new row. This is
        intentional: an operator may legitimately issue multiple partial
        clawbacks against the same original commission. The idempotency_key
        includes now().isoformat() to prevent accidental de-dup.

        Cumulative limit: the clawbacks of one commission (pending or already
        offset, not waived) add up to at most its net. The original row is
        locked FOR UPDATE inside one transaction, the existing total is read,
        and a call that would push the total over the net is refused, so a
        double submit or two concurrent callers cannot recover more than the
        commission paid.

        Args:
            original_commission_id: The approved|paid commission to claw back.
            actor: The user UUID performing the operation.
            reason: Free-text justification (stored in clawback_reason).
            amount_idr: Override the clawback magnitude (positive IDR amount).
                        Defaults to the full net_amount_idr of the original.

        Returns:
            UUID of the newly created clawback row.
        """
        async with self.conn.transaction():
            return await self._clawback_locked(
                original_commission_id, reason=reason, amount_idr=amount_idr
            )

    async def _clawback_locked(
        self,
        original_commission_id: UUID,
        *,
        reason: str,
        amount_idr: Decimal | None,
    ) -> UUID:
        """Body of clawback(); runs inside its transaction, with the original row locked."""
        orig = await self.repo.get_commission_for_update(original_commission_id)
        if orig is None:
            raise ValueError(f"Commission not found: {original_commission_id}")
        if orig.status not in ("approved", "paid"):
            raise ValueError(
                f"Clawback only valid for approved|paid commissions, got status {orig.status!r}"
            )

        # The amount is judged as the ledger will store it: NUMERIC(16,2), rounded
        # half away from zero. It is computed in a context built for this call, so
        # the caller's decimal context can neither change the result nor turn a
        # refusal into an arithmetic error. Each clawback is at most the net, and
        # the running total of the commission's clawbacks is held to the net below.
        net = orig.net_amount_idr
        refusal = (
            f"clawback amount must be greater than 0 and at most the commission net amount ({net})"
        )
        if not net.is_finite() or net <= 0:
            raise ValueError(refusal)
        requested = amount_idr if amount_idr is not None else net
        ctx = Context(prec=28, rounding=ROUND_HALF_UP, traps=[InvalidOperation])
        try:
            magnitude = Decimal(str(requested)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP, context=ctx
            )
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError(refusal) from None
        if not magnitude.is_finite() or magnitude <= 0 or magnitude > net:
            raise ValueError(refusal)
        # The lock-then-sum is only snapshot-safe under READ COMMITTED: under a stricter
        # level the sum would read the snapshot taken before the lock wait. Caller misuse.
        isolation = await self.repo.transaction_isolation()
        if isolation != "read committed":
            raise RuntimeError(f"clawback requires a READ COMMITTED transaction, got {isolation!r}")
        already = await self.repo.sum_active_clawbacks(orig.id)
        if ctx.add(already, magnitude) > net:
            raise ValueError(
                f"clawback would exceed the commission net amount ({net}): "
                f"{already} already clawed back, at most {ctx.subtract(net, already)} remains"
            )
        gross_neg = magnitude.copy_negate()
        net_neg = magnitude.copy_negate()

        # Auto-writeoff: if the magnitude is below the threshold (and threshold > 0),
        # insert directly as 'waived' instead of 'clawback_pending'.
        threshold = await self._system_setting_int("partner_clawback_auto_writeoff_idr", 0)
        auto_waive = threshold > 0 and abs(int(magnitude)) < threshold

        status = "waived" if auto_waive else "clawback_pending"

        # Key is NOT idempotent by design — see docstring above.
        key = f"clawback:{original_commission_id}:{datetime.now(timezone.utc).isoformat()}"

        cid = await self.repo.insert_commission(
            partner_id=orig.partner_id,
            entry_type="clawback",
            referral_id=orig.referral_id,
            practice_id=orig.practice_id,
            related_commission_id=orig.id,
            base_amount_idr=orig.base_amount_idr,
            commission_type_snapshot=orig.commission_type_snapshot,
            commission_value_snapshot=orig.commission_value_snapshot,
            assigned_to_snapshot=orig.assigned_to_snapshot,
            gross_amount_idr=gross_neg,
            withholding_category=orig.withholding_category,
            withholding_rate=orig.withholding_rate,
            withholding_amount_idr=Decimal("0"),
            net_amount_idr=net_neg,
            status=status,
            idempotency_key=key,
            clawback_reason=reason,
        )

        if auto_waive:
            logger.info(
                "clawback %s auto-waived (magnitude %s IDR < threshold %s IDR)",
                cid,
                magnitude,
                threshold,
            )
        else:
            logger.info(
                "clawback %s created (clawback_pending, magnitude %s IDR) against original %s",
                cid,
                magnitude,
                original_commission_id,
            )
        return cid

    # ── Waive clawback ──────────────────────────────────────────────────────

    async def waive_clawback(
        self,
        clawback_id: UUID,
        *,
        # CATA-5: actor is team_members.id (VARCHAR string ID)
        actor: str,
        reason: str,
    ) -> None:
        """Manually waive a 'clawback_pending' commission (operator decision)."""
        await self.repo.update_commission_status(clawback_id, "waived", waiver_reason=reason)

    # ── Helpers ─────────────────────────────────────────────────────────────

    async def _require_active_partner_for_update(self, partner_id: UUID) -> asyncpg.Record:
        """Lock the partner row FOR UPDATE and require onboarding_status='active'.

        Must run inside the transition's transaction after the commission row
        lock: SELECT ... FOR UPDATE serializes against deactivate_partner's
        UPDATE partners, so a concurrent deactivation cannot slip between the
        status check and the commission write (owner decision Q7, 2026-12-15).
        Returns the locked row so approve() can read the current tax profile
        without a second query (Q8).
        """
        row = await self.conn.fetchrow(
            "SELECT * FROM partners WHERE id = $1 FOR UPDATE",
            partner_id,
        )
        if row is None or row["onboarding_status"] != "active":
            logger.info(
                "commission transition refused for partner %s: partner_not_active",
                uuid_fact(partner_id),
            )
            raise ValueError(
                "partner_not_active: partner must be active to approve or pay a commission"
            )
        return row

    @staticmethod
    def _compute_gross(base: Decimal, commission_type: str, commission_value: Decimal) -> Decimal:
        """Derive the unrounded gross from the base and commission terms.

        Shared by accrue_from_practice() and approve(): percentage is
        base * value / 100, flat is the fixed IDR value. No rounding happens
        here; gross_amount_idr is rounded to NUMERIC(16,2) only on storage.
        """
        if commission_type == "percentage":
            return base * commission_value / Decimal("100")
        if commission_type == "flat":
            return commission_value
        raise ValueError(f"unknown commission type: {commission_type!r}")

    async def _compute_withholding(
        self, partner: Partner, gross: Decimal
    ) -> tuple[WithholdingCategory, Decimal, Decimal, Decimal]:
        """Derive (category, rate, withholding, net) from the partner's tax profile.

        Shared by accrue_from_practice() and approve() so a 'tbd' row recomputed
        at approval uses the exact accrual derivation and whole-IDR rounding.
        Reads partner.tax_withholding_category and partner.npwp (empty/missing
        NPWP adds the configured surcharge on pph21/pph23).
        """
        has_npwp = bool(partner.npwp and partner.npwp.strip())
        category = partner.tax_withholding_category
        rate = await self._get_withholding_rate(category, has_npwp=has_npwp)
        # Withholding is quantized to whole IDR (no fractional rupiah).
        withholding = (gross * rate / Decimal("100")).quantize(Decimal("1"))
        net = gross - withholding
        return category, rate, withholding, net

    async def _system_setting_int(self, key: str, default: int) -> int:
        """Read an integer value from the system_settings table.

        Returns `default` if the key is absent or the value cannot be
        coerced to int (e.g. empty string, garbage data).
        """
        row = await self.conn.fetchrow("SELECT value FROM system_settings WHERE key = $1", key)
        try:
            return int(row["value"]) if row else default
        except (ValueError, TypeError):
            return default

    async def _system_setting_decimal(self, key: str, default: Decimal) -> Decimal:
        """Read a Decimal value from the system_settings table.

        Returns `default` if the key is absent or the value cannot be
        coerced to Decimal (e.g. empty string, garbage data).
        """
        row = await self.conn.fetchrow("SELECT value FROM system_settings WHERE key = $1", key)
        try:
            return Decimal(row["value"]) if row else default
        except (ValueError, TypeError):
            logger.warning(
                "system_settings key %r has unparseable value — using default %s",
                key,
                default,
            )
            return default

    async def _get_withholding_rate(
        self,
        category: str,
        *,
        has_npwp: bool,
    ) -> Decimal:
        """Resolve withholding rate for a commission accrual.

        CRIT-7: Rates are read from system_settings at accrual time so they
        can be adjusted without a code deploy (Asya changes the row, next
        accrual picks it up).

        Rules:
        - exempt: always 0 regardless of NPWP.
        - tbd: always 0 (recomputed from the partner's current profile at approve()).
        - pph21 / pph23: base rate from system_settings.
          If the partner does NOT have an NPWP, add a surcharge:
            effective = base + (base * surcharge_percent / 100)
          This matches Indonesia's default PPh surcharge for taxpayers
          without NPWP (PPh 21 Pasal 21 ayat 5a, 20% additional).
        - Unknown categories: log a warning, return 0.
        """
        if category in ("exempt", "tbd"):
            return Decimal("0")

        if category == "pph21":
            base = await self._system_setting_decimal(
                "partner_withholding_rate_pph21", Decimal("2.5")
            )
        elif category == "pph23":
            base = await self._system_setting_decimal(
                "partner_withholding_rate_pph23", Decimal("2.0")
            )
        else:
            logger.warning(
                "CommissionEngine: unknown withholding category %r — using rate 0",
                category,
            )
            return Decimal("0")

        if not has_npwp:
            # Additive percentage-point surcharge (not multiplicative):
            #   effective = base + (base * surcharge_pct / 100)
            # e.g. base=2.5, surcharge=20 → 2.5 + 0.5 = 3.0%
            surcharge_pct = await self._system_setting_decimal(
                "partner_withholding_no_npwp_surcharge", Decimal("20")
            )
            return base + (base * surcharge_pct / Decimal("100"))

        return base
