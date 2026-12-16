"""GARUDA VOA order/payment repository — STATE-MACHINE.md order half.

Every write here follows SM-G07: compare-and-set against the source state,
append an immutable journal event, and enqueue outbox work, ALL inside one
transaction. `garuda_orders`'s own trigger (`guard_garuda_order_state_
transition`) is defense-in-depth behind the CAS `WHERE state = $expected`,
not a substitute for it — the CAS is what makes a concurrent duplicate
webhook see 0 rows updated instead of racing the trigger.

One deliberate cross-lane call (team-lead directive, 2026-08-25, gate on
PR #4928): `handle_paid_event`'s `awaiting_payment -> paid` branch calls
L4's `garuda_portal.practice.mint_received_practice` directly, inside THIS
transaction, right after appending `payment.paid`/OP-02. Measured
reachability before this fix: the only production call site that ever
inserted a `garuda_practices` row was the customer's own GET (lazy-on-
read) — a paid order the customer never looked at again left Bali Zero
holding the money with no work item ever recorded, and the synthetic
probe cannot catch it (it always opens the tracker, same as a curious
customer). Minting PR-01 inside OP-02's own transaction — rather than via
the `practice_release` outbox job this branch also still enqueues, which
NO production code consumes for any job_type — means the whole payment
event is atomic with its resulting practice: if the practice INSERT ever
fails, `garuda_orders` never reaches `paid` and `garuda_payment_inbox`'s
dedup row never commits either, so the provider's webhook retry gets a
clean second attempt instead of a half-completed payment. The customer-
facing lazy-on-read path (`PracticeRepository._create_received_practice`)
is UNCHANGED and stays live as an idempotent safety net for any order
paid before this fix landed — both paths mint through the same
`mint_received_practice`, guarded by the same `source_paid_journal_
event_id` UNIQUE constraint (migration 287), so neither path can ever
double-create.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

import asyncpg

from backend.services.garuda_flow import civil_clock, pricing
from backend.services.garuda_orders import idempotency, journal
from backend.services.garuda_orders.errors import (
    CheckoutNotResumable,
    HonouredWithoutPaidPayment,
    InvalidStateTransition,
    NoOpenLateCase,
    OrderNotFound,
    OrderNotReady,
    PaymentProviderUnavailable,
    PersistencePolicyUnavailable,
    PriceUnresolvable,
    ResultNotFound,
)
from backend.services.garuda_orders.models import Applicant
from backend.services.garuda_orders.ports import EligibilityCheckLookup
from backend.services.garuda_orders.state_machine import OrderState
from backend.services.garuda_portal.practice import mint_received_practice
from backend.services.payments.port import (
    NormalizedFailureEvent,
    NormalizedPaidEvent,
    NormalizedRefundEvent,
    PaymentProvider,
    RefundFailed,
)

logger = logging.getLogger(__name__)

# The form `garuda_orders.order_id` accepts (migration 284 CHECK).
_ORDER_ID_FORM = re.compile(r"[A-Za-z0-9_-]{16,128}")


@dataclass(frozen=True, slots=True)
class ExpiryOutcome:
    """What one OP-04 sweep candidate turned out to be.

    Three outcomes, mutually exclusive, because the caller COUNTS them and a
    counter that merges two of them lies in the log: the order was expired,
    or an OP-F08 late case was opened on it, or the webhook won the race
    while we were asking. Before this existed `expire_if_unpaid` returned a
    bare bool and reconciliation counted every False as "left for the
    webhook" -- including the orders it had just PAGED about, for which the
    whole point is that no webhook is coming.
    """

    expired: bool
    late_case_opened: bool


_CHECKOUT_TTL_MINUTES = 60

# Grace after `checkout_expires_at` before a provider "no transaction exists" answer
# (Snap 404) may expire an order: absorbs clock skew between this database and Midtrans.
_PROVIDER_NOT_FOUND_GRACE_MINUTES = 5


async def _quarantine(
    conn: asyncpg.Connection,
    *,
    provider_event_id: str,
    reason: str,
    order_id: str | None = None,
    provider_name: str = "xendit",
) -> None:
    """Refuse an authentic provider callback, ON THE RECORD and with the cause.

    A quarantined row is not an error we swallowed — it is a signature-valid
    callback we DELIBERATELY declined to act on, because it could not be tied
    to exactly one order or it claimed a payment for the wrong amount. Money
    moved on the provider's side and we did not move our own state to match.
    That is a page, not a metric: `payment_inbox_watch.count_quarantined`
    reads these rows and `quarantine_alarm.QuarantineAlarm` turns them into
    one, wired into the GARUDA scheduler in `main_api.py`.

    `reason` is one of migration 298's four CHECK-enforced values. It is
    recorded HERE, where the branch that made the decision knows it for
    certain, rather than re-derived later by a reader that would have to
    guess between three causes this table used to collapse into one.

    `order_id` is left NULL for the two callers that genuinely have no order
    row (`unmatched_session`) and passed through for the three that already
    hold one when they decide to quarantine (`amount_mismatch`,
    `session_not_bound`, `unexpected_state`) — those callers had the row in
    hand and quarantined anyway, so withholding the id here was never a
    safety property, only a gap (L1606).

    Five call sites shared this UPDATE verbatim before the reason existed;
    they call this instead so the vocabulary has exactly one home.
    """

    await conn.execute(
        """
        UPDATE garuda_payment_inbox
           SET outcome = 'quarantined',
               quarantine_reason = $2,
               order_id = $3,
               processed_at = statement_timestamp()
         WHERE provider = $4 AND provider_event_id = $1
        """,
        provider_event_id,
        reason,
        order_id,
        provider_name,
    )


async def _open_late_case(
    conn: asyncpg.Connection, *, order_id: str, charge_id: str | None
) -> None:
    """Open a remediation case on an order — CLEARING whatever the previous
    case left behind.

    Migration 284's CHECK admits (open TRUE, resolution NULL) and
    (open FALSE, resolution NOT NULL), never (open TRUE, resolution NOT
    NULL): `late_case_resolution` describes the case the order carries NOW,
    and the history lives in the journal, where `order.late_resolved` and
    OP-02's `honoured` close are permanent. So an order whose case was closed
    and which now earns a SECOND one must start it with an empty resolution,
    or the UPDATE is a `check_violation` that aborts the whole webhook
    transaction — the payment inbox row never commits and the provider
    retries into the same wall.

    That second case stopped being hypothetical when a refunded OP-F08 case
    started leaving `awaiting_payment` for `refunded`: the staff page's first
    instruction is to replay the webhook, the replay lands in OP-F04, and
    OP-F04 opens a case on an order that has just been resolved. MEASURED as
    `CheckViolationError ... garuda_orders_check` before this existed. OP-F05
    and OP-08 carry the same write, reachable the same way from an
    OP-F08 case that OP-02 closed as `honoured`, so all three call here.

    `late_case_open = FALSE` in the predicate keeps the write idempotent: a
    case already open is never re-opened, and its charge id is never
    overwritten by a later event.

    `charge_id` is written UNCONDITIONALLY, NULL included, and that is the
    money-safety half of this helper. OP-08 is the one caller that has no
    charge id to give: the duplicate's id lives in the journal `detail`, and
    the column names what `resolve_late_order` would refund. Leaving the
    previous case's id in place (a `COALESCE`, which is what this function
    did for one commit) means an OP-08 case opened after an OP-F08 case that
    OP-02 closed as `honoured` carries the customer's LIVE payment — the
    charge that bought the service — and a staff refund through
    `resolveLateOrder` gives back the RIGHT money for the wrong reason.
    Measured by a gate probe: `REFUND CALLS = ['ch-LEGIT']` while the
    duplicate was `ch-DUPLICATE`. With NULL the refund raises
    `RefundFailed -> PaymentProviderUnavailable` instead: a 503 a human sees,
    not a silent wrong refund. Failing loudly is the correct default while
    the product question underneath — what OP-08's closure SHOULD be — stays
    open in the ledger.
    """

    await conn.execute(
        """
        UPDATE garuda_orders
           SET late_case_open = TRUE,
               late_case_charge_id = $2,
               late_case_resolution = NULL,
               late_case_staff_reference = NULL
         WHERE order_id = $1 AND late_case_open = FALSE
        """,
        order_id,
        charge_id,
    )


def _is_provider_checkout_url(url: str | None, hosts: frozenset[str]) -> bool:
    """`https:` on one of the adapter's own checkout hosts, nothing else —
    no userinfo, no explicit port (the server-side twin of the tracker's
    `isProviderCheckoutUrl`)."""

    if not url:
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "https"
        and port is None
        and "@" not in parts.netloc
        and (parts.hostname or "") in hosts
    )


class GarudaOrderRepository:
    def __init__(
        self,
        pool: asyncpg.Pool,
        *,
        eligibility_lookup: EligibilityCheckLookup,
        provider: PaymentProvider,
        environment: str,
        provider_name: str = "xendit",
        providers: dict[str, PaymentProvider] | None = None,
    ) -> None:
        self._pool = pool
        self._lookup = eligibility_lookup
        self._provider = provider
        self._environment = environment
        # Per-order provider identity (spec §3.3): checkout creation
        # uses the SELECTED provider; status/refund/inbox writes for
        # an existing order use THAT ORDER's provider, so flipping
        # the selector never strands in-flight orders on the wrong
        # adapter. Registry defaults to the selected provider alone.
        self._provider_name = provider_name
        self._providers: dict[str, PaymentProvider] = providers or {provider_name: provider}

    def provider_for(self, name: str | None) -> PaymentProvider:
        if name:
            if name in self._providers:
                return self._providers[name]
            # An order that NAMES a provider we cannot serve must
            # fail closed: asking the selected (wrong) vendor would
            # manufacture a false unpaid/refund answer (gate finding).
            raise PaymentProviderUnavailable(
                f"order names provider {name!r}, which is not wired in this process"
            )
        return self._provider

    async def record_quarantined_webhook(
        self,
        *,
        provider_name: str,
        provider_event_id: str,
        canonical_payload_sha256: bytes,
        order_id: str | None,
        reason: str,
        transition_id: str = "OP-02",
    ) -> None:
        """Write an authentic-but-refused webhook into the inbox as
        quarantined, so the existing quarantine alarm can see it.

        The handler-level quarantine UPDATEs assume an inbox row
        already exists; a route-level refusal (authoritative-status
        disagreement, partial refund) happens BEFORE any handler
        runs, so without this insert the refusal would exist only
        as a 422 in a log — invisible to `count_quarantined`.

        IDENTITY: the stored provider_event_id is `q:<sha256 of the
        refused body>`, NEVER the event's own identity. The refused
        body can carry an UNSIGNED transaction_id belonging to a
        different order; storing its derived Paid identity would
        poison that order's dedupe key and swallow its authentic
        callback as a duplicate (gate round 4). Quarantine rows
        live in their own namespace by construction.
        """
        # ORDER ID: `order_id` here comes from a refused body, so it may name
        # an order we do not have. `garuda_payment_inbox.order_id` is a FOREIGN
        # KEY: storing an unknown id would raise, the route would answer 500 and
        # the provider would retry a bounded number of times with nothing
        # quarantined. The id is
        # stored only when it names an existing order (same statement, so no
        # check-then-write window); otherwise the column stays NULL and the
        # reason is `unmatched_session` -- the vocabulary's "no garuda_orders
        # row carries this" (migration 298). A value that is not in the form
        # the orders table accepts is never sent to the driver.
        lookup_id = (
            order_id if isinstance(order_id, str) and _ORDER_ID_FORM.fullmatch(order_id) else None
        )
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO garuda_payment_inbox
                    (provider, provider_event_id, canonical_payload_sha256,
                     transition_id, outcome, quarantine_reason, order_id, processed_at)
                SELECT $1, $2, $3, $6, 'quarantined',
                       CASE WHEN o.order_id IS NULL THEN 'unmatched_session' ELSE $4::text END,
                       o.order_id, statement_timestamp()
                  FROM (SELECT 1) AS one
                  LEFT JOIN garuda_orders o ON o.order_id = $5::text
                ON CONFLICT (provider, provider_event_id) DO NOTHING
                """,
                provider_name,
                f"q:{canonical_payload_sha256.hex()}",
                canonical_payload_sha256,
                reason,
                lookup_id,
                transition_id,
            )

    async def provider_name_for_order(self, order_id: str) -> str | None:
        async with self._pool.acquire() as conn:
            return await conn.fetchval(
                "SELECT provider FROM garuda_orders WHERE order_id = $1", order_id
            )

    # ---- OP-00 + OP-01: createOrderFromCheck ---------------------------

    def _require_checkout_provider(self, provider: PaymentProvider) -> None:
        # A deployment may still have a sandbox adapter for reconciliation.
        # Reading an existing order is safe. Invoking checkout is not.
        if self._environment == "PRODUCTION" and getattr(provider, "mode", None) != "live":
            raise PaymentProviderUnavailable("online checkout unavailable")

    async def create_order_and_checkout(
        self,
        *,
        result_id: str,
        applicant: Applicant,
        review_confirmed: bool,
        idempotency_key_sha256: bytes,
        canonical_payload_sha256: bytes,
    ) -> tuple[dict[str, Any], bool]:
        """Returns (OrderCheckout-shaped body, replayed)."""

        if not review_confirmed:
            raise OrderNotReady("review_confirmed must be true")

        check = await self._lookup.get_reviewed_check(result_id)
        if check is None:
            raise ResultNotFound(result_id)
        if not check.review_confirmed:
            raise OrderNotReady(result_id)

        if not await self._active_order_policy_available():
            raise PersistencePolicyUnavailable("no active GARUDA_ORDER retention policy")

        # The reservation, price check and binding commit together. A refused
        # quote leaves the key free for a corrected request. All provider I/O
        # stays outside this transaction.
        async with self._pool.acquire() as conn, conn.transaction():
            outcome = await idempotency.reserve(
                conn,
                key_sha256=idempotency_key_sha256,
                payload_sha256=canonical_payload_sha256,
            )
            if outcome.replayed:
                assert outcome.response_body is not None
                # A pre-upgrade replay can contain a provider capability or
                # the old pending-resume scheme. Return the tracker response.
                return {**outcome.response_body, "checkout_url": None}, True

            order_id = outcome.order_id
            if order_id is None:
                # CORRECTED (refuter finding): a customer who reloads and
                # issues a FRESH Idempotency-Key against a still-live
                # `result_id_ref` used to hit `INSERT INTO garuda_orders`
                # head-on into `uq_garuda_orders_result_id_ref_live` with no
                # ON CONFLICT -- a raw asyncpg.UniqueViolationError -> 500 on
                # the self-recovery path of a payment flow. Look up the live
                # order for this check FIRST and bind this (new) key to it
                # instead of inserting a duplicate -- two different
                # Idempotency-Keys are allowed to reference the same order
                # (no uniqueness on garuda_order_idempotency.order_id), and
                # this also means a live `created` order gets a REAL
                # checkout_url below (the CREATED branch calls the provider),
                # while an already `awaiting_payment` order cleanly returns
                # `checkout_url=None` for the tracker redirect.
                existing = await conn.fetchrow(
                    """
                    SELECT order_id FROM garuda_orders
                     WHERE result_id_ref = $1 AND state IN ('created', 'awaiting_payment', 'paid')
                    """,
                    result_id,
                )
                if existing is not None:
                    order_id = existing["order_id"]
                    async with conn.transaction():
                        await idempotency.bind_order_id(
                            conn, key_sha256=idempotency_key_sha256, order_id=order_id
                        )
                else:
                    # CORRECTED (gate finding): the lookup above and this
                    # INSERT are two separate statements, not one atomic
                    # unit -- two concurrent requests with two fresh keys
                    # and no live order can both read `existing=None` and
                    # both attempt the insert. Catch the loser's
                    # UniqueViolationError on `uq_garuda_orders_result_id_
                    # ref_live` and fall back to the same lookup-and-bind
                    # path as the `existing is not None` branch above,
                    # instead of letting the race surface as a 500.
                    self._require_checkout_provider(self._provider)
                    # A new order must match the amount the visitor reviewed.
                    # Replays and existing orders keep their original price.
                    price_idr, price_key = pricing.price_for_case(
                        check.case_type, today=civil_clock.garuda_today()
                    )
                    if price_idr is None or price_key is None or price_idr != check.price_idr:
                        raise PriceUnresolvable(check.case_type.value)
                    candidate_order_id = journal.new_opaque_id("ord")
                    try:
                        async with conn.transaction():
                            await conn.execute(
                                """
                                INSERT INTO garuda_orders
                                    (order_id, result_id_ref, case_type, applicant_full_name,
                                     applicant_email, applicant_phone, applicant_passport_number,
                                     price_idr, price_catalogue_key)
                                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                                """,
                                candidate_order_id,
                                result_id,
                                check.case_type.value,
                                applicant.full_name,
                                applicant.email,
                                applicant.phone,
                                applicant.passport_number,
                                price_idr,
                                price_key,
                            )
                            await journal.append_event(
                                conn,
                                event_name="order.created",
                                aggregate_type="order",
                                aggregate_id=candidate_order_id,
                                transition_id="OP-00",
                                customer_visible=False,
                                idempotency_key_digest=idempotency_key_sha256,
                                canonical_payload_digest=canonical_payload_sha256,
                                detail={"price_idr": price_idr, "price_catalogue_key": price_key},
                            )
                            await idempotency.bind_order_id(
                                conn, key_sha256=idempotency_key_sha256, order_id=candidate_order_id
                            )
                        order_id = candidate_order_id
                    except asyncpg.exceptions.UniqueViolationError:
                        winner = await conn.fetchrow(
                            """
                            SELECT order_id FROM garuda_orders
                             WHERE result_id_ref = $1
                               AND state IN ('created', 'awaiting_payment', 'paid')
                            """,
                            result_id,
                        )
                        if winner is None:  # pragma: no cover - defensive
                            raise
                        order_id = winner["order_id"]
                        async with conn.transaction():
                            await idempotency.bind_order_id(
                                conn, key_sha256=idempotency_key_sha256, order_id=order_id
                            )

            row = await conn.fetchrow(
                "SELECT state, price_idr FROM garuda_orders WHERE order_id = $1",
                order_id,
            )
            if row is not None and row["state"] == OrderState.CREATED.value:
                self._require_checkout_provider(self._provider)
        if row is None:  # pragma: no cover - defensive, cannot happen post-insert
            raise OrderNotFound(order_id)

        # OP-00 is durable before any network I/O. Re-read the reservation
        # and order under one order-scoped lock, including for fresh keys.
        async with self._checkout_turn(order_id) as conn:
            outcome = await idempotency.reserve(
                conn,
                key_sha256=idempotency_key_sha256,
                payload_sha256=canonical_payload_sha256,
            )
            if outcome.replayed:
                assert outcome.response_body is not None
                return {**outcome.response_body, "checkout_url": None}, True

            row = await conn.fetchrow(
                "SELECT state, price_idr FROM garuda_orders WHERE order_id = $1", order_id
            )
            if row is None or outcome.order_id != order_id:
                raise OrderNotFound(order_id)
            final_state = row["state"]
            checkout_url = None
            if final_state == OrderState.CREATED.value:
                self._require_checkout_provider(self._provider)
                # A lost HTTP reply can leave the provider ahead of us. Even
                # a new browser key must retry with the original OP-00 key.
                key = await conn.fetchval(
                    """
                    SELECT idempotency_key_digest FROM garuda_order_journal
                     WHERE aggregate_type='order' AND aggregate_id=$1
                       AND transition_id='OP-00' AND event_name='order.created'
                    """,
                    order_id,
                )
                if not key:
                    raise PaymentProviderUnavailable("checkout identity unavailable")
                try:
                    async with asyncio.timeout(10):
                        checkout = await self._provider.create_checkout_session(
                            order_id=order_id,
                            price_idr=row["price_idr"],
                            idempotency_key=bytes(key).hex(),
                        )
                except Exception as exc:
                    logger.warning("garuda_orders: checkout failed (%s)", type(exc).__name__)
                    raise PaymentProviderUnavailable(order_id) from exc

                updated = await conn.fetchrow(
                    """
                    UPDATE garuda_orders
                       SET state = 'awaiting_payment',
                           provider_session_id = $2,
                           checkout_expires_at = $3,
                           provider = $4
                     WHERE order_id = $1 AND state = 'created'
                     RETURNING order_id
                    """,
                    order_id,
                    checkout.provider_session_id,
                    checkout.expires_at,
                    self._provider_name,
                )
                if updated is not None:
                    event_id = await journal.append_event(
                        conn,
                        event_name="payment.awaiting",
                        aggregate_type="order",
                        aggregate_id=order_id,
                        transition_id="OP-01",
                        customer_visible=True,
                    )
                    await journal.enqueue_outbox(
                        conn,
                        order_id=order_id,
                        journal_event_id=event_id,
                        job_type="checkout_ready_email",
                    )
                    checkout_url = checkout.checkout_url
                    final_state = OrderState.AWAITING_PAYMENT.value
                else:
                    # A competing request advanced the order during the provider call.
                    # Only the saved checkout can supply a link. Resume on the tracker.
                    row = await conn.fetchrow(
                        "SELECT state, price_idr FROM garuda_orders WHERE order_id = $1",
                        order_id,
                    )
                    if row is None:
                        raise OrderNotFound(order_id)
                    checkout_url = None
                    final_state = row["state"]

            response_body = {
                "order_id": order_id,
                "order_state": final_state,
                "price_idr": row["price_idr"],
                "checkout_url": checkout_url,
            }
            # Commit OP-01, its single notice and the capability-free replay
            # together. Only the browser that won the CAS receives the URL.
            await idempotency.complete(
                conn,
                key_sha256=idempotency_key_sha256,
                response_status=201,
                response_body={**response_body, "checkout_url": None},
            )
            return response_body, False

    @asynccontextmanager
    async def _checkout_turn(self, order_id: str) -> AsyncIterator[asyncpg.Connection]:
        """One bounded OP-01 at a time across workers, including under transaction pooling."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 12
        while True:
            async with self._pool.acquire() as conn, conn.transaction():
                # A transaction-scoped advisory lock releases on cancellation
                # or rollback. No order row lock spans the provider request.
                if await conn.fetchval(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended($1, 0))",
                    f"garuda:checkout:{order_id}",
                ):
                    yield conn
                    return
            # A competing request never sleeps on a pool connection.
            if loop.time() >= deadline:
                raise PaymentProviderUnavailable("checkout is still in progress")
            await asyncio.sleep(0.1)

    async def _active_order_policy_available(self) -> bool:
        async with self._pool.acquire() as conn:
            return bool(
                await conn.fetchval(
                    "SELECT public.active_garuda_order_policy_available($1, $2)",
                    self._environment,
                    datetime.now(UTC),
                )
            )

    # ---- resumeOrderCheckout: tracker "Pay now" -------------------------

    async def resume_checkout(self, *, order_id: str, result_id: str) -> str:
        """Return the provider checkout URL of the order's ONE bound session,
        read from the provider at request time.

        Writes nothing: no order, journal, outbox, idempotency or inbox row,
        and the URL is never logged (the #455 boundary — a provider URL is a
        payment capability and lives only in this response). It never mints a
        second session: a closed one is refused with `CheckoutNotResumable`,
        so "at most one payable session per order" holds by construction and
        every webhook for this order still matches `provider_session_id`.

        `result_id` is the magic-session actor; a non-owned order raises
        `OrderNotFound` exactly like an absent one (non-enumerating).
        """

        async with self._pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                SELECT state, provider, provider_session_id
                  FROM garuda_orders
                 WHERE order_id = $1 AND result_id_ref = $2
                """,
                order_id,
                result_id,
            )
        if row is None:
            raise OrderNotFound(order_id)
        if row["state"] != OrderState.AWAITING_PAYMENT.value or not row["provider_session_id"]:
            raise InvalidStateTransition(order_id)

        provider = self.provider_for(row["provider"])
        resume = getattr(provider, "resume_checkout_session", None)
        if resume is None:
            # Midtrans: the Snap URL is not retrievable and an unused token
            # cannot be voided, so it can never be re-served safely.
            raise CheckoutNotResumable(order_id)
        self._require_checkout_provider(provider)
        try:
            status = await resume(provider_session_id=row["provider_session_id"])
        except Exception as exc:  # provider transport/HTTP errors
            logger.warning(
                "garuda_orders: checkout resume lookup failed for %s (%s)",
                order_id,
                type(exc).__name__,
            )
            raise PaymentProviderUnavailable(order_id) from exc
        if not status.is_open:
            raise CheckoutNotResumable(order_id)
        if not _is_provider_checkout_url(
            status.checkout_url, getattr(provider, "checkout_hosts", frozenset())
        ):
            logger.warning(
                "garuda_orders: provider re-served a checkout URL off its allow-list for %s",
                order_id,
            )
            raise PaymentProviderUnavailable(order_id)
        assert status.checkout_url is not None
        return status.checkout_url

    # ---- OP-07: browser return observation ------------------------------

    async def record_browser_return_observation(
        self, *, order_id: str, result_id: str, return_nonce: str
    ) -> None:
        """`result_id` is the caller's session ownership key (the router's
        `_require_magic_session_actor`-derived value) -- both the UPDATE and
        the not-found fallback below filter on `result_id_ref = $3` so an
        order that exists but belongs to a different session's result_id
        raises the SAME `OrderNotFound` a genuinely absent order_id would,
        never a distinguishable status (`OrderNotFound`'s docstring already
        calls this "non-enumerating" -- a caller probing another customer's
        order_id must not learn it exists)."""
        async with self._pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                """
                UPDATE garuda_orders
                   SET browser_observation = 'browser_return_observed', browser_return_nonce = $2
                 WHERE order_id = $1 AND result_id_ref = $3
                   AND browser_return_nonce IS DISTINCT FROM $2
                 RETURNING order_id
                """,
                order_id,
                return_nonce,
                result_id,
            )
            if row is None:
                exists = await conn.fetchval(
                    "SELECT 1 FROM garuda_orders WHERE order_id = $1 AND result_id_ref = $2",
                    order_id,
                    result_id,
                )
                if exists is None:
                    raise OrderNotFound(order_id)
                return  # exact nonce replay — no-op, no second write (OP-07 idempotent)
            # OP-07 deliberately appends NO authoritative journal event and
            # sends no email — it is non-authoritative by contract.

    # ---- OP-02..OP-09, OP-F04, OP-F05, OP-08: webhook reconciliation ----

    async def handle_paid_event(
        self,
        event: NormalizedPaidEvent,
        *,
        canonical_payload_sha256: bytes,
        provider_name: str | None = None,
    ) -> str:
        """Returns the outcome tag for logging/metrics: committed transition id."""
        pname = provider_name or self._provider_name

        async with self._pool.acquire() as conn, conn.transaction():
            inbox_row = await conn.fetchrow(
                """
                INSERT INTO garuda_payment_inbox
                    (provider, provider_event_id, canonical_payload_sha256, transition_id)
                VALUES ($3, $1, $2, 'OP-02')
                ON CONFLICT (provider, provider_event_id) DO NOTHING
                RETURNING id
                """,
                event.provider_event_id,
                canonical_payload_sha256,
                pname,
            )
            if inbox_row is None:
                return "OP-09"  # duplicate delivery — already processed or in flight

            order = await conn.fetchrow(
                "SELECT order_id, state, price_idr, provider_charge_id FROM garuda_orders WHERE provider_session_id = $1 FOR UPDATE",
                event.provider_session_id,
            )
            if order is None:
                await _quarantine(
                    conn,
                    provider_event_id=event.provider_event_id,
                    provider_name=pname,
                    reason="unmatched_session",
                )
                return "OP-F03"  # cannot reconcile to exactly one order

            order_id, state = order["order_id"], order["state"]
            transition_id = "OP-02"

            # CORRECTED (refuter finding): a signed webhook is authentic
            # about WHO paid, never about HOW MUCH -- SM-G09/OP-F03 require
            # "exact reconciliation to the order and amount", and this was
            # missing entirely. A PAID event for the wrong amount/currency
            # must never flip the order to `paid`.
            if state == OrderState.AWAITING_PAYMENT.value and (
                event.amount_idr != order["price_idr"] or event.currency != "IDR"
            ):
                await _quarantine(
                    conn,
                    provider_event_id=event.provider_event_id,
                    provider_name=pname,
                    reason="amount_mismatch",
                    order_id=order_id,
                )
                return "OP-F03"

            if state == OrderState.AWAITING_PAYMENT.value:
                # The OP-F08 late case, if one is open, closes HERE as
                # `honoured` — in the same transaction that admits the
                # payment. Without this the case opened by reconciliation
                # survives the webhook that answers it: the order reads
                # `paid` with a practice minted beside it AND an open,
                # refundable late case, and `resolve_late_order` does not
                # re-check state before calling the provider. A staff member
                # acting on that page would refund a payment that had already
                # bought the service. Found by Codex `gpt-5.6-sol` as the
                # mirror image of the race cured on the OPENING side, and it
                # is the same invariant read backwards: a case must not
                # outlive the question it was asking.
                #
                # `CASE WHEN late_case_open` reads the OLD row (SET
                # expressions always do), so an order that never had a case
                # keeps `late_case_resolution` NULL rather than acquiring a
                # resolution for a case that never existed — migration 284's
                # CHECK admits (open FALSE, resolution NOT NULL) only as the
                # shape of a CLOSED case.
                closed_late_case = await conn.fetchval(
                    """
                    WITH before AS (
                        SELECT order_id, late_case_open
                          FROM garuda_orders
                         WHERE order_id = $1
                    )
                    UPDATE garuda_orders o
                       SET state = 'paid',
                           provider_charge_id = $2,
                           late_case_resolution = CASE
                               WHEN o.late_case_open THEN 'honoured'
                               ELSE o.late_case_resolution
                           END,
                           late_case_open = FALSE
                      FROM before b
                     WHERE o.order_id = b.order_id AND o.state = 'awaiting_payment'
                    RETURNING b.late_case_open
                    """,
                    order_id,
                    event.provider_charge_id,
                )
                if closed_late_case:
                    # Order id only: this line exists so the close is
                    # searchable next to the page that opened it.
                    logger.info(
                        "garuda_orders %s: webhook paid an order with an open late case; "
                        "closed as honoured in the same transaction (OP-F08 -> OP-02)",
                        order_id,
                    )
                event_id = await journal.append_event(
                    conn,
                    event_name="payment.paid",
                    aggregate_type="order",
                    aggregate_id=order_id,
                    transition_id="OP-02",
                    customer_visible=True,
                    detail={"amount_idr": event.amount_idr, "currency": event.currency},
                )
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="payment_paid_email",
                )
                await journal.enqueue_outbox(
                    conn, order_id=order_id, journal_event_id=event_id, job_type="practice_release"
                )
                # The customer's way IN. Enqueued in this same transaction, and
                # deliberately NOT ordered after `practice_release`: the outbox
                # gives no inter-job ordering (SKIP LOCKED claims whatever is
                # free), so `PortalInviteHandler` keys on the practice row and
                # raises until it exists. Ordering enforced by the handler, not
                # by the enqueue sequence — see that class's docstring.
                await journal.enqueue_outbox(
                    conn, order_id=order_id, journal_event_id=event_id, job_type="portal_invite"
                )
                # PR-01, eagerly, in the SAME transaction as the payment.paid
                # event above -- see this module's own docstring for why
                # (team-lead directive: a paid order must never depend on the
                # customer opening their tracker to get a work item).
                await mint_received_practice(
                    conn, order_id=order_id, paid_journal_event_id=event_id
                )
            elif state == OrderState.PAID.value:
                transition_id = "OP-08"
                event_id = await journal.append_event(
                    conn,
                    event_name="payment.duplicate_charge_detected",
                    aggregate_type="order",
                    aggregate_id=order_id,
                    transition_id="OP-08",
                    customer_visible=True,
                    detail={"second_charge_id": event.provider_charge_id},
                )
                await _open_late_case(conn, order_id=order_id, charge_id=None)
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="staff_page_duplicate_charge",
                )
            elif (
                state == OrderState.REFUNDED.value
                and order["provider_charge_id"] is not None
                and event.provider_charge_id == order["provider_charge_id"]
            ):
                # The REFUNDED callback beat this PAID (OP-05 recorded the
                # refunded charge). Same charge: this is the original payment
                # of money already refunded, not new money -- no late case, no
                # page, no journal event; the inbox row commits as OP-09.
                transition_id = "OP-09"
            elif state == OrderState.REFUNDED.value:
                transition_id = "OP-F04"
                # CORRECTED (refuter finding): this branch previously opened
                # NO remediation case at all, so resolveLateOrder could never
                # act on the very orders OP-F04 pages staff about. Also
                # persists the LATE charge id (never `provider_charge_id`,
                # which for a refunded order still names the ORIGINAL,
                # already-refunded charge) so resolveLateOrder refunds the
                # right money.
                await _open_late_case(conn, order_id=order_id, charge_id=event.provider_charge_id)
                event_id = await journal.append_event(
                    conn,
                    event_name="payment.late_paid_after_refund",
                    aggregate_type="order",
                    aggregate_id=order_id,
                    transition_id="OP-F04",
                    customer_visible=False,
                    detail={"charge_id": event.provider_charge_id},
                )
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="staff_page_late_paid_after_refund",
                )
            elif state in (OrderState.FAILED.value, OrderState.EXPIRED.value):
                transition_id = "OP-F05"
                # CORRECTED (refuter finding): `provider_charge_id` is NULL
                # here (a failed/expired order never reached OP-02) — the
                # late charge id must be persisted on the order, not only in
                # journal `detail`, or resolveLateOrder has nothing to refund.
                await _open_late_case(conn, order_id=order_id, charge_id=event.provider_charge_id)
                event_id = await journal.append_event(
                    conn,
                    event_name="payment.late_paid_after_terminal",
                    aggregate_type="order",
                    aggregate_id=order_id,
                    transition_id="OP-F05",
                    customer_visible=False,
                    detail={"charge_id": event.provider_charge_id},
                )
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="staff_page_late_paid_after_terminal",
                )
            else:  # created — a paid event for a session never bound is unreconcilable
                await _quarantine(
                    conn,
                    provider_event_id=event.provider_event_id,
                    provider_name=pname,
                    reason="session_not_bound",
                    order_id=order_id,
                )
                return "OP-F03"

            await conn.execute(
                """
                UPDATE garuda_payment_inbox
                   SET order_id = $2, transition_id = $3, outcome = 'committed', processed_at = statement_timestamp()
                 WHERE provider = $4 AND provider_event_id = $1
                """,
                event.provider_event_id,
                order_id,
                transition_id,
                pname,
            )
            return transition_id

    async def handle_failure_event(
        self,
        event: NormalizedFailureEvent,
        *,
        canonical_payload_sha256: bytes,
        provider_name: str | None = None,
    ) -> str:
        pname = provider_name or self._provider_name
        async with self._pool.acquire() as conn, conn.transaction():
            inbox_row = await conn.fetchrow(
                """
                INSERT INTO garuda_payment_inbox (provider, provider_event_id, canonical_payload_sha256, transition_id)
                VALUES ($3, $1, $2, 'OP-03')
                ON CONFLICT (provider, provider_event_id) DO NOTHING
                RETURNING id
                """,
                event.provider_event_id,
                canonical_payload_sha256,
                pname,
            )
            if inbox_row is None:
                return "OP-09"

            order = await conn.fetchrow(
                "SELECT order_id, state, (checkout_expires_at > statement_timestamp()) AS checkout_open"
                " FROM garuda_orders WHERE provider_session_id = $1 FOR UPDATE",
                event.provider_session_id,
            )
            if order is None or order["state"] != OrderState.AWAITING_PAYMENT.value:
                # Two genuinely different incidents that this branch's single
                # `or` used to record identically: a failure event for a
                # checkout session we have never heard of, and one for an order
                # whose state does not admit it. Different cures, so different
                # recorded reasons.
                await _quarantine(
                    conn,
                    provider_event_id=event.provider_event_id,
                    provider_name=pname,
                    reason="unmatched_session" if order is None else "unexpected_state",
                    order_id=None if order is None else order["order_id"],
                )
                return "OP-F03"

            order_id = order["order_id"]
            if event.attempt_only_while_checkout_open and order["checkout_open"]:
                # A refused attempt (Midtrans `deny`) while the Snap session
                # is still payable: the buyer can retry with another card,
                # and a later settlement must PAY this order, not open an
                # OP-F05 late case on a `failed` one. No state move, no
                # customer e-mail, no page, and NO journal row: the journal
                # vocabulary is closed (DB CHECK) and OP-07 means only the
                # browser observation. The attempt is recorded by the
                # committed inbox row alone, whose transition_id is NULL
                # (it is not a transition). Expiry / cancel / settlement
                # decide the order. Once `checkout_expires_at` has passed a
                # deny is terminal as before.
                await conn.execute(
                    "UPDATE garuda_payment_inbox SET order_id = $2, transition_id = NULL, outcome = 'committed', processed_at = statement_timestamp() WHERE provider = $3 AND provider_event_id = $1",
                    event.provider_event_id,
                    order_id,
                    pname,
                )
                return "ATTEMPT_DECLINED"
            await conn.execute(
                "UPDATE garuda_orders SET state = 'failed' WHERE order_id = $1 AND state = 'awaiting_payment'",
                order_id,
            )
            event_id = await journal.append_event(
                conn,
                event_name="payment.failed",
                aggregate_type="order",
                aggregate_id=order_id,
                transition_id="OP-03",
                customer_visible=True,
                detail={
                    "outcome": event.failure.outcome.value,
                    "customer_action": event.failure.customer_action.value,
                },
            )
            await journal.enqueue_outbox(
                conn,
                order_id=order_id,
                journal_event_id=event_id,
                job_type="payment_failed_email",
                payload={"customer_action": event.failure.customer_action.value},
            )
            if event.failure.should_page:
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="staff_page_payment_failure",
                )
            await conn.execute(
                "UPDATE garuda_payment_inbox SET order_id = $2, outcome = 'committed', processed_at = statement_timestamp() WHERE provider = $3 AND provider_event_id = $1",
                event.provider_event_id,
                order_id,
                pname,
            )
            return "OP-03"

    async def handle_refund_event(
        self,
        event: NormalizedRefundEvent,
        *,
        canonical_payload_sha256: bytes,
        provider_name: str | None = None,
    ) -> str:
        pname = provider_name or self._provider_name
        async with self._pool.acquire() as conn, conn.transaction():
            inbox_row = await conn.fetchrow(
                """
                INSERT INTO garuda_payment_inbox (provider, provider_event_id, canonical_payload_sha256)
                VALUES ($3, $1, $2)
                ON CONFLICT (provider, provider_event_id) DO NOTHING
                RETURNING id
                """,
                event.provider_event_id,
                canonical_payload_sha256,
                pname,
            )
            if inbox_row is None:
                return "OP-09"

            order = await conn.fetchrow(
                "SELECT order_id, state FROM garuda_orders WHERE provider_session_id = $1 FOR UPDATE",
                event.provider_session_id,
            )
            if order is None or order["state"] not in (
                OrderState.AWAITING_PAYMENT.value,
                OrderState.PAID.value,
            ):
                await _quarantine(
                    conn,
                    provider_event_id=event.provider_event_id,
                    provider_name=pname,
                    reason="unmatched_session" if order is None else "unexpected_state",
                    order_id=None if order is None else order["order_id"],
                )
                return "OP-F03"

            order_id, state = order["order_id"], order["state"]
            if state == OrderState.AWAITING_PAYMENT.value:
                transition_id, event_name = "OP-05", "payment.refunded_out_of_order"
            else:
                transition_id, event_name = "OP-06", "payment.refunded"
            await conn.execute(
                "UPDATE garuda_orders SET state = 'refunded', "
                "provider_charge_id = COALESCE(provider_charge_id, $3) "
                "WHERE order_id = $1 AND state = $2",
                order_id,
                state,
                event.provider_charge_id,
            )
            event_id = await journal.append_event(
                conn,
                event_name=event_name,
                aggregate_type="order",
                aggregate_id=order_id,
                transition_id=transition_id,
                customer_visible=True,
                detail={"refund_id": event.provider_refund_id},
            )
            await journal.enqueue_outbox(
                conn, order_id=order_id, journal_event_id=event_id, job_type="refund_email"
            )
            if transition_id == "OP-05":
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=event_id,
                    job_type="staff_page_refund_out_of_order",
                )
            await conn.execute(
                "UPDATE garuda_payment_inbox SET order_id = $2, transition_id = $3, outcome = 'committed', processed_at = statement_timestamp() WHERE provider = $4 AND provider_event_id = $1",
                event.provider_event_id,
                order_id,
                transition_id,
                pname,
            )
            return transition_id

    # ---- OP-04: reconciliation-driven expiry (see reconciliation.py) ---

    async def expire_if_unpaid(
        self,
        *,
        order_id: str,
        provider_session_id: str,
    ) -> ExpiryOutcome:
        confirmation = await self.provider_for(
            await self.provider_name_for_order(order_id)
        ).confirm_no_successful_charge(provider_session_id=provider_session_id)
        # A provider "no transaction exists" answer is unpaid only once the order's own
        # recorded expiry (+ grace) has passed, judged in SQL on the database clock.
        guarded = not confirmation.confirmed_unpaid and confirmation.unpaid_once_checkout_expired
        if not confirmation.confirmed_unpaid and not guarded:
            late_case_opened = await self._open_late_case_from_reconciliation(
                order_id=order_id,
                provider_charge_id=confirmation.provider_charge_id,
                provider_status=confirmation.provider_status,
            )
            return ExpiryOutcome(
                expired=False,
                late_case_opened=late_case_opened,
            )
        async with self._pool.acquire() as conn, conn.transaction():
            window_guard = (
                f" AND checkout_expires_at IS NOT NULL AND checkout_expires_at < statement_timestamp() - interval '{_PROVIDER_NOT_FOUND_GRACE_MINUTES} minutes'"
                if guarded
                else ""
            )
            updated = await conn.fetchrow(
                "UPDATE garuda_orders SET state = 'expired' WHERE order_id = $1 AND state = 'awaiting_payment'"
                + window_guard
                + " RETURNING order_id",
                order_id,
            )
            if updated is None:
                # already moved on (webhook won the race), or still inside
                # window + grace (next sweep asks again) — not an error
                return ExpiryOutcome(expired=False, late_case_opened=False)
            event_id = await journal.append_event(
                conn,
                event_name="payment.expired",
                aggregate_type="order",
                aggregate_id=order_id,
                transition_id="OP-04",
                customer_visible=True,
            )
            await journal.enqueue_outbox(
                conn, order_id=order_id, journal_event_id=event_id, job_type="payment_expired_email"
            )
        return ExpiryOutcome(expired=True, late_case_opened=False)

    async def _open_late_case_from_reconciliation(
        self,
        *,
        order_id: str,
        provider_charge_id: str | None,
        provider_status: str | None,
    ) -> bool:
        """OP-F08 — reconciliation found a charge no webhook ever delivered.

        OP-F04/OP-F05 reach a late case because a signed event arrived LATE.
        This is the case where the event never arrives at all: OP-04 asks the
        provider its own question and the provider answers "there is a
        charge". Before this existed the answer went to a `logger.warning`
        and nowhere else — the order stayed in `awaiting_payment` while the
        provider held the customer's money, and no human was ever told.

        The order KEEPS `awaiting_payment`: only a signed webhook may write
        `paid`, and OP-F01 rejects every other writer, reconciliation
        included. What changes is that the case becomes VISIBLE and
        refundable — `late_case_open` is the field `resolveLateOrder` and the
        staff page already read, and until now nothing ever wrote it from
        this path.

        One alarm per case, never one per scheduler tick: the UPDATE is a
        compare-and-set, and only the tick that actually wins it appends the
        journal event the outbox job hangs off (`UNIQUE(journal_event_id,
        job_type)` does the rest).

        ALL THREE predicates are load-bearing; a cross-family review (Codex
        `gpt-5.6-sol`, read-only) found the first two missing and both were
        reproducible on disk:

        * `state = 'awaiting_payment'` — reconciliation selected this order a
          moment ago, but the real webhook can land in between. Without this
          the tick opens a late case on an order that has meanwhile reached
          `paid`, and `resolve_late_order` does not re-check state before
          refunding: a legitimate, fully reconciled payment becomes
          refundable. SM-G07 already demands every write be a CAS against the
          state it observed; this one was not.
        * `late_case_resolution IS NULL` — after staff close a case as
          `honoured`, the order KEEPS `awaiting_payment` and Xendit keeps
          answering "paid", so the next tick tried to reopen it. Migration
          284's CHECK forbids `(open = TRUE, resolution IS NOT NULL)`, so that
          is not a duplicate page, it is a `check_violation` every tick,
          forever, swallowed by the caller's `except`.
        * `late_case_open = FALSE` — the idempotence this method was written
          for.
        """

        async with self._pool.acquire() as conn, conn.transaction():
            opened = await conn.fetchrow(
                """
                UPDATE garuda_orders
                   SET late_case_open = TRUE, late_case_charge_id = $2
                 WHERE order_id = $1
                   AND state = 'awaiting_payment'
                   AND late_case_open = FALSE
                   AND late_case_resolution IS NULL
                RETURNING order_id
                """,
                order_id,
                provider_charge_id,
            )
            if opened is None:
                return False

            event_id = await journal.append_event(
                conn,
                event_name="payment.charge_detected_without_webhook",
                aggregate_type="order",
                aggregate_id=order_id,
                transition_id="OP-F08",
                customer_visible=False,
                detail={"charge_id": provider_charge_id, "provider_status": provider_status},
            )
            await journal.enqueue_outbox(
                conn,
                order_id=order_id,
                journal_event_id=event_id,
                job_type="staff_page_charge_without_webhook",
            )

        logger.warning(
            "garuda_orders: OP-F08 late case opened for %s — provider status %r reports a charge "
            "and no webhook ever arrived; staff paged",
            order_id,
            provider_status,
        )
        return True

    # ---- resolveLateOrder ------------------------------------------------

    async def resolve_late_order(
        self,
        *,
        order_id: str,
        resolution: str,
        staff_reference: str,
        idempotency_key_sha256: bytes,
        canonical_payload_sha256: bytes,
    ) -> tuple[dict[str, Any], bool]:
        async with self._pool.acquire() as conn:
            outcome = await idempotency.reserve(
                conn, key_sha256=idempotency_key_sha256, payload_sha256=canonical_payload_sha256
            )
            if outcome.replayed:
                assert outcome.response_body is not None
                return outcome.response_body, True

            # CORRECTED (refuter finding): the previous version read the row
            # WITHOUT a lock and closed with an unconditional UPDATE. Two
            # concurrent resolve_late_order calls with two DIFFERENT
            # Idempotency-Keys (two staff members racing the same case)
            # could both pass the `late_case_open` check and both call
            # provider.refund -> a double refund. FOR UPDATE serializes the
            # race at the row, and the closing UPDATE now re-asserts
            # `late_case_open = TRUE` (CAS) rather than writing unconditionally.
            # The lock is deliberately held across the external refund call
            # (a rare staff action, not a hot path) because correctness here
            # matters more than connection-hold time.
            async with conn.transaction():
                row = await conn.fetchrow(
                    "SELECT order_id, state, late_case_open, price_idr, late_case_charge_id, provider "
                    "FROM garuda_orders WHERE order_id = $1 FOR UPDATE",
                    order_id,
                )
                if row is None:
                    raise OrderNotFound(order_id)
                if not row["late_case_open"]:
                    raise NoOpenLateCase(order_id)

                # HONOURING NEEDS A PAYMENT TO HONOUR, and it needs its id.
                # `practice_release` is claimed by
                # `garuda_practices.source_paid_journal_event_id`, which only
                # ever holds a `payment.paid` event id. Enqueuing the job
                # against the RESOLUTION event — what this code used to do —
                # produced a job no practice could ever match: the case closed,
                # `PracticeNotMinted` raised on every drain until the job
                # exhausted, and the customer's service never started. So the
                # paid event is looked up here, before anything is written, and
                # the job is enqueued against IT below; an order that never
                # recorded one cannot be honoured at all, because what to mint
                # in that case is a product decision this code must not invent.
                paid_journal_event_id: str | None = None
                if resolution == "honoured":
                    paid_journal_event_id = await conn.fetchval(
                        """
                        SELECT event_id
                          FROM garuda_order_journal
                         WHERE aggregate_type = 'order'
                           AND aggregate_id = $1
                           AND event_name = 'payment.paid'
                         ORDER BY occurred_at
                         LIMIT 1
                        """,
                        order_id,
                    )
                    if paid_journal_event_id is None:
                        raise HonouredWithoutPaidPayment(order_id)

                if resolution == "refunded_in_full":
                    try:
                        await self.provider_for(row.get("provider")).refund(
                            provider_charge_id=row["late_case_charge_id"],
                            idempotency_key=idempotency_key_sha256.hex(),
                        )
                    except RefundFailed as exc:
                        # Never record a resolution for a refund that did not happen.
                        raise PaymentProviderUnavailable(order_id) from exc

                closed = await conn.fetchrow(
                    """
                    UPDATE garuda_orders
                       SET late_case_open = FALSE, late_case_resolution = $2, late_case_staff_reference = $3
                     WHERE order_id = $1 AND late_case_open = TRUE
                     RETURNING order_id
                    """,
                    order_id,
                    resolution,
                    staff_reference,
                )
                if (
                    closed is None
                ):  # pragma: no cover - defensive, FOR UPDATE above should prevent this
                    raise NoOpenLateCase(order_id)
                event_id = await journal.append_event(
                    conn,
                    event_name="order.late_resolved",
                    aggregate_type="order",
                    aggregate_id=order_id,
                    transition_id="OP-F05",
                    customer_visible=True,
                    detail={"resolution": resolution},
                )
                job_type = (
                    "practice_release"
                    if resolution == "honoured"
                    else "late_refund_confirmation_email"
                )
                # The release is enqueued against the PAYMENT, the email against
                # the RESOLUTION: each job is claimed by the event its reader
                # looks it up by. `enqueue_outbox` is `ON CONFLICT DO NOTHING`
                # over `(journal_event_id, job_type)`, so an order whose OP-02
                # already released this practice gets nothing new here — which
                # is the honest outcome, not a missed one.
                await journal.enqueue_outbox(
                    conn,
                    order_id=order_id,
                    journal_event_id=(
                        paid_journal_event_id if resolution == "honoured" else event_id
                    ),
                    job_type=job_type,
                )

                final_state = row["state"]
                if resolution == "refunded_in_full" and final_state == (
                    OrderState.AWAITING_PAYMENT.value
                ):
                    # THE ORDER MUST LEAVE `awaiting_payment` HERE, and this is
                    # the whole point of the change. Until OP-F08 existed, every
                    # late case sat on an order that had already reached a
                    # terminal state, so a refund could not be followed by
                    # anything. OP-F08 opens a case on a LIVE order — and the
                    # page's own first move is "register the callback URL and
                    # replay the webhook". A fresh Opus gate session measured
                    # what that produces on the pre-cure code: refund, then
                    # replay, and OP-02 welcomes the webhook because the state
                    # it guards on is still `awaiting_payment` -> `paid`,
                    # practice minted, "payment received" emailed, on money we
                    # had just returned (`TRANSITION AFTER REFUND: OP-02 /
                    # PRACTICES: 1`).
                    #
                    # Writing the terminal state the refund actually means
                    # closes it WITHOUT a new guard: `handle_paid_event`'s
                    # OP-F04 branch already knows what a paid webhook for a
                    # refunded order is — keep `refunded`, open a remediation
                    # case carrying the LATE charge id, page staff, never
                    # release the practice. The cure is to let the existing
                    # machinery see the truth, not to add a second rule beside
                    # it.
                    #
                    # OP-05 is `awaiting_payment -> refunded` in this
                    # repository's own state machine (`state_machine.py`), so
                    # no new transition id and no migration: the journal CHECK
                    # already admits it. The event NAME is new because the
                    # existing OP-05 event (`payment.refunded_out_of_order`)
                    # says a refund webhook arrived before its paid event, and
                    # nothing arrived here — staff called the provider.
                    moved = await conn.fetchrow(
                        """
                        UPDATE garuda_orders
                           SET state = 'refunded'
                         WHERE order_id = $1 AND state = 'awaiting_payment'
                        RETURNING order_id
                        """,
                        order_id,
                    )
                    if moved is not None:
                        final_state = OrderState.REFUNDED.value
                        await journal.append_event(
                            conn,
                            event_name="payment.refunded_after_late_case",
                            aggregate_type="order",
                            aggregate_id=order_id,
                            transition_id="OP-05",
                            # NOT customer-visible, and the detail carries no
                            # staff free text. `staff_reference` is a string a
                            # human types into `resolveLateOrder` and the router
                            # checks only its length and that it can
                            # be stored (`garuda_orders_router.py`): no
                            # charset, and a gate probe showed what staff
                            # actually write there — a ticket id followed by a
                            # customer name and phone number. Copying that into
                            # a journal row flagged "may be shown to the
                            # customer" would have made this the first
                            # customer-visible event in the file whose detail is
                            # free text; it stays on the order row, where the
                            # existing writer already put it. The customer's own
                            # notice of this resolution is `order.late_resolved`
                            # and already exists.
                            customer_visible=False,
                            detail={"resolution": resolution},
                        )

            response_body = {
                "order_id": order_id,
                "order_state": final_state,
                "resolution": resolution,
            }
            await idempotency.complete(
                conn,
                key_sha256=idempotency_key_sha256,
                response_status=200,
                response_body=response_body,
            )
        return response_body, False


__all__ = ["ExpiryOutcome", "GarudaOrderRepository"]
