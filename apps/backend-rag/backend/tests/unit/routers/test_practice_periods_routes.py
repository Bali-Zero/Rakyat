"""The four routes of the periods of a practice (B3-2): GET, PUT, DELETE and PATCH on /{id}/periods.

Built like the routes of the subject company: the real router is mounted in a small app with the recording fake
connection of that test and the service functions replaced by doubles, so the order of the calls, the body of
each write, each status code and body shape and the permission test are exercised end to end. The real tables
are covered in backend/tests/db/test_practice_periods_pg.py. Names and addresses are invented.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.services.crm.practice_cases import Viewer
from backend.services.crm.practice_periods import PeriodRefused
from backend.tests.unit.routers.test_practice_subject_company_routes import (
    ADMIN,
    ASSIGNEE,
    CREATOR,
    OUTSIDER,
    FakeConn,
    FakePool,
    _user,
)

BASE = "/api/crm/practices/7/periods"
ONE = BASE + "/12"
READ = {
    "claims": [
        {
            "id": 12,
            "company_id": 4,
            "company_name": "Test Company A",
            "duty_key": "monthly_tax",
            "duty_label": "Monthly tax",
            "unit": "month",
            "period_key": "2026-11",
            "live": True,
            "discharged_on": None,
            "discharge_references": None,
            "discharged_by": None,
            "released_at": None,
            "recorded_by": CREATOR,
            "recorded_at": "2026-12-09T00:00:00+00:00",
        }
    ],
    "duties": [{"key": "monthly_tax", "label": "Monthly tax", "unit": "month"}],
}
SERVICES = {
    "read": "periods_of_practice",
    "claim": "claim_period",
    "release": "release_period",
    "discharge": "discharge_period",
}
PUT_BODY = {"duty_key": "monthly_tax", "period_key": "2026-11", "company_id": 4}
PATCH_BODY = {"discharged_on": "2026-12-05", "discharge_references": ["LK1", "LK2"]}
WRITES = [
    ("PUT", BASE, PUT_BODY, "claim"),
    ("DELETE", ONE, None, "release"),
    ("PATCH", ONE, PATCH_BODY, "discharge"),
]


class World:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.conn = FakeConn(self.events)
        self.user = {"id": "id-1", "email": CREATOR, "role": "team", "full_name": "Fixture"}
        self.doubles = {name: AsyncMock(return_value=READ) for name in SERVICES}

    def _wrap(self, name: str):
        async def call(*args: Any, **kwargs: Any) -> Any:
            self.events.append(f"service:{name}")
            return await self.doubles[name](*args, **kwargs)

        return call

    def send(self, method: str, url: str = BASE, body: Any = None) -> Any:
        from backend.app.routers.crm_practices import router

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_user] = lambda: self.user
        app.dependency_overrides[get_database_pool] = lambda: FakePool(self.conn)
        patches = [
            patch(f"backend.app.routers.crm_practices.{target}", new=self._wrap(name))
            for name, target in SERVICES.items()
        ]
        for started in patches:
            started.start()
        try:
            return TestClient(app).request(method, url, json=body)
        finally:
            for started in patches:
                started.stop()


@pytest.fixture
def world() -> World:
    return World()


def test_get_answers_the_read_and_asks_visibility(world: World) -> None:
    response = world.send("GET")
    assert response.status_code == 200 and response.json() == READ
    assert world.events == ["visible", "visible", "service:read"]
    assert world.doubles["read"].await_args.args[1:] == (7,)


def test_get_is_a_404_when_the_practice_is_absent_and_when_it_is_not_visible(world: World) -> None:
    world.doubles["read"].return_value = None
    assert world.send("GET").status_code == 404
    other = World()
    other.conn.visible = False
    assert other.send("GET").status_code == 404
    other.doubles["read"].assert_not_awaited()


def test_get_is_open_to_a_member_who_sees_but_does_not_own_the_practice(world: World) -> None:
    world.user = _user(OUTSIDER)
    assert world.send("GET").status_code == 200


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_member_who_cannot_see_the_practice_gets_404_from_every_write(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.conn.visible = False
    assert world.send(method, url, body).status_code == 404
    world.doubles[name].assert_not_awaited()
    assert world.events == ["visible"]


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_a_member_who_sees_but_neither_created_nor_is_assigned_gets_403(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(OUTSIDER)
    response = world.send(method, url, body)
    assert response.status_code == 403
    assert (
        response.json()["detail"]
        == "You don't have permission to change the periods of this practice"
    )
    world.doubles[name].assert_not_awaited()
    assert world.events == ["visible", "tx_enter", "lock", "visible", "tx_rollback"]


@pytest.mark.parametrize(
    ("email", "role"), [(CREATOR, "team"), (ASSIGNEE, "team"), (ADMIN, "admin")]
)
@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_creator_assignee_and_admin_may_write(
    world: World, email: str, role: str, method: str, url: str, body: Any, name: str
) -> None:
    world.user = _user(email, role)
    response = world.send(method, url, body)
    assert response.status_code == 200 and response.json() == READ
    world.doubles[name].assert_awaited_once()


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_the_decision_is_taken_after_the_lock_and_before_the_service(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    assert world.send(method, url, body).status_code == 200
    assert world.events == [
        "visible",
        "tx_enter",
        "lock",
        "visible",
        f"service:{name}",
        "tx_commit",
    ]
    ((sql, args),) = world.conn.locks()
    assert args == ([7],) and sql.index("ORDER BY") < sql.index("FOR UPDATE")


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_404_when_the_practice_does_not_exist(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    world.conn.missing = {7}
    response = world.send(method, url, body)
    assert response.status_code == 404 and response.json()["detail"] == "Practice not found"
    world.doubles[name].assert_not_awaited()


def test_the_claim_reaches_the_service_with_the_actor_the_company_and_a_viewer(
    world: World,
) -> None:
    assert world.send("PUT", body=PUT_BODY).status_code == 200
    args, kwargs = world.doubles["claim"].await_args
    assert args == (world.conn, 7, "monthly_tax", "2026-11", CREATOR)
    assert kwargs["company_id"] == 4 and isinstance(kwargs["viewer"], Viewer)
    assert kwargs["viewer"].owners == [CREATOR] and kwargs["viewer"].can_change(CREATOR, None)


def test_the_company_is_optional_on_a_claim(world: World) -> None:
    body = {"duty_key": "annual_company_tax", "period_key": "FY2026"}
    assert world.send("PUT", body=body).status_code == 200
    assert world.doubles["claim"].await_args.kwargs["company_id"] is None


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"duty_key": "monthly_tax"},
        {"period_key": "2026-11"},
        {**PUT_BODY, "other": 1},
        {**PUT_BODY, "company_id": 0},
        {**PUT_BODY, "company_id": "4"},
        {**PUT_BODY, "company_id": 4.5},
        {**PUT_BODY, "company_id": True},
        {**PUT_BODY, "duty_key": ""},
        {**PUT_BODY, "duty_key": "x" * 41},
        {**PUT_BODY, "duty_key": 3},
        {**PUT_BODY, "duty_key": "monthly_tax\x00"},
        *[
            {**PUT_BODY, "period_key": bad}
            for bad in ("2026-13", "2026-1", "2026-Q5", "FY26", "", "2026-11 ", "x", "2026-11\x00")
        ],
        [PUT_BODY],
    ],
)
def test_422_on_a_malformed_claim_body(world: World, body: Any) -> None:
    assert world.send("PUT", body=body).status_code == 422
    world.doubles["claim"].assert_not_awaited()
    assert "tx_enter" not in world.events


@pytest.mark.parametrize("period", ["2026-11", "2026-Q4", "FY2026"])
def test_the_three_shapes_of_a_period_key_pass_the_body(world: World, period: str) -> None:
    assert world.send("PUT", body={**PUT_BODY, "period_key": period}).status_code == 200


def test_the_discharge_reaches_the_service_with_a_date_the_receipts_and_the_actor(
    world: World,
) -> None:
    from datetime import date

    assert world.send("PATCH", ONE, PATCH_BODY).status_code == 200
    assert world.doubles["discharge"].await_args.args == (
        world.conn,
        7,
        12,
        date(2026, 12, 5),
        ["LK1", "LK2"],
        CREATOR,
    )
    assert world.send("PATCH", ONE, {"discharged_on": "2026-12-05"}).status_code == 200
    assert world.doubles["discharge"].await_args.args[4] is None
    assert world.send("PATCH", ONE, {**PATCH_BODY, "discharge_references": None}).status_code == 200
    assert world.doubles["discharge"].await_args.args[4] is None


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        {"discharge_references": ["LK1"]},
        {"discharged_on": "not a date"},
        {"discharged_on": 5},
        {**PATCH_BODY, "other": 1},
        {**PATCH_BODY, "discharge_references": []},
        {**PATCH_BODY, "discharge_references": ["LK1"] * 21},
        {**PATCH_BODY, "discharge_references": [""]},
        {**PATCH_BODY, "discharge_references": ["   "]},
        {**PATCH_BODY, "discharge_references": ["x" * 81]},
        {**PATCH_BODY, "discharge_references": [1]},
        {**PATCH_BODY, "discharge_references": "LK1"},
        {**PATCH_BODY, "discharge_references": ["LK1", "LK\x002"]},
    ],
)
def test_422_on_a_malformed_discharge_body(world: World, body: Any) -> None:
    assert world.send("PATCH", ONE, body).status_code == 422
    world.doubles["discharge"].assert_not_awaited()


@pytest.mark.parametrize(
    "url", [BASE + "/0", BASE + "/-1", BASE + "/x", BASE + "/9223372036854775808"]
)
@pytest.mark.parametrize("method", ["DELETE", "PATCH"])
def test_422_on_a_claim_id_that_is_not_a_positive_bigint(
    world: World, method: str, url: str
) -> None:
    assert world.send(method, url, PATCH_BODY if method == "PATCH" else None).status_code == 422


def test_the_largest_bigint_is_a_claim_id(world: World) -> None:
    assert world.send("DELETE", BASE + "/9223372036854775807").status_code == 200


@pytest.mark.parametrize(("method", "url", "body", "name"), WRITES)
def test_404_for_a_practice_or_a_claim_the_service_does_not_find(
    world: World, method: str, url: str, body: Any, name: str
) -> None:
    if name == "claim":
        world.doubles[name].side_effect = PeriodRefused("practice_not_found", "x")
        assert world.send(method, url, body).json()["detail"] == "Practice not found"
    else:
        world.doubles[name].side_effect = PeriodRefused("claim_not_found", "x")
        response = world.send(method, url, body)
        assert response.json()["detail"] == "Claim not found"
    assert world.events[-1] == "tx_rollback"


@pytest.mark.parametrize(
    "code",
    [
        "practice_closed",
        "practice_cancelled",
        "duty_not_found",
        "period_unit_mismatch",
        "type_not_claimer",
        "company_required",
        "company_mismatch",
        "company_not_found",
        "company_not_linked",
        "claim_released",
    ],
)
def test_every_other_refusal_is_a_409_with_its_code_and_message_and_rolls_back(
    world: World, code: str
) -> None:
    world.doubles["claim"].side_effect = PeriodRefused(code, "Why not.")
    response = world.send("PUT", body=PUT_BODY)
    assert response.status_code == 409
    assert response.json()["detail"] == {"code": code, "message": "Why not."}
    assert world.events[-1] == "tx_rollback"


def test_period_already_claimed_carries_the_holder_only_when_there_is_one(world: World) -> None:
    world.doubles["claim"].side_effect = PeriodRefused(
        "period_already_claimed", "Held.", {"practice_id": 3}
    )
    response = world.send("PUT", body=PUT_BODY)
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "period_already_claimed",
        "message": "Held.",
        "holder": {"practice_id": 3},
    }
    world.doubles["claim"].side_effect = PeriodRefused("period_already_claimed", "Held.")
    assert world.send("PUT", body=PUT_BODY).json()["detail"] == {
        "code": "period_already_claimed",
        "message": "Held.",
    }


def test_a_failure_after_the_lock_rolls_back_and_names_nothing(world: World) -> None:
    world.doubles["claim"].side_effect = RuntimeError("zz_secret_company exploded")
    response = world.send("PUT", body=PUT_BODY)
    assert response.status_code >= 500
    assert "zz_secret_company" not in response.text
    assert world.events[-1] == "tx_rollback"
