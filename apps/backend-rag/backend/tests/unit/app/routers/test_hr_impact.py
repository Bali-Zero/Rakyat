"""Private statements, differential scoring and source integrity."""

from datetime import date
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from backend.app.routers import hr_impact as api
from backend.app.services.hr import impact


def test_windows():
    assert impact.bounds("2027-01") == (date(2026, 12, 1), date(2027, 1, 1), date(2027, 2, 1))
    assert impact.bounds("2028-02")[-1] == date(2028, 3, 1)
    with pytest.raises(HTTPException):
        impact.bounds("2026-13")
    lo, hi = api.windows("2026-12", date(2026, 12, 14))
    assert [(b - a).days for a, b in zip(lo, hi, strict=True)] == [13, 13]
    assert str(lo[0].tzinfo) == "Asia/Makassar"
    lo, hi = api.windows("2026-03", date(2026, 3, 31))
    assert [(b - a).days for a, b in zip(lo, hi, strict=True)] == [28, 28]


def test_control_and_raw_guard():
    assert impact.score("portal", [20, 30, 10, 20], [50] * 4)["weight"] == 0
    assert impact.score("portal", [30, 20, 30, 10], [50] * 4)["weight"] == 0
    assert impact.score("portal", [20, 29, 15, 20], [50] * 4)["weight"] == 0
    assert impact.score("portal", [20, 30, 15, 20], [50] * 4)["weight"] == 15
    assert impact.score("paid", [5, 10, 10, 10], [50, 100, 50, 50])["weight"] == 0
    assert impact.score("paid", [0, 10, 10, 10], [29, 100, 50, 50])["weight"] is None


@pytest.mark.parametrize(
    ("key", "sums", "weight"),
    [
        ("time", [4000, 2500, 5000, 4800], 10),
        ("time", [6000, 2400, 5500, 5500], 30),
        ("time", [4500, 1600, 3100, 2900], 20),
        ("paid", [2, 7, 2, 2], 18),
        ("leads", [5, 30, 5, 5], 12),
        ("quality", [10, 2, 10, 10], 20),
        ("quality", [1, 0, 1, 1], None),
        ("speed", [40, 60, 40, 45], 15),
        ("margin", [0, 5000000, 0, 0], 10),
        ("margin", [0, 5000000, 0, 1], 0),
    ],
)
def test_tiers(key, sums, weight):
    assert impact.score(key, sums, [100] * 4)["weight"] == weight
    assert sum(r["steps"][-1][1] for r in impact.RULES.values()) == 120


@pytest.mark.asyncio
async def test_pair_only(monkeypatch):
    monkeypatch.setattr(impact, "OWNER_EMAILS", {"owner@example.test"})
    monkeypatch.setenv("KITA_IMPACT_PAIR", "owner-id,member-id")
    monkeypatch.setenv("KITA_IMPACT_UNIT_IDR", "100")
    user = {
        "user_id": "member-id",
        "role": "consultant",
        "email": "member@example.test",
        "auth_method": "jwt_cookie",
    }
    db = AsyncMock()
    db.fetchval.return_value = "consultant"
    assert (await impact.viewer(user, db)).is_owner is False
    owner = dict(user, user_id="owner-id", email="owner@example.test")
    assert (await impact.viewer(owner, db)).is_owner is True
    for patch in (
        {"user_id": "other", "role": "admin"},
        {"auth_method": "api_key"},
        {"role": "client"},
        {"user_id": "owner-id"},
        {"assistant_boundary": "other"},
        {"allowed_boundaries": []},
        {"user_id": None},
    ):
        assert await impact.viewer(dict(user, **patch), db) is None
    req = Request({"type": "http", "method": "POST", "headers": [(b"sec-fetch-site", b"cross-site")]})
    with pytest.raises(HTTPException) as denied:
        await api.audience(req, owner, db)
    assert denied.value.status_code == 404
    db.fetchval.return_value = None
    assert await impact.viewer(user, db) is None
    db.fetchval.return_value = "consultant"
    for setting in ("", "owner-id,owner-id", "a,b,c"):
        monkeypatch.setenv("KITA_IMPACT_PAIR", setting)
        assert await impact.viewer(user, db) is None


def sample(count=30):
    return "day,metric,pr,group,event_hash,value\n" + "\n".join(
        f"2026-{month}-12,portal,53,{group},{i:064x},{int(month == '11' and group == 'exposed')}"
        for i, (month, group) in enumerate(
            [("10", "exposed"), ("11", "exposed"), ("10", "control"), ("11", "control")] * count
        )
    )


def test_measure():
    data = sample()
    rows = data.splitlines()
    result = impact.measure("2026-11", "portal", 53, data)
    assert impact.measure("2026-11", "portal", 53, data, 12) == result
    for first_day in (13, 25):
        with pytest.raises(HTTPException):
            impact.measure("2026-11", "portal", 53, data, first_day)
    extra = data.replace("10-12", "10-31")
    with pytest.raises(HTTPException):
        impact.measure("2026-11", "portal", 53, extra, 12)
    assert result["sizes"] == [30] * 4
    assert result["totals"] == [0, 30, 0, 0]
    assert result["weight"] == 15
    reordered = "\n".join([rows[0], *reversed(rows[1:])])
    assert impact.measure("2026-11", "portal", 53, reordered) == result
    changed = impact.measure("2026-11", "portal", 53, data.replace(",1\n", ",0\n", 1))
    assert changed["digest"] != result["digest"]
    assert changed["cohort"] == result["cohort"]
    for bad in [
        data + "\n" + rows[-1],
        data.replace("10-12", "09-12"),
        data.replace("53,", "54,"),
        data.replace("exposed", "test"),
        data.replace(",1\n", ",2\n"),
        "other",
        data.replace("portal", "speed"),
    ]:
        with pytest.raises(HTTPException):
            impact.measure("2026-11", "portal", 53, bad)


@pytest.mark.asyncio
async def test_private_and_owner_decisions(monkeypatch):
    monkeypatch.setattr(api, "today", lambda: date(2026, 12, 14))
    db = AsyncMock()
    owner = impact.Viewer("owner", "member", True, 100)
    member = impact.Viewer("owner", "member", False, 100)
    body = api.Submission(metric="portal", pr=53, action="submit", rows=sample(), attested=True)
    verify = body.model_copy(update={"action": "verify", "record": 7})
    for actor, op, period in [
        (member, verify, "2026-11"),
        (owner, body, "2026-11"),
        (member, body, "2026-12"),
        (member, body.model_copy(update={"rows": sample(29)}), "2026-11"),
        (owner, verify.model_copy(update={"attested": False}), "2026-11"),
    ]:
        with pytest.raises(HTTPException):
            await api.decide(period, op, actor, db)
    db.fetchval.assert_not_awaited()
    db.fetchval.return_value = 7
    assert "no-store" in (await api.decide("2026-11", body, member, db)).headers["cache-control"]
    assert sample() not in db.fetchval.await_args.args
    db.fetchval.return_value = None
    with pytest.raises(HTTPException) as conflict:
        await api.decide("2026-11", verify, owner, db)
    assert conflict.value.status_code == 409
    db.fetch.side_effect = [[], TimeoutError()]
    assert b'"signals":null' in (await api.statement("2026-12", member, db)).body
