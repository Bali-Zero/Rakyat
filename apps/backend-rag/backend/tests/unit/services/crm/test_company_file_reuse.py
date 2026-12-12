"""Company-file reuse without a database: the routes (door, ownership, refusals, bodies), the portal
never importing the company source, and the shape of the code that the pg file cannot see.
Invented names only."""

from __future__ import annotations

import ast
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.deps.process_access import process_session, visible_process_target
from backend.app.routers.crm_practices import router
from backend.services.crm import company_file_reuse as module
from backend.services.crm.document_reuse import DocumentReuseRefused

BACKEND = Path(__file__).resolve().parents[4]
OWNER = {"email": "owner@example.test", "role": "team"}
READER = {"email": "reader@example.test", "role": "team"}
BODY = {"company_id": 5, "company_document_id": 9}
READ = {
    "available": True,
    "proposals": [],
    "company_proposals": [],
    "company_confirmed": [],
}
URL = "/api/crm/practices/7/company-reuse/company_nib"


class Connection:
    def transaction(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def fetchrow(self, sql, *args):
        return {"id": 7, "created_by": OWNER["email"], "assigned_to": None}


class Pool:
    @asynccontextmanager
    async def acquire(self):
        yield Connection()


@pytest.fixture
def world(monkeypatch):
    from backend.app.utils import client_pools, crm_utils

    monkeypatch.setattr(crm_utils, "_settings_admin_emails", lambda: frozenset())
    monkeypatch.setattr(client_pools, "_VALIDATED", None)
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: OWNER
    app.dependency_overrides[process_session] = lambda: READER
    app.dependency_overrides[get_database_pool] = lambda: Pool()
    door = AsyncMock()

    async def door_override():
        await door()

    app.dependency_overrides[visible_process_target] = door_override
    assignees = AsyncMock(return_value=["reader@example.test"])
    visible = AsyncMock()
    confirm = AsyncMock(return_value=READ)
    decline = AsyncMock(return_value=READ)
    old_confirm = AsyncMock(return_value={"available": True, "proposals": []})
    with (
        patch("backend.app.routers.crm_practices.process_assignees", assignees),
        patch("backend.app.routers.crm_practices.require_visible_process", visible),
        patch("backend.app.routers.crm_practices.confirm_company_reuse", confirm),
        patch("backend.app.routers.crm_practices.decline_company_reuse", decline),
        patch("backend.app.routers.crm_practices.confirm_reuse", old_confirm),
    ):
        yield TestClient(app), door, assignees, visible, confirm, decline, old_confirm, app


@pytest.mark.parametrize("action", ["confirm", "decline"])
def test_the_door_and_the_owners_are_shared_and_the_ids_reach_the_service(world, action):
    client, door, assignees, visible, confirm, decline, _, _ = world
    service = confirm if action == "confirm" else decline
    response = client.post(f"{URL}/{action}", json=BODY)
    assert response.status_code == 200
    assert response.json() == READ
    door.assert_awaited_once()
    assert assignees.await_args.args[1] == READER
    assert visible.await_args.kwargs["owners"] == ["reader@example.test"]
    args = service.await_args.args
    assert args[1:6] == (7, "company_nib", 5, 9, ["reader@example.test"])
    assert args[6] == OWNER["email"]


@pytest.mark.parametrize("action", ["confirm", "decline"])
def test_a_caller_who_is_not_admin_creator_or_assignee_gets_403(world, action):
    client, _, _, _, confirm, decline, _, app = world
    app.dependency_overrides[get_current_user] = lambda: READER
    assert client.post(f"{URL}/{action}", json=BODY).status_code == 403
    assert not confirm.await_count and not decline.await_count


@pytest.mark.parametrize("action", ["confirm", "decline"])
@pytest.mark.parametrize(
    "code,status",
    [
        ("practice_not_found", 404),
        ("practice_closed", 409),
        ("no_card", 409),
        ("proposal_changed", 409),
    ],
)
def test_refusal_codes(world, action, code, status):
    client, _, _, _, confirm, decline, _, _ = world
    (confirm if action == "confirm" else decline).side_effect = DocumentReuseRefused(code, "Zz")
    response = client.post(f"{URL}/{action}", json=BODY)
    assert response.status_code == status
    assert response.json()["detail"] == {"code": code, "message": "Zz"}


@pytest.mark.parametrize("action", ["confirm", "decline"])
@pytest.mark.parametrize(
    "body",
    [
        {"company_id": 5},
        {"company_document_id": 9},
        {"company_id": 0, "company_document_id": 9},
        {"company_id": 5, "company_document_id": -1},
        {"company_id": "5", "company_document_id": 9},
        {"company_id": 5, "company_document_id": 2147483648},
        {"company_id": 5, "company_document_id": None},
        {**BODY, "extra": 1},
    ],
)
def test_invalid_bodies_never_reach_the_service(world, action, body):
    client, _, _, _, confirm, decline, _, _ = world
    assert client.post(f"{URL}/{action}", json=body).status_code == 422
    assert not confirm.await_count and not decline.await_count


def test_the_old_routes_still_answer_on_their_own_prefix_and_never_reach_the_company_service(
    world,
):
    client, _, _, _, confirm, decline, old_confirm, _ = world
    old = {"from_practice_id": 8, "document_id": None}
    response = client.post("/api/crm/practices/7/reuse-proposals/company_nib/confirm", json=old)
    assert response.status_code == 200
    assert response.json() == {"available": True, "proposals": []}
    old_confirm.assert_awaited_once()
    assert not confirm.await_count and not decline.await_count
    assert client.post(f"{URL}/confirm", json=old).status_code == 422


# ---------------------------------------------------------------- the portal never reads the company source


def _imports(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
    return found


def test_nothing_of_the_portal_imports_the_company_source():
    banned = ("company_file_reuse", "practice_company_withdrawal")
    files = [
        BACKEND / "app/routers/portal.py",
        *sorted((BACKEND / "services/portal").rglob("*.py")),
    ]
    assert files
    for path in files:
        for name in _imports(path):
            assert not any(b in name for b in banned), (path.name, name)


def test_the_only_importers_of_the_company_source_are_the_three_staff_routers():
    importers = set()
    for path in (BACKEND / "app").rglob("*.py"):
        if any("company_file_reuse" in n for n in _imports(path)):
            importers.add(path.name)
    for path in (BACKEND / "services").rglob("*.py"):
        if any("company_file_reuse" in n for n in _imports(path)):
            importers.add(path.name)
    assert importers == {"crm_practices.py", "crm_notifications.py", "crm_practice_summary.py"}


def test_the_withdrawal_imports_nothing_that_could_cycle_with_the_subject_module():
    names = _imports(BACKEND / "services/crm/practice_company_withdrawal.py")
    assert not any("practice_subject_company" in n or "company_file_reuse" in n for n in names)


# ---------------------------------------------------------------- shape of the code


def _function(path: Path, name: str) -> ast.AsyncFunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == name)


def _awaited(fn: ast.AsyncFunctionDef) -> list[str]:
    calls = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Await) and isinstance(n.value, ast.Call):
            f = n.value.func
            calls.append((n.lineno, f.id if isinstance(f, ast.Name) else getattr(f, "attr", "?")))
    return [name for _, name in sorted(calls)]


@pytest.mark.parametrize("name,keep", [("set_subject", "company_id"), ("clear_subject", None)])
def test_each_subject_write_ends_with_the_withdrawal_before_its_read(name, keep):
    path = BACKEND / "services/crm/practice_subject_company.py"
    fn = _function(path, name)
    calls = _awaited(fn)
    assert calls[-2:] == ["withdraw_other_company", "_read"]
    assert "transaction" not in calls
    withdraw = next(
        n
        for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "withdraw_other_company"
    )
    last = withdraw.args[2]
    assert (last.id if isinstance(last, ast.Name) else None) == keep


def test_the_withdrawal_opens_no_transaction_and_keeps_its_guard():
    path = BACKEND / "services/crm/practice_company_withdrawal.py"
    text = path.read_text(encoding="utf-8")
    assert ".transaction(" not in text
    assert "WHERE id = $1 AND status = 'verified' AND uploaded_file_id IS NULL" in text
    assert "FOR UPDATE" in text and "ORDER BY id FOR UPDATE" in text


def test_the_read_imports_the_link_test_and_never_retypes_it():
    text = (BACKEND / "services/crm/company_file_reuse.py").read_text(encoding="utf-8")
    assert "ACTIVE_LINK_SQL" in text
    assert "l.end_date" not in text and "l.status" not in text
    assert "FOR UPDATE" in text and "FROM company_documents WHERE id = $1 FOR SHARE" in text
    assert "company_documents WHERE id = $1 FOR UPDATE" not in text


# ---------------------------------------------------------------- the set-based read and the merge


def _slot(practice_id: int, slot_id: int, document_type: str = "company_nib", **extra) -> dict:
    return {
        "practice_id": practice_id,
        "status": "in_progress",
        "code": "zz_code",
        "client_id": 41,
        "client_name": "Zz Client",
        "service": "Zz Service",
        "slot_id": slot_id,
        "document_type": document_type,
        "label": "Zz label",
        "company_document_type": "nib",
        **extra,
    }


def _case(practice_id: int, *slot_ids: int) -> dict:
    return {
        "practice_id": practice_id,
        "client_id": 41,
        "client_name": "Zz Client",
        "service": "Zz Service",
        "proposals": [{"slot_id": s, "source": "case"} for s in slot_ids],
    }


def _base(*practices: dict) -> AsyncMock:
    return AsyncMock(
        return_value={
            "practices": list(practices),
            "total_proposals": sum(len(p["proposals"]) for p in practices),
        }
    )


async def _merged(monkeypatch, base: AsyncMock, company: list[dict], limit: int = 20) -> dict:
    monkeypatch.setattr(module, "reuse_proposals_to_confirm", base)
    monkeypatch.setattr(module, "company_slots_to_confirm", AsyncMock(return_value=company))
    return await module.reuse_to_confirm_with_company(object(), None, limit=limit)


def _shape(found: dict) -> list:
    return [
        (p["practice_id"], [(i["slot_id"], i["source"]) for i in p["proposals"]])
        for p in found["practices"]
    ]


async def test_merge_of_nothing_is_nothing(monkeypatch):
    found = await _merged(monkeypatch, _base(), [])
    assert found == {"practices": [], "total_proposals": 0}


async def test_merge_adds_a_company_only_slot_with_its_item(monkeypatch):
    found = await _merged(monkeypatch, _base(), [_slot(7, 3)])
    assert found["total_proposals"] == 1
    assert found["practices"][0]["proposals"] == [
        {
            "slot_id": 3,
            "document_type": "company_nib",
            "label": "Zz label",
            "from_practice_id": 0,
            "from_service": None,
            "source": "company",
        }
    ]
    assert set(found["practices"][0]) == set(_case(7))


async def test_merge_counts_a_slot_once_orders_and_cuts_after(monkeypatch):
    base = _base(_case(9, 20), _case(5, 11))
    company = [_slot(12, 40), _slot(9, 20), _slot(9, 19), _slot(5, 12)]
    found = await _merged(monkeypatch, base, company)
    assert _shape(found) == [
        (12, [(40, "company")]),
        (9, [(19, "company"), (20, "case")]),
        (5, [(11, "case"), (12, "company")]),
    ]
    assert found["total_proposals"] == 5
    assert base.await_args.kwargs == {"limit": sys.maxsize}
    cut = await _merged(monkeypatch, _base(_case(9, 20), _case(5, 11)), company, limit=1)
    assert [p["practice_id"] for p in cut["practices"]] == [12]
    assert cut["total_proposals"] == 5


class _Rows:
    def __init__(self, *rows: dict) -> None:
        self.fetch = AsyncMock(return_value=list(rows))


async def test_the_set_based_read_reads_nothing_when_no_code_is_armed(monkeypatch):
    monkeypatch.setattr(settings, "service_cards_seeding_codes", " ")
    conn = _Rows(_slot(7, 3))
    assert await module.company_slots_to_confirm(conn, None) == []
    conn.fetch.assert_not_awaited()


async def test_the_set_based_read_drops_closed_unarmed_amendment_and_repeats(monkeypatch):
    monkeypatch.setattr(settings, "service_cards_seeding_codes", "zz_code")
    deed = {"document_type": "company_deed", "company_document_type": "akta_perubahan"}
    conn = _Rows(
        _slot(9, 1),
        _slot(9, 1),
        _slot(9, 2, **deed),
        _slot(8, 3, status="completed"),
        _slot(7, 4, code="zz_other"),
    )
    got = await module.company_slots_to_confirm(conn, ["zz@example.test"], practice_id=9)
    assert [r["slot_id"] for r in got] == [1]
    sql, *params = conn.fetch.await_args.args
    assert "p.assigned_to" in sql and "p.id = $2" in sql
    assert params == [["zz@example.test"], 9]
