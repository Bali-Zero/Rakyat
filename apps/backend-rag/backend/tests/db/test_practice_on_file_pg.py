"""A paper already verified in the case is not asked of the client (D4c1), on a real Postgres.

Two readers of D4a's proposals: the staff summary counts a slot with a waiting proposal as ours to
check (the route reads the proposals and passes their slot ids), and the portal's list of a client's
documents marks that slot ``on_file``. The tables are scratch tables with only the columns the three
statements read, in a scratch schema first on the search path; migrations 396, 397, 424 and 454 are
executed forward in it. Everything lives in the rolled-back transaction. Invented names only.
"""

from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.app.routers import portal
from backend.services.crm.document_reuse import decline_reuse, reuse_proposals_for_practice
from backend.services.crm.practice_summary import practice_summary

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
SCHEMA = "zz_on_file"
WHO = "staff@example.test"
OTHER = "other@example.test"
CODE = "zz_on_file_type"
SERVICE = "Zz Source Service"
CLIENT = 51
DDL = """
CREATE TABLE practice_types (id serial PRIMARY KEY, code text, name text);
CREATE TABLE practices (
    id serial PRIMARY KEY,
    client_id integer,
    status varchar(50) NOT NULL DEFAULT 'waiting_documents',
    practice_type_id integer REFERENCES practice_types(id),
    practice_type_code text,
    family_member_id integer,
    client_visible boolean,
    created_by varchar(255),
    assigned_to varchar(255)
);
CREATE TABLE practice_status_log (
    id serial PRIMARY KEY, practice_id integer, new_status text, changed_at timestamptz
);
CREATE TABLE visa_types (
    code text, verification_status text, superseded_by text, valid_until date, valid_from date,
    initial_stay_days integer, extendable boolean, max_total_days integer,
    max_total_months integer, stay_options jsonb, entry_type text, sponsor text,
    processing_time_normal text, card_sha256 text
);
CREATE TABLE team_members (id serial PRIMARY KEY, name text, email text, role text);
CREATE TABLE documents (
    id serial PRIMARY KEY,
    client_id integer,
    practice_id integer,
    document_type varchar(50),
    file_name text,
    status varchar(20),
    expiry_date date,
    deleted_at timestamptz,
    family_member_id integer,
    is_archived boolean DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    notes text,
    intake_idempotency_key text
);
CREATE TABLE practice_required_documents (
    id serial PRIMARY KEY,
    practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL,
    document_label varchar(100) NOT NULL,
    description text,
    is_required boolean DEFAULT true,
    uploaded_by_client boolean DEFAULT false,
    uploaded_file_id integer REFERENCES documents(id) ON DELETE SET NULL,
    uploaded_at timestamp,
    client_notes text,
    team_member_notes text,
    status varchar(20) DEFAULT 'pending',
    created_at timestamp DEFAULT now(),
    updated_at timestamp DEFAULT now(),
    UNIQUE (practice_id, document_type),
    CONSTRAINT valid_status CHECK (status IN ('pending', 'uploaded', 'verified', 'rejected'))
);
"""


class _Acquire:
    def __init__(self, conn):
        self.conn = conn

    async def __aenter__(self):
        return self.conn

    async def __aexit__(self, *exc):
        return False


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def acquire(self):
        return _Acquire(self.conn)


class Spy:
    """Wraps the connection, records every statement and can refuse one before it is sent (a
    refusal raised here never reaches the database, so the test transaction stays usable)."""

    def __init__(self, conn, refuse=None):
        self.conn, self.sql, self.refuse = conn, [], refuse

    def _record(self, sql, args):
        self.sql.append((sql, args))
        if self.refuse is not None and self.refuse in sql:
            raise RuntimeError("refused by the test")

    async def fetchrow(self, sql, *args):
        self._record(sql, args)
        return await self.conn.fetchrow(sql, *args)

    async def fetch(self, sql, *args):
        self._record(sql, args)
        return await self.conn.fetch(sql, *args)

    async def fetchval(self, sql, *args):
        self._record(sql, args)
        return await self.conn.fetchval(sql, *args)


class World:
    def __init__(self, conn, type_id):
        self.conn, self.type_id = conn, type_id

    async def practice(self, status="waiting_documents", assigned_to=WHO, client=CLIENT):
        return await self.conn.fetchval(
            """INSERT INTO practices (client_id, practice_type_id, status, assigned_to)
               VALUES ($1, $2, $3, $4) RETURNING id""",
            client,
            self.type_id,
            status,
            assigned_to,
        )

    async def slot(self, practice, dtype, status="pending", file_id=None):
        return await self.conn.fetchval(
            """INSERT INTO practice_required_documents
               (practice_id, document_type, document_label, status, uploaded_file_id)
               VALUES ($1, $2, 'Zz label', $3, $4) RETURNING id""",
            practice,
            dtype,
            status,
            file_id,
        )

    async def case(self, *practices):
        case = await self.conn.fetchval(
            "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', $1) RETURNING id",
            WHO,
        )
        for practice in practices:
            await self.conn.execute(
                "INSERT INTO practice_case_members (case_id, practice_id, added_by) "
                "VALUES ($1, $2, $3)",
                case,
                practice,
                WHO,
            )

    async def extend(self, opener, extension):
        await self.conn.execute(
            """INSERT INTO practice_stay_dates (practice_id, entry_date, entry_source, written_by,
                   extension, extension_practice_id, extension_by, extension_at)
               VALUES ($1, '2026-11-20', 'proposed', $2, 'opened', $3, $2, now())""",
            opener,
            WHO,
            extension,
        )

    async def ask(self, practice, slot, dtype):
        await self.conn.execute(
            """INSERT INTO practice_document_requests
               (practice_id, required_document_id, document_type, label, client_text, reason,
                requested_by)
               VALUES ($1, $2, $3, 'Zz label', 'Zz text', 'Zz reason', $4)""",
            practice,
            slot,
            dtype,
            WHO,
        )

    async def summary(self, practice, owners=None, conn=None):
        """The summary as the staff route composes it: the proposals first, then the counts."""
        found = await reuse_proposals_for_practice(self.conn, practice, owners)
        ids = [p["slot_id"] for p in found["proposals"]] if found else []
        return await practice_summary(conn or self.conn, practice, "staff", proposed_slot_ids=ids)

    async def portal(self, conn=None, client=CLIENT):
        out = await portal.get_required_documents(
            client={"client_id": client}, db_pool=_Pool(conn or self.conn)
        )
        assert out["success"] is True
        return {item["id"]: item for item in out["data"]}


@pytest.fixture
async def world(db_tx, monkeypatch):
    """A card whose passport row is reusable from the client's file and whose bank statement row
    is not, and a reusable paper the team prepares; the practices are made by each case."""
    conn = db_tx
    await conn.execute(f"CREATE SCHEMA {SCHEMA}")
    await conn.execute(f"SET LOCAL search_path TO {SCHEMA}, public")
    await conn.execute(DDL)
    for migration in (
        "396_service_cards.sql",
        "397_practice_document_requests.sql",
        "424_practice_cases.sql",
        "454_practice_document_reuse_decisions.sql",
        "461_practice_stay_dates.sql",
    ):
        sql = (MIGRATIONS / migration).read_text(encoding="utf-8").split("-- === ROLLBACK ===")[0]
        await conn.execute(sql)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", CODE)
    type_id = await conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ($1, $2) RETURNING id", CODE, SERVICE
    )
    await conn.execute(
        "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)",
        type_id,
    )
    for order, (dtype, provider, reuse) in enumerate(
        (
            ("zz_passport", "client", "client_file"),
            ("zz_statement", "client", "fresh"),
            ("zz_letter", "us", "client_file"),
        ),
        start=1,
    ):
        await conn.execute(
            """INSERT INTO service_card_documents
               (practice_type_id, document_type, label, client_text, provider, reuse, source,
                sort_order)
               VALUES ($1, $2, 'Zz label', 'Zz text', $3, $4, 'house', $5)""",
            type_id,
            dtype,
            provider,
            reuse,
            order,
        )
    return World(conn, type_id)


async def _pair(world, status="waiting_documents", source_owner=WHO):
    """A source practice with the passport verified and a target with it still to send."""
    source = await world.practice(assigned_to=source_owner)
    target = await world.practice(status=status)
    await world.slot(source, "zz_passport", "verified")
    slot = await world.slot(target, "zz_passport")
    await world.case(source, target)
    return source, target, slot


def _turn(summary):
    return summary["turn"]["label"], summary["turn"]["detail"]


@pytest.mark.asyncio
async def test_a_proposal_makes_the_paper_ours_to_check(world):
    _source, target, _slot = await _pair(world)
    got = await world.summary(target)
    assert _turn(got) == ("Our turn", "1 document to check")
    assert got["counts"] == {"total": 1, "ready": 0, "to_check": 1, "to_send": 0, "to_prepare": 0}


@pytest.mark.asyncio
async def test_declining_the_only_source_gives_the_paper_back_to_the_client(world):
    source, target, _slot = await _pair(world)
    await decline_reuse(world.conn, target, "zz_passport", source, None, WHO)
    got = await world.summary(target)
    assert _turn(got) == ("Client's turn", "1 document missing")
    assert got["counts"] == {"total": 1, "ready": 0, "to_check": 0, "to_send": 1, "to_prepare": 0}


@pytest.mark.asyncio
async def test_another_missing_paper_is_still_the_clients_and_counts_alone(world):
    _source, target, _slot = await _pair(world)
    await world.slot(target, "zz_statement")
    got = await world.summary(target)
    assert _turn(got) == ("Client's turn", "1 document missing")
    assert got["counts"] == {"total": 2, "ready": 0, "to_check": 1, "to_send": 1, "to_prepare": 0}


@pytest.mark.asyncio
async def test_an_asked_paper_in_process_is_not_live_once_proposed(world):
    source, target, slot = await _pair(world, status="on_process")
    await world.ask(target, slot, "zz_passport")
    assert _turn(await world.summary(target)) == ("Our turn", "1 document to check")
    await decline_reuse(world.conn, target, "zz_passport", source, None, WHO)
    assert _turn(await world.summary(target)) == ("Client's turn", "1 document missing")


@pytest.mark.asyncio
async def test_a_paper_we_prepare_is_to_check_not_to_prepare_once_proposed(world):
    source = await world.practice()
    target = await world.practice(status="inquiry")
    await world.slot(source, "zz_letter", "verified")
    await world.slot(target, "zz_letter")
    assert _turn(await world.summary(target)) == ("Our turn", "1 document to prepare")
    await world.case(source, target)
    got = await world.summary(target)
    assert _turn(got) == ("Our turn", "1 document to check")
    assert got["counts"] == {"total": 1, "ready": 0, "to_check": 1, "to_send": 0, "to_prepare": 0}


@pytest.mark.asyncio
async def test_a_source_the_caller_may_not_see_changes_nothing(world):
    _source, target, _slot = await _pair(world, source_owner=OTHER)
    got = await world.summary(target, owners=[WHO])
    assert _turn(got) == ("Client's turn", "1 document missing")
    assert got["counts"]["to_check"] == 0 and got["counts"]["to_send"] == 1
    assert _turn(await world.summary(target)) == ("Our turn", "1 document to check")


@pytest.mark.asyncio
async def test_no_case_or_a_fresh_row_changes_nothing(world):
    source = await world.practice()
    target = await world.practice()
    await world.slot(source, "zz_passport", "verified")
    await world.slot(target, "zz_passport")
    await world.slot(source, "zz_statement", "verified")
    await world.slot(target, "zz_statement")
    assert _turn(await world.summary(target)) == ("Client's turn", "2 documents missing")
    await world.case(source, target)
    got = await world.summary(target)
    assert _turn(got) == ("Client's turn", "1 document missing")
    assert got["counts"] == {"total": 2, "ready": 0, "to_check": 1, "to_send": 1, "to_prepare": 0}


@pytest.mark.asyncio
async def test_the_counts_statement_names_the_proposed_slots_only_when_there_are_some(world):
    _source, target, slot = await _pair(world)
    spy = Spy(world.conn)
    await practice_summary(spy, target, "staff")
    assert [args for _sql, args in spy.sql] == [(target,), (target,)]
    spy = Spy(world.conn)
    got = await practice_summary(spy, target, "staff", proposed_slot_ids=(slot,))
    assert [args for _sql, args in spy.sql] == [(target,), (target, [slot])]
    assert got["counts"]["to_check"] == 1
    for sql, _args in spy.sql:
        assert "SELECT" in sql.upper()
        for word in ("INSERT", "UPDATE", "DELETE", "changed_by"):
            assert word.lower() not in sql.lower().replace("update_", "")


@pytest.mark.asyncio
async def test_the_portal_marks_the_proposed_paper_and_nothing_else(world):
    source, target, slot = await _pair(world)
    other = await world.slot(target, "zz_statement")
    items = await world.portal()
    assert items[slot]["on_file"] == {"from_service": SERVICE}
    assert "on_file" not in items[other]
    assert all("on_file" not in item for key, item in items.items() if key != slot)
    assert set(items[slot]) - {"on_file"} == set(items[other])
    assert source not in {item["practice_id"] for item in items.values() if "on_file" in item}


@pytest.mark.asyncio
async def test_a_source_with_no_service_name_is_marked_with_none(world):
    _source, _target, slot = await _pair(world)
    await world.conn.execute("UPDATE practice_types SET name = NULL WHERE id = $1", world.type_id)
    items = await world.portal()
    assert items[slot]["on_file"] == {"from_service": None}


async def _extension(world):
    """An opener with the passport verified, and the extension opened from it, in no case."""
    opener = await world.practice(status="completed")
    target = await world.practice()
    await world.slot(opener, "zz_passport", "verified", await _file(world, opener))
    slot = await world.slot(target, "zz_passport")
    await world.extend(opener, target)
    return opener, target, slot


async def _file(world, practice):
    return await world.conn.fetchval(
        "INSERT INTO documents (client_id, practice_id, document_type, file_name, status)"
        " VALUES ($1, $2, 'zz_passport', 'zz_passport.pdf', 'active') RETURNING id",
        CLIENT,
        practice,
    )


@pytest.mark.asyncio
async def test_the_paper_of_the_opener_is_marked_on_the_extension_and_is_ours_to_check(world):
    opener, target, slot = await _extension(world)
    assert (await world.portal())[slot]["on_file"] == {"from_service": SERVICE}
    got = await world.summary(target)
    assert _turn(got) == ("Our turn", "1 document to check")
    assert got["counts"]["to_check"] == 1
    spy = Spy(world.conn)
    await world.portal(conn=spy)
    assert [sql for sql, _args in spy.sql].count(portal.PRACTICES_IN_A_CASE_SQL) == 1
    assert spy.sql[1][1] == (sorted([opener, target]),)


@pytest.mark.asyncio
async def test_a_paper_that_is_not_the_openers_is_not_marked_on_a_practice_that_is_no_extension(
    world,
):
    _opener, _target, _slot = await _extension(world)
    stranger = await world.practice()
    slot = await world.slot(stranger, "zz_passport")
    assert "on_file" not in (await world.portal())[slot]


@pytest.mark.asyncio
async def test_a_declined_source_is_not_marked(world):
    source, target, slot = await _pair(world)
    await decline_reuse(world.conn, target, "zz_passport", source, None, WHO)
    assert "on_file" not in (await world.portal())[slot]


@pytest.mark.asyncio
async def test_a_client_with_no_practice_in_a_case_costs_one_statement_more(world):
    source = await world.practice()
    target = await world.practice()
    await world.slot(source, "zz_passport", "verified")
    await world.slot(target, "zz_passport")
    spy = Spy(world.conn)
    items = await world.portal(conn=spy)
    assert all("on_file" not in item for item in items.values())
    assert [sql for sql, _args in spy.sql] == [
        portal.REQUIRED_DOCUMENTS_SQL,
        portal.PRACTICES_IN_A_CASE_SQL,
    ]
    assert spy.sql[1][1] == (sorted([source, target]),)


@pytest.mark.asyncio
async def test_a_client_with_no_documents_costs_no_statement_more(world):
    spy = Spy(world.conn)
    assert await world.portal(conn=spy, client=CLIENT + 1) == {}
    assert [sql for sql, _args in spy.sql] == [portal.REQUIRED_DOCUMENTS_SQL]


@pytest.mark.asyncio
async def test_a_failed_proposals_read_leaves_only_that_practice_unmarked(world, monkeypatch):
    source = await world.practice()
    first = await world.practice()
    second = await world.practice()
    await world.slot(source, "zz_passport", "verified")
    first_slot = await world.slot(first, "zz_passport")
    second_slot = await world.slot(second, "zz_passport")
    await world.case(source, first, second)
    real = portal.reuse_proposals_for_practice

    async def failing_for_first(conn, practice_id, owners, **kw):
        if practice_id == first:
            raise RuntimeError("refused by the test")
        return await real(conn, practice_id, owners, **kw)

    monkeypatch.setattr(portal, "reuse_proposals_for_practice", failing_for_first)
    items = await world.portal()
    assert "on_file" not in items[first_slot]
    assert items[second_slot]["on_file"] == {"from_service": SERVICE}


@pytest.mark.asyncio
async def test_a_failed_case_read_leaves_the_list_unmarked(world):
    _source, _target, slot = await _pair(world)
    spy = Spy(world.conn, refuse=portal.PRACTICES_IN_A_CASE_SQL)
    items = await world.portal(conn=spy)
    assert slot in items and "on_file" not in items[slot]


@pytest.mark.asyncio
async def test_a_closed_practice_is_not_marked(world):
    _source, target, slot = await _pair(world)
    await world.conn.execute("UPDATE practices SET status = 'completed' WHERE id = $1", target)
    assert "on_file" not in (await world.portal())[slot]


async def _intake_pair(world):
    await world.conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, 'passport', 'Zz label', 'Zz text', 'client', 'client_file', 'house', 9)""",
        world.type_id,
    )
    first, target = await world.practice(), await world.practice()
    await world.slot(first, "passport")
    slot = await world.slot(target, "passport")
    await world.case(first, target)
    await world.conn.execute(
        """INSERT INTO documents (client_id, document_type, file_name, status,
                                  intake_idempotency_key, notes)
           VALUES ($1, 'passport', 'zz_scan.pdf', 'active', 'ik:zz1', 'intake:wa-mirror:zz')""",
        CLIENT,
    )
    return target, slot


@pytest.mark.asyncio
async def test_an_intake_document_is_ours_to_check_until_it_is_declined(world):
    target, _slot = await _intake_pair(world)
    got = await world.summary(target)
    assert _turn(got) == ("Our turn", "1 document to check")
    assert got["counts"] == {"total": 1, "ready": 0, "to_check": 1, "to_send": 0, "to_prepare": 0}
    await decline_reuse(world.conn, target, "passport", 0, None, WHO)
    assert _turn(await world.summary(target)) == ("Client's turn", "1 document missing")


@pytest.mark.asyncio
async def test_the_portal_keeps_asking_for_a_paper_that_only_intake_holds(world):
    _target, slot = await _intake_pair(world)
    assert "on_file" not in (await world.portal())[slot]


async def _card_row(world, dtype):
    await world.conn.execute(
        """INSERT INTO service_card_documents
           (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
           VALUES ($1, $2, 'Zz label', 'Zz text', 'client', 'client_file', 'house', 9)""",
        world.type_id,
        dtype,
    )


@pytest.mark.asyncio
async def test_the_portal_reads_a_case_proposal_and_an_intake_only_slot_on_one_practice(world):
    await _card_row(world, "cv")
    source, target, passport = await _pair(world)
    cv = await world.slot(target, "cv")
    await world.conn.execute(
        """INSERT INTO documents (client_id, document_type, file_name, status,
                                  intake_idempotency_key, notes)
           VALUES ($1, 'cv', 'zz_cv.pdf', 'active', 'ik:zz2', 'intake:drive:zz')""",
        CLIENT,
    )
    items = await world.portal()
    assert items[passport]["on_file"] == {"from_service": SERVICE}
    assert "on_file" not in items[cv]
    assert source not in {item["practice_id"] for item in items.values() if "on_file" in item}
    got = await world.summary(target)
    assert got["counts"]["to_check"] == 2


@pytest.mark.asyncio
async def test_the_waiting_list_is_read_for_the_practices_in_a_case_only(world, monkeypatch):
    _opener, extension, _slot = await _extension(world)
    first, second = await world.practice(), await world.practice()
    await world.slot(first, "zz_passport")
    await world.slot(second, "zz_passport")
    await world.case(first, second)
    asked = []
    real = portal.waits_for_practice

    async def recording(conn, practice_id, owners, **kw):
        asked.append(practice_id)
        return await real(conn, practice_id, owners, **kw)

    monkeypatch.setattr(portal, "waits_for_practice", recording)
    await world.portal()
    assert sorted(asked) == sorted([first, second])
    assert extension not in asked


# ---- a source practice hidden from the client is not named in the client's portal ----------------


async def _hide(world, practice, flag):
    await world.conn.execute(
        "UPDATE practices SET client_visible = $1 WHERE id = $2", flag, practice
    )


async def _from(world, practice, **kw):
    found = await reuse_proposals_for_practice(world.conn, practice, None, **kw)
    return [(p["from_practice_id"], p["from_service"]) for p in found["proposals"]]


@pytest.mark.asyncio
async def test_a_hidden_source_practice_is_not_marked_on_the_clients_list(world):
    source, target, slot = await _pair(world)
    await _hide(world, source, False)
    assert "on_file" not in (await world.portal())[slot]
    # the team still reads the proposal
    assert await _from(world, target) == [(source, SERVICE)]
    assert await _from(world, target, client_view=False) == [(source, SERVICE)]
    assert await _from(world, target, client_view=True) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [True, None])
async def test_a_visible_or_unset_source_practice_is_marked_as_before(world, flag):
    source, target, slot = await _pair(world)
    await _hide(world, source, flag)
    assert (await world.portal())[slot]["on_file"] == {"from_service": SERVICE}
    assert await _from(world, target, client_view=True) == [(source, SERVICE)]


@pytest.mark.asyncio
async def test_a_visible_source_of_lower_rank_is_proposed_when_the_best_one_is_hidden(world):
    best, target, slot = await _pair(world)
    second_type = await world.conn.fetchval(
        "INSERT INTO practice_types (code, name) VALUES ('zz_second', 'Zz Second Service')"
        " RETURNING id"
    )
    second = await world.practice()
    await world.conn.execute(
        "UPDATE practices SET practice_type_id = $1 WHERE id = $2", second_type, second
    )
    await world.slot(second, "zz_passport", "verified")
    await world.conn.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by)"
        " SELECT case_id, $1, $2 FROM practice_case_members WHERE practice_id = $3",
        second,
        WHO,
        target,
    )
    await world.conn.execute(
        "UPDATE practice_required_documents SET updated_at = now() - interval '1 day'"
        " WHERE practice_id = $1",
        second,
    )
    await _hide(world, best, False)
    assert await _from(world, target) == [(best, SERVICE)]
    assert await _from(world, target, client_view=True) == [(second, "Zz Second Service")]
    assert (await world.portal())[slot]["on_file"] == {"from_service": "Zz Second Service"}


@pytest.mark.asyncio
async def test_an_extension_whose_opener_is_hidden_is_not_marked(world):
    opener, target, slot = await _extension(world)
    await _hide(world, opener, False)
    assert "on_file" not in (await world.portal())[slot]
    assert await _from(world, target) == [(opener, SERVICE)]
    assert await _from(world, target, client_view=True) == []
    await _hide(world, opener, None)
    assert (await world.portal())[slot]["on_file"] == {"from_service": SERVICE}


@pytest.mark.asyncio
async def test_an_intake_document_filed_on_a_hidden_practice_is_not_proposed_to_the_client(world):
    target, _slot = await _intake_pair(world)
    hidden = await world.practice()
    await _hide(world, hidden, False)
    await world.conn.execute("UPDATE documents SET practice_id = $1", hidden)
    assert await _from(world, target) == [(0, None)]
    assert await _from(world, target, client_view=True) == []
    await _hide(world, hidden, None)
    assert await _from(world, target, client_view=True) == [(0, None)]
