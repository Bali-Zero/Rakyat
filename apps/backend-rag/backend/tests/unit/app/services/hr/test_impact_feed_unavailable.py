"""A database error while the two accounts are read is a retry, not a missing configuration."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, datetime

import asyncpg
import pytest
from fastapi import HTTPException

from backend.app.services.hr import impact, impact_feed
from backend.app.services.hr.impact import BALI


class _Conn:
    def __init__(self, fail):
        self.fail = fail

    def transaction(self):
        @asynccontextmanager
        async def _tx():
            yield

        return _tx()

    async def fetch(self, *args, **kwargs):
        if self.fail:
            raise asyncpg.PostgresError("down")
        return []


class _Pool:
    def __init__(self, fail):
        self.conn = _Conn(fail)

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


def _feed():
    return impact_feed.Feed.model_validate(
        {
            "month": "2026-12",
            "metric": "workflows",
            "watermark": datetime(2026, 12, 20, 12, tzinfo=BALI).isoformat(),
            "expected": 0,
            "events": [],
        }
    )


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.delenv("KITA_IMPACT_VIEW_PAIR", raising=False)
    monkeypatch.setenv("KITA_IMPACT_PAIR", "owner-1,member-1")
    monkeypatch.setenv("KITA_IMPACT_UNIT_IDR", "50000")
    monkeypatch.setattr(impact, "_configuration", lambda *a: (date(2026, 12, 15), {}, {}))


@pytest.mark.asyncio
async def test_a_database_error_on_the_account_check_answers_503(configured):
    with pytest.raises(HTTPException) as err:
        await impact_feed.publish(_Pool(True), _feed())
    assert err.value.status_code == 503


@pytest.mark.asyncio
async def test_accounts_that_do_not_match_still_answer_409(configured):
    with pytest.raises(HTTPException) as err:
        await impact_feed.publish(_Pool(False), _feed())
    assert err.value.status_code == 409


@pytest.mark.asyncio
async def test_an_unconfigured_pilot_still_answers_409(monkeypatch):
    monkeypatch.delenv("KITA_IMPACT_PAIR", raising=False)
    monkeypatch.delenv("KITA_IMPACT_VIEW_PAIR", raising=False)
    with pytest.raises(HTTPException) as err:
        await impact_feed.publish(_Pool(False), _feed())
    assert err.value.status_code == 409
