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
import contextlib
import json
import logging
import os
from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock

import asyncpg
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


@pytest.fixture(autouse=True)
def _failure_buffer_root(monkeypatch, tmp_path):
    """Point the failure root at the test's tmp dir (no test here calls monkeypatch.undo());
    a fresh lock per event loop."""
    root = tmp_path / "failure-buffer"
    monkeypatch.setenv("INVOICE_RUN_FAILURE_JSONL_ROOT", str(root))
    monkeypatch.setattr(mine, "_failure_replay_lock", asyncio.Lock(), raising=False)
    yield root


def _pending_dir(root):
    return root / "invoice_run_failures" / "pending"


def _replayed_dir(root):
    return root / "invoice_run_failures" / "replayed"


def _pending_files(root):
    directory = _pending_dir(root)
    return sorted(directory.glob("*.json")) if directory.exists() else []


def _replayed_files(root):
    directory = _replayed_dir(root)
    return sorted(directory.glob("*.json")) if directory.exists() else []


def _buffer_lines(root):
    return [json.loads(path.read_text()) for path in _pending_files(root)]


def _put_pending(root, name, text):
    directory = _pending_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(text)


def _break_buffer(monkeypatch):
    def refuse(root, run_id, payload):
        raise OSError("volume gone")

    monkeypatch.setattr(mine, "_write_failure_file", refuse, raising=False)


def _build(module, monkeypatch, *, real_generator: bool = False):
    registry = synthetic_entities()
    monkeypatch.setattr(entities, "ENTITIES", registry)
    monkeypatch.setattr(entities, "ENTITY_ROUTING_EFFECTIVE_FROM", date(2027, 1, 1))
    monkeypatch.setattr(module, "ENTITIES", registry)

    conn = AsyncMock()
    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=transaction)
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
    description = row[-2]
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
    assert len(rows) == 1 and "invoice_run_raised" in rows[0][-2]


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
    assert "invoice_issuer_persistence_failed" in rows[0][-2]
    assert "may already have received" in rows[0][-2]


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
    _break_buffer(monkeypatch)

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
    assert "No invoice was issued" not in row[-2] and "use regenerate" not in row[-2]
    assert "did not complete" in row[-2] and "may already have received" in row[-2]
    assert "before regenerating" in row[-2]


@pytest.mark.asyncio
async def test_a_failure_after_the_upsert_says_the_invoice_may_be_stored(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())

    async def document_read_fails(sql, *args):
        if "pg_advisory_xact_lock" in sql:  # the failure recorder's own lock still works
            return None
        raise RuntimeError("document read failed")

    conn.fetchval = AsyncMock(side_effect=document_read_fails)

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert _upsert_args(conn) is not None
    assert result["success"] is False
    assert result["invoice_may_be_persisted"] is True
    assert result["delivery_may_have_occurred"] is True
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" not in row[-2] and "use regenerate" not in row[-2]
    assert "invoice may already be stored" in row[-2]
    assert "may already have received" in row[-2]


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
    assert "No invoice was issued" in row[-2]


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
async def test_a_recorder_and_buffer_that_never_work_are_tried_three_times_and_reported(
    monkeypatch, caplog
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    sleep = AsyncMock()
    monkeypatch.setattr(mine.asyncio, "sleep", sleep)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock(side_effect=RuntimeError("down"))
    _break_buffer(monkeypatch)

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
        # The one deliberate change to the PDF inputs: the run's single number is passed in.
        "invoice_number": "INV-202611-00001",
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


# ── G09 spec: lost acknowledgements, the durable buffer, the replay ──────────────


def _fake_activity_log(conn, *, lose_ack_on=()):
    """A connection whose failure insert honours NOT EXISTS; chosen calls apply, then lose the ack."""
    rows: list[tuple] = []
    calls = {"n": 0}

    async def execute(sql, *args):
        calls["n"] += 1
        assert "WHERE NOT EXISTS" in sql
        entity_id, marker = args[1], args[5]
        if not any(r[1] == entity_id and marker in r[4] for r in rows):
            rows.append(args)
        if calls["n"] in lose_ack_on:
            raise asyncpg.exceptions.ConnectionDoesNotExistError("ack lost")

    conn.execute = AsyncMock(side_effect=execute)
    return rows


@pytest.mark.asyncio
async def test_a_persist_write_whose_ack_is_lost_counts_as_possibly_stored(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    conn.fetchrow = AsyncMock(
        side_effect=[
            _practice(),
            client_data(),
            lookup_row(db_now=POST_CUTOVER),
            practice_row(),
            asyncpg.exceptions.ConnectionDoesNotExistError("ack lost"),
        ]
    )

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False
    assert result["invoice_may_be_persisted"] is True
    assert result["delivery_may_have_occurred"] is True
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" not in row[-2] and "use regenerate" not in row[-2]
    assert "invoice may already be stored" in row[-2]


@pytest.mark.asyncio
async def test_a_refused_amount_change_never_sets_the_persistence_flag(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    moved = {"client_id": 100, "quoted_price": QUOTED - 1_000_000.0, "discount_amount": 0.0}
    _script(conn, practice=_practice(), client=client_data(), row=moved)

    result = await _run(service)(PRACTICE_ID, "agent@example.test")

    assert _upsert_args(conn) is None
    assert "invoice_may_be_persisted" not in result


@pytest.mark.asyncio
async def test_the_failure_insert_is_keyed_on_the_run_and_is_not_exists_guarded(
    monkeypatch,
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock()

    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    sql, *args = conn.execute.call_args.args
    assert "WHERE NOT EXISTS" in sql and "position($6::text in description) > 0" in sql
    assert "action = 'invoice_run_failed'" in sql and "entity_id = $2" in sql
    assert args[:4] == ["practice", PRACTICE_ID, "invoice_run_failed", "agent@example.test"]
    assert args[4].endswith(")") and " (run " in args[4]
    assert args[5] == args[4][args[4].rindex("(run ") :]


@pytest.mark.asyncio
async def test_a_lost_ack_on_the_failure_insert_then_a_retry_leaves_one_row(
    monkeypatch,
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    monkeypatch.setattr(mine.asyncio, "sleep", AsyncMock())
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    rows = _fake_activity_log(conn, lose_ack_on={1})

    result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result == {"success": False, "error": "refused"}
    assert conn.execute.await_count == 2
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_two_runs_of_one_practice_leave_two_rows(monkeypatch) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    rows = _fake_activity_log(conn)

    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert len(rows) == 2 and rows[0][4] != rows[1][4]


def _failing_service(monkeypatch, result=None):
    service, conn, _, _ = _build(mine, monkeypatch)
    monkeypatch.setattr(mine.asyncio, "sleep", AsyncMock())
    service.trigger_on_sending_invoice = AsyncMock(
        return_value=result or {"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock(side_effect=RuntimeError("down"))
    return service, conn


def _entry(run_id, practice_id=PRACTICE_ID):
    return {
        "ts": "2026-12-14T00:00:00+00:00",
        "run_id": run_id,
        "practice_id": practice_id,
        "error_code": "invoice_run_failed",
        "delivery_may_have_occurred": False,
        "invoice_may_be_persisted": False,
        "triggered_by_kind": "user",
    }


@pytest.mark.asyncio
async def test_an_insert_that_fails_three_times_leaves_one_fsynced_file_of_ids_and_codes(
    monkeypatch, _failure_buffer_root
) -> None:
    synced = []
    real_fsync = os.fsync
    monkeypatch.setattr(mine.os, "fsync", lambda fd: (synced.append(fd), real_fsync(fd))[1])
    service, conn = _failing_service(
        monkeypatch,
        {
            "success": False,
            "error": "contains private@example.test",
            "error_code": "invoice_issuer_persistence_failed",
            "delivery_may_have_occurred": True,
        },
    )

    result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result == {
        "success": False,
        "error": "contains private@example.test",
        "error_code": "invoice_issuer_persistence_failed",
        "delivery_may_have_occurred": True,
    }
    assert conn.execute.await_count == 3
    assert len(synced) == 2  # the file, then the directory
    (path,) = _pending_files(_failure_buffer_root)
    entry = json.loads(path.read_text())
    assert path.name == f"{entry['run_id']}.json"
    assert set(entry) == {
        "ts",
        "run_id",
        "practice_id",
        "error_code",
        "delivery_may_have_occurred",
        "invoice_may_be_persisted",
        "triggered_by_kind",
    }
    assert entry["practice_id"] == PRACTICE_ID
    assert entry["error_code"] == "invoice_issuer_persistence_failed"
    assert entry["delivery_may_have_occurred"] is True
    assert entry["invoice_may_be_persisted"] is False
    assert entry["triggered_by_kind"] == "user"
    assert "example.test" not in path.read_text()
    assert [p.name for p in _pending_dir(_failure_buffer_root).iterdir()] == [path.name]


@pytest.mark.asyncio
async def test_a_pending_file_is_replayed_once_moved_and_a_second_replay_inserts_nothing(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn = _failing_service(
        monkeypatch, {"success": False, "error_code": "invoice_run_raised", "error": "x"}
    )
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    (pending,) = _pending_files(_failure_buffer_root)

    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert len(rows) == 1
    assert rows[0][1:4] == (PRACTICE_ID, "invoice_run_failed", "invoice_run_replay")
    assert " (run " in rows[0][4] and "invoice_run_raised" in rows[0][4]
    assert _pending_files(_failure_buffer_root) == []
    assert [p.name for p in _replayed_files(_failure_buffer_root)] == [pending.name]

    conn.execute.reset_mock()
    await service._replay_pending_failures()
    assert conn.execute.await_count == 0 and len(rows) == 1


@pytest.mark.asyncio
async def test_two_runs_leave_two_files_and_both_replay(monkeypatch, _failure_buffer_root) -> None:
    service, conn = _failing_service(monkeypatch)
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    files = _pending_files(_failure_buffer_root)
    assert len(files) == 2 and files[0].name != files[1].name

    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()

    assert len(rows) == 2 and rows[0][4] != rows[1][4]
    assert _pending_files(_failure_buffer_root) == []
    assert len(_replayed_files(_failure_buffer_root)) == 2


@pytest.mark.asyncio
async def test_the_next_failure_replays_the_buffer_and_replay_is_idempotent_on_a_lost_ack(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn = _failing_service(monkeypatch)
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    # The replay's insert commits but its ack is lost: the file stays, a later replay adds nothing.
    rows = _fake_activity_log(conn, lose_ack_on={1})
    await service.run_automatic_invoice(PRACTICE_ID + 1, "agent@example.test")
    assert len(_pending_files(_failure_buffer_root)) == 1
    assert len(rows) == 2
    await service._replay_pending_failures()
    assert _pending_files(_failure_buffer_root) == []
    assert len(_replayed_files(_failure_buffer_root)) == 1
    assert len(rows) == 2


@pytest.mark.asyncio
async def test_a_malformed_pending_file_stays_and_blocks_neither_the_others_nor_the_failure(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _put_pending(_failure_buffer_root, "0-bad.json", "not json")
    good = _entry("a" * 32)
    _put_pending(_failure_buffer_root, "a" * 32 + ".json", json.dumps(good))
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    rows = _fake_activity_log(conn)

    result = await service.run_automatic_invoice(PRACTICE_ID + 1, "agent@example.test")

    assert result == {"success": False, "error": "refused"}
    assert len(rows) == 2
    assert [p.name for p in _pending_files(_failure_buffer_root)] == ["0-bad.json"]
    assert (_pending_dir(_failure_buffer_root) / "0-bad.json").read_text() == "not json"
    assert [p.name for p in _replayed_files(_failure_buffer_root)] == ["a" * 32 + ".json"]


@pytest.mark.asyncio
async def test_a_pending_file_whose_insert_fails_stays_and_the_next_one_is_still_tried(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    root = _failure_buffer_root
    _put_pending(root, "1" * 32 + ".json", json.dumps(_entry("1" * 32, 1)))
    _put_pending(root, "2" * 32 + ".json", json.dumps(_entry("2" * 32, 2)))
    rows = _fake_activity_log(conn)
    inner = conn.execute.side_effect

    async def first_fails(sql, *args):
        if args[1] == 1:
            raise RuntimeError("down")
        return await inner(sql, *args)

    conn.execute = AsyncMock(side_effect=first_fails)

    await service._replay_pending_failures()

    assert [p.name for p in _pending_files(_failure_buffer_root)] == ["1" * 32 + ".json"]
    assert [r[1] for r in rows] == [2]


@pytest.mark.asyncio
async def test_a_temp_file_is_ignored_by_replay(monkeypatch, _failure_buffer_root) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    root = _failure_buffer_root
    _put_pending(root, f".tmp-{'d' * 32}-abc", json.dumps(_entry("d" * 32)))
    _put_pending(root, f".tmp-{'d' * 32}-abc.json", json.dumps(_entry("d" * 32)))
    rows = _fake_activity_log(conn)

    await service._replay_pending_failures()

    assert rows == []
    assert len(list(_pending_dir(_failure_buffer_root).iterdir())) == 2


@pytest.mark.asyncio
async def test_a_failure_between_the_temp_write_and_the_replace_leaves_no_json_file(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn = _failing_service(monkeypatch)

    real_replace = os.replace

    def crash(src, dst):
        raise OSError("crash before the rename")

    monkeypatch.setattr(mine.os, "replace", crash)

    result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result["failure_recorded"] is False
    assert _pending_files(_failure_buffer_root) == []
    leftovers = list(_pending_dir(_failure_buffer_root).iterdir())
    assert len(leftovers) == 1 and leftovers[0].name.startswith(".tmp-")
    monkeypatch.setattr(mine.os, "replace", real_replace)  # undo only this test's own patch
    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert rows == []


@pytest.mark.asyncio
async def test_a_partial_earlier_record_cannot_corrupt_a_later_one(
    monkeypatch, _failure_buffer_root
) -> None:
    """Round-2 tail scenario: a write that stops short, then the next run's record."""
    service, conn = _failing_service(monkeypatch)
    real_write = os.write
    calls = {"n": 0}

    def stops_after_twelve(fd, data):
        calls["n"] += 1
        if calls["n"] == 1:
            return real_write(fd, bytes(data)[:12])
        return 0

    monkeypatch.setattr(mine.os, "write", stops_after_twelve)
    first = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    assert first["failure_recorded"] is False
    assert _pending_files(_failure_buffer_root) == []

    monkeypatch.setattr(mine.os, "write", real_write)
    await service.run_automatic_invoice(PRACTICE_ID + 1, "agent@example.test")
    (path,) = _pending_files(_failure_buffer_root)
    assert json.loads(path.read_text())["practice_id"] == PRACTICE_ID + 1

    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert [r[1] for r in rows] == [PRACTICE_ID + 1]


def test_a_short_write_is_completed_into_one_whole_replayable_file(monkeypatch, tmp_path) -> None:
    real_write = os.write
    sizes: list[int] = []

    def short(fd, data):
        sizes.append(real_write(fd, bytes(data)[:12]))
        return sizes[-1]

    monkeypatch.setattr(mine.os, "write", short)
    payload = json.dumps({"run_id": "r" * 32, "practice_id": 1, "error_code": "x" * 40})

    mine._write_failure_file(str(tmp_path / "root"), "r" * 32, payload)

    assert sizes[0] == 12 and len(sizes) > 1
    written = tmp_path / "root" / "pending" / ("r" * 32 + ".json")
    assert written.read_text(encoding="utf-8") == payload
    assert (tmp_path / "root" / "replayed").is_dir()


@pytest.mark.asyncio
async def test_an_append_that_also_fails_is_reported_unrecorded_without_raising(
    monkeypatch, caplog
) -> None:
    service, conn = _failing_service(monkeypatch)
    _break_buffer(monkeypatch)

    with caplog.at_level(logging.ERROR):
        result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result["success"] is False and result["failure_recorded"] is False
    (unrecorded,) = [
        r for r in caplog.records if r.getMessage() == "invoice_run_failure_unrecorded"
    ]
    assert unrecorded.context == {
        "event": "invoice_run_failure_unrecorded",
        "practice_id": PRACTICE_ID,
        "error_code": "invoice_run_failed",
        "exception_type": "OSError",
    }
    assert "volume gone" not in _log_texts(caplog.records)


@pytest.mark.asyncio
async def test_a_broken_buffer_read_never_blocks_the_current_failure(monkeypatch, caplog) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)

    def broken(root):
        raise OSError("volume gone private@example.test")

    monkeypatch.setattr(mine, "_read_pending_failures", broken, raising=False)
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    rows = _fake_activity_log(conn)

    with caplog.at_level(logging.DEBUG):
        result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert result == {"success": False, "error": "refused"} and len(rows) == 1
    assert "private@example.test" not in _log_texts(caplog.records)


@pytest.mark.asyncio
async def test_two_failures_at_once_lose_no_record(monkeypatch, _failure_buffer_root) -> None:
    service, conn = _failing_service(monkeypatch)

    await asyncio.gather(
        *(service.run_automatic_invoice(PRACTICE_ID + n, "agent@example.test") for n in range(6))
    )

    assert sorted(e["practice_id"] for e in _buffer_lines(_failure_buffer_root)) == [
        PRACTICE_ID + n for n in range(6)
    ]


@pytest.mark.asyncio
async def test_a_cancelled_write_propagates(monkeypatch) -> None:
    service, conn = _failing_service(monkeypatch)

    def cancel(root, run_id, payload):
        raise asyncio.CancelledError()

    monkeypatch.setattr(mine, "_write_failure_file", cancel, raising=False)

    with pytest.raises(asyncio.CancelledError):
        await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")


@pytest.mark.asyncio
async def test_a_cancelled_replay_propagates(monkeypatch, _failure_buffer_root) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _put_pending(
        _failure_buffer_root,
        "b" * 32 + ".json",
        json.dumps(_entry("b" * 32)),
    )
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "refused"}
    )
    conn.execute = AsyncMock(side_effect=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    assert len(_pending_files(_failure_buffer_root)) == 1


# ── G09 spec round 2: one run one row, whole files, cancellation, startup ────────


@pytest.mark.asyncio
async def test_a_pdf_refused_run_whose_insert_loses_its_ack_is_replayed_into_one_row(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    monkeypatch.setattr(mine.asyncio, "sleep", AsyncMock())
    service.trigger_on_sending_invoice = AsyncMock(
        return_value={"success": False, "error": "PDF generation failed: refusal detail"}
    )
    rows = _fake_activity_log(conn, lose_ack_on={1, 2, 3})

    result = await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")

    assert "failure_recorded" not in result
    assert len(rows) == 1 and "refusal detail" in rows[0][4]
    (pending,) = _buffer_lines(_failure_buffer_root)
    assert pending["run_id"] in rows[0][4]

    await service._replay_pending_failures()

    assert len(rows) == 1
    assert _pending_files(_failure_buffer_root) == []


@pytest.mark.asyncio
async def test_a_cancel_during_the_file_write_waits_for_the_thread(
    monkeypatch, _failure_buffer_root
) -> None:
    import threading

    service, conn = _failing_service(monkeypatch)
    entered, gate = threading.Event(), threading.Event()
    real_write = mine._write_failure_file

    def blocked_write(root, run_id, payload):
        entered.set()
        assert gate.wait(10)
        real_write(root, run_id, payload)

    monkeypatch.setattr(mine, "_write_failure_file", blocked_write)
    loop = asyncio.get_running_loop()

    run = asyncio.ensure_future(service.run_automatic_invoice(PRACTICE_ID, "agent@example.test"))
    assert await loop.run_in_executor(None, entered.wait, 10)
    run.cancel()
    for _ in range(20):
        await asyncio.sleep(0)
    assert not run.done()

    gate.set()
    with pytest.raises(asyncio.CancelledError):
        await run
    (path,) = _pending_files(_failure_buffer_root)
    assert json.loads(path.read_text())["practice_id"] == PRACTICE_ID


@pytest.mark.asyncio
async def test_startup_replays_the_buffer_once_and_a_failure_never_blocks(monkeypatch) -> None:
    from types import SimpleNamespace

    from backend.app import main_api

    replayed: list[object] = []

    async def replay(db_pool):
        replayed.append(db_pool)

    monkeypatch.setattr(mine.InvoiceAutomationService, "replay_pending_failures", replay)
    pool = object()
    app = SimpleNamespace(state=SimpleNamespace(db_pool=pool))

    task = main_api._spawn_invoice_failure_replay_task(app)
    await task
    assert replayed == [pool]

    async def boom(db_pool):
        raise RuntimeError("down")

    monkeypatch.setattr(mine.InvoiceAutomationService, "replay_pending_failures", boom)
    await main_api._spawn_invoice_failure_replay_task(app)  # logs by type, never raises

    assert (
        main_api._spawn_invoice_failure_replay_task(SimpleNamespace(state=SimpleNamespace()))
        is None
    )


@pytest.mark.asyncio
async def test_the_startup_entry_replays_a_pending_file_with_only_a_pool(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    rows = _fake_activity_log(conn)
    _put_pending(
        _failure_buffer_root,
        "c" * 32 + ".json",
        json.dumps(_entry("c" * 32)),
    )

    await mine.InvoiceAutomationService.replay_pending_failures(service.db_pool)

    assert len(rows) == 1 and rows[0][3] == mine._FAILURE_REPLAY_PERFORMED_BY
    assert _pending_files(_failure_buffer_root) == []
    assert len(_replayed_files(_failure_buffer_root)) == 1


# ── round 2: per-file replay failures are logged (type and step only) ─────────────


def _item_failed_records(caplog):
    return [
        r.context
        for r in caplog.records
        if getattr(r, "context", {}).get("event") == "invoice_run_failure_replay_item_failed"
    ]


async def _replay_with_healthy_tail(service, conn, root, bad_name, bad_bytes):
    """One bad pending file sorted first, then a healthy one: the healthy one is still replayed."""
    directory = _pending_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / bad_name).write_bytes(bad_bytes)
    healthy = "z" * 32
    _put_pending(root, f"{healthy}.json", json.dumps(_entry(healthy, 7)))
    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert [r[1] for r in rows] == [7]
    assert [p.name for p in _replayed_files(root)] == [f"{healthy}.json"]
    assert bad_name in [p.name for p in _pending_files(root)]


def _assert_one_item_line(caplog, step, exc_type, bad_name):
    (context,) = _item_failed_records(caplog)
    assert context["step"] == step and context["exception_type"] == exc_type
    flat = json.dumps(context) + " ".join(r.getMessage() for r in caplog.records)
    assert bad_name not in flat and "secret-text" not in flat  # a hash, never the name or text
    assert set(context) == {"event", "step", "exception_type", "file_hash"}


@pytest.mark.asyncio
async def test_an_unreadable_pending_file_logs_the_read_step(
    monkeypatch, caplog, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    caplog.set_level(logging.ERROR)
    await _replay_with_healthy_tail(
        service, conn, _failure_buffer_root, "0-unreadable.json", b"\xff\xfe secret-text"
    )
    _assert_one_item_line(caplog, "read", "UnicodeDecodeError", "0-unreadable.json")


@pytest.mark.asyncio
async def test_a_malformed_pending_file_logs_the_parse_step(
    monkeypatch, caplog, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    caplog.set_level(logging.ERROR)
    await _replay_with_healthy_tail(
        service, conn, _failure_buffer_root, "0-bad.json", b"not json secret-text"
    )
    _assert_one_item_line(caplog, "parse", "JSONDecodeError", "0-bad.json")


@pytest.mark.asyncio
async def test_a_refused_insert_logs_the_insert_step(
    monkeypatch, caplog, _failure_buffer_root
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    caplog.set_level(logging.ERROR)
    root = _failure_buffer_root
    _put_pending(root, "0" * 32 + ".json", json.dumps(_entry("0" * 32, 1)))
    healthy = "z" * 32
    _put_pending(root, f"{healthy}.json", json.dumps(_entry(healthy, 7)))
    rows = _fake_activity_log(conn)
    inner = conn.execute.side_effect

    async def first_refused(sql, *args):
        if args[1] == 1:
            raise RuntimeError("secret-text")
        return await inner(sql, *args)

    conn.execute = AsyncMock(side_effect=first_refused)

    await service._replay_pending_failures()

    _assert_one_item_line(caplog, "insert", "RuntimeError", "0" * 32 + ".json")
    assert [r[1] for r in rows] == [7]
    assert [p.name for p in _pending_files(root)] == ["0" * 32 + ".json"]


@pytest.mark.asyncio
async def test_a_refused_move_logs_the_move_step(monkeypatch, caplog, _failure_buffer_root) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    caplog.set_level(logging.ERROR)
    root = _failure_buffer_root
    _put_pending(root, "0" * 32 + ".json", json.dumps(_entry("0" * 32, 1)))
    healthy = "z" * 32
    _put_pending(root, f"{healthy}.json", json.dumps(_entry(healthy, 7)))
    rows = _fake_activity_log(conn)
    real_move = mine._mark_failure_replayed

    def first_move_refused(root_, name):
        if name.startswith("0"):
            raise OSError("secret-text")
        return real_move(root_, name)

    monkeypatch.setattr(mine, "_mark_failure_replayed", first_move_refused)

    await service._replay_pending_failures()

    _assert_one_item_line(caplog, "move", "OSError", "0" * 32 + ".json")
    assert [p.name for p in _pending_files(root)] == ["0" * 32 + ".json"]
    assert [p.name for p in _replayed_files(root)] == [f"{healthy}.json"]
    assert sorted(r[1] for r in rows) == [1, 7]


# ── round 2: the check and the insert are serialised across processes ─────────────

_REAL_DSN = (
    os.environ.get("GARUDA_L4_TEST_DSN")
    or os.environ.get("INTAKE_TEST_DSN")
    or "postgresql://nuzantara@localhost:54329/nuzantara_test"
)


@pytest.mark.asyncio
async def test_the_lock_is_taken_before_the_check_and_both_run_in_one_transaction(
    monkeypatch,
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    order: list[str] = []
    conn.fetchval = AsyncMock(side_effect=lambda sql, *a: order.append(("lock", sql, a)))
    conn.execute = AsyncMock(side_effect=lambda sql, *a: order.append(("insert", sql, a)))
    conn.transaction.return_value.__aenter__.side_effect = lambda: order.append(("begin",))
    conn.transaction.return_value.__aexit__.side_effect = lambda *a: order.append(("end",)) or False

    await service._insert_failure_row(PRACTICE_ID, "agent@example.test", "d (run x)", "x")

    assert [step[0] for step in order] == ["begin", "lock", "insert", "end"]
    assert "pg_advisory_xact_lock(hashtextextended" in order[1][1]
    assert order[1][2] == (mine._run_marker("x"), mine._FAILURE_RECORD_LOCK_SEED)


_PG_DEADLINE = 20  # seconds for the whole interleaving: a deadline, never a delay
_PG_COMMAND_TIMEOUT = 10  # seconds per database command, on every connection and the pool
_PG_CLEANUP_TIMEOUT = 5  # seconds per cleanup step

# A transaction-scoped advisory lock on a bigint key shows in pg_locks as classid = high 32 bits,
# objid = low 32 bits, objsubid = 1. The key is computed by the database from the module's inputs.
_WAITING_ON_KEY_SQL = (
    "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
    " AND pid = $1 AND objsubid = 1"
    " AND ((classid::bigint << 32) | objid::bigint) = $2::bigint)"
)


async def _close_connection(conn) -> None:
    try:
        await asyncio.wait_for(conn.close(), _PG_CLEANUP_TIMEOUT)
    except Exception:  # noqa: BLE001 - a hung close falls back to dropping the socket
        conn.terminate()


async def _close_pool(pool) -> None:
    try:
        await asyncio.wait_for(pool.close(), _PG_CLEANUP_TIMEOUT)
    except Exception:  # noqa: BLE001 - a hung close falls back to dropping every connection
        pool.terminate()


async def _reap(
    task: asyncio.Task,
    *terminable,
    bounds: tuple[float, float, float] = (_PG_CLEANUP_TIMEOUT,) * 3,
) -> None:
    """Cancel the task and leave it finished and observed, with every wait bounded.

    Sequence: cancel; bounded wait; if pending, terminate the resources it can be blocked on (pool
    first, then the side connection); bounded wait; if pending, cancel a SECOND time; bounded
    wait; if still pending, fail naming the task as unfinished. The second cancel is needed with
    asyncpg 0.31: a cancelled query leaves its cancel_waiter unresolved after terminate(), so
    only another cancel finishes a task that sits in ROLLBACK. Never an unbounded await.
    """
    first, second, third = bounds
    if not task.done():
        task.cancel()
        done, _pending = await asyncio.wait({task}, timeout=first)
        if not done:
            for resource in terminable:
                resource.terminate()
            done, _pending = await asyncio.wait({task}, timeout=second)
            if not done:
                task.cancel()
                done, _pending = await asyncio.wait({task}, timeout=third)
                if not done:
                    raise AssertionError(f"the recording task is still unfinished: {task!r}")
    if not task.cancelled():
        task.exception()


async def _drop_scratch_schema(dsn: str, schema: str) -> None:
    """Drop the scratch schema on a fresh connection of its own; a failure to connect is raised."""
    conn = await asyncpg.connect(
        dsn, timeout=_PG_CLEANUP_TIMEOUT, command_timeout=_PG_CLEANUP_TIMEOUT
    )
    try:
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    finally:
        await _close_connection(conn)


@pytest.mark.asyncio
async def test_concurrent_recordings_of_one_run_leave_exactly_one_row_in_postgres() -> None:
    """Real PostgreSQL, a scratch schema in an existing test database (no database created).

    Deterministic interleaving, no sleep: a side connection takes the module's lock for the run
    marker and inserts the marker row WITHOUT committing. The code under test then records the
    same run on another connection. The test polls by queries only (bounded by a count) until the
    task is done or its backend waits on the advisory lock of THAT marker's key in pg_locks, then
    commits the side transaction. With the lock the task was seen waiting and one row remains;
    without it the task finishes at once on a snapshot that cannot see the side row, and two rows
    remain. Cleanup: the schema drop is registered before CREATE SCHEMA is sent and runs last, on
    a fresh connection of its own; the recording task is cancelled and, if it does not finish
    within a bound, the pool and the side connection are terminated, then the task is cancelled a
    second time, every wait bounded, and its outcome is retrieved, before any connection is
    closed normally.
    """
    schema = f"inv_run_lock_{os.getpid()}"
    waiting = False
    count = None
    async with contextlib.AsyncExitStack() as stack:
        try:
            admin = await asyncpg.connect(_REAL_DSN, timeout=3, command_timeout=_PG_COMMAND_TIMEOUT)
        except (OSError, asyncpg.PostgresError, asyncio.TimeoutError) as exc:
            if os.environ.get("CI"):
                raise
            pytest.skip(f"no test PostgreSQL reachable: {type(exc).__name__}")
        # LIFO: the drop registered first runs last, on its own connection, even if CREATE
        # SCHEMA was applied and its acknowledgement lost.
        stack.push_async_callback(_drop_scratch_schema, _REAL_DSN, schema)
        stack.push_async_callback(_close_connection, admin)

        async with asyncio.timeout(_PG_DEADLINE):
            await admin.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            await admin.execute(f'CREATE SCHEMA "{schema}"')
            await admin.execute(
                f'CREATE TABLE "{schema}".activity_log (id serial PRIMARY KEY, entity_type text,'
                " entity_id integer, action text, performed_by text, description text)"
            )
            lock_sql = getattr(mine, "_FAILURE_RECORD_LOCK_SQL", None)
            lock_seed = getattr(mine, "_FAILURE_RECORD_LOCK_SEED", None)
            run_id = "c" * 32
            marker = mine._run_marker(run_id)
            key = await admin.fetchval(
                "SELECT hashtextextended($1::text, $2::bigint)", marker, lock_seed
            )
            settings = {"search_path": schema}
            side = await asyncpg.connect(
                _REAL_DSN, server_settings=settings, command_timeout=_PG_COMMAND_TIMEOUT
            )
            stack.push_async_callback(_close_connection, side)
            pool = await asyncpg.create_pool(
                _REAL_DSN,
                min_size=1,
                max_size=1,
                server_settings=settings,
                command_timeout=_PG_COMMAND_TIMEOUT,
            )
            stack.push_async_callback(_close_pool, pool)
            async with pool.acquire() as conn:
                pid = await conn.fetchval("SELECT pg_backend_pid()")
            side_tx = side.transaction()
            await side_tx.start()
            if lock_sql is not None:
                await side.fetchval(lock_sql, marker, lock_seed)
            await side.execute(
                mine._FAILURE_INSERT_SQL,
                "practice",
                PRACTICE_ID,
                "invoice_run_failed",
                "side@example.test",
                f"d {marker}",
                marker,
            )
            service = mine.InvoiceAutomationService.__new__(mine.InvoiceAutomationService)
            service.db_pool = pool
            task = asyncio.ensure_future(
                service._insert_failure_row(
                    PRACTICE_ID, "agent@example.test", f"d {marker}", run_id
                )
            )
            stack.push_async_callback(_reap, task, pool, side)
            for _ in range(2000):
                if task.done():
                    break
                waiting = await admin.fetchval(_WAITING_ON_KEY_SQL, pid, key)
                if waiting:
                    # the oracle names the run-marker lock, not just any lock of that backend
                    other = await admin.fetchval("SELECT $1::bigint # 1", key)
                    assert not await admin.fetchval(_WAITING_ON_KEY_SQL, pid, other)
                    break
            else:
                pytest.fail("the recording neither finished nor waited on the advisory lock")
            await side_tx.commit()
            # shielded: if the body deadline fires here its cancellation must not enter the task
            # (it can sit in ROLLBACK on an unresolved cancel waiter); the parent leaves the
            # timeout and the exit stack's bounded reaper cancels the task itself.
            await asyncio.shield(task)
            count = await admin.fetchval(f'SELECT count(*) FROM "{schema}".activity_log')
    assert waiting, "the recording did not wait on the run-marker advisory lock"
    assert count == 1, f"expected exactly one row for the run, found {count}"


NUMBER = "INV-202612-00007"


def _text_of(row):
    return row[-2]


@pytest.mark.asyncio
async def test_a_failure_after_the_mail_names_the_number_before_the_run_marker(
    monkeypatch,
) -> None:
    service, conn, _, _ = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    monkeypatch.setattr(
        mine, "record_email_result", AsyncMock(side_effect=RuntimeError("audit unavailable"))
    )
    result = await _run(service)(PRACTICE_ID, "agent@example.test")
    assert result["invoice_number"] == "INV-202611-00001"
    (row,) = _failure_rows(conn)
    text = _text_of(row)
    assert f"Invoice number of this run: {result['invoice_number']}." in text
    assert text.endswith(")") and text.rstrip().rsplit(" (run ", 1)[1].endswith(")")
    assert text.index("Invoice number of this run") < text.index("(run ")


@pytest.mark.asyncio
async def test_a_failure_where_nothing_left_never_names_a_number(monkeypatch) -> None:
    service, conn, gen, _ = _build(mine, monkeypatch)
    _script(conn, practice=_practice(), client=client_data(), row=practice_row())
    gen.generate = MagicMock(side_effect=ValueError("refused"))
    result = await _run(service)(PRACTICE_ID, "agent@example.test")
    assert result["invoice_number"] == "INV-202611-00001"  # the result carries it ...
    (row,) = _failure_rows(conn)
    assert "No invoice was issued" in _text_of(row)  # ... the row does not
    assert "Invoice number" not in _text_of(row) and "INV-" not in _text_of(row)


@pytest.mark.asyncio
async def test_a_buffered_failure_keeps_the_number_and_the_replay_writes_it(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn = _failing_service(
        monkeypatch,
        {
            "success": False,
            "error_code": "invoice_run_raised",
            "error": "x",
            "delivery_may_have_occurred": True,
            "invoice_number": NUMBER,
        },
    )
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    (pending,) = _pending_files(_failure_buffer_root)
    assert json.loads(pending.read_text())["invoice_number"] == NUMBER
    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert len(rows) == 1
    assert f"Invoice number of this run: {NUMBER}." in rows[0][4]
    assert rows[0][4].index("Invoice number") < rows[0][4].index(" (run ")
    conn.execute.reset_mock()
    await service._replay_pending_failures()
    assert conn.execute.await_count == 0 and len(rows) == 1


@pytest.mark.asyncio
async def test_a_buffer_without_a_number_has_no_key(monkeypatch, _failure_buffer_root) -> None:
    service, _ = _failing_service(
        monkeypatch, {"success": False, "error_code": "invoice_run_raised", "error": "x"}
    )
    await service.run_automatic_invoice(PRACTICE_ID, "agent@example.test")
    (pending,) = _pending_files(_failure_buffer_root)
    assert "invoice_number" not in json.loads(pending.read_text())


@pytest.mark.asyncio
async def test_an_old_buffer_file_without_the_key_replays_as_before(
    monkeypatch, _failure_buffer_root
) -> None:
    service, conn = _failing_service(monkeypatch)
    entry = {**_entry("oldrun1"), "delivery_may_have_occurred": True}
    _put_pending(_failure_buffer_root, "oldrun1.json", json.dumps(entry))
    rows = _fake_activity_log(conn)
    await service._replay_pending_failures()
    assert len(rows) == 1
    assert "Invoice number" not in rows[0][4] and rows[0][4].endswith("(run oldrun1)")
