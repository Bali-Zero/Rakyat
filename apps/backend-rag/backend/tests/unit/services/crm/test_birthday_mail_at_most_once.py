"""A birthday greeting reaches a client at most once a day (be-crm-h19, be-crm-h34).

Synthetic data only. Nothing is sent: the HTTP client, Zoho and the pool are fakes.
"""

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from backend.services.crm import birthday_notifier_service as birthday_module

CLIENT = {"id": 900001, "email": "person.one@example.test", "full_name": "Person One"}
_REQUEST = httpx.Request("POST", "https://example.test/send")


def _status_error(code: int) -> httpx.HTTPStatusError:
    return httpx.HTTPStatusError(
        "status", request=_REQUEST, response=httpx.Response(code, request=_REQUEST)
    )


class _RaisingClient:
    def __init__(self, exc: Exception):
        self.exc = exc

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, *args, **kwargs):
        raise self.exc


def _service():
    service = birthday_module.BirthdayNotifierService.__new__(
        birthday_module.BirthdayNotifierService
    )
    service.db_pool = None
    service.email_service = MagicMock()
    service.email_service.send_email = AsyncMock()
    return service


def _raise_on_post(monkeypatch, exc: Exception) -> None:
    monkeypatch.setattr(birthday_module.httpx, "AsyncClient", lambda *a, **k: _RaisingClient(exc))


UNCERTAIN = [
    httpx.ReadTimeout("slow"),
    httpx.RemoteProtocolError("cut"),
    _status_error(502),
    _status_error(504),
    RuntimeError("unknown"),
]
REFUSED_STATUSES = [400, 401, 403, 404, 422]
SURELY_NOT_SENT = [
    httpx.ConnectError("down"),
    httpx.ConnectTimeout("down"),
    httpx.PoolTimeout("busy"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", UNCERTAIN, ids=lambda e: type(e).__name__)
async def test_an_ambiguous_brevo_error_is_not_sent_again_through_zoho(monkeypatch, exc):
    service = _service()
    _raise_on_post(monkeypatch, exc)

    assert await service.send_birthday_email(CLIENT) is False
    service.email_service.send_email.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", SURELY_NOT_SENT, ids=lambda e: type(e).__name__)
async def test_a_brevo_error_before_anything_was_sent_falls_back_to_zoho(monkeypatch, exc):
    service = _service()
    _raise_on_post(monkeypatch, exc)

    assert await service.send_birthday_email(CLIENT) is True
    service.email_service.send_email.assert_awaited_once()


# --- the claim (fake pool) -------------------------------------------------------------


class FakeConn:
    def __init__(self, pool):
        self.pool = pool

    async def fetchval(self, sql, *args):
        assert "birthday_email_sent" in sql and "ON CONFLICT" in sql
        if self.pool.claim_error:
            raise self.pool.claim_error
        self.pool.claims.append(args)
        return self.pool.claim_results.pop(0)

    async def execute(self, sql, *args):
        self.pool.updates.append(args)


class FakePool:
    def __init__(self, claim_results, claim_error=None):
        self.claim_results = list(claim_results)
        self.claim_error = claim_error
        self.claims = []
        self.updates = []

    def acquire(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return FakeConn(pool)

            async def __aexit__(self, *args):
                return None

        return _Ctx()


def _runner(monkeypatch, pool, send_result=True, clients=None):
    service = _service()
    service.db_pool = pool
    service.get_todays_birthdays = AsyncMock(return_value=clients or [dict(CLIENT)])
    service.send_birthday_email = AsyncMock(return_value=send_result)
    monkeypatch.setattr(birthday_module.asyncio, "sleep", AsyncMock())
    return service


@pytest.mark.asyncio
async def test_a_second_run_of_the_day_skips_the_client_and_sends_nothing(monkeypatch):
    pool = FakePool([7, None])
    service = _runner(monkeypatch, pool)

    first = await service.run_birthday_notifications()
    second = await service.run_birthday_notifications()

    assert (first["sent"], first["skipped_already_greeted"]) == (1, 0)
    assert (second["sent"], second["failed"], second["skipped_already_greeted"]) == (0, 0, 1)
    assert service.send_birthday_email.await_count == 1
    assert pool.updates == [(7, "sent")]
    assert pool.claims[0] == (CLIENT["id"], birthday_module._CLAIM_SUBJECT)


@pytest.mark.asyncio
async def test_a_failed_send_is_recorded_as_failed(monkeypatch):
    pool = FakePool([8])
    service = _runner(monkeypatch, pool, send_result=False)

    stats = await service.run_birthday_notifications()

    assert (stats["sent"], stats["failed"]) == (0, 1)
    assert pool.updates == [(8, "failed")]


@pytest.mark.asyncio
async def test_without_a_durable_claim_nothing_is_sent(monkeypatch):
    pool = FakePool([], claim_error=RuntimeError("db down"))
    service = _runner(monkeypatch, pool)

    stats = await service.run_birthday_notifications()

    assert (stats["sent"], stats["failed"], stats["skipped_already_greeted"]) == (0, 1, 0)
    service.send_birthday_email.assert_not_awaited()
    assert pool.updates == []


@pytest.mark.asyncio
@pytest.mark.parametrize("code", REFUSED_STATUSES)
async def test_a_refused_request_lets_zoho_take_over(monkeypatch, code):
    service = _service()
    _raise_on_post(monkeypatch, _status_error(code))

    assert await service.send_birthday_email(CLIENT) is True
    service.email_service.send_email.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [301, 402, 405, 409, 429, 500, 503])
async def test_a_status_outside_the_refused_list_is_not_sent_again(monkeypatch, code):
    service = _service()
    _raise_on_post(monkeypatch, _status_error(code))

    assert await service.send_birthday_email(CLIENT) is False
    service.email_service.send_email.assert_not_awaited()
