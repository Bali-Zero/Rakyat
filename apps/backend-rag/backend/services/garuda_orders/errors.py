"""Closed error vocabulary mirroring `products/garuda-voa/contracts/errors.yaml`.

The router maps each of these to its contract-frozen HTTP status/code; this
module never imports FastAPI so `repository.py`/`reconciliation.py` stay
framework-agnostic and independently testable.
"""

from __future__ import annotations


class GarudaOrderError(Exception):
    pass


class ResultNotFound(GarudaOrderError):
    """Malformed, absent, or non-owned source check. -> 404 RESULT_NOT_FOUND."""


class OrderNotReady(GarudaOrderError):
    """Reviewed intake not confirmed. -> 409 ORDER_NOT_READY."""


class OrderNotFound(GarudaOrderError):
    """-> 404 ORDER_NOT_FOUND (non-enumerating)."""


class PersistencePolicyUnavailable(GarudaOrderError):
    """SM-G01/OP-F07: no active GARUDA_ORDER retention policy. -> 503."""


class PriceUnresolvable(GarudaOrderError):
    """G-FRESHNESS-FAIL-CLOSED / pricing.price_for_case returned None. -> 503."""


class PaymentProviderUnavailable(GarudaOrderError):
    """-> 503 PAYMENT_PROVIDER_UNAVAILABLE."""


class ServiceUnavailable(GarudaOrderError):
    """A database or connection fault, never a missing result.
    -> 503 SERVICE_UNAVAILABLE, retryable."""


class InvalidStateTransition(GarudaOrderError):
    """-> 409 INVALID_STATE_TRANSITION."""


class HonouredWithoutPaidPayment(GarudaOrderError):
    """`honoured` was asked for an order that never recorded a `payment.paid`.

    The release job a resolution enqueues is looked up by
    `garuda_practices.source_paid_journal_event_id`, which only ever holds a
    `payment.paid` event id: with no such event there is no practice to release
    and no honest id to release it against. Accepting the resolution anyway
    closed the case and then raised `PracticeNotMinted` on every drain until the
    job exhausted — case shut, customer charged, service never started. What an
    honoured case should MINT for an order that never reached `paid` is a
    product decision; refusing is what the code can do without inventing it."""


class NoOpenLateCase(GarudaOrderError):
    """resolveLateOrder called on an order with no open remediation case. -> 409."""


class CheckoutNotResumable(GarudaOrderError):
    """resumeOrderCheckout: the order's bound provider session is not open
    (paid, expired, unknown status, about to expire) or its adapter cannot
    re-serve a session at all. -> 409 CHECKOUT_NOT_RESUMABLE. A new session
    is never minted in its place."""


__all__ = [
    "CheckoutNotResumable",
    "GarudaOrderError",
    "InvalidStateTransition",
    "NoOpenLateCase",
    "OrderNotFound",
    "OrderNotReady",
    "PaymentProviderUnavailable",
    "PersistencePolicyUnavailable",
    "PriceUnresolvable",
    "ResultNotFound",
    "ServiceUnavailable",
]
