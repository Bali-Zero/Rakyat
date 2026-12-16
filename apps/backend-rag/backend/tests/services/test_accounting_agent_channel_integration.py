"""Real-PostgreSQL tests of the agent channel read. Fixtures are those of the reconcile tests.

All names, emails and amounts are invented.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from backend.services.accounting import agent_channel_service
from backend.services.accounting.agent_channel_service import load_agent_channel
from backend.tests.services.test_accounting_lights_actions_integration import (
    _bank,
    db,  # noqa: F401  (pytest fixture)
)

WITA = ZoneInfo("Asia/Makassar")
TEAM = frozenset({"team-a@example.test", "team-b@example.test"})
DEC = date(2026, 12, 1)


async def _prepare(conn) -> None:
    await conn.execute(
        "ALTER TABLE clients ADD COLUMN IF NOT EXISTS created_by VARCHAR;"
        " ALTER TABLE clients ADD COLUMN IF NOT EXISTS assigned_to VARCHAR"
    )


async def _client(conn, name, created_by=None, assigned_to=None) -> int:
    return await conn.fetchval(
        "INSERT INTO clients (full_name, created_by, assigned_to) VALUES ($1, $2, $3) RETURNING id",
        name,
        created_by,
        assigned_to,
    )


async def _invoice(conn, client_id, number, amount, *, issued, paid=0, paid_date=None) -> int:
    pid = await conn.fetchval(
        "INSERT INTO practices (client_id) VALUES ($1) RETURNING id", client_id
    )
    return await conn.fetchval(
        "INSERT INTO invoices (practice_id, invoice_number, amount_idr, paid_amount_idr,"
        " generated_at, paid_date) VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
        pid,
        number,
        amount,
        paid,
        issued,
        paid_date,
    )


def _at(y, m, d, h=12) -> datetime:
    return datetime(y, m, d, h, tzinfo=WITA)


async def _aside(conn, amount, txn_date, status="set_aside", direction="credit") -> None:
    txid = await _bank(conn, status=status, direction=direction, amount=amount)
    await conn.execute("UPDATE bank_transactions SET txn_date = $2 WHERE id = $1", txid, txn_date)


async def _seed(conn) -> dict[str, int]:
    await _prepare(conn)
    by_creator = await _client(conn, "Client A", created_by="team-a@example.test")
    by_assignee = await _client(conn, "Client B", assigned_to="team-b@example.test")
    upper = await _client(conn, "Client C", created_by="TEAM-A@Example.Test")
    nobody = await _client(conn, "Client D")
    outsider = await _client(
        conn, "Client E", created_by="other@example.test", assigned_to="x@example.test"
    )
    ids = {
        "paid": await _invoice(
            conn,
            by_creator,
            "INV-1",
            1000,
            issued=_at(2026, 12, 2),
            paid=1000,
            paid_date=_at(2026, 12, 5),
        ),
        "partial": await _invoice(
            conn, by_assignee, "INV-2", 2000, issued=_at(2026, 12, 10), paid=500
        ),
        "unpaid": await _invoice(conn, upper, "INV-3", 3000, issued=_at(2026, 12, 10)),
        "paid_in_dec_issued_nov": await _invoice(
            conn,
            by_creator,
            "INV-4",
            4000,
            issued=_at(2026, 11, 20),
            paid=4000,
            paid_date=_at(2026, 12, 3),
        ),
        "nov_only": await _invoice(
            conn,
            by_creator,
            "INV-5",
            5000,
            issued=_at(2026, 11, 15),
            paid=5000,
            paid_date=_at(2026, 11, 16),
        ),
        "nobody": await _invoice(conn, nobody, "INV-6", 6000, issued=_at(2026, 12, 4)),
        "outsider": await _invoice(conn, outsider, "INV-7", 7000, issued=_at(2026, 12, 4)),
        # 00:30 WITA on 1 Dec is still 30 Nov in UTC: the business date decides
        "edge_wita": await _invoice(conn, by_creator, "INV-8", 800, issued=_at(2026, 12, 1, 0)),
    }
    await _aside(conn, 100, date(2026, 12, 3))
    await _aside(conn, 200, date(2026, 12, 20))
    await _aside(conn, 300, date(2026, 11, 20))
    await _aside(conn, 400, date(2026, 12, 3), status="ignored")
    await _aside(conn, 500, date(2026, 12, 3), direction="debit")
    return ids


async def test_month_window_statuses_ordering_and_the_outside_client_never_appears(db) -> None:
    conn, _ = db
    ids = await _seed(conn)

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    assert res["clients_count"] == 3
    got = [i["invoice_id"] for i in res["invoices"]]
    assert got == [
        ids["unpaid"],
        ids["partial"],
        ids["paid"],
        ids["edge_wita"],
        ids["paid_in_dec_issued_nov"],
    ]
    assert ids["nobody"] not in got and ids["outsider"] not in got and ids["nov_only"] not in got
    by_id = {i["invoice_id"]: i for i in res["invoices"]}
    assert by_id[ids["paid"]]["status"] == "paid"
    assert by_id[ids["paid"]]["paid_date"] == "2026-12-05"
    assert by_id[ids["paid"]]["issued_on"] == "2026-12-02"
    assert by_id[ids["paid"]]["client_name"] == "Client A"
    assert by_id[ids["partial"]]["status"] == "partial"
    assert by_id[ids["unpaid"]]["status"] == "unpaid"
    assert by_id[ids["unpaid"]]["paid_date"] is None
    assert by_id[ids["edge_wita"]]["issued_on"] == "2026-12-01"
    assert res["totals"] == {
        "invoiced_idr": 1000 + 2000 + 3000 + 4000 + 800,
        "paid_idr": 1000 + 500 + 4000,
        "set_aside_count": 2,
        "set_aside_idr": 300,
    }


async def test_an_invoice_settled_on_less_reads_paid_and_a_part_payment_does_not(db) -> None:
    conn, _ = db
    await _prepare(conn)
    client = await _client(conn, "Client A", created_by="team-a@example.test")
    settled = await _invoice(conn, client, "INV-1", 1000, issued=_at(2026, 12, 2), paid=930)
    part = await _invoice(conn, client, "INV-2", 1000, issued=_at(2026, 12, 3), paid=930)
    await conn.execute(
        "UPDATE practices SET payment_status = 'paid' WHERE id ="
        " (SELECT practice_id FROM invoices WHERE id = $1)",
        settled,
    )
    await conn.execute(
        "UPDATE practices SET payment_status = 'partial' WHERE id ="
        " (SELECT practice_id FROM invoices WHERE id = $1)",
        part,
    )

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    by_id = {i["invoice_id"]: i for i in res["invoices"]}
    assert by_id[settled]["status"] == "paid"
    assert by_id[settled]["paid_amount_idr"] == 930  # what was received stays visible
    assert by_id[part]["status"] == "partial"


async def test_ordering_is_issue_date_then_id_descending(db) -> None:
    conn, _ = db
    await _prepare(conn)
    c = await _client(conn, "Client A", created_by="team-a@example.test")
    first = await _invoice(conn, c, "INV-1", 10, issued=_at(2026, 12, 2))
    second = await _invoice(conn, c, "INV-2", 10, issued=_at(2026, 12, 2))
    older = await _invoice(conn, c, "INV-3", 10, issued=_at(2026, 12, 1))
    newer = await _invoice(conn, c, "INV-4", 10, issued=_at(2026, 12, 9))

    res = await load_agent_channel(conn, team=TEAM, month=None)

    assert [i["invoice_id"] for i in res["invoices"]] == [newer, second, first, older]


async def test_without_a_month_every_date_counts(db) -> None:
    conn, _ = db
    ids = await _seed(conn)

    res = await load_agent_channel(conn, team=TEAM, month=None)

    got = {i["invoice_id"] for i in res["invoices"]}
    assert ids["nov_only"] in got and ids["nobody"] not in got and ids["outsider"] not in got
    assert len(got) == 6
    assert res["totals"]["set_aside_count"] == 3
    assert res["totals"]["set_aside_idr"] == 600


async def test_a_client_in_both_columns_counts_once(db) -> None:
    conn, _ = db
    await _prepare(conn)
    c = await _client(
        conn, "Client A", created_by="team-a@example.test", assigned_to="team-b@example.test"
    )
    await _invoice(conn, c, "INV-1", 10, issued=_at(2026, 12, 2))

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    assert res["clients_count"] == 1 and len(res["invoices"]) == 1


async def test_an_empty_channel_reads_as_zeroes(db) -> None:
    conn, _ = db
    await _prepare(conn)

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    assert res == {
        "clients_count": 0,
        "invoices_count": 0,
        "invoices": [],
        "truncated": False,
        "totals": {"invoiced_idr": 0, "paid_idr": 0, "set_aside_count": 0, "set_aside_idr": 0},
    }


async def test_the_read_writes_nothing(db) -> None:
    conn, _ = db
    await _seed(conn)
    await conn.execute(
        "CREATE FUNCTION forbid_write() RETURNS trigger LANGUAGE plpgsql AS"
        " $$ BEGIN RAISE EXCEPTION 'written'; END $$"
    )
    for t in ("clients", "practices", "invoices", "bank_transactions"):
        await conn.execute(
            f"CREATE TRIGGER no_write_{t} BEFORE INSERT OR UPDATE OR DELETE ON {t}"
            " FOR EACH STATEMENT EXECUTE FUNCTION forbid_write()"
        )
    await load_agent_channel(conn, team=TEAM, month=DEC)


async def test_a_payment_kept_only_on_the_practice_reads_paid(db) -> None:
    conn, _ = db
    await _prepare(conn)
    c = await _client(conn, "Client A", created_by="team-a@example.test")
    legacy = await _invoice(conn, c, "INV-1", 1000, issued=_at(2026, 12, 2))
    await conn.execute("UPDATE invoices SET paid_amount_idr = NULL WHERE id = $1", legacy)
    await conn.execute(
        "UPDATE practices SET paid_amount = 1000, payment_status = 'paid' WHERE id ="
        " (SELECT practice_id FROM invoices WHERE id = $1)",
        legacy,
    )

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    row = res["invoices"][0]
    assert row["status"] == "paid" and row["paid_amount_idr"] == 1000
    assert res["totals"]["paid_idr"] == 1000


async def test_a_non_finite_stored_amount_reads_zero_and_does_not_crash(db) -> None:
    conn, _ = db
    await _prepare(conn)
    c = await _client(conn, "Client A", created_by="team-a@example.test")
    bad = await _invoice(conn, c, "INV-1", 1000, issued=_at(2026, 12, 2))
    good = await _invoice(conn, c, "INV-2", 2000, issued=_at(2026, 12, 3), paid=2000)
    await conn.execute("ALTER TABLE invoices ALTER COLUMN amount_idr TYPE NUMERIC")
    await conn.execute("ALTER TABLE invoices ALTER COLUMN paid_amount_idr TYPE NUMERIC")
    await conn.execute("UPDATE invoices SET amount_idr = 'NaN'::numeric WHERE id = $1", bad)
    await conn.execute(
        "UPDATE invoices SET paid_amount_idr = 'Infinity'::numeric WHERE id = $1", good
    )

    res = await load_agent_channel(conn, team=TEAM, month=DEC)

    by_id = {i["invoice_id"]: i for i in res["invoices"]}
    assert by_id[bad]["amount_idr"] == 0 and by_id[bad]["status"] == "unpaid"
    assert by_id[good]["paid_amount_idr"] == 0 and by_id[good]["amount_idr"] == 2000
    assert res["totals"]["invoiced_idr"] == 2000


async def test_reaching_the_cap_marks_the_answer_truncated(db, monkeypatch) -> None:
    conn, _ = db
    await _prepare(conn)
    c = await _client(conn, "Client A", created_by="team-a@example.test")
    for n in range(3):
        await _invoice(conn, c, f"INV-{n}", 10, issued=_at(2026, 12, 2 + n))
    monkeypatch.setattr(agent_channel_service, "CAP", 2)

    capped = await load_agent_channel(conn, team=TEAM, month=DEC)
    monkeypatch.setattr(agent_channel_service, "CAP", 3)
    exact = await load_agent_channel(conn, team=TEAM, month=DEC)

    assert len(capped["invoices"]) == 2 and capped["truncated"] is True
    # the totals and the count cover every invoice of the window, also the one the cap cut
    assert capped["invoices_count"] == 3
    assert capped["totals"]["invoiced_idr"] == 30
    assert len(exact["invoices"]) == 3 and exact["truncated"] is False
    assert exact["invoices_count"] == 3
