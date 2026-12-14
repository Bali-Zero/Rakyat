"""The production HTTP handlers read live business rows. No member submission is needed."""

import json
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta

import asyncpg
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import hr_impact as api
from backend.app.services.hr import impact
from backend.app.services.hr import impact_observations as feeds
from backend.app.services.hr.impact import BALI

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


SPEED = study(baseline="2026-12-01", workflow="journey", engine="server", steps=3)


@asynccontextmanager
async def clients(db, monkeypatch, sources, targets=None):
    from pathlib import Path

    await db.execute("""
        CREATE TEMP TABLE team_members(id varchar(36) PRIMARY KEY, email text, role text, active bool);
        INSERT INTO team_members VALUES
        ('owner','reviewer@example.test','admin',true),('member','participant@example.test','consultant',true);
        CREATE TEMP TABLE workflow_analytics (
          id bigserial PRIMARY KEY, workflow_id text DEFAULT gen_random_uuid()::text, workflow_type text, source text, steps_count int,
          execution_time_ms int, timestamp timestamptz);
    """)
    root = Path(__file__).parents[2] / "db/migrations_v2"
    for name in ("479_hr_impact_proofs.sql", "481_hr_impact_observations.sql"):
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


async def timing(db, stamp, ms):
    await db.execute(
        "INSERT INTO workflow_analytics(workflow_type,source,steps_count,execution_time_ms,timestamp) "
        "VALUES ('journey','server',3,$1,$2)",
        ms,
        stamp,
    )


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
STALL = study("SETTLE00001", service=SERVICE)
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


async def schemas(db):
    await db.execute("""
      CREATE TEMP TABLE clients(id int PRIMARY KEY,uuid uuid DEFAULT gen_random_uuid(),
        deleted_at timestamptz,created_at timestamptz,first_contact_date timestamptz,
        status text DEFAULT 'active', phone_normalized text, tags text[]);
      CREATE TEMP TABLE practice_types(id int PRIMARY KEY,code text);
      INSERT INTO practice_types VALUES (1,'example'),(2,'unrelated');
      CREATE TEMP TABLE practices(id int PRIMARY KEY,client_id int,practice_type_id int DEFAULT 1,
        created_at timestamptz,client_visible bool DEFAULT true,status text DEFAULT 'on_process',
        payment_status text DEFAULT 'unpaid',paid_amount numeric DEFAULT 0);
      CREATE TEMP TABLE documents(id serial,practice_id int,client_id int,created_at timestamptz,
        uploaded_source text DEFAULT 'client',deleted_at timestamptz,is_archived bool,
        client_visible bool DEFAULT true,file_id text DEFAULT 'stub',file_url text,file_size_kb int DEFAULT 1,
        status text DEFAULT 'received');
      CREATE TEMP TABLE client_invitations(id serial,client_id int,created_at timestamptz,
        used_at timestamptz,expires_at timestamptz);
      CREATE TEMP TABLE invoices(id int PRIMARY KEY,client_id int,practice_id int,
        amount_idr numeric DEFAULT 1,paid_amount_idr numeric DEFAULT 1,pph_expected_idr numeric,
        paid_date timestamptz,created_at timestamptz);
      CREATE TEMP TABLE reconciliation_log(id bigserial PRIMARY KEY, invoice_ids jsonb,practice_id int,
        status_before text DEFAULT 'unpaid',status_after text DEFAULT 'paid',reversal_of_id bigint,
        amount_applied_idr bigint DEFAULT 1,confirmed_at timestamptz,note text);
      CREATE TEMP TABLE practice_status_log(practice_id int,changed_at timestamptz,new_status text);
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
LEADS = study("ENQUIRIES01", **ENTRY)


async def matched(db, i, stamp):
    import hashlib

    sid = f"session-{i}"
    await practice(db, i, stamp)
    await db.execute("INSERT INTO funnel_sessions SELECT $2,uuid FROM clients WHERE id=$1", i, sid)
    await db.execute(
        "INSERT INTO funnel_attributions SELECT $2,uuid,'visa',$3,$3 FROM clients WHERE id=$1",
        i,
        sid,
        stamp,
    )
    await db.execute(
        """
        INSERT INTO lead_intents(id,context,source,created_at,matched_client_id,matched_at,expires_at)
        VALUES ($1,$2::text::jsonb,'article',$3,$4,$3,$3::timestamptz+interval '24 hours')
    """,
        f"journey{i}",
        json.dumps(
            {
                "funnel_session_sha256": hashlib.sha256(sid.encode()).hexdigest(),
                "slug": "sample-article",
            }
        ),
        stamp,
        str(i),
    )
    return hashlib.sha256(f"visit:journey{i}".encode()).hexdigest()


async def receipt(db, i, stamp, started=None):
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
    if started:
        await db.execute("INSERT INTO practice_status_log VALUES($1,$2,'on_process')", i, started)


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
        assert item(await read(http), "leads")["reading"]["status"] == "attribution"
        exposures[14] = observation(15, PRE, control=True, handoff=baseline_visit)
        clock[0] += timedelta(seconds=1)
        await feeds.publish(db, who, MONTH, "leads", clock[0], 40, exposures)
        initial = await read(http)
        assert item(initial, "leads")["observed"] == 10
        assert initial["provisional"] == 42
        assert not any(
            x in json.dumps(initial)
            for x in ("journey1", "session-1", "sample-article", "contact-1")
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
        await db.execute("""INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp)
                SELECT workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp FROM workflow_analytics""")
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
            INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp)
            SELECT 'copy','journey','server',3,100,$1 FROM generate_series(1,10020)
        """,
            STAMP,
        )
        assert (await read(http))["provisional"] == 35
        await db.execute(
            """INSERT INTO workflow_analytics(workflow_id,workflow_type,source,steps_count,execution_time_ms,timestamp)
               VALUES ('copy','journey','server',3,500,$1)""",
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
async def test_starts_maturity_causes_and_undo(live_db, monkeypatch):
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


async def another_invoice(db, when):
    await db.execute(
        "INSERT INTO invoices(id,practice_id,client_id,paid_date,created_at) VALUES(99,1,1,$1,$1)",
        when,
    )
    await db.execute(
        """INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at,status_before)
           SELECT '[99]',1,$1,payment_status FROM practices WHERE id=1""",
        when,
    )
    await db.execute(
        "UPDATE practices SET payment_status='paid',paid_amount=paid_amount+1 WHERE id=1"
    )


@pytest.mark.asyncio
async def test_first_standing_invoice_after_reversal(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        clock[0] = STAMP + timedelta(hours=3)
        await receipt(db, 1, STAMP)
        await reverse(db, 1, STAMP + timedelta(hours=1))
        assert item(await read(http), "paid")["observed"] == 0
        await another_invoice(db, STAMP + timedelta(hours=2))
        assert item(await read(http), "paid")["observed"] == 1


@pytest.mark.asyncio
async def test_one_case_in_two_open_months_counts_first_payment_once(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {
                    MONTH: {"stalls": STALL},
                    "2027-02": {"stalls": study("SECONDCASE1", service=SERVICE)},
                }
            ),
        )
        clock[0] = CLOSE + timedelta(days=2)
        first = CLOSE - timedelta(days=1)
        await practice(db, 1, first)
        await receipt(db, 1, first, first)
        await another_invoice(db, CLOSE)
        assert (await read(http))["provisional"] == 35
        assert (await read(http, "2027-02"))["provisional"] is None


@pytest.mark.asyncio
async def test_same_lag_same_baseline_and_current_payment_rate(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        month = "2027-02"
        monkeypatch.setenv("KITA_IMPACT_COHORTS", json.dumps({month: {"paid": BUYERS}}))
        clock[0] = datetime(2027, 3, 1, tzinfo=BALI)
        for i, (intro, lag) in enumerate(((PRE, 1), (STAMP, 25), (CLOSE, 1)), 1):
            await matched(db, i, intro)
            await receipt(db, i, intro + timedelta(days=lag))
        # Same lookback for the prior and current comparison. A lead from the
        # month before the baseline is equally eligible when it converts.
        last = PRE - timedelta(days=31)
        await matched(db, 4, last)
        await receipt(db, 4, last + timedelta(days=25))
        result = item(await read(http, month), "paid")
        assert result["values"]["n"] == result["values"]["base_n"] == 2
        assert result["values"]["before"] == result["observed"] == 2


@pytest.mark.asyncio
async def test_prior_start_cannot_hide_missing_post_payment_start(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await practice(db, 1, PRE)
        await receipt(db, 1, STAMP, STAMP - timedelta(hours=1))
        clock[0] = STAMP + timedelta(hours=26)
        assert item(await read(http), "stalls")["reading"]["status"] == "cause"


@pytest.mark.asyncio
@pytest.mark.parametrize("settlements", ["replace", "both", "together", "unlinked", "old-reversal"])
async def test_first_standing_case_not_invoice(live_db, monkeypatch, settlements):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        clock[0] = STAMP + timedelta(hours=30)
        start = PRE if settlements == "old-reversal" else STAMP
        await practice(db, 1, start)
        await receipt(db, 1, start, STAMP + timedelta(hours=3))
        if settlements in {"replace", "old-reversal"}:
            await reverse(db, 1, start + timedelta(minutes=10))
        if settlements in {"together", "unlinked"}:
            await db.execute(
                """INSERT INTO invoices(id,practice_id,client_id,paid_date,created_at)
                               VALUES (99,1,1,$1,$1)""",
                STAMP,
            )
            if settlements == "together":
                await db.execute("UPDATE reconciliation_log SET invoice_ids='[1,99]'")
        else:
            await another_invoice(db, STAMP + timedelta(hours=2))
        data = await read(http)
        source = item(data, "stalls")
        if settlements == "unlinked":
            assert source["reading"]["status"] == "incomplete" and data["provisional"] is None
            return
        assert source["reading"]["status"] == "ready"
        assert source["reading"]["counted"] == source["reading"]["expected"] == 1
        assert data["provisional"] == 35
        if settlements in {"replace", "both"}:
            await db.execute(
                "UPDATE practice_status_log SET changed_at=$1", STAMP + timedelta(hours=25)
            )
            expected = "cause" if settlements == "both" else "ready"
            assert item(await read(http), "stalls")["reading"]["status"] == expected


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


async def split_payment(db, deposit, balance, started=None):
    """The deposit is partial. A separately reconciled balance closes the case."""
    await receipt(db, 1, deposit, started)
    await db.execute(
        """
      INSERT INTO invoices(id,practice_id,client_id,paid_date,created_at)
      VALUES(99,1,1,$1,$1)
    """,
        balance,
    )
    await db.execute(
        """
      UPDATE reconciliation_log SET status_after='partial' WHERE practice_id=1
    """
    )
    await db.execute(
        """
      INSERT INTO reconciliation_log(invoice_ids,practice_id,confirmed_at,status_before)
      VALUES ('[99]',1,$1,'partial')
    """,
        balance,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("day", [-31, -4])
async def test_complete_receipt_times_only_the_balance(live_db, monkeypatch, day):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
        await schemas(db)
        deposit = STAMP + timedelta(days=day)
        await practice(db, 1, deposit)
        await split_payment(db, deposit, STAMP, STAMP + timedelta(hours=2))
        await practice(db, 2, STAMP)
        await receipt(db, 2, STAMP, STAMP)
        clock[0] = STAMP + timedelta(hours=25)
        row = item(await read(http), "stalls")
        assert row["reading"]["status"] == "ready" and row["values"] == {"n": 2, "late": 0}
        await db.execute(
            "UPDATE practice_status_log SET changed_at=$1 WHERE practice_id=1", deposit
        )
        late = await read(http)
        assert item(late, "stalls")["reading"]["status"] == "cause"
        assert late["provisional"] is None


@pytest.mark.asyncio
async def test_buyer_is_counted_only_in_the_balance_month(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS}) as (http, user, clock):
        await schemas(db)
        monkeypatch.setenv(
            "KITA_IMPACT_COHORTS",
            json.dumps(
                {MONTH: {"paid": BUYERS}, "2027-02": {"paid": study("CUSTOMER0002", **ENTRY)}}
            ),
        )
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await split_payment(db, STAMP, CLOSE)
        clock[0] = CLOSE + timedelta(hours=12)
        assert item(await read(http), "paid")["observed"] == 0
        feb = item(await read(http, "2027-02"), "paid")
        assert feb["observed"] == 1 and feb["values"]["n"] == 1
        await reverse(db, 1, clock[0])
        assert item(await read(http, "2027-02"), "paid")["observed"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "defect", ["missing", "undated", "partial", "foreign", "empty", "scalar", "future", "malformed"]
)
async def test_post_close_links_require_every_invoice(live_db, monkeypatch, defect):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, user, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        await matched(db, 2, STAMP)
        await receipt(db, 2, STAMP, STAMP)
        early = CLOSE - timedelta(hours=2)
        posted = CLOSE + timedelta(hours=1)
        await receipt(db, 1, early, posted)
        links = {"empty": "[]", "scalar": "1", "malformed": '[1,"99"]'}.get(defect, "[1,99]")
        await db.execute(
            """
            UPDATE reconciliation_log SET confirmed_at=$1, invoice_ids=$2::text::jsonb
            WHERE practice_id=1
        """,
            posted,
            links,
        )
        if defect not in {"missing", "empty", "scalar", "malformed"}:
            await db.execute(
                """
              INSERT INTO invoices (id,practice_id,client_id,created_at,paid_date,paid_amount_idr)
              VALUES(99,1,$1,$2,$3,$4)
            """,
                2 if defect == "foreign" else 1,
                early,
                None
                if defect == "undated"
                else (posted + timedelta(days=1) if defect == "future" else early),
                0 if defect == "partial" else 1,
            )
        clock[0] = CLOSE + timedelta(days=2)
        data = await read(http)
        for key in ("paid", "stalls"):
            assert item(data, key)["reading"]["status"] == "incomplete"
        assert data["provisional"] is None
        # The correct single invoice recorded after close still belongs to the prior month.
        await db.execute("UPDATE reconciliation_log SET invoice_ids='[1]' WHERE practice_id=1")
        await db.execute(
            "UPDATE invoices SET practice_id=NULL,paid_amount_idr=0,paid_date=NULL WHERE id=99"
        )
        data = await read(http)
        assert item(data, "paid")["observed"] == 2 and item(data, "stalls")["values"]["n"] == 2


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
async def test_date_only_requires_maturity_and_a_provable_start(live_db, monkeypatch):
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
@pytest.mark.parametrize(
    "missing", ["partial", "invalid", "undated", "foreign", "reversed", "unlinked"]
)
async def test_deposit_still_needs_full_evidence(live_db, monkeypatch, missing):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        balance = STAMP + timedelta(days=1)
        await split_payment(db, STAMP, balance, balance)
        clock[0] = balance + timedelta(hours=25)
        good = await read(http)
        assert item(good, "paid")["observed"] == 1 and good["provisional"] == 35
        if missing == "reversed":
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,reversal_of_id,confirmed_at)
               SELECT practice_id,id,$1 FROM reconciliation_log WHERE status_after='partial'""",
                clock[0],
            )
        else:
            await db.execute(
                {
                    "partial": "UPDATE invoices SET paid_amount_idr=0 WHERE id=1",
                    "invalid": "UPDATE reconciliation_log SET invoice_ids='[1,555]' WHERE status_after='partial'",
                    "undated": "UPDATE invoices SET paid_date=NULL WHERE id=1",
                    "foreign": "UPDATE invoices SET client_id=10 WHERE id=1",
                    "unlinked": "UPDATE reconciliation_log SET invoice_ids='[]' WHERE status_after='partial'",
                }[missing]
            )
        result = await read(http)
        for metric in ["paid", "stalls"]:
            assert item(result, metric)["reading"]["status"] == "incomplete"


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
        assert (
            item(result, "paid")["reading"]["status"] == "incomplete"
            and result["provisional"] is None
        )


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
@pytest.mark.parametrize(
    "bad", ["cleared", "null", "late", "same", "moved", "missing", "earlier", "unpaid"]
)
async def test_every_required_bill_and_posting_must_stand(live_db, monkeypatch, bad):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await matched(db, 10, PRE)
        await matched(db, 1, STAMP)
        balance = STAMP + timedelta(days=1)
        confirmed = STAMP + timedelta(days=4)
        await split_payment(db, STAMP, balance, balance)
        await db.execute(
            "UPDATE reconciliation_log SET confirmed_at=$1 WHERE status_after='paid'", confirmed
        )
        clock[0] = confirmed + timedelta(hours=1)
        good = await read(http)
        assert item(good, "paid")["observed"] == 1 and good["provisional"] == 35
        if bad == "cleared":
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,reversal_of_id,confirmed_at)
            SELECT practice_id,id,$1 FROM reconciliation_log WHERE status_after='partial'""",
                clock[0],
            )
            await db.execute("UPDATE invoices SET paid_amount_idr=0,paid_date=NULL WHERE id=1")
        elif bad in ("null", "late", "same"):
            when = {"null": None, "late": clock[0], "same": confirmed}[bad]
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,status_after,invoice_ids,confirmed_at)
             VALUES(1,'partial','[999]',$1)""",
                when,
            )
        elif bad == "moved":
            # A zero-value link rewrites a deposit-only invoice between the closing
            # transfer and its posting. The later closing cannot vouch for that day.
            await db.execute("UPDATE invoices SET paid_date='2027-01-22 00:00:00+00' WHERE id=1")
            await db.execute(
                """INSERT INTO reconciliation_log(practice_id,status_before,invoice_ids,confirmed_at,amount_applied_idr)
             VALUES(1,'paid','[1]',$1,0)""",
                confirmed,
            )
        elif bad == "missing":
            await db.execute(
                "UPDATE reconciliation_log SET amount_applied_idr=0 WHERE status_after='partial'"
            )
            await db.execute(
                "UPDATE reconciliation_log SET invoice_ids='[1,99]' WHERE status_after='paid'"
            )
        elif bad == "earlier":
            await db.execute(
                "UPDATE reconciliation_log SET confirmed_at=$1 WHERE status_after='partial'",
                STAMP - timedelta(hours=1),
            )
        else:
            await db.execute(
                """INSERT INTO invoices(id,practice_id,client_id,created_at,paid_amount_idr)
            VALUES (88,1,1,$1,0)""",
                STAMP,
            )
        held = await read(http)
        for metric in ("paid", "stalls"):
            assert item(held, metric)["reading"]["status"] == "incomplete"
        assert held["provisional"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["unknown", "unconfirmed", "competitor", "later", "new"])
async def test_customer_history_includes_undated_and_late_entries(live_db, monkeypatch, kind):
    db = live_db
    async with clients(db, monkeypatch, {"paid": BUYERS, "stalls": STALL}) as (http, _, clock):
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
            assert item(result, "stalls")["reading"]["expected"] == 1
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


@pytest.mark.asyncio
async def test_a_new_maturing_case_cannot_free_a_valid_outstanding_finding(live_db, monkeypatch):
    import hashlib

    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, user, clock):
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
        await practice(db, 2, last)
        await receipt(db, 2, last, last)
        assert item(await read(http), "stalls")["reading"]["status"] == "maturing"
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
async def test_undo_must_precede_the_replacement_even_at_the_same_timestamp(live_db, monkeypatch):
    db = live_db
    async with clients(db, monkeypatch, {"stalls": STALL}) as (http, _, clock):
        await schemas(db)
        await practice(db, 1, STAMP)
        await receipt(db, 1, STAMP, STAMP + timedelta(hours=1))
        await reverse(db, 1, STAMP)
        await another_invoice(db, STAMP)
        clock[0] += timedelta(hours=27)
        assert item(await read(http), "stalls")["reading"]["status"] == "ready"
        await db.execute("UPDATE reconciliation_log SET id=100 WHERE reversal_of_id IS NOT NULL")
        assert item(await read(http), "stalls")["reading"]["status"] == "incomplete"
