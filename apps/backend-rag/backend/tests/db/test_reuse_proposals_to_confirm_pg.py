"""Cross-practice proposals in a rolled-back scratch schema."""

from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.services.crm.document_reuse import (
    reuse_proposals_for_practice,
    reuse_proposals_to_confirm,
)

MIGRATIONS = Path(__file__).resolve().parents[2] / "db/migrations_v2"
DDL = """
CREATE TABLE clients (id serial PRIMARY KEY, full_name text, deleted_at timestamptz);
CREATE TABLE practice_types (id serial PRIMARY KEY, code text, name text);
CREATE TABLE client_family_members (id serial PRIMARY KEY, client_id integer, full_name text);
CREATE TABLE practices (
    id serial PRIMARY KEY, client_id integer, status varchar(50) NOT NULL DEFAULT 'in_progress',
    practice_type_id integer REFERENCES practice_types(id),
    family_member_id integer REFERENCES client_family_members(id),
    created_by varchar(255), assigned_to varchar(255)
);
CREATE TABLE documents (
    id serial PRIMARY KEY, client_id integer, practice_id integer, document_type varchar(50),
    file_name text, status varchar(20), expiry_date date, deleted_at timestamptz,
    family_member_id integer, is_archived boolean DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(), notes text, intake_idempotency_key text
);
CREATE TABLE practice_required_documents (
    id serial PRIMARY KEY, practice_id integer NOT NULL REFERENCES practices(id) ON DELETE CASCADE,
    document_type varchar(50) NOT NULL, document_label varchar(100) NOT NULL,
    status varchar(20) DEFAULT 'pending', uploaded_file_id integer REFERENCES documents(id),
    uploaded_by_client boolean DEFAULT false, uploaded_at timestamp, updated_at timestamp DEFAULT now(),
    UNIQUE (practice_id, document_type)
);
"""


async def world(conn, monkeypatch):
    await conn.execute("CREATE SCHEMA zz_reuse_inbox")
    await conn.execute("SET LOCAL search_path TO zz_reuse_inbox, public")
    await conn.execute(DDL)
    for name in (
        "396_service_cards.sql",
        "424_practice_cases.sql",
        "454_practice_document_reuse_decisions.sql",
    ):
        sql = (MIGRATIONS / name).read_text(encoding="utf-8").split("-- === ROLLBACK ===")[0]
        await conn.execute(sql)
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_one,zz_two")
    types = []
    for code in ("zz_one", "zz_two"):
        typ = await conn.fetchval(
            "INSERT INTO practice_types (code, name) VALUES ($1, $2) RETURNING id",
            code,
            f"Zz Service {code}",
        )
        types.append(typ)
        await conn.execute(
            "INSERT INTO service_cards (practice_type_id, block, active) VALUES ($1, 'visa', true)",
            typ,
        )
        for key in ("zz_paper", "zz_other"):
            await conn.execute(
                """INSERT INTO service_card_documents
                (practice_type_id, document_type, label, client_text, provider, reuse, source, sort_order)
                VALUES ($1, $2, 'Zz Paper', 'Zz Text', 'client', 'client_file', 'house', 1)""",
                typ,
                key,
            )
    clients = []
    targets = []
    sources = []
    cases = []
    for i in range(3):
        client = await conn.fetchval(
            "INSERT INTO clients (full_name) VALUES ($1) RETURNING id", f"Zz Client {i}"
        )
        clients.append(client)
        case = await conn.fetchval(
            "INSERT INTO practice_cases (title, created_by) VALUES ('Zz Case', 'one@example.test') RETURNING id"
        )
        cases.append(case)
        owner = "two@example.test" if i == 1 else "one@example.test"
        pair = []
        for status in ("verified", "pending"):
            practice = await conn.fetchval(
                "INSERT INTO practices (client_id, practice_type_id, assigned_to) VALUES ($1, $2, $3) RETURNING id",
                client,
                types[1 if i == 2 else 0],
                owner,
            )
            pair.append(practice)
            await conn.execute(
                "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, $3)",
                case,
                practice,
                owner,
            )
            for key in ("zz_paper", "zz_other") if i == 2 else ("zz_paper",):
                await conn.execute(
                    "INSERT INTO practice_required_documents (practice_id, document_type, document_label, status) VALUES ($1, $2, '', $3)",
                    practice,
                    key,
                    status,
                )
        sources.append(pair[0])
        targets.append(pair[1])
    return clients, types, targets, sources, cases


async def inbox(conn, owners=None, limit=50):
    return await reuse_proposals_to_confirm(conn, owners, limit=limit)


def ids(result):
    return [p["practice_id"] for p in result["practices"]]


@pytest.mark.asyncio
@pytest.mark.parametrize("owners", [None, ["one@example.test"], ["two@example.test"], []])
async def test_parity(db_tx, monkeypatch, owners):
    _, _, targets, sources, _ = await world(db_tx, monkeypatch)
    result = await inbox(db_tx, owners)
    listed = {p["practice_id"]: p["proposals"] for p in result["practices"]}
    for practice in targets + sources:
        row = await db_tx.fetchrow("SELECT assigned_to FROM practices WHERE id = $1", practice)
        expected = (await reuse_proposals_for_practice(db_tx, practice, owners))["proposals"]
        if owners is not None and row["assigned_to"] not in owners:
            expected = []
        keys = ("slot_id", "document_type", "from_practice_id", "from_service")
        assert [{k: p[k] for k in keys} for p in listed.get(practice, [])] == [
            {k: p[k] for k in keys} for p in expected
        ]


@pytest.mark.asyncio
async def test_receiving_and_source_scope(db_tx, monkeypatch):
    _, _, targets, sources, _ = await world(db_tx, monkeypatch)
    assert targets[1] not in ids(await inbox(db_tx, ["one@example.test"]))
    assert targets[1] in ids(await inbox(db_tx))
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'two@example.test' WHERE id = $1", sources[0]
    )
    assert targets[0] not in ids(await inbox(db_tx, ["one@example.test"]))
    assert targets[0] in ids(await inbox(db_tx))


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["Completed ", "cancelled"])
async def test_closed(db_tx, monkeypatch, status):
    _, _, targets, _, _ = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE practices SET status = $1 WHERE id = $2", status, targets[2])
    result = await inbox(db_tx)
    assert targets[2] not in ids(result)
    assert result["total_proposals"] == 2


@pytest.mark.asyncio
async def test_card_and_setting(db_tx, monkeypatch):
    _, types, targets, _, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE service_cards SET active = false WHERE practice_type_id = $1", types[1]
    )
    assert (await inbox(db_tx))["total_proposals"] == 2
    await db_tx.execute(
        "UPDATE service_cards SET active = true WHERE practice_type_id = $1", types[1]
    )
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_one")
    assert targets[2] not in ids(await inbox(db_tx))
    assert (await inbox(db_tx))["total_proposals"] == 2
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "*")
    assert (await inbox(db_tx))["total_proposals"] == 4
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "  ")

    class Untouchable:
        def __getattribute__(self, name):
            raise AssertionError(name)

    assert await inbox(Untouchable()) == {"practices": [], "total_proposals": 0}


@pytest.mark.asyncio
async def test_deleted_client(db_tx, monkeypatch):
    clients, _, targets, _, _ = await world(db_tx, monkeypatch)
    await db_tx.execute("UPDATE clients SET deleted_at = now() WHERE id = $1", clients[0])
    assert targets[0] not in ids(await inbox(db_tx))
    assert (await inbox(db_tx))["total_proposals"] == 3


@pytest.mark.asyncio
async def test_declined_source_then_alternative(db_tx, monkeypatch):
    clients, types, targets, sources, cases = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "INSERT INTO practice_document_reuse_decisions (practice_id, document_type, from_practice_id, state, decided_by) VALUES ($1, 'zz_paper', $2, 'declined', 'one@example.test')",
        targets[0],
        sources[0],
    )
    assert targets[0] not in ids(await inbox(db_tx))
    later = await db_tx.fetchval(
        "INSERT INTO practices (client_id, practice_type_id, assigned_to) VALUES ($1, $2, 'one@example.test') RETURNING id",
        clients[0],
        types[0],
    )
    await db_tx.execute(
        "INSERT INTO practice_case_members (case_id, practice_id, added_by) VALUES ($1, $2, 'one@example.test')",
        cases[0],
        later,
    )
    await db_tx.execute(
        "INSERT INTO practice_required_documents (practice_id, document_type, document_label, status) VALUES ($1, 'zz_paper', 'Zz Paper', 'verified')",
        later,
    )
    practice = next(p for p in (await inbox(db_tx))["practices"] if p["practice_id"] == targets[0])
    assert practice["proposals"][0]["from_practice_id"] == later


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status,has_file", [("uploaded", False), ("verified", False), ("pending", True)]
)
async def test_filled_slot(db_tx, monkeypatch, status, has_file):
    clients, _, targets, _, _ = await world(db_tx, monkeypatch)
    doc = await db_tx.fetchval(
        "INSERT INTO documents (client_id) VALUES ($1) RETURNING id", clients[0]
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET status = $1, uploaded_file_id = $2 WHERE practice_id = $3",
        status,
        doc if has_file else None,
        targets[0],
    )
    assert targets[0] not in ids(await inbox(db_tx))
    assert (await inbox(db_tx))["total_proposals"] == 3


@pytest.mark.asyncio
async def test_limit_and_label(db_tx, monkeypatch):
    _, _, targets, _, _ = await world(db_tx, monkeypatch)
    result = await inbox(db_tx, limit=1)
    assert ids(result) == [targets[2]]
    assert result["total_proposals"] == 4
    assert all(p["label"] == p["document_type"] for p in result["practices"][0]["proposals"])


@pytest.mark.asyncio
async def test_the_answer_names_the_receiving_practice_and_its_papers(db_tx, monkeypatch):
    clients, _, targets, sources, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        """UPDATE practice_required_documents SET document_label = 'Zz Paper Label'
           WHERE practice_id = $1 AND document_type = 'zz_other'""",
        targets[2],
    )
    slots = dict(
        await db_tx.fetch(
            "SELECT document_type, id FROM practice_required_documents WHERE practice_id = $1",
            targets[2],
        )
    )
    assert (await inbox(db_tx, limit=1))["practices"] == [
        {
            "practice_id": targets[2],
            "client_id": clients[2],
            "client_name": "Zz Client 2",
            "service": "Zz Service zz_two",
            "proposals": [
                {
                    "slot_id": slots["zz_paper"],
                    "document_type": "zz_paper",
                    "label": "zz_paper",
                    "from_practice_id": sources[2],
                    "from_service": "Zz Service zz_two",
                    "source": "case",
                },
                {
                    "slot_id": slots["zz_other"],
                    "document_type": "zz_other",
                    "label": "Zz Paper Label",
                    "from_practice_id": sources[2],
                    "from_service": "Zz Service zz_two",
                    "source": "case",
                },
            ],
        }
    ]


@pytest.mark.asyncio
async def test_the_receiving_assignee_is_read_as_the_access_check_reads_it(db_tx, monkeypatch):
    _, _, targets, sources, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = ' One@Example.test ' WHERE id = ANY($1::int[])",
        [targets[0], sources[0]],
    )
    assert targets[0] in ids(await inbox(db_tx, ["one@example.test"]))


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["reuse = 'fresh'", "active = false"])
async def test_only_an_active_reusable_card_row_is_proposed(db_tx, monkeypatch, change):
    _, types, targets, _, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        f"""UPDATE service_card_documents SET {change}
            WHERE practice_type_id = $1 AND document_type = 'zz_other'""",
        types[1],
    )
    result = await inbox(db_tx)
    practice = next(p for p in result["practices"] if p["practice_id"] == targets[2])
    assert [p["document_type"] for p in practice["proposals"]] == ["zz_paper"]
    assert result["total_proposals"] == 3


@pytest.mark.asyncio
async def test_a_source_of_another_service_with_a_live_file(db_tx, monkeypatch):
    clients, types, _, sources, cases = await world(db_tx, monkeypatch)
    doc = await db_tx.fetchval(
        """INSERT INTO documents (client_id, practice_id, document_type, file_name, status)
           VALUES ($1, $2, 'zz_paper', 'zz_file.pdf', 'active') RETURNING id""",
        clients[0],
        sources[0],
    )
    await db_tx.execute(
        "UPDATE practice_required_documents SET uploaded_file_id = $1 WHERE practice_id = $2",
        doc,
        sources[0],
    )
    other = await db_tx.fetchval(
        """INSERT INTO practices (client_id, practice_type_id, assigned_to)
           VALUES ($1, $2, 'one@example.test') RETURNING id""",
        clients[0],
        types[1],
    )
    await db_tx.execute(
        """INSERT INTO practice_case_members (case_id, practice_id, added_by)
           VALUES ($1, $2, 'one@example.test')""",
        cases[0],
        other,
    )
    await db_tx.execute(
        """INSERT INTO practice_required_documents (practice_id, document_type, document_label, status)
           VALUES ($1, 'zz_paper', 'Zz Paper', 'pending')""",
        other,
    )
    practice = next(p for p in (await inbox(db_tx))["practices"] if p["practice_id"] == other)
    assert practice["service"] == "Zz Service zz_two"
    keys = ("slot_id", "from_practice_id", "from_service")
    listed = [tuple(p[k] for k in keys) for p in practice["proposals"]]
    expected = (await reuse_proposals_for_practice(db_tx, other, None))["proposals"]
    assert listed == [tuple(p[k] for k in keys) for p in expected]
    assert [(p["from_practice_id"], p["from_service"]) for p in practice["proposals"]] == [
        (sources[0], "Zz Service zz_one")
    ]


@pytest.mark.asyncio
async def test_a_receiving_practice_outside_the_scope_whose_source_is_inside(db_tx, monkeypatch):
    _, _, targets, sources, _ = await world(db_tx, monkeypatch)
    await db_tx.execute(
        "UPDATE practices SET assigned_to = 'one@example.test' WHERE id = $1", sources[1]
    )
    assert targets[1] not in ids(await inbox(db_tx, ["one@example.test"]))
    assert targets[1] not in ids(await inbox(db_tx, ["two@example.test"]))
    assert targets[1] in ids(await inbox(db_tx, ["one@example.test", "two@example.test"]))


@pytest.mark.asyncio
@pytest.mark.parametrize("owners", [None, ["one@example.test"], ["two@example.test"], []])
async def test_parity_with_a_family_member_a_closed_practice_a_deleted_client_and_a_tie(
    db_tx, monkeypatch, owners
):
    clients, types, targets, sources, cases = await world(db_tx, monkeypatch)
    member = await db_tx.fetchval(
        "INSERT INTO client_family_members (client_id, full_name) VALUES ($1, 'Zz Member') RETURNING id",
        clients[0],
    )
    added = {}
    for name, status, family in (
        ("member_pending", "pending", member),
        ("member_verified", "verified", member),
        ("tied", "verified", None),
    ):
        practice = await db_tx.fetchval(
            """INSERT INTO practices (client_id, practice_type_id, family_member_id, assigned_to)
               VALUES ($1, $2, $3, 'one@example.test') RETURNING id""",
            clients[0],
            types[0],
            family,
        )
        await db_tx.execute(
            """INSERT INTO practice_case_members (case_id, practice_id, added_by)
               VALUES ($1, $2, 'one@example.test')""",
            cases[0],
            practice,
        )
        await db_tx.execute(
            """INSERT INTO practice_required_documents (practice_id, document_type, document_label, status)
               VALUES ($1, 'zz_paper', 'Zz Paper', $2)""",
            practice,
            status,
        )
        added[name] = practice
    tie = await db_tx.fetch(
        "SELECT DISTINCT updated_at FROM practice_required_documents WHERE practice_id = ANY($1::int[])",
        [sources[0], added["tied"]],
    )
    assert len(tie) == 1
    await db_tx.execute("UPDATE practices SET status = 'Completed ' WHERE id = $1", targets[2])
    await db_tx.execute("UPDATE clients SET deleted_at = now() WHERE id = $1", clients[1])
    result = await inbox(db_tx, owners)
    listed = {p["practice_id"]: p["proposals"] for p in result["practices"]}
    keys = ("slot_id", "document_type", "from_practice_id", "from_service")
    for practice in targets + sources + list(added.values()):
        row = await db_tx.fetchrow(
            """SELECT p.assigned_to, c.deleted_at FROM practices p
               JOIN clients c ON c.id = p.client_id WHERE p.id = $1""",
            practice,
        )
        expected = (await reuse_proposals_for_practice(db_tx, practice, owners))["proposals"]
        if row["deleted_at"] is not None or (
            owners is not None and row["assigned_to"] not in owners
        ):
            expected = []
        assert [{k: p[k] for k in keys} for p in listed.get(practice, [])] == [
            {k: p[k] for k in keys} for p in expected
        ]
    assert result["total_proposals"] == sum(len(p) for p in listed.values())
    if owners is None:
        assert (await reuse_proposals_for_practice(db_tx, targets[1], None))["proposals"]
        assert targets[1] not in listed
    if owners is None or "one@example.test" in owners:
        assert [p["from_practice_id"] for p in listed[targets[0]]] == [added["tied"]]
        assert [p["from_practice_id"] for p in listed[added["member_pending"]]] == [
            added["member_verified"]
        ]
        assert result["total_proposals"] == 2
    else:
        assert result == {"practices": [], "total_proposals": 0}
