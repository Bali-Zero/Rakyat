"""The short review list: what it asks the database, and the doubt in plain words."""

import asyncio
import inspect
import json
import os
import re
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import intake_review
from backend.services.intake import extract, review_doubt, routing
from backend.services.intake.review_doubt import explain

ADA = {"client_id": 1, "full_name": "Ada Example"}
BO = {"client_id": 2, "full_name": "Bo Example"}
ADA_TWIN = {"client_id": 2, "full_name": "Ada Example"}


def hit(i, method, name="Ada Example", **more):
    return {"table": "clients", "id": i, "method": method, "name": name, "score": 0.9, **more}


def entity(*found, **reason):
    return {"candidates": list(found), "reason": reason}


PT_ALFA = {"table": "companies", "id": 1, "name": "PT Alfa Sample"}
PT_BETA = {"table": "companies", "id": 2, "name": "PT Beta Sample"}


@pytest.mark.parametrize(
    ("found", "clients", "names", "why"),
    [
        ([], [], {"name": ["Cy"]}, "Read on it: name Cy."),
        # Nothing was read: that is not said, the card speaks for itself.
        (
            [hit(1, "sender_phone")],
            [ADA],
            {},
            "Ada Example: the WhatsApp number is this client's.",
        ),
        # The other card was archived since: only who can be chosen is listed.
        (
            [hit(1, "sender_phone"), hit(2, "sender_phone")],
            [ADA],
            {"family members": ["Cy Other", "Dee Other"]},
            "Read on it: family members Cy Other, Dee Other. "
            "Ada Example: the WhatsApp number is this client's.",
        ),
        # The same card found twice, by two methods: every fact, once.
        (
            [hit(1, "client_id_hint+fuzzy_full_name"), hit(1, "fuzzy_full_name")],
            [ADA],
            {"name": ["Ada"]},
            "Read on it: name Ada. "
            "Ada Example: the WhatsApp number is this client's, similar name.",
        ),
        # Two numbers on two cards: neither is hidden, and the doubt stays on its own card.
        (
            [hit(1, "passport_number", id_verified=True), hit(2, "npwp", id_verified=False)],
            [ADA, BO],
            {"name": ["Ada"], "sponsor": ["PT Alfa"]},
            "Read on it: name Ada; sponsor PT Alfa. Ada Example: same passport number. "
            "Bo Example: same tax number (nobody has confirmed it on the card yet).",
        ),
        # Two cards with one name stay two cards.
        (
            [hit(1, "passport_number"), hit(2, "folder_name")],
            [ADA, ADA_TWIN],
            {"name": ["Ada"]},
            "Read on it: name Ada. Ada Example (card 1): same passport number. "
            "Ada Example (card 2): similar folder or file name.",
        ),
        # A company card says what it has in common too: its number, or only a likeness.
        (
            [
                hit(1, "kitas_number"),
                {**PT_ALFA, "method": "npwp_company"},
                {**PT_BETA, "method": "fuzzy_company_name", "score": 0.42},
            ],
            [ADA],
            {"company": ["PT Alfa"]},
            "Read on it: company PT Alfa. Ada Example: same permit number. "
            "PT Alfa Sample (company): same tax number. PT Beta Sample (company): similar name.",
        ),
        # Two company cards with one name stay two cards as well.
        (
            [
                hit(1, "npwp"),
                {**PT_ALFA, "method": "nib"},
                {**PT_ALFA, "id": 9, "method": "fuzzy_company_name"},
            ],
            [ADA],
            {},
            "Ada Example: same tax number. PT Alfa Sample (company, card 1): same NIB. "
            "PT Alfa Sample (company, card 9): similar name.",
        ),
        (
            [hit(1, "something_new"), {"table": "companies", "id": 3}],
            [{"client_id": 1, "full_name": None}],
            {},
            "Client without a name: suggested card. Company without a name (company): suggested card.",
        ),
    ],
)
def test_the_doubt_says_what_was_read_and_what_each_card_shares(found, clients, names, why):
    assert explain(entity(*found), clients, names) == why


@pytest.mark.parametrize(
    ("state", "said"),
    [
        (
            "name_conflict",
            "The card with this passport number in Kita does not have exactly this name.",
        ),
        ("ambiguous", "More than one card in Kita has this passport number."),
        (
            "unverified",
            "This passport number is on a card in Kita that somebody still has to check.",
        ),
        ("invalid", "Kita could not check the passport number."),
        ("not_found", None),
        ("exact", None),
    ],
)
def test_what_kita_answered_is_said(state, said):
    why = explain(entity(hit(1, "kitas_number"), kita_holder={"state": state}), [ADA], {})
    assert why == " ".join(filter(None, [said, "Ada Example: same permit number."]))


@pytest.mark.parametrize(
    "asked",
    [
        # Two cards, one name; a sender who is not the subject; a weak likeness to the sender.
        ([hit(1, "passport_number"), hit(2, "kitas_number")], [], []),
        ([], [hit(2, "fuzzy_full_name", score=1.0)], [hit(1, "sender_phone")]),
        ([], [hit(1, "fuzzy_full_name", score=0.42)], [hit(1, "sender_phone")]),
        ([], [], [hit(1, "client_id_hint", basis="phone")]),
    ],
)
def test_every_card_routing_really_returns_is_explained(asked):
    _, candidates, reason = routing._classify_decision(*asked, subject_name="Jane Other")
    found = {c["id"] for c in candidates}
    cards = [c for c in (ADA, ADA_TWIN) if c["client_id"] in found]
    why = explain({"candidates": candidates, "reason": reason}, cards, {"name": ["Jane Other"]})
    assert why.startswith("Read on it: name Jane Other. ")
    assert why.count("Ada Example") == len(cards) and "suggested card" not in why


def test_every_method_of_routing_has_its_words():
    source = inspect.getsource(routing)
    methods = set(re.findall(r'"method": "(\w+)"', source))
    methods |= {
        f"fuzzy_{column}"
        for column in re.findall(r'_match_fuzzy_name\(\s*conn, "\w+", "(\w+)"', source)
    }
    assert {"fuzzy_full_name", "fuzzy_company_name", "sender_phone"} <= methods
    assert methods <= set(review_doubt._MATCHED)


def test_every_field_that_names_somebody_has_its_role():
    """A name field added to the extraction must be added here, or the list would hide it."""
    asked = {
        key
        for fields in extract.DOC_TYPE_FIELDS.values()
        for key, _, description in fields
        if re.search(r"\bnames?\b", description)
    }
    nobody = {"bank_name", "insurer", "notary"}
    assert asked - nobody == set(review_doubt.NAME_ROLES) - {"full_name"}


def test_a_family_card_read_by_the_real_extractor_shows_its_members():
    page = "KARTU KELUARGA\nNo. 1234567890123456\nAnggota Keluarga: Cy Other, Dee Other\n"
    fields = extract._extract_family_card_label_fields([page])
    assert review_doubt.names_read(fields) == {"family members": ["Cy Other", "Dee Other"]}


@pytest.mark.parametrize(
    ("fields", "names"),
    [
        (
            {"name": {"value": None}, "company_name": {"value": " PT  Alfa "}},
            {"company": ["PT Alfa"]},
        ),
        ({"payer_name": "Cy", "name": "", "sponsor": 7}, {"payer": ["Cy"]}),
        ({"name": {"value": "Ada"}, "full_name": {"value": "Ada"}}, {"name": ["Ada"]}),
        (
            {"name": "Cy", "spouse_names": {"value": ["Cy", "Ada", None, {"x": 1}]}},
            {"name": ["Cy"], "spouses": ["Cy", "Ada"]},
        ),
        ({"bank_name": "Bank Sample"}, {}),
        # A list given for a single name is kept as text by the extraction.
        ({"name": {"value": "['Cy Other', 'Dee Other']"}}, {"name": ["Cy Other", "Dee Other"]}),
        ({"payer_name": {"value": "[{'value': 'Cy', 'source_page': 1}]"}}, {"payer": ["Cy"]}),
        ({"name": "[unclear] Cy"}, {"name": ["[unclear] Cy"]}),
        ({"name": "[{[]: 1}]"}, {"name": ["[{[]: 1}]"]}),
        ({"name": "[" * 9999}, {"name": ["[" * 9999]}),
    ],
)
def test_every_name_that_was_read_is_said_with_its_role(fields, names):
    assert review_doubt.names_read(fields) == names


@pytest.mark.parametrize("blob", [{}, {"reason": None, "candidates": None}, {"reason": "text"}])
def test_an_unknown_shape_still_gives_a_reason(blob):
    assert explain(blob, [ADA], {}) == "Ada Example: suggested card."


def ask(monkeypatch, user, rows, clients):
    conn = AsyncMock()
    conn.fetch.side_effect = [rows, clients]
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    app = FastAPI()
    app.include_router(intake_review.router)
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_database_pool] = lambda: pool
    monkeypatch.delenv("INTAKE_REVIEW_SOURCES", raising=False)
    reply = TestClient(app).get("/api/intake/review/ready", params={"limit": 5})
    assert reply.status_code == 200, reply.text
    return reply.json(), conn.fetch.await_args_list


WAITING = {
    "id": 40,
    "entity_resolution": entity(
        hit(1, "sender_phone"), hit(9, "sender_phone"), hit(10**20, "sender_phone")
    ),
    "routing": {"doc_type": "passport", "client_id": 9},
    "commit_gate": '{"same_type_on_profile": false}',
    "created_at": datetime(2027, 1, 2, tzinfo=UTC),
    "stage_output": {"extract": {"fields": {"name": {"value": " Ada Example "}}}},
    "total": 31,
}
CARD = {
    "id": 1,
    "full_name": "Ada Example",
    "assigned_to": "staff@example.invalid",
    "email": "ada@example.invalid",
    "phone": None,
    "nationality": "XX",
}


def test_a_page_is_light_and_offers_only_live_clients(monkeypatch):
    user = {"email": "staff@example.invalid", "role": "team"}
    body, asked = ask(monkeypatch, user, [WAITING], [CARD])
    assert body["total"] == 31
    item = body["items"][0]
    assert [c["client_id"] for c in item["clients"]] == [1]
    assert item["clients"][0]["phone"] is None
    assert item["why"] == (
        "Read on it: name Ada Example. Ada Example: the WhatsApp number is this client's."
    )
    assert asked[1].args[1] == [1, 9]
    # A document on which nothing was read comes last, on the page and in the query behind it.
    assert re.findall(r"ORDER BY (.*)", asked[0].args[0])[-2:] == [
        "blank, r.created_at DESC, r.id DESC",
        "r.blank, r.created_at DESC, r.id DESC",
    ]
    assert "@" not in str(body) and "stage_output" not in item and "ocr_pages" not in item
    assert asked[0].args[1:] == (["whatsapp"], False, "staff@example.invalid", 30, 5, 2147483647)


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres")
def test_blank_looks_where_the_page_looks(monkeypatch):
    _, asked = ask(monkeypatch, {"email": "boss@example.invalid", "role": "admin"}, [], [])
    blank = re.search(r"total, (NOT .*) AS blank", asked[0].args[0], re.DOTALL)[1]
    read, unread = {"name": {"value": "Ada"}}, {"name": {"value": None}, "number": {"value": ""}}
    cases = [
        ({}, {"extract": {"fields": read}}, False),
        ({}, {"route": {"fields": unread | read}}, False),
        ({"fields": read}, None, False),
        ({"fields": unread}, {"extract": {"fields": read}}, True),  # one document of a longer file
        ({"fields": None}, {"extract": {"fields": unread}}, True),
        ({}, {"extract": {"fields": [read]}}, True),
        ({}, {"extract": {"fields": {"name": "Ada"}}}, True),
        ({}, {}, True),
        (None, None, True),
    ]

    async def answers():
        conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            return [
                await conn.fetchval(
                    f"SELECT {blank} FROM (SELECT $1::jsonb AS routing) r,"
                    " (SELECT $2::jsonb AS stage_output) q",
                    json.dumps(routing),
                    json.dumps(stage_output),
                )
                for routing, stage_output, _ in cases
            ]
        finally:
            await conn.close()

    assert asyncio.run(answers()) == [expected for *_, expected in cases]


def test_an_admin_sees_every_chat_and_an_empty_list_is_honest(monkeypatch):
    user = {"email": "boss@example.invalid", "role": "admin"}
    body, asked = ask(monkeypatch, user, [], [])
    assert body == {"total": 0, "items": []}
    assert asked[0].args[2] is True


@pytest.mark.parametrize(
    ("gate", "client_id", "said"),
    [
        ({"same_type_on_profile": True}, 1, ", a document of this type was on the card when this one was read"),
        # Routing looked at another card, one that is not offered any more; or it says something odd.
        ({"same_type_on_profile": True}, 9, ""),
        ({"same_type_on_profile": True}, None, ""),
        ({"same_type_on_profile": "false"}, 1, ""),
        (None, 1, ""),
    ],
)
def test_a_second_document_of_a_type_is_said_of_its_own_card(monkeypatch, gate, client_id, said):
    user = {"email": "boss@example.invalid", "role": "admin"}
    row = WAITING | {"commit_gate": gate, "routing": {"client_id": client_id}}
    row["entity_resolution"] = entity(hit(1, "sender_phone"), hit(2, "passport_number"))
    body, _ = ask(monkeypatch, user, [row], [CARD, CARD | {"id": 2, "full_name": "Bo Example"}])
    assert body["items"][0]["why"] == (
        f"Read on it: name Ada Example. Ada Example: the WhatsApp number is this client's{said}. "
        "Bo Example: same passport number."
    )


TABLES = """
CREATE TEMP TABLE clients (id int, deleted_at timestamptz);
CREATE TEMP TABLE intake_queue (id bigint, source text, received_by text, blob_hash text,
  stage_output jsonb, created_at timestamptz);
CREATE TEMP TABLE document_routing_proposal (id bigint, queue_id bigint, doc_index int, status text,
  entity_resolution jsonb, routing jsonb, commit_gate jsonb, created_at timestamptz);
CREATE TEMP TABLE intake_commit_audit (id serial, proposal_id bigint, client_id int, outcome text,
  dry_run bool, plan jsonb);
INSERT INTO clients VALUES (1, NULL), (2, NULL), (3, now());
"""


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="needs Postgres")
@pytest.mark.parametrize(
    ("copies", "shown"),
    [
        # The same file, the same doubt: the last one that came. Another file is another document.
        ([("a", [1, 2]), ("a", [2, 1]), ("b", [1, 2])], [3, 2]),
        # Somebody else is possible on one copy: a person sees both.
        ([("a", [1]), ("a", [1, 2])], [2, 1]),
        # An archived client is nobody: the same doubt again, and no doubt left to settle.
        ([("a", [1]), ("a", [1, 3]), ("b", [3])], [2]),
        # Another type was read on one copy.
        ([("a", [1]), ("a", [1], {"doc_type": "visa"})], [2, 1]),
        # Two documents in one file.
        ([("a", [1]), ("a", [1], {"doc_index": 1})], [2, 1]),
        # A copy is filed on one of the possible clients, or on somebody else.
        ([("a", [1, 2]), ("a", [1], {"filed": 1})], []),
        ([("a", [1, 2]), ("a", [1], {"filed": 1, "status": "auto_routed"})], []),
        ([("a", [2]), ("a", [1], {"filed": 1})], [1]),
        ([("a", [1]), ("a", [1], {"filed": 1, "doc_index": 1})], [1]),
        ([("a", [1]), ("b", [1], {"filed": 1})], [1]),
        # The filing was tried only, failed, or was taken back: the copy waits as before.
        ([("a", [1]), ("a", [1], {"filed": 1, "dry_run": True})], [1]),
        ([("a", [1]), ("a", [1], {"filed": 1, "outcome": "failed"})], [1]),
        ([("a", [1]), ("a", [1], {"filed": 1, "status": "rejected"})], [1]),
        # It was filed here and never reached Kita.
        ([("a", [1]), ("a", [1], {"filed": 1, "push": {"status": "rejected"}})], [1]),
        ([("a", [1]), ("a", [1], {"filed": 1, "push": None})], [1]),
        ([("a", [1]), ("a", [1], {"filed": 1, "push": {"status": "already_delivered"}})], []),
        # It was filed on one client, taken back, and filed on another.
        ([("a", [1]), ("b", [2]), ("a", [1, 2], {"before": 1, "filed": 2})], [2, 1]),
        # An old document that was routed again today is not a recent one.
        ([("a", [1]), ("b", [1], {"days": 31}), ("c", [1], {"days": 2})], [1, 3]),
        # A copy in a chat this person does not see stands for nothing.
        ([("a", [1]), ("a", [1], {"received_by": "other@example.invalid"})], [1]),
    ],
)
def test_a_file_that_came_twice_is_shown_once(monkeypatch, copies, shown):
    user = {"email": "staff@example.invalid", "role": "team"}
    _, asked = ask(monkeypatch, user, [], [])

    async def answers():
        conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await conn.execute(TABLES)
            for i, (file, clients, *more) in enumerate(copies, 1):
                more = more[0] if more else {}
                filed = more.get("filed")
                await conn.execute(
                    "INSERT INTO intake_queue VALUES ($1, 'whatsapp', $2, $3, '{}',"
                    " now() + $4 * interval '1 second')",
                    i,
                    more.get("received_by", "staff@example.invalid"),
                    file,
                    i - more.get("days", 0) * 86400,
                )
                await conn.execute(
                    "INSERT INTO document_routing_proposal"
                    " VALUES ($1, $1, $2, $3, $4, $5, '{}', now())",
                    i,
                    more.get("doc_index", 0),
                    more.get("status", "routed" if filed else "review_pending"),
                    json.dumps(entity(*(hit(c, "sender_phone") for c in clients))),
                    json.dumps({"doc_type": more.get("doc_type", "passport")}),
                )
                for client in filter(None, (more.get("before"), filed)):
                    await conn.execute(
                        "INSERT INTO intake_commit_audit (proposal_id, client_id, outcome,"
                        " dry_run, plan) VALUES ($1, $2, $3, $4, $5)",
                        i,
                        client,
                        more.get("outcome", "committed"),
                        more.get("dry_run", False),
                        json.dumps({"crm_push": more.get("push", {"status": "pushed"})}),
                    )
            rows = await conn.fetch(*asked[0].args)
            assert all(row["total"] == len(rows) for row in rows)
            return [row["id"] for row in rows]
        finally:
            await conn.close()

    assert asyncio.run(answers()) == shown
