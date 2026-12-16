"""Exercise paid case progress without advancing CRM work or its bonus ledger."""

import hashlib
import uuid

import pytest

from backend.app.core.database import init_asyncpg_connection
from backend.app.routers import portal_matters
from backend.services.garuda_ops.adapters_pg import CREATED_BY_GARUDA, PostgresCrmWriter
from backend.services.garuda_portal.case_progress import accepts_client_file, stages_for_cases
from backend.services.garuda_portal.staff_transitions import apply_transition
from backend.tests.services.garuda_ops.test_adapters_pg import (
    PRACTICE_TYPE,
    _seed_full_case,
    _snapshot,
    pool,  # noqa: F401
)


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", ["approved", "refused"])
async def test_my_and_crm_follow_the_paid_case_through_its_decision(pool, decision):  # noqa: F811
    practice, event = await _seed_full_case(pool)
    crm = await PostgresCrmWriter(pool).create_client_and_practice(
        _snapshot(),
        source_idempotency_key=hashlib.sha256(event.encode()).hexdigest(),
        practice_type_code=PRACTICE_TYPE,
    )
    client = await pool.fetchval("SELECT client_id FROM practices WHERE id=$1", crm)

    async def check(expected):
        listed = await portal_matters.list_matters(client={"client_id": client}, pool=pool)
        matter = next(m for m in listed["matters"] if m["id"] == crm)
        assert matter.get("voa_stage") == expected
        detail = (
            await portal_matters.get_matter_detail(crm, client={"client_id": client}, pool=pool)
        )["matter"]
        assert detail["voa_stage"] == expected
        if expected in {"delivered", "rejected", "refunded"}:
            assert detail["status_label"] != "In progress"
            assert detail["progress"] == (100 if expected == "delivered" else 0)
            assert matter["next_step"] != "Team is processing this matter"
        assert matter["type"] == "visa"
        assert "source_idempotency_key" not in matter and "private_staff_note" not in matter
        assert "order_id" not in matter and "Internal fixture" not in str(matter)

        async with pool.acquire() as conn:
            assert await stages_for_cases(conn, client, [crm]) == {crm: expected}
            assert not await stages_for_cases(conn, client + 1, [crm])
            assert await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA) == (
                expected not in {"delivered", "rejected", "refunded"}
            )

    async def move(step, **fields):
        async with pool.acquire() as conn, conn.transaction():
            await init_asyncpg_connection(conn)
            await apply_transition(
                conn,
                practice_id=practice,
                transition_id=step,
                fields=fields,
                actor={"email": "review@example.invalid", "is_admin": True},
                key_digest=uuid.uuid4().bytes * 2,
                payload_digest=uuid.uuid4().bytes * 2,
            )

    await check("received")
    await move("PR-02")
    await check("in_review")
    await move("PR-04", evidence_id="filing_" + uuid.uuid4().hex)
    await check("submitted")
    if decision == "approved":
        await move("PR-06", evidence_id="approval_" + uuid.uuid4().hex)
        await check("approved")
        await move("PR-11", artifact_id="fixture_" + uuid.uuid4().hex, artifact_digest="a" * 64)
        await check("delivered")
    else:
        await move(
            "PR-07",
            evidence_id="refusal_" + uuid.uuid4().hex,
            customer_reason_key="garuda_voa.practice.refused",
            private_staff_note="Internal fixture",
        )
        await check("rejected")
        await pool.execute(
            "UPDATE garuda_orders SET state='refunded' WHERE order_id = "
            "(SELECT order_id FROM garuda_practices WHERE practice_id=$1)",
            practice,
        )
        await check("refunded")

    assert tuple(
        await pool.fetchrow("SELECT status,payment_status FROM practices WHERE id=$1", crm)
    ) == ("on_process", "paid")

    async with pool.acquire() as conn:
        # A service change updates the foreign key, not the denormalized label.
        original_id = await conn.fetchval("SELECT practice_type_id FROM practices WHERE id=$1", crm)
        extension_id = await conn.fetchval("SELECT id FROM practice_types WHERE code='ext_b1_voa'")
        assert extension_id and extension_id != original_id
        await conn.execute(
            "UPDATE practices SET practice_type_id=$2 WHERE id=$1", crm, extension_id
        )
        assert not await stages_for_cases(conn, client, [crm])
        await conn.execute(
            "UPDATE practices SET practice_type_id=$2,client_visible=false WHERE id=$1",
            crm,
            original_id,
        )
        assert not await stages_for_cases(conn, client, [crm])
        stage = "delivered" if decision == "approved" else "refunded"
        assert await stages_for_cases(conn, client, [crm], staff=True) == {crm: stage}
        await conn.execute("UPDATE practices SET client_visible=true WHERE id=$1", crm)

    await pool.execute("UPDATE clients SET email='changed@example.invalid' WHERE id=$1", client)
    changed = await portal_matters.list_matters(client={"client_id": client}, pool=pool)
    assert "voa_stage" not in changed["matters"][0]
    await pool.execute("UPDATE practices SET client_visible=false WHERE id=$1", crm)
    assert not (await portal_matters.list_matters(client={"client_id": client}, pool=pool))[
        "matters"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("order_state", ["paid", "refunded"])
@pytest.mark.parametrize("change", ["mailbox", "service"])
async def test_active_crm_files_remain_available_when_the_voa_link_no_longer_matches(
    pool,
    change,
    order_state,  # noqa: F811
):
    practice, event = await _seed_full_case(pool)
    crm = await PostgresCrmWriter(pool).create_client_and_practice(
        _snapshot(),
        source_idempotency_key=hashlib.sha256(event.encode()).hexdigest(),
        practice_type_code=PRACTICE_TYPE,
    )
    async with pool.acquire() as conn:
        client = await conn.fetchval("SELECT client_id FROM practices WHERE id=$1", crm)
        if order_state == "refunded":
            await conn.execute(
                "UPDATE garuda_orders SET state='refunded' WHERE order_id = "
                "(SELECT order_id FROM garuda_practices WHERE practice_id=$1)",
                practice,
            )
            assert await stages_for_cases(conn, client, [crm]) == {crm: "refunded"}
            assert not await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA)
        if change == "mailbox":
            await conn.execute("UPDATE clients SET email='new@example.invalid' WHERE id=$1", client)
        else:
            await conn.execute(
                "UPDATE practices SET practice_type_id="
                "(SELECT id FROM practice_types WHERE code='ext_b1_voa') WHERE id=$1",
                crm,
            )
        assert not await stages_for_cases(conn, client, [crm])
        assert await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA)
        assert not await accepts_client_file(conn, client + 1, crm, CREATED_BY_GARUDA)
        await conn.execute("UPDATE practices SET client_visible=false WHERE id=$1", crm)
        assert not await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA)
        await conn.execute("UPDATE practices SET client_visible=true WHERE id=$1", crm)
        for status in ("waiting_documents", "completed", "cancelled", "rejected"):
            await conn.execute("UPDATE practices SET status=$2 WHERE id=$1", crm, status)
            assert await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA) == (
                status == "waiting_documents"
            )


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["cancelled", "rejected"])
async def test_refund_remains_visible_only_to_the_assigned_consultant(
    pool,
    status,
    monkeypatch,  # noqa: F811
):
    from fastapi import HTTPException

    from backend.app.routers.crm_practices import get_practice

    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", "{}")
    practice, event = await _seed_full_case(pool)
    crm = await PostgresCrmWriter(pool).create_client_and_practice(
        _snapshot(),
        source_idempotency_key=hashlib.sha256(event.encode()).hexdigest(),
        practice_type_code=PRACTICE_TYPE,
    )
    client = await pool.fetchval(
        "UPDATE practices SET assigned_to='case@example.invalid', status=$2 "
        "WHERE id=$1 RETURNING client_id",
        crm,
        status,
    )
    await pool.execute(
        "UPDATE garuda_orders SET state='refunded' WHERE order_id = "
        "(SELECT order_id FROM garuda_practices WHERE practice_id=$1)",
        practice,
    )

    async def detail(email):
        return await get_practice(
            request=None,
            practice_id=crm,
            db_pool=pool,
            current_user={"email": email, "role": "consultant"},
        )

    with pytest.raises(HTTPException) as error:
        await detail("other@example.invalid")
    assert error.value.status_code == 404
    async with pool.acquire() as conn:
        assert not await accepts_client_file(conn, client, crm, CREATED_BY_GARUDA)
        assert not await stages_for_cases(conn, client, [crm])
    seen = await detail("case@example.invalid")
    assert seen["status"] == status and seen["payment_status"] == "paid"
    assert seen.get("voa_stage") == "refunded"


@pytest.mark.parametrize("stage", ["rejected", "refunded"])
def test_unsuccessful_outcome_has_no_stay_proposal(stage):
    matter = {"stay": {"entry_confirmed": False, "extension": {"answer": "pending"}}}
    portal_matters._apply_voa_stage(matter, stage)
    assert matter["stay"] is None


def test_payment_reversal_does_not_remove_a_confirmed_stay():
    stay = {"entry_confirmed": True, "end_of_stay": "2030-06-30"}
    matter = {"stay": stay}
    portal_matters._apply_voa_stage(matter, "refunded")
    assert matter["stay"] == stay
