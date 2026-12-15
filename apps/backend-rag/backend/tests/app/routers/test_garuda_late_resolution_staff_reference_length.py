"""`staff_reference` of the late-resolution route is held to the contract's
1..200 characters (`LateOrderResolutionRequest`) before the repository, and so
the refund call, is reached. No charset rule (staff write free text there), and
a whitespace-only value is as long as `minLength` counts it. What the database
cannot store (a NUL, a lone surrogate) is refused at the same point: found at
the UPDATE, it would fail the request after the refund was made.
"""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.app.routers import garuda_orders_router

_URL = "/api/visa/voa/staff/orders/ord_test_0840000000/late-resolution"


@pytest.fixture(autouse=True)
def _garuda_public_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GARUDA_PUBLIC_ENABLED", "true")


class _RecordingRepository:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def resolve_late_order(self, **kwargs):
        self.calls.append(kwargs)
        return {"order_id": kwargs["order_id"], "resolution": kwargs["resolution"]}, False


async def _staff_verifier(authorization: str) -> str | None:
    return "staff-synthetic-1"


async def _post(staff_reference: object) -> tuple[int, _RecordingRepository]:
    repo = _RecordingRepository()
    app = FastAPI()
    app.include_router(garuda_orders_router.router)
    app.state.garuda_order_repository = repo
    app.state.garuda_staff_session_verifier = _staff_verifier
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            _URL,
            headers={
                "Authorization": "Bearer synthetic",
                "Idempotency-Key": "staff-late-resolution-key-0001",
                "Content-Type": "application/json",
            },
            # Escaped by hand: the client's own encoder cannot send a lone surrogate.
            content=json.dumps(
                {"resolution": "refunded_in_full", "staff_reference": staff_reference}
            ),
        )
    return resp.status_code, repo


@pytest.mark.parametrize(
    "value",
    ["", "x" * 201, "é" * 201],
    ids=["empty", "two-hundred-one", "two-hundred-one-2byte"],
)
async def test_out_of_range_reference_is_422_and_repository_not_called(value: str) -> None:
    status, repo = await _post(value)
    assert status == 422
    assert repo.calls == []


@pytest.mark.parametrize(
    "value",
    ["TKT-1\x00", "\x00", "TKT-1 \ud800", "\udc00 TKT-1"],
    ids=["nul-at-the-end", "nul-alone", "lone-high-surrogate", "lone-low-surrogate"],
)
async def test_unstorable_reference_is_422_and_repository_not_called(value: str) -> None:
    status, repo = await _post(value)
    assert status == 422
    assert repo.calls == []


@pytest.mark.parametrize("value", [None, 7, ["ref"]], ids=["null", "int", "list"])
async def test_non_string_reference_is_422_and_repository_not_called(value: object) -> None:
    status, repo = await _post(value)
    assert status == 422
    assert repo.calls == []


@pytest.mark.parametrize(
    "value",
    ["x", "x" * 200, "é" * 200, "日" * 200, "😀" * 200, "   ", "TKT-1\nsecond line\t+62"],
    ids=[
        "one",
        "two-hundred",
        "two-hundred-2byte",
        "two-hundred-3byte",
        "two-hundred-4byte",
        "whitespace-only",
        "line-break-and-tab",
    ],
)
async def test_in_range_reference_reaches_the_repository(value: str) -> None:
    status, repo = await _post(value)
    assert status == 200
    assert [c["staff_reference"] for c in repo.calls] == [value]
