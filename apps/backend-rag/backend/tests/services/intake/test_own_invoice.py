"""An invoice of ours that comes back from a chat is parked, and no gate files it on anybody.

The PDFs are made by the real generator and read by the real text layer of the intake, so a new
form of the invoice that the rule does not know turns this red. Every buyer here is synthetic, and
the issuers are only read at runtime.
"""

from __future__ import annotations

import io
import json
import os
import sys
import uuid

import asyncpg
import pytest
import pytest_asyncio
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import FreeText
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from backend.services.intake import auto_attach, routing, writer
from backend.services.intake.own_invoice import own_invoice, prints_our_invoice
from backend.services.intake.preprocess import _extract_pdf_textlayer_sync
from backend.services.intake.routing import route_stage
from backend.services.invoicing.entities import ENTITIES
from backend.services.invoicing.invoice_generator import InvoiceGenerator, group_npwp

_DB_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://nuzantara@localhost:5432/nuzantara_test"
)
NUMBER = "INV-202601-04242"
ISSUER, OTHER_ISSUER = list(ENTITIES.values())[:2]


def made(entity=ISSUER, **more) -> bytes:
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
    return InvoiceGenerator().generate(**(buyer | more), entity=entity)


def read(pdf: bytes) -> dict:
    """What the classify stage keeps of a PDF."""
    return paper(*_extract_pdf_textlayer_sync(pdf, 5))


def known(classified: dict, path: str) -> str | None:
    """The number of an invoice that is parked."""
    number, as_we_made_it = own_invoice(classified, path)
    return number if as_we_made_it else None


@pytest.fixture
def on_disk(tmp_path):
    def write(content: bytes) -> str:
        path = tmp_path / uuid.uuid4().hex
        path.write_bytes(content)
        return str(path)

    return write


def changed(change, first_words: str = "\n% ReportLab Generated PDF document") -> bytes:
    """Our PDF after somebody has put something on it, or after it."""
    out = PdfWriter(clone_from=io.BytesIO(made()))
    out.add_metadata({"/Producer": "ReportLab PDF Library"})
    change(out)
    out.pdf_header = "%PDF-1.4" + first_words
    done = io.BytesIO()
    out.write(done)
    return done.getvalue()


def drawn(draw):
    """Whatever ``draw`` puts on a sheet, flattened on our page."""

    def change(out: PdfWriter) -> None:
        sheet = io.BytesIO()
        canvas = Canvas(sheet, pagesize=A4)
        draw(canvas)
        canvas.save()
        out.pages[0].merge_page(PdfReader(sheet).pages[0])

    return change


def picture(canvas: Canvas, size: int = 250) -> None:
    canvas.drawInlineImage(Image.new("RGB", (60, 40), "navy"), 100, 300, size, size)


def picture_in_a_form(canvas: Canvas) -> None:
    canvas.beginForm("photo")
    picture(canvas, 1)
    canvas.endForm()
    canvas.scale(300, 300)
    canvas.doForm("photo")


def signature(canvas: Canvas) -> None:
    pen = canvas.beginPath()
    pen.moveTo(100, 100)
    for x in range(100, 200, 10):
        pen.curveTo(x, 90, x + 5, 120, x + 10, 100)
    canvas.drawPath(pen)


def strokes(canvas: Canvas) -> None:
    for x in range(100, 200, 5):
        canvas.line(x, 100, x + 4, 120)


def with_a_note(out: PdfWriter) -> None:
    out.add_annotation(0, FreeText(text="PAID, passport attached", rect=(50, 50, 200, 90)))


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
def test_the_pdf_that_kita_makes_is_known_for_every_issuer(key, more, on_disk):
    pdf = made(ENTITIES[key], **more)
    assert known(read(pdf), on_disk(pdf)) == NUMBER


@pytest.mark.parametrize(
    "change",
    [
        drawn(picture),
        drawn(lambda canvas: picture(canvas, 20)),
        drawn(picture_in_a_form),
        drawn(signature),
        drawn(strokes),
        drawn(lambda canvas: canvas.linearGradient(0, 0, 90, 90, ("red", "navy"))),
        with_a_note,
        lambda out: out.add_metadata({"/Producer": "macOS Quartz PDFContext"}),
        lambda out: out.add_attachment("passport.jpg", b"synthetic"),
        lambda out: out.add_blank_page(),
    ],
    ids=(
        "picture small-picture picture-in-a-form signature strokes shading note other-program"
        " attachment page"
    ).split(),
)
def test_what_the_text_does_not_say_keeps_it_in_review(change, on_disk):
    invoice = read(made())
    assert known(invoice, on_disk(changed(lambda out: None))) == NUMBER
    assert known(invoice, on_disk(changed(change))) is None


def test_our_invoice_that_was_edited_and_saved_again_waits(on_disk):
    same, saved_again = changed(lambda _: None), changed(lambda _: None, first_words="")
    assert read(same) == read(saved_again) == read(made())
    assert known(read(same), on_disk(same)) == NUMBER
    assert own_invoice(read(saved_again), on_disk(saved_again)) == (NUMBER, False)


def test_a_file_that_is_gone_or_is_no_pdf_waits(on_disk):
    """A Word file gives its text in one piece, and drops the pictures."""
    invoice = read(made())
    saved_again = made() + b"\n%%EOF"
    for path in (None, "/nowhere/invoice.pdf", on_disk(b"PK synthetic docx"), on_disk(saved_again)):
        assert known(invoice, path) is None


def test_it_never_stops_the_worker(monkeypatch, on_disk):
    invoice, path = read(made()), on_disk(made())
    for long in (f"INV-202601-{'1' * 9000}", f"PRACTICE ID: #{'1' * 9000}"):
        assert known(paper(text_of(invoice) + long), path) is None
    monkeypatch.setitem(sys.modules, "backend.services.invoicing.entities", None)
    assert known(invoice, path) is None, "no settings, no issuers"


def test_the_form_used_before_is_known_as_well(on_disk):
    path = on_disk(made())
    name = ISSUER.company_name
    old = (
        f"INVOICE\n{name}\nasya@example.test | +62 0\nNPWP: {ISSUER.tax_id}\n{NUMBER}\nBILL TO\n"
        "Synthetic Client\nPractice ID: #4242\nTOTAL DUE: IDR 1\nPAYMENT INFORMATION\n"
        f"Account Name: {name}\n{name} | Bali, Indonesia"
    )
    assert known(paper(old), path) == NUMBER
    assert known(paper(old.replace(" | Bali, Indonesia", "")), path) is None


def test_anything_that_is_not_the_whole_pdf_waits_for_a_person(on_disk):
    path = on_disk(made())
    text = text_of(read(made()))
    assert known(paper(text), path) == NUMBER
    two_pages = read(made(discount_amount=500_000, pph_label="Tax PPh 23 2%", pph_amount=90_000))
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
        assert known(other, path) is None, other


@pytest_asyncio.fixture
async def arrive(on_disk):
    """Route one paper that the reader took for the passport of a client of ours."""
    pool = await asyncpg.create_pool(_DB_URL, min_size=1, max_size=4)
    file = on_disk(made())
    tag, passport = f"own-invoice-{uuid.uuid4().hex[:10]}", "OWN" + uuid.uuid4().hex[:8].upper()
    client = await pool.fetchval(
        "INSERT INTO clients (full_name, passport_number) VALUES ($1, $2) RETURNING id",
        tag,
        passport,
    )

    refused: dict[str, bool] = {}

    async def route(classified: dict, file: str = file) -> tuple[dict, str, dict]:
        queue = await enqueue(classified, file)
        result = await route_stage({"id": queue, "pipeline_version": "v1"}, "route", pool)
        row = await pool.fetchrow(
            "SELECT * FROM document_routing_proposal WHERE queue_id = $1", queue
        )
        async with pool.acquire() as conn, conn.transaction():
            for actor in ("system:any-gate", "person@example.test", "system:hitl"):
                plan = await writer.plan_commit(dict(row), conn, committed_by=actor)
                refused[actor] = any("invoice of ours" in why for why in plan.block_reasons)
        return result, row["status"], json.loads(row["commit_gate"])

    async def enqueue(classified: dict, file: str) -> int:
        key = f"{tag}-{uuid.uuid4().hex[:8]}"
        instance = await pool.fetchval(
            "INSERT INTO document_instances (blob_hash, pipeline_version, blob_path, first_source)"
            " VALUES ($1, 'v1', '/tmp/none.pdf', 'whatsapp') RETURNING id",
            key,
        )
        return await pool.fetchval(
            "INSERT INTO intake_queue (instance_id, source, source_ref, blob_path, blob_hash,"
            " pipeline_version, status, stage, intake_key, stage_output) VALUES ($1, 'whatsapp', $2,"
            " $5, $3, 'v1', 'processing', 'route', $2, $4::jsonb) RETURNING id",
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
            file,
        )

    try:
        route.refused = refused
        yield route
    finally:
        await pool.execute("DELETE FROM intake_queue WHERE intake_key LIKE $1", f"{tag}%")
        await pool.execute("DELETE FROM document_instances WHERE blob_hash LIKE $1", f"{tag}%")
        await pool.execute("DELETE FROM clients WHERE id = $1", client)
        await pool.close()


@pytest.mark.asyncio
async def test_it_is_parked_and_never_offered_to_a_gate(arrive, on_disk, monkeypatch):
    offered = []

    async def gate(payload, *_args, **_kwargs):
        offered.append(payload["id"])
        return {"committed": False, "skipped": "test"}

    monkeypatch.setattr(auto_attach, "try_auto_attach", gate)
    monkeypatch.delenv("INTAKE_QUARANTINE_ENABLED", raising=False)
    invoice = read(made())

    _, status, kept = await arrive(invoice)
    assert (status, kept["own_invoice"], kept["noise"]) == ("quarantine", NUMBER, False)
    assert offered == []
    assert not (kept["auto_attach_eligible"] or kept["company_attach_eligible"])
    assert [actor for actor, refused in arrive.refused.items() if refused] == ["system:any-gate"]

    edited = changed(lambda _: None, first_words="")
    result, status, kept = await arrive(read(edited), on_disk(edited))
    assert (status, kept["own_invoice"]) == ("review_pending", NUMBER)
    assert (result["auto_attach"], offered) == ({"skipped": "own_invoice"}, [])
    assert arrive.refused["system:any-gate"] and not arrive.refused["person@example.test"]

    monkeypatch.setenv("INTAKE_QUARANTINE_ENABLED", "false")
    result, status, _ = await arrive(invoice)
    assert (status, result["auto_attach"]) == ("review_pending", {"skipped": "own_invoice"})
    assert offered == []

    monkeypatch.delenv("INTAKE_QUARANTINE_ENABLED")
    result, status, kept = await arrive(paper(text_of(invoice), via="apple_vision"))
    assert (status, kept["own_invoice"]) == ("review_pending", None)
    assert offered == [result["proposal_id"]], "a photo is offered like every paper"
    assert arrive.refused["system:any-gate"], "and the writer knows our number and our tax number"


def test_what_keeps_a_paper_from_the_gates(monkeypatch):
    text = text_of(read(made()))
    card = ISSUER.tax_id
    for ours in (
        paper(text + " PAID"),
        paper("DUE IN 14 DAYS " + text),
        paper("PASSPORT T1234567", text),
        paper(text, via="apple_vision"),
        paper(f"{NUMBER} NPWP {'.'.join(card)}"),
    ):
        assert own_invoice(ours, None) == (None, False)
        assert prints_our_invoice(ours)
    for theirs in (
        paper(f"TRANSFER 1 JAN. NOTE: {NUMBER}"),
        paper(f"NPWP {card} {ISSUER.company_name}"),
        paper(f"INVOICE INV-202601-00042 NPWP {card[:-1]}"),
        paper(),
        {},
    ):
        assert not prints_our_invoice(theirs)
    monkeypatch.setitem(sys.modules, "backend.services.invoicing.entities", None)
    assert prints_our_invoice(paper(f"NOTE: {NUMBER}")), "no issuers: a person looks"


@pytest.mark.asyncio
async def test_the_writer_does_not_need_the_mark(arrive, on_disk, monkeypatch):
    """A proposal older than the rule, or one that somebody brings back: no mark, same answer."""
    monkeypatch.setenv("INTAKE_AUTO_ATTACH_ENABLED", "false")
    monkeypatch.setattr(routing, "own_invoice", lambda *_: (None, False))
    edited = changed(lambda _: None, first_words="")
    for paper_, file in ((read(made()), None), (read(edited), on_disk(edited))):
        _, status, kept = await arrive(paper_, *([file] if file else []))
        assert (status, kept["own_invoice"]) == ("review_pending", None)
        assert kept["auto_attach_eligible"]
        assert [who for who, no in arrive.refused.items() if no] == ["system:any-gate"]
