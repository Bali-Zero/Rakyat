"""The quoted amount is the only amount the visitor reviewed."""

from datetime import date
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest

from backend.services.garuda_orders.eligibility_lookup import PostgresEligibilityCheckLookup
from backend.services.garuda_orders.errors import PaymentProviderUnavailable, PriceUnresolvable
from backend.services.garuda_orders.models import Applicant
from backend.services.garuda_orders.repository import GarudaOrderRepository


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "current", "error"),
    [
        ("sandbox", 790_000, PaymentProviderUnavailable),
        (None, 790_000, PaymentProviderUnavailable),
        ("live", 800_000, PriceUnresolvable),
        ("live", 780_000, PriceUnresolvable),
    ],
)
async def test_no_charge_or_order_before_mode_and_price_agree(monkeypatch, mode, current, error):
    pool = MagicMock()
    conn = pool.acquire.return_value.__aenter__.return_value
    conn.transaction = MagicMock()
    conn.fetchrow = AsyncMock(return_value=None)
    monkeypatch.setattr(
        "backend.services.garuda_orders.repository.idempotency.reserve",
        AsyncMock(return_value=Mock(replayed=False, order_id=None)),
    )
    pool.fetchrow = AsyncMock(
        return_value={"case_type": "issuance", "decision": "ACCEPT", "price_idr": 790_000}
    )
    provider = Mock(mode=mode)
    repo = GarudaOrderRepository(
        pool,
        eligibility_lookup=PostgresEligibilityCheckLookup(pool),
        provider=provider,
        provider_name="midtrans",
        environment="PRODUCTION",
    )
    monkeypatch.setattr(repo, "_active_order_policy_available", AsyncMock(return_value=True))
    quoted_day = date(2030, 1, 2)
    monkeypatch.setattr("backend.services.garuda_flow.civil_clock.garuda_today", lambda: quoted_day)
    price_for_case = Mock(return_value=(current, "test"))
    monkeypatch.setattr(
        "backend.services.garuda_orders.repository.pricing.price_for_case", price_for_case
    )
    with pytest.raises(error):
        await repo.create_order_and_checkout(
            result_id="r" * 24,
            applicant=Applicant("Test", "review@example.invalid", "000", "TEST"),
            review_confirmed=True,
            idempotency_key_sha256=b"a" * 32,
            canonical_payload_sha256=b"b" * 32,
        )
    if mode == "live":
        assert price_for_case.call_args.kwargs["today"] == quoted_day
    conn.execute.assert_not_called()
    provider.create_checkout_session.assert_not_called()
