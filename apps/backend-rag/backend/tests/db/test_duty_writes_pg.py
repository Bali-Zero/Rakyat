"""The duty writes (B3-4) end to end on a real Postgres: the scratch world of the duty reads test (migrations 428, 468,
469 and 470 forward in a scratch schema first on the search path, inside the rolled-back transaction), the two
services, and then the two reads over what the writes left. The creator of the practice is a double that inserts
into the scratch practices and records its calls. Invented names and addresses only.
"""

from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path

import asyncpg
import pytest

from backend.services.crm.duty_reads import company_duties, due_desk, routed_consultant
from backend.services.crm.duty_writes import DutyRefused, decide_duty, open_duty
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_periods import claim_period
from backend.tests.db.required_slots_ddl import PAPERS_DDL, SLOTS_DDL
from backend.tests.db.test_duty_reads_pg import (
    ANNUAL,
    GONE,
    MONTHLY,
    OTHER,
    TAX,
    A,
    B,
    claim,
    co,
    day,
    prac,
)
from backend.tests.db.test_duty_reads_pg import (
    world as reads_world,
)

M473 = (
    (
        Path(__file__).resolve().parents[2]
        / "db"
        / "migrations_v2"
        / "473_company_document_reuse.sql"
    )
    .read_text(encoding="utf-8")
    .split("-- === ROLLBACK ===")[0]
)

ACTOR = "actor@example.test"
TABLES = ("practices", "practice_periods", "practice_subject_company", "duty_open_requests")


async def world(conn: asyncpg.Connection):
    built = await reads_world(conn)
    await conn.execute(SLOTS_DDL + PAPERS_DDL + M473)
    return built


class Creator:
    """What the route's creator does, on the scratch tables, and what it was asked."""

    def __init__(self) -> None:
        self.calls: list[tuple[int, str, str | None]] = []

    async def __call__(
        self, conn: asyncpg.Connection, client_id: int, code: str, assigned_to: str | None
    ) -> int:
        self.calls.append((client_id, code, assigned_to))
        return await conn.fetchval(
            "INSERT INTO practices (practice_type_id, client_id, status, created_by, assigned_to) "
            "SELECT id, $2, 'inquiry', 'x', $3 FROM practice_types WHERE code = $1 RETURNING id",
            code,
            client_id,
            assigned_to,
        )


async def type_id(conn: asyncpg.Connection, code: str = MONTHLY) -> int:
    return await conn.fetchval("SELECT id FROM practice_types WHERE code = $1", code)


async def opening(conn: asyncpg.Connection, company: int, creator: Creator | None = None, **over):
    args = {
        "owners": None,
        "grant": "all",
        "actor": ACTOR,
        "client_id": 1,
        "company_id": company,
        "duty_key": "monthly_tax",
        "period_key": "2026-11",
        "practice_type_id": await type_id(conn),
        "assigned_to": None,
        "request_id": uuid.uuid4(),
        "create": creator or Creator(),
    }
    args.update(over)
    return await open_duty(conn, **args)


async def decision(conn: asyncpg.Connection, company: int, **over):
    args = {
        "owners": None,
        "grant": "all",
        "actor": ACTOR,
        "company_id": company,
        "duty_key": "monthly_tax",
        "period_key": "2026-12",
        "decision": "not_needed",
        "reason": "no activity",
        "request_id": uuid.uuid4(),
    }
    args.update(over)
    return await decide_duty(conn, **args)


async def counts(conn: asyncpg.Connection) -> list[int]:
    return [
        await conn.fetchval(f"SELECT count(*) FROM {t}")
        for t in (*TABLES, "company_duty_decisions")
    ]


async def refused(conn: asyncpg.Connection, call, *args, **kwargs) -> DutyRefused:
    before = await counts(conn)
    with pytest.raises(DutyRefused) as info:
        await call(conn, *args, **kwargs)
    assert await counts(conn) == before, info.value.code
    return info.value


# -- open: the opening, its replay and its ledger ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_opening_creates_the_practice_its_subject_its_claim_and_one_ledger_row(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    creator, request = Creator(), uuid.uuid4()
    answer, created = await opening(db_tx, company, creator, request_id=request)
    assert created is True
    practice = answer["practice_id"]
    assert answer == {
        "practice_id": practice,
        "already": False,
        "client_id": 1,
        "company_id": company,
        "duty_key": "monthly_tax",
        "period_key": "2026-11",
        "practice_type_id": await type_id(db_tx),
        "assigned_to": None,
        "claim": {
            "claim_id": answer["claim"]["claim_id"],
            "live": True,
            "fiscal_year_end_at_claim": "12-31",
        },
    }
    assert creator.calls == [(1, MONTHLY, None)]
    assert (
        await db_tx.fetchval(
            "SELECT company_id FROM practice_subject_company WHERE practice_id = $1", practice
        )
        == company
    )
    ledger = await db_tx.fetchrow("SELECT * FROM duty_open_requests")
    assert (ledger["request_id"], ledger["practice_id"], ledger["requested_by"]) == (
        request,
        practice,
        ACTOR,
    )
    assert (
        await db_tx.fetchval("SELECT count(*) FROM practice_periods WHERE released_at IS NULL") == 1
    )


@pytest.mark.asyncio
async def test_a_replay_answers_the_first_answer_and_writes_nothing(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    creator, request = Creator(), uuid.uuid4()
    first, _ = await opening(db_tx, company, creator, request_id=request)
    before = await counts(db_tx)
    second, created = await opening(db_tx, company, creator, request_id=request)
    assert created is False and second == {**first, "already": True}
    assert await counts(db_tx) == before and len(creator.calls) == 1
    # it answers before every later check: the company is inactive now, the type retired
    await db_tx.execute("UPDATE companies SET status = 'inactive' WHERE id = $1", company)
    await db_tx.execute("UPDATE practice_types SET is_active = false WHERE code = $1", MONTHLY)
    again, created = await opening(db_tx, company, creator, request_id=request)
    assert created is False and again == second


@pytest.mark.asyncio
async def test_a_replay_after_the_claim_was_released_is_still_the_first_answer(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    request = uuid.uuid4()
    first, _ = await opening(db_tx, company, request_id=request)
    await db_tx.execute(
        "UPDATE practices SET status = 'cancelled' WHERE id = $1", first["practice_id"]
    )
    other = await prac(db_tx, subject=company)
    await claim_period(
        db_tx, other, "monthly_tax", "2026-11", ACTOR, viewer=Viewer(None, lambda *_: False)
    )
    again, created = await opening(db_tx, company, request_id=request)
    assert created is False
    assert again["practice_id"] == first["practice_id"]
    assert again["claim"]["live"] is False and again["already"] is True


@pytest.mark.asyncio
async def test_a_request_id_cannot_open_another_period_duty_company_or_client(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    second = await co(db_tx, "Test Company B")
    request = uuid.uuid4()
    await opening(db_tx, company, request_id=request)
    for over in (
        {"period_key": "2026-10"},
        {"duty_key": "annual_company_tax", "period_key": "FY2026"},
        {"company_id": second},
        {"client_id": 2},
    ):
        error = await refused(
            db_tx,
            opening,
            over.get("company_id", company),
            request_id=request,
            **{k: v for k, v in over.items() if k != "company_id"},
        )
        assert error.code == "request_id_reused", over
        assert error.message == "This request id opened another period."


@pytest.mark.asyncio
async def test_a_replay_the_viewer_cannot_see_is_period_already_claimed_without_a_holder(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    request = uuid.uuid4()
    first, _ = await opening(db_tx, company, request_id=request)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = $2 WHERE id = $1", first["practice_id"], A
    )
    error = await refused(db_tx, opening, company, request_id=request, owners=[B], grant="own")
    assert (error.code, error.holder) == ("period_already_claimed", None)


# -- open: every refusal writes nothing --------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_each_refusal_of_an_opening_has_its_code_and_writes_nothing(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    inactive = await co(db_tx, "Test Company I", status="inactive")
    padded = await co(db_tx, "Test Company P", status=" Inactive ")
    no_link = await co(db_tx, "Test Company N", client=None)
    ended = await co(db_tx, "Test Company E", ended=True)
    await db_tx.execute(
        "UPDATE client_company_links SET status = 'ended' WHERE company_id = $1",
        await co(db_tx, "Test Company S"),
    )
    status_ended = await db_tx.fetchval("SELECT max(id) FROM companies")
    await db_tx.execute("UPDATE practice_types SET is_active = false WHERE code = $1", ANNUAL)
    cases = [
        ("company_not_found", 987654, {}),
        ("company_inactive", inactive, {}),
        ("company_inactive", padded, {}),
        ("duty_not_found", company, {"duty_key": "no_such_duty"}),
        ("period_unit_mismatch", company, {"period_key": "2026-Q4"}),
        (
            "period_unit_mismatch",
            company,
            {"duty_key": "annual_company_tax", "period_key": "2026-12"},
        ),
        (
            "period_unit_mismatch",
            company,
            {"duty_key": "investment_report", "period_key": "FY2026"},
        ),
        ("company_not_linked", no_link, {}),
        ("company_not_linked", ended, {}),
        ("company_not_linked", status_ended, {}),
        ("company_not_linked", company, {"client_id": 987654}),
        ("type_not_claimer", company, {"practice_type_id": await type_id(db_tx, OTHER)}),
        ("type_not_claimer", company, {"practice_type_id": 987654}),
        (
            "type_retired",
            company,
            {
                "duty_key": "annual_company_tax",
                "period_key": "FY2026",
                "practice_type_id": await type_id(db_tx, ANNUAL),
            },
        ),
        ("assignee_not_allowed", company, {"assigned_to": "nobody@example.test"}),
        ("assignee_not_allowed", company, {"assigned_to": GONE}),
        ("assignee_not_allowed", company, {"assigned_to": B}),
    ]
    for code, target, over in cases:
        error = await refused(db_tx, opening, target, **over)
        assert error.code == code, (code, over)
    assert (await refused(db_tx, opening, 987654)).message == "Company not found"


@pytest.mark.asyncio
async def test_a_period_held_by_a_live_practice_is_refused_with_the_holder_only_when_it_may_be_seen(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    holder = await prac(db_tx, subject=company, assigned=A)
    await claim(db_tx, holder, company, "2026-11")
    error = await refused(db_tx, opening, company)
    assert (error.code, error.holder) == ("period_already_claimed", {"practice_id": holder})
    # B is the routed consultant through a later claim, and cannot see A's practice
    later = await prac(db_tx, subject=company, assigned=B)
    await claim(db_tx, later, company, "2026-12")
    error = await refused(db_tx, opening, company, owners=[B], grant="own")
    assert (error.code, error.holder) == ("period_already_claimed", None)


@pytest.mark.asyncio
async def test_a_key_held_by_a_cancelled_practice_is_opened_and_the_old_claim_is_released(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    old = await prac(db_tx, subject=company, status="cancelled")
    old_claim = await claim(db_tx, old, company, "2026-11")
    answer, created = await opening(db_tx, company)
    assert created and answer["claim"]["live"] is True and answer["claim"]["claim_id"] != old_claim
    assert await db_tx.fetchval(
        "SELECT released_at IS NOT NULL FROM practice_periods WHERE id = $1", old_claim
    )


@pytest.mark.asyncio
async def test_the_assignee_is_the_routed_consultant_a_given_tax_member_or_no_one(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    creator = Creator()
    # no counted claim: no routed consultant, nothing given: no one (never the creator, never the client's assignee)
    answer, _ = await opening(db_tx, company, creator, period_key="2026-10")
    assert answer["assigned_to"] is None
    # a routed consultant (the latest counted claim's assignee, active)
    await claim(db_tx, await prac(db_tx, subject=company, assigned=A), company, "2026-11")
    answer, _ = await opening(db_tx, company, creator, period_key="2026-12")
    assert answer["assigned_to"] == A
    answer, _ = await opening(db_tx, company, creator, period_key="2027-01", assigned_to=None)
    assert answer["assigned_to"] == A
    answer, _ = await opening(
        db_tx, company, creator, period_key="2027-02", assigned_to=" A@Example.Test "
    )
    assert answer["assigned_to"] == A
    answer, _ = await opening(db_tx, company, creator, period_key="2027-03", assigned_to=TAX)
    assert answer["assigned_to"] == TAX
    assert [c[2] for c in creator.calls] == [None, A, A, A, TAX]
    # the routed consultant has become inactive: no one
    other = await co(db_tx, "Test Company B")
    await claim(db_tx, await prac(db_tx, subject=other, assigned=GONE), other, "2026-11")
    answer, _ = await opening(db_tx, other, creator, period_key="2026-12")
    assert answer["assigned_to"] is None


@pytest.mark.asyncio
async def test_routed_consultant_is_the_desks_consultant(db_tx) -> None:
    from backend.tests.db.test_duty_reads_pg import desk

    await world(db_tx)
    carried = await co(db_tx, "Test Company A")
    await claim(db_tx, await prac(db_tx, subject=carried, assigned=A), carried, "2026-11")
    gone = await co(db_tx, "Test Company B")
    await claim(db_tx, await prac(db_tx, subject=gone, assigned=GONE), gone, "2026-11")
    cancelled = await co(db_tx, "Test Company C")
    await claim(db_tx, await prac(db_tx, subject=cancelled, assigned=B), cancelled, "2026-10")
    await claim(
        db_tx,
        await prac(db_tx, subject=cancelled, assigned=A, status="cancelled"),
        cancelled,
        "2026-11",
    )
    proposals = {
        p["company_id"]: p["consultant"]
        for p in (await desk(db_tx))["proposals"]
        if p["duty_key"] == "monthly_tax"
    }
    for company in (carried, gone, cancelled):
        assert await routed_consultant(db_tx, company, "monthly_tax") == proposals[company]
    assert (
        proposals[carried]["email"] == A
        and proposals[gone] is None
        and proposals[cancelled]["email"] == B
    )


@pytest.mark.asyncio
async def test_the_scope_is_the_desks_a_person_writes_what_the_desk_shows_them(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    await claim(db_tx, await prac(db_tx, subject=company, assigned=A), company, "2026-11")
    error = await refused(db_tx, opening, company, owners=[B], grant="own", period_key="2026-12")
    assert (error.code, error.message) == ("not_found", "Not found")
    answer, created = await opening(db_tx, company, owners=[A], grant="own", period_key="2026-12")
    assert created and answer["assigned_to"] == A
    # the tax grant opens a proposal routed to a tax member
    taxed = await co(db_tx, "Test Company T")
    await claim(db_tx, await prac(db_tx, subject=taxed, assigned=TAX), taxed, "2026-11")
    _, created = await opening(db_tx, taxed, owners=[TAX], grant="tax", period_key="2026-12")
    assert created
    # with no routed consultant: unrestricted and the tax grant open, an own viewer does not
    bare = await co(db_tx, "Test Company U")
    assert (await refused(db_tx, opening, bare, owners=[A], grant="own")).code == "not_found"
    _, created = await opening(db_tx, bare, owners=[TAX], grant="tax")
    assert created
    other = await co(db_tx, "Test Company V")
    _, created = await opening(db_tx, other, owners=None, grant="all")
    assert created


@pytest.mark.asyncio
async def test_a_decision_or_a_stop_on_the_key_does_not_refuse_an_opening_and_an_earlier_key_opens(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    await claim(db_tx, await prac(db_tx, subject=company), company, "2026-11", recorded=day(11, 15))
    await decision(db_tx, company, period_key="2026-12")
    await decision(db_tx, company, period_key="2027-01", decision="stop_from")
    _, created = await opening(db_tx, company, period_key="2026-12")
    assert created
    _, created = await opening(db_tx, company, period_key="2027-02")
    assert created
    _, created = await opening(db_tx, company, period_key="2026-05")  # below the lower bound
    assert created
    assert await db_tx.fetchval("SELECT count(*) FROM company_duty_decisions") == 2


# -- decide ------------------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_each_kind_of_decision_is_recorded_with_its_trimmed_reason_and_actor(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    for kind, key in (("not_needed", "2026-12"), ("stop_from", "2027-01"), ("resume", "2027-03")):
        answer, created = await decision(
            db_tx, company, decision=kind, period_key=key, reason="  because  "
        )
        assert created is True
        assert (answer["already"], answer["decision"], answer["period_key"]) == (False, kind, key)
        assert (answer["company_id"], answer["duty_key"], answer["reason"]) == (
            company,
            "monthly_tax",
            "because",
        )
        assert answer["decided_by"] == ACTOR and answer["decided_at"].endswith("+00:00")
    assert await db_tx.fetchval("SELECT count(*) FROM company_duty_decisions") == 3


@pytest.mark.asyncio
async def test_a_replayed_decision_is_the_first_row_whatever_the_reason_and_another_body_is_refused(
    db_tx,
) -> None:
    await world(db_tx)
    company, second = await co(db_tx), await co(db_tx, "Test Company B")
    request = uuid.uuid4()
    first, _ = await decision(db_tx, company, request_id=request)
    again, created = await decision(db_tx, company, request_id=request, reason="another reason")
    assert created is False and again == {**first, "already": True}
    assert await db_tx.fetchval("SELECT count(*) FROM company_duty_decisions") == 1
    for over in (
        {"company_id": second},
        {"duty_key": "annual_company_tax", "period_key": "FY2026"},
        {"period_key": "2027-01"},
        {"decision": "resume"},
    ):
        error = await refused(
            db_tx, decision, over.pop("company_id", company), request_id=request, **over
        )
        assert error.code == "request_id_reused"
        assert error.message == "This request id recorded another decision."


@pytest.mark.asyncio
async def test_each_refusal_of_a_decision_and_what_is_accepted(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    for code, target, over in (
        ("company_not_found", 987654, {}),
        ("duty_not_found", company, {"duty_key": "no_such_duty"}),
        ("period_unit_mismatch", company, {"period_key": "FY2027"}),
        (
            "period_unit_mismatch",
            company,
            {"duty_key": "annual_company_tax", "period_key": "2027-01"},
        ),
        (
            "period_unit_mismatch",
            company,
            {"duty_key": "investment_report", "period_key": "2027-03"},
        ),
    ):
        assert (await refused(db_tx, decision, target, **over)).code == code
    await claim(db_tx, await prac(db_tx, subject=company, assigned=A), company, "2026-11")
    error = await refused(db_tx, decision, company, owners=[B], grant="own")
    assert (error.code, error.message) == ("not_found", "Not found")
    # accepted: an inactive company, a claimed period, a duty the company does not carry, a company with no link
    await db_tx.execute("UPDATE companies SET status = 'inactive' WHERE id = $1", company)
    assert (await decision(db_tx, company, period_key="2026-11"))[1] is True
    bare = await co(db_tx, "Test Company U", client=None)
    assert (await decision(db_tx, bare, duty_key="investment_report", period_key="2026-Q4"))[
        1
    ] is True


@pytest.mark.asyncio
async def test_the_reads_honour_the_rows_the_writes_left(db_tx) -> None:
    await world(db_tx)
    company = await co(db_tx)
    await claim(db_tx, await prac(db_tx, subject=company), company, "2026-11", recorded=day(11, 15))

    async def monthly(today: date) -> dict:
        read = await company_duties(db_tx, 1, owners=None, today=today)
        return next(e for e in read["companies"][0]["duties"] if e["duty_key"] == "monthly_tax")

    async def proposed(today: date) -> list[str]:
        read = await due_desk(db_tx, owners=None, grant="all", today=today)
        return [p["period_key"] for p in read["proposals"] if p["duty_key"] == "monthly_tax"]

    today = date(2026, 12, 9)
    assert await proposed(today) == ["2026-12"]
    await decision(db_tx, company, period_key="2026-12")
    entry = await monthly(today)
    assert await proposed(today) == [] and entry["next_due"]["period_key"] == "2027-01"
    await decision(db_tx, company, period_key="2027-01", decision="stop_from", reason="closing")
    entry = await monthly(today)
    assert (entry["stopped_from"], entry["next_due"]) == ("2027-01", None)
    await decision(db_tx, company, period_key="2027-03", decision="resume", reason="reopened")
    entry = await monthly(today)
    assert entry["stopped_from"] is None and entry["next_due"]["period_key"] == "2027-03"
    # on 10 March 2027 the desk proposes March and neither January nor February
    assert await proposed(date(2027, 3, 10)) == ["2027-03"]


# -- the written year end meets To review ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_desk_opened_annual_claim_is_flagged_when_the_year_end_changes_afterwards(
    db_tx,
) -> None:
    await world(db_tx)
    company = await co(db_tx)
    answer, _ = await opening(
        db_tx,
        company,
        duty_key="annual_company_tax",
        period_key="FY2026",
        practice_type_id=await type_id(db_tx, ANNUAL),
    )
    assert answer["claim"]["fiscal_year_end_at_claim"] == "12-31"
    read = await due_desk(db_tx, owners=None, grant="all", today=date(2026, 12, 9))
    assert read["to_review"] == []
    await db_tx.execute(
        'UPDATE companies SET custom_fields = \'{"fiscal_year_end": "03-31"}\' WHERE id = $1',
        company,
    )
    read = await due_desk(db_tx, owners=None, grant="all", today=date(2026, 12, 9))
    (row,) = read["to_review"]
    assert (row["reason"], row["fiscal_year_end_at_claim"], row["fiscal_year_end"]) == (
        "fiscal_year_end_changed",
        "12-31",
        "03-31",
    )
