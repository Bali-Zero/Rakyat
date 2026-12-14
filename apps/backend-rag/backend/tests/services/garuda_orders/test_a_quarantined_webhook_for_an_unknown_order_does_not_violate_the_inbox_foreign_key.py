"""An authentic notification for an order we do not have is quarantined, not a 500.

`garuda_payment_inbox.order_id` is a foreign key to `garuda_orders`. The two
route-level quarantine paths (a partial refund/chargeback, and a refund the
authoritative status refuses) wrote the order id of the NOTIFICATION body into
it. For an order that is not ours the insert violated the key: the route
answered 500, the provider retried for ever and nothing was quarantined. A fake
connection cannot prove a foreign key, so the route tests here run against the
real database (the same DSN and fixtures as `test_webhook_router.py`).
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

asyncpg = pytest.importorskip("asyncpg")

from backend.app.routers import garuda_orders_router  # noqa: E402
from backend.services.garuda_orders.repository import GarudaOrderRepository  # noqa: E402
from backend.services.payments.midtrans import (  # noqa: E402
    MidtransFeeConfig,
    MidtransPaymentProvider,
)
from backend.services.payments.port import (  # noqa: E402
    WebhookPartialRefund,
    WebhookUnparseable,
)
from backend.tests.fixtures.prod_shaped_pool import create_prod_shaped_pool  # noqa: E402

_DSN = (
    os.environ.get("GARUDA_L3_TEST_DSN")
    or os.environ.get("INTAKE_TEST_DSN")
    or "postgresql://localhost:5432/nuzantara_test"
)
URL = "/api/visa/voa/webhooks/payment"
_PROVIDER_KEY = "SB-Mid-server-fake-key-for-tests"
KNOWN_ORDER = "ord_known_quarantine_fk_01"
UNKNOWN_ORDER = "ord_unknown_quarantine_fk_1"


@pytest.fixture(autouse=True)
def _the_funnel_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")


@pytest.fixture
async def pool():
    try:
        p = await create_prod_shaped_pool(_DSN, min_size=1, max_size=2)
    except (OSError, asyncpg.PostgresError) as exc:
        if os.environ.get("CI"):
            pytest.fail(f"CI has no reachable Postgres at {_DSN!r}: {exc}.")
        pytest.skip(f"no local Postgres reachable at {_DSN}: {exc}")
        raise AssertionError("unreachable: pytest.skip always raises") from exc
    async with p.acquire() as conn:
        await conn.execute(
            "TRUNCATE garuda_order_outbox, garuda_order_journal, garuda_payment_inbox, "
            "garuda_order_idempotency, garuda_orders CASCADE"
        )
        await conn.execute(
            """
            INSERT INTO garuda_orders (order_id, result_id_ref, case_type, applicant_full_name,
                applicant_email, applicant_phone, applicant_passport_number, price_idr,
                price_catalogue_key, state, provider_session_id, checkout_expires_at)
            VALUES ($1, 'result-quarantine-fk-01', 'issuance', 'Fixture Person',
                    'fixture@example.com', '+10000010', 'P0000001', 790000,
                    'B1 Visa on Arrival (VOA)', 'awaiting_payment', $2, $3)
            """,
            KNOWN_ORDER,
            f"sess-{KNOWN_ORDER}",
            datetime.now(UTC) + timedelta(hours=1),
        )
    yield p
    await p.close()


def _midtrans_handler(status_body: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=status_body)

    return handler


def _client_for(pool, *, status_body: dict | None = None) -> AsyncClient:
    provider = MidtransPaymentProvider(
        server_key=_PROVIDER_KEY,
        fee_config=MidtransFeeConfig(),
        public_base_url="https://example.com",
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(_midtrans_handler(status_body or {}))
        ),
    )
    repository = GarudaOrderRepository(
        pool,
        eligibility_lookup=None,
        provider=provider,
        environment="test",
        provider_name="midtrans",
    )
    app = FastAPI()
    app.include_router(garuda_orders_router.router)
    app.state.garuda_order_repository = repository
    app.state.garuda_payment_provider = provider
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://t")


def _signed(**over) -> bytes:
    body = {
        "order_id": KNOWN_ORDER,
        "transaction_id": "txn-quarantine-fk-1",
        "status_code": "200",
        "gross_amount": "790000.00",
        "transaction_status": "partial_refund",
        "payment_type": "bank_transfer",
        "currency": "IDR",
    }
    body.update(over)
    raw = (
        str(body["order_id"]) + str(body["status_code"]) + str(body["gross_amount"]) + _PROVIDER_KEY
    )
    body["signature_key"] = hashlib.sha512(raw.encode()).hexdigest()
    return json.dumps(body).encode()


async def _inbox(pool) -> list[asyncpg.Record]:
    async with pool.acquire() as conn:
        return await conn.fetch(
            "SELECT outcome, quarantine_reason, order_id, transition_id FROM garuda_payment_inbox"
        )


@pytest.mark.asyncio
async def test_a_partial_refund_of_an_unknown_order_is_quarantined_with_no_order_id(pool):
    async with _client_for(pool) as client:
        resp = await client.post(
            URL,
            content=_signed(order_id=UNKNOWN_ORDER),
            headers={"content-type": "application/json"},
        )
    assert 200 <= resp.status_code < 300
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "quarantined"
    assert rows[0]["order_id"] is None
    assert rows[0]["quarantine_reason"] == "unmatched_session"
    assert rows[0]["transition_id"] == "OP-05"


@pytest.mark.asyncio
async def test_a_partial_refund_of_a_known_order_keeps_its_order_id(pool):
    async with _client_for(pool) as client:
        resp = await client.post(
            URL, content=_signed(), headers={"content-type": "application/json"}
        )
    assert 200 <= resp.status_code < 300
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["order_id"] == KNOWN_ORDER
    assert rows[0]["quarantine_reason"] == "unexpected_state"


@pytest.mark.asyncio
async def test_a_refused_refund_of_an_unknown_order_is_quarantined_with_no_order_id(pool):
    # The notification says `refund`, the authoritative status disagrees: the
    # second route-level quarantine path (verify_refund_event refuses).
    status_body = {"transaction_status": "settlement", "transaction_id": "txn-quarantine-fk-1"}
    async with _client_for(pool, status_body=status_body) as client:
        resp = await client.post(
            URL,
            content=_signed(order_id=UNKNOWN_ORDER, transaction_status="refund"),
            headers={"content-type": "application/json"},
        )
    assert 200 <= resp.status_code < 300
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["order_id"] is None
    assert rows[0]["quarantine_reason"] == "unmatched_session"


@pytest.mark.asyncio
async def test_a_refused_refund_of_a_known_order_keeps_its_order_id(pool):
    status_body = {"transaction_status": "settlement", "transaction_id": "txn-quarantine-fk-1"}
    async with _client_for(pool, status_body=status_body) as client:
        resp = await client.post(
            URL,
            content=_signed(transaction_status="refund"),
            headers={"content-type": "application/json"},
        )
    assert 200 <= resp.status_code < 300
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["order_id"] == KNOWN_ORDER
    assert rows[0]["quarantine_reason"] == "unexpected_state"


@pytest.mark.asyncio
async def test_an_order_id_the_table_cannot_hold_is_quarantined_not_a_driver_error(pool):
    async with _client_for(pool) as client:
        resp = await client.post(
            URL,
            content=_signed(order_id="ord\x00nul"),
            headers={"content-type": "application/json"},
        )
    assert 200 <= resp.status_code < 300
    rows = await _inbox(pool)
    assert len(rows) == 1
    assert rows[0]["order_id"] is None
    assert rows[0]["quarantine_reason"] == "unmatched_session"


def test_the_partial_refund_is_a_typed_exception_with_the_same_message():
    provider = MidtransPaymentProvider(
        server_key=_PROVIDER_KEY,
        fee_config=MidtransFeeConfig(),
        public_base_url="https://example.com",
        client=httpx.AsyncClient(),
    )
    for status in ("partial_refund", "partial_chargeback"):
        with pytest.raises(WebhookPartialRefund, match=status) as caught:
            provider.parse_event(raw_body=_signed(transaction_status=status), headers={})
        assert isinstance(caught.value, WebhookUnparseable)


def test_an_unlisted_status_stays_a_plain_unparseable_body():
    provider = MidtransPaymentProvider(
        server_key=_PROVIDER_KEY,
        fee_config=MidtransFeeConfig(),
        public_base_url="https://example.com",
        client=httpx.AsyncClient(),
    )
    with pytest.raises(WebhookUnparseable) as caught:
        provider.parse_event(
            raw_body=_signed(transaction_status="authorize", status_code="200"), headers={}
        )
    assert not isinstance(caught.value, WebhookPartialRefund)
