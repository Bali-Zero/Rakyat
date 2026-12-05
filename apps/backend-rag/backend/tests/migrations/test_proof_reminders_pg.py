"""Proof reminders (G2a): migration 402, selection, claim/send/retry, alert API window (real Postgres).

Same private schema as the bonus lock tests; synthetic ids only; email sending is faked (no network).
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from pathlib import Path

import pytest
import pytest_asyncio

from backend.app.services.hr import proof_reminders as pr
from backend.db.migration_base import split_migration_sql
from backend.tests.migrations.test_hr_bonus_payroll_locks import Env, env  # noqa: F401

pytestmark = pytest.mark.integration

FILE_402 = Path(__file__).resolve().parents[2] / "db" / "migrations_v2" / "402_hr_proof_reminders.sql"
NOV = date(2026, 11, 1)
AT = datetime(2026, 11, 30, 10, tzinfo=pr.WITA)
OCT_OPEN = datetime(2026, 10, 15, 10, tzinfo=pr.WITA)
NOV_OPEN = datetime(2026, 11, 10, 10, tzinfo=pr.WITA)
DEC_OPEN = datetime(2026, 12, 1, tzinfo=pr.WITA)


PAID, ZERO, OFF, FORFEIT = "company_pt_pma", "company_dissolving", "company_virtual_office", "company_revision_akta"


@pytest_asyncio.fixture
async def renv(env: Env):  # noqa: F811
    pool = env.pool
    await pool.execute(
        f"""ALTER TABLE documents ADD COLUMN IF NOT EXISTS file_name text;
           ALTER TABLE practices ADD COLUMN IF NOT EXISTS assigned_to text,
               ADD COLUMN IF NOT EXISTS created_at timestamptz DEFAULT now(),
               ADD COLUMN IF NOT EXISTS payment_status text DEFAULT 'paid',
               ADD COLUMN IF NOT EXISTS client_visible boolean DEFAULT true;
           CREATE TABLE clients(id integer PRIMARY KEY, full_name text);
           CREATE TABLE client_family_members(id integer PRIMARY KEY, client_id integer);
           CREATE TABLE practice_status_log(id bigserial PRIMARY KEY, practice_id integer, new_status text,
               changed_at timestamptz DEFAULT now());
           INSERT INTO clients VALUES (1, 'Client One');
           INSERT INTO practice_types(id, code, name) VALUES (1,'{PAID}','Service Paid'),
               (2,'{ZERO}','Service Zero'),(3,'{OFF}','Service Off'),(4,'{FORFEIT}','Service Forfeit');
           INSERT INTO hr_bonus_rates(practice_type_code,is_active,effective_from,amount_idr,forfeit_below_idr) VALUES
               ('{PAID}',true,'2020-01-01',100000,NULL),('{ZERO}',true,'2020-01-01',0,NULL),
               ('{OFF}',false,'2020-01-01',100000,NULL),('{FORFEIT}',true,'2020-01-01',100000,1000000)"""
    )
    await pool.execute(split_migration_sql(FILE_402.read_text())[0])
    yield env


async def _practice(
    pool, assigned="fake.a@example.com", opened=NOV_OPEN, type_id=1, status="on_process", paid="paid", price=None
):
    return await pool.fetchval(
        "INSERT INTO practices(status,assigned_to,created_at,client_id,practice_type_id,payment_status,quoted_price) "
        "VALUES ($1,$2,$3,1,$4,$5,$6) RETURNING id",
        status, assigned, opened, type_id, paid, price,
    )  # fmt: skip


async def _ids(pool, **kw) -> list[int]:
    async with pool.acquire() as conn:
        return [r["id"] for r in await pr.reminder_practices(conn, NOV, AT.date(), **kw) if r["employee_id"]]


@pytest.fixture
def mail(monkeypatch):
    """Records every provider call (kwargs); `mail.fail` is an exception to raise, or None."""
    from backend.app.services import internal_email

    class Calls(list):
        fail = {"exc": None}

    sent = Calls()
    sent_fail = sent.fail

    async def fake(**kw):
        sent.append(kw)
        if sent_fail["exc"]:
            raise sent_fail["exc"]
        return True

    monkeypatch.setattr(internal_email, "send_internal_email", fake)
    return sent


@pytest.mark.asyncio
async def test_migration_402_applies_twice_and_rolls_back(renv: Env) -> None:
    forward, rollback = split_migration_sql(FILE_402.read_text())
    await renv.pool.execute(forward)  # idempotent
    assert await renv.pool.fetchval("SELECT to_regclass('hr_proof_reminders')") is not None
    await renv.pool.execute(rollback)
    assert await renv.pool.fetchval("SELECT to_regclass('hr_proof_reminders')") is None
    await renv.pool.execute(forward)
    assert await renv.pool.fetchval("SELECT to_regclass('hr_proof_reminders')") is not None


@pytest.mark.asyncio
async def test_selection_guilt_and_innocence(renv: Env) -> None:
    p = renv.pool
    ok = await _practice(p)
    await _practice(p, status="sending_invoice")  # not on_process
    await _practice(p, paid="unpaid")  # the upload gate refuses an unpaid practice
    in_progress = await _practice(p, status="in_progress")  # normalizes to on_process
    await _practice(p, opened=DEC_OPEN)  # created on the 1st of M+1: not November's
    received = await _practice(p)
    await p.execute(
        "INSERT INTO hr_delivery_bonus_events(practice_id,service_code,event_kind,earned_at,awarded_at) "
        f"VALUES ($1,'{PAID}','service_delivered',now(),now())", received,
    )  # fmt: skip
    booked = await _practice(p, status="completed")
    await p.execute(
        "INSERT INTO hr_bonus_ledger(practice_id,employee_id,practice_type_code,amount_idr,awarded_at,status)"
        f" VALUES ($1,(SELECT min(id) FROM hr_employees),'{PAID}',1,now(),'pending')", booked,
    )  # fmt: skip
    await _practice(p, type_id=2)  # rate 0
    await _practice(p, type_id=3)  # inactive rate
    await _practice(p, type_id=4, price=500_000)  # forfeit-bound: paid below the price
    forfeit_ok = await _practice(p, type_id=4, price=2_000_000)
    await _practice(p, assigned="nobody@example.com")  # unresolved assignee
    await _practice(p, assigned=None)
    late = await _practice(p, opened=datetime(2026, 11, 30, 23, 59, 59, tzinfo=pr.WITA))  # inside
    other = await _practice(p, assigned="fake.b@example.com", opened=OCT_OPEN)
    held = await _practice(p)  # a proof is already held: the sweep completes it
    await p.execute("INSERT INTO documents(id,practice_id,client_id,file_id) VALUES (900,$1,1,'f')", held)
    await p.execute(
        f"INSERT INTO practice_delivery_slots(practice_id,service_code,slot_key,document_id,updated_by) "
        f"VALUES ($1,'{PAID}','document_1',900,'t')", held,
    )  # fmt: skip
    legacy = await _practice(p, status="completed", paid="unpaid")  # legacy cohort: completed in November
    await p.execute(
        "INSERT INTO practice_status_log(practice_id,new_status,changed_at) VALUES ($1,'completed',$2)",
        legacy, datetime(2026, 11, 20, tzinfo=pr.WITA),
    )  # fmt: skip
    await _practice(p, status="completed")  # completed with no log row: not in the cohort
    expected = [ok, in_progress, forfeit_ok, late, other, legacy]
    assert await _ids(p) == sorted(expected)
    emp_a = await p.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-a'")
    assert other not in await _ids(p, employee_id=emp_a)
    async with p.acquire() as conn:
        rows = await pr.reminder_practices(conn, NOV, AT.date())
    assert sum(1 for r in rows if r["employee_id"] is None) == 2  # skipped, counted


@pytest.mark.asyncio
async def test_one_email_per_person_with_every_link_then_idempotent(renv: Env, mail) -> None:
    a1, a2 = await _practice(renv.pool), await _practice(renv.pool, opened=OCT_OPEN)
    b1 = await _practice(renv.pool, assigned="fake.b@example.com")
    assert await pr.send_due_reminders(renv.pool, AT) == {"sent": 2, "failed": 0, "skipped": 0}
    assert sorted(m["to"] for m in mail) == ["fake.a@example.com", "fake.b@example.com"]
    body_a = next(m["body"] for m in mail if m["to"] == "fake.a@example.com")
    assert all(f"/process/{i}" in body_a for i in (a1, a2)) and f"/process/{b1}" not in body_a
    emps = {r["team_member_id"]: r["id"] for r in await renv.pool.fetch("SELECT id, team_member_id FROM hr_employees")}
    assert {m["idempotency_key"] for m in mail} == {
        pr.idempotency_key(NOV, emps[t], "first") for t in ("tm-a", "tm-b")
    }
    assert await pr.send_due_reminders(renv.pool, AT) == {"sent": 0, "failed": 0, "skipped": 0}
    assert len(mail) == 2
    # the last reminder is a separate row, on the 4th
    last = datetime(2026, 12, 4, 9, tzinfo=pr.WITA)
    assert (await pr.send_due_reminders(renv.pool, last))["sent"] == 2
    assert await renv.pool.fetchval("SELECT count(*) FROM hr_proof_reminders WHERE status='sent'") == 4


@pytest.mark.asyncio
async def test_two_concurrent_ticks_make_one_claim_and_one_send(renv: Env, mail, monkeypatch) -> None:
    await _practice(renv.pool)
    inside, gate = asyncio.Event(), asyncio.Event()
    from backend.app.services import internal_email

    original = internal_email.send_internal_email

    async def slow(**kw):
        inside.set()
        await asyncio.wait_for(gate.wait(), 20)
        return await original(**kw)

    monkeypatch.setattr(internal_email, "send_internal_email", slow)
    first = asyncio.create_task(pr.send_due_reminders(renv.pool, AT))
    try:
        await asyncio.wait_for(inside.wait(), 20)  # the first tick is inside the sender, lock held
        second = await asyncio.wait_for(pr.send_due_reminders(renv.pool, AT), 20)
    finally:
        gate.set()
    assert second["sent"] == 0 and (await asyncio.wait_for(first, 20))["sent"] == 1
    assert len(mail) == 1
    assert await renv.pool.fetchval("SELECT count(*) FROM hr_proof_reminders") == 1


@pytest.mark.asyncio
async def test_the_claim_alone_prevents_a_double_send_without_the_lock(renv: Env, mail) -> None:
    await _practice(renv.pool)
    emp = await renv.pool.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-a'")
    ids = [1]
    claims = await asyncio.gather(*(renv.pool.fetchrow(pr._NEW, NOV, emp, "first", ids) for _ in range(5)))
    assert sum(c is not None for c in claims) == 1


@pytest.mark.asyncio
async def test_an_uncertain_send_is_never_resent(renv: Env, mail) -> None:
    from backend.app.services.internal_email import EmailDeliveryUncertain

    await _practice(renv.pool)
    mail.fail["exc"] = EmailDeliveryUncertain("lost")
    await pr.send_due_reminders(renv.pool, AT)
    mail.fail["exc"] = None
    for _ in range(3):
        await pr.send_due_reminders(renv.pool, AT)
    assert len(mail) == 1
    assert await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "uncertain"


@pytest.mark.asyncio
async def test_a_rejected_send_is_retried_with_the_same_key_up_to_three_then_gave_up(
    renv: Env, mail
) -> None:
    from backend.app.services.internal_email import EmailProviderRejected

    await _practice(renv.pool)
    mail.fail["exc"] = EmailProviderRejected("no")
    for _ in range(5):
        await pr.send_due_reminders(renv.pool, AT)
    assert len(mail) == 3 and len({m["idempotency_key"] for m in mail}) == 1
    row = await renv.pool.fetchrow("SELECT status, attempts FROM hr_proof_reminders")
    assert (row["status"], row["attempts"]) == ("gave_up", 3)


@pytest.mark.asyncio
async def test_a_rejected_send_then_a_good_one_is_sent_with_the_same_key(renv: Env, mail) -> None:
    from backend.app.services.internal_email import EmailProviderRejected

    await _practice(renv.pool)
    mail.fail["exc"] = EmailProviderRejected("no")
    await pr.send_due_reminders(renv.pool, AT)
    assert await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "rejected"
    mail.fail["exc"] = None
    assert (await pr.send_due_reminders(renv.pool, AT))["sent"] == 1
    assert len(mail) == 2 and mail[0]["idempotency_key"] == mail[1]["idempotency_key"]
    assert tuple(await renv.pool.fetchrow("SELECT status, attempts FROM hr_proof_reminders")) == ("sent", 2)


@pytest.mark.asyncio
async def test_a_stale_claim_becomes_uncertain_and_is_not_resent(renv: Env, mail) -> None:
    pid = await _practice(renv.pool)
    emp = await renv.pool.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-a'")
    await renv.pool.execute(
        "INSERT INTO hr_proof_reminders(bonus_month,employee_id,kind,practice_ids) VALUES ($1,$2,'first',$3)",
        NOV, emp, [pid],
    )  # fmt: skip
    assert (await pr.send_due_reminders(renv.pool, AT))["sent"] == 0 and not mail  # fresh claim untouched
    assert await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "claimed"
    await renv.pool.execute("UPDATE hr_proof_reminders SET claimed_at = now() - interval '31 minutes'")
    for _ in range(2):
        assert (await pr.send_due_reminders(renv.pool, AT))["sent"] == 0
    assert not mail and await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "uncertain"


@pytest.mark.asyncio
async def test_a_stale_claim_after_the_window_is_still_reported(renv: Env, mail, caplog) -> None:
    """A `last` claim left at 23:50 on the 5th by a dead process is reported on the 6th, outside any window."""
    pid = await _practice(renv.pool)
    emp = await renv.pool.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-a'")
    row = await renv.pool.fetchval(
        "INSERT INTO hr_proof_reminders(bonus_month,employee_id,kind,practice_ids,claimed_at)"
        " VALUES ($1,$2,'last',$3, now() - interval '40 minutes') RETURNING id",
        NOV, emp, [pid],
    )  # fmt: skip
    after = datetime(2026, 12, 6, 0, 30, tzinfo=pr.WITA)
    assert pr.due_reminder(after) is None
    with caplog.at_level("ERROR"):
        assert (await pr.send_due_reminders(renv.pool, after))["sent"] == 0
    assert not mail and await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "uncertain"
    assert any(f"proof reminder {row}:" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_a_retry_whose_practices_are_gone_is_skipped_empty(renv: Env, mail) -> None:
    from backend.app.services.internal_email import EmailProviderRejected

    pid = await _practice(renv.pool)
    mail.fail["exc"] = EmailProviderRejected("no")
    await pr.send_due_reminders(renv.pool, AT)
    await renv.pool.execute("UPDATE practices SET status='sending_invoice' WHERE id=$1", pid)
    mail.fail["exc"] = None
    await pr.send_due_reminders(renv.pool, AT)
    assert len(mail) == 1
    assert await renv.pool.fetchval("SELECT status FROM hr_proof_reminders") == "skipped_empty"


@pytest.mark.asyncio
async def test_alert_window_edges_and_created_cutoff(renv: Env, monkeypatch) -> None:
    ok = await _practice(renv.pool)
    dec = await _practice(renv.pool, opened=DEC_OPEN)
    emp = await renv.pool.fetchval("SELECT id FROM hr_employees WHERE team_member_id='tm-a'")

    async def alert(iso):
        monkeypatch.setattr(pr, "now_wita", lambda: datetime.fromisoformat(iso).replace(tzinfo=pr.WITA))
        async with renv.pool.acquire() as conn:
            return await pr.proof_reminder_alert(conn, emp)

    inside = await alert("2026-11-30T00:00:00")
    assert inside["bonus_month"] == "2026-11-01" and inside["proofs_until"] == "2026-12-05"
    assert inside["practices"] == [{"id": ok, "client": "Client One", "service": "Service Paid"}]
    assert (await alert("2026-11-29T23:59:59"))["practices"] == []
    assert (await alert("2026-12-05T23:59:59"))["practices"][0]["id"] == ok
    # days 1-5 of M+1: the practice created on the 1st is excluded (it is December's)
    assert dec not in [x["id"] for x in (await alert("2026-12-02T12:00:00"))["practices"]]
    out = await alert("2026-12-06T00:00:00")
    assert out == {"bonus_month": None, "proofs_until": None, "practices": []}


@pytest.mark.asyncio
async def test_a_practice_a_manual_bonus_already_paid_is_not_reminded(renv: Env) -> None:
    pool = renv.pool
    pid = await _practice(pool)
    assert pid in await _ids(pool)
    paid_by = await pool.fetchval(
        "INSERT INTO hr_bonus_ledger (employee_id, practice_type_code, amount_idr, status, awarded_at, source,"
        " reason) VALUES (2, 'manual', 100000, 'paid', '2026-10-15 04:00+00', 'manual', 'why') RETURNING id"
    )
    await pool.execute(
        "INSERT INTO hr_practice_bonus_settlements (practice_id, bonus_id, reason) VALUES ($1, $2, 'paid')",
        pid,
        paid_by,
    )
    assert pid not in await _ids(pool)
