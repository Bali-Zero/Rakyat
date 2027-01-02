"""Router tests for the reconciliation lights: the inbox and the three actions (spec L7, A6, A7).

Fake connection (conftest `mock_db_pool`); the SQL itself is proved against a real database in
services/test_accounting_lights_actions_integration.py. All values invented.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, call, patch

import asyncpg
import pytest
from fastapi.testclient import TestClient

import backend.app.routers.accounting as accounting_module
from backend.services.accounting.outgoing_justify import OutgoingError
from backend.services.accounting.payer_memory import build_payer_memory
from backend.services.accounting.reconcile_service import ActionResult, ReconcileError
from backend.services.invoicing.entities import DEFAULT_ENTITY_KEY, ENTITIES
from backend.tests.cpu_time import least_cpu_seconds
from backend.tests.routers.test_accounting import _build_app  # noqa: F401  (shared app builder)

BASE = "/api/crm/accounting"
ADMIN = {"id": "acct-admin", "email": "Admin@Example.Test", "role": "user"}
OUTSIDER = {"id": "x", "email": "random@example.test", "role": "user"}

ACTIONS = [
    ("/link-recorded", {"bank_txn_id": 1, "practice_id": 2, "invoice_id": 3}),
    ("/ignore-transaction", {"bank_txn_id": 1, "reason": "bukan klien"}),
    ("/reopen-transaction", {"bank_txn_id": 1}),
]


# The account of the default company: its transfers are matched against invoices with no issuer.
DEFAULT_ACCOUNT = ENTITIES[DEFAULT_ENTITY_KEY].bank_account_number


def _client(mock_db_pool, user=ADMIN) -> TestClient:
    return TestClient(_build_app(mock_db_pool, user), raise_server_exceptions=False)


def _inv(invoice_id: int, name: str, amount: int = 4_000_000, gen=datetime(2026, 6, 20)) -> dict:
    return {
        "invoice_id": invoice_id,
        "practice_id": invoice_id * 10,
        "amount_idr": amount,
        "generated_at": gen,
        "pph_expected_idr": 0,
        "client_name": name,
    }


def _tx(
    txn_id: int,
    amount: int,
    memo: str | None,
    day=date(2026, 6, 25),
    account: str | None = DEFAULT_ACCOUNT,
) -> dict:
    return {
        "id": txn_id,
        "txn_date": day,
        "amount_idr": amount,
        "description": memo,
        "account_number": account,
    }


# ── the admin guard ──────────────────────────────────────────────────────────────────────


def test_inbox_is_admin_only(mock_db_pool) -> None:
    resp = _client(mock_db_pool, OUTSIDER).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 403
    _pool, conn = mock_db_pool
    conn.fetch.assert_not_called()


def test_companies_is_admin_only(mock_db_pool) -> None:
    resp = _client(mock_db_pool, OUTSIDER).get(f"{BASE}/companies")
    assert resp.status_code == 403
    _pool, conn = mock_db_pool
    conn.fetch.assert_not_called()


def test_companies_lists_every_issuing_company_with_only_selects(mock_db_pool) -> None:
    from backend.services.invoicing.entities import ENTITIES

    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[[], []])
    resp = _client(mock_db_pool).get(f"{BASE}/companies")
    assert resp.status_code == 200
    assert [c["key"] for c in resp.json()] == list(ENTITIES)
    sqls = [c.args[0] for c in conn.fetch.await_args_list]
    assert len(sqls) == 2 and all(s.lstrip().upper().startswith("SELECT") for s in sqls)
    for name in ("execute", "fetchrow", "fetchval"):
        assert not getattr(conn, name).called, name


@pytest.mark.parametrize(("path", "body"), ACTIONS)
def test_the_three_actions_are_admin_only(mock_db_pool, path, body) -> None:
    with (
        patch.object(accounting_module.reconcile_service, "link_recorded", AsyncMock()) as a,
        patch.object(accounting_module.reconcile_service, "ignore_transaction", AsyncMock()) as b,
        patch.object(accounting_module.reconcile_service, "reopen_transaction", AsyncMock()) as c,
    ):
        resp = _client(mock_db_pool, OUTSIDER).post(f"{BASE}{path}", json=body)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Accounting access denied"}
    assert not (a.called or b.called or c.called)


# ── success path and identity ────────────────────────────────────────────────────────────


def test_link_passes_the_ids_and_the_lowercased_jwt_identity(mock_db_pool) -> None:
    link = AsyncMock(return_value=ActionResult(1, "manual", 77))
    with patch.object(accounting_module.reconcile_service, "link_recorded", link):
        resp = _client(mock_db_pool).post(f"{BASE}/link-recorded", json=ACTIONS[0][1])
    assert resp.status_code == 200
    assert resp.json() == {
        "bank_txn_id": 1,
        "reconciled_status": "manual",
        "reconciliation_log_id": 77,
    }
    kw = link.await_args.kwargs
    assert (kw["bank_txn_id"], kw["practice_id"], kw["invoice_id"], kw["linked_by"]) == (
        1,
        2,
        3,
        "admin@example.test",
    )


@pytest.mark.parametrize("answer", [None, True, False])
def test_link_passes_the_answer_to_the_payment_email_question(mock_db_pool, answer) -> None:
    link = AsyncMock(return_value=ActionResult(1, "manual", 77))
    body = {**ACTIONS[0][1], **({} if answer is None else {"send_emails": answer})}
    with patch.object(accounting_module.reconcile_service, "link_recorded", link):
        resp = _client(mock_db_pool).post(f"{BASE}/link-recorded", json=body)
    assert resp.status_code == 200
    assert link.await_args.kwargs["send_emails"] is answer


@pytest.mark.parametrize("answer", ["yes", 1, "true"])
def test_an_answer_that_is_not_a_json_boolean_is_422_and_reaches_no_link(
    mock_db_pool, answer
) -> None:
    link = AsyncMock()
    with patch.object(accounting_module.reconcile_service, "link_recorded", link):
        resp = _client(mock_db_pool).post(
            f"{BASE}/link-recorded", json={**ACTIONS[0][1], "send_emails": answer}
        )
    assert resp.status_code == 422
    link.assert_not_awaited()


def test_an_unanswered_link_that_asks_is_422_with_its_code(mock_db_pool) -> None:
    refusal = ReconcileError(
        accounting_module.reconcile_service.LINK_ASKS_EMAILS, "link_asks_emails"
    )
    with patch.object(
        accounting_module.reconcile_service, "link_recorded", AsyncMock(side_effect=refusal)
    ):
        resp = _client(mock_db_pool).post(f"{BASE}/link-recorded", json=ACTIONS[0][1])
    assert resp.status_code == 422
    assert resp.json()["code"] == "link_asks_emails"


def test_a_link_drops_the_payment_caches_and_a_refused_one_does_not(mock_db_pool) -> None:
    """K140: a link can start the case, so the CRM counts that a confirmation drops go too."""
    drop = AsyncMock()
    link = AsyncMock(side_effect=[ActionResult(1, "manual", 77), ReconcileError("refused")])
    with (
        patch.object(accounting_module.reconcile_service, "link_recorded", link),
        patch.object(accounting_module, "_invalidate_payment_caches", drop),
    ):
        for expected in (200, 422):
            resp = _client(mock_db_pool).post(f"{BASE}/link-recorded", json=ACTIONS[0][1])
            assert (resp.status_code, drop.await_count) == (expected, 1)


def test_ignore_passes_the_reason_and_identity(mock_db_pool) -> None:
    ign = AsyncMock(return_value=ActionResult(1, "ignored", 8))
    with patch.object(accounting_module.reconcile_service, "ignore_transaction", ign):
        resp = _client(mock_db_pool).post(f"{BASE}/ignore-transaction", json=ACTIONS[1][1])
    assert resp.status_code == 200
    assert resp.json() == {
        "bank_txn_id": 1,
        "reconciled_status": "ignored",
        "reconciliation_log_id": 8,
    }
    kw = ign.await_args.kwargs
    assert (kw["bank_txn_id"], kw["reason"], kw["ignored_by"]) == (
        1,
        "bukan klien",
        "admin@example.test",
    )


def test_reopen_passes_identity(mock_db_pool) -> None:
    reo = AsyncMock(return_value=ActionResult(1, "unmatched", 9))
    with patch.object(accounting_module.reconcile_service, "reopen_transaction", reo):
        resp = _client(mock_db_pool).post(f"{BASE}/reopen-transaction", json={"bank_txn_id": 1})
    assert resp.status_code == 200
    assert resp.json() == {
        "bank_txn_id": 1,
        "reconciled_status": "unmatched",
        "reconciliation_log_id": 9,
    }
    assert reo.await_args.kwargs["reopened_by"] == "admin@example.test"


# ── 422 mapping, fixed text, no echo (A6) ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "body", "target"),
    [
        (ACTIONS[0][0], ACTIONS[0][1], "link_recorded"),
        (ACTIONS[1][0], ACTIONS[1][1], "ignore_transaction"),
        (ACTIONS[2][0], ACTIONS[2][1], "reopen_transaction"),
    ],
)
def test_a_refusal_is_422_with_the_services_fixed_text(mock_db_pool, path, body, target) -> None:
    boom = AsyncMock(side_effect=ReconcileError("bank transaction 1 is not unmatched"))
    with patch.object(accounting_module.reconcile_service, target, boom):
        resp = _client(mock_db_pool).post(f"{BASE}{path}", json=body)
    assert resp.status_code == 422
    assert resp.json() == {"detail": "bank transaction 1 is not unmatched"}


def test_the_real_service_refusal_through_the_router_is_422_and_never_echoes_the_reason(
    mock_db_pool, caplog
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=None)  # no such bank transaction
    sentinel = "alasan-rahasia-contoh"
    with caplog.at_level(logging.DEBUG):
        resp = _client(mock_db_pool).post(
            f"{BASE}/ignore-transaction", json={"bank_txn_id": 41, "reason": sentinel}
        )
    assert resp.status_code == 422
    assert resp.json() == {"detail": "bank transaction 41 not found", "code": "not_found"}
    assert sentinel not in resp.text
    assert sentinel not in caplog.text
    conn.execute.assert_not_called()  # a refusal wrote nothing


def test_the_real_link_refusal_through_the_router_names_only_ids(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        side_effect=[
            {"direction": "credit", "reconciled_status": "unmatched", "amount_idr": 1},
            None,
        ]
    )
    resp = _client(mock_db_pool).post(
        f"{BASE}/link-recorded", json={"bank_txn_id": 5, "practice_id": 6, "invoice_id": 7}
    )
    assert resp.status_code == 422 and resp.json() == {"detail": "practice 6 not found"}
    conn.execute.assert_not_called()


# ── request bounds ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/link-recorded", {"practice_id": 2, "invoice_id": 3}),
        ("/link-recorded", {"bank_txn_id": 1}),
        ("/link-recorded", {"bank_txn_id": 1, "practice_id": 2}),
        ("/link-recorded", {"bank_txn_id": 0, "practice_id": 2, "invoice_id": 3}),
        ("/link-recorded", {"bank_txn_id": 1, "practice_id": 2**31, "invoice_id": 3}),
        ("/link-recorded", {"bank_txn_id": 2**63, "practice_id": 2, "invoice_id": 3}),
        ("/link-recorded", {"bank_txn_id": 1, "practice_id": 2, "invoice_id": 0}),
        ("/link-recorded", {"bank_txn_id": "one", "practice_id": 2, "invoice_id": 3}),
        ("/ignore-transaction", {"bank_txn_id": 1}),
        ("/ignore-transaction", {"reason": "bukan klien"}),
        ("/reopen-transaction", {}),
        ("/reopen-transaction", {"bank_txn_id": -4}),
    ],
)
def test_malformed_bodies_are_422_before_the_handler_runs(mock_db_pool, path, body) -> None:
    _pool, conn = mock_db_pool
    resp = _client(mock_db_pool).post(f"{BASE}{path}", json=body)
    assert resp.status_code == 422
    conn.fetchrow.assert_not_called()


@pytest.mark.parametrize(
    ("limit", "status"),
    [(0, 422), (1, 200), (200, 200), (500, 200), (1000, 200), (1001, 422), (-1, 422)],
)
def test_inbox_limit_bounds(mock_db_pool, limit, status) -> None:
    resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox?limit={limit}")
    assert resp.status_code == status


def test_inbox_default_limit_is_200_and_is_passed_to_the_query(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert conn.fetch.await_args_list[0].args[1] == 200
    _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox?limit=17")
    assert conn.fetch.await_args_list[4].args[1] == 17


# ── the inbox ────────────────────────────────────────────────────────────────────────────


def _inbox_conn(mock_db_pool, txns, open_pool, recorded_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[txns, open_pool, recorded_pool, []])


def test_inbox_names_the_payer_the_bank_line_carries(mock_db_pool) -> None:
    txns = [
        _tx(2, 4_000_000, "20260101CENAIDJA010O0000000001 BFS FR CENAIDJA UN CONTOH  KLIEN"),
        _tx(1, 4_000_000, "EMPN BILLING REFUND 820260101000001"),
    ]
    _inbox_conn(mock_db_pool, txns, [], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert [i["payer_name"] for i in items] == ["CONTOH KLIEN", ""]


def test_inbox_shows_a_permata_name_in_every_spelling_of_its_channel(mock_db_pool) -> None:
    glued = "PB DARI PT CONTOH USAHA BALINew PeB 14:11:36 laporan 0805000000000002"
    spaced = "PB DARI PT CONTOH USAHA BALI PeB 09:00:43 laporan 0897000000000001"
    _inbox_conn(mock_db_pool, [_tx(2, 4_000_000, glued), _tx(1, 4_000_000, spaced)], [], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert [i["payer_name"] for i in items] == ["PT CONTOH USAHA BALI", "PT CONTOH USAHA BALI"]


def test_a_long_run_of_spaces_does_not_stall_the_inbox(mock_db_pool) -> None:
    client = _client(mock_db_pool)
    line = "INCOMING SKN x/y/A" + " " * 40_000 + "!"

    def read() -> None:
        _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, line)], [], [])
        items = client.get(f"{BASE}/reconciliation-inbox").json()
        assert items[0]["payer_name"] == ""

    # 2 ms on 2026-12-16 (1.3 s with four other threads always busy); 21 s with the reader that
    # stalled the inbox in November, whose time grew with the square of the spaces.
    assert least_cpu_seconds(read) < 3.0


def test_the_payer_bound_leaves_matching_on_a_long_line_as_it_was(mock_db_pool) -> None:
    envelope = "20261204CENAIDJA010O0000000001 "
    line = envelope + "BFS FR CENAIDJA UN CONTOH KLIEN" + " " * 256 + "UNRELATED " * 20
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, line)], [_inv(11, "Contoh Klien")], [])
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert (item["light"], item["open_strong"], item["suggestion"]) == ("yellow", 0, None)
    assert item["description"] == line


def test_a_longer_envelope_line_shows_no_payer_typed_in_its_note(mock_db_pool) -> None:
    # Cut where the inbox cuts, the line would keep the note and lose the CIMB field that closes it.
    note = "CENAIDJA/LUMO NIVARI 7700" + "9" * 256
    line = f"20261204CENAIDJA010O0000000001 {note} BFS FR CENAIDJA UN ANA SARI"
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, line)], [_inv(11, "Contoh Klien")], [])
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert item["payer_name"] == ""


def test_a_payment_code_in_the_name_slot_is_not_shown_as_the_payer(mock_db_pool) -> None:
    code = "20261120SAHMIDJA010O0000000001 PY80000001 26112 BFS        FR SAHMIDJA UN PY80000001 261"
    named = "20261120CENAIDJA010O0000000002 BFS        FR CENAIDJA UN CONTOH PEMBAYAR"
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, code), _tx(2, 5_000_000, named)], [], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert {i["txn_id"]: i["payer_name"] for i in items} == {1: "", 2: "CONTOH PEMBAYAR"}
    assert {i["txn_id"]: i["description"] for i in items} == {1: code, 2: named}


def test_a_line_as_long_as_the_longest_real_one_names_its_whole_payer(mock_db_pool) -> None:
    tail = " BFS FR CENAIDJA UN CONTOH PEMBAYAR"
    line = "20260101CENAIDJA010O0000000001" + " " * (112 - 30 - len(tail)) + tail
    assert len(line) == 112
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, line)], [], [])
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert item["payer_name"] == "CONTOH PEMBAYAR"


def test_inbox_shape_and_each_light(mock_db_pool) -> None:
    txns = [
        _tx(4, 4_000_000, "TRF CONTOH KLIEN"),  # one strong open, none recorded -> green
        _tx(3, 7_000_000, "TRF Pembayar Lain"),  # strong recorded only -> recorded
        _tx(2, 4_000_000, "TRF Zzzz"),  # candidates without name evidence -> yellow
        _tx(1, 123_457, None),  # nothing fits -> red, null memo tolerated
    ]
    open_pool = [_inv(11, "Contoh Klien"), _inv(12, "Orang Lain")]
    recorded_pool = [_inv(21, "Pembayar Lain", 7_000_000)]
    _inbox_conn(mock_db_pool, txns, open_pool, recorded_pool)
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=True)
    ) as check:
        resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    check.assert_awaited_once_with(
        mock_db_pool[1], invoice_id=21, practice_id=210, transfer_idr=7_000_000
    )
    assert resp.status_code == 200
    items = resp.json()
    assert [i["txn_id"] for i in items] == [4, 3, 2, 1]  # the query's order is kept (newest first)
    assert [i["light"] for i in items] == ["green", "recorded", "yellow", "red"]
    for i in items:
        assert set(i) == {
            "txn_id",
            "txn_date",
            "amount_idr",
            "applied_idr",
            "description",
            "payer_name",
            "company_key",
            "light",
            "open_candidates",
            "open_strong",
            "recorded_candidates",
            "recorded_strong",
            "other_company_candidates",
            "suggestion",
        }
    green, recorded, yellow, red = items
    assert green["txn_date"] == "2026-06-25" and green["amount_idr"] == 4_000_000
    assert (
        green["open_candidates"],
        green["open_strong"],
        green["recorded_candidates"],
        green["recorded_strong"],
    ) == (2, 1, 0, 0)
    assert green["suggestion"]["invoice_id"] == 11
    assert set(green["suggestion"]) == {
        "invoice_id",
        "practice_id",
        "client_name",
        "invoice_amount_idr",
        "confidence",
        "reasons",
        "amount_delta_idr",
        "likely_withheld",
        "invoice_number",
        "invoice_issued_at",
        "service_name",
        "paid_idr",
        "balance_idr",
        "fx_tolerance_idr",
        "case_waits",
    }
    assert (
        recorded["recorded_candidates"],
        recorded["recorded_strong"],
        recorded["open_candidates"],
    ) == (1, 1, 0)
    assert recorded["suggestion"]["invoice_id"] == 21
    assert (
        yellow["suggestion"] is None
        and yellow["open_candidates"] == 2
        and yellow["open_strong"] == 0
    )
    assert red["suggestion"] is None and red["description"] == "" and red["open_candidates"] == 0


def test_a_partly_applied_transfer_is_never_read_as_to_link(mock_db_pool) -> None:
    # The link refuses a transfer with a standing confirmation: no question is even asked.
    tx = {**_tx(1, 5_000_000, "TRF Contoh Klien"), "applied_idr": 1_000_000}
    _inbox_conn(mock_db_pool, [tx], [], [_inv(1, "Contoh Klien")])
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=True)
    ) as check:
        (item,) = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert (item["light"], item["suggestion"]) == ("yellow", None)
    assert item["recorded_strong"] == 1
    check.assert_not_awaited()


def test_the_same_question_is_asked_once_for_transfers_of_the_same_amount(mock_db_pool) -> None:
    txns = [_tx(i, 4_000_000, "TRF Contoh Klien") for i in (2, 1)]
    _inbox_conn(mock_db_pool, txns, [], [_inv(1, "Contoh Klien")])
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=False)
    ) as check:
        items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert [(i["light"], i["suggestion"]) for i in items] == [("yellow", None)] * 2
    check.assert_awaited_once()


def test_an_invoice_beyond_the_twenty_the_panel_shows_is_never_suggested(mock_db_pool) -> None:
    """Twenty-one equals and only the farthest can take the transfer: the row is "To choose"."""
    invoices = [_inv(1, "Contoh Klien", gen=datetime(2026, 5, 26))]
    invoices += [_inv(i, "Contoh Klien", gen=datetime(2026, 6, 26 - i)) for i in range(2, 22)]
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, "TRF Contoh Klien")], [], invoices)

    async def only_the_first_id(_conn, *, invoice_id, practice_id, transfer_idr):
        return SimpleNamespace(allowed=invoice_id == 1)

    with patch.object(accounting_module, "link_outcome", side_effect=only_the_first_id) as check:
        (item,) = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert (item["light"], item["suggestion"], item["recorded_strong"]) == ("yellow", None, 21)
    check.assert_not_awaited()


@pytest.mark.parametrize("allowed", [True, False])
def test_recorded_inbox_requires_one_allowed_link(mock_db_pool, allowed):
    tx = _tx(1, 4_000_000, "TRF Contoh Klien")
    invoices = [_inv(i, "Contoh Klien") for i in (3, 2, 1)]
    _inbox_conn(mock_db_pool, [tx], [], invoices)
    outcomes = [None, SimpleNamespace(allowed=allowed), None]
    with patch.object(accounting_module, "link_outcome", side_effect=outcomes) as check:
        response = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert response.status_code == 200
    (item,) = response.json()
    assert item["light"] == ("recorded" if allowed else "yellow")
    suggestion = item["suggestion"]
    if allowed:
        assert suggestion["invoice_id"] == 2
    else:
        assert suggestion is None
    assert item["recorded_candidates"] == item["recorded_strong"] == 3
    checked = (1, 2, 3)
    assert check.await_args_list == [
        call(mock_db_pool[1], invoice_id=i, practice_id=i * 10, transfer_idr=4_000_000)
        for i in checked
    ]


@pytest.mark.parametrize("count", [2, 20, 21])
def test_recorded_inbox_does_not_pick_between_possible_links(mock_db_pool, count):
    txns = [_tx(i, 4_000_000, "TRF Contoh Klien") for i in (2, 1)]
    invoices = [_inv(i, "Contoh Klien") for i in range(count, 0, -1)]
    _inbox_conn(mock_db_pool, txns, [], invoices)
    with patch.object(
        accounting_module, "link_outcome", return_value=SimpleNamespace(allowed=True)
    ) as check:
        response = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert response.status_code == 200
    assert [(r["light"], r["suggestion"], r["recorded_strong"]) for r in response.json()] == [
        ("yellow", None, count),
        ("yellow", None, count),
    ]
    # The second eligible link proves ambiguity. Never infer uniqueness from a cut list.
    assert check.await_count == (0 if count > 20 else 2)


@pytest.mark.parametrize("count", [20, 21])
def test_one_linkable_invoice_requires_the_whole_strong_list(mock_db_pool, count):
    _inbox_conn(
        mock_db_pool,
        [_tx(1, 4_000_000, "TRF Contoh Klien")],
        [],
        [_inv(i, "Contoh Klien") for i in range(1, count + 1)],
    )
    outcomes = [SimpleNamespace(allowed=i == 1) for i in range(1, count + 1)]
    with patch.object(accounting_module, "link_outcome", side_effect=outcomes) as check:
        (item,) = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    if count == 20:
        assert item["light"] == "recorded" and item["suggestion"]["invoice_id"] == 1
        assert check.await_count == 20
    else:
        assert (item["light"], item["suggestion"]) == ("yellow", None)
        check.assert_not_awaited()


def test_inbox_handler_issues_only_selects_and_asks_for_credits_unmatched_newest_first(
    mock_db_pool,
) -> None:
    _inbox_conn(mock_db_pool, [], [], [])
    _pool, conn = mock_db_pool
    assert _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox?limit=9").json() == []
    for name in ("execute", "fetchrow", "fetchval"):
        assert not getattr(conn, name).called, name
    sqls = [c.args[0] for c in conn.fetch.await_args_list]
    assert len(sqls) == 4 and all(s.lstrip().upper().startswith("SELECT") for s in sqls)
    first = " ".join(sqls[0].split())
    assert "bt.direction = 'credit' AND bt.reconciled_status = 'unmatched'" in first
    assert "ORDER BY bt.txn_date DESC, bt.id DESC LIMIT $1" in first
    assert "LEFT JOIN bank_statements bs ON bs.id = bt.statement_id" in first
    assert "<> 'paid'" in sqls[1] and "= 'paid'" in sqls[2] and "<> 'paid'" not in sqls[2]
    conn.transaction.assert_not_called()  # no transaction is opened by the read route


def test_each_inbox_transfer_names_the_company_whose_account_received_it(mock_db_pool) -> None:
    from backend.services.invoicing.entities import ENTITIES

    keys = list(ENTITIES)
    first, second = ENTITIES[keys[0]], ENTITIES[keys[1]]
    txns = [
        # the statement's number carries a currency suffix, the company's has none
        _tx(3, 1_000_000, "x", account=f"{first.bank_account_number}-IDR"),
        # the company's number has dashes or spaces the statement's has not, or the reverse
        _tx(
            2, 1_000_000, "x", account="".join(c for c in second.bank_account_number if c.isdigit())
        ),
        _tx(1, 1_000_000, "x", account="999000111"),  # an account no company owns
        _tx(0, 1_000_000, "x", account=None),  # a statement without an account number
        # a company's digits inside a longer number are another account, never that company
        _tx(5, 1_000_000, "x", account=f"9{first.bank_account_number}"),
        _tx(6, 1_000_000, "x", account=f"{first.bank_account_number}9"),
    ]
    _inbox_conn(mock_db_pool, txns, [], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert [i["company_key"] for i in items] == [
        first.key,
        second.key,
        "account:999000111",
        "other",
        f"account:{''.join(c for c in f'9{first.bank_account_number}' if c.isdigit())}",
        f"account:{''.join(c for c in f'{first.bank_account_number}9' if c.isdigit())}",
    ]


def test_inbox_classification_runs_off_the_event_loop(mock_db_pool, monkeypatch) -> None:
    import asyncio

    calls: list[object] = []
    original = asyncio.to_thread

    async def spy(func, *args, **kwargs):
        calls.append(func)
        return await original(func, *args, **kwargs)

    monkeypatch.setattr(accounting_module.asyncio, "to_thread", spy)
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, "x")], [_inv(1, "Contoh Klien")], [])
    resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    assert calls == [build_payer_memory, accounting_module._classify_inbox]


# ── A7: what exists does not change ──────────────────────────────────────────────────────


def test_match_candidates_keeps_its_fields_and_gains_recorded_candidates(
    mock_db_pool, monkeypatch
) -> None:
    async def fake_link_outcome(_conn, *, invoice_id, practice_id, transfer_idr):
        assert (invoice_id, practice_id, transfer_idr) == (21, 210, 4_000_000)
        return SimpleNamespace(
            allowed=True,
            fx_idr=1_459,
            excess_idr=None,
            attached_idr=Decimal("1500000"),
            cash_idr=Decimal("250000"),
        )

    monkeypatch.setattr("backend.app.routers.accounting.link_outcome", fake_link_outcome)

    async def fake_link_asks_emails(_conn, *, practice_id, invoice_id, transfer_idr, pos):
        assert (practice_id, invoice_id, transfer_idr, pos.fx_idr) == (210, 21, 4_000_000, 1_459)
        return True

    monkeypatch.setattr("backend.app.routers.accounting.link_asks_emails", fake_link_asks_emails)
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "TRF Contoh Klien",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[_inv(11, "Contoh Klien")], [_inv(21, "Contoh Klien")], []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {
        "txn_id",
        "transfer_amount_idr",
        "candidates",
        "recorded_candidates",
        "recorded_cut",
        "recorded_same_amount",
        "open_same_amount",
    }
    assert body["recorded_cut"] is False
    # The one paid invoice is of the amount (exact), so the whole-ranking count is 1.
    assert body["recorded_same_amount"] == 1
    assert body["open_same_amount"] == 1
    assert (body["txn_id"], body["transfer_amount_idr"]) == (3, 4_000_000)
    assert body["candidates"] == [
        {
            "invoice_id": 11,
            "practice_id": 110,
            "client_name": "Contoh Klien",
            "invoice_amount_idr": 4_000_000,
            "confidence": 0.95,
            "reasons": ["exact amount match", "payer name ~ client (100%)"],
            "amount_delta_idr": 0,
            "likely_withheld": False,
            "invoice_number": None,
            "invoice_issued_at": "2026-06-20T00:00:00",
            "service_name": None,
            "paid_idr": 0,
            "balance_idr": 4_000_000,
            "fx_tolerance_idr": 80_000,
            "case_waits": False,
        }
    ]
    assert body["recorded_candidates"] == [
        {
            **body["candidates"][0],
            "invoice_id": 21,
            "practice_id": 210,
            # what linking this transfer would do, from the calculation link_recorded runs
            "link_allowed": True,
            "link_fx_idr": 1_459,
            "link_excess_idr": None,
            "link_attached_idr": 1_750_000,
            # the panel asks the 'payment received' question before this link
            "link_asks_emails": True,
        }
    ]
    sqls = [c.args[0] for c in conn.fetch.await_args_list]
    assert "<> 'paid'" in sqls[0] and "= 'paid'" in sqls[1] and "<> 'paid'" not in sqls[1]


def test_a_transfer_with_confirmations_is_never_asked_about(mock_db_pool, monkeypatch) -> None:
    """link_recorded refuses a transfer with confirmations before anything else, so the panel
    asks no 'payment received' question for it, whatever its remainder would do."""

    async def fake_link_outcome(_conn, *, invoice_id, practice_id, transfer_idr):
        assert transfer_idr == 4_000_000  # the remainder
        return SimpleNamespace(
            allowed=True,
            fx_idr=None,
            excess_idr=None,
            attached_idr=Decimal(0),
            cash_idr=Decimal(0),
        )

    asks = AsyncMock(return_value=True)
    monkeypatch.setattr("backend.app.routers.accounting.link_outcome", fake_link_outcome)
    monkeypatch.setattr("backend.app.routers.accounting.link_asks_emails", asks)
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_500_000,
            "applied_idr": 500_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "TRF Contoh Klien",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[], [_inv(21, "Contoh Klien")], []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    [paid] = resp.json()["recorded_candidates"]
    assert (paid["link_allowed"], paid["link_asks_emails"]) == (True, False)
    asks.assert_not_awaited()


def test_match_candidates_recorded_list_is_empty_when_nothing_is_recorded(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 5,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "",
        }
    )
    conn.fetch = AsyncMock(return_value=[])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    assert body["candidates"] == [] and body["recorded_candidates"] == []


# ── A8: ids are integers ─────────────────────────────────────────────────────────────────

_ID_BODIES = {
    "/link-recorded": {"bank_txn_id": 1, "practice_id": 2, "invoice_id": 3},
    "/ignore-transaction": {"bank_txn_id": 1, "reason": "bukan klien"},
    "/reopen-transaction": {"bank_txn_id": 1},
}
_BAD_IDS = [True, "5", 5.0, 5.5, None, [5], False]


@pytest.mark.parametrize(
    ("path", "field"),
    [(p, f) for p, body in _ID_BODIES.items() for f in body if f.endswith("_id")],
)
@pytest.mark.parametrize("bad", _BAD_IDS, ids=repr)
def test_an_id_that_is_not_a_json_integer_is_422_and_reaches_no_action(
    mock_db_pool, path, field, bad
) -> None:
    _pool, conn = mock_db_pool
    body = {**_ID_BODIES[path], field: bad}
    with (
        patch.object(accounting_module.reconcile_service, "link_recorded", AsyncMock()) as a,
        patch.object(accounting_module.reconcile_service, "ignore_transaction", AsyncMock()) as b,
        patch.object(accounting_module.reconcile_service, "reopen_transaction", AsyncMock()) as c,
    ):
        resp = _client(mock_db_pool).post(f"{BASE}{path}", json=body)
    assert resp.status_code == 422
    assert not (a.called or b.called or c.called)
    conn.fetchrow.assert_not_called()


def test_a_raw_float_with_a_zero_fraction_is_not_an_integer(mock_db_pool) -> None:
    resp = _client(mock_db_pool).post(
        f"{BASE}/reopen-transaction",
        content=b'{"bank_txn_id": 5.0}',
        headers={"Content-Type": "application/json"},
    )
    assert resp.status_code == 422


# ── A2/A6: the reason is validated by the service, with fixed text, and never leaked ─────

_SENTINEL = "alasan-rahasia-contoh"
_REFUSAL = "reason must be 3 to 200 printable characters"


@pytest.mark.parametrize(
    "reason",
    [
        "   ",
        "ab",
        "x" * 201,
        "abc\u0000def",
        "\u0007bell",
        _SENTINEL + "\u0000",
        _SENTINEL * 20,
        "x" * 100 + "   " + "y" * 101,
    ],
)
def test_an_unfit_reason_is_422_with_the_fixed_text_and_is_never_echoed_or_logged(
    mock_db_pool, caplog, reason
) -> None:
    _pool, conn = mock_db_pool
    with caplog.at_level(logging.DEBUG):
        resp = _client(mock_db_pool).post(
            f"{BASE}/ignore-transaction", json={"bank_txn_id": 1, "reason": reason}
        )
    assert resp.status_code == 422
    assert resp.json() == {"detail": _REFUSAL}
    assert _SENTINEL not in resp.text and _SENTINEL not in caplog.text
    conn.execute.assert_not_called()


def test_a_lone_surrogate_reason_is_refused_with_the_fixed_text(mock_db_pool, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        resp = _client(mock_db_pool).post(
            f"{BASE}/ignore-transaction",
            content=b'{"bank_txn_id": 1, "reason": "ab\\ud800cd"}',
            headers={"Content-Type": "application/json"},
        )
    assert resp.status_code == 422
    assert resp.json() == {"detail": _REFUSAL}


def test_the_reason_field_has_no_declared_length_or_pattern() -> None:
    field = accounting_module.IgnoreTransactionRequest.model_fields["reason"]
    assert field.metadata == [] and field.annotation is str


def test_a_trimmed_reason_of_200_is_accepted_and_the_trimmed_text_is_stored(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={"direction": "credit", "reconciled_status": "unmatched", "amount_idr": 1}
    )
    conn.fetchval = AsyncMock(return_value=33)
    reason = "  " + "x" * 200 + "  "
    resp = _client(mock_db_pool).post(
        f"{BASE}/ignore-transaction", json={"bank_txn_id": 1, "reason": reason}
    )
    assert resp.status_code == 200 and resp.json()["reconciliation_log_id"] == 33
    assert conn.fetchval.await_args.args[-1] == "x" * 200  # the note is the trimmed text


# ── A6: an unexpected failure is a 500 with fixed text, the type name only in the log ────


class _DriverError(Exception):
    pass


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ("/link-recorded", "link_recorded"),
        ("/ignore-transaction", "ignore_transaction"),
        ("/reopen-transaction", "reopen_transaction"),
    ],
)
def test_an_unexpected_failure_is_500_fixed_text_and_logs_only_the_type_name(
    mock_db_pool, caplog, path, target
) -> None:
    boom = AsyncMock(side_effect=_DriverError(f"duplicate key value {_SENTINEL} (id)=(5)"))
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(accounting_module.reconcile_service, target, boom),
    ):
        resp = _client(mock_db_pool).post(f"{BASE}{path}", json=_ID_BODIES[path])
    assert resp.status_code == 500
    assert resp.json() == {"detail": "reconciliation action could not be completed"}
    assert _SENTINEL not in resp.text and _SENTINEL not in caplog.text
    assert "_DriverError" in caplog.text
    assert [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_a_refusal_is_still_422_not_500(mock_db_pool) -> None:
    boom = AsyncMock(side_effect=ReconcileError("bank transaction 1 not found"))
    with patch.object(accounting_module.reconcile_service, "reopen_transaction", boom):
        resp = _client(mock_db_pool).post(f"{BASE}/reopen-transaction", json={"bank_txn_id": 1})
    assert resp.status_code == 422


# ── L7/A7: a non-finite stored amount never makes a route fail ───────────────────────────


@pytest.mark.parametrize(
    "bad", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity"), float("nan"), float("inf")]
)
def test_a_non_finite_invoice_amount_is_zero_in_the_inbox_and_in_match_candidates(
    mock_db_pool, bad
) -> None:
    _pool, conn = mock_db_pool
    rows = [_inv(11, "Contoh Klien", amount=bad), _inv(12, "Contoh Klien")]
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, "TRF Contoh Klien")], rows, [])
    resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200
    item = resp.json()[0]
    assert (item["open_candidates"], item["suggestion"]["invoice_id"]) == (1, 12)

    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "TRF Contoh Klien",
        }
    )
    conn.fetch = AsyncMock(side_effect=[rows, [_inv(21, "Contoh Klien", amount=bad)], []])
    resp = _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    assert resp.status_code == 200
    body = resp.json()
    assert [c["invoice_id"] for c in body["candidates"]] == [12]
    assert body["recorded_candidates"] == []


def test_a_null_invoice_amount_is_zero_too(mock_db_pool) -> None:
    _inbox_conn(mock_db_pool, [_tx(1, 4_000_000, "x")], [_inv(11, "Contoh Klien", amount=None)], [])
    resp = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox")
    assert resp.status_code == 200 and resp.json()[0]["light"] == "red"


@pytest.mark.parametrize(
    ("given", "stored"),
    [("a\nb c", "a b c"), ("bunga   bank", "bunga bank"), ("\t x\u00a0\u00a0y ", "x y")],
)
def test_whitespace_runs_collapse_to_one_space_and_that_text_is_stored(
    mock_db_pool, given, stored
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={"direction": "credit", "reconciled_status": "unmatched", "amount_idr": 1}
    )
    conn.fetchval = AsyncMock(return_value=33)
    resp = _client(mock_db_pool).post(
        f"{BASE}/ignore-transaction", json={"bank_txn_id": 1, "reason": given}
    )
    assert resp.status_code == 200
    assert conn.fetchval.await_args.args[-1] == stored


# ── A6: obtaining the connection is inside the guarded block ─────────────────────────────


@pytest.mark.parametrize("path", list(_ID_BODIES))
def test_a_pool_failure_is_the_fixed_500_and_is_logged_by_type_name_only(
    mock_db_pool, caplog, path
) -> None:
    pool, _conn = mock_db_pool

    def boom():
        raise _DriverError(f"connection to server failed {_SENTINEL}")

    pool.acquire = boom
    with caplog.at_level(logging.DEBUG):
        resp = _client(mock_db_pool).post(f"{BASE}{path}", json=_ID_BODIES[path])
    assert resp.status_code == 500
    assert resp.json() == {"detail": "reconciliation action could not be completed"}
    assert _SENTINEL not in resp.text and _SENTINEL not in caplog.text
    assert "_DriverError" in caplog.text


# ── the lights see an invoice amount truncated to whole rupiah, never rounded ────────────


def test_the_cents_of_an_invoice_amount_are_truncated_in_the_classifier_and_in_match_candidates(
    mock_db_pool,
) -> None:
    _pool, conn = mock_db_pool
    cents = Decimal("4000000.99")
    _inbox_conn(
        mock_db_pool,
        [_tx(1, 4_000_000, "TRF Contoh Klien")],
        [_inv(11, "Contoh Klien", amount=cents)],
        [],
    )
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert item["light"] == "green"
    assert item["suggestion"]["invoice_amount_idr"] == 4_000_000  # not 4,000,001
    assert item["suggestion"]["amount_delta_idr"] == 0

    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "TRF Contoh Klien",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[_inv(11, "Contoh Klien", amount=cents)], [], []])
    cand = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()["candidates"][0]
    assert (cand["invoice_amount_idr"], cand["amount_delta_idr"]) == (4_000_000, 0)


# ── candidate identity: invoice number, issue date, service (spec I1, I2) ────────────────

IDENTITY_KEYS = {"invoice_number", "invoice_issued_at", "service_name"}


def _inv_id(invoice_id: int, name: str, **identity) -> dict:
    return {**_inv(invoice_id, name), **identity}


def test_identity_keys_are_in_every_candidate_of_both_routes_and_in_the_suggestion(
    mock_db_pool,
) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "TRF Contoh Klien",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[_inv(11, "Contoh Klien")], [_inv(21, "Contoh Klien")], []])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    for c in body["candidates"] + body["recorded_candidates"]:
        assert IDENTITY_KEYS <= set(c)

    _pool, conn = mock_db_pool
    conn.fetch = AsyncMock(
        side_effect=[
            [_tx(1, 4_000_000, "TRF Contoh Klien")],
            [_inv(11, "Contoh Klien")],
            [],
            [],
        ]
    )
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert IDENTITY_KEYS <= set(item["suggestion"])


def test_null_sources_yield_three_nulls_and_values_pass_through(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "",
        }
    )
    nulls = _inv_id(11, "Contoh A", invoice_number=None, service_name=None)
    nulls["generated_at"] = None
    full = _inv_id(
        12, "Contoh B", invoice_number="INV-000000-00001", service_name="Example service"
    )
    conn.fetch = AsyncMock(side_effect=[[nulls, full], [], []])
    cands = {
        c["invoice_id"]: c
        for c in _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()["candidates"]
    }
    assert [cands[11][k] for k in sorted(IDENTITY_KEYS)] == [None, None, None]
    assert cands[12]["invoice_number"] == "INV-000000-00001"
    assert cands[12]["invoice_issued_at"] == "2026-06-20T00:00:00"
    assert cands[12]["service_name"] == "Example service"


def test_a_row_without_the_new_columns_still_yields_nulls(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    row = _inv(11, "Contoh A")
    conn.fetchrow = AsyncMock(
        return_value={
            "id": 3,
            "txn_date": date(2026, 6, 25),
            "amount_idr": 4_000_000,
            "direction": "credit",
            "reconciled_status": "unmatched",
            "account_number": DEFAULT_ACCOUNT,
            "description": "",
        }
    )
    conn.fetch = AsyncMock(side_effect=[[row], [], []])
    cand = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()["candidates"][0]
    assert (cand["invoice_number"], cand["service_name"]) == (None, None)


def _txn_row() -> dict:
    return {
        "id": 3,
        "txn_date": date(2026, 6, 25),
        "amount_idr": 4_000_000,
        "direction": "credit",
        "reconciled_status": "unmatched",
        "account_number": DEFAULT_ACCOUNT,
        "description": "",
    }


def test_candidates_of_equal_confidence_keep_the_order_of_the_pool_rows_given(
    mock_db_pool,
) -> None:
    """Three tied rows whose numbers are 5, 9, 1 in pool order: an ascending or a descending
    tie-break by number would reorder them. This pins the matcher's handling of the rows it is
    given; it does not make the database's row order deterministic."""
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn_row())
    rows = [
        _inv_id(31, "Contoh A", invoice_number="INV-000000-00005"),
        _inv_id(32, "Contoh A", invoice_number="INV-000000-00009"),
        _inv_id(33, "Contoh A", invoice_number="INV-000000-00001"),
    ]
    conn.fetch = AsyncMock(side_effect=[rows, [], []])
    body = _client(mock_db_pool).get(f"{BASE}/match-candidates/3").json()
    assert [c["invoice_id"] for c in body["candidates"]] == [31, 32, 33]


_POOL_SQL_HEAD = (
    "SELECT i.id AS invoice_id, i.practice_id, p.client_id, p.status AS practice_status, i.amount_idr, i.generated_at, "
    "COALESCE(i.pph_expected_idr, 0) AS pph_expected_idr, c.full_name AS client_name, "
    "billed.company_name AS bill_to_company, i.invoice_number, pt.name AS service_name, i.issuer_entity_key, "
    "GREATEST(COALESCE(i.paid_amount_idr, 0), COALESCE(p.paid_amount, 0)) AS paid_idr "
    "FROM invoices i JOIN practices p ON i.practice_id = p.id "
    "LEFT JOIN practice_types pt ON pt.id = p.practice_type_id "
    "LEFT JOIN clients c ON p.client_id = c.id "
    "LEFT JOIN companies billed ON billed.id = p.invoice_company_id "
)


def test_each_pool_query_is_pinned_in_full(mock_db_pool) -> None:
    _pool, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=_txn_row())
    conn.fetch = AsyncMock(side_effect=[[], [], []])
    _client(mock_db_pool).get(f"{BASE}/match-candidates/3")
    open_sql, recorded_sql, history_sql = [" ".join(c.args[0].split()) for c in conn.fetch.await_args_list]
    assert "bt.reconciled_status IN ('matched', 'manual')" in history_sql
    assert open_sql == _POOL_SQL_HEAD + (
        "WHERE COALESCE(p.payment_status, 'unpaid') <> 'paid'"
        " AND p.status IS DISTINCT FROM 'cancelled'"
    )
    assert recorded_sql == (
        _POOL_SQL_HEAD + "WHERE COALESCE(p.payment_status, 'unpaid') = 'paid' AND NOT EXISTS ( "
        "SELECT 1 FROM weekly_cashout wc WHERE wc.linked_practice_id=p.id AND wc.direction='in' "
        "AND wc.type='invoice_payment' AND wc.reversed_by_id IS NULL GROUP BY wc.linked_practice_id "
        "HAVING bool_or(wc.payment_method='cash') AND sum(wc.amount_idr) >= i.amount_idr "
        "- COALESCE(i.pph_expected_idr, 0) )"
    )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("invoice_number", "INV-000000-00001"),
        ("invoice_issued_at", "2026-01-10"),
        ("service_name", "Example service"),
    ],
)
def test_the_matcher_carries_each_identity_value_from_the_pool_row_to_the_candidate(
    field, value
) -> None:
    from backend.services.accounting.matcher import OpenInvoice, rank_candidates

    inv = OpenInvoice(
        invoice_id=1,
        practice_id=2,
        client_name="Contoh A",
        amount_idr=4_000_000,
        generated_at=date(2026, 6, 20),
        **{field: value},
    )
    (cand,) = rank_candidates(
        transfer_amount_idr=4_000_000,
        transfer_date=date(2026, 6, 25),
        payer_memo="",
        open_invoices=[inv],
    )
    assert getattr(cand, field) == value


# ── outgoings (owner 2026-11-21: the debits are justified too) ───────────────────────────


def test_outgoings_is_admin_only(mock_db_pool) -> None:
    resp = _client(mock_db_pool, OUTSIDER).get(f"{BASE}/outgoings")
    assert resp.status_code == 403
    _pool, conn = mock_db_pool
    conn.fetch.assert_not_called()


def test_outgoings_returns_the_service_reading_with_the_limit(mock_db_pool) -> None:
    reading = {"items": [], "by_kind": [], "n": 0, "total_idr": 0}
    with patch.object(accounting_module, "load_outgoings", AsyncMock(return_value=reading)) as load:
        resp = _client(mock_db_pool).get(f"{BASE}/outgoings", params={"limit": 50})
    assert resp.status_code == 200
    assert resp.json() == reading
    assert load.await_args.kwargs == {"limit": 50, "state": "to_justify", "month": None, "since": None}


@pytest.mark.parametrize("limit", [0, 5001])
def test_outgoings_refuses_a_limit_out_of_range(mock_db_pool, limit) -> None:
    resp = _client(mock_db_pool).get(f"{BASE}/outgoings", params={"limit": limit})
    assert resp.status_code == 422


# ── owner rule (b): undo a confirmation of today ─────────────────────────────────────────


def test_undo_is_admin_only(mock_db_pool) -> None:
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", AsyncMock()) as u:
        resp = _client(mock_db_pool, OUTSIDER).post(
            f"{BASE}/undo-confirmation", json={"bank_txn_id": 1}
        )
    assert resp.status_code == 403
    assert not u.called


def test_undo_passes_the_id_and_the_lowercased_identity(mock_db_pool) -> None:
    undo = AsyncMock(return_value=ActionResult(1, "unmatched", 12))
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", undo):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json={"bank_txn_id": 1})
    assert resp.status_code == 200
    assert resp.json() == {
        "bank_txn_id": 1,
        "reconciled_status": "unmatched",
        "reconciliation_log_id": 12,
    }
    assert undo.await_args.kwargs == {"bank_txn_id": 1, "undone_by": "admin@example.test"}


def test_undo_refusal_is_422_with_the_services_text(mock_db_pool) -> None:
    boom = AsyncMock(side_effect=ReconcileError("bank transaction 1 is not confirmed"))
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", boom):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json={"bank_txn_id": 1})
    assert (resp.status_code, resp.json()) == (
        422,
        {"detail": "bank transaction 1 is not confirmed"},
    )


def test_undo_refusal_with_a_code_carries_it_beside_the_unchanged_text(mock_db_pool) -> None:
    boom = AsyncMock(side_effect=ReconcileError("this payment started the case on 2026-11-20", "started_case"))
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", boom):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json={"log_id": 9})
    assert (resp.status_code, resp.json()) == (
        422,
        {"detail": "this payment started the case on 2026-11-20", "code": "started_case"},
    )
    assert boom.await_args.kwargs == {"log_id": 9, "undone_by": "admin@example.test"}


@pytest.mark.parametrize("body", [{}, {"bank_txn_id": 1, "log_id": 2}, {"log_id": True}])
def test_undo_names_the_transfer_or_the_confirmation_not_both_and_not_neither(
    mock_db_pool, body
) -> None:
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", AsyncMock()) as u:
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json=body)
    assert resp.status_code == 422
    assert not u.called


@pytest.mark.parametrize("body", [{"bank_txn_id": 1}, {"log_id": 9}])
def test_a_successful_undo_invalidates_the_payment_caches_a_refused_one_does_not(
    mock_db_pool, body
) -> None:
    with (
        patch.object(
            accounting_module.reconcile_service,
            "undo_confirmation",
            AsyncMock(return_value=ActionResult(None if "log_id" in body else 1, "unmatched", 12)),
        ),
        patch.object(accounting_module, "_invalidate_payment_caches", AsyncMock()) as invalidate,
    ):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json=body)
    assert resp.status_code == 200
    invalidate.assert_awaited_once()
    refused = AsyncMock(side_effect=ReconcileError("x", "started_case"))
    with (
        patch.object(accounting_module.reconcile_service, "undo_confirmation", refused),
        patch.object(accounting_module, "_invalidate_payment_caches", AsyncMock()) as invalidate,
    ):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json=body)
    assert resp.status_code == 422
    invalidate.assert_not_awaited()


def test_an_outgoing_undo_refusal_carries_its_code(mock_db_pool) -> None:
    boom = AsyncMock(
        side_effect=OutgoingError(409, "this debit has no justification to undo", "nothing_to_undo")
    )
    with patch.object(accounting_module, "undo_justification", boom):
        resp = _client(mock_db_pool).post(f"{BASE}/outgoings/1/undo")
    assert (resp.status_code, resp.json()) == (
        409,
        {"detail": "this debit has no justification to undo", "code": "nothing_to_undo"},
    )


def test_undo_unexpected_failure_is_500_fixed_text(mock_db_pool, caplog) -> None:
    boom = AsyncMock(side_effect=_DriverError(f"duplicate key value {_SENTINEL} (id)=(5)"))
    with (
        caplog.at_level(logging.DEBUG),
        patch.object(accounting_module.reconcile_service, "undo_confirmation", boom),
    ):
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json={"bank_txn_id": 1})
    assert resp.status_code == 500
    assert resp.json() == {"detail": "reconciliation action could not be completed"}
    assert _SENTINEL not in resp.text and _SENTINEL not in caplog.text


@pytest.mark.parametrize("bad", _BAD_IDS, ids=repr)
def test_undo_id_that_is_not_a_json_integer_is_422(mock_db_pool, bad) -> None:
    with patch.object(accounting_module.reconcile_service, "undo_confirmation", AsyncMock()) as u:
        resp = _client(mock_db_pool).post(f"{BASE}/undo-confirmation", json={"bank_txn_id": bad})
    assert resp.status_code == 422
    assert not u.called


# ── owner 2026-11-22: justify a debit ────────────────────────────────────────────────────


def test_outgoings_passes_the_state_filter_and_refuses_an_unknown_one(mock_db_pool) -> None:
    reading = {"items": [], "by_kind": [], "n": 0, "total_idr": 0}
    with patch.object(accounting_module, "load_outgoings", AsyncMock(return_value=reading)) as load:
        ok = _client(mock_db_pool).get(f"{BASE}/outgoings", params={"state": "justified"})
        bad = _client(mock_db_pool).get(f"{BASE}/outgoings", params={"state": "nope"})
    assert ok.status_code == 200 and load.await_args.kwargs == {"limit": 1000, "state": "justified", "month": None, "since": None}
    assert bad.status_code == 422


def test_outgoings_passes_one_company_key_to_the_service(mock_db_pool) -> None:
    reading = {"items": [], "by_kind": [], "n": 0, "total_idr": 0}
    with patch.object(accounting_module, "load_outgoings", AsyncMock(return_value=reading)) as load:
        resp = _client(mock_db_pool).get(
            f"{BASE}/outgoings", params={"company_key": DEFAULT_ENTITY_KEY}
        )
    assert resp.status_code == 200
    assert load.await_args.kwargs == {
        "limit": 1000,
        "state": "to_justify",
        "month": None,
        "since": None,
        "company_key": DEFAULT_ENTITY_KEY,
    }


def test_justify_and_undo_are_admin_only(mock_db_pool) -> None:
    client = _client(mock_db_pool, OUTSIDER)
    assert client.post(f"{BASE}/outgoings/1/justify", json={"category": "tax"}).status_code == 403
    assert client.post(f"{BASE}/outgoings/1/undo").status_code == 403


def test_justify_maps_the_services_refusal_to_its_status(mock_db_pool) -> None:
    from backend.services.accounting.outgoing_justify import OutgoingError

    boom = AsyncMock(side_effect=OutgoingError(409, "this debit is already justified: undo it first"))
    with patch.object(accounting_module, "justify_outgoing", boom):
        resp = _client(mock_db_pool).post(f"{BASE}/outgoings/1/justify", json={"category": "tax"})
    assert (resp.status_code, resp.json()) == (
        409,
        {"detail": "this debit is already justified: undo it first"},
    )


# ── owner 2026-11-22: justify all PNBP in one go ─────────────────────────────────────────

BATCH = "3f2b6c1e-0000-4000-8000-000000000001"


def test_pnbp_batch_and_its_undo_are_admin_only(mock_db_pool) -> None:
    client = _client(mock_db_pool, OUTSIDER)
    with patch.object(accounting_module, "justify_pnbp_batch", AsyncMock()) as j:
        assert client.post(f"{BASE}/outgoings/pnbp-batch", json={"txn_ids": [1]}).status_code == 403
        assert client.post(f"{BASE}/outgoings/batches/{BATCH}/undo").status_code == 403
    assert not j.called


def test_pnbp_batch_passes_the_ids_and_the_lowercased_identity(mock_db_pool) -> None:
    done = {"batch_id": BATCH, "n": 2, "total_idr": 6_000_000, "state": "justified"}
    with patch.object(accounting_module, "justify_pnbp_batch", AsyncMock(return_value=done)) as j:
        resp = _client(mock_db_pool).post(f"{BASE}/outgoings/pnbp-batch", json={"txn_ids": [4, 7]})
    assert (resp.status_code, resp.json()) == (200, done)
    assert j.await_args.kwargs == {"txn_ids": [4, 7], "justified_by": "admin@example.test"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"txn_ids": []},
        {"txn_ids": [1] * 501},
        {"txn_ids": [0]},
        {"txn_ids": [9_223_372_036_854_775_808]},  # beyond PostgreSQL bigint (gate r1 on #605)
        *({"txn_ids": [bad]} for bad in _BAD_IDS),  # true is not 1 (gate r1 on #605)
    ],
    ids=repr,
)
def test_pnbp_batch_refuses_a_malformed_list(mock_db_pool, body) -> None:
    with patch.object(accounting_module, "justify_pnbp_batch", AsyncMock()) as j:
        resp = _client(mock_db_pool).post(f"{BASE}/outgoings/pnbp-batch", json=body)
    assert resp.status_code == 422
    assert not j.called


def test_pnbp_batch_maps_the_refusal_and_the_race_to_409(mock_db_pool) -> None:
    from backend.services.accounting.outgoing_justify import OutgoingError

    text = "an e-billing code on more than one debit is justified by hand"
    refused = AsyncMock(side_effect=OutgoingError(409, text))
    raced = AsyncMock(side_effect=asyncpg.UniqueViolationError("dup"))
    client = _client(mock_db_pool)
    with patch.object(accounting_module, "justify_pnbp_batch", refused):
        resp = client.post(f"{BASE}/outgoings/pnbp-batch", json={"txn_ids": [1]})
    assert (resp.status_code, resp.json()) == (409, {"detail": text})
    with patch.object(accounting_module, "justify_pnbp_batch", raced):
        resp = client.post(f"{BASE}/outgoings/pnbp-batch", json={"txn_ids": [1]})
    assert (resp.status_code, resp.json()) == (
        409,
        {"detail": "a debit is already justified: reload the list"},
    )


def test_batch_undo_passes_the_uuid_and_refuses_one_that_is_not(mock_db_pool) -> None:
    done = {"batch_id": BATCH, "n": 2, "state": "to_justify"}
    with patch.object(accounting_module, "undo_batch", AsyncMock(return_value=done)) as u:
        ok = _client(mock_db_pool).post(f"{BASE}/outgoings/batches/{BATCH}/undo")
        bad = _client(mock_db_pool).post(f"{BASE}/outgoings/batches/not-a-uuid/undo")
    assert (ok.status_code, ok.json()) == (200, done)
    assert str(u.await_args.kwargs["batch_id"]) == BATCH
    assert u.await_args.kwargs["undone_by"] == "admin@example.test"
    assert bad.status_code == 422 and u.await_count == 1


OPEN_PERIOD_PATHS = [
    "cashout",
    "bank-transactions",
    "reconciliation-inbox",
    "outgoings",
    "companies",
    "done-today",
    "agent-channel",
]


@pytest.mark.parametrize("path", OPEN_PERIOD_PATHS)
def test_month_and_since_together_are_refused(mock_db_pool, path) -> None:
    resp = _client(mock_db_pool).get(
        f"{BASE}/{path}", params={"month": "2026-11-01", "since": "2026-11-01"}
    )
    assert resp.status_code == 422
    assert resp.json() == {"detail": "send month or since, not both"}


def test_since_reaches_the_service_without_a_month(mock_db_pool) -> None:
    reading = {"items": [], "by_kind": [], "n": 0, "total_idr": 0}
    with patch.object(accounting_module, "load_outgoings", AsyncMock(return_value=reading)) as load:
        resp = _client(mock_db_pool).get(f"{BASE}/outgoings", params={"since": "2026-11-01"})
    assert resp.status_code == 200
    kwargs = load.await_args.kwargs
    assert kwargs["since"] == date(2026, 11, 1) and kwargs["month"] is None


SEARCH = f"{BASE}/invoice-search"


@pytest.mark.parametrize("q", [" laNT ", "cloud", "inv-202611", "90002", "20261190002"])
def test_invoice_search_matches_identity_and_scopes_open_balances(mock_db_pool, q):
    _, conn = mock_db_pool
    tx = dict(
        _tx(7, 150_000, ""), direction="credit", reconciled_status="unmatched", applied_idr=50_000
    )
    conn.fetchrow = AsyncMock(return_value=tx)
    first = dict(
        _inv(1, "Lantern Example"),
        bill_to_company="Cloud Example",
        invoice_number="INV-202611-90002",
        paid_idr=100_000,
    )
    foreign = next(key for key in ENTITIES if key != DEFAULT_ENTITY_KEY)
    pool_rows = [
        first,
        dict(first, invoice_id=2, issuer_entity_key=foreign),
        dict(first, invoice_id=3, paid_idr=4_000_000),
    ]
    conn.fetch = AsyncMock(side_effect=[pool_rows, []])
    body = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": q}).json()
    assert body["more"] == 0
    result, other = body["results"]
    assert (result["other_company"], result["issuer_company_name"]) == (
        False,
        ENTITIES[DEFAULT_ENTITY_KEY].company_name,
    )
    assert (other["invoice_id"], other["other_company"], other["issuer_company_name"]) == (
        2,
        True,
        ENTITIES[foreign].company_name,
    )
    assert (result["invoice_id"], result["bill_to_company"]) == (1, "Cloud Example")
    assert result["balance_idr"] == 3_900_000
    assert result["amount_delta_idr"] == -3_800_000  # below the automatic proposal floor
    assert result["fx_tolerance_idr"] == 80_000
    assert accounting_module._OPEN_POOL_SQL in conn.fetch.await_args_list[0].args[0]
    assert conn.fetch.await_count == 2
    conn.execute.assert_not_called()


def test_invoice_search_orders_before_cutting_and_matches_candidate_shape(mock_db_pool):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value=dict(_tx(7, 4_000_000, ""), direction="credit", reconciled_status="unmatched")
    )
    invoices = [_inv(i, "Example Elm", gen=datetime(2026, 6, i)) for i in range(1, 25)]
    invoices[0]["bill_to_company"] = "Elm Orchard"
    invoices[1]["client_name"] = "Elm Grove"
    conn.fetch = AsyncMock(side_effect=[invoices, []])
    client = _client(mock_db_pool)
    result = client.get(SEARCH, params={"txn_id": 7, "q": "elm"}).json()
    assert result["more"] == 4
    assert [c["invoice_id"] for c in result["results"]] == [2, 1, *range(24, 6, -1)]
    conn.fetch.side_effect = [invoices, [], []]
    proposals = client.get(f"{BASE}/match-candidates/7").json()["candidates"]
    assert len(proposals) == 20
    assert result["results"][1]["bill_to_company"] == "Elm Orchard"
    # The proposals start with the invoice dated nearest to the transfer; the search keeps its order.
    assert proposals[0]["invoice_id"] == 24
    assert result["results"][2] == {
        **proposals[0],
        "bill_to_company": None,
        "issuer_company_name": ENTITIES[DEFAULT_ENTITY_KEY].company_name,
        "other_company": False,
    }


@pytest.mark.parametrize(
    ("q", "status"), [("  a ", 422), (" ", 422), ("x" * 81, 422), ("x" * 80, 404)]
)
def test_invoice_search_query_bounds(mock_db_pool, q, status):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=None)
    resp = _client(mock_db_pool).get(SEARCH, params={"txn_id": 1, "q": q})
    assert resp.status_code == status
    if len(q.strip()) < 2:
        assert resp.json()["detail"] == "type at least 2 characters"
    if len(q.strip()) > 80:
        assert resp.json()["detail"] == "type at most 80 characters"


def test_invoice_search_offers_nothing_once_the_transfer_is_used_up(mock_db_pool):
    _, conn = mock_db_pool
    used_up = dict(
        _tx(7, 150_000, ""), direction="credit", reconciled_status="unmatched", applied_idr=150_000
    )
    conn.fetchrow = AsyncMock(return_value=used_up)
    resp = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": "ab"})
    assert (resp.status_code, resp.json()) == (200, {"results": [], "more": 0})
    conn.fetch.assert_not_called()


@pytest.mark.parametrize(
    ("row", "status", "detail"),
    [
        (None, 404, "bank transaction not found"),
        ({"direction": "debit"}, 422, "only incoming (credit) transactions are matched"),
        (
            {"direction": "credit", "reconciled_status": "matched"},
            422,
            "bank transaction 7 is not unmatched",
        ),
    ],
)
def test_invoice_search_refuses_invalid_transfer(mock_db_pool, row, status, detail):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(return_value=row)
    resp = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": "ab"})
    assert (resp.status_code, resp.json()["detail"]) == (status, detail)
    conn.fetch.assert_not_called()


def test_invoice_search_requires_accounting_access(mock_db_pool):
    resp = _client(mock_db_pool, OUTSIDER).get(SEARCH, params={"txn_id": 1, "q": "ab"})
    assert resp.status_code == 403
    mock_db_pool[1].fetchrow.assert_not_called()


def test_inbox_candidates_and_search_read_the_same_payer_history_once(mock_db_pool):
    _, conn = mock_db_pool
    client = _client(mock_db_pool)
    memo = "TRF DARI PT Example Base BANK DEMO ATM"
    transfers = [_tx(i, 4_000_000, memo) for i in (7, 8)]
    invoices = [dict(_inv(i, "Contoh Klien"), client_id=i) for i in (11, 12)]
    history = [{"bank_txn_id": i, "description": memo, "client_id": 11} for i in (5, 6)]
    reason = "payer paid for this client before"

    conn.fetch = AsyncMock(side_effect=[transfers, invoices, [], history])
    rows = client.get(f"{BASE}/reconciliation-inbox").json()
    assert [(r["light"], r["suggestion"]["invoice_id"]) for r in rows] == [("green", 11)] * 2
    assert all(reason in r["suggestion"]["reasons"] for r in rows)
    history_query = conn.fetch.await_args_list[-1].args[0]
    assert conn.fetch.await_args_list[-1].args == (history_query, True)
    assert "bt.matched_practice_id" in history_query
    assert conn.fetch.await_count == 4

    conn.fetchrow = AsyncMock(
        return_value=dict(transfers[0], direction="credit", reconciled_status="unmatched")
    )
    for url, key, reads in [
        (f"{BASE}/match-candidates/7", "candidates", [invoices, [], history]),
        (f"{BASE}/invoice-search?txn_id=7&q=Klien", "results", [invoices, history]),
    ]:
        conn.fetch = AsyncMock(side_effect=reads)
        candidates = client.get(url).json()[key]
        assert {c["invoice_id"]: reason in c["reasons"] for c in candidates} == {
            11: True,
            12: False,
        }
        assert conn.fetch.await_count == len(reads)
        assert conn.fetch.await_args_list[-1].args == (history_query, False)


def test_invoice_search_leaves_out_an_invoice_settled_net_of_its_recorded_pph(mock_db_pool):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value=dict(_tx(7, 3_000_000, ""), direction="credit", reconciled_status="unmatched")
    )
    # invoice: (amount, recorded PPh, paid) -> what is still owed
    cases = {
        11: (10_000_000, 200_000, 9_700_000),  # 100,000
        12: (10_000_000, 200_000, 9_800_000),  # nothing: settled net
        13: (10_000_000, 200_000, 9_900_000),  # paid past the net
        14: (10_000_000, 0, 9_800_000),  # 200,000: no PPh recorded
        15: (10_000_000, 200_000, 0),  # 10,000,000: nothing paid, the whole amount
        16: (10_000_000, 0, 10_000_000),  # nothing
    }
    rows = [
        dict(_inv(i, "Example", amount), pph_expected_idr=pph, paid_idr=paid)
        for i, (amount, pph, paid) in cases.items()
    ]
    conn.fetch = AsyncMock(side_effect=[rows, []])
    body = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": "Example"}).json()
    assert {r["invoice_id"]: r["balance_idr"] for r in body["results"]} == {
        11: 100_000,
        14: 200_000,
        15: 10_000_000,
    }
    assert body["more"] == 0


def test_invoice_search_on_an_unowned_account_offers_nothing(mock_db_pool):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value=dict(
            _tx(7, 500_000, ""),
            direction="credit",
            reconciled_status="unmatched",
            account_number=None,
        )
    )
    response = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": "Example"})
    assert response.json() == {"results": [], "more": 0}
    conn.fetch.assert_not_called()


def test_invoice_search_paginates_once_after_ranking_both_groups(mock_db_pool):
    _, conn = mock_db_pool
    conn.fetchrow = AsyncMock(
        return_value=dict(_tx(7, 500_000, ""), direction="credit", reconciled_status="unmatched")
    )
    foreign = next(key for key in ENTITIES if key != DEFAULT_ENTITY_KEY)
    rows = [_inv(i, "Other Example", gen=datetime(2026, 1, i)) for i in range(1, 24)]
    for row in rows[2:]:
        row.update(issuer_entity_key=foreign)
    rows[2]["client_name"] = "Example Orchard"
    # the invoices, then a payer history with nothing in it
    conn.fetch = AsyncMock(side_effect=[rows, []])
    result = _client(mock_db_pool).get(SEARCH, params={"txn_id": 7, "q": "Example"}).json()
    assert [row["invoice_id"] for row in result["results"]] == [2, 1, 3, *range(23, 6, -1)]
    assert result["more"] == 3


def test_inbox_counts_distinct_set_asides_and_clients_without_changing_the_light(mock_db_pool):
    memo = "TRF DARI PT Example Base BANK DEMO ATM"
    history = [
        {"bank_txn_id": i, "description": memo, "client_id": cid}
        for i, cid in [(3, None), (3, None), (4, None), (5, 10), (5, 11)]
    ]
    _, conn = mock_db_pool
    conn.fetch = AsyncMock(side_effect=[[_tx(1, 4_000_000, memo)], [], [], history])
    item = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()[0]
    assert item["review"] == {"reason": "sender", "clients": 2, "set_aside": 2}
    assert (item["light"], item["suggestion"]) == ("red", None)
    assert conn.fetch.await_count == 4
    assert "set_aside" in conn.fetch.await_args_list[-1].args[0]
    conn.execute.assert_not_called()


def test_asides_never_train_the_matcher_and_one_alone_is_silent():
    memo = "TRF DARI PT Example Base BANK DEMO ATM"
    review = {}
    one = (3, memo, None)
    assert build_payer_memory([one, one, (5, memo, 10)], review=review) == {}
    assert review == {}
    evidence = [one, (4, memo, None), (5, memo, 10), (6, memo, 10)]
    assert build_payer_memory(evidence, review=review) == {"pt example base": 10}
    assert review == {"pt example base": {"reason": "sender", "clients": 1, "set_aside": 2}}


def test_inbox_bank_lines_are_clues_only_and_require_the_full_description(mock_db_pool):
    refund = "EMPN BILLING REFUND 820260101000001"
    txns = [
        _tx(1, 4_000_000, refund),
        {**_tx(2, 4_000_000, "PENDAPATAN BUNGA"), "kind": "interest"},
        _tx(3, 4_000_000, "PENDAPATAN BUNGA"),
        _tx(4, 4_000_000, refund + " TRF"),
        {**_tx(5, 4_000_000, refund), "applied_idr": 250_000},
    ]
    _inbox_conn(mock_db_pool, txns, [], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert [r.get("review") for r in items] == [
        {"reason": "refund"},
        {"reason": "interest"},
        None,
        None,
        None,
    ]
    assert all(r["suggestion"] is None and r["light"] == "red" for r in items)


def test_inbox_lesser_amount_with_a_compact_reference_is_only_a_clue(mock_db_pool):
    memo = "TRF INV 20260600077"
    invoice = {**_inv(1, "Example One"), "invoice_number": "INV-202606-00077"}
    txns = [
        _tx(1, 2_500_000, memo),
        _tx(2, 2_500_000, memo + " INV-202606-00022"),
        _tx(3, 2_500_000, memo + "4"),
        _tx(4, 2_500_000, memo, account=None),
        _tx(5, 2_500_000, memo, day=date(2026, 6, 19)),
        _tx(6, 2_500_000, "X" * 256 + memo),
        _tx(7, 4_000_000, "TRF Example One"),
    ]
    _inbox_conn(mock_db_pool, txns, [invoice], [])
    items = _client(mock_db_pool).get(f"{BASE}/reconciliation-inbox").json()
    assert items[0]["review"] == {"reason": "less", "number": invoice["invoice_number"]}
    assert (items[0]["light"], items[0]["suggestion"]) == ("red", None)
    assert all("review" not in row for row in items[1:])
    assert items[-1]["suggestion"]["invoice_id"] == 1
