"""The routes of the decisions on links (D5b-A) against a real Postgres: the read says whether the
caller may act, and the writes agree with it for admin, creator, assignee and a person who is
none of them. The routes are called as functions with a real pool on a committed scratch schema
(the one of ``test_situation_write_pg.py``, with 442 added). Invented names only.
"""

from __future__ import annotations

import json

import pytest
from fastapi import HTTPException

from backend.app.routers.crm_practices import (
    LinkDecision,
    delete_practice_link_decision,
    get_practice_leads_to,
    put_practice_link_decision,
)
from backend.tests.db.test_situation_write_pg import (
    CREATOR_OF,
    MEMBER_A,
    OTHER,
    ROUTE_SCHEMA,
    _forward,
    _route_practice,
    _route_world,
)

ADMIN = {"id": "id-1", "email": "admin@example.test", "role": "admin", "full_name": "A"}
CREATOR = {"id": "id-2", "email": CREATOR_OF, "role": "team", "full_name": "C"}
ASSIGNEE = {"id": "id-3", "email": MEMBER_A, "role": "team", "full_name": "S"}
NONE = {"id": "id-4", "email": "nobody@example.test", "role": "team", "full_name": "N"}
PEOPLE = {"admin": ADMIN, "creator": CREATOR, "assignee": ASSIGNEE, "none": NONE}


async def _links(setup) -> int:
    """A link from the group of the practice's type to a target with an active type."""
    # the read now also looks at the case and at what was opened from the link
    for name in ("424_practice_cases.sql", "442_practice_link_decisions.sql"):
        await setup.execute(_forward(name))
    await setup.execute(_forward("443_practice_link_openings.sql"))
    await setup.execute("ALTER TABLE practice_types ADD COLUMN name text")  # the read names types
    type_id = await setup.fetchval("SELECT id FROM practice_types WHERE code = $1", OTHER)
    await setup.execute(
        "INSERT INTO service_groups (key, label) VALUES ('zz_from', 'F'), ('zz_to', 'T')"
    )
    target = await setup.fetchval(
        "INSERT INTO practice_types (code, is_active) VALUES ('zz_to_type', true) RETURNING id"
    )
    await setup.execute(
        "INSERT INTO service_group_members (group_key, practice_type_id) "
        "VALUES ('zz_from', $1), ('zz_to', $2)",
        type_id,
        target,
    )
    return await setup.fetchval(
        "INSERT INTO service_links (from_group, to_group, one_per, reason, source, sort_order) "
        "VALUES ('zz_from', 'zz_to', 'case', 'r', 'house', 1) RETURNING id"
    )


async def _call(pool, user, practice_id, link_id, kind):
    if kind == "put":
        return await put_practice_link_decision(
            practice_id=practice_id,
            link_id=link_id,
            payload=LinkDecision(state="later", reason="Next month"),
            current_user=user,
            session_user=user,
            db_pool=pool,
        )
    if kind == "delete":
        return await delete_practice_link_decision(
            practice_id=practice_id,
            link_id=link_id,
            current_user=user,
            session_user=user,
            db_pool=pool,
        )
    return await get_practice_leads_to(
        practice_id=practice_id, session_user=user, current_user=user, db_pool=pool
    )


@pytest.mark.asyncio
async def test_the_flag_of_the_read_and_the_writes_agree_for_each_kind_of_caller(
    monkeypatch,
) -> None:
    grants = {CREATOR_OF: "setup", NONE["email"]: "setup", ADMIN["email"]: "all"}
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps(grants))
    async with _route_world(monkeypatch) as (setup, pool):
        link_id = await _links(setup)
        await setup.executemany(
            f"INSERT INTO {ROUTE_SCHEMA}.team_members VALUES ($1, 'team', 'setup', true)",
            [(MEMBER_A,), (CREATOR_OF,), (NONE["email"],), (ADMIN["email"],)],
        )
        practice = await _route_practice(setup)
        for name, user in PEOPLE.items():
            flag = (await _call(pool, user, practice, link_id, "get"))["can_act"]
            for kind in ("put", "delete"):
                try:
                    answered = await _call(pool, user, practice, link_id, kind)
                    allowed = True
                except HTTPException as refused:
                    assert refused.status_code == 403, (name, kind)
                    assert refused.detail == "You don't have permission to decide for this practice"
                    allowed = False
                assert allowed is flag, (name, kind)
                if allowed:
                    assert answered["can_act"] is True and answered["closed"] is False
            # a put by an allowed caller is visible in the read, and the delete took it back
            stored = await setup.fetchval("SELECT count(*) FROM practice_link_decisions")
            assert stored == 0
        # the flag says nothing about closed: a closed practice still says can_act
        await setup.execute(f"UPDATE {ROUTE_SCHEMA}.practices SET status = 'completed'")
        read = await _call(pool, ADMIN, practice, link_id, "get")
        assert read["closed"] is True and read["can_act"] is True
        with pytest.raises(HTTPException) as caught:
            await _call(pool, ADMIN, practice, link_id, "put")
        assert caught.value.status_code == 409
        assert caught.value.detail["code"] == "practice_closed"
        again = await _call(pool, ADMIN, practice, link_id, "delete")
        assert again["closed"] is True


@pytest.mark.asyncio
async def test_a_put_is_answered_with_the_read_and_the_refusals_are_409_and_404(
    monkeypatch,
) -> None:
    monkeypatch.setenv("PROCESS_VIEW_GRANTS_JSON", json.dumps({ADMIN["email"]: "all"}))
    async with _route_world(monkeypatch) as (setup, pool):
        link_id = await _links(setup)
        await setup.execute(
            f"INSERT INTO {ROUTE_SCHEMA}.team_members VALUES ($1, 'team', 'setup', true)",
            ADMIN["email"],
        )
        practice = await _route_practice(setup)
        answered = await _call(pool, ADMIN, practice, link_id, "put")
        (item,) = answered["links"]
        assert item["decision"]["state"] == "later" and item["decision"]["reason"] == "Next month"
        assert item["decision"]["decided_by"] == ADMIN["email"]
        refused = {}
        for label, body, target in (
            ("unlisted", LinkDecision(state="later"), 2_000_000_000),
            ("reason", LinkDecision(state="not_needed", reason=" "), link_id),
        ):
            with pytest.raises(HTTPException) as caught:
                await put_practice_link_decision(
                    practice_id=practice,
                    link_id=target,
                    payload=body,
                    current_user=ADMIN,
                    session_user=ADMIN,
                    db_pool=pool,
                )
            refused[label] = (caught.value.status_code, caught.value.detail["code"])
        assert refused == {
            "unlisted": (409, "link_not_available"),
            "reason": (409, "reason_required"),
        }
        # a refused put leaves the earlier decision as it was
        assert await setup.fetchval("SELECT state FROM practice_link_decisions") == "later"
        with pytest.raises(HTTPException) as missing:
            await _call(pool, ADMIN, 2_000_000_000, link_id, "put")
        assert missing.value.status_code == 404 and missing.value.detail == "Practice not found"
