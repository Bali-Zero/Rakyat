"""An invoice of ours that comes back from a chat is parked, and no gate files it on anybody.

The PDFs are made by the real generator and read by the real text layer of the intake, so a new
form of the invoice that the rule does not know turns this red. Every buyer here is synthetic, and
the issuers are only read at runtime.
"""

from __future__ import annotations

import json
import os
import uuid

import asyncpg
import pytest
import pytest_asyncio

from backend.services.intake import auto_attach
from backend.services.intake.own_invoice import own_invoice_number
from backend.services.intake.preprocess import _extract_pdf_textlayer_sync
from backend.services.intake.routing import route_stage
from backend.services.invoicing.entities import ENTITIES
from backend.services.invoicing.invoice_generator import InvoiceGenerator, group_npwp

_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
)
NUMBER = "INV-202601-04242"
ISSUER, OTHER_ISSUER = list(ENTITIES.values())[:2]


def read(entity=ISSUER, **more) -> dict:
    """What the classify stage keeps of an invoice."""
    buyer = {
        "practice_id": 4242,
        "client_name": "Synthetic Client",
        "client_email": "client@example.test",
        "client_phone": None,
        "client_address": None,
        "practice_type": "synthetic_code",
        "practice_description": "Investor KITAS 2 Years (Extend)",
        "quoted_price": 5_000_000,
        "invoice_number": NUMBER,
    }
    pdf = InvoiceGenerator().generate(**(buyer | more), entity=entity)
    return paper(*_extract_pdf_textlayer_sync(pdf, 5))


def paper(*texts: str, via: str = "textlayer") -> dict:
    return {"ocr_text_per_page": [{"text": text, "via": via} for text in texts]}


def text_of(classified: dict) -> str:
    return classified["ocr_text_per_page"][0]["text"]


@pytest.mark.parametrize("key", sorted(ENTITIES))
@pytest.mark.parametrize(
    "more",
    [
        {},
        {"bill_to_company": "PT CONTOH SATU", "bill_to_npwp": "01.234.567.8-901.000"},
        {"discount_amount": 500_000},
        {"pph_label": "Tax PPh 23 2%", "pph_amount": 100_000},
    ],
)
def test_the_pdf_that_kita_makes_is_known_for_every_issuer(key, more):
    assert own_invoice_number(read(ENTITIES[key], **more)) == NUMBER


def test_the_form_used_before_is_known_as_well():
    name = ISSUER.company_name
    old = (
        f"INVOICE\n{name}\nasya@example.test | +62 0\nNPWP: {ISSUER.tax_id}\n{NUMBER}\nBILL TO\n"
        "Synthetic Client\nPractice ID: #4242\nTOTAL DUE: IDR 1\nPAYMENT INFORMATION\n"
        f"Account Name: {name}\n{name} | Bali, Indonesia"
    )
    assert own_invoice_number(paper(old)) == NUMBER
    assert own_invoice_number(paper(old.replace(" | Bali, Indonesia", ""))) is None


def test_anything_that_is_not_the_whole_pdf_waits_for_a_person():
    text = text_of(read())
    assert own_invoice_number(paper(text)) == NUMBER
    two_pages = read(discount_amount=500_000, pph_label="Tax PPh 23 2%", pph_amount=90_000)
    assert len(two_pages["ocr_text_per_page"]) == 2
    for other in (
        two_pages,
        paper(text, via="apple_vision"),
        paper(text, "REPUBLIC OF EXAMPLE PASSPORT"),
        paper(text + "\nSIX MILLION RUPIAH"),
        paper("10:05 1 of 1\n" + text),
        paper(text.replace("INVOICE", "INVOICE\nDRAFT", 1)),
        paper(text.replace("#4242", "#4243")),
        paper(text + "\n" + text.replace("4242", "4243")),
        paper(text.replace(group_npwp(ISSUER.tax_id), group_npwp(OTHER_ISSUER.tax_id))),
        paper(text.replace(ISSUER.company_name, "PT CONTOH DUA")),
        paper(f"Transfer successful\nTo {ISSUER.company_name}\nNPWP: {ISSUER.tax_id}\n{NUMBER}"),
        paper(),
        {"ocr_text_per_page": ["not a page"]},
        {},
    ):
        assert own_invoice_number(other) is None, other


@pytest_asyncio.fixture
async def arrive():
    """Route one paper that the reader took for the passport of a client of ours."""
    pool = await asyncpg.create_pool(_DB_URL, min_size=1, max_size=4)
    tag, passport = f"own-invoice-{uuid.uuid4().hex[:10]}", "OWN" + uuid.uuid4().hex[:8].upper()
    client = await pool.fetchval(
        "INSERT INTO clients (full_name, passport_number) VALUES ($1, $2) RETURNING id",
        tag,
        passport,
    )

    async def route(classified: dict) -> tuple[dict, str, dict]:
        key = f"{tag}-{uuid.uuid4().hex[:8]}"
        instance = await pool.fetchval(
            "INSERT INTO document_instances (blob_hash, pipeline_version, blob_path, first_source)"
            " VALUES ($1, 'v1', '/tmp/none.pdf', 'whatsapp') RETURNING id",
            key,
        )
        queue = await pool.fetchval(
            "INSERT INTO intake_queue (instance_id, source, source_ref, blob_path, blob_hash,"
            " pipeline_version, status, stage, intake_key, stage_output) VALUES ($1, 'whatsapp', $2,"
            " '/tmp/none.pdf', $3, 'v1', 'processing', 'route', $2, $4::jsonb) RETURNING id",
            instance,
            key,
            key,
            json.dumps(
                {
                    "classify": classified,
                    "extract": {
                        "doc_type": "passport",
                        "fields": {"passport_no": {"value": passport}},
                    },
                }
            ),
        )
        result = await route_stage({"id": queue, "pipeline_version": "v1"}, "route", pool)
        row = await pool.fetchrow(
            "SELECT status, commit_gate FROM document_routing_proposal WHERE queue_id = $1", queue
        )
        return result, row["status"], json.loads(row["commit_gate"])

    try:
        yield route
    finally:
        await pool.execute("DELETE FROM intake_queue WHERE intake_key LIKE $1", f"{tag}%")
        await pool.execute("DELETE FROM document_instances WHERE blob_hash LIKE $1", f"{tag}%")
        await pool.execute("DELETE FROM clients WHERE id = $1", client)
        await pool.close()


@pytest.mark.asyncio
async def test_it_is_parked_and_never_offered_to_a_gate(arrive, monkeypatch):
    offered = []

    async def gate(payload, *_args, **_kwargs):
        offered.append(payload["id"])
        return {"committed": False, "skipped": "test"}

    monkeypatch.setattr(auto_attach, "try_auto_attach", gate)
    monkeypatch.delenv("INTAKE_QUARANTINE_ENABLED", raising=False)
    invoice = read()

    _, status, kept = await arrive(invoice)
    assert (status, kept["own_invoice"], kept["noise"]) == ("quarantine", NUMBER, False)
    assert offered == []

    monkeypatch.setenv("INTAKE_QUARANTINE_ENABLED", "false")
    result, status, _ = await arrive(invoice)
    assert (status, result["auto_attach"]) == ("review_pending", {"skipped": "own_invoice"})
    assert offered == []

    monkeypatch.delenv("INTAKE_QUARANTINE_ENABLED")
    result, status, kept = await arrive(paper(text_of(invoice), via="apple_vision"))
    assert (status, kept["own_invoice"]) == ("review_pending", None)
    assert offered == [result["proposal_id"]], "the same words on a photo go the way of every paper"
