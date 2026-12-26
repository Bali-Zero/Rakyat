"""Synthetic private pilot acceptance cases. No company data or real conversion rate."""

from __future__ import annotations

from datetime import date, datetime, time
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request

from backend.app.routers import hr_impact as api
from backend.app.services.hr import impact
from backend.app.services.hr.impact_records import Submission, event, proof
from backend.app.services.hr.impact_rules import (
    AREAS,
    MONTHLY_CAP,
    RULES,
    EvidenceError,
    calculate,
    measured,
)
from backend.app.services.hr.impact_statement import comparison, statement

MONTH = "2027-01"
OPEN = date(2027, 1, 21)
CLOSED = date(2027, 2, 1)
MEMBER = impact.Viewer("a", "b", False, 7, date(2027, 1, 3))
OWNER = impact.Viewer("a", "b", True, 7, date(2027, 1, 3))


def claim(**patch):
    data = {
        "action": "submit",
        "attested": True,
        "source": "REFERENCE01",
        "benefits": ["BENEFIT0001"],
        "metric": "initiative",
        "values": {"n": 2, "benefited": 1},
        "revision": 0,
        "plan": MEMBER.plan(MONTH),
    }
    return Submission(**{**data, **patch})


def sample(a, b):
    return {"base_n": 100, "n": 100, "before": a, "after": b}


def test_calendar():
    assert impact.bounds("2027-01") == (date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1))
    assert impact.bounds("2028-02")[-1] == date(2028, 3, 1)
    for bad in ("2027-13", "2027-1", "2027-1-1", "../2026-01"):
        with pytest.raises(HTTPException):
            impact.bounds(bad)
    assert (MEMBER.stop - MEMBER.launch).days == 90
    assert MEMBER.months(date(2027, 4, 30)) == ["2027-01", "2027-02", "2027-03", "2027-04"]
    assert MEMBER.interval("2027-04", date(2027, 5, 1)) == (date(2027, 4, 1), date(2027, 4, 3))
    for month in ("2026-12", "2027-02", "2027-05"):
        with pytest.raises(HTTPException):
            MEMBER.interval(month, OPEN)
    lo, hi = impact.windows(date(2026, 3, 1), date(2026, 4, 1), date(2026, 3, 31))
    assert [(b - a).days for a, b in zip(lo, hi, strict=True)] == [28, 28]
    assert str(lo[0].tzinfo) == "Asia/Makassar"


@pytest.mark.parametrize(
    ("hours", "units"),
    [(0, 0), (19, 0), (20, 10), (39, 10), (40, 20), (55, 20), (59, 20), (60, 30), (80, 30)],
)
def test_net_time(hours, units):
    facts = {**sample(2400 + hours * 60, 2100), "overlap": 200, "overhead": 100}
    assert calculate("time", facts, 7) == (units * 7, hours)
    if hours in (20, 40, 60):
        facts["overhead"] += 1
        assert calculate("time", facts, 7)[0] < (units * 7)


@pytest.mark.parametrize(
    ("lift", "expected"), [(0, 0), (9, 0), (10, 6), (24, 6), (25, 12), (40, 12)]
)
def test_leads(lift, expected):
    facts = {
        **sample(2, 2 + lift),
        "attributed": lift,
        "control_base_n": 100,
        "control_n": 100,
        "control_before": 20,
        "control_after": 10,
    }
    assert calculate("leads", facts, 1)[0] == expected
    facts["control_after"] = 20 + lift
    assert calculate("leads", facts, 1)[0] == 0
    facts["control_after"] = 20
    facts["attributed"] = 0
    assert calculate("leads", facts, 1)[0] == 0
    with pytest.raises(EvidenceError):
        calculate("leads", {**facts, "control_n": 0}, 1)


def test_sales_and_integrity():
    assert comparison("paid", sample(2, 8)) == ["2.00%", "8.00%"]
    assert comparison("initiative", {"n": 2, "benefited": 1}) is None
    with pytest.raises(EvidenceError):
        calculate("paid", {**sample(0, 8), "base_n": 0, "attributed": 5}, 1)
    assert calculate("paid", {**sample(2, 8), "attributed": 4}, 1)[0] == 0
    assert calculate("paid", {**sample(2, 8), "attributed": 5}, 1)[0] == 18
    with pytest.raises(EvidenceError):
        calculate("paid", {**sample(2, 1), "attributed": 5}, 1)
    assert calculate("duplicates", sample(10, 2), 7) == (42, 80)
    assert calculate("duplicates", sample(100, 21), 1)[0] == 0
    assert calculate("overwrites", sample(8, 1), 1)[0] == 0
    assert calculate("overwrites", sample(1, 0), 1)[0] == 5
    assert calculate("stalls", {"n": 10, "late": 0}, 1)[0] == 5
    assert calculate("stalls", {"n": 10, "late": 1}, 1)[0] == 0
    assert calculate("integrity", {"incidents": 2, "n": 5, "recurrences": 0}, 1)[0] == 4
    for key in ("duplicates", "overwrites"):
        with pytest.raises(EvidenceError):
            calculate(key, sample(0, 0), 7)


def test_six_limits_and_unconfigured_goals():
    assert [sum(r.limit for r in RULES.values() if r.area == area) for area in AREAS] == [
        30,
        30,
        30,
        25,
        15,
        10,
    ]
    # The rows add up to more than the ceiling since the December package. The ceiling is agreed.
    assert MONTHLY_CAP == 120 and MONTHLY_CAP * 50_000 == 6_000_000
    result = statement(MEMBER, MONTH, OPEN, [])
    assert result["amount"] is None and result["unconfigured"] == 6 and result["pending"] == 0
    assert result["award"]["state"] == "missing"
    assert result["cap"] == 840 and result["signed_at"] is None
    with pytest.raises(EvidenceError):
        calculate("usage", sample(1, 100), 7)
    assert calculate("usage", sample(30, 40), 7, (3000, 4000))[0] == 35
    # The agreed baseline is fixed: a recount that moved (30 of 100 read as 29 of 100) pays the same.
    assert calculate("usage", sample(29, 40), 7, (3000, 4000))[0] == 35
    assert calculate("completion", sample(30, 39), 7, (3000, 4000))[0] == 0
    assert calculate("contacts", sample(50, 20), 7, (5000, 2000))[0] == 35
    # Replies: 204 of 1,255 before is 1,625 basis points. The goal is 10% or less.
    assert (
        calculate(
            "replies", {"base_n": 1255, "before": 204, "n": 300, "after": 30}, 50_000, (1625, 1000)
        )[0]
        == 250_000
    )
    assert (
        calculate(
            "replies", {"base_n": 1255, "before": 204, "n": 300, "after": 31}, 50_000, (1625, 1000)
        )[0]
        == 0
    )
    # A recount that no longer reads the agreed baseline is information, never an error or a loss.
    assert (
        calculate(
            "replies", {"base_n": 1255, "before": 204, "n": 300, "after": 30}, 50_000, (1500, 1000)
        )[0]
        == 250_000
    )
    assert calculate("contacts", sample(80, 20), 7, (5000, 2000))[0] == 35
    for goals in (
        '{"2027-01":{"usage":[10,5]}}',
        '{"2027-01":{"contacts":[2,3]}}',
        '{"2027-01":{"replies":[1000,1625]}}',
        '{"2027-01":{"speed":[1,2]}}',
        "[]",
    ):
        with pytest.raises(ValueError):
            impact.agreements(goals)


def test_passports_have_two_goals_worth_one_step_each():
    goals = (0, 7000, 9000)

    def read(after):
        return calculate(
            "passports", {"base_n": 28, "before": 0, "n": 100, "after": after}, 50_000, goals
        )

    assert read(69)[0] == 0
    assert read(70) == (250_000, 1)
    assert read(89)[0] == 250_000
    assert read(90) == (500_000, 2)
    assert read(100)[0] == 500_000
    # The agreed baseline is fixed, the recount of the earlier period never changes the amount, and
    # both goals have to be agreed.
    assert calculate(
        "passports", {"base_n": 26, "before": 1, "n": 100, "after": 95}, 50_000, goals
    ) == (calculate("passports", {"base_n": 26, "before": 0, "n": 100, "after": 95}, 50_000, goals))
    with pytest.raises(EvidenceError):
        calculate(
            "passports", {"base_n": 28, "before": 0, "n": 100, "after": 95}, 50_000, (0, 7000)
        )
    with pytest.raises(EvidenceError):
        calculate("passports", {"base_n": 28, "before": 0, "n": 100, "after": 95}, 50_000, None)
    assert impact.agreements('{"2027-01":{"passports":[0,7000,9000]}}') == {
        "2027-01": {"passports": (0, 7000, 9000)}
    }
    for goals in (
        '{"2027-01":{"passports":[0,7000]}}',
        '{"2027-01":{"passports":[0,9000,7000]}}',
        '{"2027-01":{"passports":[0,7000,7000]}}',
        '{"2027-01":{"passports":[5000,4000,9000]}}',
        '{"2027-01":{"usage":[0,5000,9000]}}',
    ):
        with pytest.raises(ValueError):
            impact.agreements(goals)


def test_non_empty_samples_and_no_arbitrary_initiative_cutoff():
    for key, rule in RULES.items():
        if key == "innovation":
            continue
        with pytest.raises(EvidenceError):
            measured(key, dict.fromkeys(rule.fields, 0), None)
    assert calculate("initiative", {"n": 2, "benefited": 1}, 7)[0] == 70
    assert calculate("speed", sample(435, 434), 7)[0] == 35
    assert calculate("speed", sample(435, 436), 7)[0] == 0
    for k in ("workflows", "reporting"):
        assert calculate(k, {"n": 4, "passed": 3}, 1)[0] == 0
        assert calculate(k, {"n": 4, "passed": 4}, 1)[0] == 5


@pytest.mark.parametrize(
    ("net", "reward"),
    [
        (0, 0),
        (499, 0),
        (500, 20),
        (999, 20),
        (1000, 40),
        (2000, 80),
        (4999, 80),
        (5000, 150),
        (9999, 150),
        (10000, 300),
        (30000, 300),
    ],
)
def test_award(net, reward):
    assert calculate("innovation", {"gross": net * 7 + 91, "delivery": 82, "upkeep": 9}, 7) == (
        reward * 7,
        net * 7,
    )


@pytest.mark.asyncio
async def test_pair_only_and_inactive_partner(monkeypatch):
    monkeypatch.setattr(impact, "OWNER_EMAILS", {"owner@example.test"})
    monkeypatch.setattr(impact, "today", lambda: OPEN)
    for k in ("PAIR", "START", "TARGETS", "UNIT_IDR"):
        monkeypatch.delenv("KITA_IMPACT_" + k, raising=False)
    user = {
        "user_id": "b",
        "email": "member@example.test",
        "role": "consultant",
        "auth_method": "jwt_cookie",
    }
    db = AsyncMock()
    db.fetch.return_value = [
        {"id": "a", "email": "owner@example.test", "role": "admin"},
        {"id": "b", "email": user["email"], "role": "consultant"},
    ]
    assert await impact.viewer(user, db) is None
    db.fetch.assert_not_called()
    monkeypatch.setenv("KITA_IMPACT_PAIR", "a,b")
    monkeypatch.setenv("KITA_IMPACT_UNIT_IDR", "7")
    assert await impact.viewer(user, db) is None
    monkeypatch.setenv("KITA_IMPACT_START", "2027-01-03")
    assert await impact.viewer(user, db) == MEMBER
    owner = {**user, "user_id": "a", "email": "owner@example.test", "role": "admin"}
    assert await impact.viewer(owner, db) == OWNER
    for patch in (
        {"role": "client"},
        {"user_id": "a"},
        {"user_id": "guest", "role": "admin"},
        {"email": "other@example.test"},
        {"auth_method": "api_key"},
        {"allowed_boundaries": []},
        {"assistant_boundary": "team"},
        {"user_id": None},
    ):
        assert await impact.viewer({**user, **patch}, db) is None
    for headers in ([(b"sec-fetch-site", b"cross-site")], []):
        req = Request({"type": "http", "method": "POST", "headers": headers})
        with pytest.raises(HTTPException) as exc:
            await api.audience(req, owner, db)
        assert exc.value.status_code == 404
    db.fetch.return_value.pop(0)
    assert await impact.viewer(user, db) is None
    monkeypatch.setenv("KITA_IMPACT_PAIR", "b,b")
    assert await impact.viewer(user, db) is None


def test_role_replay_and_isolation():
    replacement = impact.Viewer("a", "c", False, MEMBER.unit, MEMBER.launch)
    with pytest.raises(HTTPException) as stale:
        event(claim(), replacement, MONTH, False, [])
    assert stale.value.status_code == 409
    for actor, cmd in (
        (OWNER, claim()),
        (MEMBER, claim(action="verify")),
        (MEMBER, claim(action="sign")),
        (MEMBER, claim(action="reject")),
        (OWNER, claim(action="dispute")),
    ):
        with pytest.raises(HTTPException) as denied:
            event(cmd, actor, MONTH, True, [])
        assert denied.value.status_code == 403
    with pytest.raises(ValidationError):
        claim(amount=1)
    with pytest.raises(ValidationError):
        claim(values={"n": True})
    for patch in (
        {"attested": False},
        {"revision": 2},
        {"benefits": []},
        {"values": {"n": 1, "benefited": 1, "credit": 99}},
        {"benefits": ["BENEFIT0001", "benefit0001"]},
        {"plan": "a" * 64},
    ):
        with pytest.raises(HTTPException):
            event(claim(**patch), MEMBER, MONTH, True, [])
    assert proof(claim(), MEMBER, MONTH) == proof(claim(source="reference01"), MEMBER, MONTH)


@pytest.mark.asyncio
async def test_no_echo_and_bounded_private_input():
    for data, code in ((b'{"name":"DO_NOT_ECHO"}', 422), (b"x" * (api.MAX_BODY + 1), 413)):
        request = Request(
            {"type": "http", "method": "POST", "headers": [(b"content-type", b"application/json")]},
            receive=AsyncMock(return_value={"type": "http.request", "body": data}),
        )
        with pytest.raises(HTTPException) as exc:
            await api.read_submission(request)
        assert exc.value.status_code == code
        assert "DO_NOT_ECHO" not in exc.value.detail
        assert "no-store" in exc.value.headers["Cache-Control"]


@pytest.mark.asyncio
async def test_missing_business_context_never_fills_personal_results():
    db = AsyncMock()
    db.fetch.side_effect = TimeoutError()
    assert await impact.context(db, MEMBER.launch, MEMBER.stop, OPEN) is None
    db.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_private_http_routes(monkeypatch):
    from unittest.mock import MagicMock

    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from backend.app.dependencies import get_current_user, get_database_pool

    monkeypatch.setattr(impact, "OWNER_EMAILS", {"owner@example.test"})
    monkeypatch.setattr(
        impact, "now_bali", lambda: datetime.combine(OPEN, time.min, tzinfo=impact.BALI)
    )
    monkeypatch.setenv("KITA_IMPACT_PAIR", "a,b")
    monkeypatch.setenv("KITA_IMPACT_UNIT_IDR", "7")
    monkeypatch.setenv("KITA_IMPACT_START", MEMBER.launch.isoformat())
    monkeypatch.delenv("KITA_IMPACT_TARGETS", raising=False)
    identity = {
        "user_id": "b",
        "email": "member@example.test",
        "role": "consultant",
        "auth_method": "jwt_header",
    }
    database = MagicMock()
    database.fetch = AsyncMock(
        return_value=[
            {"id": "a", "email": "owner@example.test", "role": "admin"},
            {"id": "b", "email": "member@example.test", "role": "consultant"},
        ]
    )
    conn = database.acquire.return_value.__aenter__.return_value
    conn.transaction = MagicMock()
    conn.fetch = AsyncMock(return_value=[])
    conn.fetchval = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[get_current_user] = lambda: identity
    app.dependency_overrides[get_database_pool] = lambda: database
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        url = "/api/hr/impact/"
        response = await http.get(url + "current")
        assert response.status_code == 200 and response.json()["month"] == MONTH
        assert "context" not in response.json() and "no-store" in response.headers["cache-control"]
        assert (await http.get(url + "2026-12")).status_code == 422
        # Account disappeared between reading the request and starting the transaction.
        assert (await http.post(url + MONTH, json=claim().model_dump())).status_code == 404
        assert "FOR SHARE" in conn.fetch.await_args.args[0]
        conn.fetch.side_effect = lambda sql, *a, **kw: (
            database.fetch.return_value if "team_members" in sql else []
        )
        assert (
            await http.post(url + MONTH, json=claim(action="verify").model_dump())
        ).status_code == 403
        assert (await http.post(url + MONTH, json={"source": "PRIVATE_TEXT"})).status_code == 422
        # History still probes the pilot. Overlap now reads the reserved code sets
        # with fetch(), shared with automatic evidence and cross-period checks.
        conn.fetchval.side_effect = [False, 1]
        response = await http.post(url + MONTH, json=claim().model_dump())
        assert response.status_code == 200 and response.json() == {"revision": 1}
        assert "no-store" in response.headers["cache-control"]
        identity.update(user_id="elsewhere", role="admin")
        assert (await http.get(url + MONTH)).status_code == 404
        assert (await http.post(url + MONTH, json={})).status_code == 404
        monkeypatch.delenv("KITA_IMPACT_PAIR")
        identity.update(user_id="a", email="owner@example.test")
        assert (await http.get(url + "current")).status_code == 404


def test_month_total_clamps_each_area_then_the_ceiling():
    from backend.app.services.hr.impact_rules import month_total

    unit = 50_000
    every = {k: r.limit * unit for k, r in RULES.items() if k != "innovation"}
    assert sum(every.values()) == 140 * unit
    assert month_total(every, unit) == MONTHLY_CAP * unit == 6_000_000
    assert month_total({"usage": 5 * unit, "replies": 5 * unit}, unit) == 10 * unit
    assert month_total({}, unit) == 0


def test_the_extra_step_is_computed_from_the_six_and_never_from_fewer():
    from backend.app.services.hr.impact_rules import (
        EXTRA_MEASURES,
        EXTRA_UNITS,
        extra_reached,
        month_total,
    )

    unit = 50_000
    six = {k: RULES[k].limit * unit for k in EXTRA_MEASURES}
    assert sum(six.values()) == 35 * unit
    assert extra_reached(six, unit)
    assert month_total(six, unit) == (35 + EXTRA_UNITS) * unit == 2_000_000
    # Any one missing, or the passports at their first goal only, is no extra.
    for key in EXTRA_MEASURES:
        assert not extra_reached({k: v for k, v in six.items() if k != key}, unit)
        assert month_total({k: v for k, v in six.items() if k != key}, unit) == (
            sum(six.values()) - six[key]
        )
    lower = {**six, "passports": 5 * unit}
    assert not extra_reached(lower, unit)
    assert month_total(lower, unit) == 30 * unit
    # The extra counts toward the ceiling like everything else.
    every = {k: r.limit * unit for k, r in RULES.items() if k != "innovation"}
    assert month_total(every, unit) == MONTHLY_CAP * unit
    # Another amount for one of the six is not its highest step.
    assert not extra_reached({**six, "usage": 4 * unit}, unit)
