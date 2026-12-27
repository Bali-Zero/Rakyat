"""A release restarts the rag process; that must not spend the Sentry quota.

Sentry's logging integration turns each ERROR line into one event, so what counts here is the
level of the lines the proxy writes while the rag process refuses connections.
"""

from __future__ import annotations

import logging

import httpx
import pytest
from fastapi import Request

from backend.app import rag_proxy

_LOGGER = "zantara.backend"


def _request() -> Request:
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/crm/clients/upsert-by-phone",
            "raw_path": b"/api/crm/clients/upsert-by-phone",
            "query_string": b"",
            "headers": [],
            "client": ("203.0.113.5", 1234),
            "scheme": "https",
            "server": ("example.test", 443),
        },
        receive=receive,
    )


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The proxy with a rag process that refuses every connection, and a clock the test moves."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("All connection attempts failed", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(refuse), base_url="http://rag.test")

    async def get_client() -> httpx.AsyncClient:
        return client

    now = [1000.0]
    monkeypatch.setattr(rag_proxy, "get_proxy_client", get_client)
    monkeypatch.setattr(rag_proxy, "_refused", rag_proxy.RefusedConnections())
    monkeypatch.setattr(rag_proxy.time, "monotonic", lambda: now[0])
    return now


async def _refusals(
    clock: list[float], caplog: pytest.LogCaptureFixture, seconds: float, every: float
) -> list[int]:
    """Send one request every ``every`` seconds; return the level of each line written."""
    caplog.clear()
    end = clock[0] + seconds
    with caplog.at_level(logging.WARNING, logger=_LOGGER):
        while clock[0] <= end:
            assert (await rag_proxy.proxy_request(_request())).status_code == 503
            clock[0] += every
    return [r.levelno for r in caplog.records if "RAG proxy connect error" in r.getMessage()]


@pytest.mark.asyncio
async def test_a_release_writes_warnings_and_no_error(clock, caplog):
    levels = await _refusals(clock, caplog, seconds=18, every=0.25)

    assert len(levels) == 73
    assert set(levels) == {logging.WARNING}


@pytest.mark.asyncio
async def test_an_outage_is_one_error_and_then_one_every_ten_minutes(clock, caplog):
    first = await _refusals(clock, caplog, seconds=300, every=1)
    assert first.count(logging.ERROR) == 1
    assert first.index(logging.ERROR) == 90

    hour = await _refusals(clock, caplog, seconds=3600, every=1)
    assert 4 <= hour.count(logging.ERROR) <= 6


@pytest.mark.asyncio
async def test_a_process_that_refuses_now_and_then_is_still_reported(clock, caplog):
    levels = await _refusals(clock, caplog, seconds=600, every=120)

    assert levels.count(logging.ERROR) == 1


@pytest.mark.asyncio
async def test_two_releases_far_apart_are_not_an_outage(clock, caplog):
    first = await _refusals(clock, caplog, seconds=18, every=0.25)
    clock[0] += 1200
    second = await _refusals(clock, caplog, seconds=18, every=0.25)

    assert logging.ERROR not in first + second
