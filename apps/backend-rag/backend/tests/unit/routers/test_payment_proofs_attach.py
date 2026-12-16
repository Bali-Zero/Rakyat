"""The attach routes: admin only, plain refusals, and a static proof that nothing here can move money (synthetic data)."""

import re
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.dependencies import get_current_user, get_database_pool
from backend.app.routers import accounting_proofs as routes
from backend.services.accounting import payment_proofs as proofs

BASE = "/api/crm/accounting/payment-proofs"
ADMIN = {"email": "Admin@Example.invalid", "role": "admin"}
STAFF = {"email": "staff@example.invalid", "role": "consultant"}
CARD = {"id": 1, "version": 1, "link": None}


@pytest.fixture
def rig(monkeypatch):
    pool = MagicMock(name="pool")
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=MagicMock(name="conn"))
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    for name in ("link_proof", "unlink_proof"):
        monkeypatch.setattr(proofs, name, AsyncMock(return_value=CARD))
    for name in ("search_invoices", "search_credits", "movement_span", "proofs_for_transfer"):
        monkeypatch.setattr(proofs, name, AsyncMock(return_value=[]))
    state = {"user": ADMIN}
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_database_pool] = lambda: pool
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    client = TestClient(app, raise_server_exceptions=False)
    client.state = state
    return client


CALLS = [
    ("post", "/1/link", {"invoice_id": 1, "version": 0}),
    ("post", "/1/unlink", {"what": "invoice", "version": 1}),
    ("get", "/invoices?q=abc", None),
    ("get", "/credits?day_from=2026-12-01&day_to=2026-12-03", None),
    ("get", "/movement-span", None),
    ("get", "/for-transfer/1", None),
]


@pytest.mark.parametrize("verb,path,body", CALLS)
def test_every_attach_route_is_for_admins_only(rig, verb, path, body):
    rig.state["user"] = STAFF
    resp = getattr(rig, verb)(BASE + path, **({"json": body} if body else {}))
    assert resp.status_code == 403
    for name in (
        "link_proof",
        "unlink_proof",
        "search_invoices",
        "search_credits",
        "movement_span",
        "proofs_for_transfer",
    ):
        getattr(proofs, name).assert_not_called()


def test_link_and_unlink_pass_the_version_and_the_lowercased_actor(rig):
    assert rig.post(BASE + "/1/link", json={"bank_txn_id": 5, "version": 3}).json() == CARD
    assert proofs.link_proof.call_args.args[1:] == (1, None, 5, 3, "admin@example.invalid")
    assert rig.post(BASE + "/1/unlink", json={"what": "bank_txn", "version": 4}).status_code == 200
    assert proofs.unlink_proof.call_args.args[1:] == (1, "bank_txn", 4, "admin@example.invalid")


@pytest.mark.parametrize(
    "exc,status",
    [
        (proofs.ProofNotFound("invoice"), 404),
        (proofs.ProofChanged("proof_changed"), 409),
        (proofs.AttachRefused("not_a_credit"), 422),
        (proofs.AttachRefused("nothing_to_attach"), 422),
    ],
)
def test_refusals_are_plain_sentences_without_codes(rig, exc, status):
    proofs.link_proof.side_effect = exc
    resp = rig.post(BASE + "/1/link", json={"invoice_id": 1, "version": 0})
    assert resp.status_code == status
    detail = resp.json()["detail"]
    assert detail.endswith(".") and not re.search(r"_|\d", detail)


def test_bad_bodies_and_ranges_are_refused_before_any_query(rig):
    assert rig.post(BASE + "/1/link", json={"version": 0, "extra": 1}).status_code == 422
    assert rig.post(BASE + "/1/unlink", json={"what": "case", "version": 0}).status_code == 422
    assert rig.get(BASE + "/invoices?q=a").status_code == 422
    assert rig.get(BASE + "/credits?day_from=2026-12-05&day_to=2026-12-01").status_code == 422
    assert rig.get(BASE + "/credits?day_from=2026-01-01&day_to=2026-12-01").status_code == 422
    assert (
        rig.get(BASE + "/credits?day_from=2026-12-01&day_to=2026-12-03&amount_idr=0").status_code
        == 422
    )
    proofs.search_invoices.assert_not_called()
    proofs.search_credits.assert_not_called()


def test_credits_search_passes_the_typed_amount_and_days(rig):
    assert (
        rig.get(
            BASE + "/credits?day_from=2026-12-01&day_to=2026-12-03&amount_idr=1500000"
        ).status_code
        == 200
    )
    assert proofs.search_credits.call_args.args[1:] == (
        date(2026, 12, 1), date(2026, 12, 3), 1500000,
    )  # fmt: skip


def test_the_movement_span_answers_the_service_list(rig):
    rows = [{"account": "Unassigned bank account", "first_day": "2026-12-01", "last_day": None}]
    proofs.movement_span.return_value = rows
    resp = rig.get(BASE + "/movement-span")
    assert resp.status_code == 200 and resp.json() == rows


def test_the_attach_code_can_reach_no_money_writer_and_writes_only_its_own_tables():
    sources = [Path(proofs.__file__).read_text(), Path(routes.__file__).read_text()]
    code = "\n".join(sources)
    for banned in ("reconcile_service", "cash_receipts", "outgoing_justify", "done_today_service",
                   "confirm_payment", "reopen_transaction", "cashout_service", "send_email"):  # fmt: skip
        assert banned not in code, banned
    written = re.findall(r"\b(?:UPDATE|INSERT\s+INTO|DELETE\s+FROM)\s+(\w+)", code, re.I)
    assert written and set(written) <= {"payment_proofs", "payment_proof_link_events"}
