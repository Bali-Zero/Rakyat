"""A practice hidden from the client (client_visible = false) leaves the portal's document reads.

Owner rule (Q16): until the team makes the practice visible nothing about it reaches the client.
Only ``false`` hides: NULL, true and a document with no practice (or an orphan practice id) stay
exactly as they were. The portal's own methods and statements run on a real PostgreSQL, against
TEMP tables made inside the test's transaction (they shadow any real table of the same name and
are rolled back with it: no schema change, nothing left behind). Invented rows only.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.app.routers.portal import REQUIRED_DOCUMENTS_SQL
from backend.app.routers.portal_dashboard import _fetch_unread_count
from backend.services.portal._mixins import dashboard as dashboard_module
from backend.services.portal._mixins import documents as documents_module
from backend.services.portal.portal_service import PortalService

CLIENT = 910001
USER = {"client_id": CLIENT, "email": "person.one@example.test"}
# practice id -> client_visible: 1 hidden, 2 visible, 3 NULL; 99 is no practice at all
HIDDEN, VISIBLE, UNSET, ORPHAN = 1, 2, 3, 99

TABLES = """
CREATE TEMP TABLE clients (id int PRIMARY KEY, full_name text, email text, deleted_at timestamptz,
    visa_expiry_date date, passport_expiry date, client_type text, passport_number text,
    date_of_birth date);
CREATE TEMP TABLE practice_types (id int PRIMARY KEY, code text, name text, category text);
CREATE TEMP TABLE practices (
    id int PRIMARY KEY, client_id int, client_visible boolean, status text, start_date date,
    completion_date date, family_member_id int, notes text, missing_documents text,
    practice_type_id int, practice_type_code text, inquiry_date timestamptz,
    created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now());
CREATE TEMP TABLE practice_subject_company (practice_id int, company_id int);
CREATE TEMP TABLE practice_delivery_slots (practice_id int, document_id int);
CREATE TEMP TABLE documents (
    id int PRIMARY KEY, client_id int, family_member_id int, practice_id int, document_type text,
    document_purpose text,
    file_name text, file_id text, file_url text, google_drive_file_url text, file_size_kb int, mime_type text,
    storage_type text, status text, expiry_date date, issue_date date,
    ocr_extracted_data jsonb, client_visible boolean NOT NULL DEFAULT true, is_archived boolean,
    deleted_at timestamptz, deleted_by text, created_at timestamptz NOT NULL DEFAULT now());
CREATE TEMP TABLE timeline_events (
    id int PRIMARY KEY, client_id int, practice_id int, event_type text, title text,
    description text, event_date timestamptz, client_visible boolean);
CREATE TEMP TABLE portal_messages (
    id serial PRIMARY KEY, client_id int, direction text, read_at timestamptz, subject text,
    content text, created_at timestamptz DEFAULT now(), practice_id int,
    is_system_generated boolean,
    sent_by text);
CREATE TEMP TABLE client_company_links (
    id int PRIMARY KEY, client_id int, company_id int, role text, is_primary boolean,
    ownership_percentage numeric, status text, end_date date);
CREATE TEMP TABLE companies (
    id int PRIMARY KEY, company_name text, company_type text, nib text, npwp_company text,
    kbli_code text, status text, registered_address text, company_email text,
    company_phone text, akta_pendirian_no text, akta_pendirian_date date, sk_menhumkam_no text,
    custom_fields jsonb);
CREATE TEMP TABLE practice_required_documents (
    id int PRIMARY KEY, practice_id int, document_type text, document_label text,
    description text, is_required boolean, uploaded_by_client boolean, status text,
    client_notes text, team_member_notes text, created_at timestamptz DEFAULT now());
CREATE TEMP TABLE practice_document_requests (
    id serial PRIMARY KEY, practice_id int, required_document_id int, requested_at timestamptz,
    requested_by text);
CREATE TEMP TABLE team_members (
    id int PRIMARY KEY, name text, full_name text, email text, role text);

INSERT INTO clients VALUES (910001, 'Person One', 'person.one@example.test', NULL);
INSERT INTO practice_types VALUES (1, 'ZZ-V', 'Zz Visa', 'visa'), (2, 'ZZ-C', 'Zz Company', 'company');
INSERT INTO companies (id, company_name, company_type) VALUES (7, 'Zz Company Ltd', 'PT');
INSERT INTO client_company_links VALUES (1, 910001, 7, 'director', true, NULL, 'active', NULL);
"""


def _practices(type_id: int) -> str:
    return f"""
INSERT INTO practices (id, client_id, client_visible, status, practice_type_id) VALUES
    (1, 910001, false, 'completed', {type_id}),
    (2, 910001, true,  'completed', {type_id}),
    (3, 910001, NULL,  'completed', {type_id});
"""


def _documents(document_type: str, *, status: str = "verified") -> str:
    """One document per case: hidden, visible, NULL flag, no practice, orphan practice id."""
    rows = [(11, HIDDEN), (12, VISIBLE), (13, UNSET), (14, None), (15, ORPHAN)]
    values = ", ".join(
        f"({i}, 910001, {'NULL' if p is None else p}, '{document_type}', 'doc{i}.pdf', 'fid{i}',"
        f" '{status}')"
        for i, p in rows
    )
    return (
        "INSERT INTO documents (id, client_id, practice_id, document_type, file_name, file_id,"
        f" status) VALUES {values};"
    )


SHOWN = {12, 13, 14, 15}
HIDDEN_DOC = 11


class _Pool:
    """The one connection of the test's transaction, handed out like a pool."""

    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


@pytest.fixture
async def service(db_tx, monkeypatch) -> PortalService:
    await db_tx.execute(TABLES)
    made = PortalService(_Pool(db_tx))
    monkeypatch.setattr(made, "_record_timeline_event", AsyncMock())
    monkeypatch.setattr(made, "_tax_deadlines", AsyncMock(return_value=[]))
    fetched = SimpleNamespace(
        content=b"synthetic", file_name="doc.pdf", mime_type="application/pdf"
    )
    monkeypatch.setattr(documents_module, "fetch_drive_file", AsyncMock(return_value=fetched))
    monkeypatch.setattr(dashboard_module, "today_wita", lambda: datetime(2026, 12, 1).date())
    return made


async def _seed(db_tx, type_id: int = 1, **document) -> None:
    await db_tx.execute(_practices(type_id))
    await db_tx.execute(_documents(document.get("document_type", "passport")))


@pytest.mark.asyncio
async def test_the_vault_list_leaves_out_a_hidden_practices_document(service, db_tx) -> None:
    await _seed(db_tx)

    listed = {d["id"] for d in await service.get_documents(CLIENT, current_user=USER)}

    assert listed == SHOWN


@pytest.mark.asyncio
async def test_a_hidden_practices_document_cannot_be_downloaded(service, db_tx) -> None:
    await _seed(db_tx)

    assert await service.download_document(CLIENT, HIDDEN_DOC, current_user=USER) is None
    for kept in sorted(SHOWN):
        assert await service.download_document(CLIENT, kept, current_user=USER) is not None


@pytest.mark.asyncio
async def test_a_hidden_practices_document_cannot_be_removed_or_restored(service, db_tx) -> None:
    await _seed(db_tx)

    assert await service.soft_delete_document(CLIENT, HIDDEN_DOC, current_user=USER) is None
    assert await db_tx.fetchval("SELECT deleted_at FROM documents WHERE id = 11") is None
    for kept in sorted(SHOWN):
        assert await service.soft_delete_document(CLIENT, kept, current_user=USER) is not None

    await db_tx.execute("UPDATE documents SET deleted_at = now() WHERE id IN (11, 12, 13, 14, 15)")
    assert await service.restore_document(CLIENT, HIDDEN_DOC, current_user=USER) is None
    assert await db_tx.fetchval("SELECT deleted_at FROM documents WHERE id = 11") is not None
    for kept in sorted(SHOWN):
        assert await service.restore_document(CLIENT, kept, current_user=USER) is not None


@pytest.mark.asyncio
async def test_the_dashboard_document_counts_leave_out_a_hidden_practices_document(
    service, db_tx
) -> None:
    await _seed(db_tx)
    await db_tx.execute("UPDATE documents SET status = 'pending' WHERE id IN (11, 12, 14)")

    documents = (await service.get_dashboard(CLIENT, current_user=USER))["documents"]

    assert documents == {"total": len(SHOWN), "pending": 2}


@pytest.mark.asyncio
async def test_the_timeline_leaves_out_a_hidden_practices_document_and_events(
    service, db_tx
) -> None:
    await _seed(db_tx)
    # event id = 20 + practice id (the event with no practice is 20); every flag is true
    await db_tx.execute(
        """INSERT INTO timeline_events VALUES
        (21, 910001, 1, 'status_change', 'Zz one', 'd', now(), true),
        (22, 910001, 2, 'status_change', 'Zz two', 'd', now(), true),
        (23, 910001, 3, 'status_change', 'Zz three', 'd', now(), true),
        (20, 910001, NULL, 'status_change', 'Zz none', 'd', now(), true),
        (29, 910001, 99, 'status_change', 'Zz orphan', 'd', now(), true),
        (30, 910001, 2, 'status_change', 'Zz team only', 'd', now(), false)"""
    )

    entries = (await service.get_timeline(CLIENT, limit=100, current_user=USER))["entries"]
    ids = {e["id"] for e in entries}

    assert {i for i in ids if i.startswith("event-")} == {
        "event-22",
        "event-23",
        "event-20",
        "event-29",
    }
    assert {i for i in ids if i.startswith("doc-")} <= {f"doc-{i}" for i in SHOWN}
    assert "doc-11" not in ids


@pytest.mark.asyncio
async def test_the_visa_tab_leaves_out_a_hidden_practices_document(service, db_tx) -> None:
    await _seed(db_tx)

    documents = (await service.get_visa_status(CLIENT, current_user=USER))["documents"]

    assert {int(d["id"]) for d in documents} == SHOWN


@pytest.mark.asyncio
async def test_the_fallback_visa_document_is_never_a_hidden_practices(service, db_tx) -> None:
    await db_tx.execute(_practices(1))
    await db_tx.execute(_documents("kitas_card"))
    await db_tx.execute("UPDATE documents SET created_at = now() + interval '1 day' WHERE id = 11")

    shown = await service._get_latest_visible_visa_document(db_tx, CLIENT)
    await db_tx.execute("DELETE FROM documents WHERE id IN (12, 13, 14, 15)")
    only_hidden = await service._get_latest_visible_visa_document(db_tx, CLIENT)

    assert shown is not None and shown["id"] != HIDDEN_DOC
    assert only_hidden is None


@pytest.mark.asyncio
async def test_the_company_tab_leaves_out_a_hidden_practices_document(service, db_tx) -> None:
    await _seed(db_tx, type_id=2)

    detail = await service.get_company_detail(CLIENT, 7, current_user=USER)

    # the company tab joins practices, so a document with no practice was never listed there
    assert {d["id"] for d in detail["documents"]} == {12, 13}


@pytest.mark.asyncio
async def test_the_required_documents_list_leaves_out_a_hidden_practice(db_tx) -> None:
    await db_tx.execute(TABLES)
    await db_tx.execute(_practices(1))
    await db_tx.execute(
        """INSERT INTO practice_required_documents
           (id, practice_id, document_type, document_label, is_required, status) VALUES
           (31, 1, 'passport', 'Zz one', true, 'pending'),
           (32, 2, 'passport', 'Zz two', true, 'pending'),
           (33, 3, 'passport', 'Zz three', true, 'pending')"""
    )

    rows = await db_tx.fetch(REQUIRED_DOCUMENTS_SQL, CLIENT)

    assert {r["id"] for r in rows} == {32, 33}


# ---- the client's messages: an automatic one about a hidden practice leaves ----------------------

# the practice a message is about (1 hidden, 2 visible, 3 NULL, none, 99 no such practice)
MESSAGE_PRACTICES = (1, 2, 3, None, 99)
# how a message was written; the first two are automatic, a person wrote the others
BEFORE_THE_MARK = datetime(2026, 9, 24, 23, 59, 59, tzinfo=timezone.utc)
SINCE_THE_MARK = datetime(2026, 9, 25, tzinfo=timezone.utc)
STATUS = {
    "subject": "Status update: Zz Visa",
    "content": "Your Zz Visa status has been updated to In Progress.",
}
KINDS: dict[str, dict] = {
    "auto": {"mark": True},
    "old_status": {**STATUS, "created_at": BEFORE_THE_MARK},
    "person": {},
    "unmarked": {"mark": None},
    "no_subject": {"mark": None, "subject": None, "created_at": BEFORE_THE_MARK},
    "person_with_that_subject": {"subject": STATUS["subject"], "created_at": BEFORE_THE_MARK},
    "person_with_that_text_later": {**STATUS, "created_at": SINCE_THE_MARK},
    "client_with_that_text": {
        **STATUS,
        "created_at": BEFORE_THE_MARK,
        "direction": "client_to_team",
    },
}
AUTOMATIC = ("auto", "old_status")
UNREAD = len(MESSAGE_PRACTICES) * (len(KINDS) - 1) - len(AUTOMATIC)  # the client's own never counts


def _left_out(ids: dict[tuple, int]) -> set[int]:
    return {ids[(HIDDEN, kind)] for kind in AUTOMATIC}


async def _messages(db_tx) -> dict[tuple, int]:
    """One unread message per (practice, kind); id = 10 * index + kind index."""
    ids: dict[tuple, int] = {}
    for i, practice in enumerate(MESSAGE_PRACTICES, start=1):
        for j, (kind, given) in enumerate(KINDS.items(), start=1):
            ids[(practice, kind)] = 10 * i + j
            await db_tx.execute(
                "INSERT INTO portal_messages (id, client_id, direction, subject, content,"
                " created_at, practice_id, is_system_generated, sent_by)"
                " VALUES ($1, 910001, $2, $3, $4, $5, $6, $7, 'team@example.test')",
                ids[(practice, kind)],
                given.get("direction", "team_to_client"),
                given.get("subject", "Zz subject"),
                given.get("content", "Zz content"),
                given.get("created_at", datetime.now(timezone.utc)),
                practice,
                given.get("mark", False),
            )
    return ids


@pytest.mark.asyncio
async def test_the_message_list_leaves_out_an_automatic_message_about_a_hidden_practice(
    service, db_tx
) -> None:
    await _seed(db_tx)
    ids = await _messages(db_tx)

    thread = await service.get_messages(CLIENT, current_user=USER)

    assert {m["id"] for m in thread["messages"]} == set(ids.values()) - _left_out(ids)
    assert thread["total"] == len(ids) - len(AUTOMATIC)


@pytest.mark.asyncio
async def test_the_staff_view_of_the_thread_keeps_every_message_and_the_name(
    service, db_tx
) -> None:
    await _seed(db_tx)
    ids = await _messages(db_tx)

    thread = await service.get_messages(CLIENT, current_user=USER, team_view=True)

    assert {m["id"] for m in thread["messages"]} == set(ids.values())
    assert thread["total"] == len(ids)
    assert thread["unread_count"] == UNREAD + len(AUTOMATIC)
    names = {m["id"]: m["practice_name"] for m in thread["messages"]}
    assert names[ids[(HIDDEN, "person")]] == "Zz Visa"
    linked = {m["id"]: m["practice_id"] for m in thread["messages"]}
    assert linked[ids[(HIDDEN, "person")]] == HIDDEN


@pytest.mark.asyncio
async def test_a_message_a_person_wrote_on_a_hidden_practice_stays_without_its_name_and_id(
    service, db_tx
) -> None:
    await _seed(db_tx)
    ids = await _messages(db_tx)

    thread = await service.get_messages(CLIENT, current_user=USER)
    names = {m["id"]: m["practice_name"] for m in thread["messages"]}
    linked = {m["id"]: m["practice_id"] for m in thread["messages"]}

    for kind in KINDS.keys() - set(AUTOMATIC):
        assert names[ids[(HIDDEN, kind)]] is None and linked[ids[(HIDDEN, kind)]] is None
    for practice in (VISIBLE, UNSET):
        for kind in KINDS:
            assert names[ids[(practice, kind)]] == "Zz Visa"
            assert linked[ids[(practice, kind)]] == practice
    for kind in KINDS:
        assert names[ids[(None, kind)]] is None and names[ids[(ORPHAN, kind)]] is None


@pytest.mark.asyncio
async def test_the_unread_count_of_the_thread_leaves_out_the_hidden_automatic_message(
    service, db_tx
) -> None:
    await _seed(db_tx)
    await _messages(db_tx)

    thread = await service.get_messages(CLIENT, current_user=USER)

    assert thread["unread_count"] == UNREAD


@pytest.mark.asyncio
async def test_the_dashboard_unread_count_leaves_out_the_hidden_automatic_message(
    service, db_tx
) -> None:
    await _seed(db_tx)
    await _messages(db_tx)

    assert (await service.get_dashboard(CLIENT, current_user=USER))["messages"] == {
        "unread": UNREAD
    }


@pytest.mark.asyncio
async def test_the_dashboard_router_unread_count_leaves_out_the_hidden_automatic_message(
    db_tx,
) -> None:
    await db_tx.execute(TABLES)
    await db_tx.execute(_practices(1))
    await _messages(db_tx)

    not_read: set[str] = set()
    assert await _fetch_unread_count(db_tx, CLIENT, not_read) == UNREAD
    assert not_read == set()


@pytest.mark.asyncio
async def test_the_activity_feed_leaves_out_the_hidden_automatic_message(service, db_tx) -> None:
    await _seed(db_tx)
    ids = await _messages(db_tx)

    entries = (await service.get_timeline(CLIENT, limit=300, current_user=USER))["entries"]
    feed = {e["id"] for e in entries if e["id"].startswith("msg-")}

    assert feed == {f"msg-{i}" for i in set(ids.values()) - _left_out(ids)}


# ---- a message the client sends keeps its link to the client's own practice only -----------------

SOMEONE_ELSES = 4  # a practice of another client
NO_SUCH_PRACTICE = 98
LAST_ID = 2**31 - 1  # the highest id a practice can have


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("given", "stored"),
    [
        (VISIBLE, VISIBLE),  # the client's own practice
        (HIDDEN, HIDDEN),  # the client's own hidden practice: the team needs the link
        (UNSET, UNSET),
        (LAST_ID, LAST_ID),
        (SOMEONE_ELSES, None),  # another client's practice
        (NO_SUCH_PRACTICE, None),  # an id that does not exist
        (2**31, None),  # ids no practice can have: the message is saved all the same
        (-(2**31) - 1, None),
        (0, None),
        (None, None),
    ],
)
async def test_a_sent_message_keeps_the_practice_only_when_it_is_the_clients_own(
    service, db_tx, given, stored
) -> None:
    await _seed(db_tx)
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible, status, practice_type_id)"
        " VALUES (4, 910002, true, 'completed', 2), (2147483647, 910001, true, 'completed', 1)"
    )

    sent = await service.send_message(
        CLIENT, "Zz hello", subject="Zz subject", practice_id=given, current_user=USER
    )

    # the answer says the same as the thread: a hidden practice's number is withheld
    assert sent["practice_id"] == (stored if stored in (VISIBLE, UNSET, LAST_ID) else None)
    row = await db_tx.fetchrow("SELECT * FROM portal_messages WHERE id = $1", sent["id"])
    assert row["practice_id"] == stored
    assert row["content"] == "Zz hello" and row["direction"] == "client_to_team"
    # the thread never names another client's practice nor a hidden one
    thread = await service.get_messages(CLIENT, current_user=USER)
    [shown] = [m for m in thread["messages"] if m["id"] == sent["id"]]
    assert shown["practice_name"] == ("Zz Visa" if stored in (VISIBLE, UNSET, LAST_ID) else None)
    assert shown["practice_id"] == (stored if stored in (VISIBLE, UNSET, LAST_ID) else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["auto", "old_status", "person", "unmarked"])
async def test_a_message_about_another_clients_practice_stays_without_its_name_and_id(
    service, db_tx, kind
) -> None:
    await _seed(db_tx)
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible, status, practice_type_id)"
        " VALUES (4, 910002, true, 'completed', 2)"
    )
    ids = await _messages(db_tx)
    message_id = ids[(VISIBLE, kind)]
    await db_tx.execute(
        "UPDATE portal_messages SET practice_id = $1 WHERE id = $2", SOMEONE_ELSES, message_id
    )

    thread = await service.get_messages(CLIENT, current_user=USER)
    [shown] = [m for m in thread["messages"] if m["id"] == message_id]
    assert shown["practice_id"] is None and shown["practice_name"] is None

    staff = await service.get_messages(CLIENT, current_user=USER, team_view=True)
    [kept] = [m for m in staff["messages"] if m["id"] == message_id]
    assert kept["practice_id"] == SOMEONE_ELSES and kept["practice_name"] is not None


# ---- a document and a step filed on another client's practice ------------------------------------


@pytest.mark.asyncio
async def test_a_document_names_the_clients_own_practice_only(service, db_tx) -> None:
    await _seed(db_tx)
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible, status, practice_type_id)"
        " VALUES (4, 910002, true, 'completed', 2)"
    )
    await db_tx.execute("UPDATE documents SET practice_id = $1 WHERE id = 14", SOMEONE_ELSES)

    listed = await service.get_documents(CLIENT, current_user=USER)

    # the document stays in the client's list, as a document with no practice does
    assert {d["id"]: (d["practice_id"], d["practice_name"]) for d in listed} == {
        12: (VISIBLE, "Zz Visa"),
        13: (UNSET, "Zz Visa"),
        14: (None, None),
        15: (None, None),
    }


@pytest.mark.asyncio
async def test_a_step_of_the_feed_gives_the_number_of_the_clients_own_practice_only(
    service, db_tx
) -> None:
    await _seed(db_tx)
    await db_tx.execute(
        "INSERT INTO practices (id, client_id, client_visible, status, practice_type_id)"
        " VALUES (4, 910002, true, 'completed', 2)"
    )
    await db_tx.execute(
        """INSERT INTO timeline_events VALUES
        (22, 910001, 2, 'status_change', 'Zz two', 'd', now(), true),
        (24, 910001, 4, 'status_change', 'Zz four', 'd', now(), true),
        (20, 910001, NULL, 'status_change', 'Zz none', 'd', now(), true)"""
    )

    entries = (await service.get_timeline(CLIENT, limit=100, current_user=USER))["entries"]

    assert {e["id"]: e["entity"] for e in entries if e["id"].startswith("event-")} == {
        "event-22": {"practiceId": VISIBLE},
        "event-24": {},
        "event-20": {},
    }
