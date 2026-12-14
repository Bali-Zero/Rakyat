"""A refund staff issued on a late case is not a surprise when the provider confirms it.

`resolve_late_order(refunded_in_full)` calls the provider refund on the late charge,
closes the case and (for a live order) moves it to `refunded`. The provider then posts
its own refund notification for that very charge. `handle_refund_event` used to admit
only `awaiting_payment`/`paid`, so the confirmation of a refund WE initiated went to
quarantine as `unexpected_state` (OP-F03) and the quarantine alarm paged staff for it.

The notification is now recognised by entity, not by state: a closed case, resolved
`refunded_in_full`, whose recorded late charge id is the notification's charge id.
Everything else keeps its old outcome (the negatives below), real Postgres throughout.
"""

from __future__ import annotations

import uuid

import pytest

asyncpg = pytest.importorskip("asyncpg")

from backend.services.garuda_orders.idempotency import (  # noqa: E402
    canonical_payload_sha256,
    scoped_key_sha256,
)
from backend.services.payments.port import NormalizedRefundEvent  # noqa: E402
from backend.tests.services.garuda_orders.test_repository_integration import (  # noqa: E402,F401
    _applicant,
    pool,
    repository,
)

_RUN = uuid.uuid4().hex[:10]
LATE_CHARGE = f"charge-late-{_RUN}"
OTHER_CHARGE = f"charge-other-{_RUN}"


async def _order_with_late_case(pool, repository, *, tag: str, state: str) -> tuple[str, str]:
    result_id = f"result-{tag}-{_RUN}"
    body, _ = await repository.create_order_and_checkout(
        result_id=result_id,
        applicant=_applicant(),
        review_confirmed=True,
        idempotency_key_sha256=scoped_key_sha256(
            actor=f"actor-{tag}", operation="createOrderFromCheck", raw_key=f"idem-{tag}-{_RUN}"
        ),
        canonical_payload_sha256=canonical_payload_sha256({"result_id": result_id}),
    )
    order_id = body["order_id"]
    await pool.execute(
        "UPDATE garuda_orders SET state = $2, late_case_open = TRUE, late_case_charge_id = $3 "
        "WHERE order_id = $1",
        order_id,
        state,
        LATE_CHARGE,
    )
    return order_id, f"sess-{order_id}"


async def _resolve(repository, order_id: str, tag: str) -> None:
    await repository.resolve_late_order(
        order_id=order_id,
        resolution="refunded_in_full",
        staff_reference=f"case-{tag}",
        idempotency_key_sha256=scoped_key_sha256(
            actor="staff-8", operation="resolveLateOrder", raw_key=f"resolve-{tag}-{_RUN}"
        ),
        canonical_payload_sha256=canonical_payload_sha256(
            {"order_id": order_id, "resolution": "refunded_in_full"}
        ),
    )


def _refund(
    session: str, *, charge: str = LATE_CHARGE, event: str = "evt-1"
) -> NormalizedRefundEvent:
    return NormalizedRefundEvent(
        provider_event_id=f"{event}-{_RUN}",
        provider_refund_id=f"refund-{event}-{_RUN}",
        provider_charge_id=charge,
        provider_session_id=session,
    )


def _chargeback(session: str, *, charge: str = LATE_CHARGE) -> NormalizedRefundEvent:
    # Shaped the way the Midtrans adapter parses a chargeback notification:
    # same charge id, its own event identity, kind "chargeback".
    return NormalizedRefundEvent(
        provider_event_id=f"{charge}:chargeback:200",
        provider_refund_id=charge,
        provider_charge_id=charge,
        provider_session_id=session,
        kind="chargeback",
    )


async def _handle(repository, event: NormalizedRefundEvent) -> str:
    return await repository.handle_refund_event(
        event, canonical_payload_sha256=canonical_payload_sha256({"e": event.provider_event_id})
    )


async def _counts(pool, order_id: str) -> tuple[int, int]:
    journal = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_journal WHERE aggregate_id = $1", order_id
    )
    outbox = await pool.fetchval(
        "SELECT count(*) FROM garuda_order_outbox WHERE order_id = $1", order_id
    )
    return journal, outbox


async def _inbox(pool) -> list[asyncpg.Record]:
    return await pool.fetch(
        "SELECT outcome, quarantine_reason, order_id, transition_id, processed_at "
        "FROM garuda_payment_inbox"
    )


@pytest.mark.asyncio
async def test_the_confirmation_of_a_refund_staff_issued_on_a_live_order_is_op_09(pool, repository):
    order_id, session = await _order_with_late_case(
        pool, repository, tag="live", state="awaiting_payment"
    )
    await _resolve(repository, order_id, "live")
    assert repository._provider.refund_calls == [LATE_CHARGE]
    before = await _counts(pool, order_id)

    assert await _handle(repository, _refund(session)) == "OP-09"

    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "committed"
    assert rows[0]["transition_id"] == "OP-09"
    assert rows[0]["order_id"] == order_id
    assert rows[0]["quarantine_reason"] is None
    assert rows[0]["processed_at"] is not None
    assert await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id) == (
        "refunded"
    )
    assert await _counts(pool, order_id) == before


@pytest.mark.asyncio
async def test_the_confirmation_on_an_expired_order_is_op_09_and_the_state_stays(pool, repository):
    order_id, session = await _order_with_late_case(pool, repository, tag="exp", state="expired")
    await _resolve(repository, order_id, "exp")
    before = await _counts(pool, order_id)

    assert await _handle(repository, _refund(session)) == "OP-09"

    rows = await _inbox(pool)
    assert [(r["outcome"], r["transition_id"], r["order_id"]) for r in rows] == [
        ("committed", "OP-09", order_id)
    ]
    assert await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id) == (
        "expired"
    )
    assert await _counts(pool, order_id) == before


@pytest.mark.asyncio
async def test_a_redelivery_of_the_same_notification_is_op_09_from_the_inbox_conflict(
    pool, repository
):
    order_id, session = await _order_with_late_case(pool, repository, tag="dup", state="expired")
    await _resolve(repository, order_id, "dup")
    event = _refund(session)
    assert await _handle(repository, event) == "OP-09"
    assert await _handle(repository, event) == "OP-09"
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "committed"


async def _assert_quarantined(pool, order_id: str) -> None:
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "quarantined"
    assert rows[0]["quarantine_reason"] == "unexpected_state"
    assert rows[0]["order_id"] == order_id


@pytest.mark.asyncio
async def test_a_refund_for_a_different_charge_on_the_closed_case_is_still_quarantined(
    pool, repository
):
    order_id, session = await _order_with_late_case(pool, repository, tag="other", state="expired")
    await _resolve(repository, order_id, "other")
    assert await _handle(repository, _refund(session, charge=OTHER_CHARGE)) == "OP-F03"
    await _assert_quarantined(pool, order_id)


@pytest.mark.asyncio
async def test_a_case_resolved_honoured_is_still_quarantined(pool, repository):
    order_id, session = await _order_with_late_case(pool, repository, tag="hon", state="expired")
    await pool.execute(
        "UPDATE garuda_orders SET late_case_open = FALSE, late_case_resolution = 'honoured' "
        "WHERE order_id = $1",
        order_id,
    )
    assert await _handle(repository, _refund(session)) == "OP-F03"
    await _assert_quarantined(pool, order_id)


@pytest.mark.asyncio
async def test_a_case_still_open_is_still_quarantined(pool, repository):
    order_id, session = await _order_with_late_case(pool, repository, tag="open", state="expired")
    assert await _handle(repository, _refund(session)) == "OP-F03"
    await _assert_quarantined(pool, order_id)


@pytest.mark.asyncio
async def test_a_chargeback_on_an_expired_order_with_a_refunded_case_is_still_quarantined(
    pool, repository
):
    order_id, session = await _order_with_late_case(pool, repository, tag="cbexp", state="expired")
    await _resolve(repository, order_id, "cbexp")
    assert await _handle(repository, _chargeback(session)) == "OP-F03"
    await _assert_quarantined(pool, order_id)


@pytest.mark.asyncio
async def test_a_chargeback_on_a_refunded_order_with_a_refunded_case_is_still_quarantined(
    pool, repository
):
    order_id, session = await _order_with_late_case(
        pool, repository, tag="cbref", state="awaiting_payment"
    )
    await _resolve(repository, order_id, "cbref")
    assert await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id) == (
        "refunded"
    )
    assert await _handle(repository, _chargeback(session)) == "OP-F03"
    await _assert_quarantined(pool, order_id)


@pytest.mark.asyncio
async def test_a_refund_on_a_paid_order_with_a_refunded_case_is_op_09_and_the_order_stays_paid(
    pool, repository
):
    # Legacy shape: an order paid by OP-02 after its late case was closed
    # refunded_in_full. No current path produces it (resolve now moves the
    # order to refunded), so the columns are set directly. On main this refund
    # event was OP-06 (paid -> refunded with a refund_email row).
    order_id, session = await _order_with_late_case(
        pool, repository, tag="paid", state="awaiting_payment"
    )
    await pool.execute(
        "UPDATE garuda_orders SET state = 'paid', late_case_open = FALSE, "
        "late_case_resolution = 'refunded_in_full' WHERE order_id = $1",
        order_id,
    )
    before = await _counts(pool, order_id)
    assert await _handle(repository, _refund(session)) == "OP-09"
    rows = await _inbox(pool)
    assert [(r["outcome"], r["transition_id"], r["order_id"]) for r in rows] == [
        ("committed", "OP-09", order_id)
    ]
    assert await pool.fetchval("SELECT state FROM garuda_orders WHERE order_id = $1", order_id) == (
        "paid"
    )
    assert await _counts(pool, order_id) == before


_MIDTRANS_KEY = "SB-Mid-server-" + _RUN


@pytest.mark.asyncio
async def test_a_chargeback_notified_as_refund_is_quarantined_after_the_status_api_verifies_it(
    pool, repository
):
    # End to end through the real Midtrans adapter: the unsigned status was
    # rewritten to "refund", the Status API still says chargeback.
    import json

    import httpx

    from backend.services.payments.midtrans import MidtransFeeConfig, MidtransPaymentProvider

    order_id, session = await _order_with_late_case(pool, repository, tag="fwd", state="expired")
    await _resolve(repository, order_id, "fwd")
    notified = _refund(session)
    assert notified.kind == "refund"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"transaction_status": "chargeback", "transaction_id": LATE_CHARGE}
        )

    adapter = MidtransPaymentProvider(
        server_key=_MIDTRANS_KEY,
        fee_config=MidtransFeeConfig(),
        public_base_url="https://example.com",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    verified = await adapter.verify_refund_event(notified)
    assert verified.kind == "chargeback"
    assert json.dumps(verified.provider_charge_id) == json.dumps(LATE_CHARGE)
    assert await _handle(repository, verified) == "OP-F03"
    await _assert_quarantined(pool, order_id)
