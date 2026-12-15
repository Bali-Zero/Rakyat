"""A regenerated invoice keeps the number it was first issued with (one number per run).

The run decides ONE number: the stored ``invoices.invoice_number`` of the practice when it is
not blank (whatever its shape), else a freshly minted one. That value goes to the PDF
generator, the upsert, the client and accounting mails, the timeline, the activity log, the
Drive file name and the documents row. The generator prints the number it is given.
Everything is mocked and synthetic: nothing is delivered or written.
"""

from __future__ import annotations

import io
import json
import re
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.services.invoicing.invoice_generator import _REPORTLAB_AVAILABLE, InvoiceGenerator
from backend.services.invoicing.invoice_service import _INVOICE_UPSERT_SQL
from backend.tests.unit.services.invoicing.test_invoice_issuer_service import (
    A_KEY,
    binding_row,
    client_data,
    db_pool,  # noqa: F401  (fixture)
    env,  # noqa: F401  (fixture)
    lookup_row,
    practice_data,
    practice_row,
    stored_lookup,
    synth,  # noqa: F401  (fixture)
)

STORED = "INV-202611-00123"


async def _run(service, lookup):
    conn = service.db_pool._conn
    conn.fetchrow = AsyncMock(
        side_effect=[practice_data(), client_data(), lookup, practice_row(), binding_row(A_KEY)]
    )
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    # Mint as the real generator would: from the clock, here already in December.
    service.invoice_generator.generate_invoice_number = MagicMock(return_value="INV-202612-00001")
    result = await service.trigger_on_sending_invoice(1, "agent@example.test")
    return result, conn


def _upsert_number(conn) -> str:
    for call in conn.fetchrow.call_args_list:
        if call.args and call.args[0] is _INVOICE_UPSERT_SQL:
            return call.args[3]
    raise AssertionError("upsert never executed")


def _logged_numbers(conn) -> str:
    return " ".join(str(c.args) for c in conn.execute.call_args_list)


def _carried_everywhere(service, conn, email_client, number):
    gen = service.invoice_generator
    assert gen.generate.call_args.kwargs["invoice_number"] == number
    assert _upsert_number(conn) == number
    payloads = [c.kwargs["json"] for c in email_client.post.call_args_list]
    assert payloads and all(number in json.dumps(p) for p in payloads)  # client + accounting
    assert number in _logged_numbers(conn)  # timeline + activity log
    drive_kwargs = service.drive_service.upload_file_to_folder.call_args.kwargs
    assert drive_kwargs["file_name"] == f"Invoice_{number}.pdf"
    documents = [c.args[1] for c in conn.execute.call_args_list if "SET documents" in c.args[0]]
    assert documents[0]["invoice"]["invoice_number"] == number


@pytest.mark.asyncio
async def test_regeneration_in_a_later_month_keeps_the_stored_number(env, synth):  # noqa: F811
    service, _, email_client = env
    lookup = {**stored_lookup(A_KEY), "existing_invoice_number": STORED}
    result, conn = await _run(service, lookup)
    assert result["success"] is True
    assert result["invoice_number"] == STORED
    _carried_everywhere(service, conn, email_client, STORED)
    service.invoice_generator.generate_invoice_number.assert_not_called()
    # The issue date and generated_at stay the new ones.
    generated_at = [
        c.args[11] for c in conn.fetchrow.call_args_list if c.args[0] is _INVOICE_UPSERT_SQL
    ]
    assert generated_at[0] is not None
    assert abs(datetime.now(timezone.utc) - generated_at[0]) < timedelta(minutes=5)


@pytest.mark.asyncio
@pytest.mark.parametrize("stored", [None, "", "   "])
async def test_a_null_or_blank_stored_number_is_minted_once(env, synth, stored):  # noqa: F811
    service, _, email_client = env
    lookup = {**stored_lookup(A_KEY), "existing_invoice_number": stored}
    result, conn = await _run(service, lookup)
    assert result["invoice_number"] == "INV-202612-00001"
    _carried_everywhere(service, conn, email_client, "INV-202612-00001")
    service.invoice_generator.generate_invoice_number.assert_called_once_with(1)


def _documents(number, *, as_json: bool):
    documents = {"invoice": {"invoice_number": number}}
    return json.dumps(documents) if as_json else documents


@pytest.mark.asyncio
@pytest.mark.parametrize("as_json", [False, True])
async def test_a_number_only_in_documents_is_kept(env, synth, as_json):  # noqa: F811
    """The mail went out, the invoices write failed: documents holds what the client has."""
    service, _, email_client = env
    lookup = {
        **stored_lookup(A_KEY),
        "existing_invoice_number": None,
        "practice_documents": _documents(STORED, as_json=as_json),
    }
    result, conn = await _run(service, lookup)
    assert result["invoice_number"] == STORED
    _carried_everywhere(service, conn, email_client, STORED)
    service.invoice_generator.generate_invoice_number.assert_not_called()


@pytest.mark.asyncio
async def test_the_invoices_number_wins_over_a_different_documents_number(env, synth):  # noqa: F811
    service, _, email_client = env
    lookup = {
        **stored_lookup(A_KEY),
        "existing_invoice_number": STORED,
        "practice_documents": _documents("INV-202610-00009", as_json=False),
    }
    result, conn = await _run(service, lookup)
    assert result["invoice_number"] == STORED
    _carried_everywhere(service, conn, email_client, STORED)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["", "   ", None, 12345, ["INV-1"], {"n": 1}])
async def test_a_non_string_or_blank_documents_number_is_minted(env, synth, bad):  # noqa: F811
    service, _, email_client = env
    lookup = {
        **stored_lookup(A_KEY),
        "existing_invoice_number": None,
        "practice_documents": _documents(bad, as_json=False),
    }
    result, conn = await _run(service, lookup)
    assert result["invoice_number"] == "INV-202612-00001"
    _carried_everywhere(service, conn, email_client, "INV-202612-00001")


@pytest.mark.asyncio
async def test_a_failure_after_the_number_was_decided_carries_it(env, synth):  # noqa: F811
    service, _, _ = env
    conn = service.db_pool._conn
    lookup = {**stored_lookup(A_KEY), "existing_invoice_number": STORED}
    conn.fetchrow = AsyncMock(
        side_effect=[
            practice_data(),
            client_data(),
            lookup,
            practice_row(),
            OSError("write failed"),
        ]
    )
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    result = await service.trigger_on_sending_invoice(1, "agent@example.test")
    assert result["success"] is False
    assert result["invoice_number"] == STORED


@pytest.mark.asyncio
async def test_a_failure_before_the_number_was_decided_carries_none(env, synth):  # noqa: F811
    service, _, _ = env
    conn = service.db_pool._conn
    conn.fetchrow = AsyncMock(side_effect=OSError("down"))
    result = await service.trigger_on_sending_invoice(1, "agent@example.test")
    assert result["success"] is False
    assert "invoice_number" not in result


_HOSTILE_DOCUMENTS = ["[" * 200_000 + "]" * 200_000, "1" * 6000]


@pytest.mark.parametrize("hostile", _HOSTILE_DOCUMENTS)
def test_the_documents_helper_never_raises(hostile):
    from backend.services.invoicing.invoice_service import _documents_invoice_number

    assert _documents_invoice_number(hostile) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("hostile", _HOSTILE_DOCUMENTS)
async def test_hostile_documents_with_a_blank_invoices_number_are_minted(env, synth, hostile):  # noqa: F811
    service, _, email_client = env
    lookup = {
        **stored_lookup(A_KEY),
        "existing_invoice_number": "  ",
        "practice_documents": hostile,
    }
    result, conn = await _run(service, lookup)
    assert result["success"] is True
    assert result["invoice_number"] == "INV-202612-00001"
    _carried_everywhere(service, conn, email_client, "INV-202612-00001")


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [ValueError("bad"), RuntimeError("boom")])
async def test_a_pdf_failure_carries_the_number_the_generator_received(env, synth, error):  # noqa: F811
    service, _, _ = env
    lookup = {**stored_lookup(A_KEY), "existing_invoice_number": STORED}
    conn = service.db_pool._conn
    conn.fetchrow = AsyncMock(side_effect=[practice_data(), client_data(), lookup])
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    service.invoice_generator.generate = MagicMock(side_effect=error)
    result = await service.trigger_on_sending_invoice(1, "agent@example.test")
    assert result["success"] is False and result["error"].startswith("PDF generation failed")
    assert service.invoice_generator.generate.call_args.kwargs["invoice_number"] == STORED
    assert result["invoice_number"] == STORED


@pytest.mark.asyncio
async def test_a_stored_number_of_another_shape_is_kept(env, synth):  # noqa: F811
    service, _, email_client = env
    lookup = {**stored_lookup(A_KEY), "existing_invoice_number": "OLD/2026/77"}
    result, conn = await _run(service, lookup)
    assert result["invoice_number"] == "OLD/2026/77"
    _carried_everywhere(service, conn, email_client, "OLD/2026/77")


@pytest.mark.asyncio
async def test_first_issue_across_a_month_boundary_prints_one_number(  # noqa: F811
    env, synth, monkeypatch
):
    """The clock crosses the month between two mints: only one mint exists now."""
    monkeypatch.setattr(
        "backend.services.invoicing.invoice_service.resolve_invoice_entity",
        lambda code, at: synth[A_KEY],
    )
    service, _, email_client = env
    conn = service.db_pool._conn
    conn.fetchrow = AsyncMock(
        side_effect=[
            practice_data(),
            client_data(),
            lookup_row(),
            practice_row(),
            binding_row(A_KEY),
        ]
    )
    conn.fetchval = AsyncMock(return_value=None)
    conn.execute = AsyncMock()
    service.invoice_generator.generate_invoice_number = MagicMock(
        side_effect=["INV-202611-00001", "INV-202612-00001"]
    )
    result = await service.trigger_on_sending_invoice(1, "agent@example.test")
    assert result["invoice_number"] == "INV-202611-00001"
    assert service.invoice_generator.generate_invoice_number.call_count == 1
    _carried_everywhere(service, conn, email_client, "INV-202611-00001")


def _pdf_text(pdf: bytes) -> str:
    from pypdf import PdfReader

    return " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


_GENERATE_KWARGS = {
    "practice_id": 42,
    "client_name": "Example Client",
    "client_email": None,
    "client_phone": None,
    "client_address": None,
    "practice_type": "KITAS",
    "practice_description": "Synthetic",
    "quoted_price": 5_000_000,
}


@pytest.mark.skipif(not _REPORTLAB_AVAILABLE, reason="reportlab not installed")
def test_the_generator_prints_the_number_it_is_given():
    pdf = InvoiceGenerator().generate(**_GENERATE_KWARGS, invoice_number="INV-202611-00042")
    text = _pdf_text(pdf)
    assert "INV-202611-00042" in text
    assert not re.search(r"INV-\d{6}-00042", text.replace("INV-202611-00042", ""))


@pytest.mark.skipif(not _REPORTLAB_AVAILABLE, reason="reportlab not installed")
def test_the_generator_still_mints_when_no_number_is_given(monkeypatch):
    monkeypatch.setattr(
        InvoiceGenerator, "generate_invoice_number", lambda self, practice_id: "INV-MINTED-00042"
    )
    assert "INV-MINTED-00042" in _pdf_text(InvoiceGenerator().generate(**_GENERATE_KWARGS))
