"""Visa Clock reminders start only after the address confirms them (double opt-in).

An in-memory repository stands in for the table; the e-mail sender is mocked and
nothing leaves the process. "Sendable" is what the cron picks: a row with a
fire time that is not unsubscribed.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest

from backend.app.core.config import settings
from backend.services.notifications.funnel_email import confirmation, scheduler
from backend.services.notifications.funnel_email.repository import (
    CONFIRMATION_SENT_KEY,
    PENDING_KEY,
    EmailSubscription,
    context_hash,
)

ADDR = "person@example.test"
OTHER = "other@example.test"


class FakeRepo:
    rows: list[dict] = []

    def __init__(self, pool=None) -> None:
        pass

    @staticmethod
    def _sub(r: dict) -> EmailSubscription:
        now = datetime.now(timezone.utc)
        return EmailSubscription(
            id=r["id"], email=r["email"], app=r["app"], context_hash=r["ch"],
            trigger_type=r["trigger"], next_fire_at=r["fire"], fired_count=0,
            unsubscribed=r["unsub"], unsubscribe_token="u" * 28,
            payload=dict(r["payload"]), created_at=now, updated_at=now,
        )  # fmt: skip

    async def upsert(
        self, *, email, app, trigger_type, payload, next_fire_at, pending_fire_at=None
    ):
        ch = context_hash(payload)
        email = email.lower().strip()
        for r in self.rows:
            if (r["email"], r["app"], r["ch"], r["trigger"]) == (email, app, ch, trigger_type):
                return self._sub(r)
        stored = dict(payload)
        if pending_fire_at is not None:
            next_fire_at = None
            stored[PENDING_KEY] = pending_fire_at.isoformat()
        r = {"id": len(self.rows) + 1, "email": email, "app": app, "ch": ch,
             "trigger": trigger_type, "fire": next_fire_at, "unsub": False, "payload": stored}  # fmt: skip
        self.rows.append(r)
        return self._sub(r)

    async def get_by_id(self, sid):
        return next((self._sub(r) for r in self.rows if r["id"] == sid), None)

    async def claim_confirmation(self, sid, *, now, not_before):
        r = next(r for r in self.rows if r["id"] == sid)
        if r["unsub"] or PENDING_KEY not in r["payload"]:
            return False
        for o in self.rows:  # the limit is per address and app, across hashes
            sent = o["payload"].get(CONFIRMATION_SENT_KEY)
            same = (o["email"], o["app"]) == (r["email"], r["app"])
            if same and sent and datetime.fromisoformat(sent) >= not_before:
                return False
        r["payload"][CONFIRMATION_SENT_KEY] = now.isoformat()
        return True

    async def release_confirmation(self, sid, *, stamp):
        r = next(r for r in self.rows if r["id"] == sid)
        if r["payload"].get(CONFIRMATION_SENT_KEY) == stamp.isoformat():
            del r["payload"][CONFIRMATION_SENT_KEY]

    async def confirm_address(self, *, address_digest, app):
        mine = [
            r
            for r in self.rows
            if r["app"] == app and confirmation._address_digest(r["email"]) == address_digest
        ]
        if not mine or any(r["unsub"] for r in mine):
            return None
        n = 0
        for r in mine:  # every hash and subscription of the address; the sent stamp stays
            held = r["fire"] is None and PENDING_KEY in r["payload"]
            if held and datetime.fromisoformat(r["payload"][PENDING_KEY]) > datetime.now(
                timezone.utc
            ):
                r["fire"] = datetime.fromisoformat(r["payload"].pop(PENDING_KEY))
                n += 1
        return n

    async def fetch_due(self, limit=100):
        return [self._sub(r) for r in self.rows if r["fire"] is not None and not r["unsub"]]

    async def mark_fired(self, sid, *, next_fire_at):
        next(r for r in self.rows if r["id"] == sid)["fire"] = next_fire_at

    async def claim_fire(self, sid, *, expected_next_fire_at):
        r = next(r for r in self.rows if r["id"] == sid)
        if r["unsub"]:
            return False
        r["fire"] = None
        return True


@pytest.fixture
def env(monkeypatch):
    FakeRepo.rows = []
    mails: list[dict] = []

    async def _send(**kw):
        mails.append(kw)
        return True

    monkeypatch.setattr(scheduler, "EmailSubscriptionRepository", FakeRepo)
    monkeypatch.setattr(confirmation, "EmailSubscriptionRepository", FakeRepo)
    monkeypatch.setattr(scheduler, "send_internal_email", _send)
    monkeypatch.setattr(settings, "jwt_secret_key", "unit-test-secret-not-real-0123456789")
    return SimpleNamespace(rows=FakeRepo.rows, mails=mails)


def _subscribe(email=ADDR, result_hash="h1"):
    return asyncio.run(
        scheduler.subscribe_visa_clock(
            email=email,
            visa_type="C1",
            entry_date=date.today(),
            expiry_date=date.today() + timedelta(days=400),
            result_hash=result_hash,
            whatsapp_url="https://example.test/wa",
            pool=None,
        )  # fmt: skip
    )


def _token_of(env) -> str:
    return env.mails[-1]["body"].split("/api/funnel_email/confirm/")[1].split('"')[0]


def _sendable(env):
    return asyncio.run(FakeRepo().fetch_due())


def test_subscribe_sends_one_confirmation_and_schedules_nothing_sendable(env):
    subs = _subscribe()
    assert len(subs) == 5
    assert len(env.mails) == 1 and env.mails[0]["to"] == ADDR
    assert "confirm" in env.mails[0]["subject"].lower()
    assert "whatsapp" not in env.mails[0]["body"].lower()
    assert _sendable(env) == []
    # the cron runs now: no reminder goes out, no extra mail
    assert asyncio.run(scheduler.fire_due(pool=None))["sent"] == 0
    assert len(env.mails) == 1


def test_valid_token_makes_reminders_sendable(env):
    _subscribe()
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env))) == 5
    assert len(_sendable(env)) == 5
    assert all(PENDING_KEY not in r["payload"] for r in env.rows)


@pytest.mark.parametrize(
    "mode", ["tampered", "expired", "wrong_type", "other_subscription", "garbage"]
)
def test_bad_tokens_confirm_nothing(env, mode):
    _subscribe()
    _subscribe(email=OTHER)
    good = _token_of(env)
    now = datetime.now(timezone.utc)
    claims = jwt.decode(good, options={"verify_signature": False})
    if mode == "tampered":
        token = good[:-3] + ("AAA" if not good.endswith("AAA") else "BBB")
    elif mode == "expired":
        token = jwt.encode(
            {**claims, "exp": now - timedelta(seconds=5)},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    elif mode == "wrong_type":
        token = jwt.encode(
            {**claims, "type": "visa_funnel"},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    elif mode == "other_subscription":
        # genuine signature, but the address digest belongs to the other person
        token = jwt.encode(
            {**claims, "eh": confirmation._address_digest(ADDR)[::-1]},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    else:
        token = "not-a-token-at-all-0000"
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=token)) is None
    assert _sendable(env) == []


def test_repeat_subscribe_does_not_resend_within_token_lifetime(env):
    _subscribe()
    _subscribe()
    _subscribe()
    assert len(env.mails) == 1
    # lifetime over: one more is allowed, still only one
    for r in env.rows:
        if CONFIRMATION_SENT_KEY in r["payload"]:
            r["payload"][CONFIRMATION_SENT_KEY] = (
                datetime.now(timezone.utc) - timedelta(days=8)
            ).isoformat()
    _subscribe()
    assert len(env.mails) == 2


def test_subscribe_after_confirmation_sends_no_new_mail(env):
    _subscribe()
    asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env)))
    _subscribe()
    assert len(env.mails) == 1


def test_new_hash_after_a_click_sends_no_second_mail_and_the_same_link_releases_it(env):
    """GUILT (r2): on 4e482917 confirm cleared the stamp, so h2 mailed again at once."""
    first = _subscribe(result_hash="h1")
    assert first.confirmation == scheduler.CONFIRMATION_SENT
    token = _token_of(env)
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=token)) == 5
    assert any(CONFIRMATION_SENT_KEY in r["payload"] for r in env.rows)  # the stamp survived

    second = _subscribe(result_hash="h2")
    assert len(env.mails) == 1  # no second e-mail
    assert second.confirmation == scheduler.CONFIRMATION_ALREADY_SENT
    h2 = [r for r in env.rows if r["payload"].get("result_hash") == "h2"]
    assert len(h2) == 5 and all(r["fire"] is None and PENDING_KEY in r["payload"] for r in h2)
    assert len(_sendable(env)) == 5  # h2 is held

    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=token)) == 5
    assert len(_sendable(env)) == 10


def test_a_new_confirmation_is_allowed_after_seven_days_and_one_second(env, monkeypatch):
    t0 = datetime.now(timezone.utc)
    clock = {"now": t0}

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"]

    monkeypatch.setattr(scheduler, "datetime", FakeDT)
    _subscribe(result_hash="h1")
    asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env)))
    clock["now"] = t0 + timedelta(days=7)  # exactly 7 days: the limit still holds
    assert _subscribe(result_hash="h2").confirmation == scheduler.CONFIRMATION_ALREADY_SENT
    clock["now"] = t0 + timedelta(days=7, seconds=1)
    assert _subscribe(result_hash="h3").confirmation == scheduler.CONFIRMATION_SENT
    assert len(env.mails) == 2


def test_unsubscribe_and_dedup_keep_the_sent_stamp(env):
    _subscribe(result_hash="h1")
    for r in env.rows:
        r["unsub"] = True  # what unsubscribe_by_token does to the address
    again = _subscribe(result_hash="h1")  # dedup returns the unsubscribed rows
    assert (
        len(env.mails) == 1 and again == [] and again.confirmation == scheduler.NOTHING_TO_CONFIRM
    )
    assert any(CONFIRMATION_SENT_KEY in r["payload"] for r in env.rows)
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env))) is None


def test_only_a_failed_send_removes_the_stamp_and_only_its_own(env, monkeypatch):
    async def _fail(**kw):
        return False

    monkeypatch.setattr(scheduler, "send_internal_email", _fail)
    with pytest.raises(scheduler.ConfirmationNotSent):
        _subscribe()
    assert all(CONFIRMATION_SENT_KEY not in r["payload"] for r in env.rows)
    repo = FakeRepo()
    old = datetime.now(timezone.utc)
    env.rows[0]["payload"][CONFIRMATION_SENT_KEY] = old.isoformat()
    asyncio.run(repo.release_confirmation(env.rows[0]["id"], stamp=old - timedelta(seconds=1)))
    assert CONFIRMATION_SENT_KEY in env.rows[0]["payload"]  # someone else's stamp stays


def test_a_token_never_crosses_address_or_app(env):
    _subscribe(email=ADDR)
    _subscribe(email=OTHER)
    token_a = _token_of(env)  # OTHER's mail is the last: take A's from the first
    token_a = env.mails[0]["body"].split("/api/funnel_email/confirm/")[1].split('"')[0]
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=token_a)) == 5
    assert all(r["fire"] is None for r in env.rows if r["email"] == OTHER)
    claims = jwt.decode(token_a, options={"verify_signature": False})
    wrong_app = jwt.encode(
        {**claims, "app": "visa_match"}, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=wrong_app)) is None
    assert claims["app"] == "visa_clock" and "sub" not in claims
    assert (claims["exp"] - claims["iat"]) == int(timedelta(days=7).total_seconds())


def test_failed_send_gives_the_claim_back_and_the_caller_hears_of_it(env, monkeypatch):
    async def _fail(**kw):
        return False

    monkeypatch.setattr(scheduler, "send_internal_email", _fail)
    with pytest.raises(scheduler.ConfirmationNotSent):
        _subscribe()
    monkeypatch.setattr(scheduler, "send_internal_email", lambda **kw: _ok(env, kw))
    _subscribe()
    assert len(env.mails) == 1


async def _ok(env, kw):
    env.mails.append(kw)
    return True


def test_failed_send_is_a_502_the_form_can_retry(env, monkeypatch):
    from fastapi import HTTPException

    from backend.app.routers import visa_check as router_mod

    async def _fail(**kw):
        return False

    async def _load(self, h):
        return SimpleNamespace(
            hash="abc12345", visa_type=router_mod.VisaType.C1, entry_date=date.today()
        )

    monkeypatch.setattr(router_mod.VisaCheckRepository, "load_clock", _load)
    monkeypatch.setattr(scheduler, "send_internal_email", _fail)
    payload = router_mod.ClockEmailOptInRequest.model_construct(
        email=ADDR, app="visa_clock", result_hash="abc12345", payload={}
    )
    with pytest.raises(HTTPException) as exc:
        asyncio.run(router_mod.subscribe_clock_email(payload, db_pool=None))
    assert exc.value.status_code == 502


def test_two_result_hashes_for_one_address_get_one_confirmation(env):
    _subscribe(result_hash="h1")
    _subscribe(result_hash="h2")
    assert len(env.mails) == 1
    _subscribe(email=OTHER, result_hash="h1")  # another address is its own limit
    assert len(env.mails) == 2


def test_limit_survives_the_first_checkpoint_passing(env, monkeypatch):
    t0 = datetime.now(timezone.utc)
    clock = {"now": t0}

    class FakeDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock["now"]

    monkeypatch.setattr(scheduler, "datetime", FakeDT)

    def sub():
        return asyncio.run(
            scheduler.subscribe_visa_clock(
                email=ADDR,
                visa_type="C1",
                entry_date=t0.date(),
                expiry_date=t0.date() + timedelta(days=65),
                result_hash="h1",
                whatsapp_url="https://example.test/wa",
                pool=None,
            )  # fmt: skip
        )

    assert len(sub()) == 5 and len(env.mails) == 1
    clock["now"] = t0 + timedelta(days=6)  # D-60 is now in the past: the next anchor is D-30
    assert len(sub()) == 4 and len(env.mails) == 1
    clock["now"] = t0 + timedelta(days=8)  # more than 7 days after the first
    sub()
    assert len(env.mails) == 2
    sub()
    assert len(env.mails) == 2


def test_confirmation_mail_has_no_unsubscribe_link_but_reminders_keep_theirs(env):
    from backend.services.notifications.funnel_email.templates import render_clock

    _subscribe()
    assert "unsubscribe" not in env.mails[0]["body"].lower()
    reminder = render_clock(
        trigger_type="visa_clock_d30", visa_type="C1", expiry_date="1 Jan 2030",
        whatsapp_url="https://example.test/wa", unsubscribe_url="https://example.test/u/abc",
    )  # fmt: skip
    assert 'href="https://example.test/u/abc"' in reminder.html


def test_confirm_with_nothing_left_to_release_says_so(env):
    from backend.app.routers import funnel_email as router_mod

    _subscribe()
    token = _token_of(env)
    for r in env.rows:  # every reminder time has passed before the link is used
        r["payload"][PENDING_KEY] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    assert asyncio.run(confirmation.confirm_reminders(pool=None, token=token)) == 0
    page = asyncio.run(router_mod.confirm_submit(token=token, db_pool=None))
    assert b"No reminders left" in page.body and b"Reminders confirmed" not in page.body
    assert _sendable(env) == []


def test_confirm_endpoints_get_changes_nothing_post_confirms_and_bad_token_is_generic(env):
    from backend.app.routers import funnel_email as router_mod

    _subscribe()
    token = _token_of(env)

    page = asyncio.run(router_mod.confirm_page(token=token))
    assert b"Confirm reminders" in page.body
    assert _sendable(env) == []  # opening the link (a mail scanner) confirms nothing

    bad = asyncio.run(router_mod.confirm_submit(token=token[:-3] + "AAA", db_pool=None))
    assert b"Link not valid" in bad.body and _sendable(env) == []

    ok = asyncio.run(router_mod.confirm_submit(token=token, db_pool=None))
    assert b"Reminders confirmed" in ok.body and len(_sendable(env)) == 5


def test_the_subscribe_answer_says_which_confirmation_case_it_is(env, monkeypatch):
    from backend.app.routers import visa_check as router_mod

    async def _load(self, h):
        return SimpleNamespace(hash=h, visa_type=router_mod.VisaType.C1, entry_date=date.today())

    monkeypatch.setattr(router_mod.VisaCheckRepository, "load_clock", _load)
    payload = router_mod.ClockEmailOptInRequest.model_construct(
        email=ADDR, app="visa_clock", result_hash="abc12345", payload={}
    )
    first = asyncio.run(router_mod.subscribe_clock_email(payload, db_pool=None))
    assert first.confirmation == "confirmation_sent" and len(env.mails) == 1
    asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env)))
    payload2 = router_mod.ClockEmailOptInRequest.model_construct(
        email=ADDR, app="visa_clock", result_hash="def67890", payload={}
    )
    again = asyncio.run(router_mod.subscribe_clock_email(payload2, db_pool=None))
    assert again.confirmation == "confirmation_already_sent" and len(env.mails) == 1


def test_nothing_to_confirm_is_one_answer_for_confirmed_opted_out_and_past(env):
    # same hash, already confirmed
    _subscribe(result_hash="h1")
    asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env)))
    confirmed = _subscribe(result_hash="h1")
    assert confirmed.confirmation == scheduler.NOTHING_TO_CONFIRM and len(env.mails) == 1
    # opted-out address
    _subscribe(email=OTHER)
    for r in env.rows:
        if r["email"] == OTHER:
            r["unsub"] = True
    opted_out = _subscribe(email=OTHER)
    assert opted_out.confirmation == scheduler.NOTHING_TO_CONFIRM and len(env.mails) == 2
    # every date already past
    past = asyncio.run(
        scheduler.subscribe_visa_clock(
            email="late@example.test",
            visa_type="C1",
            entry_date=date.today() - timedelta(days=400),
            expiry_date=date.today() - timedelta(days=1),
            result_hash="h9",
            whatsapp_url="https://example.test/wa",
            pool=None,
        )  # fmt: skip
    )
    assert past == [] and past.confirmation == scheduler.NOTHING_TO_CONFIRM
    assert len(env.mails) == 2  # none of the three sent anything


def test_every_nothing_to_confirm_case_answers_the_identical_whole_response(env, monkeypatch):
    from backend.app.routers import visa_check as router_mod

    async def _load(self, h):
        return SimpleNamespace(hash=h, visa_type=router_mod.VisaType.C1, entry_date=date.today())

    monkeypatch.setattr(router_mod.VisaCheckRepository, "load_clock", _load)

    def ask(email, h, entry=None):
        payload = router_mod.ClockEmailOptInRequest.model_construct(
            email=email, app="visa_clock", result_hash=h, payload={}
        )
        return asyncio.run(router_mod.subscribe_clock_email(payload, db_pool=None))

    fresh = ask(ADDR, "h1")  # the normal path: the 4 future checkpoints of a 60-day C1, held
    assert fresh.scheduled_count == 4 and fresh.confirmation == "confirmation_sent"
    asyncio.run(confirmation.confirm_reminders(pool=None, token=_token_of(env)))
    confirmed = ask(ADDR, "h1")  # same hash, already confirmed
    for r in env.rows:
        if r["email"] == ADDR:
            r["unsub"] = True
    opted_out = ask(ADDR, "h1")  # opted-out address

    async def _past(self, h):
        return SimpleNamespace(
            hash=h,
            visa_type=router_mod.VisaType.C1,
            entry_date=date.today() - timedelta(days=400),
        )

    monkeypatch.setattr(router_mod.VisaCheckRepository, "load_clock", _past)
    past = ask("late@example.test", "h9")  # every date already past
    bodies = [x.model_dump() for x in (confirmed, opted_out, past)]
    assert bodies[0] == bodies[1] == bodies[2]
    assert bodies[0] == {"ok": True, "scheduled_count": 0, "confirmation": "nothing_to_confirm"}
