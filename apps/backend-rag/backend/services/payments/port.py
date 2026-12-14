"""Provider-agnostic payment port — owner decision 1, re-ruled 2026-11-11.

`garuda_orders/repository.py` depends on this Protocol, never on a concrete
provider. The port expresses one shape: a small ticket (<= ~Rp 3jt), the
provider fee ABSORBED into the one all-inclusive `price_idr` — the fee is
never a second line, never returned to the caller, and never persisted as
a separate figure (SM-G04 /
`test_the_price_is_one_field_and_never_a_computation`).

Owner decision 1 (2026-08-25) scoped this to tier (a) card-only and put
VA (tier (c)) out of scope. Zero's 2026-11-11 re-ruling supersedes that
scope: VA and QRIS are now first-class methods alongside cards (served
by the Midtrans adapter; Xendit remains wired for cards). Tier (b)
(deposit+wire) stays out of scope. See
`research/payments/2026-11-11-midtrans-adapter-spec.md` and
`products/garuda-voa/DECISIONS.md`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from backend.services.payments.terminal_taxonomy import MappedFailure


@dataclass(frozen=True, slots=True)
class CheckoutSession:
    provider_session_id: str
    checkout_url: str
    expires_at: object  # datetime, kept loosely typed to avoid an import cycle in the Protocol


@dataclass(frozen=True, slots=True)
class CheckoutSessionStatus:
    """What the provider says, at request time, about an order's bound session.

    Optional adapter capability `resume_checkout_session(provider_session_id=)`,
    read by `GarudaOrderRepository.resume_checkout`. `checkout_url` is set only
    when `is_open`, is handed straight to the customer's browser and is never
    persisted or logged (the #455 boundary). An adapter without the method
    cannot re-serve a session, and the tracker's "Pay now" is refused for it.
    """

    is_open: bool
    checkout_url: str | None = None
    provider_status: str | None = None


@dataclass(frozen=True, slots=True)
class NormalizedPaidEvent:
    provider_event_id: str
    provider_charge_id: str
    provider_session_id: str
    amount_idr: int
    currency: str


@dataclass(frozen=True, slots=True)
class NormalizedFailureEvent:
    provider_event_id: str
    provider_session_id: str
    failure: MappedFailure
    # True when the provider reports a refused ATTEMPT while the checkout
    # session itself stays payable (Midtrans `deny`: the buyer may retry
    # with another card inside the same Snap session). The repository then
    # keeps the order `awaiting_payment` until the recorded checkout
    # window is over. Default False: every other failure is terminal.
    attempt_only_while_checkout_open: bool = False


@dataclass(frozen=True, slots=True)
class NormalizedRefundEvent:
    provider_event_id: str
    provider_refund_id: str
    provider_charge_id: str
    provider_session_id: str


@dataclass(frozen=True, slots=True)
class ChargeConfirmation:
    """What OP-04 reconciliation learned from the PROVIDER about one session.

    `confirmed_unpaid` is deliberately not the negation of "paid": it is true
    only when the provider names a status this adapter positively recognises
    as carrying no accepted charge. A status the adapter does not recognise
    yields `False` — OP-04 then declines to expire the order, because an
    unknown status is not evidence of absence and expiring a paid order is
    the one outcome that costs the customer money.

    `provider_charge_id` matters for the same reason it does on the OP-F05
    webhook path: `resolveLateOrder` has nothing to refund without it, so a
    late case opened from reconciliation must carry it too.

    `unpaid_once_checkout_expired`: the provider says no transaction exists for
    this session; the caller may treat it as unpaid only once the order's
    recorded checkout expiry has passed by its own clock.
    """

    confirmed_unpaid: bool
    provider_charge_id: str | None = None
    provider_status: str | None = None
    unpaid_once_checkout_expired: bool = False


class WebhookSignatureInvalid(Exception):
    """Raised by `verify_signature` — maps to OP-F02 (reject before inbox)."""


class WebhookIgnorable(Exception):
    """A verified notification that asks for no transition.

    Distinct from `WebhookUnparseable`: the signature verified and the
    body is fully understood — there is simply nothing to do (e.g.
    Midtrans `pending`, emitted when a checkout page is created).
    The route answers 200 for it, because providers retry non-2xx
    responses and a retry storm on every checkout's first
    notification would be a defect we designed, not one we found.
    """


class WebhookUnparseable(Exception):
    """Raised by `parse_event` for a signed body this adapter cannot read.

    Distinct from `WebhookSignatureInvalid`: the signature is valid (so the
    event IS ours), but the body shape is not one this adapter's contract
    version understands. Maps to a 422, never a silent drop.
    """


class WebhookPartialRefund(WebhookUnparseable):
    """A signed notification for a PARTIAL refund or chargeback.

    Still a `WebhookUnparseable` (callers that catch the base keep working
    and the message is unchanged), but typed so the route can tell this
    staff case apart without reading the exception text.
    """


class RefundFailed(Exception):
    """Raised by `refund` when the provider could not place the refund.

    The caller (resolveLateOrder) MUST propagate this as a failure and MUST
    NOT record a resolution — per DECISIONS.md/contract: "a refund that
    cannot be placed must fail loudly rather than record a resolution that
    did not happen".
    """


class PaymentProvider(Protocol):
    """Sandbox-only for this build (ASSEMBLY-LINE G5 gauntlet, MANDATE §6).

    No method here ever accepts or returns a live secret key, a raw card
    number, or a fee as a customer-facing figure. `fee_config_is_a_parameter`
    (DECISIONS.md owner decision 1) lives entirely inside the concrete
    adapter's construction — this Protocol never sees it, because the fee
    never crosses the port boundary as data.
    """

    async def create_checkout_session(
        self,
        *,
        order_id: str,
        price_idr: int,
        idempotency_key: str,
    ) -> CheckoutSession:
        """OP-01. `price_idr` is the ONE all-inclusive figure; the fee the
        provider charges Bali Zero is absorbed and never appears here."""
        ...

    def verify_signature(self, *, raw_body: bytes, headers: dict[str, str]) -> None:
        """Raises `WebhookSignatureInvalid` on any failure. Never returns a
        bool — a Protocol that could be misread as "verified=False, continue
        anyway" is exactly the OP-F02 mistake this signature forbids by
        construction."""
        ...

    def parse_event(
        self, *, raw_body: bytes, headers: dict[str, str]
    ) -> NormalizedPaidEvent | NormalizedFailureEvent | NormalizedRefundEvent:
        """Only called after `verify_signature` succeeds. Raises
        `WebhookUnparseable` for a signed body this adapter cannot map,
        and `WebhookIgnorable` for a verified body that asks for no
        transition (the route answers 200 for those)."""
        ...

    async def confirm_no_successful_charge(self, *, provider_session_id: str) -> ChargeConfirmation:
        """OP-04 reconciliation: `confirmed_unpaid` is true only when the
        provider itself confirms no accepted charge exists for this session.
        Never inferred from our own clock alone — STATE-MACHINE.md OP-04
        requires "reconciliation confirms no accepted payment", not just
        "time passed".

        An implementation MUST answer from a positive allow-list of statuses
        it recognises as unpaid, never from `status != "PAID"`: the provider
        owns that vocabulary and can extend it, and the failure mode of the
        negated form is to expire an order the customer really paid.
        """
        ...

    async def refund(self, *, provider_charge_id: str, idempotency_key: str) -> str:
        """Places a full refund. Returns the provider's refund id. Raises
        `RefundFailed` rather than returning a falsy value — a refund that
        cannot be placed must fail loudly (resolveLateOrder contract)."""
        ...


__all__ = [
    "ChargeConfirmation",
    "CheckoutSession",
    "CheckoutSessionStatus",
    "NormalizedFailureEvent",
    "NormalizedPaidEvent",
    "NormalizedRefundEvent",
    "PaymentProvider",
    "RefundFailed",
    "WebhookIgnorable",
    "WebhookSignatureInvalid",
    "WebhookUnparseable",
]
