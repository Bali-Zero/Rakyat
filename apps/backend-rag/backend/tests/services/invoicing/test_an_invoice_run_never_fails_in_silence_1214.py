"""An automatic invoice run never fails in silence, and stores the amounts it told the client.

* a run the background caller drops (a refused PDF) leaves a durable ``activity_log`` row
  with the error code and the practice id, and an error log line, never only a returned dict;
* the amounts and the PPh the PDF and the mails were built from are the ones stored: when the
  live row moved between the build and the persist, the persist is refused and recorded;
* a normal run produces exactly the rows, numbers, PDF inputs and mails it produced before
  (values pinned literally below, taken from the pre-change run).

Everything is synthetic.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.invoicing import entities
from backend.services.invoicing import invoice_service as mine
from backend.services.invoicing.invoice_generator import InvoiceGenerator
from backend.tests.unit.services.invoicing.test_invoice_round2_accounting_mail import (
    D_KEY,
    FINAL,
    POST_CUTOVER,
    QUOTED,
    binding_row,
    client_data,
    lookup_row,
    practice_data,
    practice_row,
    synthetic_entities,
)

CYRILLIC = "Съешь Ещё"
PRACTICE_ID = 4242
PPH_METADATA = {"pph": {"type": "PPH23", "rate_percent": 2}}


def _build(module, monkeypatch, *, real_generator: bool = False):
    registry = synthetic_entities()
    monkeypatch.setattr(entities, "ENTITIES", registry)
    monkeypatch.setattr(entities, "ENTITY_ROUTING_EFFECTIVE_FROM", date(2027, 1, 1))
    monkeypatch.setattr(module, "ENTITIES", registry)

    conn = AsyncMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool = MagicMock()
    pool.acquire = MagicMock(return_value=acquire)

    drive = MagicMock()
    drive.upload_file_to_folder = AsyncMock(
        return_value={"id": "drive-id", "webViewLink": "https://drive.example/x"}
    )
    gen = MagicMock()
    gen.generate_invoice_number = MagicMock(return_value="INV-202611-00001")
    gen.generate = MagicMock(return_value=b"%PDF-1.4 synthetic")
    email_client = MagicMock()
    response = MagicMock()
    response.raise_for_status = MagicMock()
    email_client.post = AsyncMock(return_value=response)
    monkeypatch.setattr(module, "get_email_client", AsyncMock(return_value=email_client))
    monkeypatch.setattr(module, "log_email_attempt", AsyncMock(return_value=1))
    monkeypatch.setattr(module, "record_email_result", AsyncMock())
    monkeypatch.setattr(module, "invalidate_crm_stats", AsyncMock())
    monkeypatch.setattr(module, "ServiceAccountDriveService", MagicMock(return_value=drive))
    monkeypatch.setattr(
        module,
        "InvoiceGenerator",
        MagicMock(return_value=InvoiceGenerator() if real_generator else gen),
    )
    service = module.InvoiceAutomationService(pool)
    return service, conn, gen, email_client


def _run(service):
    # On the base there is no wrapper: the caller's task is the bare run, whose dict is dropped.
    return getattr(service, "run_automatic_invoice", service.trigger_on_sending_invoice)


def _script(conn, *, practice, client, row):
    conn.fetchrow = AsyncMock(
        side_effect=[
            practice,
            client,
            lookup_row(db_now=POST_CUTOVER),
            row,
            binding_row(D_KEY, POST_CUTOVER),
        ]
    )
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()


def _practice(**overrides):
    return practice_data(practice_type_code="tax_monthly_basic_0_50", **overrides)


def _failure_rows(conn):
    return [
        call.args
        for call in conn.execute.call_args_list
        if "activity_log" in str(call.args[0]) and "invoice_run_failed" in call.args
    ]


def _upsert_args(conn):
    for call in conn.fetchrow.call_args_list:
        if isinstance(call.args[0], str) and "INSERT INTO invoices" in call.args[0]:
            return call.args
    return None


@pytest.mark.asyncio
async def test_a_refused_pdf_leaves_a_durable_row_with_the_code_and_the_practice_id(
    monkeypatch, caplog
) -> None:
    module = mine
    service, conn, _, email_client = _build(module, monkeypatch, real_generator=True)
    _script(conn, practice=_practice(), client=client_data(full_name=CYRILLIC), row=practice_row())

    with caplog.at_level(logging.ERROR):
        result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False
    rows = _failure_rows(conn)
    assert len(rows) == 1
    row = rows[0]
    assert row[1:4] == ("practice", PRACTICE_ID, "invoice_run_failed")
    description = row[-1]
    assert "invoice_pdf_failed" in description
    assert "CYRILLIC" in description
    assert CYRILLIC not in description
    assert any(
        "invoice_run_failed" in record.getMessage()
        and getattr(record, "context", {}).get("practice_id") == PRACTICE_ID
        and getattr(record, "context", {}).get("error_code") == "invoice_pdf_failed"
        for record in caplog.records
        if record.levelno >= logging.ERROR
    )
    email_client.post.assert_not_called()
    assert _upsert_args(conn) is None


@pytest.mark.asyncio
async def test_a_run_that_raises_is_recorded_too(monkeypatch) -> None:
    module = mine
    service, conn, _, _ = _build(module, monkeypatch)
    service.trigger_on_sending_invoice = AsyncMock(side_effect=RuntimeError("boom"))
    conn.execute = AsyncMock()

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False
    rows = _failure_rows(conn)
    assert len(rows) == 1 and "invoice_run_raised" in rows[0][-1]


@pytest.mark.asyncio
async def test_a_row_that_moved_after_the_mail_is_refused_and_recorded(monkeypatch) -> None:
    module = mine
    service, conn, _, email_client = _build(module, monkeypatch)
    moved = {"client_id": 100, "quoted_price": QUOTED - 1_000_000.0, "discount_amount": 0.0}
    _script(conn, practice=_practice(), client=client_data(), row=moved)

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    # The client was told FINAL; the row must not be stored with another amount.
    assert f"IDR {FINAL:,.0f}" in str(email_client.post.call_args_list)
    stored = _upsert_args(conn)
    assert stored is None, f"stored {stored[5]} while the mail said {FINAL}"
    assert result["success"] is False
    rows = _failure_rows(conn)
    assert len(rows) == 1
    assert "invoice_issuer_persistence_failed" in rows[0][-1]
    assert "may already have received" in rows[0][-1]


def _log_texts(records):
    parts = []
    for record in records:
        parts += [record.getMessage(), str(record.msg), repr(record.args), repr(record.exc_info)]
        parts.append(repr(record.__dict__.get("context")))
        if record.exc_text:
            parts.append(record.exc_text)
    return " ".join(parts)


@pytest.mark.asyncio
async def test_no_log_record_carries_the_exception_text_or_a_traceback(monkeypatch, caplog) -> None:
    leaked_detail = "private@example.test"
    service, conn, _, _ = _build(mine, monkeypatch)
    service.trigger_on_sending_invoice = AsyncMock(side_effect=RuntimeError(leaked_detail))
    conn.execute = AsyncMock(side_effect=RuntimeError(f"DB detail {leaked_detail}"))
    monkeypatch.setattr(mine.asyncio, "sleep", AsyncMock())

    with caplog.at_level(logging.DEBUG):
        result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False and result["failure_recorded"] is False
    assert leaked_detail not in _log_texts(caplog.records)
    assert all(record.exc_info is None for record in caplog.records)
    raised = [r for r in caplog.records if r.getMessage() == "invoice_run_raised"]
    assert raised[0].context == {
        "event": "invoice_run_raised",
        "practice_id": PRACTICE_ID,
        "error_code": "invoice_run_raised",
        "exception_type": "RuntimeError",
    }


@pytest.mark.asyncio
async def test_a_failure_after_the_client_mail_never_says_no_invoice_was_issued(
    monkeypatch,
) -> None:
    service, conn, _, email_client = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    monkeypatch.setattr(
        mine, "record_email_result", AsyncMock(side_effect=RuntimeError("audit unavailable"))
    )

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert email_client.post.await_count == 1 and _upsert_args(conn) is None
    assert result["success"] is False and result["delivery_may_have_occurred"] is True
    assert "invoice_may_be_persisted" not in result
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" not in row[-1] and "use regenerate" not in row[-1]
    assert "did not complete" in row[-1] and "may already have received" in row[-1]
    assert "before regenerating" in row[-1]


@pytest.mark.asyncio
async def test_a_failure_after_the_upsert_says_the_invoice_may_be_stored(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    conn.fetchval = AsyncMock(side_effect=RuntimeError("document read failed"))

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert _upsert_args(conn) is not None
    assert result["success"] is False
    assert result["invoice_may_be_persisted"] is True
    assert result["delivery_may_have_occurred"] is True
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" not in row[-1] and "use regenerate" not in row[-1]
    assert "invoice may already be stored" in row[-1]
    assert "may already have received" in row[-1]


@pytest.mark.asyncio
async def test_a_failure_before_any_mail_or_upsert_keeps_the_plain_description(
    monkeypatch,
) -> None:
    service, conn, _, email_client = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    service._fetch_bill_to = AsyncMock(side_effect=RuntimeError("lookup failed"))

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False
    assert "delivery_may_have_occurred" not in result
    assert "invoice_may_be_persisted" not in result
    email_client.post.assert_not_called()
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" in row[-1]


@pytest.mark.asyncio
async def test_the_failure_row_is_retried_and_stored_once_it_works(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    sleep = AsyncMock()
    monkeypatch.setattr(mine.asyncio, "sleep", sleep)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock(side_effect=[RuntimeError("down"), None])

    result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result == {"success": False, "error": "refused"}
    assert conn.execute.await_count == 2
    assert [c.args[0] for c in sleep.await_args_list] == [0.5]


@pytest.mark.asyncio
async def test_a_recorder_that_never_works_is_tried_three_times_and_reported(
    monkeypatch, caplog
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    sleep = AsyncMock()
    monkeypatch.setattr(mine.asyncio, "sleep", sleep)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock(side_effect=RuntimeError("down"))

    with caplog.at_level(logging.ERROR):
        result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False and result["failure_recorded"] is False
    assert conn.execute.await_count == 3
    assert [c.args[0] for c in sleep.await_args_list] == [0.5, 2.0]
    unrecorded = [r for r in caplog.records if r.getMessage() == "invoice_run_failure_unrecorded"]
    assert len(unrecorded) == 1 and unrecorded[0].levelno == logging.ERROR
    assert unrecorded[0].context["practice_id"] == PRACTICE_ID
    assert unrecorded[0].context["error_code"] == "invoice_run_failed"


@pytest.mark.asyncio
async def test_a_cancelled_recorder_still_propagates(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    service.trigger_on_sending_invoice = AsyncMock(return_value={"success": False})
    conn.execute = AsyncMock(side_effect=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")


def _normal(value):
    if isinstance(value, datetime):
        return "<datetime>"
    if isinstance(value, dict):
        return {k: _normal(v) for k, v in value.items() if k != "invoice_generated_at"}
    if isinstance(value, (list, tuple)):
        return [_normal(v) for v in value]
    return value


_SEND = "https://nuzantara-rag.fly.dev/api/notifications/send-email"
_BASE_DOCUMENT = {
    "accounting_notified": True,
    "email_attempted": True,
    "email_sent": True,
    "invoice_drive_id": "drive-id",
    "invoice_drive_link": "https://drive.example/x",
    "invoice_number": "INV-202611-00001",
    "issuer_entity_key": D_KEY,
    "issuer_routed_at": "2027-01-02T00:00:00+00:00",
    "source": "local_pdf",
}
_STORED_HEAD = [PRACTICE_ID, 100, "INV-202611-00001", "local_pdf", 4_500_000.0, 500_000.0]
_STORED_TAIL = ["drive-id", "https://drive.example/x", True, True, "<datetime>", D_KEY]
# (metadata, amount due in the mails, stored upsert args after the SQL, document, PDF PPh kwargs)
_EXPECTED = {
    "no_pph": (
        None,
        "IDR 4,500,000",
        [*_STORED_HEAD, *_STORED_TAIL, "<datetime>", "cimb_bayu_bali_nol"],
        _BASE_DOCUMENT,
        {"pph_amount": 0.0, "pph_label": None},
    ),
    "pph23_2pct": (
        PPH_METADATA,
        "IDR 4,410,000",
        [*_STORED_HEAD, *_STORED_TAIL, "<datetime>", "cimb_bayu_bali_nol", 90_000],
        {
            **_BASE_DOCUMENT,
            "pph": {"dpp": 4_500_000, "pph_amount": 90_000, "pph_rate": 2.0, "pph_type": "PPH23"},
        },
        {"pph_amount": 90_000.0, "pph_label": "Tax PPh 23 2%"},
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", list(_EXPECTED))
async def test_a_normal_run_stores_and_sends_exactly_what_it_did_before(monkeypatch, case) -> None:
    metadata, due, stored, document, pph_kwargs = _EXPECTED[case]
    service, conn, gen, email_client = _build(mine, monkeypatch)
    row = {**practice_row(), "metadata": metadata}
    _script(conn, practice=_practice(metadata=metadata), client=client_data(), row=row)

    result = await service.trigger_on_sending_invoice(PRACTICE_ID, "agent@example.test")

    assert result == {
        "success": True,
        "invoice_number": "INV-202611-00001",
        "drive_file_id": "drive-id",
        "drive_link": "https://drive.example/x",
        "email_attempted": True,
        "email_sent": True,
        "accounting_notified": True,
    }
    (pdf,) = gen.generate.call_args_list
    kwargs = dict(pdf.kwargs)
    assert kwargs.pop("entity").key == D_KEY
    assert kwargs == {
        "practice_id": PRACTICE_ID,
        "client_name": "Synthetic Client",
        "client_email": "client@example.test",
        "client_phone": None,
        "client_address": None,
        "practice_type": "tax_monthly_basic_0_50",
        "practice_description": "Professional Services",
        "quoted_price": QUOTED,
        "discount_amount": 500_000.0,
        "discount_reason": "Synthetic repeat-client discount",
        **pph_kwargs,
    }
    client_mail, accounting_mail = (c.kwargs["json"] for c in email_client.post.call_args_list)
    assert [c.args for c in email_client.post.call_args_list] == [(_SEND,), (_SEND,)]
    assert client_mail["to"] == "client@example.test"
    assert client_mail["cc"] == "asya@balizero.com, agent@example.test"
    assert client_mail["subject"] == "Invoice INV-202611-00001 from Bali Zero"
    assert client_mail["attachments"] == [
        {"content": "JVBERi0xLjQgc3ludGhldGlj", "name": "Invoice_INV-202611-00001.pdf"}
    ]
    assert f"Amount Due: {due}<br>" in client_mail["body"]
    assert accounting_mail["to"] == "asya@balizero.com"
    assert accounting_mail["subject"] == "[TEAM] New Invoice INV-202611-00001 - Synthetic Client"
    assert f"{due}</td>" in accounting_mail["body"]
    upsert = _normal(list(_upsert_args(conn)[1:]))
    assert upsert == stored
    executed = [_normal(c.args[1:]) for c in conn.execute.call_args_list]
    assert executed == [
        [{"invoice": document}, PRACTICE_ID],
        [
            "practice",
            PRACTICE_ID,
            "invoice_generated",
            "agent@example.test",
            "Invoice INV-202611-00001 created and sent",
        ],
        [100, 1, "Invoice INV-202611-00001", "agent@example.test"],
    ]
