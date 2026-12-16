"""One greeting carries one key, and the real send endpoint turns it into one delivery.

The service posts to the real endpoint in process (ASGI); the providers are fakes. Synthetic
data only, nothing leaves the process.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI

from backend.app.modules.notifications import router as notifications_router
from backend.services.crm import birthday_notifier_service as birthday_module
from backend.services.notifications import resend_http

CLIENT = {"id": 900001, "email": "person.one@example.test", "full_name": "Person One"}
_DAY = date(2026, 12, 16)
_REQUEST = httpx.Request("POST", "https://example.test/send")


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 16, 10, 0, tzinfo=tz)


class _Providers:
    """Fake Brevo and Resend. `brevo` is an exception to raise or a status to answer."""

    def __init__(self, brevo: Exception | int) -> None:
        self.brevo = brevo
        self.deliveries: list[str] = []
        self.keys: list[Any] = []

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        if "brevo" in url:
            self.keys.append((kwargs.get("json") or {}).get("headers"))
            if isinstance(self.brevo, Exception):
                self.deliveries.append("brevo")  # accepted, the answer is lost
                raise self.brevo
            if self.brevo < 300:
                self.deliveries.append("brevo")
            return httpx.Response(self.brevo, json={"code": "x"}, request=_REQUEST)
        self.deliveries.append("resend")
        return httpx.Response(200, json={"id": "x"}, request=_REQUEST)


def _wire(monkeypatch: pytest.MonkeyPatch, brevo: Exception | int) -> tuple[Any, _Providers, list]:
    """Service -> real endpoint (in process) -> fake providers. Returns service, fakes, bodies."""
    providers = _Providers(brevo)

    async def fake_client() -> _Providers:
        return providers

    monkeypatch.setenv("SENDGRID_API_KEY", "xkeysib-dummy")
    monkeypatch.setenv("RESEND_API_KEY", "re_dummy")
    monkeypatch.setattr(notifications_router, "get_email_client", fake_client)
    monkeypatch.setattr(resend_http, "get_email_client", fake_client)

    app = FastAPI()
    app.include_router(notifications_router.router)
    app.dependency_overrides[notifications_router.verify_internal_api_key] = lambda: {"role": "x"}
    bodies: list[dict] = []
    real_client = httpx.AsyncClient

    class _InProcess(real_client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(transport=httpx.ASGITransport(app=app))

        async def post(self, url: str, **kwargs: Any) -> httpx.Response:  # type: ignore[override]
            bodies.append(dict(kwargs["json"]))
            return await super().post("http://test/api/notifications/send-email", **kwargs)

    monkeypatch.setattr(birthday_module.httpx, "AsyncClient", _InProcess)
    monkeypatch.setattr(birthday_module, "datetime", _FixedDatetime)

    service = birthday_module.BirthdayNotifierService.__new__(
        birthday_module.BirthdayNotifierService
    )
    service.db_pool = None
    service.email_service = MagicMock()
    service.email_service.send_email = AsyncMock()
    return service, providers, bodies


@pytest.mark.asyncio
async def test_a_lost_answer_from_the_first_provider_is_one_delivery(monkeypatch):
    service, providers, bodies = _wire(monkeypatch, httpx.ReadTimeout("answer lost"))

    sent = await service.send_birthday_email(CLIENT)

    assert sent is False
    assert providers.deliveries == ["brevo"]
    service.email_service.send_email.assert_not_awaited()
    assert UUID(bodies[0]["idempotency_key"])


@pytest.mark.asyncio
async def test_a_repeated_greeting_posts_the_same_key(monkeypatch):
    service, _, bodies = _wire(monkeypatch, httpx.ReadTimeout("answer lost"))

    await service.send_birthday_email(CLIENT)
    await service.send_birthday_email(CLIENT)

    assert bodies[0]["idempotency_key"] == bodies[1]["idempotency_key"]
    assert bodies[0]["idempotency_key"] == birthday_module.birthday_idempotency_key(
        CLIENT["id"], _DAY
    )
    assert str(UUID(bodies[0]["idempotency_key"])) == bodies[0]["idempotency_key"]


def test_the_key_changes_with_the_client_and_with_the_day():
    key = birthday_module.birthday_idempotency_key
    assert key(1, _DAY) != key(2, _DAY)
    assert key(1, _DAY) != key(1, date(2026, 12, 17))
    assert key(1, _DAY) == key(1, _DAY)


@pytest.mark.asyncio
async def test_a_certain_refusal_is_one_delivery_through_the_fallback(monkeypatch):
    service, providers, _ = _wire(monkeypatch, 401)

    sent = await service.send_birthday_email(CLIENT)

    assert sent is True
    assert providers.deliveries == []  # the keyed endpoint never reached Resend
    service.email_service.send_email.assert_awaited_once()


@pytest.mark.asyncio
async def test_an_accepted_mail_is_one_delivery_and_no_fallback(monkeypatch):
    service, providers, _ = _wire(monkeypatch, 201)

    assert await service.send_birthday_email(CLIENT) is True
    assert providers.deliveries == ["brevo"]
    service.email_service.send_email.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [429, 500, 502, 503])
async def test_an_ambiguous_provider_status_is_not_sent_again(monkeypatch, status):
    service, providers, _ = _wire(monkeypatch, status)

    assert await service.send_birthday_email(CLIENT) is False
    assert providers.deliveries == []
    service.email_service.send_email.assert_not_awaited()


def test_the_claim_row_has_a_neutral_subject():
    assert "email_subject" in birthday_module._CLAIM_SQL
    assert birthday_module._CLAIM_SUBJECT.strip()
    assert "Person" not in birthday_module._CLAIM_SUBJECT
