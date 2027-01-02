"""An original stay permit PDF is read by the strict readers; everything else as before."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pypdfium2
import pytest

from backend.services.crm import issued_stay_fields, visa_reading
from backend.services.intake import permit_pdf, preprocess, stages
from backend.services.intake.validate_rules import validate_fields
from backend.tests.unit.routers.test_issued_stay_permits import pdf
from backend.tests.unit.services.crm.test_permit_evidence import grant, stay

ASKED_THE_MODEL = {"doc_type": "kitas", "fields": {}, "extraction_model": "model"}


class _Pool:
    def __init__(self, guess: str, path: str | None) -> None:
        self.guess, self.path = guess, path

    async def fetchrow(self, _query: str, _queue_id: int) -> dict[str, Any]:
        return {"stage_output": {"classify": {"doc_type": self.guess, "ocr_text_per_page": []}}}

    async def fetchval(self, _query: str, queue_id: int) -> str | None:
        assert queue_id == 7
        return self.path


@pytest.fixture
def extract(monkeypatch, tmp_path):
    async def _model(_job, _stage):
        return dict(ASKED_THE_MODEL)

    monkeypatch.delenv("INTAKE_PROPOSAL_ONLY_SKIP_EXTRACT", raising=False)
    monkeypatch.setattr(stages, "extract_stage", _model)

    async def _run(data: bytes | None, guess: str = "kitas") -> dict[str, Any]:
        path = tmp_path / "paper"
        if data is not None:
            path.write_bytes(data)
        return await stages.build_real_stage_handler(_Pool(guess, str(path)))({"id": 7}, "extract")

    return _run


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "token", "doc_type"),
    [
        ("itk", "D122B15", "itk"),
        ("itas", "E28A", "kitas"),
        ("itap", "E28A", "itap"),
        ("imk", "E28A", "merp"),
    ],
)
@pytest.mark.parametrize("guess", ["kitas", "itas", "itk", "itap", "merp"])
async def test_the_page_says_the_type_and_every_field(extract, title, token, doc_type, guess):
    out = await extract(pdf(stay(title, token)), guess)

    assert out["doc_type"] == doc_type
    assert out["extraction_model"] == "permit_pdf"
    assert out["any_low_confidence"] is False
    assert {name: field["value"] for name, field in out["fields"].items()} == {
        f"{doc_type}_no": "ITAS-D123456",
        "name": "SAMPLE HOLDER",
        "expiry": "2027-05-14",
        "sponsor": "PT SYNTHETIC EXAMPLE",
        "passport_no": "TEST12345",
        "passport_expiry": "2031-09-13",
        "dob": "1980-02-06",
    }
    assert all(f["confidence"] == 1.0 and f["source_page"] == 1 for f in out["fields"].values())


@pytest.mark.asyncio
async def test_a_field_the_page_does_not_have_stays_empty(extract, monkeypatch):
    page = permit_pdf.read_pdf(pdf(stay()))
    del page["sponsor"], page["passport_expiry"]
    monkeypatch.setattr(permit_pdf, "read_pdf", lambda _data: page)

    out = await extract(b"%PDF-")

    empty = {"value": None, "confidence": 0.0, "source_page": None}
    assert out["fields"]["sponsor"] == out["fields"]["passport_expiry"] == empty
    assert out["any_low_confidence"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data",
    [
        pytest.param(None, id="file gone"),
        pytest.param(b"\x89PNG", id="photo"),
        pytest.param(pdf(["VISIT STAY PERMIT", "SOMETHING ELSE"]), id="another layout"),
        pytest.param(pdf(grant()), id="visa grant"),
    ],
)
async def test_what_they_cannot_read_goes_to_the_model_as_before(extract, data):
    assert (await extract(data))["extraction_model"] == "model"


@pytest.mark.asyncio
@pytest.mark.parametrize("breaks", [AssertionError("a filter without its program"), None])
async def test_a_reader_that_breaks_never_stops_the_document(extract, monkeypatch, breaks):
    page = permit_pdf.read_pdf(pdf(stay()))
    del page["holder_name"]

    def read(_data):
        if breaks:
            raise breaks
        return page

    monkeypatch.setattr(permit_pdf, "read_pdf", read)
    assert (await extract(b"%PDF-"))["extraction_model"] == "model"


@pytest.mark.asyncio
async def test_the_fields_of_an_adult_are_valid(extract):
    out = await extract(pdf(stay()))
    assert (await validate_fields(out["doc_type"], out["fields"]))["rule_failures"] == []


@pytest.mark.asyncio
async def test_a_document_without_a_file_goes_to_the_model():
    assert await permit_pdf.extract(_Pool("kitas", None), 7) is None


@pytest.mark.asyncio
async def test_only_a_stay_permit_is_tried(extract):
    assert (await extract(pdf(stay()), "passport"))["extraction_model"] == "model"


@pytest.mark.parametrize(
    "use", [preprocess._rasterize_pdf_sync, preprocess._extract_pdf_textlayer_sync]
)
def test_pdfium_is_never_used_by_two_threads(monkeypatch, use):
    """It is not thread-safe, and the strict readers use it in the same process."""
    held = []

    class Lock:
        def __enter__(self):
            held.append("in")

        def __exit__(self, *_):
            held.append("out")

    close = pypdfium2.PdfDocument.close

    def closing(self, *args):
        held.append("closed")
        return close(self, *args)

    monkeypatch.setattr(preprocess, "RENDER_LOCK", Lock())
    monkeypatch.setattr(pypdfium2.PdfDocument, "close", closing)
    assert use(pdf(stay()), 1)
    assert held == ["in", "closed", "out"]


def test_every_reader_waits_for_the_same_lock():
    assert preprocess.RENDER_LOCK is issued_stay_fields._RENDER_LOCK is visa_reading._RENDER_LOCK


def test_the_preparation_of_a_file_needs_nothing_of_the_crm():
    """It runs in tools that have none of the settings of the application."""
    code = (
        "import sys, backend.services.intake.preprocess;"
        "sys.exit(any(m.startswith('backend.services.crm') for m in sys.modules))"
    )
    root = Path(preprocess.__file__).parents[3]
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(root)}
    assert subprocess.run([sys.executable, "-c", code], env=env, cwd=root).returncode == 0
