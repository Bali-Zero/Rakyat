"""POST /api/crm/practices/{id}/leads-to/{link_id}/open (D5b-B): the route around the opening.

The real router is mounted in a small app with a recording fake connection (the one of the decision
route tests) and the opening itself replaced by a double: the body, the status codes, the restarts, the
order of what follows the commit (caches, then the kickoff) and what an error says are exercised end to
end. The opening's own steps run against a real Postgres in backend/tests/db/test_link_openings_pg.py.
The kickoff is a recorder: nothing is sent. Names are invented.
"""

from __future__ import annotations

import logging
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import crm_practices
from backend.tests.unit.routers.test_practice_link_decision_route import (
    CREATOR,
    FakeConn,
    FakePool,
)

URL = "/api/crm/practices/{}/leads-to/{}/open"
KICKOFF = "backend.services.crm.welcome.welcome_practice_service.send_practice_kickoff"
CREATED = {"practice_id": 11, "already": False, "case": "none", "subject": "none"}
ALREADY = {"practice_id": 11, "already": True, "case": "joined", "subject": "carried"}


class World:
    def __init__(self) -> None:
        self.conn = FakeConn()
        self.user = {"id": "id-1", "email": CREATOR, "role": "team", "full_name": "Fixture"}
        self.auth_type: str | None = None
        self.opening = AsyncMock(return_value=(CREATED, (5, "zz_to_a")))
        self.cache_error: Exception | None = None
        self.kickoffs: list[tuple] = []

    async def _opening(self, *args: Any, **kwargs: Any) -> Any:
        self.conn.events.append("open")
        return await self.opening(*args, **kwargs)

    async def _cache(self, pattern: str) -> int:
        self.conn.events.append("cache")
        if self.cache_error is not None:
            raise self.cache_error
        return 0

    async def _kickoff(self, *args: Any) -> None:
        self.conn.events.append("kickoff")
        self.kickoffs.append(args)

    def call(self, body: Any = None, practice_id: int = 7, link_id: int = 3) -> Any:
        app = FastAPI()
        app.include_router(crm_practices.router)
        if self.auth_type is not None:

            @app.middleware("http")
            async def _channel(request: Request, call_next):
                request.state.auth_type = self.auth_type
                return await call_next(request)

        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        payload = {"practice_type_id": 4, "request_id": str(uuid4())} if body is None else body
        with (
            patch.object(crm_practices, "_open_once", new=self._opening),
            patch.object(crm_practices, "invalidate_cache", new=self._cache),
            patch(KICKOFF, new=self._kickoff),
        ):
            return TestClient(app).post(URL.format(practice_id, link_id), json=payload)


@pytest.fixture
def world() -> World:
    return World()


def _body(**fields: Any) -> dict[str, Any]:
    return {"practice_type_id": 4, "request_id": str(uuid4()), **fields}


# A decorator is evaluated at collection, once per worker: a UUID minted there differs between
# workers. The bodies of a parametrize list carry this fixed one.
FIXED_REQUEST = "3f2b8c1e-6a4d-4f70-9b1e-5d2c7a8e9f01"


def _fixed(**fields: Any) -> dict[str, Any]:
    return {"practice_type_id": 4, "request_id": FIXED_REQUEST, **fields}


@pytest.mark.parametrize(
    "body",
    [
        _fixed(surprise=True),
        _fixed(acknowledged="true"),
        _fixed(notify_client="yes"),
        _fixed(notify_client=1),
        _fixed(acknowledged=None),
        {**_fixed(), "request_id": "not-a-uuid"},
        {**_fixed(), "request_id": 12},
        {"practice_type_id": 4},
        {"request_id": FIXED_REQUEST},
        _fixed(practice_type_id=0),
        _fixed(practice_type_id=-3),
        _fixed(practice_type_id="4"),
        _fixed(practice_type_id=True),
        _fixed(practice_type_id=2_147_483_648),
        _fixed(practice_type_id=None),
    ],
    ids=lambda b: ",".join(f"{k}={v!r}"[:28] for k, v in b.items() if k != "request_id")[:90],
)
def test_a_malformed_body_is_422_and_nothing_runs(world: World, body: dict) -> None:
    response = world.call(body)
    assert response.status_code == 422, response.text
    assert not world.opening.await_count


@pytest.mark.parametrize("practice_id,link_id", [(0, 3), (7, 0), (-1, 3), (7, -2)])
def test_an_id_that_is_not_positive_is_422(world: World, practice_id: int, link_id: int) -> None:
    assert world.call(practice_id=practice_id, link_id=link_id).status_code == 422
    assert not world.opening.await_count


def test_the_two_booleans_default_to_false_and_are_handed_to_the_opening(world: World) -> None:
    request = str(uuid4())
    assert world.call({"practice_type_id": 4, "request_id": request}).status_code == 201
    conn, practice_id, link_id, payload, current, session = world.opening.await_args.args
    assert (practice_id, link_id) == (7, 3)
    assert (payload.practice_type_id, str(payload.request_id)) == (4, request)
    assert (payload.acknowledged, payload.notify_client) == (False, False)
    assert current["email"] == CREATOR and session["email"] == CREATOR
    world.call(_body(acknowledged=True, notify_client=True))
    payload = world.opening.await_args.args[3]
    assert (payload.acknowledged, payload.notify_client) == (True, True)


def test_a_created_practice_is_201_and_an_existing_one_is_200(world: World) -> None:
    response = world.call()
    assert (response.status_code, response.json()) == (201, CREATED)
    world.opening.return_value = (ALREADY, None)
    response = world.call()
    assert (response.status_code, response.json()) == (200, ALREADY)


def test_the_entry_dependency_decides_visibility_before_the_opening_runs(world: World) -> None:
    world.conn.visible = False
    response = world.call()
    assert response.status_code == 404
    assert not world.opening.await_count


def test_a_request_that_is_not_a_human_session_gets_404(world: World) -> None:
    world.auth_type = "service_token"
    response = world.call()
    assert response.status_code == 404 and not world.opening.await_count


def test_each_attempt_is_its_own_transaction_and_the_success_commits_once(world: World) -> None:
    world.call()
    events = world.conn.events
    assert events.count("tx_enter") == 1 and events.count("tx_commit") == 1
    assert events.index("open") < events.index("tx_commit")


def test_the_caches_then_the_kickoff_come_after_the_commit_and_only_for_a_notified_creation(
    world: World,
) -> None:
    world.call(_body(notify_client=True))
    events = world.conn.events
    after = events[events.index("tx_commit") + 1 :]
    assert after == ["cache", "cache", "kickoff"]
    assert world.kickoffs[0][:3] == (11, 5, "zz_to_a")
    assert isinstance(world.kickoffs[0][3], FakePool)


def test_no_kickoff_unless_the_person_asked_and_this_request_created_the_practice(
    world: World,
) -> None:
    world.call(_body(notify_client=False))
    assert world.kickoffs == [] and world.conn.events.count("cache") == 2
    world.conn.events.clear()
    world.opening.return_value = (ALREADY, None)
    world.call(_body(notify_client=True))
    assert world.kickoffs == []
    assert "cache" not in world.conn.events  # an answer that wrote nothing clears nothing


def test_the_case_moving_restarts_the_opening_in_a_new_transaction_up_to_three_times(
    world: World,
) -> None:
    moved = crm_practices._CaseMoved
    world.opening.side_effect = [moved(), moved(), (CREATED, (5, "zz_to_a"))]
    response = world.call()
    assert response.status_code == 201 and world.opening.await_count == 3
    events = world.conn.events
    assert events.count("tx_enter") == 3 and events.count("tx_rollback") == 2
    assert events[-1] != "tx_rollback" and events.count("tx_commit") == 1
    assert world.conn.events.count("cache") == 2


def test_the_third_move_is_a_409_case_changed_and_nothing_follows(world: World) -> None:
    world.opening.side_effect = crm_practices._CaseMoved()
    response = world.call(_body(notify_client=True))
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "case_changed"
    assert world.opening.await_count == 3
    assert world.conn.events.count("tx_rollback") == 3 and "tx_commit" not in world.conn.events
    assert "cache" not in world.conn.events and world.kickoffs == []


@pytest.mark.parametrize(
    "refusal",
    [
        HTTPException(status_code=409, detail={"code": "practice_closed", "message": "m"}),
        HTTPException(status_code=403, detail="No permission"),
        HTTPException(status_code=404, detail="Practice not found"),
        HTTPException(status_code=400, detail="Family member does not belong to this client"),
    ],
)
def test_a_refusal_of_the_opening_or_of_the_creation_passes_through_unchanged(
    world: World, refusal: HTTPException
) -> None:
    world.opening.side_effect = refusal
    response = world.call()
    assert response.status_code == refusal.status_code
    assert response.json() == {"detail": refusal.detail}
    assert world.conn.events[-1] == "tx_rollback" and "cache" not in world.conn.events


def test_an_unexpected_error_names_only_its_type(world: World, caplog) -> None:
    world.opening.side_effect = RuntimeError("secret detail about a person")
    with caplog.at_level(logging.ERROR):
        response = world.call()
    assert response.status_code >= 500
    assert "secret" not in response.text and "secret" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_a_cache_that_cannot_be_cleared_does_not_undo_the_committed_opening(
    world: World, caplog
) -> None:
    world.cache_error = ConnectionError("secret cache host")
    with caplog.at_level(logging.WARNING):
        response = world.call(_body(notify_client=True))
    assert (response.status_code, response.json()) == (201, CREATED)
    assert world.kickoffs and "secret" not in caplog.text and "ConnectionError" in caplog.text


def test_a_kickoff_that_cannot_be_scheduled_does_not_undo_the_committed_opening(
    world: World, caplog
) -> None:
    with (
        patch("fastapi.BackgroundTasks.add_task", side_effect=RuntimeError("secret queue")),
        caplog.at_level(logging.ERROR),
    ):
        response = world.call(_body(notify_client=True))
    assert (response.status_code, response.json()) == (201, CREATED)
    assert "secret" not in caplog.text and "RuntimeError" in caplog.text


def test_a_link_id_larger_than_a_bigint_is_422_and_nothing_runs(world: World) -> None:
    assert world.call(link_id=2**63).status_code == 422
    assert not world.opening.await_count
    assert world.call(link_id=2**63 - 1).status_code == 201


def test_a_type_id_larger_than_an_integer_column_is_422(world: World) -> None:
    assert world.call(_body(practice_type_id=2**31)).status_code == 422
    assert not world.opening.await_count
    assert world.call(_body(practice_type_id=2**31 - 1)).status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        _fixed(periods=[]),
        _fixed(periods=[f"20{n:02d}-01" for n in range(20, 29)]),
        _fixed(periods=["FY2027", "FY2027"]),
        _fixed(periods=["2027-Q5"]),
        _fixed(periods=["FY2027\x00"]),
        _fixed(periods=["FY2027\n"]),
        _fixed(periods=[2027]),
        _fixed(periods="FY2027"),
        _fixed(company_id=7),
        _fixed(periods=["FY2027"], company_id="7"),
        _fixed(periods=["FY2027"], company_id=True),
        _fixed(periods=["FY2027"], company_id=0),
        _fixed(periods=["FY2027"], company_id=2_147_483_648),
    ],
    ids=lambda b: ",".join(f"{k}={v!r}"[:28] for k, v in b.items() if k != "request_id")[:90],
)
def test_a_malformed_period_body_is_422_and_nothing_runs(world: World, body: dict) -> None:
    response = world.call(body)
    assert response.status_code == 422, response.text
    assert not world.opening.await_count


def test_the_periods_and_the_company_are_handed_to_the_opening(world: World) -> None:
    assert world.call(_body(periods=["2027-Q2", "2027-Q1"], company_id=7)).status_code == 201
    payload = world.opening.await_args.args[3]
    assert (payload.periods, payload.company_id) == (["2027-Q2", "2027-Q1"], 7)
    assert world.call().status_code == 201
    payload = world.opening.await_args.args[3]
    assert (payload.periods, payload.company_id) == (None, None)


def test_a_refusal_of_held_periods_lists_them_in_the_detail(world: World) -> None:
    held = [{"period_key": "FY2027", "held_by": {"hidden": True}}]
    world.opening.side_effect = crm_practices._opening_refused(
        "periods_already_claimed",
        "Every period asked for is already held.",
        {"already_claimed": held},
    )
    response = world.call(_body(periods=["FY2027"]))
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "periods_already_claimed",
        "message": "Every period asked for is already held.",
        "already_claimed": held,
    }
