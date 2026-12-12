"""Kita's desk (V6a) on a real PostgreSQL: every open practice the caller may see, by whose turn it is.

The world is the one of ``test_waits_for_pg`` (a scratch schema first on the search path inside the
rolled-back transaction: practices, slots, cards, cases and links), with the few tables this read
adds: a deleted client, the status log, the filings (migration 459), the follow-ups and the reuse
decisions (454). Invented names and ``example.test`` mailboxes only.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps import process_access
from backend.app.routers import crm_practice_summary as route
from backend.services.crm import practice_filings
from backend.services.crm.document_reuse import (
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)
from backend.services.crm.practice_summary import (
    DESK_COLUMNS,
    DESK_STATUSES,
    desk_column,
    practice_desk,
    practice_summary,
)
from backend.services.crm.waits_for import waits_for_practice, waits_for_practices
from backend.tests.db.test_practice_summary_pg import Spy
from backend.tests.db.test_service_links_pg import group, type_id
from backend.tests.db.test_situation_write_pg import _forward
from backend.tests.db.test_waits_for_delivered_pg import FOLLOWUPS
from backend.tests.db.test_waits_for_pg import (
    OTHER,
    SPONSOR,
    STAY,
    WHO,
    case_of,
    needs,
    practice,
    slot,
    world,
)

TODAY = date(2026, 12, 10)
NOBODY = "nobody@example.test"
EXTRA_DDL = """
ALTER TABLE clients ADD COLUMN deleted_at timestamptz;
CREATE TABLE documents (
    id serial PRIMARY KEY, client_id integer, practice_id integer, document_type varchar(50),
    file_name text, status varchar(20), expiry_date date, deleted_at timestamptz,
    family_member_id integer, is_archived boolean DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(), notes text, intake_idempotency_key text
);
CREATE TABLE practice_status_log (
    id serial PRIMARY KEY, practice_id integer, old_status text, new_status text,
    changed_at timestamptz DEFAULT now(), changed_by text
);
"""


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


async def _card(conn, typ, document_type, provider, reuse="fresh"):
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true) "
        "ON CONFLICT DO NOTHING",
        typ,
    )
    await conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source,
            sort_order, active)
           VALUES ($1, $2, 'Zz Label', 'Zz Text', $3, $4, 'house', 1, true)""",
        typ,
        document_type,
        provider,
        reuse,
    )


async def _filing(conn, practice_id, expected_by, filed_on=date(2026, 11, 1)):
    await conn.execute(
        "INSERT INTO practice_filings (practice_id, filed_on, expected_by, recorded_by) "
        "VALUES ($1, $2, $3, 'consultant@example.test')",
        practice_id,
        filed_on,
        expected_by,
    )


async def _since(conn, practice_id, status, days):
    await conn.execute(
        "INSERT INTO practice_status_log (practice_id, new_status, changed_at) "
        "VALUES ($1, $2, now() - ($3::int * interval '1 day'))",
        practice_id,
        status,
        days,
    )


COMPANY_DDL = """
CREATE TABLE companies (id serial PRIMARY KEY, company_name text);
CREATE TABLE client_company_links (
    id serial PRIMARY KEY, client_id integer, company_id integer REFERENCES companies(id),
    role text, status text, end_date date
);
CREATE TABLE company_documents (
    id serial PRIMARY KEY,
    company_id integer NOT NULL REFERENCES companies(id),
    document_type varchar(100) NOT NULL,
    file_name text, fiscal_year integer, expiry_date date,
    status text NOT NULL DEFAULT 'active',
    deleted_at timestamptz,
    is_archived boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""


async def desk_world(conn, monkeypatch) -> dict:
    """Waits world plus one practice per row of the turn table and per filing case, and the
    practices that must not be listed. ``w['expected']`` maps a name to (column, id)."""
    w = await world(conn)
    await conn.execute(EXTRA_DDL)
    await conn.execute(FOLLOWUPS)
    await conn.execute(COMPANY_DDL)
    for name in (
        "383_practice_delivery.sql",
        "397_practice_document_requests.sql",
        "428_practice_subject_company.sql",
        "454_practice_document_reuse_decisions.sql",
        "459_practice_filings.sql",
        "461_practice_stay_dates.sql",
        "473_company_document_reuse.sql",
    ):
        await conn.execute(_forward(name))
    other_t, client = w["other_t"], w["client"]
    prep_t = await type_id(conn, "zz_prepare", name="Zz Prepare")
    await _card(conn, prep_t, "zz_us", "us")
    reuse_t = await type_id(conn, "zz_reuse_t", name="Zz Reuse")
    await _card(conn, reuse_t, "zz_paper", "client", "client_file")
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_reuse_t")
    mine, got = {}, {}

    async def add(name, column, typ=other_t, status="waiting_documents", **kw):
        got[name] = await practice(conn, w, typ, status=status, **kw)
        mine[name] = column
        return got[name]

    got["holder"], got["dependent"] = w["holder"], w["dependent"]
    mine["holder"], mine["dependent"] = "ours", "ours"  # the dependent waits for the holder
    await add("client", "client")
    await slot(conn, got["client"], "zz_a")
    await add("plain", "ours", status="inquiry")
    await _since(conn, got["plain"], "inquiry", 5)
    await add("prepare", "ours", prep_t)
    await slot(conn, got["prepare"], "zz_us")
    await _since(conn, got["prepare"], "waiting_documents", 2)
    await add("accounting", "accounting", status="sending_invoice")
    for name, column, status, expected in (
        ("future", "authority", "on_process", date(2026, 12, 15)),
        ("due_today", "authority", "on_process", TODAY),
        ("undated", "authority", "on_process", None),
        ("yesterday", "ours", "on_process", date(2026, 12, 9)),
        ("month_late", "ours", "on_process", date(2026, 11, 10)),
        ("filed_in_invoice", "authority", "sending_invoice", date(2026, 12, 20)),
    ):
        await add(name, column, status=status)
        await _filing(conn, got[name], expected)
    # a proposal: the paper a verified slot of the case already holds is ours to check
    client_2 = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Reuse') RETURNING id"
    )
    source = await practice(conn, w, reuse_t, status="on_process", client=client_2)
    target = await practice(conn, w, reuse_t, status="waiting_documents", client=client_2)
    await case_of(conn, source, target)
    await slot(conn, source, "zz_paper", "verified")
    await slot(conn, target, "zz_paper")
    got["source"], got["proposed"] = source, target
    mine["source"], mine["proposed"] = "ours", "ours"
    # the rows of the turn table that wait on a live request or a rejected paper, a filing already
    # answered, a stage the log never recorded, and a slot that waits for a result still to follow
    await add("asked", "client", status="on_process")
    asked = await slot(conn, got["asked"], "zz_asked")
    await conn.execute(
        "INSERT INTO practice_document_requests (practice_id, required_document_id, document_type,"
        " label, client_text, reason, requested_by) VALUES ($1, $2, 'zz_asked', 'Zz Label',"
        " 'Zz Text', 'Zz reason', 'consultant@example.test')",
        got["asked"],
        asked,
    )
    await add("rejected", "client", status="on_process")
    await slot(conn, got["rejected"], "zz_rejected", "rejected")
    await add("answered", "ours", status="on_process")
    await conn.execute(
        "INSERT INTO practice_filings (practice_id, filed_on, expected_by, answered_on, answer,"
        " recorded_by, answered_by) VALUES ($1, $2, $3, $4, 'issued', 'consultant@example.test',"
        " 'consultant@example.test')",
        got["answered"],
        date(2026, 11, 1),
        date(2026, 12, 20),
        date(2026, 11, 15),
    )
    await add("nolog", "ours", status="inquiry")
    await _since(conn, got["nolog"], "waiting_documents", 9)  # a row, but not of its status
    follow_t = await type_id(conn, "zz_follow", name="Zz Follow")
    await group(conn, "zz_follow", follow_t)
    await needs(conn, "zz_holder", "zz_follow", "current_stay_permit")
    followed_source = await practice(conn, w, w["holder_t"], status="completed")
    await add("followed", "ours", follow_t)
    await case_of(conn, followed_source, got["followed"])
    await slot(conn, got["followed"], "current_stay_permit")
    await conn.execute(
        "INSERT INTO practice_visa_followups (practice_id) VALUES ($1)", followed_source
    )
    # not on the desk
    absent = {}
    for name, status in (
        ("completed", "completed"),
        ("cancelled", "cancelled"),
        ("legacy", "in_progress"),
    ):
        absent[name] = await practice(conn, w, other_t, status=status)
    absent["followed_source"] = followed_source
    absent["theirs"] = await practice(conn, w, other_t, status="waiting_documents", who=OTHER)
    gone = await conn.fetchval("INSERT INTO clients (full_name) VALUES ('Zz Gone') RETURNING id")
    absent["gone"] = await practice(conn, w, other_t, status="waiting_documents", client=gone)
    await conn.execute("UPDATE clients SET deleted_at = now() WHERE id = $1", gone)
    w.update(got=got, columns=mine, absent=absent, reuse_type=reuse_t, client=client)
    return w


@pytest_asyncio.fixture
async def desk(db_tx, monkeypatch):
    monkeypatch.setattr(process_access, "OWNER_EMAILS", {"owner@example.test"})
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", "{}")
    w = await desk_world(db_tx, monkeypatch)
    return db_tx, w


async def reads(conn, owners):
    """What the route reads before the desk statement."""
    proposals = await reuse_proposals_to_confirm(conn, owners, limit=2**62)
    proposed = [p["slot_id"] for x in proposals["practices"] for p in x["proposals"]]
    waits = await waits_for_practices(conn, owners, list(DESK_STATUSES))
    waiting = {
        s["slot_id"]: (s["from_practice_id"], s["from_service"])
        for slots in waits.values()
        for s in slots
    }
    return proposed, waiting


async def read_desk(conn, owners=(WHO,), today=TODAY):
    owners = list(owners) if owners is not None else None
    proposed, waiting = await reads(conn, owners)
    return await practice_desk(
        conn,
        owners,
        today,
        proposed_slot_ids=proposed,
        waiting=waiting,
        day_count=practice_filings.working_days_after,
    )


def ids(columns):
    return {key: [row["practice_id"] for row in rows] for key, rows in columns.items()}


@pytest.mark.asyncio
async def test_one_practice_per_turn_row_and_filing_case_sits_in_its_column(desk):
    conn, w = desk
    got = ids(await read_desk(conn))
    for column in DESK_COLUMNS:
        expected = {w["got"][n] for n, c in w["columns"].items() if c == column}
        assert set(got[column]) == expected, column
    listed = [i for rows in got.values() for i in rows]
    assert len(listed) == len(set(listed)) == len(w["got"])


@pytest.mark.asyncio
async def test_completed_cancelled_legacy_other_assignee_and_deleted_client_are_absent(desk):
    conn, w = desk
    listed = {i for rows in ids(await read_desk(conn)).values() for i in rows}
    assert listed.isdisjoint(w["absent"].values())
    own = {i for rows in ids(await read_desk(conn, [OTHER])).values() for i in rows}
    assert own == {w["absent"]["theirs"]}
    assert ids(await read_desk(conn, [NOBODY])) == {key: [] for key in DESK_COLUMNS}


@pytest.mark.asyncio
async def test_a_late_filing_is_ours_again_and_a_due_day_is_not_late(desk):
    conn, w = desk
    columns = await read_desk(conn)
    rows = {r["practice_id"]: r for c in columns.values() for r in c}
    got = w["got"]
    for name in ("yesterday", "month_late"):
        assert got[name] in ids(columns)["ours"], name
    for name in ("due_today", "future", "undated", "filed_in_invoice"):
        assert got[name] in ids(columns)["authority"], name
    assert rows[got["yesterday"]]["filing"]["late_days"] == 1
    assert rows[got["month_late"]]["filing"]["late_days"] == 30
    for name in ("due_today", "future", "undated", "filed_in_invoice"):
        assert rows[got[name]]["filing"]["late_days"] == 0
    assert rows[got["undated"]]["filing"]["expected_by"] is None
    # filed 2026-11-01, counted to 2026-12-10 with the working days of the committed calendar
    days = practice_filings.working_days_after(date(2026, 11, 1), TODAY)
    assert rows[got["future"]]["filing"]["day"] == days
    assert rows[got["future"]]["filing"]["filed_on"] == "2026-11-01"
    assert rows[got["client"]]["filing"] is None


@pytest.mark.asyncio
async def test_the_order_in_a_column(desk):
    conn, w = desk
    columns = await read_desk(conn)
    got = w["got"]
    names = {v: k for k, v in got.items()}
    ours = [names[i] for i in ids(columns)["ours"]]
    # late first (30 days, then 1), then the oldest stage, no age last, ties by id
    assert ours[:4] == ["month_late", "yesterday", "plain", "prepare"]
    tail = ids(columns)["ours"][4:]
    assert tail == sorted(tail)
    authority = [names[i] for i in ids(columns)["authority"]]
    # the earliest expected day first, no expected day last
    assert authority == ["due_today", "future", "filed_in_invoice", "undated"]


@pytest.mark.asyncio
@pytest.mark.parametrize("owners", [(WHO,), None], ids=["staff", "admin"])
async def test_each_turn_equals_what_the_summary_routes_calls_give(desk, owners):
    conn, w = desk
    scope = list(owners) if owners is not None else None
    columns = await read_desk(conn, owners)
    seen = 0
    for column, rows in columns.items():
        for row in rows:
            p = row["practice_id"]
            found = await reuse_proposals_for_practice(conn, p, scope)
            slots = [x["slot_id"] for x in found["proposals"]] if found else []
            waits = await waits_for_practice(conn, p, scope)
            waiting = {
                s["slot_id"]: (s["from_practice_id"], s["from_service"])
                for s in (waits["slots"] if waits else [])
            }
            extra = {"waiting": waiting} if waiting else {}
            summary = await practice_summary(conn, p, "staff", proposed_slot_ids=slots, **extra)
            assert row["turn"] == summary["turn"], p
            assert row["stage"] == {k: summary["stage"][k] for k in ("key", "days")}, p
            filing = summary["filing"]
            parsed = None
            if filing is not None:
                expected = filing["expected_by"]
                parsed = {"expected_by": date.fromisoformat(expected) if expected else None}
            assert desk_column(summary["turn"], parsed, TODAY) == column, p
            seen += 1
    assert seen == len(w["got"]) + (0 if scope else 1)  # admin also sees the practice of another
    rows = {r["practice_id"]: r for c in columns.values() for r in c}
    assert rows[w["got"]["nolog"]]["stage"]["days"] is None  # no row of its own status
    assert rows[w["got"]["followed"]]["turn"]["detail"] == "Waiting for Zz Holder Permit"
    assert rows[w["got"]["asked"]]["turn"]["who"] == "client"
    assert rows[w["got"]["rejected"]]["turn"]["who"] == "client"
    assert rows[w["got"]["answered"]]["filing"] is None


@pytest.mark.asyncio
async def test_the_proposal_and_the_wait_reach_the_turn(desk):
    conn, w = desk
    rows = {r["practice_id"]: r for c in (await read_desk(conn)).values() for r in c}
    assert rows[w["got"]["proposed"]]["turn"]["detail"] == "1 document to check"
    assert rows[w["got"]["dependent"]]["turn"]["detail"] == "Waiting for Zz Holder Permit"
    assert rows[w["got"]["client"]]["turn"]["detail"] == "1 document missing"
    assert rows[w["got"]["prepare"]]["turn"]["detail"] == "1 document to prepare"
    assert rows[w["got"]["accounting"]]["turn"]["who"] == "accounting"


@pytest.mark.asyncio
async def test_the_row_names_the_service_the_client_and_the_person_and_nothing_else(desk):
    conn, w = desk
    stranger = await conn.fetchval(
        "INSERT INTO clients (full_name) VALUES ('Zz Else') RETURNING id"
    )
    foreign, blank = [
        await conn.fetchval(
            "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, $2) RETURNING id",
            owner,
            name,
        )
        for owner, name in ((stranger, "Zz Foreign"), (w["client"], "   "))
    ]
    mislinked = await practice(conn, w, w["other_t"], person=foreign, status="waiting_documents")
    blanked = await practice(conn, w, w["other_t"], person=blank, status="waiting_documents")
    rows = {r["practice_id"]: r for c in (await read_desk(conn)).values() for r in c}
    child = rows[w["got"]["dependent"]]
    assert set(child) == {
        "practice_id",
        "service",
        "practice_type_code",
        "client_name",
        "family_member_name",
        "assigned_to",
        "stage",
        "turn",
        "filing",
    }
    assert (child["service"], child["practice_type_code"]) == (
        "Zz Dependent Permit",
        "zz_dependent_permit",
    )
    assert (child["client_name"], child["family_member_name"]) == ("Zz Holder", "Zz Child")
    assert child["assigned_to"] == WHO
    assert rows[w["got"]["holder"]]["family_member_name"] is None
    assert rows[mislinked]["family_member_name"] is None  # a member row of another client
    assert rows[blanked]["family_member_name"] is None  # a blank name is no name
    assert set(child["stage"]) == {"key", "days"}


@pytest.mark.asyncio
async def test_the_waits_batch_equals_waits_for_practice(desk):
    conn, w = desk
    extra = await practice(conn, w, w["tax_t"])  # another dependent of the same holder
    await conn.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
        w["case"],
        extra,
        WHO,
    )
    await slot(conn, extra, STAY)
    # a candidate of another pool: it beats the holder (the child's own) for the dependent's paper,
    # but only for a caller who sees it
    rival = await practice(conn, w, w["holder_t"], person=w["child"], who=OTHER)
    # a second dependent, and a practice with two waiting slots with the second dependent's slot
    # between them, so that the slots of two practices interleave in the order of their ids
    await needs(conn, "zz_holder", "zz_other", "zz_paper_a")
    await needs(conn, "zz_dependent", "zz_other", "zz_paper_b")
    second = await practice(conn, w, w["dependent_t"], person=w["spouse"])
    both = await practice(conn, w, w["other_t"], person=w["child"])
    for member in (rival, second, both):
        await conn.execute(
            "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
            w["case"],
            member,
            WHO,
        )
    await slot(conn, both, "zz_paper_a")
    await slot(conn, second, SPONSOR)
    await slot(conn, both, "zz_paper_b")
    everyone = [*w["got"].values(), *w["absent"].values(), extra, rival, second, both]
    for owners in (None, [WHO], [OTHER], []):
        batch = await waits_for_practices(conn, owners, list(DESK_STATUSES))
        for p in everyone:
            single = await waits_for_practice(conn, p, owners)
            slots = single["slots"] if single and single["available"] else []
            open_status = await conn.fetchval("SELECT status FROM practices WHERE id = $1", p)
            if open_status not in DESK_STATUSES:
                assert p not in batch
                continue
            visible = owners is None or await conn.fetchval(
                "SELECT LOWER(BTRIM(assigned_to)) = ANY($2::text[]) FROM practices WHERE id = $1",
                p,
                owners,
            )
            assert batch.get(p, []) == (slots if visible else []), (owners, p)
    dependent = w["got"]["dependent"]

    def sources(found):
        return sorted({s["from_practice_id"] for s in found.get(dependent, [])})

    mine = await waits_for_practices(conn, [WHO], list(DESK_STATUSES))
    assert sources(mine) == [w["got"]["holder"]]
    assert second in mine and len(mine[both]) == 2  # the interleaved slots all come back
    assert sources(await waits_for_practices(conn, None, list(DESK_STATUSES))) == [rival]
    # the dependent is not the other pool's, and its rival's wait is not read for it
    assert dependent not in await waits_for_practices(conn, [OTHER], list(DESK_STATUSES))
    assert dependent in await waits_for_practices(conn, None, list(DESK_STATUSES))
    assert extra in await waits_for_practices(conn, None, list(DESK_STATUSES))


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 19])
async def test_the_statements_do_not_grow_with_the_practices(desk, extra):
    conn, w = desk
    for _ in range(extra):
        p = await practice(conn, w, w["other_t"], status="waiting_documents")
        await slot(conn, p, "zz_more")
    spy = Spy(conn)
    proposals = await reuse_proposals_to_confirm(spy, [WHO], limit=2**62)
    waits = await waits_for_practices(spy, [WHO], list(DESK_STATUSES))
    columns = await practice_desk(
        spy,
        [WHO],
        TODAY,
        proposed_slot_ids=[p["slot_id"] for x in proposals["practices"] for p in x["proposals"]],
        waiting={
            s["slot_id"]: (s["from_practice_id"], s["from_service"])
            for slots in waits.values()
            for s in slots
        },
    )
    assert len(spy.sql) == 3
    assert sum(len(rows) for rows in columns.values()) == len(w["got"]) + extra


def http(conn, email, role):
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_current_user] = lambda: {"email": email, "role": role}
    app.dependency_overrides[get_database_pool] = lambda: Pool(conn)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_the_route_answers_for_an_admin_and_for_a_consultant_with_the_same_rows(
    desk, monkeypatch
):
    conn, w = desk
    monkeypatch.setattr(route, "business_today", lambda: TODAY)
    async with http(conn, "owner@example.test", "admin") as client:
        everything = (await client.get("/api/crm/practices/desk")).json()
    assert everything["today"] == "2026-12-10"
    assert everything["total"] == sum(len(v) for v in everything["columns"].values())
    assert everything["total"] == len(w["got"]) + 1  # and the practice of another assignee
    async with http(conn, WHO, "consultant") as client:
        response = await client.get("/api/crm/practices/desk")
    mine = response.json()
    assert response.status_code == 200 and mine["total"] == len(w["got"])
    listed = {r["practice_id"] for rows in mine["columns"].values() for r in rows}
    assert w["absent"]["theirs"] not in listed
    async with http(conn, OTHER, "consultant") as client:
        theirs = (await client.get("/api/crm/practices/desk")).json()
    assert theirs["total"] == 1
    async with http(conn, NOBODY, "monitoring") as client:  # a service account sees nothing
        none = (await client.get("/api/crm/practices/desk")).json()
    assert none["total"] == 0 and none["columns"] == {key: [] for key in DESK_COLUMNS}


@pytest.mark.asyncio
async def test_the_route_sends_four_statements_for_an_admin(desk, monkeypatch):
    # Case and intake proposals, company slots, waits, desk: one each, whatever the practices.
    conn, _w = desk
    monkeypatch.setattr(route, "business_today", lambda: TODAY)
    spy = Spy(conn)
    async with http(spy, "owner@example.test", "admin") as client:
        assert (await client.get("/api/crm/practices/desk")).status_code == 200
    assert len(spy.sql) == 4
