"""A database fault in the eligibility lookup is a retryable 503, not RESULT_NOT_FOUND.

`PostgresEligibilityCheckLookup.get_reviewed_check` used to map every
`asyncpg.PostgresError` to None, which `create_order_and_checkout` turns into
`ResultNotFound` and the router into a non-retryable 404. None stays the answer
for malformed, absent and non-owned ids only (ownership privacy).
"""

from __future__ import annotations

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import garuda_orders_router
from backend.services.garuda_orders.eligibility_lookup import PostgresEligibilityCheckLookup
from backend.services.garuda_orders.errors import ResultNotFound, ServiceUnavailable
from backend.services.garuda_orders.models import Applicant
from backend.services.garuda_orders.repository import GarudaOrderRepository

_RESULT_ID = "r" * 24


class _Pool:
    def __init__(self, *, row=None, exc: BaseException | None = None) -> None:
        self._row = row
        self._exc = exc
        self.calls = 0

    async def fetchrow(self, *_args):
        self.calls += 1
        if self._exc is not None:
            raise self._exc
        return self._row


_FAULTS = [
    asyncpg.exceptions.QueryCanceledError("statement timeout"),
    asyncpg.exceptions.UndefinedTableError("relation does not exist"),
    asyncpg.exceptions.UndefinedColumnError("column does not exist"),
    asyncpg.exceptions.InsufficientPrivilegeError("permission denied"),
    asyncpg.exceptions.ConnectionDoesNotExistError("connection lost"),
    asyncpg.InterfaceError("connection is closed"),
    ConnectionResetError("reset"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("fault", _FAULTS, ids=lambda f: type(f).__name__)
async def test_a_database_fault_raises_service_unavailable_not_none(fault):
    lookup = PostgresEligibilityCheckLookup(_Pool(exc=fault))
    with pytest.raises(ServiceUnavailable):
        await lookup.get_reviewed_check(_RESULT_ID)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["", "short", "has space " + "x" * 20, "a\nb" + "x" * 24, None, 7])
async def test_a_malformed_id_is_still_none_without_touching_the_database(bad):
    pool = _Pool(exc=asyncpg.exceptions.QueryCanceledError("must not be reached"))
    assert await PostgresEligibilityCheckLookup(pool).get_reviewed_check(bad) is None
    assert pool.calls == 0


@pytest.mark.asyncio
async def test_an_absent_id_is_still_none():
    assert (
        await PostgresEligibilityCheckLookup(_Pool(row=None)).get_reviewed_check(_RESULT_ID) is None
    )


@pytest.mark.asyncio
async def test_a_database_fault_is_not_result_not_found_through_the_repository():
    repo = GarudaOrderRepository(
        _Pool(),
        eligibility_lookup=PostgresEligibilityCheckLookup(
            _Pool(exc=asyncpg.exceptions.QueryCanceledError("statement timeout"))
        ),
        provider=object(),
        environment="TEST",
    )
    applicant = Applicant(
        full_name="Test Person", email="t@example.test", phone="+620000000", passport_number="X1"
    )
    with pytest.raises(ServiceUnavailable):
        await repo.create_order_and_checkout(
            result_id=_RESULT_ID,
            applicant=applicant,
            review_confirmed=True,
            idempotency_key_sha256=b"k" * 32,
            canonical_payload_sha256=b"p" * 32,
        )
    absent = GarudaOrderRepository(
        _Pool(),
        eligibility_lookup=PostgresEligibilityCheckLookup(_Pool(row=None)),
        provider=object(),
        environment="TEST",
    )
    with pytest.raises(ResultNotFound):
        await absent.create_order_and_checkout(
            result_id=_RESULT_ID,
            applicant=applicant,
            review_confirmed=True,
            idempotency_key_sha256=b"k" * 32,
            canonical_payload_sha256=b"p" * 32,
        )


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")


def _app(lookup_pool: _Pool) -> FastAPI:
    application = FastAPI()
    application.include_router(garuda_orders_router.router)
    application.state.garuda_order_repository = GarudaOrderRepository(
        _Pool(),
        eligibility_lookup=PostgresEligibilityCheckLookup(lookup_pool),
        provider=object(),
        environment="TEST",
    )

    async def _verify(_cookie: str) -> str:
        return _RESULT_ID

    application.state.garuda_magic_session_verifier = _verify
    return application


async def _post(application: FastAPI, result_id: str):
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as c:
        return await c.post(
            "/api/visa/voa/orders",
            cookies={"garuda_session": "synthetic-session"},
            headers={"Idempotency-Key": "idem-synthetic-0123456789"},
            json={
                "result_id": result_id,
                "review_confirmed": True,
                "applicant": {
                    "full_name": "Test Person",
                    "email": "t@example.test",
                    "phone": "+620000000",
                    "passport_number": "X1",
                },
            },
        )


@pytest.mark.asyncio
async def test_router_answers_retryable_503_on_a_database_fault():
    resp = await _post(
        _app(_Pool(exc=asyncpg.exceptions.UndefinedTableError("relation does not exist"))),
        _RESULT_ID,
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "SERVICE_UNAVAILABLE"
    assert resp.json()["retryable"] is True


@pytest.mark.asyncio
async def test_router_still_answers_404_for_absent_and_non_owned_ids():
    absent = await _post(_app(_Pool(row=None)), _RESULT_ID)
    non_owned = await _post(_app(_Pool(row=None)), "o" * 24)
    assert absent.status_code == non_owned.status_code == 404
    assert absent.json() == non_owned.json()
    assert absent.json()["code"] == "RESULT_NOT_FOUND"
    assert absent.json()["retryable"] is False
