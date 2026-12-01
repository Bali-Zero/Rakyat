"""A tax delivery slot holds several files; a bonus or permit slot still holds one.

Real PostgreSQL through the delivery suite's fixture (TEST_DATABASE_URL only).
"""

import pytest
import pytest_asyncio
from fastapi import BackgroundTasks, HTTPException

from backend.services.crm import practice_delivery as service
from backend.services.crm.delivery_progress import documents_pending
from backend.services.portal.portal_service import PortalService
from backend.tests.db.test_kita_document_delivery_pg import STAFF, final_file, pool  # noqa: F401

RECEIPT = "document_2"  # "[Filing name] receipt · per filing due for this month"
PID = 9


@pytest_asyncio.fixture
async def tax(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO practice_types VALUES(3,'tax_monthly_bundled_0_50','Monthly Tax Report','tax');
            INSERT INTO practices VALUES(9,31,null,'consultant@example.test',true,'on_process','paid',3,null,now());
        """)
    return pool


async def put(pool, name, key=RECEIPT, pid=PID):  # noqa: F811
    return await service.upload(pool, pid, key, STAFF, final_file(name), BackgroundTasks())


def slot(view, key=RECEIPT):
    return next(s for s in view["slots"] if s["key"] == key)


def names(view, key=RECEIPT):
    return [d["file_name"] for d in slot(view, key)["documents"]]


async def portal(pool, pid=PID):  # noqa: F811
    async with pool.acquire() as conn:
        return [d["file_name"] for d in (await service.portal_files(conn, pid, 31))["documents"]]


async def visible(pool):  # noqa: F811
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT file_name, client_visible FROM documents WHERE practice_id=$1 ORDER BY id", PID
        )
        return {r["file_name"]: r["client_visible"] for r in rows}


async def remove(pool, document_id, key=RECEIPT, pid=PID, user=STAFF):  # noqa: F811
    return await service.remove(pool, pid, key, user, document_id)


@pytest.mark.asyncio
async def test_a_second_file_is_added_and_the_first_stays_visible(tax):
    first = await put(tax, "receipt-a")
    # The first proof completes a tax practice, so the second file arrives on a completed one.
    assert first["status"] == "completed" and slot(first)["can_add"]
    second = await put(tax, "receipt-b")
    assert names(second) == ["receipt-a.pdf", "receipt-b.pdf"]
    assert slot(second)["document_id"] == slot(first)["document_id"]
    assert await visible(tax) == {"receipt-a.pdf": True, "receipt-b.pdf": True}
    assert await portal(tax) == ["receipt-a.pdf", "receipt-b.pdf"]
    third = await put(tax, "receipt-c")
    assert len(names(third)) == 3


@pytest.mark.asyncio
async def test_adding_a_file_records_no_second_completion_bonus_or_notice(tax):
    await put(tax, "receipt-a")
    tasks = BackgroundTasks()
    async with tax.acquire() as conn:
        before = await conn.fetchrow("SELECT * FROM practice_delivery_completions")
        events = await conn.fetchval("SELECT count(*) FROM hr_delivery_bonus_events")
    await service.upload(tax, PID, RECEIPT, STAFF, final_file("receipt-b"), tasks)
    async with tax.acquire() as conn:
        assert await conn.fetchrow("SELECT * FROM practice_delivery_completions") == before
        assert await conn.fetchval("SELECT count(*) FROM hr_delivery_bonus_events") == events
        assert await conn.fetchval("SELECT count(*) FROM timeline_events") == 1
    assert not tasks.tasks


@pytest.mark.asyncio
@pytest.mark.parametrize("which", [0, 1])
async def test_removing_one_of_two_files_keeps_the_slot_filled(tax, which):
    await put(tax, "receipt-a")
    both = await put(tax, "receipt-b")
    gone = slot(both)["documents"][which]
    view = await remove(tax, gone["document_id"])
    kept = ["receipt-a.pdf", "receipt-b.pdf"]
    kept.remove(gone["file_name"])
    assert names(view) == kept and slot(view)["document_id"] and view["status"] == "completed"
    assert not slot(view)["can_repair"]
    assert await portal(tax) == kept
    async with tax.acquire() as conn:  # soft: the document row survives, hidden
        assert await conn.fetchval("SELECT count(*) FROM documents") == 2
        assert (await documents_pending(conn, PID)).accessible_any
    assert (await visible(tax))[gone["file_name"]] is False
    with pytest.raises(HTTPException) as again:
        await remove(tax, gone["document_id"])
    assert again.value.status_code == 404


@pytest.mark.asyncio
async def test_removing_the_last_file_empties_the_slot_and_it_takes_a_file_again(tax):
    first = await put(tax, "receipt-a")
    emptied = await remove(tax, slot(first)["document_id"])
    assert names(emptied) == [] and slot(emptied)["document_id"] is None
    assert slot(emptied)["can_repair"] and not slot(emptied)["can_add"]
    assert await portal(tax) == []
    again = await put(tax, "receipt-a")  # the very same bytes: the fingerprint is the slot's own
    assert names(again) == ["receipt-a.pdf"] and await portal(tax) == ["receipt-a.pdf"]


@pytest.mark.asyncio
async def test_an_archived_first_file_leaves_the_slot_filled_by_the_second(tax):
    first = await put(tax, "receipt-a")
    await put(tax, "receipt-b")
    async with tax.acquire() as conn:
        await conn.execute(
            "UPDATE documents SET is_archived=true WHERE id=$1", slot(first)["document_id"]
        )
        view = await service.state(conn, await service.practice(conn, PID, STAFF), STAFF)
        assert names(view) == ["receipt-b.pdf"] and slot(view)["document_id"]
        assert service.proof_kind(view) == "service_delivered"
        rows = await documents_pending(conn, PID)
        assert rows.accessible_any
    third = await put(tax, "receipt-c")
    assert names(third) == ["receipt-b.pdf", "receipt-c.pdf"]


@pytest.mark.asyncio
async def test_every_file_is_published_and_counted_when_an_open_practice_completes(tax):
    await put(tax, "receipt-a")
    await put(tax, "receipt-b")
    async with tax.acquire() as conn:  # the state an older machine left: saved, hidden, open
        await conn.execute("DELETE FROM practice_delivery_completions")
        await conn.execute("UPDATE practices SET status='on_process' WHERE id=$1", PID)
        await conn.execute("UPDATE documents SET client_visible=false")
    await service.complete(tax, PID, STAFF, BackgroundTasks())
    assert await visible(tax) == {"receipt-a.pdf": True, "receipt-b.pdf": True}


@pytest.mark.asyncio
async def test_a_hidden_extra_file_means_the_client_does_not_see_everything(tax):
    await put(tax, "receipt-a")
    both = await put(tax, "receipt-b")
    async with tax.acquire() as conn:
        for key in ("document_1", "document_3", "document_4", "document_5", "document_6"):
            await conn.execute(
                """INSERT INTO practice_delivery_slots(practice_id,service_code,slot_key,waiver_reason,updated_by)
                   VALUES($1,'tax_monthly_bundled_0_50',$2,'Not due','staff')""",
                PID,
                key,
            )
        assert (await documents_pending(conn, PID)).wording == "full"
        await conn.execute(
            "UPDATE documents SET client_visible=false WHERE id=$1",
            slot(both)["documents"][1]["document_id"],
        )
        assert (await documents_pending(conn, PID)).wording == "partial"


@pytest.mark.asyncio
async def test_a_file_already_in_the_slot_is_a_replay_and_one_of_another_slot_is_refused(tax):
    await put(tax, "receipt-a")
    both = await put(tax, "receipt-b")
    for name in ("receipt-a", "receipt-b"):
        assert names(await put(tax, name)) == names(both)
    with pytest.raises(HTTPException, match="another output"):
        await put(tax, "receipt-b", key="document_1")
    async with tax.acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM documents") == 2


@pytest.mark.asyncio
async def test_adding_does_not_republish_a_file_the_team_hid(tax):
    first = await put(tax, "receipt-a")
    async with tax.acquire() as conn:
        await conn.execute(
            "UPDATE documents SET client_visible=false WHERE id=$1", slot(first)["document_id"]
        )
    await put(tax, "receipt-b")
    assert await visible(tax) == {"receipt-a.pdf": False, "receipt-b.pdf": True}


@pytest.mark.asyncio
async def test_the_client_cannot_delete_an_added_file(tax):
    await put(tax, "receipt-a")
    both = await put(tax, "receipt-b")
    for document in slot(both)["documents"]:
        with pytest.raises(HTTPException) as refused:
            await PortalService(tax).soft_delete_document(
                31,
                document["document_id"],
                current_user={"client_id": 31, "email": "client@example.test"},
            )
        assert refused.value.status_code == 409


@pytest.mark.asyncio
async def test_removing_a_company_file_hides_its_company_copy_only(tax):
    async with tax.acquire() as conn:
        await conn.execute(
            "INSERT INTO companies VALUES(81); INSERT INTO client_company_links VALUES(81,31)"
        )
    for name in ("receipt-a", "receipt-b"):
        view = await service.upload(
            tax,
            PID,
            RECEIPT,
            STAFF,
            final_file(name).model_copy(update={"company_id": 81}),
            BackgroundTasks(),
        )
    view = await remove(tax, slot(view)["documents"][0]["document_id"])
    assert names(view) == ["receipt-b.pdf"]
    async with tax.acquire() as conn:
        shown = await conn.fetch("SELECT client_visible FROM company_documents ORDER BY id")
        assert [r["client_visible"] for r in shown] == [False, True]
        base = await conn.fetchrow(
            "SELECT company_id, company_document_id FROM practice_delivery_slots WHERE practice_id=$1 AND slot_key=$2",
            PID,
            RECEIPT,
        )
        assert base["company_id"] == 81 and base["company_document_id"]


@pytest.mark.asyncio
async def test_only_the_manager_removes_a_file_and_only_from_its_own_slot(tax):
    first = await put(tax, "receipt-a")
    document_id = slot(first)["document_id"]
    other = {"email": "other@example.test", "role": "consultant"}
    for kwargs in ({"user": other}, {"key": "document_1"}):
        with pytest.raises(HTTPException) as refused:
            await remove(tax, document_id, **kwargs)
        assert refused.value.status_code == 404
    async with tax.acquire() as conn:
        await conn.execute("UPDATE practices SET status='cancelled' WHERE id=$1", PID)
    with pytest.raises(HTTPException) as closed:
        await remove(tax, document_id)
    assert closed.value.status_code == 409
    assert await visible(tax) == {"receipt-a.pdf": True}


# ── bonus and permit slots keep their old behaviour ─────────────────────────────


@pytest.mark.asyncio
async def test_a_bonus_slot_still_replaces_its_file(pool):  # noqa: F811
    async with pool.acquire() as conn:
        await conn.execute("INSERT INTO practices VALUES(10,31,null,'consultant@example.test',true,"
                           "'on_process','paid',1,null,now())")  # fmt: skip
    first = await put(pool, "electronic-visa", key="electronic_visa", pid=10)
    old = slot(first, "electronic_visa")["document_id"]
    async with pool.acquire() as conn:  # reopened: an open practice may replace its e-visa
        await conn.execute("DELETE FROM practice_delivery_completions WHERE practice_id=10")
        await conn.execute("UPDATE practices SET status='on_process' WHERE id=10")
    replaced = await service.upload(
        pool,
        10,
        "electronic_visa",
        STAFF,
        final_file("electronic-visa").model_copy(
            update={"file_content": final_file("corrected").file_content}
        ),
        BackgroundTasks(),
    )
    new = slot(replaced, "electronic_visa")
    assert new["document_id"] != old and not new["multi_file"] and not new["can_add"]
    assert [d["document_id"] for d in new["documents"]] == [new["document_id"]]
    async with pool.acquire() as conn:
        assert await conn.fetchval("SELECT client_visible FROM documents WHERE id=$1", old) is False
        assert (
            await conn.fetchval("SELECT count(*) FROM practice_delivery_slots WHERE practice_id=10")
            == 1
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("pid,key", [(7, "document_2"), (8, "document_1")])
async def test_a_permit_slot_of_a_visa_practice_refuses_a_second_file_and_a_removal(pool, pid, key):  # noqa: F811
    if pid == 7:  # the ITK needs the proof first; the renewal IMK is itself the bonus slot
        await put(pool, "electronic-visa", key="electronic_visa", pid=7)
    view = await put(pool, "permit-one", key=key, pid=pid)
    held = slot(view, key)
    assert not held["multi_file"] and not held["can_add"]
    with pytest.raises(HTTPException) as refused:
        await put(pool, "permit-two", key=key, pid=pid)
    assert refused.value.status_code == 409
    with pytest.raises(HTTPException) as kept:
        await remove(pool, held["document_id"], key=key, pid=pid)
    assert kept.value.status_code == 409
