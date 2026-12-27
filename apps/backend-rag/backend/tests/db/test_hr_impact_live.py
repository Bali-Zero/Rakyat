"""The production HTTP handlers read live business rows. No member submission is needed."""

import json
import os
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import hr_impact as api
from backend.app.services.hr import impact
from backend.app.services.hr import impact_native as native
from backend.app.services.hr import impact_observations as feeds
from backend.app.services.hr.impact import BALI
from backend.app.services.hr.impact_rules import RULES
from backend.services.lead_capture.source import LeadSource
from backend.services.lead_capture.whatsapp_deeplink import build_whatsapp_url

MONTH = "2027-01"
START = date(2027, 1, 1)
STAMP = datetime(2027, 1, 20, 12, tzinfo=BALI)
OWNER = "reviewer@example.test"
MEMBER = "participant@example.test"


@pytest_asyncio.fixture
async def live_db():
    # The handlers own their transactions. No real tables are visible on this connection.
    db = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        await db.execute("SET search_path TO pg_temp,pg_catalog")
        yield db
    finally:
        await db.close()


def study(code="PROJECT0001", **details):
    return dict(benefit=code, approved="2026-11-10", max_age_hours=48, minimum=1, **details)


_WORKFLOW_TABLE = """
        CREATE TEMP TABLE workflow_analytics (
          id bigserial PRIMARY KEY, workflow_id text DEFAULT gen_random_uuid()::text, workflow_type text, source text, steps_count int,
          execution_time_ms int, timestamp timestamptz DEFAULT clock_timestamp(), query text, user_email text,
          workflow_name text, steps_json jsonb, confidence float8);
"""

SPEED = study(baseline="2026-12-01", workflow="journey", engine="server", steps=3)


@asynccontextmanager
async def clients(db, monkeypatch, sources, targets=None):
    from pathlib import Path

    await db.execute("""
        CREATE TEMP TABLE team_members(id varchar(36) PRIMARY KEY, email text, role text, active bool);
        INSERT INTO team_members VALUES
        ('owner','reviewer@example.test','admin',true),('member','participant@example.test','consultant',true);

    """)
    root = Path(__file__).parents[2] / "db/migrations_v2"
    await db.execute(_WORKFLOW_TABLE)
    for name in (
        "479_hr_impact_proofs.sql",
        "481_hr_impact_observations.sql",
        "482_workflow_timing_origin.sql",
    ):
        sql = (root / name).read_text().split("-- === ROLLBACK ===")[0]
        await db.execute(sql.replace("CREATE TABLE IF NOT EXISTS", "CREATE TEMP TABLE"))
    clock = [STAMP]
    monkeypatch.setenv("KITA_IMPACT_PAIR", "owner,member")
    monkeypatch.setenv("KITA_IMPACT_START", START.isoformat())
    monkeypatch.setenv("KITA_IMPACT_UNIT_IDR", "7")
    monkeypatch.setenv("KITA_IMPACT_TARGETS", json.dumps({MONTH: targets or {}}))
    monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: sources}))
    monkeypatch.setattr(impact, "OWNER_EMAILS", {OWNER})
    monkeypatch.setattr(impact, "today", lambda: clock[0].date())
    monkeypatch.setattr(impact, "now_bali", lambda: clock[0], raising=False)
    user = {"user_id": "member", "email": MEMBER, "role": "consultant", "auth_method": "jwt_header"}

    class Pool:
        fetch = db.fetch

        @asynccontextmanager
        async def acquire(self):
            yield db

    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_current_user] = lambda: user
    app.dependency_overrides[api.get_database_pool] = lambda: Pool()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="https://example.test/api/hr/impact/"
    ) as http:
        yield http, user, clock


def item(data, key):
    if key == "innovation":
        return data["award"]
    return next(i for g in data["groups"] for i in g["items"] if i["key"] == key)


async def read(http, month=MONTH):
    response = await http.get(month)
    assert response.status_code == 200, response.text
    return response.json()


async def timing(db, stamp, ms, origin=True):
    await db.execute(
        "INSERT INTO workflow_analytics(workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production) "
        "VALUES ('journey','server',3,$1,$2,$3)",
        ms,
        stamp,
        origin,
    )


@pytest.mark.asyncio
async def test_view_only_pair_reads_real_activity_without_enrolment(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        active_plan = (await read(http))["plan"]
        monkeypatch.setenv("KITA_IMPACT_VIEW_PAIR", "owner,member")
        for name in ("PAIR", "START", "COHORTS", "TARGETS"):
            assert (await http.get("current")).status_code == 404
            monkeypatch.delenv("KITA_IMPACT_" + name)

        data = await read(http, "current")
        assert data["plan"] != active_plan and data["view_only"]
        assert item(data, "speed")["related"] is None
        assert "context" not in data
        await timing(live_db, STAMP - timedelta(days=1), 100)
        for owner in (False, True):
            if owner:
                user.update(user_id="owner", email=OWNER, role="admin")
            response = await http.get(MONTH)
            assert response.headers["Cache-Control"] == "private, no-store"
            report = response.json()
            assert report["owner"] is owner and report["view_only"]
            assert report["months"] == [MONTH] and report["revision"] == 0
            assert report["amount"] is report["provisional"] is None
            assert not report["can_sign"] and report["cap"] > 0
            assert item(report, "speed")["related"] == "Workflow timings"
            items = [i for group in report["groups"] for i in group["items"]]
            assert len(items) == len(RULES) - 1 and len(report["groups"]) == 6
            assert all(i["steps"] and not i["actions"] for i in [*items, report["award"]])
            for action in ("submit", "sign", "verify", "release", "dispute", "reject"):
                assert (await http.post(MONTH, json={"action": action})).status_code == 404
            assert (await http.post(MONTH, content=b"invalid")).status_code == 404

        clock[0] = STAMP.replace(month=2, day=1)
        assert (await read(http, "current"))["months"] == ["2027-02"]
        assert (await http.get(MONTH)).status_code == 422
        for field, value in (
            ("user_id", "other"),
            ("email", MEMBER),
            ("role", "client"),
            ("auth_method", "api_key"),
            ("assistant_boundary", "team"),
        ):
            with monkeypatch.context() as patch:
                patch.setitem(user, field, value)
                assert (await http.get("current")).status_code == 404
        await live_db.execute("UPDATE team_members SET active=false WHERE id='member'")
        assert (await http.get("current")).status_code == 404
        assert await live_db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0
        assert await live_db.fetchval("SELECT count(*) FROM hr_impact_observations") == 0


@pytest.mark.asyncio
async def test_view_only_never_inherits_an_active_statement(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {}) as (http, user, _):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        body = decision(
            await read(http),
            "submit",
            metric="initiative",
            source="Source00001",
            benefits=["Result00001"],
            values={"n": 7, "benefited": 1},
        )
        assert (await http.post(MONTH, json=body)).status_code == 200
        for name in ("PAIR", "START", "COHORTS", "TARGETS"):
            monkeypatch.delenv("KITA_IMPACT_" + name)
        for pair in ("", "owner", "owner,owner", "member,owner", "owner,member,other"):
            monkeypatch.setenv("KITA_IMPACT_VIEW_PAIR", pair)
            assert (await http.get("current")).status_code == 404
        monkeypatch.setenv("KITA_IMPACT_VIEW_PAIR", "owner,member")
        for is_owner in (False, True):
            if is_owner:
                owner(user)
            assert (await http.get("current")).status_code == 409
            assert (await http.post(MONTH, json=body)).status_code == 404
        assert await live_db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 1


@pytest.mark.asyncio
async def test_upstream_alone_changes_estimate(live_db, monkeypatch):
    db_tx = live_db
    async with clients(db_tx, monkeypatch, {"speed": SPEED}) as (http, _, _):
        empty = await read(http)
        assert empty["provisional"] is None
        await timing(db_tx, STAMP.replace(month=12, year=2026), 300)
        await timing(db_tx, STAMP, 100)
        measured = await read(http)
        assert measured["provisional"] == 35
        assert measured["amount"] is None
        assert item(measured, "speed")["actions"] == ["dispute"]
        await timing(db_tx, STAMP, 800)
        assert (await read(http))["provisional"] == 0
        assert await db_tx.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


SERVICE = "example"
BASE = "2026-12-01"
PRE = STAMP.replace(year=2026, month=12)
CLOSE = datetime(2027, 2, 1, tzinfo=BALI)
REGISTRATION = study("REGISTER001", baseline=BASE, service=SERVICE)
PORTAL = study("PORTAL00001", baseline=BASE, service=SERVICE)
GOALS = {"completion": [0, 5000], "usage": [0, 5000]}


def owner(user):
    user.update(user_id="owner", email=OWNER, role="admin")


def member(user):
    user.update(user_id="member", email=MEMBER, role="consultant")


def decision(data, action, key="", **kw):
    values = {
        "plan": data["plan"],
        "revision": data["revision"],
        "metric": key,
        "action": action,
        "attested": action != "dispute",
    }
    if key:
        values["reading"] = item(data, key)["reading"]["token"]
    if action == "reject":
        values["reason"] = "source"
    if action == "dispute":
        values["reason"] = "calculation"
    return {**values, **kw}


async def post(http, payload, status=200):
    response = await http.post(MONTH, json=payload)
    assert response.status_code == status, response.text
    return response.json()


@pytest_asyncio.fixture
async def bonus_db(live_db, monkeypatch):
    """Private schema for the calendar function. The ledger and cards are temporary."""
    from pathlib import Path
    from unittest.mock import AsyncMock
    from uuid import uuid4

    db = live_db
    schema = "test_impact_" + uuid4().hex
    await db.execute(f"CREATE SCHEMA {schema}")
    try:
        await db.execute(f"SET search_path TO {schema},pg_temp,pg_catalog")
        await db.execute("""
            CREATE TEMP TABLE hr_employees(id int PRIMARY KEY, team_member_id varchar(36),
                profile jsonb DEFAULT '{}', is_active bool DEFAULT true);
            INSERT INTO hr_employees (id,team_member_id) VALUES (1,'owner'),(2,'member');
            CREATE TEMP TABLE hr_bonus_ledger(id bigserial PRIMARY KEY, employee_id integer NOT NULL,
                practice_type_code varchar(64) NOT NULL, amount_idr bigint NOT NULL,
                status varchar(24) NOT NULL, awarded_at timestamptz NOT NULL,
                awarded_by varchar(36), approved_by varchar(36), approved_at timestamptz,
                source text NOT NULL, reason text, created_by text, practice_id int,
                payroll_period_id int, bonus_run_id date, client_request_id uuid, deferred_from date);
            CREATE TEMP TABLE hr_bonus_runs(bonus_month date PRIMARY KEY);
            CREATE FUNCTION hr_bonus_month_closed(date) RETURNS boolean LANGUAGE sql STABLE AS
                $$SELECT EXISTS (SELECT 1 FROM hr_bonus_runs WHERE bonus_month=$1)$$;
        """)
        path = Path(__file__).parents[2] / "db/migrations_v2/487_hr_impact_bonus.sql"
        sql = path.read_text().split("-- === ROLLBACK ===")[0]
        async with db.transaction():
            await db.execute(sql)
        assert await db.fetchval("SELECT hr_bonus_month_closed($1)", START) is False
        monkeypatch.setattr(api, "invalidate_cache", AsyncMock())
        yield db
    finally:
        await db.execute(f"DROP SCHEMA {schema} CASCADE")


@asynccontextmanager
async def monthly_result(db, monkeypatch, *, monthly=True):
    from backend.app.services.hr import impact_records

    async with clients(db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        clock[0] = STAMP.replace(month=2)
        viewer = await impact.viewer(user, db)
        monkeypatch.setenv("KITA_IMPACT_BONUS_PILOT", impact_records.pilot(viewer))
        for key, facts in [
            ("innovation", {"gross": 3500, "delivery": 0, "upkeep": 0}),
            ("initiative", {"n": 7, "benefited": 1}),
        ]:
            if key == "initiative" and not monthly:
                continue
            member(user)
            proof = {
                "metric": key,
                "source": f"Source{key}",
                "benefits": [f"Result{key}"],
                "values": facts,
            }
            await post(http, decision(await read(http), "submit", **proof))
            owner(user)
            await post(http, decision(await read(http), "verify", **proof))
        yield http, user, await read(http)


@pytest.mark.asyncio
async def test_owner_confirmation_books_the_month_in_the_normal_ledger_once(bonus_db, monkeypatch):
    db = bonus_db
    async with monthly_result(db, monkeypatch) as (http, user, verified):
        quote = {"month": MONTH, "amount_idr": 70}
        assert verified["bonus"] == {**quote, "status": "ready"}
        assert verified["amount"] == 70 and verified["award"]["amount"] == 140
        sign = decision(verified, "sign", bonus=quote)
        member(user)
        assert "bonus" not in await read(http)
        await post(http, sign, 403)
        owner(user)
        await post(http, decision(verified, "sign"), 409)
        await post(http, {**sign, "bonus": {**quote, "amount_idr": 210}}, 409)
        await post(http, {**sign, "bonus": {**quote, "employee_id": 1}}, 422)
        assert await db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 0
        await post(http, sign)
        await post(http, sign, 409)
        api.invalidate_cache.assert_awaited_once_with("zantara:hr_bonuses:*")
        [row] = await db.fetch("SELECT * FROM hr_bonus_ledger")
        assert row["employee_id"] == 2 and row["amount_idr"] == 70
        assert row["source"] == "impact" and row["practice_type_code"] == "my_impact"
        assert row["impact_period"] == START and row["approved_by"] == "owner"
        assert (
            row["status"] == "approved" and row["bonus_run_id"] is row["payroll_period_id"] is None
        )
        assert row["awarded_at"].astimezone(BALI).date() == date(2027, 1, 31)
        member(user)
        assert (await read(http))["bonus"] == {**quote, "status": "approved", "run": None}
        await db.execute("UPDATE hr_bonus_ledger SET status='paid',bonus_run_id='2027-02-01'")
        assert (await read(http))["bonus"] == {**quote, "status": "paid", "run": "2027-02"}
        await db.execute(
            "INSERT INTO team_members VALUES ('reader','reader@example.test','admin',true)"
        )
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        user.update(user_id="reader", email="reader@example.test", role="admin")
        summary = await read(http)
        assert summary["observer"] and summary["amount"] == 70 and summary["bonus_enabled"]
        assert "bonus" not in summary and "bonus_id" not in json.dumps(summary)
        await post(http, sign, 404)


@pytest.mark.asyncio
async def test_stale_grant_does_not_substitute_a_simulation_for_an_approval(bonus_db, monkeypatch):
    async with monthly_result(bonus_db, monkeypatch) as (http, user, verified):
        monkeypatch.setenv("KITA_IMPACT_BONUS_PILOT", "different-pilot")
        quote = {"month": MONTH, "amount_idr": 70}
        await post(http, decision(verified, "sign", bonus=quote), 409)
        statement = await read(http)
        assert "bonus" not in statement and statement["can_sign"]
        assert await bonus_db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 0


@pytest.mark.asyncio
async def test_impact_reaches_member_and_bonus_run_but_never_salary(bonus_db, monkeypatch):
    from pathlib import Path

    from backend.app.services.hr import hr_service as hr

    db = bonus_db
    await db.execute("""
        ALTER TABLE hr_bonus_runs ADD status text, ADD approved_by text, ADD paid_by text;
        INSERT INTO hr_bonus_runs(bonus_month,status) VALUES ('2026-11-01','paid'),('2026-12-01','paid');
        CREATE TEMP TABLE practice_visa_followups(practice_id int, due_on date);
        CREATE TEMP TABLE hr_delivery_bonus_events(practice_id int);
        CREATE TEMP TABLE hr_visa_bonus_hold_periods(practice_id int PRIMARY KEY,bonus_run_id date);
        CREATE TEMP TABLE hr_visa_bonus_obligations(practice_id int, employee_id int, due_on date,
            bound_period_id int,bound_run_month date,payout_from_month date);
        CREATE TEMP TABLE hr_bonus_deferral_causes(bonus_id bigint, practice_id int);
        CREATE TEMP TABLE hr_editorial_entries(decision text,published_on date);
        CREATE TEMP TABLE hr_payroll_periods(status text,period_start date);
        CREATE FUNCTION hr_bonus_run_first_month() RETURNS date LANGUAGE sql IMMUTABLE
        AS $$SELECT '2026-11-01'::date$$;
    """)
    path = Path(__file__).parents[2] / "db/migrations_v2/399_bonus_run_payment.sql"
    functions = path.read_text().split("-- === ROLLBACK ===")[0]
    await db.execute(
        functions[functions.index("CREATE OR REPLACE FUNCTION hr_visa_holds_for_period") :]
    )

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield db

    service = hr.HRService(Pool())
    monkeypatch.setattr(hr, "business_today", lambda: date(2027, 2, 8))
    async with monthly_result(db, monkeypatch) as (http, user, data):
        await post(http, decision(data, "sign", bonus={"month": MONTH, "amount_idr": 70}))
        from backend.app.routers import hr as hr_routes

        await db.execute("""
            ALTER TABLE team_members ADD full_name text, ADD department text;
            CREATE TEMP TABLE practices(id int, status text, client_id int);
            CREATE TEMP TABLE clients(id int, full_name text);
        """)
        result = await hr_routes.list_bonuses(2, "approved", 1, 2027, user, Pool())
        assert result["count"] == 1 and result["bonuses"][0]["source"] == "impact"
        [slip] = await db.fetch(service._MY_BONUSES_SQL, 2, 2027)
        assert slip["practice_type_code"] == "my_impact" and slip["amount_idr"] == 70
        assert not await db.fetch("SELECT * FROM hr_payroll_bonus_inputs($1,1,$2)", START, START)
        with pytest.raises(hr.BonusRunRefusedError, match="changed"):
            await service.approve_bonus_run(
                START, "owner", expected_approved_idr=0, expected_pending=0
            )
        run = await service.approve_bonus_run(
            START, "owner", expected_approved_idr=70, expected_pending=0
        )
        assert (run["reserved_count"], run["reserved_idr"]) == (1, 70)
        paid = await service.mark_bonus_run_paid(START, "owner")
        assert (paid["paid_count"], paid["paid_idr"]) == (1, 70)
        member(user)
        assert (await read(http))["bonus"]["status"] == "paid"
        assert not await db.fetch("SELECT * FROM hr_bonus_run_inputs($1,$2)", START, START)
        assert await db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 1


@pytest.mark.asyncio
async def test_closed_run_requotes_and_ineligible_card_cannot_be_signed(bonus_db, monkeypatch):
    db = bonus_db
    async with monthly_result(db, monkeypatch) as (http, _, data):
        quote = {"month": MONTH, "amount_idr": 70}
        await db.execute("INSERT INTO hr_bonus_runs VALUES ('2027-01-01')")
        await post(http, decision(data, "sign", bonus=quote), 409)
        assert (await read(http))["bonus"]["month"] == "2027-02"
        updated = decision(data, "sign", bonus={**quote, "month": "2027-02"})
        await db.execute("UPDATE hr_employees SET profile = '{\"on_payroll\":false}' WHERE id=2")
        await post(http, updated, 409)
        assert await db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 0
        await db.execute("UPDATE hr_employees SET profile='{}'")
        await post(http, updated)
        row = await db.fetchrow("SELECT * FROM hr_bonus_ledger")
        assert row["impact_period"] == START
        assert row["awarded_at"].astimezone(BALI).date() == date(2027, 2, 1)


@pytest.mark.asyncio
async def test_impact_rollback_preserves_history_and_refuses_posted_results(bonus_db, monkeypatch):
    from pathlib import Path

    db = bonus_db
    migration = Path(__file__).parents[2] / "db/migrations_v2/487_hr_impact_bonus.sql"
    forward, rollback = migration.read_text().split("-- === ROLLBACK ===")
    await db.execute("""INSERT INTO hr_bonus_ledger
        (employee_id, practice_type_code, amount_idr, status, awarded_at, source, reason)
        VALUES (1, 'manual', 15, 'approved', now(), 'manual', 'other')""")
    for sql in (rollback, forward):
        async with db.transaction():
            await db.execute(sql)
        assert await db.fetchval("SELECT sum(amount_idr) FROM hr_bonus_ledger") == 15

    async with monthly_result(db, monkeypatch) as (http, user, data):
        await post(http, decision(data, "sign", bonus={"month": MONTH, "amount_idr": 70}))
        with pytest.raises(asyncpg.RaiseError, match="Preserve posted"):
            async with db.transaction():
                await db.execute(rollback)
        for sql in (
            "UPDATE hr_bonus_ledger SET status='pending' WHERE source='impact'",
            "UPDATE hr_bonus_ledger SET payroll_period_id=1 WHERE source='impact'",
            "UPDATE hr_bonus_ledger SET impact_period=NULL WHERE source='impact'",
            "UPDATE hr_bonus_ledger SET amount_idr=0 WHERE source='impact'",
        ):
            with pytest.raises(asyncpg.CheckViolationError):
                await db.execute(sql)
        member(user)
        assert (await read(http))["bonus"]["amount_idr"] == 70
        await db.execute("UPDATE hr_bonus_ledger SET awarded_at=awarded_at+interval '1 month'")
        assert (await http.get(MONTH)).status_code == 409


@pytest.mark.asyncio
async def test_signed_bonus_does_not_turn_into_a_simulation_if_its_link_changes(
    bonus_db, monkeypatch
):
    async with monthly_result(bonus_db, monkeypatch) as (http, user, data):
        await post(http, decision(data, "sign", bonus={"month": MONTH, "amount_idr": 70}))
        member(user)
        for facts in ({"bonus_id": 123, "month": "2027-02", "amount_idr": 70}, {}):
            await bonus_db.execute(
                "UPDATE hr_impact_proofs SET facts=$1::jsonb WHERE action='sign'", json.dumps(facts)
            )
            assert (await http.get(MONTH)).status_code == 409
        assert await bonus_db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 1


@pytest.mark.asyncio
async def test_award_is_outside_the_monthly_ledger(bonus_db, monkeypatch):
    async with monthly_result(bonus_db, monkeypatch, monthly=False) as (http, _, data):
        assert data["award"]["amount"] == 140 and "bonus" not in data
        await post(http, decision(data, "sign"))
        signed = await read(http)
        assert signed["signed_at"] and signed["bonus_enabled"] and "bonus" not in signed
        assert not await bonus_db.fetchval("SELECT count(*) FROM hr_bonus_ledger")


@pytest.mark.asyncio
async def test_no_ledger_entry_survives_a_signature_failure(bonus_db, monkeypatch):
    async with monthly_result(bonus_db, monkeypatch) as (http, _, data):
        await bonus_db.execute("ALTER TABLE hr_impact_proofs ADD CHECK (action <> 'sign')")
        await post(http, decision(data, "sign", bonus={"month": MONTH, "amount_idr": 70}), 503)
        assert not await bonus_db.fetchval("SELECT count(*) FROM hr_bonus_ledger")
        assert not (await read(http))["signed_at"]


@pytest.mark.asyncio
async def test_observer_sees_live_amount_without_automatic_source_or_token(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"speed": SPEED}) as (http, user, _):
        await live_db.execute(
            "INSERT INTO team_members VALUES ('reader','reader@example.test','team',true)"
        )
        await timing(live_db, PRE, 300)
        await timing(live_db, STAMP, 100)
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        user.update(user_id="reader", email="reader@example.test", role="team")
        data = await read(http)
        assert data["provisional"] == 35 and data["automatic"] == 1
        entry = item(data, "speed")
        assert not entry["actions"] and not entry["values"] and "reading" not in entry
        for patch in (
            {"allowed_boundaries": []},
            {"auth_method": "internal_key"},
            {"role": "client"},
        ):
            assert await impact.viewer({**user, **patch}, live_db) is None
        assert await impact.viewer(user, live_db, lock_accounts=True) is None
        await live_db.execute("UPDATE team_members SET role='client' WHERE id='reader'")
        assert (await http.get(MONTH)).status_code == 404


@pytest.mark.asyncio
async def test_bound_observer_reads_summaries_only(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        clock[0] = STAMP.replace(month=2)
        await live_db.execute(
            "INSERT INTO team_members VALUES ('reader','reader@example.test','admin',true)"
        )
        claim = {
            "metric": "initiative",
            "source": "Source00001",
            "benefits": ["Result00001"],
            "values": {"n": 7, "benefited": 1},
        }
        await post(http, decision(await read(http), "submit", **claim))
        plan = (await read(http))["plan"]
        user.update(user_id="reader", email="reader@example.test", role="admin")
        for grant in (
            "",
            "reader",
            "other,member,reader",
            "member,owner,reader",
            "owner,member,reader,x",
        ):
            monkeypatch.setenv("KITA_IMPACT_OBSERVER", grant)
            assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        reader = user.copy()
        data = await read(http)
        assert data["observer"] and not data["owner"] and not data["can_sign"]
        assert not data["plan"] and "context" not in data and "Source00001" not in json.dumps(data)
        for entry in [data["award"], *(i for g in data["groups"] for i in g["items"])]:
            assert not entry["actions"] and not entry["history"] and not entry["source"]
            assert entry["values"] is None and "reading" not in entry and "related" not in entry
        for action in ("submit", "verify", "release", "sign", "reject", "dispute"):
            await post(http, decision(data, action, plan=plan, **claim), 404)
        assert (await http.post(MONTH, content=b"not json")).status_code == 404
        owner(user)
        before = await read(http)
        assert before["plan"] == plan and before["revision"] == 1
        await post(http, decision(before, "verify", **claim))
        await post(http, decision(await read(http), "sign"))
        user.update(reader)
        signed = await read(http)
        assert signed["signed_at"] and signed["amount"] == 70
        assert item(signed, "initiative")["amount"] == 70
        assert item(signed, "initiative")["values"] is None
        user["email"] = MEMBER
        assert (await http.get(MONTH)).status_code == 404
        user.update(reader)
        await live_db.execute("UPDATE team_members SET active=false WHERE id='reader'")
        assert (await http.get(MONTH)).status_code == 404
        member(user)
        assert (await read(http))["amount"] == 70
        await live_db.execute("UPDATE team_members SET active=true WHERE id='reader'")
        user.update(reader)
        monkeypatch.delenv("KITA_IMPACT_OBSERVER")
        assert (await http.get(MONTH)).status_code == 404


@pytest.mark.asyncio
async def test_observer_cannot_follow_a_disabled_pilot_or_inactive_member(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"speed": SPEED}) as (http, user, _):
        await live_db.execute(
            "INSERT INTO team_members VALUES ('reader','reader@example.test','team',true)"
        )
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        user.update(user_id="reader", email="reader@example.test", role="team")
        assert (await read(http))["observer"]
        await live_db.execute("UPDATE team_members SET active=false WHERE id='member'")
        assert (await http.get(MONTH)).status_code == 404
        await live_db.execute("UPDATE team_members SET active=true WHERE id='member'")
        for setting in ("PAIR", "START", "TARGETS", "COHORTS"):
            monkeypatch.delenv("KITA_IMPACT_" + setting)
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv("KITA_IMPACT_VIEW_PAIR", "owner,member")
        assert (await http.get(MONTH)).status_code == 404
        member(user)
        assert (await read(http))["view_only"]


@pytest.mark.asyncio
async def test_only_the_owner_can_return_unused_evidence_for_another_month(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        clock[0] = STAMP.replace(month=3)
        target = "2027-02"
        key = "initiative"
        proof = {
            "source": "Source00001",
            "benefits": ["Result00001", "Result00002"],
            "values": {"n": 7, "benefited": 1},
        }

        async def act(month, action, expected=200, **fields):
            data = await read(http, month)
            body = decision(
                data, action, metric=fields.pop("metric", "" if action == "sign" else key), **fields
            )
            res = await http.post(month, json=body)
            assert res.status_code == expected, res.text

        await act(MONTH, "submit", **proof)
        owner(user)
        await act(MONTH, "reject", reason="period")
        rejected = await read(http)
        member(user)
        await act(target, "submit", 409, **proof)
        assert item(rejected, key)["actions"] == ["release"]
        await act(MONTH, "release", 403)
        owner(user)
        await act(MONTH, "release", 422, attested=False)
        await act(MONTH, "release", 422, **proof)
        await act(MONTH, "release", 409, revision=1)
        await act(MONTH, "release")
        await act(MONTH, "release", 409)
        returned = await read(http)
        assert item(returned, key)["state"] == "rejected"
        assert returned["amount"] is None
        assert item(returned, key)["history"][-1]["by"] == "Owner"
        assert "correction" in item(returned, key)["history"][-1]["reason"].lower()
        member(user)
        for changed in [
            {"source": "Source00002"},
            {"benefits": ["Result00001"]},
            {"benefits": ["Result00002", "Result00003"]},
            {"source": "Result00001", "benefits": ["Source00001", "Result00002"]},
            {"metric": "innovation", "values": {"gross": 2500, "delivery": 10, "upkeep": 2}},
        ]:
            await act(target, "submit", 409, **{**proof, **changed})
        await act(target, "submit", 422, **proof, reason="refiled")
        await act(target, "submit", **{**proof, "benefits": ["result00002", "result00001"]})
        pending = await read(http, target)
        entry = item(pending, key)
        assert entry["state"] == "pending" and pending["provisional"] is None
        assert MONTH in entry["history"][0]["reason"] and entry["history"][0]["by"] == "Member"
        assert target in item(await read(http), key)["correction"]
        await act(MONTH, "submit", 409, **proof)
        await act(MONTH, "dispute", 409, reason="correction", attested=True)
        await act("2027-03", "submit", 409, **proof)
        owner(user)
        await act(target, "verify", 409, **{**proof, "values": {"n": 9, "benefited": 0}})
        await act(target, "verify", **proof)
        await act(target, "sign")
        await act(MONTH, "sign")
        assert (await read(http, target))["amount"] == 70
        assert (await read(http))["amount"] is None
        await act(MONTH, "release", 409)
        assert await live_db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 7


async def schemas(db):
    await db.execute("""
      CREATE TEMP TABLE clients(id int PRIMARY KEY,uuid uuid DEFAULT gen_random_uuid(),
        deleted_at timestamptz,created_at timestamptz,first_contact_date timestamptz,
        status text DEFAULT 'active', phone_normalized text, tags text[],
        lead_source text, lead_metadata jsonb);
      CREATE TEMP TABLE practice_types(id int PRIMARY KEY,code text);
      INSERT INTO practice_types VALUES (1,'example'),(2,'unrelated');
      CREATE TEMP TABLE practices(id int PRIMARY KEY,client_id int,practice_type_id int DEFAULT 1,
        created_at timestamptz,updated_at timestamptz,client_visible bool DEFAULT true,status text DEFAULT 'on_process',
        payment_status text DEFAULT 'unpaid',paid_amount numeric DEFAULT 0);
      CREATE TEMP TABLE documents(id serial,practice_id int,client_id int,created_at timestamptz,
        uploaded_source text DEFAULT 'client',deleted_at timestamptz,is_archived bool,
        client_visible bool DEFAULT true,file_id text DEFAULT 'stub',file_url text,file_size_kb int DEFAULT 1,
        status text DEFAULT 'received');
      CREATE TEMP TABLE client_invitations(id serial,client_id int,created_at timestamptz,
        used_at timestamptz,expires_at timestamptz);
      CREATE TEMP TABLE invoices(id int PRIMARY KEY,client_id int,practice_id int UNIQUE,
        amount_idr numeric DEFAULT 1,paid_amount_idr numeric DEFAULT 1,pph_expected_idr numeric,
        paid_date timestamptz,created_at timestamptz);
      CREATE TEMP TABLE reconciliation_log(id bigserial PRIMARY KEY, invoice_ids jsonb,practice_id int,
        status_before text DEFAULT 'unpaid',status_after text DEFAULT 'paid',reversal_of_id bigint,
        amount_applied_idr bigint DEFAULT 1,confirmed_at timestamptz,note text);
      CREATE TEMP TABLE practice_status_log(practice_id int,changed_at timestamptz,new_status text,old_status text);
      CREATE TEMP TABLE practice_delivery_completions(practice_id int PRIMARY KEY,service_code text NOT NULL,
        delivered_at timestamptz NOT NULL);
      CREATE TEMP TABLE lead_intents(id text PRIMARY KEY,context jsonb,source text,created_at timestamptz,
        whatsapp_url text DEFAULT 'opaque',matched_client_id text,matched_at timestamptz,expires_at timestamptz);
      CREATE TEMP TABLE funnel_sessions(session_id text PRIMARY KEY,converted_to_client_id uuid);
      CREATE TEMP TABLE funnel_attributions(session_id text,client_id uuid,first_funnel text,
        first_touch_at timestamptz,converted_at timestamptz);
      CREATE TEMP TABLE portal_messages(created_at timestamptz,direction text,client_id int);
    """)


async def practice(db, i, stamp):
    await db.execute(
        "INSERT INTO clients(id,created_at,phone_normalized) VALUES($1,$2,$3)",
        i,
        stamp,
        f"contact-{i}",
    )
    await db.execute("INSERT INTO practices(id,client_id,created_at) VALUES($1,$1,$2)", i, stamp)


async def invite(db, i, stamp, used=None):
    await db.execute(
        """
        INSERT INTO client_invitations(client_id,created_at,used_at,expires_at)
        VALUES ($1,$2,$3,$2::timestamptz+interval '3 days')
    """,
        i,
        stamp,
        used,
    )


async def upload(db, i, stamp):
    await db.execute(
        "INSERT INTO documents(client_id,practice_id,created_at) VALUES($1,$1,$2)", i, stamp
    )


@pytest.mark.asyncio
async def test_upload_preview_tracks_eligible_clients_without_assigning_a_measure(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        await schemas(db)
        await practice(db, 1, PRE)
        await practice(db, 2, STAMP)
        await practice(db, 3, STAMP)
        await practice(db, 4, STAMP)
        await practice(db, 5, STAMP + timedelta(seconds=1))
        await db.execute("UPDATE practices SET practice_type_id=2 WHERE id=3")
        await db.execute("UPDATE clients SET tags=ARRAY['test'] WHERE id=4")
        owner(user)
        before = await read(http)
        pilot = api.impact_records.pilot(await impact.viewer(user, db))
        name = "KITA_IMPACT_USAGE_PREVIEW"
        setting = f"{pilot},{MONTH},{BASE},{SERVICE}"
        monkeypatch.setenv(name, setting)
        data = await read(http, "current")
        assert data.pop("usage_preview") == {
            "service": SERVICE,
            "baseline": ["2026-12-01", "2026-12-31"],
            "before": [0, 1],
            "current": [0, 1],
        }
        assert data == before
        for _ in range(2):
            await upload(db, 2, STAMP)
        after = await read(http)
        assert after["usage_preview"]["current"] == [1, 1]
        assert after["automatic"] == after["pending"] == 0
        assert after["amount"] is None and after["provisional"] is None
        assert after["plan"] == before["plan"]
        assert not item(after, "usage")["actions"]
        member(user)
        assert "usage_preview" not in await read(http)
        await db.execute(
            "INSERT INTO team_members VALUES ('reader','reader@example.test','team',true)"
        )
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        user.update(user_id="reader", email="reader@example.test", role="team")
        assert "usage_preview" not in await read(http)
        owner(user)
        clock[0] = CLOSE
        assert "usage_preview" not in await read(http)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_upload_preview_fails_closed_without_blocking_the_statement(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {}) as (http, user, _):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        owner(user)
        pilot = api.impact_records.pilot(await impact.viewer(user, db))
        name = "KITA_IMPACT_USAGE_PREVIEW"
        setting = f"{pilot},{MONTH},{BASE},{SERVICE}"
        monkeypatch.setenv(name, setting)
        # Missing documents must roll back only the optional read.
        assert "usage_preview" not in await read(http)
        await schemas(db)
        await practice(db, 1, PRE)
        await practice(db, 2, STAMP)
        await db.execute("UPDATE clients SET tags=ARRAY['qa'] WHERE id=1")
        assert "usage_preview" not in await read(http)
        await db.execute("UPDATE clients SET tags=NULL")
        assert "usage_preview" in await read(http)
        for bad in (
            setting + ",extra",
            setting.replace(pilot, "f" * 64),
            setting.replace(MONTH, "2027-02"),
            setting.replace(BASE, "2026-12-02"),
            setting.replace(BASE, "2026-02-31"),
            setting.replace(BASE, "2024-01-01"),
            setting.replace(SERVICE, "wrong service"),
        ):
            monkeypatch.setenv(name, bad)
            assert "usage_preview" not in await read(http)
        monkeypatch.setenv(name, setting)
        monkeypatch.setenv("KITA_IMPACT_TARGETS", json.dumps({MONTH: GOALS}))
        assert "usage_preview" not in await read(http)
        monkeypatch.setenv("KITA_IMPACT_TARGETS", "{}")
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: {"usage": PORTAL}}))
        assert "usage_preview" not in await read(http)
        monkeypatch.setenv("KITA_IMPACT_COHORTS", "{}")
        member(user)
        await post(
            http,
            decision(
                await read(http),
                "submit",
                metric="initiative",
                source="Source00001",
                benefits=["Result00001"],
                values={"n": 7, "benefited": 1},
            ),
        )
        owner(user)
        locked = await read(http)
        assert locked["revision"] == 1 and "usage_preview" not in locked
        monkeypatch.delenv(name)
        assert await read(http) == locked


def opening_grant(study, goal=(0, 2500)):
    from backend.app.services.hr.impact_cohorts import Cohort

    return impact.digest(
        [
            "opening-usage-v1",
            impact.VERSION,
            ["owner", "member"],
            7,
            "2027-01-10",
            goal,
            Cohort.model_validate(study).model_dump(),
        ]
    )


@pytest.mark.asyncio
async def test_opening_usage_requires_a_separate_exact_confirmation(live_db, monkeypatch):
    source = dict(PORTAL, approved="2027-01-11", minimum=4)
    name = "KITA_IMPACT_USAGE_CONFIRMATION"
    async with clients(live_db, monkeypatch, {"usage": source}, {"usage": [0, 2500]}) as (
        http,
        user,
        clock,
    ):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        # A read-only preview or an absent or mismatched confirmation never suffices.
        monkeypatch.setenv("KITA_IMPACT_USAGE_PREVIEW", f"preview,{MONTH},{BASE},{SERVICE}")
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(name, opening_grant(source, (0, 5000)))
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(name, opening_grant(source))
        clock[0] = STAMP.replace(day=10)
        assert (await http.get(MONTH)).status_code == 404
        clock[0] = STAMP.replace(day=11)
        assert (await impact.viewer(user, live_db)).cohorts[MONTH]["usage"].minimum == 4
        for field, value in (
            ("UNIT_IDR", "8"),
            ("COHORTS", "{}"),
            ("COHORTS", json.dumps({MONTH: {"usage": dict(source, minimum=1)}})),
            ("COHORTS", json.dumps({MONTH: {"usage": dict(source, service="unrelated")}})),
            ("TARGETS", "{}"),
        ):
            with monkeypatch.context() as change:
                change.setenv(f"KITA_IMPACT_{field}", value)
                assert (await http.get(MONTH)).status_code == 404
        clock[0] = CLOSE
        for month, key, day in (
            (MONTH, "completion", "2027-01-11"),
            (MONTH, "usage", "20270111"),
            (MONTH, "usage", "2027-01-12"),
            (MONTH, "usage", "2027-01-10"),
            ("2027-02", "usage", "2027-02-02"),
        ):
            invalid = dict(source, approved=day)
            monkeypatch.setenv(name, opening_grant(invalid))
            monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({month: {key: invalid}}))
            assert (await http.get(MONTH)).status_code == 404


@pytest.mark.asyncio
async def test_opening_usage_displays_the_rate_but_pays_only_after_review(bonus_db, monkeypatch):
    from backend.app.services.hr import impact_records

    db = bonus_db
    source = dict(PORTAL, approved="2027-01-11", minimum=4)
    async with clients(db, monkeypatch, {"usage": source}, {"usage": [0, 2500]}) as (
        http,
        user,
        clock,
    ):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        monkeypatch.setenv("KITA_IMPACT_USAGE_CONFIRMATION", opening_grant(source))
        viewer = await impact.viewer(user, db)
        assert viewer is not None
        monkeypatch.setenv("KITA_IMPACT_BONUS_PILOT", impact_records.pilot(viewer))
        await schemas(db)
        for i in range(1, 5):
            await practice(db, i, PRE)
        # Outside the partial month and inside the same calendar month.
        await practice(db, 5, STAMP.replace(day=9))
        await upload(db, 5, STAMP.replace(day=9))
        for i in range(6, 9):
            await practice(db, i, STAMP)
        await upload(db, 6, STAMP)
        await upload(db, 6, STAMP)
        report = await read(http)
        partial = item(report, "usage")
        assert partial["rates"] == ["0.00%", "33.33%"]
        assert partial["reading"]["status"] == "small_sample"
        assert partial["state"] == "unavailable" and partial["observed"] is None
        assert partial["amount"] is partial["provisional"] is report["provisional"] is None
        assert "submit" not in partial["actions"]
        assert "1 of 3" in partial["reading"]["detail"] and "4" in partial["measure"]
        assert "1 more eligible client " in partial["reading"]["detail"]
        await post(http, decision(report, "submit", "usage"), 422)
        await upload(db, 1, PRE)
        changed = item(await read(http), "usage")
        # The recount of the earlier period moved (0 of 3 to 1 of 4): shown with both figures, the
        # agreed baseline stays fixed, nothing stops and nothing is paid before the review.
        assert changed["reading"]["status"] == "small_sample"
        assert "now counts 1 of 4" in changed["reading"]["baseline_note"]
        assert "agreed baseline of 0% stays fixed" in changed["reading"]["baseline_note"]
        assert changed["provisional"] is None
        await db.execute("DELETE FROM documents WHERE client_id=1")
        await db.execute("UPDATE clients SET tags=ARRAY['possible test'] WHERE id=8")
        unclear = item(await read(http), "usage")
        assert unclear["reading"]["status"] == "incomplete"
        assert unclear["values"] is unclear["rates"] is None
        await db.execute("UPDATE clients SET tags=NULL WHERE id=8")
        owner(user)
        # A missing contextual table column cannot remove the result.
        assert item(await read(http), "usage")["rates"] == partial["rates"]
        await db.execute("""
            ALTER TABLE team_members ADD linked_client_id int, ADD portal_access boolean;
            INSERT INTO team_members VALUES
              ('reader','reader@example.test','team',true,NULL,NULL),
              ('one',NULL,'client',true,6,true),('two',NULL,'client',true,6,true),
              ('three',NULL,'client',false,7,true),('four',NULL,'client',true,8,false)
        """)
        advisory = item(await read(http), "usage")["reading"]
        assert "enabled for 1 of 3 now" in advisory["detail"]
        assert advisory["token"] == partial["reading"]["token"]
        member(user)
        assert "enabled for" not in item(await read(http), "usage")["reading"]["detail"]
        monkeypatch.setenv("KITA_IMPACT_OBSERVER", "owner,member,reader")
        user.update(user_id="reader", email="reader@example.test", role="team")
        summary = item(await read(http), "usage")
        assert "reading" not in summary and summary["rates"] is summary["values"] is None
        owner(user)
        clock[0] = CLOSE
        small = await read(http)
        await post(http, decision(small, "verify", "usage"), 409)
        await practice(db, 9, STAMP)
        ready = await read(http)
        assert item(ready, "usage")["rates"] == ["0.00%", "25.00%"]
        await db.execute("UPDATE team_members SET portal_access=false WHERE role='client'")
        assert "enabled for 0 of 4 now" in item(await read(http), "usage")["reading"]["detail"]
        assert ready["provisional"] == 35 and ready["amount"] is None
        await post(http, decision(ready, "verify", "usage"))
        checked = await read(http)
        assert checked["bonus"] == {"month": MONTH, "amount_idr": 35, "status": "ready"}
        assert await db.fetchval("SELECT count(*) FROM hr_bonus_ledger") == 0
        approve = decision(checked, "sign", bonus={"month": MONTH, "amount_idr": 35})
        await post(http, approve)
        await post(http, approve, 409)
        assert await db.fetchval("SELECT sum(amount_idr) FROM hr_bonus_ledger") == 35


@pytest.mark.asyncio
async def test_read_only_portal_updates_dispute_review_close_and_freeze(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"completion": REGISTRATION, "usage": PORTAL}, GOALS) as (
        http,
        user,
        clock,
    ):
        await schemas(db)
        assert item(await read(http), "completion")["reading"]["status"] == "empty"
        stamp = CLOSE - timedelta(hours=4)
        clock[0] = stamp
        await practice(db, 1, stamp)
        await invite(db, 1, stamp)
        assert item(await read(http), "completion")["reading"]["status"] == "baseline"
        await practice(db, 2, PRE)
        await invite(db, 2, PRE)
        await practice(db, 3, stamp)
        await invite(db, 3, stamp)
        assert (await read(http))["provisional"] == 0
        await invite(db, 1, stamp, stamp)
        one = await read(http)
        assert one["provisional"] == 35 and one["revision"] == 0
        assert item(one, "completion")["values"] == {"n": 2, "base_n": 1, "before": 0, "after": 1}
        await upload(db, 1, stamp)
        await upload(db, 1, stamp)
        two = await read(http)
        assert two["provisional"] == 70 and two["revision"] == 0
        assert "REGISTER001" not in json.dumps(two) and "example.test" not in json.dumps(two)
        await db.execute("UPDATE documents SET is_archived=true")
        assert (await read(http))["provisional"] == 35
        await db.execute("UPDATE documents SET is_archived=false")
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0
        await post(http, decision(two, "verify", "usage"), 403)
        await post(http, decision(two, "submit", "usage"), 422)
        await post(http, decision(two, "dispute", "usage"))
        await post(http, decision(two, "dispute", "usage"), 409)
        assert (await read(http))["provisional"] == 35
        owner(user)
        await post(http, decision(await read(http), "verify", "completion"), 409)
        clock[0] = CLOSE
        prior = await read(http)
        await db.execute("UPDATE client_invitations SET used_at=created_at WHERE client_id=3")
        await post(http, decision(prior, "verify", "completion"), 409)
        fresh = await read(http)
        await post(http, decision(fresh, "verify", "completion", values={"n": 45}), 422)
        await post(http, decision(fresh, "verify", "completion"))
        await post(http, decision(await read(http), "verify", "usage"))
        checked = await read(http)
        assert checked["can_sign"] and checked["amount"] == 70
        await db.execute("UPDATE documents SET is_archived=true")
        assert (await read(http))["amount"] == 35
        await post(http, decision(checked, "sign"), 409)
        await post(http, decision(await read(http), "verify", "usage"))
        await post(http, decision(await read(http), "sign"))
        signed = await read(http)
        assert signed["amount"] == 35 and signed["provisional"] is None
        assert signed["signed_at"] and not signed["can_sign"]
        await db.execute("UPDATE documents SET is_archived=false")
        await db.execute("UPDATE client_invitations SET used_at=NULL")
        assert (await read(http))["groups"] == signed["groups"]
        await post(http, decision(signed, "sign"), 409)
        member(user)
        assert (await read(http))["amount"] == 35
        await post(http, decision(await read(http), "dispute", "completion"), 409)


@pytest.mark.asyncio
async def test_aging_absence_and_single_source_failure(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED, "completion": REGISTRATION}) as (
        http,
        _,
        clock,
    ):
        await timing(db, PRE, 60)
        await timing(db, STAMP, 30)
        report = await read(http)
        assert item(report, "completion")["reading"]["status"] == "error"
        assert report["provisional"] == 35
        clock[0] = STAMP + timedelta(hours=49)
        assert item(await read(http), "speed")["reading"]["status"] == "delayed"
        clock[0] = STAMP + timedelta(hours=97)
        stale = await read(http)
        assert stale["provisional"] is None and item(stale, "speed")["reading"]["status"] == "stale"
        await schemas(db)
        for i, at in ((1, PRE), (2, clock[0])):
            await practice(db, i, at)
            await invite(db, i, at, at)
        assert item(await read(http), "completion")["reading"]["status"] == "target"
        await db.execute("UPDATE workflow_analytics SET execution_time_ms=NULL")
        assert item(await read(http), "speed")["reading"]["status"] == "incomplete"


ENTRY = {"service": SERVICE, "article": "sample-article", "journey": "visa", "baseline": BASE}
BUYERS = study("CUSTOMER0001", **ENTRY)
STALL = study("SETTLE00001", service=SERVICE)
LEADS = study("ENQUIRIES01", **ENTRY)


async def matched(db, i, stamp):
    sid = f"session-{i}"
    await practice(db, i, stamp)
    await db.execute("INSERT INTO funnel_sessions SELECT $2,uuid FROM clients WHERE id=$1", i, sid)
    await db.execute(
        "INSERT INTO funnel_attributions SELECT $2,uuid,'visa',$3,$3 FROM clients WHERE id=$1",
        i,
        sid,
        stamp,
    )
    return await record_handoff(db, i, sid, stamp, f"li_{i:010d}")


async def record_handoff(db, i, sid, stamp, intent):
    import hashlib

    context = {
        "funnel_session_sha256": hashlib.sha256(sid.encode()).hexdigest(),
        "slug": "sample-article",
    }
    url = build_whatsapp_url(
        source=LeadSource.ARTICLE,
        context_lines=[("Example & context", "A/B + #1 — 100%")],
        result_hash="demo-01",
        lead_intent_id=intent,
        wa_number="000",
    )
    await db.execute(
        """
        INSERT INTO lead_intents(id,context,source,created_at,matched_client_id,matched_at,expires_at,whatsapp_url)
        VALUES ($1,$2::text::jsonb,'article',$3,$4,$3,$3::timestamptz+interval '7 days',$5)
    """,
        intent,
        json.dumps(context),
        stamp,
        str(i),
        url,
    )
    # The matcher merges this receipt into an existing client. Lead source may predate the match.
    metadata = {
        "lead_intent_id": intent,
        "source_app": "article",
        "context": context,
        "utm": None,
        "match_method": "lead_id",
        "matched_at": stamp.astimezone(UTC).isoformat(),
    }
    await db.execute(
        "UPDATE clients SET lead_source='existing',lead_metadata=$2::text::jsonb WHERE id=$1",
        i,
        json.dumps(metadata),
    )
    return hashlib.sha256(f"visit:{intent}".encode()).hexdigest()


async def receipt(db, i, stamp, delivered=None):
    await db.execute("UPDATE practices SET payment_status='paid',paid_amount=1 WHERE id=$1", i)
    await db.execute(
        "INSERT INTO invoices(id,practice_id,client_id,paid_date,created_at) "
        "VALUES($1,$1,$1,$2,$2)",
        i,
        stamp,
    )
    await db.execute(
        "INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at) "
        "VALUES(jsonb_build_array($1::int),$1,$2)",
        i,
        stamp,
    )
    if delivered:
        await completion(db, i, delivered)


async def completion(db, i, at):
    await db.execute(
        "INSERT INTO practice_delivery_completions(practice_id,service_code,delivered_at) "
        "VALUES($1,$2,$3) ON CONFLICT(practice_id) DO NOTHING",
        i,
        SERVICE,
        at,
    )
    await db.execute(
        "INSERT INTO practice_status_log VALUES($1,$2,'completed','on_process')", i, at
    )
    await db.execute("UPDATE practices SET status='completed' WHERE id=$1", i)


async def reverse(db, i, stamp):
    # Restore the money and dates as well as appending the immutable undo.
    await db.execute("UPDATE practices SET payment_status='unpaid',paid_amount=0 WHERE id=$1", i)
    await db.execute("UPDATE invoices SET paid_date=NULL,paid_amount_idr=0 WHERE practice_id=$1", i)
    await db.execute(
        """
      INSERT INTO reconciliation_log(practice_id,reversal_of_id,confirmed_at,status_before,status_after,amount_applied_idr)
      SELECT practice_id,id,$2,status_after,status_before,-amount_applied_idr FROM reconciliation_log WHERE practice_id=$1 AND reversal_of_id IS NULL
    """,
        i,
        stamp,
    )


def observation(i, stamp, **data):
    return {"code": f"MEASURE{i:06}", "at": stamp.isoformat(), "data": data}


async def handoff_sample(db, user, clock):
    await schemas(db)
    control = await matched(db, 15, PRE)
    late = CLOSE - timedelta(hours=4)
    visits = [
        observation(i, PRE, control=i > 10, handoff=control if i == 15 else None)
        for i in range(1, 21)
    ]
    visits += [observation(i + 20, late, control=True, handoff=None) for i in range(1, 11)]
    for i in range(1, 11):
        code = await matched(db, i, late)
        visits.append(observation(i + 30, late, control=False, handoff=code))
        if i <= 5:
            await receipt(db, i, late + timedelta(minutes=30))
    clock[0] = CLOSE
    await feeds.publish(db, await impact.viewer(user, db), MONTH, "leads", CLOSE, 40, visits)


@pytest.mark.asyncio
@pytest.mark.parametrize("person", [5, 9, 15], ids=["settled", "open", "baseline-control"])
async def test_handoff_receipt_required_for_both_windows(live_db, monkeypatch, person):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "leads": LEADS}) as (http, user, clock):
        await handoff_sample(db, user, clock)
        assert (await read(http))["provisional"] == 168
        valid = json.loads(
            await db.fetchval("SELECT lead_metadata FROM clients WHERE id=$1", person)
        )

        async def held(reason):
            data = await read(http)
            for key in ("paid", "leads"):
                row = item(data, key)
                assert row["reading"]["status"] == "handoff", (key, reason)
                assert "WhatsApp" in row["reading"]["detail"]
                assert row["observed"] is None
            assert data["provisional"] is None

        for reason, value in {
            "time only": dict(valid, match_method="phone_window"),
            "absent": None,
            "wrong structure": [valid],
            "boolean": True,
            "empty": {},
            "scalar": 123,
            "text": "lead_id",
            "no method": {k: v for k, v in valid.items() if k != "match_method"},
            "no identifier": {k: v for k, v in valid.items() if k != "lead_intent_id"},
            "wrong identifier": dict(valid, lead_intent_id="li_xxxxxxxxxx"),
            "wrong origin": dict(valid, source_app="other"),
            "wrong context": dict(valid, context={"slug": "sample-article"}),
        }.items():
            await db.execute(
                "UPDATE clients SET lead_metadata=$2::text::jsonb WHERE id=$1",
                person,
                json.dumps(value) if value is not None else None,
            )
            await held(reason)
        await db.execute("UPDATE clients SET lead_metadata='null'::jsonb WHERE id=$1", person)
        await held("JSON null")
        await db.execute(
            "UPDATE clients SET lead_metadata=$2::text::jsonb WHERE id=$1",
            person,
            json.dumps(valid),
        )
        assert (await read(http))["provisional"] == 168
        real_url = await db.fetchval(
            "SELECT whatsapp_url FROM lead_intents WHERE id=$1", valid["lead_intent_id"]
        )
        for url in (
            None,
            "",
            "opaque",
            "https://wa.me/000?text=%0ALead%20ID%3A%20li_xxxxxxxxxx",
            real_url + "&extra=1",
            real_url.replace("wa.me", "other.invalid"),
            "https://wa.me/000?text=%0ALead%20ID%3A%20" + valid["lead_intent_id"],
        ):
            await db.execute(
                "UPDATE lead_intents SET whatsapp_url=$2 WHERE matched_client_id=$1",
                str(person),
                url,
            )
            await held("missing or unrelated WhatsApp link")
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_missing_evidence_preserves_independent_timings(live_db, monkeypatch):
    db = live_db
    config = {
        "time": study("TASKSAMPLE1", baseline=BASE),
        "paid": BUYERS,
        "leads": LEADS,
        "speed": SPEED,
    }
    async with clients(db, monkeypatch, config) as (http, user, clock):
        await schemas(db)
        await timing(db, PRE, 120)
        await timing(db, CLOSE - timedelta(hours=1), 90)
        await matched(db, 15, PRE)
        await matched(db, 5, CLOSE - timedelta(hours=3))
        await receipt(db, 5, CLOSE - timedelta(hours=2))
        await db.execute("""
            UPDATE clients SET lead_metadata=lead_metadata-'match_method' WHERE id=5;
            CREATE TEMP TABLE team_work_sessions(duration_minutes int);
            INSERT INTO team_work_sessions VALUES (480);
        """)
        clock[0] = CLOSE
        data = await read(http)
        assert item(data, "time")["reading"]["status"] == "unlinked"
        assert "comparison group" in item(data, "leads")["reading"]["detail"]
        assert item(data, "paid")["reading"]["status"] == "handoff"
        assert item(data, "speed")["reading"]["status"] == "ready"
        assert data["provisional"] == item(data, "speed")["provisional"] > 0
        assert all(item(data, k)["observed"] is None for k in ("time", "paid", "leads"))
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("signed", [False, True])
async def test_handoff_overwrite_after_review(live_db, monkeypatch, signed):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "leads": LEADS}) as (http, user, clock):
        await handoff_sample(db, user, clock)
        owner(user)
        for key in ("paid", "leads"):
            await post(http, decision(await read(http), "verify", key))
        checked = await read(http)
        assert checked["can_sign"] and checked["amount"] == 168
        if signed:
            await post(http, decision(checked, "sign"))
            closed = await read(http)
        # A later inbound enquiry replaces the client's one mutable receipt,
        # while both matched intents still point to the same client.
        clock[0] += timedelta(hours=1)
        await record_handoff(db, 5, "session-5", clock[0], "li_2027000005")
        assert (
            await db.fetchval("SELECT count(*) FROM lead_intents WHERE matched_client_id='5'") == 2
        )
        current = await read(http)
        if signed:
            assert current["groups"] == closed["groups"] and current["amount"] == 168
        else:
            assert current["amount"] is None and not current["can_sign"]
            assert all(item(current, k)["state"] == "changed" for k in ("paid", "leads"))
            await post(http, decision(checked, "sign"), 409)


@pytest.mark.asyncio
async def test_unique_first_payments_and_controlled_leads(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "leads": LEADS}) as (http, user, clock):
        await schemas(db)
        baseline_visit = await matched(db, 15, PRE)
        exposures = [observation(i, PRE, control=i > 10, handoff=None) for i in range(1, 21)]
        exposures += [observation(i + 20, STAMP, control=True, handoff=None) for i in range(1, 11)]
        for i in range(1, 11):
            code = await matched(db, i, STAMP)
            exposures.append(observation(i + 30, STAMP, handoff=code, control=False))
        assert item(await read(http), "leads")["reading"]["status"] == "unlinked"
        who = await impact.viewer(user, db)
        await feeds.publish(db, who, MONTH, "leads", STAMP, 40, [*exposures, exposures[0]])
        incomplete = item(await read(http), "leads")["reading"]
        assert incomplete["status"] == "attribution"
        assert "visit records" in incomplete["detail"] and "WhatsApp" not in incomplete["detail"]
        exposures[14] = observation(15, PRE, control=True, handoff=baseline_visit)
        clock[0] += timedelta(seconds=1)
        await feeds.publish(db, who, MONTH, "leads", clock[0], 40, exposures)
        initial = await read(http)
        assert item(initial, "leads")["observed"] == 10
        assert initial["provisional"] == 42
        assert not any(
            x in json.dumps(initial)
            for x in (
                "li_0000000001",
                "session-1",
                "sample-article",
                "contact-1",
                "match_method",
                "wa.me",
            )
        )
        clock[0] += timedelta(hours=2)
        for i in range(1, 5):
            await receipt(db, i, STAMP + timedelta(hours=1))
        assert item(await read(http), "paid")["observed"] == 4
        await receipt(db, 5, STAMP + timedelta(hours=1))
        crossed = await read(http)
        assert crossed["provisional"] == 168
        assert item(crossed, "paid")["observed"] == 5
        await db.execute("""
          INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at)
          SELECT invoice_ids,practice_id,confirmed_at FROM reconciliation_log WHERE practice_id=1
        """)
        assert (await read(http))["provisional"] == 168
        await reverse(db, 1, clock[0])
        assert (await read(http))["provisional"] == 42
        await db.execute("UPDATE clients SET tags=ARRAY['spam'] WHERE id=2")
        assert item(await read(http), "paid")["observed"] == 3
        assert item(await read(http), "leads")["reading"]["status"] == "attribution"
        await db.execute("UPDATE clients SET created_at=created_at-interval '1 day' WHERE id=3")
        await db.execute("UPDATE clients SET phone_normalized='contact-1' WHERE id=4")
        await db.execute(
            "UPDATE funnel_attributions SET client_id=gen_random_uuid() WHERE session_id='session-5'"
        )
        assert item(await read(http), "paid")["observed"] == 0
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_bali_edges_and_duplicate_samples(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        await timing(db, PRE, 120)
        await timing(db, datetime.fromisoformat("2026-12-31T15:59:59+00:00"), 120)
        await timing(db, datetime.fromisoformat("2026-12-31T16:00:00+00:00"), 90)
        await timing(db, CLOSE, 200)
        await timing(db, CLOSE - timedelta(microseconds=1), 90)
        clock[0] = CLOSE
        data = await read(http)
        assert item(data, "speed")["values"] == {"n": 2, "base_n": 2, "before": 120, "after": 90}
        await db.execute("""INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
                SELECT workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production FROM workflow_analytics""")
        assert item(await read(http), "speed")["values"]["n"] == 2
        await db.execute("""UPDATE workflow_analytics SET execution_time_ms=123
            WHERE ctid=(SELECT ctid FROM workflow_analytics WHERE execution_time_ms=90 LIMIT 1)""")
        assert (await read(http))["provisional"] is None
        user.update(user_id="unassigned")
        assert (await http.get(MONTH)).status_code == 404


@pytest.mark.asyncio
async def test_all_independent_event_adapters(live_db, monkeypatch):
    db = live_db
    baseline = {"time", "duplicates", "overwrites", "integrity", "contacts"}
    config = {
        key: study(f"SOURCE{index:06}", baseline=BASE if key in baseline else None)
        for index, key in enumerate(
            [
                "time",
                "duplicates",
                "overwrites",
                "integrity",
                "contacts",
                "workflows",
                "reporting",
                "initiative",
                "innovation",
            ]
        )
    }
    config["innovation"]["annual_end"] = "2027-02-01"
    async with clients(db, monkeypatch, config, {"contacts": [10000, 5000]}) as (http, user, clock):
        who = await impact.viewer(user, db)
        missing = await read(http)
        assert missing["provisional"] is None
        for key in config:
            row = item(missing, key)
            assert row["reading"]["status"] == "unlinked"
            assert row["reading"]["detail"].startswith("No source has supplied")
            assert row["observed"] is None and row["provisional"] is None
        assert "Attendance" in item(missing, "time")["reading"]["detail"]
        samples = {
            "time": (
                [{"minutes": 1200, "overhead": 0, "overlap": 0}],
                [{"minutes": 350, "overhead": 150, "overlap": 100}] * 2,
            ),
            "duplicates": ([{"duplicate": True}], [{"duplicate": False}]),
            "overwrites": ([{"incorrect": True}], [{"incorrect": False}]),
            "integrity": ([{"recurrence": True}] * 2, [{"recurrence": False}]),
            "contacts": (
                [{"repeat": True, "answered": True}],
                [{"repeat": False, "answered": True}],
            ),
            "workflows": ([], [{"production": True, "passed": True}]),
            "reporting": ([], [{"accurate": True, "approved": True}]),
            "initiative": ([], [{"self_initiated": True, "used": True, "benefited": True}]),
            "innovation": (
                [],
                [
                    {"kind": "gross", "idr": 72000},
                    {"kind": "delivery", "idr": 1000},
                    {"kind": "upkeep", "idr": 1000},
                ],
            ),
        }
        for i, (key, (before, after)) in enumerate(samples.items(), 1):
            events = [observation(100 * i + j, PRE, **data) for j, data in enumerate(before)]
            events.extend(
                observation(100 * i + 10 + j, STAMP, **data) for j, data in enumerate(after)
            )
            await feeds.publish(db, who, MONTH, key, STAMP, len(events), events)
        data = await read(http)
        assert item(data, "time")["observed"] == 20
        assert data["provisional"] == 7 * (10 + 6 + 5 + 4 + 5 + 5 + 5 + 10)
        assert data["award"]["provisional"] is None
        clock[0] = CLOSE
        await feeds.publish(db, who, MONTH, "innovation", CLOSE, 3, events)
        closed = await read(http)
        assert closed["award"]["provisional"] == 2100
        assert closed["provisional"] is None
        owner(user)
        await post(http, decision(closed, "verify", "time"), 409)
        await post(http, decision(closed, "verify", "innovation"))
        assert (await read(http))["award"]["amount"] == 2100


@pytest.mark.asyncio
async def test_assignment_lock_automatic_manual_overlap_and_cross_award(live_db, monkeypatch):
    db = live_db
    sources = {
        "time": study("COSTSOURCE1", baseline=BASE),
        "innovation": study("AWARDSOURCE1", annual_end="2027-02-01"),
    }
    async with clients(db, monkeypatch, sources) as (http, user, clock):
        who = await impact.viewer(user, db)
        clock[0] = CLOSE
        before = observation(70, PRE, minutes=1000, overhead=0, overlap=0)
        after = observation(71, STAMP, minutes=250, overhead=50, overlap=100)
        more = observation(72, STAMP, minutes=250, overhead=50, overlap=100)
        await feeds.publish(db, who, MONTH, "time", CLOSE, 3, [before, after, more])
        data = await read(http)
        for benefit in ("measure000071", "costsource1"):
            await post(
                http,
                {
                    "action": "submit",
                    "metric": "initiative",
                    "plan": data["plan"],
                    "revision": 0,
                    "attested": True,
                    "source": "MANUALSOURCE",
                    "benefits": [benefit],
                    "values": {"n": 1, "benefited": 1},
                },
                409,
            )
        await post(http, decision(data, "dispute", "time"))
        assert (await read(http))["provisional"] is None
        await feeds.publish(
            db,
            who,
            MONTH,
            "innovation",
            CLOSE,
            3,
            [
                observation(i, STAMP, kind=k, idr=v)
                for i, k, v in [(71, "gross", 100000), (73, "delivery", 10), (74, "upkeep", 5)]
            ],
        )
        owner(user)
        clash = await read(http)
        assert clash["award"]["reading"]["status"] == "overlap"
        assert clash["award"]["provisional"] is None
        await post(http, decision(clash, "verify", "innovation"), 409)
        await post(http, decision(clash, "reject", "time"))
        member(user)
        denied = await read(http)
        assert denied["provisional"] is None and denied["award"]["provisional"] is None
        feb = await read(http, "2027-02")
        req = {
            "action": "submit",
            "metric": "initiative",
            "plan": feb["plan"],
            "revision": 0,
            "attested": True,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000071"],
            "values": {"n": 1, "benefited": 1},
        }
        assert (await http.post("2027-02", json=req)).status_code == 409
        sources["time"]["minimum"] = 2
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: sources}))
        assert (await http.get(MONTH)).status_code == 409


@pytest.mark.asyncio
async def test_incomplete_observations_never_keep_prior_credit(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"initiative": study()}) as (http, user, clock):
        who = await impact.viewer(user, db)
        event = observation(7, STAMP, self_initiated=True, used=True, benefited=True)
        await feeds.publish(db, who, MONTH, "initiative", STAMP, 1, [event])
        assert (await read(http))["provisional"] == 70
        clock[0] += timedelta(hours=1)
        await feeds.publish(db, who, MONTH, "initiative", clock[0], 2, [event])
        partial = await read(http)
        assert partial["provisional"] is None
        assert item(partial, "initiative")["reading"]["status"] == "incomplete"
        with pytest.raises(ValueError):
            await feeds.publish(
                db, who, MONTH, "initiative", clock[0], 1, [{**event, "data": {"award": 1}}]
            )
        with pytest.raises(ValueError):
            await feeds.publish(
                db, who, MONTH, "initiative", clock[0] + timedelta(seconds=1), 1, [event]
            )
        with pytest.raises(ValueError):
            await feeds.publish(
                db, who, MONTH, "initiative", STAMP + timedelta(minutes=1), 1, [event]
            )
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 2
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_independent_observation_checks_and_no_retrospective_assignment(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"speed": SPEED}) as (http, _, _):
        for bad in (
            {**SPEED, "approved": "2027-01-02"},
            {**SPEED, "baseline": "2026-12-31"},
            {**SPEED, "minimum": False},
            {**SPEED, "fee": 999},
            {**SPEED, "workflow": ""},
            {**SPEED, "approved": None},
            {**SPEED, "baseline": "9999-12-30"},
        ):
            monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: {"speed": bad}}))
            assert (await http.get(MONTH)).status_code == 404


@pytest.mark.asyncio
async def test_late_duplicate_cannot_revoke_first_decision_or_prevent_signing(live_db, monkeypatch):
    db = live_db
    studies = {"initiative": study(), "reporting": study("STREAM00002")}
    async with clients(db, monkeypatch, studies) as (http, user, clock):
        who = await impact.viewer(user, db)
        clock[0] = CLOSE
        adoption = observation(71, STAMP, self_initiated=True, used=True, benefited=True)
        await feeds.publish(db, who, MONTH, "initiative", CLOSE, 1, [adoption])
        owner(user)
        await post(http, decision(await read(http), "verify", "initiative"))
        duplicate = observation(71, STAMP, accurate=True, approved=True)
        await feeds.publish(db, who, MONTH, "reporting", CLOSE, 1, [duplicate])
        data = await read(http)
        assert item(data, "initiative")["state"] == "verified"
        assert item(data, "reporting")["reading"]["status"] == "overlap"
        await post(http, decision(data, "reject", "reporting", reason="duplicate"))
        final = await read(http)
        assert final["can_sign"] and final["amount"] == 70
        await post(http, decision(final, "sign"))
        assert (await read(http))["amount"] == 70


@pytest.mark.asyncio
async def test_timing_limit_cannot_hide_a_late_conflicting_duplicate(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        await timing(db, PRE, 500)
        await db.execute(
            """
            INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
            SELECT 'copy','journey','server',3,100,$1,true FROM generate_series(1,10020)
        """,
            STAMP,
        )
        assert (await read(http))["provisional"] == 35
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
               VALUES ('copy','journey','server',3,500,$1,true)""",
            STAMP,
        )
        result = await read(http)
        assert item(result, "speed")["reading"]["status"] == "incomplete"
        assert item(result, "speed")["values"] is None
        assert result["provisional"] is None


@pytest.mark.asyncio
async def test_pending_event_cannot_also_count_in_another_open_month(live_db, monkeypatch):
    db = live_db
    studies = {"initiative": study()}
    async with clients(db, monkeypatch, studies) as (http, user, clock):
        later = {"reporting": study("STREAM00002")}
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: studies, "2027-02": later}))
        clock[0] = CLOSE + timedelta(days=2)
        who = await impact.viewer(user, db)
        adoption = observation(71, STAMP, self_initiated=True, used=True, benefited=True)
        await feeds.publish(db, who, MONTH, "initiative", CLOSE, 1, [adoption])
        assert (await read(http))["provisional"] == 70
        duplicate = observation(71, clock[0], accurate=True, approved=True)
        await feeds.publish(db, who, "2027-02", "reporting", clock[0], 1, [duplicate])
        for month, key in [(MONTH, "initiative"), ("2027-02", "reporting")]:
            result = await read(http, month)
            assert result["provisional"] is None
            assert item(result, key)["reading"]["status"] == "overlap"
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_quiet_complete_register_can_be_reviewed_at_close(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"usage": PORTAL}, GOALS) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await practice(db, 2, STAMP)
        await upload(db, 2, STAMP)
        clock[0] = CLOSE + timedelta(days=15)
        owner(user)
        data = await read(http)
        assert item(data, "usage")["reading"]["status"] == "ready"
        assert data["provisional"] == 35
        await post(http, decision(data, "verify", "usage"))
        assert (await read(http))["amount"] == 35


@pytest.mark.asyncio
async def test_integrity_minimum_counts_checks_separately_from_faults(live_db, monkeypatch):
    db = live_db
    config = {**study(baseline=BASE), "minimum": 3}
    async with clients(db, monkeypatch, {"integrity": config}) as (http, user, clock):
        who = await impact.viewer(user, db)
        events = [observation(i, PRE, recurrence=i < 2) for i in range(3)]
        events += [observation(i, STAMP, recurrence=False) for i in range(3, 6)]
        await feeds.publish(db, who, MONTH, "integrity", STAMP, 6, events)
        data = await read(http)
        assert item(data, "integrity")["reading"]["status"] == "ready"
        assert data["provisional"] == 28


@pytest.mark.asyncio
async def test_late_baseline_conversion_cannot_change_frozen_exposure_census(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"leads": LEADS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 1, PRE)
        await db.execute("UPDATE funnel_attributions SET converted_at=$1", STAMP)
        who = await impact.viewer(user, db)
        events = [
            observation(i, PRE if i <= 2 else STAMP, control=i % 2 == 0, handoff=None)
            for i in range(1, 5)
        ]
        await feeds.publish(db, who, MONTH, "leads", STAMP, 4, events)
        assert item(await read(http), "leads")["reading"]["status"] == "ready"


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["dispute", "reject"])
async def test_contested_overlap_does_not_steal_the_legitimate_benefit(
    live_db, monkeypatch, action
):
    db = live_db
    async with clients(
        db, monkeypatch, {"initiative": study(), "reporting": study("SOURCERPT01")}
    ) as (http, user, clock):
        who = await impact.viewer(user, db)
        clock[0] = CLOSE
        await feeds.publish(
            db,
            who,
            MONTH,
            "initiative",
            CLOSE,
            1,
            [observation(1, STAMP, self_initiated=True, used=True, benefited=True)],
        )
        await feeds.publish(
            db,
            who,
            MONTH,
            "reporting",
            CLOSE,
            1,
            [observation(1, STAMP, accurate=True, approved=True)],
        )
        if action == "reject":
            owner(user)
        first = await read(http)
        assert first["provisional"] is None
        await post(http, decision(first, action, "reporting"))
        assert (await read(http))["provisional"] is None
        clock[0] += timedelta(minutes=1)
        await feeds.publish(
            db,
            who,
            MONTH,
            "reporting",
            clock[0],
            1,
            [observation(2, STAMP, accurate=True, approved=True)],
        )
        owner(user)
        fixed = await read(http)
        assert item(fixed, "initiative")["reading"]["status"] == "ready"
        await post(http, decision(fixed, "verify", "initiative"))
        assert (await read(http))["amount"] == 70


@pytest.mark.asyncio
async def test_full_annual_record_closes_at_its_own_boundary(live_db, monkeypatch):
    db = live_db
    config = {"innovation": study(annual_end="2027-01-21")}
    async with clients(db, monkeypatch, config) as (http, user, clock):
        clock[0] = CLOSE
        who = await impact.viewer(user, db)
        annual_close = datetime(2027, 1, 21, tzinfo=BALI)
        events = [
            observation(i, STAMP, kind=k, idr=v)
            for i, k, v in [(1, "gross", 18000), (2, "upkeep", 1), (3, "delivery", 4)]
        ]
        await feeds.publish(db, who, MONTH, "innovation", annual_close, 3, events)
        data = await read(http)
        assert data["award"]["reading"]["status"] == "ready"
        assert data["provisional"] is None and data["award"]["provisional"] > 0
        assert data["award"]["reading"]["period"][1] == annual_close.isoformat()


@pytest.mark.asyncio
async def test_unrelated_missing_table_does_not_hide_real_context(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"initiative": study()}) as (http, user, clock):
        await timing(live_db, STAMP - timedelta(hours=1), 50)
        result = await read(http)
        assert item(result, "speed")["related"] == "Workflow timings"
        assert item(result, "paid")["related"] is None
        assert result["provisional"] is None


@pytest.mark.asyncio
async def test_quiet_engine_needs_an_independent_sign_of_recording(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        await timing(live_db, PRE, 130)
        await timing(live_db, STAMP, 90)
        clock[0] = CLOSE + timedelta(hours=1)
        assert item(await read(http), "speed")["reading"]["status"] == "stale"
        await timing(live_db, CLOSE, 180)
        result = await read(http)
        assert item(result, "speed")["values"]["n"] == 1
        assert result["provisional"] == 35


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["dispute", "reject"])
@pytest.mark.parametrize("conflict", ["incomplete", "stale"])
async def test_ineligible_challenger_cannot_take_ownership(live_db, monkeypatch, action, conflict):
    db = live_db
    source = {**study("SECONDARY01"), "minimum": 2 if conflict == "incomplete" else 1}
    async with clients(db, monkeypatch, {"initiative": study(), "reporting": source}) as (
        http,
        user,
        clock,
    ):
        who = await impact.viewer(user, db)
        clock[0] = CLOSE

        def checked(i):
            return observation(i, STAMP, accurate=True, approved=True)

        await feeds.publish(
            db,
            who,
            MONTH,
            "initiative",
            CLOSE,
            1,
            [observation(1, STAMP, self_initiated=True, used=True, benefited=True)],
        )
        await feeds.publish(
            db, who, MONTH, "reporting", STAMP if conflict == "stale" else CLOSE, 1, [checked(1)]
        )
        if action == "reject":
            owner(user)
        data = await read(http)
        assert (
            data["provisional"] is None and item(data, "reporting")["reading"]["status"] == conflict
        )
        await post(http, decision(data, action, "reporting"))
        clock[0] += timedelta(minutes=1)
        await feeds.publish(db, who, MONTH, "reporting", clock[0], 2, [checked(2), checked(3)])
        owner(user)
        fixed = await read(http)
        assert item(fixed, "initiative")["reading"]["status"] == "ready"
        await post(http, decision(fixed, "verify", "initiative"))
        assert (await read(http))["amount"] == 70


@pytest.mark.asyncio
async def test_exposure_census_uses_its_own_watermark(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"leads": LEADS}) as (http, user, clock):
        await schemas(db)
        who = await impact.viewer(user, db)
        events = [
            observation(i, PRE if i <= 2 else STAMP, control=i % 2 == 0, handoff=None)
            for i in range(1, 5)
        ]
        await feeds.publish(db, who, MONTH, "leads", STAMP, 4, events)
        clock[0] += timedelta(minutes=1)
        await matched(db, 1, clock[0])
        assert item(await read(http), "leads")["reading"]["status"] == "ready"
        await feeds.publish(db, who, MONTH, "leads", clock[0], 4, events)
        assert item(await read(http), "leads")["reading"]["status"] == "attribution"


@pytest.mark.asyncio
async def test_maximum_instrument_window_fits_and_normalizes_timestamps(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"leads": LEADS}) as (http, user, clock):
        who = await impact.viewer(user, db)
        events = [
            observation(i, STAMP, control=False, handoff=impact.digest(i)) for i in range(5000)
        ]
        await feeds.publish(db, who, MONTH, "leads", STAMP, 5000, events)
        assert (
            await db.fetchval("SELECT jsonb_array_length(events) FROM hr_impact_observations")
            == 5000
        )


@pytest.mark.asyncio
async def test_manual_exception_waits_for_failed_source_overlap_check(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"initiative": study()}) as (http, user, clock):
        await db.execute("ALTER TABLE hr_impact_observations RENAME TO pending_feed")
        data = await read(http)
        assert item(data, "initiative")["reading"]["status"] == "error"
        payload = {
            "action": "submit",
            "metric": "reporting",
            "plan": data["plan"],
            "revision": 0,
            "attested": True,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000001"],
            "values": {"n": 1, "passed": 1},
        }
        await post(http, payload, 409)
        await db.execute("ALTER TABLE pending_feed RENAME TO hr_impact_observations")
        await post(http, payload)
        owner(user)
        clock[0] = CLOSE
        await db.execute("ALTER TABLE hr_impact_observations RENAME TO pending_feed")
        await post(http, {**payload, "action": "verify", "revision": 1}, 409)


@pytest.mark.asyncio
@pytest.mark.parametrize("when", [MONTH, "2027-02"])
async def test_first_manual_reservation_survives_a_late_automatic_duplicate(
    live_db, monkeypatch, when
):
    db = live_db
    async with clients(db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({when: {"initiative": study()}}))
        who = await impact.viewer(user, db)
        data = await read(http)
        proof = {
            "metric": "reporting",
            "plan": data["plan"],
            "attested": True,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000071"],
            "values": {"n": 1, "passed": 1},
        }
        await post(http, {**proof, "action": "submit", "revision": 0})
        clock[0] = CLOSE + timedelta(hours=2)
        at = STAMP if when == MONTH else CLOSE
        await feeds.publish(
            db,
            who,
            when,
            "initiative",
            clock[0],
            1,
            [observation(71, at, self_initiated=True, used=True, benefited=True)],
        )
        assert item(await read(http, when), "initiative")["reading"]["status"] == "overlap"
        fixed = {**proof, "source": "CORRECTION01"}
        await post(http, {**fixed, "action": "submit", "revision": 1})
        owner(user)
        await post(http, {**fixed, "action": "verify", "revision": 2})
        member(user)
        await post(
            http,
            {
                "metric": "reporting",
                "plan": data["plan"],
                "action": "dispute",
                "revision": 3,
                "attested": True,
                "reason": "calculation",
            },
        )
        owner(user)
        await post(http, {**fixed, "action": "verify", "revision": 4})
        if when == MONTH:
            await post(http, decision(await read(http), "reject", "initiative", reason="duplicate"))
        data = await read(http)
        assert data["can_sign"] and data["amount"] > 0
        await post(http, decision(data, "sign"))
        assert (await read(http))["amount"] == data["amount"]


@pytest.mark.asyncio
@pytest.mark.parametrize("when", [MONTH, "2027-02"])
async def test_month_correction_rechecks_live_competition(live_db, monkeypatch, when):
    target = "2027-02"
    async with clients(live_db, monkeypatch, {}) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({when: {"initiative": study()}}))
        who = await impact.viewer(user, live_db)
        proof = {
            "metric": "reporting",
            "action": "submit",
            "attested": True,
            "revision": 0,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000071"],
            "values": {"n": 1, "passed": 1},
        }
        await post(http, {**proof, "plan": who.plan(MONTH)})
        owner(user)
        await post(http, decision(await read(http), "reject", metric="reporting", reason="period"))
        await post(http, decision(await read(http), "release", metric="reporting"))
        clock[0] = CLOSE + timedelta(hours=2)
        await feeds.publish(
            live_db,
            who,
            when,
            "initiative",
            clock[0],
            1,
            [
                observation(
                    71,
                    STAMP if when == MONTH else CLOSE,
                    self_initiated=True,
                    used=True,
                    benefited=True,
                )
            ],
        )
        member(user)
        assert item(await read(http, when), "initiative")["reading"]["status"] == "overlap"
        response = await http.post(target, json={**proof, "plan": who.plan(target)})
        assert response.status_code == 409
        assert (await read(http, target))["revision"] == 0
        assert (await read(http))["revision"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("defect", ["outside", "partial", "mixed"])
async def test_invalid_publication_cannot_claim_another_month(live_db, monkeypatch, defect):
    db = live_db
    async with clients(db, monkeypatch, {"initiative": study()}) as (http, user, clock):
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {MONTH: {"initiative": study()}, later: {"reporting": study("STREAM00002")}}
            ),
        )
        clock[0] = CLOSE + timedelta(days=2)
        who = await impact.viewer(user, db)

        def adopted(i, at):
            return observation(i, at, self_initiated=True, used=True, benefited=True)

        events = [adopted(71, CLOSE if defect == "outside" else STAMP)]
        if defect == "mixed":
            events.append(adopted(72, CLOSE))
        await feeds.publish(
            db,
            who,
            MONTH,
            "initiative",
            clock[0],
            2 if defect == "partial" else len(events),
            events,
        )
        await feeds.publish(
            db,
            who,
            later,
            "reporting",
            clock[0],
            1,
            [observation(71, clock[0], accurate=True, approved=True)],
        )
        assert item(await read(http), "initiative")["reading"]["status"] == "incomplete"
        result = await read(http, later)
        assert item(result, "reporting")["reading"]["status"] == "ready"
        assert result["provisional"] > 0


@pytest.mark.asyncio
async def test_client_markers_keep_real_nonparticipants_and_hold_ambiguous_rates(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {"usage": PORTAL, "completion": REGISTRATION}, GOALS) as (
        http,
        _,
        _,
    ):
        await schemas(db)
        for i, at in [(10, PRE), (1, STAMP), (2, STAMP), (3, STAMP)]:
            await practice(db, i, at)
            await invite(db, i, at, at if i == 1 else None)
        await upload(db, 1, STAMP)

        async def tag(i, flags):
            await db.execute(
                "UPDATE clients SET tags=$1::text[] WHERE id=$2",
                flags,
                i,
            )
            report = await read(http)
            encoded = json.dumps(report)
            assert "private-example-label" not in encoded and "latest-campaign" not in encoded
            assert "synthetic-example" not in encoded
            return report

        for client, flags in [
            (1, ["contest-winner"]),
            (2, ["latest-campaign", "private-example-label"]),
            (3, None),
            (3, []),
            (3, [None]),
            (3, ["latest", "internalization", "photosynthetic"]),
            (10, ["attestation"]),
        ]:
            data = await tag(client, flags)
            for key in ("usage", "completion"):
                assert item(data, key)["values"] == {"base_n": 1, "before": 0, "n": 3, "after": 1}
            assert data["provisional"] == 0

        for flags in (
            ["internal-team"],
            ["TEST_2", "latest-campaign"],
            ["sandbox/qa"],
            ["portal-pilot"],
            ["test_candidate"],
            ["portal-pilot-2"],
            ["portal_pilot"],
            ["testing"],
            ["InternalAccount"],
            ["TestUser"],
            ["sandboxClient"],
            ["DuPlicates"],
            ["synthetic-example"],
            ["QA_test", "synthetic-example"],
            ["qa-example"],
            ["qaTest"],
            ["spamUser"],
            ["duplicateAccount"],
            ["testCandidate"],
            ["testLead"],
            ["InternalTeam"],
            ["spammer"],
            ["duplicated"],
            ["sandboxed"],
            ["portal:pilot"],
            ["portal/pilot"],
            ["portal.pilot"],
            ["portal-pilots"],
        ):
            data = await tag(3, flags)
            for key in ("usage", "completion"):
                row = item(data, key)
                assert row["reading"]["status"] == "incomplete"
                assert row["observed"] is None and row["values"] is None
                assert row["reading"]["expected"] == 4 and row["reading"]["counted"] == 3
            assert data["provisional"] is None

        for mark in ("Test", "INTERNAL", "sandbox", "duplicate", "Spam"):
            data = await tag(3, ["latest-campaign", "test_candidate", "  " + mark + "  "])
            for key in ("usage", "completion"):
                assert item(data, key)["values"] == {"base_n": 1, "before": 0, "n": 2, "after": 1}
            assert data["provisional"] == 70

        baseline = await tag(10, ["suspected-duplicate"])
        assert baseline["provisional"] is None
        assert all(
            item(baseline, k)["reading"]["status"] == "incomplete" for k in ("usage", "completion")
        )
        assert (await tag(10, []))["provisional"] == 70


@pytest.mark.asyncio
@pytest.mark.parametrize("person", [5, 9, 15], ids=["settled", "open", "baseline-control"])
async def test_eligibility_cannot_silently_remove_an_opportunity(live_db, monkeypatch, person):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "leads": LEADS}) as (http, user, clock):
        await handoff_sample(db, user, clock)

        async def sample(label):
            await db.execute("UPDATE clients SET tags=ARRAY[$1::text] WHERE id=$2", label, person)
            result = await read(http)
            assert label not in json.dumps(result)
            return result

        complete = await sample("latest-campaign")
        assert complete["provisional"] == 168
        assert item(complete, "paid")["observed"] == 5
        assert item(complete, "leads")["reading"]["status"] == "ready"
        held = await sample("possible_duplicate")
        for key in ("paid", "leads"):
            row = item(held, key)
            assert row["reading"]["status"] == "incomplete"
            assert row["observed"] is None and row["values"] is None
        assert held["provisional"] is None
        assert (await sample("TestAccount"))["provisional"] is None
        assert (await sample("synthetic-example"))["provisional"] is None
        assert (await sample("contest-finalist"))["provisional"] == 168
        excluded = await sample("  InTeRnAL ")
        assert item(excluded, "leads")["reading"]["status"] == "attribution"
        if person == 5:
            assert item(excluded, "paid")["observed"] == 4
        if person == 15:
            assert item(excluded, "paid")["reading"]["status"] == "baseline"
        await db.execute("UPDATE clients SET lead_metadata=NULL WHERE id=$1", person)
        both = await sample("TestUser")
        assert all(item(both, k)["reading"]["status"] == "handoff" for k in ("paid", "leads"))
        assert both["provisional"] is None


@pytest.mark.asyncio
async def test_eligibility_change_requires_a_new_review_but_cannot_rewrite_a_signature(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {"usage": PORTAL}, GOALS) as (http, user, clock):
        await schemas(db)
        await practice(db, 10, PRE)
        latest = CLOSE - timedelta(hours=3)
        for i in (1, 2, 3):
            await practice(db, i, latest)
        await upload(db, 1, latest)
        await db.execute("UPDATE clients SET tags=ARRAY['test'] WHERE id=3")
        clock[0] = CLOSE
        owner(user)
        await post(http, decision(await read(http), "verify", "usage"))
        verified = await read(http)
        assert verified["can_sign"] and verified["amount"] == 35
        await db.execute("UPDATE clients SET tags=ARRAY['latest-campaign'] WHERE id=3")
        changed = await read(http)
        assert item(changed, "usage")["state"] == "changed" and not changed["can_sign"]
        await post(http, decision(verified, "sign"), 409)
        await post(http, decision(changed, "verify", "usage"))
        await post(http, decision(await read(http), "sign"))
        signed = await read(http)
        assert signed["amount"] == 0 and signed["signed_at"]
        await db.execute("UPDATE clients SET tags=ARRAY['internal'] WHERE id=3")
        assert (await read(http))["groups"] == signed["groups"]


@pytest.mark.asyncio
async def test_portal_uses_real_eligible_clients_and_the_vault_visibility_rules(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {"usage": PORTAL, "completion": REGISTRATION}, GOALS) as (
        http,
        user,
        clock,
    ):
        await schemas(db)
        await practice(db, 20, PRE)
        await invite(db, 20, PRE)
        for i in range(1, 11):
            await practice(db, i, STAMP)
            await invite(db, i, STAMP, STAMP if i != 2 else None)
            if i != 2:
                await upload(db, i, STAMP)
        for i, tag in enumerate(["spam", "test", "duplicate", "sandbox", "internal"], 3):
            await db.execute("UPDATE clients SET tags=ARRAY[$1::text] WHERE id=$2", tag, i)
        await db.execute("""
           UPDATE clients SET status='inactive' WHERE id=8;
           UPDATE clients SET deleted_at=now() WHERE id=9;
           UPDATE practices SET client_visible=false WHERE id=10;
           UPDATE practices SET client_visible=NULL WHERE id=1;
           UPDATE documents SET file_size_kb=0 WHERE client_id=1
        """)
        data = await read(http)
        for key in ("usage", "completion"):
            assert item(data, key)["values"] == {"base_n": 1, "before": 0, "n": 2, "after": 1}
        assert data["provisional"] == 70
        await db.execute("UPDATE documents SET client_visible=NULL WHERE client_id=1")
        assert (await read(http))["provisional"] == 35
        await db.execute("UPDATE documents SET client_visible=true,file_id=NULL WHERE client_id=1")
        assert (await read(http))["provisional"] == 35
        await db.execute("UPDATE documents SET file_url='retained' WHERE client_id=1")
        assert (await read(http))["provisional"] == 70
        await db.execute("UPDATE documents SET status='deleted' WHERE client_id=1")
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
async def test_expired_invitation_does_not_refresh_a_stale_sample(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"completion": REGISTRATION}, GOALS) as (http, user, clock):
        await schemas(db)
        for i, at in enumerate((PRE, STAMP - timedelta(days=6)), 1):
            await practice(db, i, at)
            await invite(db, i, at, STAMP if i == 2 else None)
        result = item(await read(http), "completion")
        assert result["reading"]["status"] == "stale" and result["values"] is None


@pytest.mark.asyncio
async def test_long_article_slug_and_typed_published_units(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"leads": {**LEADS, "article": "a" * 120}}) as (
        http,
        user,
        clock,
    ):
        who = await impact.viewer(user, db)
        assert item(await read(http), "leads")["reading"]["status"] == "unlinked"
        with pytest.raises(ValueError):
            await feeds.publish(db, who, MONTH, "leads", STAMP, 1, [["code", "at", "data"]])


@pytest.mark.asyncio
async def test_date_only_bank_receipt_does_not_wait_for_utc_midnight(live_db, monkeypatch):
    # 00:00 UTC is the storage convention for a calendar date. A confirmed
    # record can already exist early that morning in Bali.
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        early = datetime(2027, 1, 1, 0, tzinfo=BALI)
        await matched(db, 1, early)
        clock[0] = early + timedelta(hours=1)
        await receipt(db, 1, clock[0])
        await db.execute("UPDATE invoices SET paid_date='2027-01-01 00:00:00+00'")
        assert item(await read(http), "paid")["observed"] == 1


@pytest.mark.asyncio
async def test_first_customer_is_unique_across_practices_and_service_ties(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await receipt(db, 1, STAMP)
        await db.execute(
            """
          INSERT INTO practices(id,client_id,created_at,payment_status,paid_amount)
          VALUES(2,1,$1,'paid',1)
        """,
            STAMP,
        )
        await db.execute(
            """
          INSERT INTO invoices(id,practice_id,client_id,paid_date,created_at)
          VALUES(99,2,1,$1,$1)
        """,
            STAMP,
        )
        await db.execute(
            """
          INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at)
          VALUES('[99]',2,$1)
        """,
            STAMP,
        )
        assert item(await read(http), "paid")["observed"] == 1
        await db.execute("UPDATE practices SET practice_type_id=2 WHERE id=2")
        assert item(await read(http), "paid")["reading"]["status"] == "incomplete"
        await reverse(db, 2, clock[0])
        assert item(await read(http), "paid")["observed"] == 1


@pytest.mark.asyncio
async def test_previous_bank_day_is_not_the_day_of_a_midnight_match(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP.replace(hour=0))
        await receipt(db, 1, STAMP)
        await db.execute("UPDATE invoices SET paid_date='2027-01-19 00:00:00+00'")
        assert item(await read(http), "paid")["observed"] == 0


@pytest.mark.asyncio
async def test_attribution_cannot_follow_the_customer_payment(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await receipt(db, 1, STAMP)
        clock[0] += timedelta(hours=2)
        await db.execute(
            "UPDATE funnel_attributions SET converted_at=converted_at+interval '1 hour' WHERE session_id='session-1'"
        )
        assert item(await read(http), "paid")["observed"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("conversion", [0, 1])
async def test_bank_day_straddling_attribution_is_not_an_earned_customer(
    live_db, monkeypatch, conversion
):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await receipt(db, 1, STAMP)
        clock[0] += timedelta(hours=4)
        await db.execute(
            "UPDATE funnel_attributions SET converted_at=$1 WHERE session_id='session-1'",
            STAMP + timedelta(hours=conversion),
        )
        await db.execute("UPDATE invoices SET paid_date='2027-01-20 00:00:00+00'")
        await db.execute("UPDATE reconciliation_log SET confirmed_at=$1", clock[0])
        result = await read(http)
        row = item(result, "paid")
        if conversion:
            # Invoice issuance already preceded authenticated conversion.
            assert row["observed"] == 0 and result["provisional"] == 0
        else:
            assert row["reading"]["status"] == "incomplete" and result["provisional"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["unknown", "unconfirmed", "competitor", "later", "new"])
async def test_customer_history_includes_undated_and_late_entries(live_db, monkeypatch, kind):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        posted = CLOSE + timedelta(hours=1)
        prior = CLOSE - timedelta(hours=5)
        clock[0] = CLOSE + timedelta(days=2)
        bank = "2027-01-31 00:00:00+00"
        if kind == "new":
            await db.execute("UPDATE practices SET created_at=$1 WHERE id=1", posted)
            await receipt(db, 1, posted, posted)
            await db.execute("UPDATE invoices SET paid_date=$1::text::timestamptz", bank)
            result = await read(http)
            assert item(result, "paid")["observed"] == 1
            return
        await receipt(db, 1, prior, prior)
        created = None if kind in ("unknown", "unconfirmed") else posted
        await db.execute(
            """INSERT INTO practices(id,client_id,created_at,payment_status,paid_amount,practice_type_id)
         VALUES (2,1,$1,'paid',1,2)""",
            created,
        )
        if kind != "unconfirmed":
            await db.execute(
                """INSERT INTO invoices(id,practice_id,client_id,created_at,paid_date)
             VALUES (2,2,1,$1,$2::text::timestamptz)""",
                posted,
                bank if kind != "later" else posted.isoformat(),
            )
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at)
             VALUES(2,$1::text::jsonb,$2)""",
                "[2,999]" if kind == "later" else "[2]",
                posted,
            )
        row = item(await read(http), "paid")
        if kind == "later":
            assert row["observed"] == 1
        else:
            assert row["reading"]["status"] == "incomplete"


@pytest.mark.asyncio
async def test_cancelled_bank_day_cannot_establish_attribution(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await receipt(db, 1, STAMP)
        await db.execute("UPDATE invoices SET paid_date='2027-01-20 00:00:00+00'")
        await db.execute("UPDATE practices SET status='cancelled' WHERE id=1")
        await db.execute("INSERT INTO practices(id,client_id,created_at) VALUES (2,1,$1)", STAMP)
        clock[0] += timedelta(hours=1)
        row = item(await read(http), "paid")
        assert row["reading"]["status"] == "ready" and row["observed"] == 0


async def instalment(db, case, deposit, balance):
    await receipt(db, case, deposit)
    await db.execute(
        "UPDATE invoices SET amount_idr=2,paid_amount_idr=2,paid_date=$1 WHERE id=$2", balance, case
    )
    await db.execute("UPDATE practices SET paid_amount=2 WHERE id=$1", case)
    await db.execute(
        "UPDATE reconciliation_log SET status_after='partial' WHERE practice_id=$1", case
    )
    await db.execute(
        """INSERT INTO reconciliation_log(practice_id,status_before,invoice_ids,confirmed_at)
     VALUES($1,'partial',jsonb_build_array($1::int,$1::int),$2)""",
        case,
        balance,
    )


@pytest.mark.asyncio
async def test_single_invoice_split_undo_and_repayment_across_months(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps({MONTH: {"paid": BUYERS}, later: {"paid": study("CUSTOMER0002", **ENTRY)}}),
        )
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await instalment(db, 1, STAMP, CLOSE)
        clock[0] = CLOSE + timedelta(hours=4)
        assert item(await read(http), "paid")["observed"] == 0
        assert item(await read(http, later), "paid")["observed"] == 1
        await reverse(db, 1, clock[0])
        assert item(await read(http, later), "paid")["observed"] == 0
        await db.execute("UPDATE practices SET payment_status='paid',paid_amount=2 WHERE id=1")
        assert item(await read(http, later), "paid")["reading"]["status"] == "incomplete"
        clock[0] += timedelta(hours=1)
        await db.execute("UPDATE invoices SET paid_amount_idr=2,paid_date=$1", clock[0])
        await db.execute(
            """INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at,amount_applied_idr)
                VALUES(1,'[1]',$1,2)""",
            clock[0],
        )
        assert item(await read(http, later), "paid")["observed"] == 1
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "issue",
    [
        "deposit",
        "reversed",
        "missing",
        "malformed",
        "empty",
        "orphan",
        "reordered",
        "undated",
        "changed",
        "unknown",
        "too_late",
        "amount",
        "client",
        "unsupported",
        "extra",
        "cleared",
        "unconfirmed",
    ],
)
async def test_broken_single_invoice_cannot_contribute(live_db, monkeypatch, issue):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        close = STAMP + timedelta(days=1)
        await instalment(db, 1, STAMP, close)
        clock[0] = close + timedelta(hours=26)
        assert item(await read(http), "paid")["observed"] == 1
        if issue == "reversed":
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,reversal_of_id,confirmed_at)
                SELECT 1,id,$1 FROM reconciliation_log WHERE status_after='partial'""",
                clock[0],
            )
        elif issue == "extra":
            # Deliberately simulate a legacy database without the production constraint.
            await db.execute(
                "ALTER TABLE invoices RENAME TO constrained_bills;CREATE TEMP TABLE invoices AS TABLE constrained_bills"
            )
            await db.execute(
                "INSERT INTO invoices(id,client_id,practice_id,created_at,paid_date) VALUES (9,1,1,$1,$1)",
                STAMP,
            )
        else:
            await db.execute(
                {
                    "deposit": "UPDATE reconciliation_log SET invoice_ids='[2]' WHERE status_after='partial'",
                    "missing": "UPDATE reconciliation_log SET amount_applied_idr=0 WHERE status_after='partial'",
                    "malformed": "UPDATE reconciliation_log SET invoice_ids='1'",
                    "empty": "UPDATE reconciliation_log SET invoice_ids='[]'",
                    "orphan": "UPDATE reconciliation_log SET invoice_ids='[1,999]'",
                    "reordered": "UPDATE reconciliation_log SET confirmed_at=confirmed_at+interval '25 hours' WHERE status_after='partial'",
                    "undated": "UPDATE reconciliation_log SET confirmed_at=NULL WHERE status_after='partial'",
                    "changed": "UPDATE invoices SET paid_date=paid_date+interval '1 day'",
                    "unknown": "UPDATE invoices SET paid_date=NULL",
                    "too_late": "UPDATE reconciliation_log SET confirmed_at=confirmed_at+interval '10 days' WHERE status_after='paid'",
                    "amount": "UPDATE invoices SET amount_idr=3",
                    "client": "UPDATE invoices SET client_id=10",
                    "unsupported": "UPDATE reconciliation_log SET note='unsupported'",
                    "cleared": "UPDATE invoices SET paid_amount_idr=0,paid_date=NULL",
                    "unconfirmed": "UPDATE reconciliation_log SET amount_applied_idr=0",
                }[issue]
            )
        data = await read(http)
        assert (
            item(data, "paid")["reading"]["status"] == "incomplete" and data["provisional"] is None
        )


@pytest.mark.asyncio
async def test_first_purchase_requires_recheck_on_financial_correction(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await receipt(db, 1, STAMP)
        clock[0] = CLOSE
        owner(user)
        before = await read(http)
        await db.execute("UPDATE invoices SET amount_idr=12345,paid_amount_idr=12345")
        await db.execute("UPDATE practices SET paid_amount=12345 WHERE id=1")
        await db.execute("UPDATE reconciliation_log SET amount_applied_idr=12345")
        after = await read(http)
        assert item(before, "paid")["observed"] == item(after, "paid")["observed"] == 1
        assert item(before, "paid")["reading"]["token"] != item(after, "paid")["reading"]["token"]
        assert ": 12345" not in json.dumps(after)
        await post(http, decision(before, "verify", "paid"), 409)
        await post(http, decision(after, "verify", "paid"))


@pytest.mark.asyncio
async def test_orphaned_prior_closing_cannot_hide_behind_an_unpaid_flag(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        clock[0] += timedelta(hours=2)
        await receipt(db, 1, clock[0])
        await db.execute(
            "INSERT INTO practices(id,client_id,practice_type_id,created_at) VALUES(2,1,2,$1)",
            STAMP,
        )
        await db.execute(
            "INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at) VALUES(2,'[99]',$1)",
            STAMP,
        )
        assert item(await read(http), "paid")["reading"]["status"] == "incomplete"


@pytest.mark.asyncio
async def test_deliveries_maturity_causes_and_undo(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP + timedelta(hours=24))
        assert item(await read(http), "stalls")["reading"]["status"] == "maturing"
        clock[0] = STAMP + timedelta(hours=24)
        assert (await read(http))["provisional"] == 35
        await practice(db, 2, STAMP)
        await receipt(db, 2, STAMP, STAMP + timedelta(hours=25))
        await db.execute("UPDATE invoices SET paid_date=NULL WHERE id=2")
        unknown = await read(http)
        assert item(unknown, "stalls")["reading"]["status"] == "incomplete"
        assert unknown["provisional"] is None
        await db.execute("UPDATE invoices SET paid_date=$1 WHERE id=2", STAMP)
        clock[0] += timedelta(hours=2)
        late = await read(http)
        assert item(late, "stalls")["reading"]["status"] == "cause" and late["provisional"] is None
        import hashlib

        who = await impact.viewer(user, db)
        event = {
            "code": "CAUSE000002",
            "at": clock[0].isoformat(),
            "data": {"case": hashlib.sha256(b"case:2").hexdigest(), "system": True},
        }
        await feeds.publish(
            db, who, MONTH, "stalls", clock[0], 1, [{**event, "at": STAMP.isoformat()}]
        )
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"
        clock[0] += timedelta(seconds=1)
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [event])
        assert (await read(http))["provisional"] == 0
        await reverse(db, 2, clock[0])
        assert (await read(http))["provisional"] == 35
        await reverse(db, 1, clock[0])
        assert (await read(http))["provisional"] is None


@pytest.mark.asyncio
async def test_prior_delivery_cannot_hide_missing_post_payment_work(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await receipt(db, 1, STAMP, STAMP - timedelta(hours=1))
        clock[0] = STAMP + timedelta(hours=26)
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"


@pytest.mark.asyncio
@pytest.mark.parametrize("links", ["[]", "[1,99]", "[99]"])
async def test_partial_invoice_set_cannot_prove_timely_processing(live_db, monkeypatch, links):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        for i in (1, 2):
            await practice(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP)
        await db.execute(
            "UPDATE reconciliation_log SET invoice_ids=$1::text::jsonb WHERE practice_id=1", links
        )
        clock[0] += timedelta(hours=26)
        data = await read(http)
        assert item(data, "stalls")["reading"]["status"] == "incomplete"
        assert data["provisional"] is None


@pytest.mark.asyncio
async def test_unknown_settlement_never_improves_a_covered_case(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        for i in [1, 2, 3]:
            await matched(db, i, STAMP)
        await receipt(db, 1, STAMP, STAMP)
        clock[0] = STAMP + timedelta(hours=26)
        data = await read(http)
        assert item(data, "paid")["observed"] == 1 and data["provisional"] == 35
        await db.execute("UPDATE practices SET payment_status='paid' WHERE id IN (2,3)")
        held = await read(http)
        assert held["provisional"] is None
        for key, valid, total in [("stalls", 1, 3), ("paid", 2, 4)]:
            reading = item(held, key)["reading"]
            assert reading["status"] == "incomplete"
            assert (reading["counted"], reading["expected"]) == (valid, total)
        await db.execute("UPDATE clients SET tags=ARRAY['internal'] WHERE id IN (2,3)")
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
async def test_date_only_requires_maturity_and_a_provable_delivery(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP)
        await db.execute("UPDATE invoices SET paid_date='2027-01-20 00:00:00+00'")
        clock[0] = STAMP + timedelta(hours=23, minutes=59)
        assert item(await read(http), "stalls")["reading"]["status"] == "maturing"
        clock[0] += timedelta(minutes=1)
        assert item(await read(http), "stalls")["reading"]["status"] == "ready"
        await db.execute("UPDATE practice_status_log SET changed_at=changed_at-interval '1 hour'")
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"


@pytest.mark.asyncio
async def test_post_close_delay_evidence_competes_in_both_open_months(live_db, monkeypatch):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps({MONTH: {"stalls": STALL}, later: {"reporting": study("STREAM00002")}}),
        )
        clock[0] = CLOSE + timedelta(days=2)
        who = await impact.viewer(user, db)
        last = CLOSE - timedelta(hours=5)
        await practice(db, 1, last)
        await receipt(db, 1, last, CLOSE + timedelta(hours=22))
        cause = observation(71, clock[0], case=hashlib.sha256(b"case:1").hexdigest(), system=False)
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [cause])
        assert item(await read(http), "stalls")["reading"]["status"] == "ready"
        await feeds.publish(
            db,
            who,
            later,
            "reporting",
            clock[0],
            1,
            [observation(71, clock[0], accurate=True, approved=True)],
        )
        for month, key in [(MONTH, "stalls"), (later, "reporting")]:
            assert item(await read(http, month), key)["reading"]["status"] == "overlap"


@pytest.mark.asyncio
async def test_undo_without_status_restore_cannot_hide_a_delay(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        for i in (1, 2):
            await matched(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP if i == 1 else None)
        clock[0] = STAMP + timedelta(hours=27)
        await reverse(db, 2, clock[0])
        assert (await read(http))["provisional"] == 35
        await db.execute("UPDATE practices SET payment_status='paid' WHERE id=2")
        await db.execute("UPDATE invoices SET paid_date=$1,paid_amount_idr=1 WHERE id=2", STAMP)
        result = await read(http)
        for metric in ("paid", "stalls"):
            assert item(result, metric)["reading"]["status"] == "incomplete"
        assert result["provisional"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("issue", ["timeout", "orphan", "early", "wrong", "replaced", "old"])
async def test_cause_coverage_follows_the_current_register(live_db, monkeypatch, issue):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps({MONTH: {"stalls": STALL}, later: {"reporting": study("STREAM00002")}}),
        )
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP + timedelta(hours=25))
        clock[0] += timedelta(hours=27)
        who = await impact.viewer(user, db)
        when = STAMP if issue == "early" else clock[0]
        cause = observation(
            71,
            when,
            case=hashlib.sha256(b"case:9" if issue == "wrong" else b"case:1").hexdigest(),
            system=False,
        )
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [cause])
        if issue == "timeout":

            async def fail(*args):
                raise TimeoutError

            monkeypatch.setattr(feeds, "elsewhere", fail)
            result = await read(http)
            assert (
                item(result, "stalls")["reading"]["status"] == "error"
                and result["provisional"] is None
            )
            return
        if issue == "orphan":
            await reverse(db, 1, clock[0])
        if issue == "replaced":
            clock[0] += timedelta(hours=1)
            await feeds.publish(
                db, who, MONTH, "stalls", clock[0], 1, [{**cause, "code": "REPLACEMENT01"}]
            )
        paid = STAMP + timedelta(days=5)
        await practice(db, 2, paid)
        await receipt(db, 2, paid, paid + timedelta(hours=1))
        clock[0] = paid + timedelta(hours=26)
        expected = "cause" if issue in ("early", "wrong") else "ready"
        assert item(await read(http), "stalls")["reading"]["status"] == expected
        clock[0] = CLOSE + timedelta(hours=1)
        after = item(await read(http), "stalls")["reading"]
        assert after["status"] == expected
        if issue == "old":
            assert datetime.fromisoformat(after["through"]) == CLOSE
            assert datetime.fromisoformat(after["observed_at"]) == paid + timedelta(hours=1)
            return
        await feeds.publish(
            db,
            who,
            later,
            "reporting",
            clock[0],
            1,
            [observation(71, clock[0], accurate=True, approved=True)],
        )
        assert item(await read(http, later), "reporting")["reading"]["status"] == "ready"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["active", "reversed", "error"])
async def test_manual_exception_checks_live_delay_finding_in_other_period(
    live_db, monkeypatch, mode
):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP + timedelta(hours=28))
        clock[0] = CLOSE + timedelta(days=2)
        who = await impact.viewer(user, db)
        finding = observation(
            71, clock[0], case=hashlib.sha256(b"case:1").hexdigest(), system=False
        )
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [finding])
        if mode == "reversed":
            await reverse(db, 1, clock[0])
        elif mode == "error":
            await db.execute("ALTER TABLE practice_status_log RENAME TO not_ready")
        feb = await read(http, "2027-02")
        payload = {
            "action": "submit",
            "metric": "initiative",
            "plan": feb["plan"],
            "revision": 0,
            "attested": True,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000071"],
            "values": {"n": 1, "benefited": 1},
        }
        result = await http.post("2027-02", json=payload)
        assert result.status_code == (200 if mode == "reversed" else 409)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == int(mode == "reversed")


@pytest.mark.asyncio
async def test_later_link_cannot_retime_or_duplicate_a_payment(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        close = STAMP + timedelta(hours=4)
        await receipt(db, 1, close, close)
        await db.execute("UPDATE invoices SET created_at=$1", STAMP)
        await db.execute("UPDATE reconciliation_log SET status_before='partial'")
        await db.execute(
            """INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at,status_after)
        VALUES('[1]',1,$1,'partial')""",
            STAMP,
        )
        clock[0] = close + timedelta(hours=26)
        good = await read(http)
        assert item(good, "paid")["observed"] == 1 and good["provisional"] == 35
        await db.execute(
            """INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at,status_before,amount_applied_idr)
        VALUES('[1]',1,$1,'paid',0)""",
            clock[0],
        )
        stable = await read(http)
        for metric in ["paid", "stalls"]:
            assert (
                item(stable, metric)["reading"]["token"] == item(good, metric)["reading"]["token"]
            )
        # A later bank link can rewrite the only date field. It is now impossible
        # to prove the day of settlement from that date and its original posting.
        await db.execute("UPDATE invoices SET paid_date='2027-01-21 00:00:00+00'")
        uncertain = await read(http)
        for metric in ["paid", "stalls"]:
            assert item(uncertain, metric)["reading"]["status"] == "incomplete"
        assert uncertain["provisional"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("waiting", ["maturing", "incomplete"])
async def test_case_finding_competes_while_sample_is_pending(live_db, monkeypatch, waiting):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": {**STALL, "minimum": 2}}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP + timedelta(hours=28))
        clock[0] = CLOSE + timedelta(hours=2)
        who = await impact.viewer(user, db)
        cause = observation(
            71, CLOSE - timedelta(days=2), case=hashlib.sha256(b"case:1").hexdigest(), system=False
        )
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [cause])
        last = CLOSE - timedelta(hours=1)
        if waiting == "maturing":
            await practice(db, 2, last)
            await receipt(db, 2, last, last)
        assert item(await read(http), "stalls")["reading"]["status"] == waiting
        later = await read(http, "2027-02")
        payload = {
            "action": "submit",
            "metric": "initiative",
            "plan": later["plan"],
            "revision": 0,
            "attested": True,
            "source": "MANUALSOURCE",
            "benefits": ["MEASURE000071"],
            "values": {"n": 1, "benefited": 1},
        }
        assert (await http.post("2027-02", json=payload)).status_code == 409
        if waiting == "incomplete":
            await practice(db, 2, last)
            await receipt(db, 2, last, last)
        clock[0] += timedelta(days=1)
        assert item(await read(http), "stalls")["reading"]["status"] == "ready"


@pytest.mark.asyncio
async def test_completely_undated_paid_case_cannot_certify_a_service(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP)
        clock[0] += timedelta(hours=26)
        await db.execute("INSERT INTO practices(id,client_id,payment_status) VALUES(2,1,'paid')")
        assert item(await read(http), "stalls")["reading"]["status"] == "incomplete"
        await db.execute("UPDATE practices SET practice_type_id=2 WHERE id=2")
        assert item(await read(http), "stalls")["reading"]["status"] == "ready"


@pytest.mark.asyncio
@pytest.mark.parametrize("when", ["late", "future", "old", "changed", "ongoing", "other"])
async def test_unplaced_payment_cannot_disappear_on_a_late_posting(live_db, monkeypatch, when):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP)
        clock[0] = CLOSE + timedelta(days=1)
        await practice(db, 2, PRE)
        await db.execute("UPDATE practices SET updated_at=$1,payment_status='paid' WHERE id=2", PRE)
        if when in {"late", "future", "other"}:
            await db.execute("UPDATE practices SET created_at=NULL WHERE id=2")
            posted = CLOSE + (timedelta(days=3) if when == "future" else timedelta(hours=1))
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at)
              VALUES (2,'[999]',$1)""",
                posted,
            )
            if when == "other":
                await db.execute("UPDATE practices SET practice_type_id=2 WHERE id=2")
        elif when == "changed":
            await db.execute("UPDATE practices SET updated_at=$1 WHERE id=2", STAMP)
        elif when == "ongoing":
            await db.execute("UPDATE practices SET updated_at=NULL WHERE id=2")
        checked = await read(http)
        if when in {"old", "other"}:
            assert (
                item(checked, "stalls")["reading"]["status"] == "ready"
                and checked["provisional"] == 35
            )
        else:
            assert (
                item(checked, "stalls")["reading"]["status"] == "incomplete"
                and checked["provisional"] is None
            )


@pytest.mark.asyncio
async def test_installments_start_one_clock_in_the_balance_month(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {MONTH: {"stalls": STALL}, later: {"stalls": study("SECONDCASE1", service=SERVICE)}}
            ),
        )
        await practice(db, 1, STAMP)
        await instalment(db, 1, STAMP, CLOSE)
        await completion(db, 1, CLOSE + timedelta(hours=22))
        clock[0] = CLOSE + timedelta(days=2)
        assert (await read(http))["provisional"] is None
        assert (await read(http, later))["provisional"] == 35
        await reverse(db, 1, clock[0])
        assert (await read(http, later))["provisional"] is None


@pytest.mark.asyncio
async def test_repayment_cannot_reuse_signed_customer_or_case(live_db, monkeypatch):
    db = live_db
    sources = {"paid": BUYERS, "stalls": STALL}
    async with clients(db, monkeypatch, sources) as (http, user, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {
                    MONTH: sources,
                    later: {
                        "paid": study("CUSTOMER0002", **ENTRY),
                        "stalls": study("SETTLE00002", service=SERVICE),
                    },
                }
            ),
        )
        await matched(db, 10, PRE)
        clock[0] = CLOSE
        for i in range(1, 6):
            await matched(db, i, STAMP)
            await receipt(db, i, STAMP + timedelta(hours=2), STAMP + timedelta(hours=4))
        owner(user)
        for key in sources:
            await post(http, decision(await read(http), "verify", key))
        await post(http, decision(await read(http), "sign"))
        member(user)
        original = await read(http)
        assert original["amount"] == 161
        clock[0] += timedelta(hours=3)
        await reverse(db, 1, clock[0])
        clock[0] += timedelta(hours=2)
        await db.execute("UPDATE practices SET paid_amount=1,payment_status='paid' WHERE id=1")
        await db.execute("UPDATE invoices SET paid_amount_idr=1,paid_date=$1 WHERE id=1", clock[0])
        await db.execute(
            "INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at) VALUES (1,'[1]',$1)",
            clock[0],
        )
        await reclose(db, clock[0] + timedelta(minutes=1))
        clock[0] += timedelta(hours=25)
        pending = await read(http, later)
        assert item(pending, "paid")["reading"]["status"] == "overlap"
        assert item(pending, "stalls")["reading"]["status"] == "cause"
        assert pending["provisional"] is None
        await cause_record(db, await impact.viewer(user, db), clock[0], clock[0], month=later)
        again = await read(http, later)
        for key in sources:
            assert item(again, key)["reading"]["status"] == "overlap"
        assert again["provisional"] is None
        assert (await read(http))["groups"] == original["groups"]
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case",
    [
        "no_service",
        "no_client",
        "unknown_service",
        "unknown_client",
        "status",
        "undated",
        "unrelated",
        "excluded",
        "undone",
    ],
)
async def test_incomplete_case_identity_cannot_improve_service_coverage(live_db, monkeypatch, case):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP)
        await practice(db, 2, STAMP)
        await receipt(db, 2, STAMP)
        clock[0] += timedelta(hours=26)
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"
        if case == "undone":
            await reverse(db, 2, clock[0])
        if case == "undated":
            await db.execute("UPDATE invoices SET paid_date=NULL WHERE practice_id=2")
        if case == "status":
            await db.execute("UPDATE clients SET status=NULL WHERE id=2")
        if case == "excluded":
            await db.execute("UPDATE clients SET tags=ARRAY['internal'] WHERE id=2")
        service, client = {
            "no_client": (1, None),
            "unknown_client": (1, 9),
            "unknown_service": (9, 2),
            "status": (1, 2),
            "unrelated": (2, None),
        }.get(case, (None, 2))
        await db.execute(
            "UPDATE practices SET practice_type_id=$1,client_id=$2 WHERE id=2", service, client
        )
        current = await read(http)
        reading = item(current, "stalls")["reading"]
        if case in {"excluded", "unrelated", "undone"}:
            assert reading["status"] == "ready" and current["provisional"] == 35
        else:
            assert reading["status"] == "incomplete" and current["provisional"] is None
            assert (reading["counted"], reading["expected"]) == (1, 2)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["ambiguous", "late", "timely"])
async def test_later_transition_rechecks_findings_and_unsigned_review(live_db, monkeypatch, first):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        delivered = STAMP + timedelta(hours={"ambiguous": -3, "late": 25, "timely": 2}[first])
        await receipt(db, 1, STAMP, delivered)
        if first == "ambiguous":
            await db.execute(
                "UPDATE invoices SET paid_date='2027-01-20 00:00:00+00',created_at=$1", PRE
            )
        clock[0] = CLOSE
        owner(user)
        who = await impact.viewer(user, db)
        case = hashlib.sha256(b"case:1").hexdigest()
        if first != "timely":
            assert item(await read(http), "stalls")["reading"]["status"] == "cause"
            event = observation(66, STAMP + timedelta(hours=27), case=case, system=False)
            await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [event])
        before = await read(http)
        assert before["provisional"] == 35
        await post(http, decision(before, "verify", "stalls"))
        reviewed = await read(http)
        assert reviewed["can_sign"]
        second = CLOSE + timedelta(hours=26)
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'on_process','waiting_documents')", second
        )
        assert item(await read(http), "stalls")["state"] == "verified"
        clock[0] = second
        current = await read(http)
        changed = item(current, "stalls")
        assert changed["state"] == "changed" and current["amount"] is None
        assert changed["reading"]["token"] != item(before, "stalls")["reading"]["token"]
        assert datetime.fromisoformat(changed["reading"]["observed_at"]) == second
        await post(http, decision(reviewed, "sign"), 409)
        assert changed["reading"]["status"] == "cause"
        await feeds.publish(
            db,
            who,
            MONTH,
            "stalls",
            second,
            1,
            [observation(66, second, case=case, system=first != "timely")],
        )
        await post(http, decision(await read(http), "verify", "stalls"))
        assert (await read(http))["amount"] == (35 if first == "timely" else 0)


@pytest.mark.asyncio
async def test_unsigned_balance_moves_once_after_an_undo_and_repayment(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        later = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {MONTH: {"stalls": STALL}, later: {"stalls": study("SETTLE00002", service=SERVICE)}}
            ),
        )
        for i in (1, 2):
            await practice(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP)
        clock[0] += timedelta(days=2)
        assert item(await read(http), "stalls")["reading"]["counted"] == 2
        await reverse(db, 1, clock[0])
        assert item(await read(http), "stalls")["reading"]["counted"] == 1
        await db.execute("UPDATE practices SET paid_amount=1,payment_status='paid' WHERE id=1")
        await db.execute("UPDATE invoices SET paid_amount_idr=1,paid_date=$1 WHERE id=1", CLOSE)
        await db.execute(
            "INSERT INTO reconciliation_log(practice_id,invoice_ids,confirmed_at) VALUES(1,'[1]',$1)",
            CLOSE,
        )
        await reclose(db, CLOSE + timedelta(minutes=1))
        clock[0] = CLOSE + timedelta(days=1)
        current = await read(http, later)
        assert item(current, "stalls")["reading"]["status"] == "cause"
        assert current["provisional"] is None
        assert (await read(http))["provisional"] == 35
        await cause_record(db, await impact.viewer(user, db), clock[0], clock[0], month=later)
        for m in (MONTH, later):
            current = await read(http, m)
            row = item(current, "stalls")["reading"]
            assert current["provisional"] == 35 and row["expected"] == row["counted"] == 1
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_cancelling_a_case_does_not_erase_an_unreversed_delay(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        for i in (1, 2):
            await practice(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP if i == 1 else None)
        clock[0] += timedelta(hours=26)
        await db.execute("UPDATE practices SET status='cancelled' WHERE id=2")
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"
        await reverse(db, 2, clock[0])
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change,expected",
    [
        ("inactive", "cause"),
        ("soft_delete", "cause"),
        ("cancel_and_archive", "cause"),
        ("timely_inactive", "ready"),
        ("timely_deleted", "ready"),
        ("internal", "excluded"),
        ("spam", "excluded"),
        ("duplicate", "excluded"),
        ("test", "excluded"),
        ("sandbox", "excluded"),
        ("marked_status", "excluded"),
        ("uncertain_flag", "incomplete"),
        ("latest-campaign", "cause"),
        ("attestation", "cause"),
        ("contest-winner", "cause"),
        ("internalization", "cause"),
        ("test-2027", "incomplete"),
        ("portal-pilot", "incomplete"),
        ("TestUser", "incomplete"),
        ("portal-pilot-2", "incomplete"),
        ("synthetic-example", "incomplete"),
        ("portal/pilots", "incomplete"),
        ("whitespace_status", "incomplete"),
        ("blank", "incomplete"),
    ],
)
async def test_paid_case_survives_client_lifecycle(live_db, monkeypatch, change, expected):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        timely = change.startswith("timely")
        for i in (1, 2):
            await practice(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP + timedelta(hours=1 if i == 1 or timely else 25))
        clock[0] = STAMP + timedelta(hours=26)
        if not timely:
            assert item(await read(http), "stalls")["reading"]["status"] == "cause"
        if change in ("inactive", "timely_inactive", "cancel_and_archive"):
            await db.execute("UPDATE clients SET status='inactive' WHERE id=2")
            if change == "cancel_and_archive":
                await db.execute("UPDATE practices SET status='cancelled' WHERE id=2")
        elif change in ("soft_delete", "timely_deleted"):
            await db.execute("UPDATE clients SET deleted_at=$1 WHERE id=2", clock[0])
        elif change == "whitespace_status":
            await db.execute("UPDATE clients SET status=$1 WHERE id=2", " \t ")
        elif change in ("blank", "marked_status"):
            await db.execute(
                "UPDATE clients SET status=$1 WHERE id=2", " " if change == "blank" else "Spam"
            )
        else:
            flag = "test_candidate" if change == "uncertain_flag" else " " + change.upper() + " "
            await db.execute("UPDATE clients SET tags=ARRAY[$1::text] WHERE id=2", flag)
        data = await read(http)
        row = item(data, "stalls")["reading"]
        if expected == "excluded":
            assert row["status"] == "ready" and row["expected"] == 1
        else:
            assert row["status"] == expected and row["expected"] == 2
        assert data["provisional"] == (35 if expected in {"ready", "excluded"} else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("finding", ["exact", "system", "early", "duplicate", "extra"])
async def test_finding_boundary_and_polarity(live_db, monkeypatch, finding):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        for i in (1, 2):
            await practice(db, i, STAMP)
            await receipt(db, i, STAMP, STAMP if i == 2 else None)
        clock[0] += timedelta(hours=24)
        who = await impact.viewer(user, db)
        case = hashlib.sha256(b"case:1").hexdigest()
        at = clock[0] - timedelta(seconds=int(finding == "early"))
        events = [observation(31, at, case=case, system=finding == "system")]
        if finding in {"duplicate", "extra"}:
            other = case if finding == "duplicate" else hashlib.sha256(b"case:2").hexdigest()
            events.append(observation(32, at, case=other, system=False))
        await feeds.publish(db, who, MONTH, "stalls", clock[0], len(events), events)
        result = await read(http)
        assert case not in json.dumps(result)
        assert result["provisional"] == {"exact": 35, "system": 0}.get(finding)
        if finding in {"early", "duplicate", "extra"}:
            assert item(result, "stalls")["reading"]["status"] == "cause"


@pytest.mark.asyncio
async def test_backfilled_event_invalidates_prior_delay_review(live_db, monkeypatch):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        late = STAMP + timedelta(hours=26)
        await receipt(db, 1, STAMP, late)
        clock[0] = CLOSE
        owner(user)
        who = await impact.viewer(user, db)
        event = observation(39, late, case=hashlib.sha256(b"case:1").hexdigest(), system=True)
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [event])
        await post(http, decision(await read(http), "verify", "stalls"))
        confirmed = await read(http)
        assert confirmed["can_sign"] and confirmed["amount"] == 0
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'on_process','waiting_documents')",
            STAMP + timedelta(hours=20),
        )
        result = await read(http)
        assert item(result, "stalls")["state"] == "changed"
        assert result["amount"] is None and result["provisional"] is None
        await post(http, decision(confirmed, "sign"), 409)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "undo", ["recent", "other_service", "before_match", "after_window", "deposit"]
)
async def test_recent_undo_only_refreshes_its_eligible_purchase_window(live_db, monkeypatch, undo):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        for i in range(1, 7):
            await matched(db, i, STAMP)
            await receipt(db, i, STAMP)
        clock[0] = STAMP + timedelta(days=5)
        if undo == "other_service":
            await db.execute("UPDATE practices SET practice_type_id=2 WHERE id=6")
            await db.execute("INSERT INTO practices(id,client_id,created_at) VALUES(7,6,$1)", STAMP)
        if undo == "before_match":
            await db.execute(
                "UPDATE lead_intents SET matched_at=matched_at+interval '1 hour' WHERE matched_client_id='6'"
            )
        if undo == "deposit":
            await db.execute(
                "UPDATE reconciliation_log SET status_after='partial' WHERE practice_id=6"
            )
        await reverse(db, 6, clock[0] + timedelta(hours=int(undo == "after_window")))
        current = await read(http)
        paid = item(current, "paid")
        assert paid["reading"]["expected"] == 7
        if undo == "recent":
            assert paid["observed"] == 5 and current["provisional"] == 126
            assert datetime.fromisoformat(paid["reading"]["observed_at"]) == clock[0]
        else:
            assert paid["reading"]["status"] == "stale" and current["provisional"] is None
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_purchase_register_reuse_and_customer_gap_scope(live_db, monkeypatch):
    from backend.app.services.hr import impact_receipts

    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, _, clock):
        await schemas(db)
        await matched(db, 90, PRE)
        sample = 40
        for i in range(1, sample + 1):
            await matched(db, i, STAMP)
            await receipt(db, i, STAMP)
        clock[0] = CLOSE
        assert item(await read(http), "paid")["observed"] == sample

        # Bound repeated work independently of machine speed. With a small
        # estimated join size, the old plan rescanned a full register once per
        # pair of leads. Count the actual executions in the plan.
        await db.execute("""ANALYZE pg_temp.clients,pg_temp.practices,pg_temp.invoices,pg_temp.reconciliation_log,
                                    pg_temp.lead_intents,pg_temp.funnel_sessions,pg_temp.funnel_attributions""")
        lo = STAMP.replace(day=1, hour=0)
        result = await db.fetchval(
            "EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) " + impact_receipts._PAID,
            ENTRY["article"],
            ENTRY["journey"],
            SERVICE,
            CLOSE,
            lo,
            lo,
            CLOSE,
        )
        pending = [json.loads(result)[0]["Plan"]]
        while pending:
            node = pending.pop()
            if node.get("CTE Name") in {"bills", "changes", "scope"}:
                assert node["Actual Loops"] <= sample * 4
            pending.extend(node.get("Plans", []))

        # Another service may hide an earlier purchase by the same customer.
        await practice(db, 91, STAMP)
        await db.execute(
            "UPDATE practices SET payment_status='paid',practice_type_id=2 WHERE id=91"
        )
        assert item(await read(http), "paid")["observed"] == sample
        await db.execute("UPDATE practices SET client_id=2 WHERE id=91")
        assert item(await read(http), "paid")["reading"]["status"] == "incomplete"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin",
    [
        "sending_invoice",
        " sending_invoice ",
        None,
        "unknown",
        "cancelled",
        "completed",
        "on_process",
        "inquiry",
        "waiting_documents",
    ],
)
async def test_payment_transition_is_not_proof_of_work(live_db, monkeypatch, origin):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await receipt(db, 1, STAMP)
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'on_process',$2)",
            STAMP + timedelta(microseconds=100),
            origin,
        )
        clock[0] = CLOSE
        waiting = await read(http)
        row = item(waiting, "stalls")
        assert row["reading"]["status"] == "cause" and row["reading"]["counted"] == 0
        assert row["reading"]["expected"] == 1 and row["provisional"] is None
        assert "sending_invoice" not in json.dumps(waiting)
        owner(user)
        await post(http, decision(waiting, "verify", "stalls"), 409)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0
        who = await impact.viewer(user, db)
        case = hashlib.sha256(b"case:1").hexdigest()
        finding = observation(1, clock[0], case=case, system=True)
        await feeds.publish(db, who, MONTH, "stalls", clock[0], 1, [finding])
        reviewed = await read(http)
        assert item(reviewed, "stalls")["values"] == {"n": 1, "late": 1}
        assert reviewed["provisional"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("elapsed", [24, 25])
async def test_status_only_is_never_work(live_db, monkeypatch, elapsed):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await receipt(db, 1, STAMP)
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'on_process','sending_invoice')",
            STAMP + timedelta(minutes=1),
        )
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'waiting_documents','on_process')",
            STAMP + timedelta(hours=1),
        )
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,'on_process','waiting_documents')",
            STAMP + timedelta(hours=elapsed),
        )
        clock[0] = CLOSE
        state = await read(http)
        assert item(state, "stalls")["reading"]["status"] == "cause"
        assert state["provisional"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("pending", ["maturing", "cause"])
async def test_unresolved_timing_never_shows_a_partial_zero(live_db, monkeypatch, pending):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        for i in (1, 2):
            await practice(db, i, PRE)
        await receipt(db, 1, STAMP, STAMP)
        await receipt(db, 2, CLOSE - timedelta(hours=1) if pending == "maturing" else STAMP)
        clock[0] = CLOSE
        state = await read(http)
        row = item(state, "stalls")
        assert row["reading"]["status"] == pending
        assert row["reading"]["counted"] == 1 and row["reading"]["expected"] == 2
        assert row["values"] is None and row["observed"] is None and row["provisional"] is None


async def delivered_after_payment(db, receipt_at, closed_at):
    await practice(db, 1, PRE)
    await receipt(db, 1, STAMP)
    await db.execute(
        "INSERT INTO practice_status_log VALUES(1,$1,'on_process','sending_invoice')",
        STAMP + timedelta(milliseconds=50),
    )
    await db.execute(
        "INSERT INTO practice_delivery_completions VALUES(1,$1,$2)", SERVICE, receipt_at
    )
    await db.execute(
        "INSERT INTO practice_status_log VALUES(1,$1,'completed','on_process')", closed_at
    )
    await db.execute("UPDATE practices SET status='completed'")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    [
        "exact",
        "late",
        "wrong_service",
        "other_case",
        "no_transition",
        "wrong_origin",
        "before_receipt",
        "before_confirmation",
        "reopened",
        "conflict",
        "future",
        "bank_day",
    ],
)
async def test_delivery_by_deadline_requires_matching_completed_service(
    live_db, monkeypatch, condition
):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        end = STAMP + timedelta(hours=24)
        clock[0] = CLOSE
        delivered = STAMP + timedelta(hours=1)
        await delivered_after_payment(db, delivered, end)
        if condition == "late":
            await db.execute(
                "UPDATE practice_status_log SET changed_at=changed_at+interval '1 microsecond' WHERE new_status='completed'"
            )
        elif condition == "wrong_service":
            await db.execute("UPDATE practice_delivery_completions SET service_code='unrelated'")
        elif condition == "other_case":
            await db.execute("UPDATE practice_delivery_completions SET practice_id=2")
        elif condition == "no_transition":
            await db.execute(
                "UPDATE practice_status_log SET practice_id=2 WHERE new_status='completed'"
            )
        elif condition == "wrong_origin":
            await db.execute(
                "UPDATE practice_status_log SET old_status='inquiry' WHERE new_status='completed'"
            )
        elif condition == "before_receipt":
            await db.execute(
                "UPDATE practice_status_log SET changed_at=$1 WHERE new_status='completed'",
                delivered - timedelta(seconds=1),
            )
        elif condition == "before_confirmation":
            await db.execute(
                "UPDATE reconciliation_log SET confirmed_at=$1", delivered + timedelta(seconds=1)
            )
        elif condition == "reopened":
            await db.execute("UPDATE practices SET status='on_process'")
        elif condition == "conflict":
            await db.execute(
                "INSERT INTO practice_status_log VALUES(1,$1,'waiting_documents','completed')", end
            )
        elif condition == "future":
            await db.execute(
                "UPDATE practice_status_log SET changed_at=$1 WHERE new_status='completed'",
                CLOSE + timedelta(seconds=1),
            )
        elif condition == "bank_day":
            # Same bank day. Noon the next day misses the earliest possible deadline.
            await db.execute(
                "UPDATE invoices SET paid_date='2027-01-20 00:00:00+00',created_at=$1", PRE
            )
        state = await read(http)
        row = item(state, "stalls")
        ok = condition == "exact"
        assert row["reading"]["status"] == ("ready" if ok else "cause")
        assert row["provisional"] == (35 if ok else None)
        if ok:
            assert datetime.fromisoformat(row["reading"]["observed_at"]) == end
        assert state["revision"] == 0
        assert "delivered_at" not in json.dumps(state)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["origin", "delivery"])
async def test_independent_progress_invalidates_unsigned_review_only(live_db, monkeypatch, change):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await delivered_after_payment(db, STAMP + timedelta(hours=1), STAMP + timedelta(hours=2))
        clock[0] = CLOSE
        owner(user)
        before = await read(http)
        await post(http, decision(before, "verify", "stalls"))
        checked = await read(http)
        assert checked["can_sign"] and checked["amount"] == 35
        if change == "origin":
            await db.execute(
                "UPDATE practice_status_log SET old_status='inquiry' WHERE new_status='on_process'"
            )
        else:
            await db.execute(
                "UPDATE practice_delivery_completions SET delivered_at=delivered_at+interval '1 second'"
            )
        current = await read(http)
        row = item(current, "stalls")
        assert row["state"] == "changed" and row["reading"]["status"] == "ready"
        assert row["reading"]["token"] != item(checked, "stalls")["reading"]["token"]
        await post(http, decision(checked, "sign"), 409)
        await post(http, decision(current, "verify", "stalls"))
        await post(http, decision(await read(http), "sign"))
        saved = await read(http)
        await db.execute("UPDATE practice_delivery_completions SET service_code='unrelated'")
        await db.execute("UPDATE practice_status_log SET old_status=NULL")
        assert await read(http) == saved


async def cause_record(db, who, at, published, system=False, *, month=MONTH):
    import hashlib

    case = hashlib.sha256(b"case:1").hexdigest()
    await feeds.publish(
        db, who, month, "stalls", published, 1, [observation(81, at, case=case, system=system)]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("later", ["waiting_documents", "cancelled"])
@pytest.mark.parametrize("delivery_hours", [10, 30])
async def test_conflict_cannot_restore_an_expired_finding(
    live_db, monkeypatch, later, delivery_hours
):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        feb = "2027-02"
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps({MONTH: {"stalls": STALL}, feb: {"reporting": study("REPORT00003")}}),
        )
        delivery = STAMP + timedelta(hours=delivery_hours)
        await delivered_after_payment(db, delivery, delivery)
        who = await impact.viewer(user, db)
        clock[0] = STAMP + timedelta(hours=25)
        await cause_record(db, who, clock[0], clock[0])
        assert (await read(http))["provisional"] == 35
        clock[0] = STAMP + timedelta(hours=30)
        assert item(await read(http), "stalls")["reading"]["status"] == (
            "cause" if delivery_hours == 30 else "ready"
        )
        change = clock[0] + timedelta(hours=1)
        await db.execute("UPDATE practices SET status=$1", later)
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,$2,'completed')", change, later
        )
        clock[0] = CLOSE + timedelta(days=2)
        held = await read(http)
        assert item(held, "stalls")["reading"]["status"] == "cause"
        assert datetime.fromisoformat(item(held, "stalls")["reading"]["observed_at"]) == change
        assert held["provisional"] is None
        await feeds.publish(
            db,
            who,
            feb,
            "reporting",
            clock[0],
            1,
            [observation(81, clock[0], accurate=True, approved=True)],
        )
        assert item(await read(http, feb), "reporting")["reading"]["status"] == "ready"
        await cause_record(db, who, change - timedelta(microseconds=1), clock[0])
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"
        clock[0] += timedelta(seconds=1)
        await cause_record(db, who, change, clock[0])
        for month, metric in ((MONTH, "stalls"), (feb, "reporting")):
            assert item(await read(http, month), metric)["reading"]["status"] == "overlap"


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["status", "receipt", "receipt_reopened", "other_service"])
async def test_ineligible_delivery_advances_finding_date_only_for_same_service(
    live_db, monkeypatch, source
):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await receipt(db, 1, STAMP)
        close = STAMP + timedelta(hours=30)
        if source in ("receipt", "other_service"):
            await db.execute("UPDATE practices SET status='completed'")
            await db.execute(
                "INSERT INTO practice_status_log VALUES(1,$1,'completed','on_process')",
                STAMP + timedelta(hours=10),
            )
        who = await impact.viewer(user, db)
        clock[0] = STAMP + timedelta(hours=25)
        await cause_record(db, who, clock[0], clock[0])
        before = await read(http)
        assert before["provisional"] == 35
        if source == "status":
            await db.execute("UPDATE practices SET status='completed'")
            await db.execute(
                "INSERT INTO practice_status_log VALUES(1,$1,'completed','on_process')", close
            )
        else:
            await db.execute(
                "INSERT INTO practice_delivery_completions VALUES(1,$1,$2)",
                "unrelated" if source == "other_service" else SERVICE,
                close,
            )
        clock[0] = close - timedelta(microseconds=1)
        assert (await read(http))["provisional"] == 35
        clock[0] = close
        result = await read(http)
        row = item(result, "stalls")
        if source == "other_service":
            assert row["reading"]["status"] == "ready" and result["provisional"] == 35
        else:
            assert result["provisional"] is None and row["reading"]["status"] == "cause"
            assert datetime.fromisoformat(row["reading"]["observed_at"]) == close
            assert row["reading"]["token"] != item(before, "stalls")["reading"]["token"]
            await cause_record(db, who, close, clock[0], system=True)
            assert (await read(http))["provisional"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "origin", ["approved", "submitted_to_gov", "in_progress", "waiting_payment", None]
)
async def test_closure_uses_delivery_processing_aliases(live_db, monkeypatch, origin):
    from backend.services.crm.practice_state_machine import normalize_state

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        delivery = STAMP + timedelta(hours=1)
        await delivered_after_payment(db, delivery, delivery + timedelta(seconds=1))
        await db.execute(
            "UPDATE practice_status_log SET old_status=$1 WHERE new_status='completed'", origin
        )
        clock[0] = CLOSE
        row = item(await read(http), "stalls")
        eligible = normalize_state(origin or "") == "on_process"
        assert row["reading"]["status"] == ("ready" if eligible else "cause")
        assert row["provisional"] == (35 if eligible else None)


async def reclose(db, at):
    """Replay a full cancellation and reopening on the original service."""
    from itertools import pairwise

    from backend.services.crm.practice_state_machine import VALID_TRANSITIONS

    path = (
        "completed",
        "cancelled",
        "inquiry",
        "waiting_documents",
        "sending_invoice",
        "on_process",
    )
    for step, (old, new) in enumerate(pairwise(path), start=1):
        assert new in VALID_TRANSITIONS[old]
        await db.execute(
            "INSERT INTO practice_status_log VALUES(1,$1,$2,$3)",
            at - timedelta(seconds=len(path) - step),
            new,
            old,
        )
    await db.execute("UPDATE practices SET status='on_process' WHERE id=1")
    await completion(db, 1, at)


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 1])
async def test_reclosure_keeps_one_receipt_and_uses_the_last_closure(live_db, monkeypatch, extra):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        first = STAMP + timedelta(hours=1)
        await receipt(db, 1, STAMP, first)
        await reclose(db, STAMP + timedelta(hours=24, microseconds=extra))
        assert await db.fetchval("SELECT delivered_at FROM practice_delivery_completions") == first
        clock[0] = STAMP + timedelta(hours=25)
        row = item(await read(http), "stalls")
        assert row["reading"]["status"] == ("cause" if extra else "ready")
        assert row["provisional"] == (None if extra else 35)


@pytest.mark.asyncio
@pytest.mark.parametrize("automatic", [True, False])
async def test_paid_case_guidance_explains_the_proof(live_db, monkeypatch, automatic):
    async with clients(
        live_db, monkeypatch, {"stalls": STALL} if automatic else {"usage": PORTAL}
    ) as (
        http,
        user,
        _,
    ):
        await schemas(live_db)
        for actor in (member, owner):
            actor(user)
            row = item(await read(http), "stalls")
            assert bool(row.get("reading")) is automatic
            assert "system delays" in row["title"].lower()
            assert "delivery and closure" in row["evidence"]
            assert "owner must verify the cause independently" in row["evidence"]
            assert "status alone" in row["example"]


async def log_timing(db, key, ms):
    from backend.db.repositories.workflow_analytics_repository import WorkflowAnalyticsRepository

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield db

    repo = WorkflowAnalyticsRepository(Pool())
    return await repo.log_workflow(
        workflow_id=key,
        query="synthetic",
        source="server",
        workflow_type="journey",
        steps_count=3,
        execution_time_ms=ms,
    )


def timing_runtime(patch, env="production", app="nuzantara-rag", group="rag", machine="sample"):
    for k, v in (
        ("ENVIRONMENT", env),
        ("FLY_APP_NAME", app),
        ("FLY_PROCESS_GROUP", group),
        ("FLY_MACHINE_ID", machine),
    ):
        if v is None:
            patch.delenv(k, raising=False)
        else:
            patch.setenv(k, v)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("env", "app", "group", "machine", "expected"),
    [
        ("production", "nuzantara-rag", "api", "sample", True),
        ("production", "nuzantara-rag", "rag", "sample", True),
        ("production", "nuzantara-rag", "drive", "sample", None),
        ("production", "nuzantara-rag", "rag", None, None),
        ("production", "staging", "rag", "sample", None),
        ("production", None, None, None, None),
        ("staging", "nuzantara-rag", "api", "sample", None),
        ("test", None, None, None, False),
        ("development", None, None, None, False),
        ("staging", "staging", "api", "sample", False),
        (None, None, None, None, None),
    ],
)
async def test_timing_origin_comes_only_from_the_server(
    live_db, monkeypatch, env, app, group, machine, expected
):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}):
        timing_runtime(monkeypatch, env, app, group, machine)
        row = await log_timing(db, "event", 150)
        assert row
        assert (
            await db.fetchval(
                "SELECT served_in_production FROM workflow_analytics WHERE id=$1", row
            )
            is expected
        )


@pytest.mark.asyncio
async def test_timing_origin_migration_keeps_older_writes_unknown(live_db, monkeypatch):
    from pathlib import Path

    from backend.db.migration_base import split_migration_sql

    db = live_db
    path = Path(__file__).parents[2] / "db/migrations_v2/482_workflow_timing_origin.sql"
    forward, rollback = split_migration_sql(path.read_text())
    await db.execute(forward)  # Optional table absent on this isolated connection.
    await db.execute(_WORKFLOW_TABLE)
    timing_runtime(monkeypatch)
    assert await log_timing(db, "older", 700)
    await db.execute(forward)
    await db.execute(forward)
    assert (
        await db.fetchval(
            "SELECT count(*) FROM workflow_analytics WHERE served_in_production IS NULL"
        )
        == 1
    )
    await db.execute(rollback)
    await db.execute(rollback)
    await db.execute(forward)
    assert await log_timing(db, "newer", 100)
    with pytest.raises(asyncpg.RaiseError, match="Preserve recorded"):
        await db.execute(rollback)
    rows = await db.fetch("SELECT served_in_production FROM workflow_analytics ORDER BY id")
    assert [r[0] for r in rows] == [None, True]


@pytest.mark.asyncio
async def test_timing_origin_prevents_test_traffic_from_earning(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, _, clock):
        timing_runtime(monkeypatch)

        async def record(name, ms, when):
            row = await log_timing(db, name, ms)
            assert row
            await db.execute("UPDATE workflow_analytics SET timestamp=$1 WHERE id=$2", when, row)

        await record("before", 300, PRE)
        await record("slower", 400, STAMP)
        before = await read(http)
        assert before["provisional"] == 0
        timing_runtime(monkeypatch, "staging", "other")
        for i in range(3):
            await record(f"test-{i}", 50, STAMP)
        assert (await read(http))["groups"] == before["groups"]
        timing_runtime(monkeypatch)
        for i in range(3):
            await record(f"eligible-{i}", 100, STAMP)
        after = await read(http)
        row = item(after, "speed")
        assert row["values"] == {"base_n": 1, "n": 4, "before": 300, "after": 100}
        assert after["provisional"] == 35 and after["revision"] == 0
        assert (
            "production" in row["reading"]["origin"].lower() and "server" in row["evidence"].lower()
        )
        assert "page" not in row["example"].lower() and "test-0" not in json.dumps(after)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("when", [STAMP, PRE])
async def test_timing_origin_conflicting_id_invalidates_review(live_db, monkeypatch, when):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        await timing(db, PRE, 300)
        await timing(db, STAMP, 100)
        clock[0] = CLOSE
        owner(user)
        await timing(db, CLOSE, 200)
        await post(http, decision(await read(http), "verify", "speed"))
        verified = await read(http)
        assert verified["amount"] == 35 and verified["can_sign"]
        # Collision inside the current window or across the two periods.
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
               SELECT workflow_id, workflow_type, source, steps_count, execution_time_ms, $1, false
                 FROM workflow_analytics WHERE timestamp=$2""",
            when,
            STAMP,
        )
        changed = await read(http)
        row = item(changed, "speed")
        assert row["reading"]["status"] == "incomplete" and row["values"] is None
        assert row["state"] == "changed" and changed["amount"] is None
        await post(http, decision(verified, "sign"), 409)


@pytest.mark.asyncio
@pytest.mark.parametrize("when", [STAMP, PRE])
async def test_timing_origin_missing_in_either_period_withholds_review(live_db, monkeypatch, when):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        await timing(db, PRE, 300)
        await timing(db, CLOSE - timedelta(minutes=2), 100)
        clock[0] = CLOSE
        owner(user)
        await post(http, decision(await read(http), "verify", "speed"))
        verified = await read(http)
        assert verified["amount"] == 35 and verified["can_sign"]
        await timing(db, when, 50, None)
        pending = await read(http)
        row = item(pending, "speed")
        assert row["reading"]["status"] == "incomplete" and row["values"] is None
        assert "production" in row["reading"]["detail"].lower()
        assert row["state"] == "changed" and pending["amount"] is None
        await post(http, decision(verified, "sign"), 409)
        await db.execute(
            "UPDATE workflow_analytics SET served_in_production=false WHERE served_in_production IS NULL"
        )
        assert (await read(http))["can_sign"]
        await post(http, decision(await read(http), "sign"))
        saved = await read(http)
        await timing(db, when, 900, None)
        assert await read(http) == saved


@pytest.mark.asyncio
async def test_timing_origin_only_matching_production_can_refresh_quiet_period(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, _, clock):
        await timing(db, PRE, 150)
        await timing(db, STAMP, 100)
        clock[0] = CLOSE + timedelta(hours=1)
        for origin in (False, None):
            await timing(db, CLOSE, 300, origin)
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
           VALUES ('other','another','server',3,400,$1,true),('steps','journey','server',1,400,$1,true),
                  ('','journey','server',3,400,$1,true)""",
            CLOSE,
        )
        assert item(await read(http), "speed")["reading"]["status"] == "stale"
        await timing(db, CLOSE, 400)
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
@pytest.mark.parametrize("origin", [False, None, True])
async def test_timing_origin_ambiguous_heartbeat_cannot_refresh(live_db, monkeypatch, origin):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, _, clock):
        await timing(db, PRE, 150)
        await timing(db, STAMP, 100)
        clock[0] = CLOSE + timedelta(hours=1)
        await timing(db, CLOSE, 200)
        assert (await read(http))["provisional"] == 35
        # Contradictory origin or value on the only later run.
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
               SELECT workflow_id, workflow_type, source, steps_count, 201, timestamp, $1
                 FROM workflow_analytics WHERE timestamp=$2""",
            origin,
            CLOSE,
        )
        assert item(await read(http), "speed")["reading"]["status"] == "stale"
        await timing(db, CLOSE, 300)
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
@pytest.mark.parametrize("when", [PRE, STAMP])
async def test_timing_origin_replayed_id_cannot_refresh(live_db, monkeypatch, when):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, _, clock):
        await timing(db, PRE, 150)
        await timing(db, STAMP, 100)
        clock[0] = CLOSE + timedelta(hours=1)
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
               SELECT workflow_id, workflow_type, source, steps_count, execution_time_ms, $1, true
                 FROM workflow_analytics WHERE timestamp=$2""",
            CLOSE,
            when,
        )
        assert item(await read(http), "speed")["reading"]["status"] == "stale"
        await timing(db, CLOSE, 250)
        assert (await read(http))["provisional"] == 35


@pytest.mark.asyncio
async def test_timing_deterministic_limit_preserves_owner_rejection(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED}) as (http, user, clock):
        owner(user)
        clock[0] = CLOSE
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp,served_in_production)
               SELECT i::text, 'journey','server',3,i,CASE WHEN i%2=0 THEN $1::timestamptz ELSE $2::timestamptz END, true
               FROM generate_series(1,10050) i""",
            PRE,
            STAMP,
        )
        first = await read(http)
        assert item(first, "speed")["reading"]["status"] == "incomplete"
        assert first["provisional"] is None
        await db.execute("SET enable_hashagg = off")
        await post(http, decision(first, "reject", "speed"))
        await db.execute("RESET enable_hashagg")
        reviewed = await read(http)
        assert item(reviewed, "speed")["state"] == "rejected" and reviewed["can_sign"]
        await post(http, decision(reviewed, "sign"))


@pytest.mark.asyncio
async def test_timing_origin_unknown_rows_are_not_activity_hints(live_db, monkeypatch):
    async with clients(live_db, monkeypatch, {"initiative": study()}) as (http, _, clock):
        for origin in (None, False):
            await timing(live_db, STAMP - timedelta(hours=1), 30, origin)
        assert item(await read(http), "speed")["related"] is None


@pytest.mark.asyncio
async def test_timing_origin_other_sources_survive_older_schema(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"speed": SPEED, "initiative": study("SEPARATE01")}) as (
        http,
        user,
        clock,
    ):
        who = await impact.viewer(user, db)
        await db.execute(
            "ALTER TABLE pg_temp.workflow_analytics RENAME COLUMN served_in_production TO missing_origin"
        )
        await feeds.publish(
            db,
            who,
            MONTH,
            "initiative",
            STAMP,
            1,
            [observation(8, STAMP, self_initiated=True, used=True, benefited=True)],
        )
        after = await read(http)
        assert item(after, "speed")["reading"]["status"] == "error"
        assert item(after, "initiative")["reading"]["status"] == "ready"


SIGNUPS = study("SIGNUPS0001", baseline=BASE)


def opening_signups_grant(source, goal=(0, 2500)):
    from backend.app.services.hr.impact_cohorts import Cohort

    return impact.digest(
        [
            "opening-completion-v1",
            impact.VERSION,
            ["owner", "member"],
            7,
            "2027-01-10",
            goal,
            Cohort.model_validate(source).model_dump(),
        ]
    )


@pytest.mark.asyncio
async def test_signups_count_every_active_client_and_service_and_wait_when_empty(
    live_db, monkeypatch
):
    db = live_db
    async with clients(db, monkeypatch, {"completion": SIGNUPS}, GOALS) as (http, user, clock):
        await schemas(db)
        early = STAMP - timedelta(days=2)
        waiting = item(await read(http), "completion")
        assert waiting["reading"]["status"] == "empty" and waiting["values"] is None
        old = PRE - timedelta(days=30)
        await db.execute(
            "INSERT INTO clients(id,created_at) SELECT g,$1 FROM generate_series(1,7) g", old
        )
        await db.execute(
            "INSERT INTO practices(id,client_id,practice_type_id,created_at) VALUES(2,2,2,$1)", old
        )
        # 1 has no case, 2 has another service, 3 is a resend, 4 registers after expiry.
        await invite(db, 1, early, early + timedelta(hours=1))
        await invite(db, 2, early)
        await invite(db, 3, early)
        await invite(db, 3, early + timedelta(hours=2), early + timedelta(hours=3))
        await invite(db, 4, early, early + timedelta(days=4))
        # 5 was invited before the comparison period: not a first invitation.
        await invite(db, 5, old)
        await invite(db, 5, early, early + timedelta(hours=1))
        await invite(db, 6, PRE, PRE + timedelta(hours=1))
        await invite(db, 7, PRE)
        got = item(await read(http), "completion")
        assert got["values"] == {"n": 4, "base_n": 2, "before": 1, "after": 2}
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_a_service_scoped_completion_keeps_its_case_filter(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"completion": REGISTRATION}, GOALS) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await invite(db, 1, PRE)
        await db.execute("INSERT INTO clients(id,created_at) VALUES(2,$1)", PRE)
        await invite(db, 2, STAMP)
        await practice(db, 3, STAMP)
        await invite(db, 3, STAMP, STAMP)
        got = item(await read(http), "completion")
        assert got["values"] == {"n": 1, "base_n": 1, "before": 0, "after": 1}


@pytest.mark.asyncio
async def test_opening_signups_need_their_own_exact_confirmation(live_db, monkeypatch):
    source = dict(SIGNUPS, approved="2027-01-11", minimum=4)
    name = "KITA_IMPACT_COMPLETION_CONFIRMATION"
    async with clients(live_db, monkeypatch, {"completion": source}, {"completion": [0, 2500]}) as (
        http,
        user,
        clock,
    ):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(name, opening_signups_grant(source, (0, 5000)))
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(name, opening_signups_grant(source))
        clock[0] = STAMP.replace(day=10)
        assert (await http.get(MONTH)).status_code == 404
        clock[0] = STAMP.replace(day=11)
        assert (await impact.viewer(user, live_db)).cohorts[MONTH]["completion"].minimum == 4
        # The usage confirmation cannot stand in for it, and it cannot stand in for usage.
        monkeypatch.delenv(name)
        monkeypatch.setenv("KITA_IMPACT_USAGE_CONFIRMATION", opening_grant(source, (0, 2500)))
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(name, opening_signups_grant(source))
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.delenv("KITA_IMPACT_USAGE_CONFIRMATION")
        for field, value in (
            ("UNIT_IDR", "8"),
            ("COHORTS", "{}"),
            ("COHORTS", json.dumps({MONTH: {"completion": dict(source, minimum=1)}})),
            ("COHORTS", json.dumps({MONTH: {"completion": dict(source, service="unrelated")}})),
            ("TARGETS", "{}"),
        ):
            with monkeypatch.context() as change:
                change.setenv(f"KITA_IMPACT_{field}", value)
                assert (await http.get(MONTH)).status_code == 404
        clock[0] = CLOSE
        for key, day in (
            ("completion", "20270111"),
            ("completion", "2027-01-12"),
            ("completion", "2027-01-10"),
            ("speed", "2027-01-11"),
        ):
            invalid = dict(source, approved=day)
            monkeypatch.setenv(name, opening_signups_grant(invalid))
            monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({MONTH: {key: invalid}}))
            assert (await http.get(MONTH)).status_code == 404


def opening_digest(tag, source, goal):
    from backend.app.services.hr.impact_cohorts import Cohort

    return impact.digest(
        [
            f"opening-{tag}-v1",
            impact.VERSION,
            ["owner", "member"],
            7,
            "2027-01-10",
            goal,
            Cohort.model_validate(source).model_dump(),
        ]
    )


@pytest.mark.asyncio
async def test_opening_workflows_and_contacts_reach_the_owner_page_and_verification(
    live_db, monkeypatch
):
    db = live_db
    flows = dict(study("WORKFLOWS01"), approved="2027-01-11", minimum=2)
    asks = dict(study("CONTACTS001", baseline=BASE), approved="2027-01-11")
    agreed = {"contacts": [10000, 5000]}
    async with clients(db, monkeypatch, {"workflows": flows, "contacts": asks}, agreed) as (
        http,
        user,
        clock,
    ):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        clock[0] = STAMP.replace(day=11)
        assert (await http.get(MONTH)).status_code == 404
        settings = {
            "KITA_IMPACT_WORKFLOWS_CONFIRMATION": opening_digest(
                "workflows", flows, ["every-check-passes", 2]
            ),
            "KITA_IMPACT_CONTACTS_CONFIRMATION": opening_digest("contacts", asks, [10000, 5000]),
        }
        # One confirmation alone never opens the pilot: the other late cohort stays unbound.
        monkeypatch.setenv(
            "KITA_IMPACT_WORKFLOWS_CONFIRMATION", settings["KITA_IMPACT_WORKFLOWS_CONFIRMATION"]
        )
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv(
            "KITA_IMPACT_CONTACTS_CONFIRMATION", settings["KITA_IMPACT_CONTACTS_CONFIRMATION"]
        )
        assert (await http.get(MONTH)).status_code == 200
        for name, wrong in (
            (
                "KITA_IMPACT_WORKFLOWS_CONFIRMATION",
                opening_digest("workflows", flows, ["every-check-passes", 3]),
            ),
            ("KITA_IMPACT_WORKFLOWS_CONFIRMATION", settings["KITA_IMPACT_CONTACTS_CONFIRMATION"]),
            ("KITA_IMPACT_CONTACTS_CONFIRMATION", opening_digest("contacts", asks, [10000, 4000])),
            ("KITA_IMPACT_CONTACTS_CONFIRMATION", settings["KITA_IMPACT_WORKFLOWS_CONFIRMATION"]),
            ("KITA_IMPACT_USAGE_CONFIRMATION", settings["KITA_IMPACT_CONTACTS_CONFIRMATION"]),
        ):
            with monkeypatch.context() as change:
                change.setenv(name, wrong)
                assert (await http.get(MONTH)).status_code == 404
        clock[0] = STAMP.replace(day=10)
        assert (await http.get(MONTH)).status_code == 404
        clock[0] = STAMP
        who = await impact.viewer(user, db)
        assert set(who.cohorts[MONTH]) == {"workflows", "contacts"}
        early = STAMP - timedelta(days=5)
        flow_events = [observation(i, early, production=True, passed=True) for i in (1, 2)]
        ask_events = [
            observation(11, PRE, repeat=True, answered=True),
            observation(12, early, repeat=False, answered=True),
        ]
        await feeds.publish(db, who, MONTH, "workflows", STAMP, 2, flow_events)
        await feeds.publish(db, who, MONTH, "contacts", STAMP, 2, ask_events)
        data = await read(http)
        for key in ("workflows", "contacts"):
            assert item(data, key)["reading"]["status"] == "ready", key
        assert data["provisional"] == 7 * (5 + 5)
        clock[0] = CLOSE
        await feeds.publish(db, who, MONTH, "workflows", CLOSE, 2, flow_events)
        await feeds.publish(db, who, MONTH, "contacts", CLOSE, 2, ask_events)
        owner(user)
        closed = await read(http)
        for key in ("workflows", "contacts"):
            await post(http, decision(closed, "verify", key))
            closed = await read(http)
        assert item(closed, "workflows")["state"] == "verified"
        assert item(closed, "contacts")["state"] == "verified"
        assert closed["can_sign"] is True
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 2


@pytest.mark.asyncio
async def test_two_present_and_two_absent_opening_confirmations_keep_the_pilot_open(
    live_db, monkeypatch
):
    db = live_db
    usage = dict(PORTAL, approved="2027-01-11", minimum=4)
    signups = dict(SIGNUPS, approved="2027-01-11", minimum=4)
    sources = {
        "usage": usage,
        "completion": signups,
        "workflows": dict(study("WORKFLOWS01"), minimum=2),
        "contacts": study("CONTACTS001", baseline=BASE),
    }
    goals = {"usage": [0, 2500], "completion": [0, 2500], "contacts": [10000, 5000]}
    async with clients(db, monkeypatch, sources, goals) as (http, user, clock):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        monkeypatch.setenv("KITA_IMPACT_USAGE_CONFIRMATION", opening_grant(usage))
        monkeypatch.setenv("KITA_IMPACT_COMPLETION_CONFIRMATION", opening_signups_grant(signups))
        clock[0] = STAMP.replace(day=11)
        for name in ("WORKFLOWS", "CONTACTS"):
            assert f"KITA_IMPACT_{name}_CONFIRMATION" not in os.environ
        who = await impact.viewer(user, db)
        assert set(who.cohorts[MONTH]) == set(sources)
        assert (await http.get(MONTH)).status_code == 200
        # Dropping either present confirmation still blocks, as before.
        for name in ("USAGE", "COMPLETION"):
            with monkeypatch.context() as change:
                change.delenv(f"KITA_IMPACT_{name}_CONFIRMATION")
                assert (await http.get(MONTH)).status_code == 404


FEED = "feed/publish"
FEED_KEY = "test-only-feed-key-0123456789"


def feed_body(metric, events, watermark=None, expected=None, **extra):
    return {
        "month": MONTH,
        "metric": metric,
        "watermark": watermark if isinstance(watermark, str) else (watermark or STAMP).isoformat(),
        "expected": len(events) if expected is None else expected,
        "events": events,
        **extra,
    }


@asynccontextmanager
async def feed_pilot(db, monkeypatch, key=FEED_KEY):
    from backend.app.core.config import settings

    flows = dict(study("WORKFLOWS01"), minimum=2)
    asks = dict(study("CONTACTS001", baseline=BASE))
    monkeypatch.setattr(settings, "hr_impact_feed_key", key, raising=False)
    async with clients(
        db, monkeypatch, {"workflows": flows, "contacts": asks}, {"contacts": [10000, 5000]}
    ) as env:
        yield env


async def send(http, body, key=FEED_KEY, status=200, **kw):
    headers = {"X-Impact-Feed-Key": key} if key is not None else {}
    response = await http.post(FEED, json=body, headers=headers, **kw)
    assert response.status_code == status, response.text
    return response.json()


@pytest.mark.asyncio
async def test_feed_is_off_without_a_key_and_refuses_a_wrong_one(live_db, monkeypatch):
    db = live_db
    events = [
        observation(i, STAMP - timedelta(days=3), production=True, passed=True) for i in (1, 2)
    ]
    from backend.app.core.config import settings

    async with feed_pilot(db, monkeypatch, key=None) as (http, user, clock):
        await send(http, feed_body("workflows", events), key=FEED_KEY, status=503)
        await send(http, feed_body("workflows", events), key=None, status=503)
        monkeypatch.setattr(settings, "hr_impact_feed_key", FEED_KEY, raising=False)
        await send(http, feed_body("workflows", events), key=None, status=401)
        await send(http, feed_body("workflows", events), key="wrong", status=401)
        await send(http, feed_body("workflows", events), key=FEED_KEY + "x", status=401)
        # A signed-in owner session opens nothing here.
        owner(user)
        await send(http, feed_body("workflows", events), key=None, status=401)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 0


@pytest.mark.asyncio
async def test_feed_dry_run_validates_and_stores_nothing_then_publishes_once(live_db, monkeypatch):
    db = live_db
    early = STAMP - timedelta(days=3)
    events = [observation(i, early, production=True, passed=True) for i in (1, 2)]
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        # The default is a dry run.
        first = await send(http, feed_body("workflows", events))
        assert first == {
            "status": "validated",
            "month": MONTH,
            "metric": "workflows",
            "events": 2,
            "actor": "measuring-system",
        }
        explicit = await send(http, feed_body("workflows", events, dry_run=True))
        assert explicit["status"] == "validated"
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 0
        stored = await send(http, feed_body("workflows", events, dry_run=False))
        assert stored["status"] == "stored"
        # The same request again is one result.
        again = await send(http, feed_body("workflows", list(reversed(events)), dry_run=False))
        assert again["status"] == "unchanged"
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 1
        # The same watermark with a different result, or an earlier one, is refused.
        changed = [dict(events[0]), observation(2, early, production=True, passed=False)]
        await send(http, feed_body("workflows", changed, dry_run=False), status=409)
        await send(
            http,
            feed_body("workflows", events, STAMP - timedelta(hours=1), dry_run=False),
            status=409,
        )
        # A later watermark is the revision.
        later = STAMP + timedelta(minutes=5)
        clock[0] = later + timedelta(minutes=1)
        revised = await send(http, feed_body("workflows", changed, later, dry_run=False))
        assert revised["status"] == "stored"
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 2
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_feed_reaches_the_owner_page_on_the_same_series(live_db, monkeypatch):
    db = live_db
    early = STAMP - timedelta(days=3)
    flows = [observation(i, early, production=True, passed=True) for i in (1, 2)]
    asks = [
        observation(11, PRE, repeat=True, answered=True),
        observation(12, early, repeat=False, answered=True),
    ]
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        who = await impact.measuring_viewer(db)
        assert who.actor == "measuring-system" and who.can_write is False
        assert who.plan(MONTH) == (await impact.viewer(user, db)).plan(MONTH)
        await send(http, feed_body("workflows", flows, dry_run=False))
        await send(http, feed_body("contacts", asks, dry_run=False))
        data = await read(http)
        for key in ("workflows", "contacts"):
            assert item(data, key)["reading"]["status"] == "ready", key
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_feed_accepts_only_counts_codes_and_assigned_metrics(live_db, monkeypatch):
    db = live_db
    early = STAMP - timedelta(days=3)
    good = [observation(1, early, production=True, passed=True)]
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        for bad in (
            feed_body("time", good),
            feed_body("workflows", good, month="2027-02"),
            feed_body("workflows", [observation(1, early, production=True, passed="yes")]),
            feed_body(
                "workflows", [observation(1, early, production=True, passed=True, note=True)]
            ),
            feed_body("workflows", [observation(1, early, production=True)]),
            feed_body("workflows", [dict(good[0], code="short")]),
            feed_body("workflows", [dict(good[0], code="Not-Opaque-1234")]),
            feed_body("workflows", [dict(good[0], at="2027-01-17T12:00:00")]),
            feed_body("workflows", [dict(good[0], name="Someone")]),
            feed_body("workflows", good, comment="free text"),
            feed_body("workflows", good, expected=-1),
            feed_body("workflows", good, watermark=STAMP + timedelta(days=2)),
        ):
            await send(http, bad, status=422)
        await send(http, feed_body("workflows", good, dry_run=False), status=200)
        response = await http.post(
            FEED,
            content="{}",
            headers={"X-Impact-Feed-Key": FEED_KEY, "content-type": "text/plain"},
        )
        assert response.status_code == 415
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 1
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


@pytest.mark.asyncio
async def test_feed_needs_the_configured_pair_and_a_pilot_that_can_write(live_db, monkeypatch):
    db = live_db
    good = [observation(1, STAMP - timedelta(days=3), production=True, passed=True)]
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        await db.execute("UPDATE team_members SET active=false WHERE id='member'")
        await send(http, feed_body("workflows", good, dry_run=False), status=409)
        await db.execute("UPDATE team_members SET active=true WHERE id='member'")
        monkeypatch.setenv("KITA_IMPACT_VIEW_PAIR", "owner,member")
        await send(http, feed_body("workflows", good, dry_run=False), status=409)
        monkeypatch.delenv("KITA_IMPACT_VIEW_PAIR")
        await send(http, feed_body("workflows", good, dry_run=False), status=200)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 1


@pytest.mark.asyncio
async def test_feed_refuses_everything_once_the_month_is_signed(live_db, monkeypatch):
    db = live_db
    early = STAMP - timedelta(days=3)
    events = [observation(i, early, production=True, passed=True) for i in (1, 2)]
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        await send(http, feed_body("workflows", events, dry_run=False))
        await db.execute(
            """INSERT INTO hr_impact_proofs(member_id,owner_id,period,revision,actor_id,pilot,plan,
                 action,metric,reason,source_ref,evidence_hash,benefit_hashes,facts,estimate)
               VALUES('member','owner',$1,1,'owner',repeat('a',64),repeat('b',64),'sign','','','',
                 repeat('c',64),'{}','{}'::jsonb,0)""",
            START,
        )
        for dry in (True, False):
            await send(http, feed_body("workflows", events, dry_run=dry), status=409)
            later = feed_body("workflows", events, STAMP + timedelta(minutes=5), dry_run=dry)
            clock[0] = STAMP + timedelta(minutes=6)
            await send(http, later, status=409)
        assert await db.fetchval("SELECT count(*) FROM hr_impact_observations") == 1


@pytest.mark.asyncio
async def test_feed_rejects_bare_numbers_and_out_of_range_times_with_a_422(live_db, monkeypatch):
    db = live_db
    early = STAMP - timedelta(days=3)
    good = observation(1, early, production=True, passed=True)
    async with feed_pilot(db, monkeypatch) as (http, user, clock):
        for stamp in ("1700000000", "0001-01-01T00:00:00+14:00", "2027-01-17 12:00:00+08:00"):
            await send(http, feed_body("workflows", [dict(good, at=stamp)]), status=422)
        await send(http, feed_body("workflows", [good], watermark="1700000000"), status=422)


@pytest.mark.asyncio
async def test_opening_replies_stay_at_or_below_their_goal_and_need_their_own_confirmation(
    live_db, monkeypatch
):
    db = live_db
    ask = dict(study("REPLIES0001", baseline=BASE), approved="2027-01-11", minimum=2)
    async with clients(db, monkeypatch, {"replies": ask}, {"replies": [5000, 2000]}) as (
        http,
        user,
        clock,
    ):
        monkeypatch.setenv("KITA_IMPACT_START", "2027-01-10")
        clock[0] = STAMP.replace(day=11)
        assert (await http.get(MONTH)).status_code == 404
        good = opening_digest("replies", ask, [5000, 2000])
        for wrong in (
            opening_digest("replies", ask, [5000, 3000]),
            opening_digest("contacts", ask, [5000, 2000]),
        ):
            monkeypatch.setenv("KITA_IMPACT_REPLIES_CONFIRMATION", wrong)
            assert (await http.get(MONTH)).status_code == 404
        monkeypatch.setenv("KITA_IMPACT_CONTACTS_CONFIRMATION", good)
        monkeypatch.delenv("KITA_IMPACT_REPLIES_CONFIRMATION")
        assert (await http.get(MONTH)).status_code == 404
        monkeypatch.delenv("KITA_IMPACT_CONTACTS_CONFIRMATION")
        monkeypatch.setenv("KITA_IMPACT_REPLIES_CONFIRMATION", good)
        assert (await http.get(MONTH)).status_code == 200
        clock[0] = STAMP
        who = await impact.viewer(user, db)
        early = STAMP - timedelta(days=5)
        before = [observation(11, PRE, late=True), observation(12, PRE, late=False)]
        met = [observation(21, early, late=False), observation(22, early, late=False)]
        await feeds.publish(db, who, MONTH, "replies", STAMP, 4, before + met)
        data = await read(http)
        assert item(data, "replies")["reading"]["status"] == "ready"
        assert data["provisional"] == 7 * 5
        clock[0] = CLOSE
        # One late question out of two is 50%, above the goal of 20%: ready, worth nothing.
        missed = [observation(21, early, late=True), observation(22, early, late=False)]
        await feeds.publish(db, who, MONTH, "replies", CLOSE, 4, before + missed)
        data = await read(http)
        assert item(data, "replies")["reading"]["status"] == "ready"
        assert data["provisional"] in (None, 0)


INVITES = study("INVITES0001", baseline=BASE)
PLACEHOLDER = "$2b$12$000000000000000000000uNOLOGIN.placeholder.hash.nevermatches"


async def account(db, key, client, created, pin="real-hash", active=True):
    await db.execute(
        "INSERT INTO team_members(id,email,role,active,linked_client_id,created_at,pin_hash)"
        " VALUES ($1,$2,'client',$6,$3,$4,$5)",
        key,
        f"{key}@example.test",
        client,
        created.astimezone(UTC).replace(tzinfo=None),
        pin,
        active,
    )


async def mail(db, client, at, kind="portal_invitation", status="sent"):
    await db.execute(
        "INSERT INTO email_send_log(client_id,email_type,status,created_at) VALUES($1,$2,$3,$4)",
        client,
        kind,
        status,
        at,
    )


@pytest.mark.asyncio
async def test_invitations_count_an_invitation_with_a_sent_email_after_the_first_new_case(
    live_db, monkeypatch
):
    db = live_db
    async with clients(
        db, monkeypatch, {"invitations": INVITES}, {"invitations": [3333, 5000]}
    ) as (
        http,
        user,
        clock,
    ):
        await schemas(db)
        await db.execute(
            "ALTER TABLE team_members ADD linked_client_id int, ADD created_at timestamp,"
            " ADD pin_hash text;"
            "CREATE TEMP TABLE email_send_log(id serial,client_id int,email_type text,status text,"
            "created_at timestamptz)"
        )
        # Account times are UTC without a zone, whatever the session zone.
        await db.execute("SET TIME ZONE 'Asia/Makassar'")
        # The old email type is taken only before the deploy that introduced the new one.
        monkeypatch.setattr(native, "INVITATION_TYPED_FROM", datetime(2026, 12, 31, tzinfo=UTC))
        case = STAMP - timedelta(days=2)
        sent = STAMP - timedelta(days=1)
        old = PRE - timedelta(days=30)
        # Baseline: 1 never invited, 2 invited only before its case, 19 invited with the old
        # email type (before invitations had their own): one success.
        for i in (1, 2, 19):
            await practice(db, i, PRE)
        await invite(db, 2, PRE - timedelta(days=1))
        await mail(db, 2, PRE - timedelta(days=1), "welcome")
        await invite(db, 19, PRE + timedelta(hours=1))
        await mail(db, 19, PRE + timedelta(hours=1), "welcome")
        for i in range(3, 19):
            await practice(db, i, case)
        # 3 invited, 4 invited twice (one mail covers both): one success each.
        await invite(db, 3, sent)
        await mail(db, 3, sent)
        await invite(db, 4, sent)
        await invite(db, 4, sent + timedelta(hours=1))
        await mail(db, 4, sent + timedelta(hours=1))
        # 5 was invited only before the case: it cannot succeed.
        await invite(db, 5, old)
        await mail(db, 5, old)
        # 6 has a real account from before the case.
        await account(db, "c6", 6, case - timedelta(days=9))
        # 7 holds a real row registered after the case by an invitation: counts.
        await account(db, "c7", 7, case - timedelta(days=9))
        await invite(db, 7, sent, sent + timedelta(hours=3))
        await mail(db, 7, sent)
        # 8's only case is cancelled. 9 has two cases and is one client, invited after the first.
        await db.execute("UPDATE practices SET status='cancelled' WHERE client_id=8")
        await db.execute(
            "INSERT INTO practices(id,client_id,created_at) VALUES(99,9,$1)",
            case + timedelta(hours=5),
        )
        await invite(db, 9, case + timedelta(hours=3))
        await mail(db, 9, case + timedelta(hours=3))
        # The boundary is exact: a real account one minute before the case excludes 10, one made one
        # minute after leaves 11 in.
        await account(db, "c10", 10, case - timedelta(minutes=1))
        await account(db, "c11", 11, case + timedelta(minutes=1))
        await invite(db, 11, sent)
        await mail(db, 11, sent)
        # 12 holds a placeholder row only (any client with an email has one) and is invited.
        await account(db, "c12", 12, case - timedelta(days=9), PLACEHOLDER)
        await invite(db, 12, sent)
        await mail(db, 12, sent)
        # 13 registered through an invitation used before the case: already an account.
        await account(db, "c13", 13, case - timedelta(days=9))
        await invite(db, 13, case - timedelta(days=5), case - timedelta(days=4))
        # 14 was invited before the case and invited again after it: that counts.
        await invite(db, 14, case - timedelta(days=3))
        await invite(db, 14, sent)
        await mail(db, 14, sent)
        # 15 mail failed, 16 no mail row, 17 mail two days later, 18 the old type after its
        # replacement: none counts, and the four are reported with the two unmailed ones above.
        for i in (15, 16, 17, 18):
            await invite(db, i, sent)
        await mail(db, 15, sent, status="failed")
        await mail(db, 17, sent + timedelta(days=2))
        await mail(db, 18, sent, "welcome")
        # 31 holds a real account that was deactivated before the case: it does not work, so the
        # client counts and a later invitation with a sent mail is a success. 32 registered through an
        # invitation used before the case, the account is deactivated now, and is invited again.
        for i in (31, 32):
            await practice(db, i, case)
        await account(db, "c31", 31, case - timedelta(days=9), active=False)
        await invite(db, 31, sent)
        await mail(db, 31, sent)
        await account(db, "c32", 32, case - timedelta(days=9), active=False)
        await invite(db, 32, case - timedelta(days=5), case - timedelta(days=4))
        await invite(db, 32, sent)
        await mail(db, 32, sent)
        # 33 is the same path after it registered: the account is active again and the second
        # invitation is used after the case. It stays a success, never leaving the count.
        await practice(db, 33, case)
        await account(db, "c33", 33, case - timedelta(days=9), active=True)
        await invite(db, 33, case - timedelta(days=5), case - timedelta(days=4))
        await invite(db, 33, sent, sent + timedelta(hours=2))
        await mail(db, 33, sent)
        got = item(await read(http), "invitations")
        assert got["values"] == {"n": 15, "base_n": 3, "before": 1, "after": 10}
        assert got["reading"]["status"] == "ready"
        assert "8 invitation(s) of the period have no sent email" in got["reading"]["detail"]
        assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


PASSPORTS = study("PASSPORT001", baseline=BASE)
PASSPORT_SCHEMA = """
  ALTER TABLE clients ADD full_name text, ADD passport_number text, ADD date_of_birth date,
    ADD birth_date date, ADD passport_expiry date;
  ALTER TABLE documents ADD document_type text DEFAULT 'passport', ADD family_member_id int,
    ADD ocr_status text DEFAULT 'completed', ADD ocr_extracted_data jsonb;
  CREATE TEMP TABLE crm_passport_ocr_jobs(document_id bigint, client_id bigint, status text,
    updated_at timestamptz);
"""
# Functions are never found in the temporary schema without a qualifier: a scratch schema holds this one.
PASSPORT_FUNCTION = """
  CREATE SCHEMA passport_fn_scratch;
  CREATE FUNCTION passport_fn_scratch.crm_passport_ocr_is_passport(value text) RETURNS boolean
    LANGUAGE sql IMMUTABLE AS 'SELECT lower(btrim(coalesce(value,''''))) IN (''passport'',''paspor'')';
  SET search_path TO pg_temp,passport_fn_scratch,pg_catalog;
"""


async def passport(
    db,
    i,
    stamp,
    *,
    extraction=None,
    job="completed",
    card=None,
    doc=None,
    status=None,
    job_at=None,
    more=False,
):
    """One client with a card and one uploaded passport. Synthetic values only."""
    if not more:
        await practice(db, i, stamp)
    card = {
        "full_name": "Sample Holder",
        "passport_number": f"T{i:07d}",
        "date_of_birth": date(1990, 1, 1),
        "passport_expiry": date(2030, 1, 1),
        **(card or {}),
    }
    await db.execute(
        "UPDATE clients SET full_name=$2, passport_number=$3, date_of_birth=$4, passport_expiry=$5,"
        " birth_date=$6, status=coalesce($7,status) WHERE id=$1",
        i,
        card["full_name"],
        card["passport_number"],
        card["date_of_birth"],
        card["passport_expiry"],
        card.get("birth_date"),
        status,
    )
    read_as = {
        "full_name": "Holder Sample",
        "passport_number": f"T{i:07d}",
        "date_of_birth": "1990-01-01",
        "expiry_date": "2030-01-01",
    }
    data = read_as if extraction is None else extraction
    fields = {"created_at": stamp, "ocr_extracted_data": json.dumps(data), **(doc or {})}
    marks = ",".join("$" + str(n + 2) for n in range(len(fields)))
    row = await db.fetchval(
        f"INSERT INTO documents(client_id,{','.join(fields)}) VALUES ($1,{marks}) RETURNING id",
        i,
        *fields.values(),
    )
    await db.execute(
        "INSERT INTO crm_passport_ocr_jobs VALUES ($1,$2,$3,$4)", row, i, job, job_at or stamp
    )


@pytest.mark.asyncio
async def test_passports_count_a_correct_reading_and_wait_for_the_rest_until_the_period_closes(
    live_db, monkeypatch
):
    db = live_db
    goals = {"passports": [2000, 7000, 9000]}
    async with clients(db, monkeypatch, {"passports": PASSPORTS}, goals) as (http, user, clock):
        await schemas(db)
        await db.execute(PASSPORT_SCHEMA)
        await db.execute("DROP SCHEMA IF EXISTS passport_fn_scratch CASCADE")
        await db.execute(PASSPORT_FUNCTION)
        try:
            await _passports_scenario(db, http, clock)
        finally:
            await db.execute("SET search_path TO pg_temp,pg_catalog")
            await db.execute("DROP SCHEMA passport_fn_scratch CASCADE")


async def _passports_scenario(db, http, clock):
    # Baseline: 1 correct, 2 a reading without dates, 3 a job held for review, 4 another number.
    await passport(db, 1, PRE)
    await passport(
        db, 2, PRE, extraction={"full_name": "Holder Sample", "passport_number": "T0000002"}
    )
    await passport(db, 3, PRE, job="review", doc={"ocr_status": "review"})
    await passport(db, 4, PRE, card={"passport_number": "X9999999"})
    opened = STAMP - timedelta(days=10)
    # 5 is repaired after the baseline ended: it never becomes a baseline success.
    await passport(db, 5, PRE, job_at=STAMP)
    # 12 is read in other letters and punctuation and only has the older birth column,
    # 19 is correct, then archived and deleted: it stays counted.
    await passport(db, 11, opened)
    await passport(
        db,
        12,
        opened,
        card={
            "passport_number": "t 0000012",
            "birth_date": date(1990, 1, 1),
            "date_of_birth": None,
        },
        extraction={
            "full_name": "SAMPLE, holder",
            "passport_number": "T0000012",
            "date_of_birth": "1990-01-01",
            "expiry_date": "2030-01-01",
        },
    )
    for i in range(13, 18):
        await passport(db, i, opened)
    # 18 is read with a repeated word: the same set of words as the card.
    await passport(
        db,
        18,
        opened,
        extraction={
            "full_name": "Holder Sample Holder",
            "passport_number": "T0000018",
            "date_of_birth": "1990-01-01",
            "expiry_date": "2030-01-01",
        },
    )
    await passport(
        db, 19, opened, doc={"is_archived": True, "deleted_at": opened + timedelta(days=1)}
    )
    # 20 is read under another name: not a success, waits then counts as not read.
    await passport(db, 20, opened, card={"full_name": "Another Holder"})
    # 26 carries an expiry that is no calendar date: it never equals the card and cannot break the reading.
    await passport(
        db,
        26,
        opened,
        extraction={
            "full_name": "Holder Sample",
            "passport_number": "T0000026",
            "date_of_birth": "1990-01-01",
            "expiry_date": "2030-99-99",
        },
    )
    # 27 is read the day after the period closed: not a success of this period.
    await passport(db, 27, opened, job_at=CLOSE + timedelta(days=1))
    # One client is one unit: 28 sent the same passport three times and counts once, 29 sent a blurred
    # photo (held for review) and then a clear one: a success, 30 sent a blurred one and deleted it:
    # still in the count, still a miss.
    await passport(db, 28, opened)
    for _ in range(2):
        await passport(db, 28, opened, more=True)
    await passport(db, 29, opened, job="review", doc={"ocr_status": "review"})
    await passport(db, 29, opened + timedelta(hours=2), more=True)
    await passport(db, 30, opened, job="review", doc={"ocr_status": "review", "deleted_at": opened})
    # Not counted: a family document, an inactive client, a document that is not a passport,
    # one outside the period, one with no queue row.
    await passport(db, 21, opened, doc={"family_member_id": 5})
    await passport(db, 22, opened, status="inactive")
    await passport(db, 23, opened, doc={"document_type": "visa"})
    await passport(db, 24, PRE - timedelta(days=40))
    await passport(db, 25, opened)
    await db.execute("DELETE FROM crm_passport_ocr_jobs WHERE client_id=25")
    got = item(await read(http), "passports")
    # While the period is open the unread one is waiting, never a failure.
    assert got["reading"]["status"] == "incomplete"
    assert (got["reading"]["counted"], got["reading"]["expected"]) == (16, 20)
    assert got["reading"]["detail"].startswith("4 client(s) have no passport read correctly yet")
    clock[0] = CLOSE
    got = item(await read(http), "passports")
    assert got["values"] == {"n": 15, "base_n": 5, "before": 1, "after": 11}
    assert got["reading"]["status"] == "ready"
    assert await db.fetchval("SELECT count(*) FROM hr_impact_proofs") == 0


async def far_buyers(db):
    """Two customers of six months ago, one still open from then, and one of this month."""
    from backend.app.services.hr.impact_cohorts import Cohort, Window

    await schemas(db)
    long_ago = datetime(2026, 6, 20, 12, tzinfo=BALI)
    for i, at in ((1, long_ago), (2, long_ago), (3, long_ago), (4, STAMP)):
        await matched(db, i, at)
        if i != 3:
            await receipt(db, i, at + timedelta(hours=1))
    # 200 days before the month
    cohort = Cohort(**study("CUSTOMER0001", **{**ENTRY, "baseline": "2026-06-15"}))
    return cohort, Window.of(START, date(2027, 2, 1), STAMP + timedelta(days=1), cohort)


@pytest.mark.asyncio
async def test_a_deleted_visit_changes_nothing_in_the_period_before(live_db):
    """A visit may be gone after 90 days, a comparison may look back 366: the link with the client is enough."""
    from backend.app.services.hr import impact_attribution, impact_receipts

    cohort, window = await far_buyers(live_db)

    async def measured():
        paid = await impact_receipts.payments(live_db, cohort, window, START)
        return paid, await impact_attribution.qualified(live_db, cohort, window, window.now)

    there = await measured()
    assert there[0].issue == "" and len(there[1][0]) == 4
    facts = there[0].facts
    assert {k: facts[k] for k in ("base_n", "before", "n", "after")} == {
        "base_n": 3,
        "before": 2,
        "n": 1,
        "after": 1,
    }
    await live_db.execute("DELETE FROM funnel_sessions WHERE session_id<>'session-4'")
    assert await measured() == there
    await live_db.execute("DELETE FROM funnel_sessions")
    assert await measured() == there


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "contradiction",
    [
        "UPDATE funnel_sessions SET converted_to_client_id=(SELECT uuid FROM clients WHERE id=4)"
        " WHERE session_id='session-1'",
        "UPDATE funnel_sessions SET converted_to_client_id=NULL WHERE session_id='session-1'",
        "DELETE FROM funnel_attributions WHERE session_id='session-1'",
    ],
)
async def test_a_visit_that_is_still_there_must_name_the_same_client(live_db, contradiction):
    from backend.app.services.hr import impact_receipts

    cohort, window = await far_buyers(live_db)
    await live_db.execute(contradiction)
    facts = (await impact_receipts.payments(live_db, cohort, window, START)).facts
    assert (facts["base_n"], facts["before"]) == (2, 1)
