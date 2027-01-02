"""Unit tests for FASE 3a intake preprocess + classify.

Fast + deterministic: the live Ollama vision call is monkeypatched so CI never
needs a GPU/model. Two empirically-grounded behaviours are locked:

  * anti-hallucination: undeterminable text -> unknown + 0.0 (never a guess);
  * cloud OCR remains opt-in: default intake OCR is local, and cloud OCR is
    blocked unless the sovereignty gate explicitly allows it.

The live-model behaviour (qwen3-vl thinking-leak, qwen2.5vl fallback) is
exercised separately by the on-Pro E2E run, not here.
"""

from __future__ import annotations

import asyncio
import io
import json
import re
from pathlib import Path

import pytest

from backend.services.intake import classify as cls
from backend.services.intake import model_roles
from backend.services.intake import preprocess as pre

# ---------------------------------------------------------------------------
# classify_document -- pure text, no model
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_empty_text_is_unknown():
    r = await cls.classify_document("")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0
    assert r["source_page"] is None


@pytest.mark.asyncio
async def test_whitespace_text_is_unknown():
    r = await cls.classify_document("   \n  \t ")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
async def test_garbage_text_is_unknown_not_guessed():
    # Anti-hallucination: noise with no doc-evidence must NOT be classified.
    r = await cls.classify_document("xkcd 9981 lorem ipsum qwerty zzz 4471")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
async def test_weak_single_keyword_below_floor_is_unknown():
    # "imigrasi" alone (weight 0.2) is below the 0.30 floor -> unknown.
    r = await cls.classify_document("kantor imigrasi kelas satu")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
async def test_npwp_classified():
    r = await cls.classify_document(
        "KEMENTERIAN KEUANGAN REPUBLIK INDONESIA DIREKTORAT JENDERAL PAJAK "
        "NOMOR POKOK WAJIB PAJAK NPWP 09.990.000.1-901.000"
    )
    assert r["type"] == "npwp"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_passport_classified_via_mrz():
    r = await cls.classify_document(
        "REPUBLIC OF INDONESIA PASSPORT PASPOR\nP<IDNSUKARNO<<KARNO<<<<<<<<<<<<<"
    )
    assert r["type"] == "passport"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_akta_classified():
    r = await cls.classify_document(
        "AKTA PENDIRIAN PERSEROAN TERBATAS PT MAJU JAYA NOMOR 17 DIHADAPAN NOTARIS ANGGARAN DASAR"
    )
    assert r["type"] == "akta_pendirian"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_sk_kemenkumham_classified():
    r = await cls.classify_document(
        "KEPUTUSAN MENTERI HUKUM DAN HAK ASASI MANUSIA TENTANG PENGESAHAN "
        "BADAN HUKUM PERSEROAN AHU-0012345.AH.01.01"
    )
    assert r["type"] == "sk_kemenkumham"


@pytest.mark.asyncio
async def test_evisa_classified():
    r = await cls.classify_document(
        "REPUBLIC OF INDONESIA E-VISA VISA INDEX B211A DIRECTORATE GENERAL OF IMMIGRATION"
    )
    assert r["type"] == "visa"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_generic_visa_word_alone_stays_unknown():
    r = await cls.classify_document("visa consultation payment note")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
async def test_family_card_classified():
    r = await cls.classify_document("KARTU KELUARGA Nomor Kartu Keluarga No. KK Kepala Keluarga")
    assert r["type"] == "family_card"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_birth_certificate_classified():
    r = await cls.classify_document(
        "KUTIPAN AKTA KELAHIRAN Dinas Kependudukan dan Pencatatan Sipil"
    )
    assert r["type"] == "birth_certificate"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_marriage_certificate_classified():
    r = await cls.classify_document("BUKU NIKAH AKTA NIKAH Kantor Urusan Agama tanggal pernikahan")
    assert r["type"] == "marriage_certificate"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_generic_family_word_alone_stays_unknown():
    r = await cls.classify_document("family whatsapp note")
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text, expected_type",
    [
        ("BUKTI PEMBAYARAN transfer berhasil Transaction ID 123", "payment_receipt"),
        ("BOARDING PASS Passenger Departure Arrival Seat 12A", "travel_ticket"),
        ("BANK STATEMENT Statement of Account saldo awal saldo akhir", "bank_statement"),
        ("TRAVEL INSURANCE policy number sum insured", "medical_insurance"),
    ],
)
async def test_support_documents_classified(text, expected_type):
    r = await cls.classify_document(text)
    assert r["type"] == expected_type
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
async def test_indonesian_electronic_ticket_classified_without_nik_false_positive():
    r = await cls.classify_document(
        "TIKET ELEKTRONIK Penumpang ANTON TEST Nomor Penerbangan GA421 "
        "Tanggal Keberangkatan 25 JUN 2026 Kode Booking BZ9K2L"
    )
    assert r["type"] == "travel_ticket"
    assert r["confidence"] >= 0.30
    assert "ktp" not in r["scores"]


@pytest.mark.asyncio
async def test_indonesian_transaction_receipt_classified():
    r = await cls.classify_document(
        "BUKTI TRANSAKSI BERHASIL Nomor Referensi 123456 Jumlah Rp 500.000"
    )
    assert r["type"] == "payment_receipt"
    assert r["confidence"] >= 0.30


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "bank meeting note",
        "ticket discussion in whatsapp",
        "insurance question from client",
        "pertanyaan asuransi dari client di whatsapp",
        "payment note without proof",
    ],
)
async def test_generic_support_words_stay_unknown(text):
    r = await cls.classify_document(text)
    assert r["type"] == "unknown"
    assert r["confidence"] == 0.0


@pytest.mark.asyncio
async def test_source_page_attribution():
    # Evidence lives on page 1 (index 1), not page 0.
    pages = [
        {"page": 0, "text": "halaman sampul tanpa isi"},
        {"page": 1, "text": "NOMOR INDUK BERUSAHA NIB lembaga oss perizinan berusaha"},
    ]
    r = await cls.classify_document(None, pages)
    assert r["type"] == "nib"
    assert r["source_page"] == 1


# ---------------------------------------------------------------------------
# Stay-permit disambiguation (ITK / ITAS / ITAP) -- live defect 2026-06-17
# (proposals 12937 / 15368 / 12694: izin-tinggal cards misfiled as passport
# because the card prints a "Passport Number" field -> passport 0.8 > kitas 0.75)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stay_permit_itas_not_passport():
    # Electronic limited stay permit. Note it DOES carry a "Passport Number"
    # field (the exact thing that fooled the scorer into passport:0.8).
    r = await cls.classify_document(
        "IZIN TINGGAL TERBATAS ELEKTRONIK / ELECTRONIC LIMITED STAY PERMIT\n"
        "DIREKTORAT JENDERAL IMIGRASI REPUBLIK INDONESIA\n"
        "Passport Number: <redacted>  Stay Permit Index: <redacted>"
    )
    assert r["type"] == "itas"
    assert r["type"] != "passport"
    assert r["via"] == "stay_permit_override"
    assert r["confidence"] >= 0.55


@pytest.mark.asyncio
async def test_stay_permit_itk_not_passport():
    r = await cls.classify_document(
        "IZIN TINGGAL KUNJUNGAN / VISIT STAY PERMIT\n"
        "DIREKTORAT JENDERAL IMIGRASI\n"
        "Passport Number: <redacted>  Permit Number: 99/ITK/2026"
    )
    assert r["type"] == "itk"
    assert r["type"] != "passport"
    assert r["via"] == "stay_permit_override"


@pytest.mark.asyncio
async def test_stay_permit_itap_not_passport():
    r = await cls.classify_document(
        "IZIN TINGGAL TETAP / PERMANENT STAY PERMIT\n"
        "DIREKTORAT JENDERAL IMIGRASI\n"
        "Passport Number: <redacted>  Stay Permit Index: II C"
    )
    assert r["type"] == "itap"
    assert r["type"] != "passport"
    assert r["via"] == "stay_permit_override"


_NOTE = "2.This stay permit can be extended or converted it into\npermanent stay permit."
_PERMIT = "PERMIT NUMBER : {0}E0000000-C\nSTAY PERMIT EXPIRY : 01/01/2031\nSTAY PERMIT INDEX\n{0}\n"
_FOOT = "\n4. This Electronic Limited Stay Permit is generated automatically"


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        # The note is on every limited permit.
        ("RESIDENCE PERMIT\nIZIN TINGGAL TERBATAS\n" + _NOTE, "itas"),
        ("STAY PERMIT\n" + _NOTE, "itas"),
        ("STAY PERMIT\n" + _NOTE.replace("it into", "into a"), "itas"),
        (_PERMIT.format("2C2C2C22") + _NOTE, "itas"),
        (_PERMIT.format("E28A2C13") + _NOTE, "itas"),
        ("VISIT STAY PERMIT\n" + _NOTE, "itk"),
        ("IZIN TINGGAL TERBATAS\nDiterbitkan di Denpasar, yang menerbitkan", "itas"),
        ("IZIN TINGGAL (ITK)\nDiterbitkan di Denpasar", "itk"),
        # A permanent one by its title, also when it prints the note.
        ("PERMANENT RESIDENCE PERMIT\nPERMIT NUMBER : X\n" + _NOTE, "itap"),
        ("PERMANENT STAY PERMIT - INDONESIA\nPERMIT NUMBER: 2C222041EB000000-C", "itap"),
        ("STAY PERMIT\nExtended on 01/01/2027\nPERMANENT STAY PERMIT\nPERMIT NUMBER: X", "itap"),
        ("PERMANENT STAY PERMIT | 2D41EB000000-C\nApplication\nLIMITED STAY PERMIT", "itap"),
        ("PERMANENT STAY PERMIT\nDependant " + _PERMIT.format("2C2C2C22"), "itap"),
        # The index of the electronic permit, whose title is a drawing. The foot is on every kind.
        (_PERMIT.format("2C2C2D41") + _FOOT, "itap"),
        (_PERMIT.format("2D412D41") + _FOOT, "itap"),
        (
            _PERMIT.format("D122B15") + "can be converted it into limited stay permit." + _FOOT,
            "itk",
        ),
        (_PERMIT.format("C12B14").replace("E0", "00EB0") + _FOOT, "itk"),
        (_PERMIT.format("B12E11") + _FOOT, "itk"),
        (_PERMIT.format("2A222C22") + "VISIT STAY PERMIT", "itas"),
        # An index that the number does not open with, a re-entry permit, two permits, no index.
        ("PERMIT NUMBER : 2C2C2C22E0000000-C\nSTAY PERMIT INDEX 2C2C2D41" + _FOOT, "itas"),
        (_PERMIT.format("2D412M1X") + _FOOT, "itas"),
        (_PERMIT.format("2C2C2D41") + _PERMIT.format("2C2C2C22"), "itas"),
        ("PERMIT NUMBER : 2D41EB000000-C" + _FOOT, "itas"),
        # The re-entry permit of a stay, and the sheet that prints both dates.
        (_PERMIT.format("2D412D41").replace("STAY PERMIT E", "RE-ENTRY PERMIT E") + _FOOT, "merp"),
        ("STAY PERMIT INDEX 2C22\nRE ENTRY PERMIT EXPIRY UNLIMITED" + _NOTE, "merp"),
        (_PERMIT.format("2C2C2C22") + "RE-ENTRY PERMIT EXPIRY 1\nSTAY PERMIT EXPIRY 1", "itas"),
        # A stay that allows to come back, in the ways that its end is printed.
        ("STAY/MULTIPLE RE-ENTRY PERMIT EXPIRY : 1\nSTAY PERMIT INDEX\n2C22" + _FOOT, "itas"),
        ("STAY PERMIT INDEX 2C22\nPERMIT EXPIRY 1\nMULTIPLE RE-ENTRY PERMIT EXPIRY 1", "itas"),
        (
            _PERMIT.format("2D412D41").replace("STAY PERMIT EXPIRY", "Date of Expiry")
            + "RE-ENTRY PERMIT EXPIRY 1",
            "itap",
        ),
        ("STAY/MULTIPLE ENTRIES PERMIT EXPIRY 1" + _FOOT + "\nRE-ENTRY PERMIT EXPIRY 1", "itas"),
        ("STAY PERMIT INDEX 2C22\nSTAY PERMIT\nEXPIRY 1\nRE-ENTRY PERMIT EXPIRY 1", "itas"),
        ("STAY PERMIT INDEX 2C22\nSTAY/MULTIPLE\nRE-ENTRY PERMIT\nEXPIRY 1" + _FOOT, "itas"),
        ("STAY PERMIT INDEX 2C22\n| RE-ENTRY PERMIT\nEXPIRY : 1" + _NOTE, "merp"),
    ],
)
def test_the_conversion_note_is_not_the_kind_of_the_permit(text, kind):
    assert cls._stay_permit_subtype(text) == kind


@pytest.mark.asyncio
async def test_real_passport_still_passport_innocence():
    # INNOCENCE: a genuine passport (proposal 12927 head "PASSPORT / AUSTRALIA")
    # carries NO izin-tinggal / stay-permit marker, so the override must NOT
    # fire and the doc must STILL classify as passport.
    r = await cls.classify_document(
        "PASSPORT  AUSTRALIA  PASSEPORT\n"
        "P<AUSCITIZEN<<JANE<<<<<<<<<<<<<<<<<<<<<<<<<<\n"
        "Type P  Date of expiry 12 JAN 2030"
    )
    assert r["type"] == "passport"
    assert r.get("via") != "stay_permit_override"
    assert r["confidence"] >= 0.30


# ---------------------------------------------------------------------------
# ocr_pages -- monkeypatched vision call (deterministic)
# ---------------------------------------------------------------------------


def test_resolve_ocr_model_reads_model_topology(tmp_path, monkeypatch):
    topology = {"roles": {"ocr_vision": "registry-qwen3-vl:8b"}}
    (tmp_path / "MODEL_TOPOLOGY.json").write_text(json.dumps(topology), encoding="utf-8")
    monkeypatch.setenv("INTAKE_REPO_ROOT", str(tmp_path))
    model_roles.clear_model_role_cache()
    try:
        assert cls._resolve_ocr_model() == "registry-qwen3-vl:8b"
    finally:
        model_roles.clear_model_role_cache()


class _FakePage:
    def __init__(self, index: int, data: bytes):
        self.index = index
        self.png_bytes = data
        self.enhanced = False


def _png_bytes(width: int, height: int) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, format="PNG")
    return buf.getvalue()


def _png_size(png: bytes) -> tuple[int, int]:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as im:
        return im.size


def test_ensure_min_size_downscales_when_max_dimension_is_configured(monkeypatch):
    monkeypatch.setenv("INTAKE_OCR_MAX_IMAGE_DIM", "1000")

    out = cls._ensure_min_size(_png_bytes(4000, 2000))

    assert _png_size(out) == (1000, 500)


@pytest.mark.asyncio
async def test_ollama_vision_uses_configured_num_predict(monkeypatch):
    calls = []

    class _FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "OCR TEXT", "thinking": ""}

    class _FakeClient:
        async def post(self, _url, json):
            calls.append(json)
            return _FakeResponse()

    monkeypatch.setenv("INTAKE_OCR_NUM_PREDICT", "512")
    monkeypatch.setenv("INTAKE_OLLAMA_KEEP_ALIVE", "17m")
    monkeypatch.setattr(cls, "_get_client", lambda: _FakeClient())

    response, thinking = await cls._ollama_vision("qwen2.5vl:7b", "Zm9v")

    assert response == "OCR TEXT"
    assert thinking == ""
    assert calls[0]["options"]["num_predict"] == 512
    assert calls[0]["keep_alive"] == "17m"


@pytest.mark.asyncio
async def test_ollama_admission_wait_does_not_consume_request_timeout(monkeypatch):
    """Queued work gets a full inference timeout after it acquires the GPU."""
    from backend.services.intake import inference_runtime

    class _FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"response": "OCR TEXT", "thinking": ""}

    # #58 (2026-07-27): asyncio.sleep() is a LOWER bound on elapsed time,
    # never an upper one — the original 0.04/0.05 pair gave this a 10ms
    # margin, and it does overshoot under load: a confirmed fleet-wide
    # push-killer (two independent push logs, ~13h apart, same TimeoutError).
    #
    # Just widening the timeout (0.04 work / ~0.5 timeout) is NOT enough on
    # its own — verified by simulation before landing this: it makes the
    # test blind to the exact regression it guards against. This test's
    # whole point is that call B (queued behind call A under
    # MAX_INFLIGHT=1) must get its OWN full timeout budget starting from
    # when it acquires the gate, not from when it was called — a bug that
    # starts B's deadline at call-time instead would need B to finish within
    # ~2x _WORK_SECONDS (its ~1x wait behind A, plus its own ~1x work).
    # With work=0.04/timeout=0.5, that buggy 2x-work total (~0.08s) is still
    # nowhere near the 0.5s timeout, so the bug stops failing the test.
    # The fix has to scale BOTH numbers so the invariant
    # _WORK_SECONDS < _TIMEOUT_SECONDS < 2 * _WORK_SECONDS still holds —
    # that band is what makes "1x work, correct clock" pass while "~2x
    # work, buggy clock" fails — while giving each side a large ABSOLUTE
    # margin (150ms) so ordinary scheduler jitter under an oversubscribed
    # pre-push box doesn't cross it. 0.3s/0.5s keeps the original 1.25x
    # ratio's shape (T sits strictly between W and 2W) but at a scale where
    # 150ms of real-world overshoot is noise, not a failure.
    #
    # THE SPECIFICATION, if you are about to "tidy up" these two constants:
    #   _WORK_SECONDS < _TIMEOUT_SECONDS < 2 * _WORK_SECONDS   MUST hold.
    #   Break the left side -> flaky (correct impl can time out on jitter).
    #   Break the right side -> BLIND (buggy impl passes; this is what a
    #   naive "just raise the timeout" fix does — verified live 2026-07-27).
    _WORK_SECONDS = 0.3
    _TIMEOUT_SECONDS = 0.5

    class _SlowClient:
        async def post(self, _url, json):
            await asyncio.sleep(_WORK_SECONDS)
            return _FakeResponse()

    monkeypatch.setenv("INTAKE_OLLAMA_MAX_INFLIGHT", "1")
    monkeypatch.setattr(cls, "OCR_PAGE_TIMEOUT_SECONDS", _TIMEOUT_SECONDS)
    monkeypatch.setattr(cls, "_get_client", lambda: _SlowClient())
    inference_runtime.clear_ollama_inference_gates()

    results = await asyncio.gather(
        cls._ollama_vision("qwen2.5vl:7b", "Zm9v"),
        cls._ollama_vision("qwen2.5vl:7b", "YmFy"),
    )

    assert [result[0] for result in results] == ["OCR TEXT", "OCR TEXT"]


@pytest.mark.asyncio
async def test_ocr_pages_uses_primary_response(monkeypatch):
    async def fake_vision(model, b64):
        return ("NOMOR POKOK WAJIB PAJAK", "")  # response present

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert "WAJIB PAJAK" in out[0]["text"]
    assert out[0]["confidence"] > 0.0


@pytest.mark.asyncio
async def test_ocr_pages_unwraps_json_line_list_response(monkeypatch):
    async def fake_vision(model, b64):
        return ('["PASSPORT / PASPOR", "Passport No: YA1234567"]', "")

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert out[0]["text"] == "PASSPORT / PASPOR\nPassport No: YA1234567"


@pytest.mark.asyncio
async def test_ocr_pages_unwraps_fenced_json_line_list_response(monkeypatch):
    async def fake_vision(model, b64):
        return ('```json\n["VISA INDEX : E33G", "Expiry Date : 2026-12-24"]\n```', "")

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert out[0]["text"] == "VISA INDEX : E33G\nExpiry Date : 2026-12-24"


@pytest.mark.asyncio
async def test_ocr_pages_unwraps_json_line_object_list_response(monkeypatch):
    async def fake_vision(model, b64):
        return (
            '[{"text": "Passport No: YA1234567"}, {"line": "Name : MARIO KEKEL ZATOV"}]',
            "",
        )

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert out[0]["text"] == "Passport No: YA1234567\nName : MARIO KEKEL ZATOV"


@pytest.mark.asyncio
async def test_ocr_pages_unwraps_json_text_object_response(monkeypatch):
    async def fake_vision(model, b64):
        return ('{"text": "PAYMENT RECEIPT\\nReceipt No : TRX-2026-00077"}', "")

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert out[0]["text"] == "PAYMENT RECEIPT\nReceipt No : TRX-2026-00077"


@pytest.mark.asyncio
async def test_ocr_pages_unwraps_json_pages_object_response(monkeypatch):
    async def fake_vision(model, b64):
        return (
            '{"pages": [{"text": "KITAS No : 2C11AB98765"}, {"text": "Name : MARIO KEKEL ZATOV"}]}',
            "",
        )

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "response"
    assert out[0]["text"] == "KITAS No : 2C11AB98765\nName : MARIO KEKEL ZATOV"


@pytest.mark.asyncio
async def test_ocr_pages_salvages_thinking_when_response_empty(monkeypatch):
    async def fake_vision(model, b64):
        # qwen3-vl pattern: empty response, transcription buried in thinking.
        return ("", "Got it, let's transcribe the text: KARTU TANDA PENDUDUK NIK 3201")

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "thinking"
    assert "TANDA PENDUDUK" in out[0]["text"]


@pytest.mark.asyncio
async def test_ocr_pages_same_model_retry_rescues_page(monkeypatch):
    """Antibody #10 (2026-06-13): with primary == fallback (today's topology)
    the cascade is a same-model RETRY — kept deliberately because live logs
    show a second attempt rescues pages that returned empty once. Distinguish
    by call COUNT, not model name."""
    calls = []

    async def fake_vision(model, b64):
        calls.append(model)
        if len(calls) == 1:
            return ("", "")  # first attempt yields nothing usable
        return ("KEMENTERIAN KEUANGAN", "")  # retry succeeds

    monkeypatch.setattr(cls, "_resolve_ocr_model", lambda: cls._OCR_FALLBACK)
    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "fallback"
    assert out[0]["model"] == cls._OCR_FALLBACK
    assert calls == [cls._OCR_FALLBACK, cls._OCR_FALLBACK]


@pytest.mark.asyncio
async def test_ocr_pages_cascades_to_fallback_across_models(monkeypatch):
    """Cross-model cascade still works when the topology points the primary
    at a different (e.g. experimental reasoning) VLM."""
    calls = []

    async def fake_vision(model, b64):
        calls.append(model)
        if model == "experimental-vlm:test":
            return ("", "")  # primary yields nothing usable
        return ("KEMENTERIAN KEUANGAN", "")  # fallback succeeds

    monkeypatch.setattr(cls, "_resolve_ocr_model", lambda: "experimental-vlm:test")
    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["via"] == "fallback"
    assert out[0]["model"] == cls._OCR_FALLBACK
    assert calls == ["experimental-vlm:test", cls._OCR_FALLBACK]


@pytest.mark.asyncio
async def test_ocr_pages_unreadable_yields_empty_not_invented(monkeypatch):
    async def fake_vision(model, b64):
        return ("", "")  # both primary and fallback see nothing

    monkeypatch.setattr(cls, "_ollama_vision", fake_vision)
    out = await cls.ocr_pages([_FakePage(0, b"x")])
    assert out[0]["text"] == ""
    assert out[0]["confidence"] == 0.0
    assert out[0]["via"] == "empty"


# ---------------------------------------------------------------------------
# ocr_pages -- cloud Gemini OCR is retired (legacy env values fail closed to Ollama)
# ---------------------------------------------------------------------------


def test_intake_ocr_provider_defaults_to_ollama(monkeypatch):
    monkeypatch.delenv("INTAKE_OCR_PROVIDER", raising=False)
    assert cls._ocr_provider() == "ollama"


@pytest.mark.parametrize("legacy", ["gemini", "gemini_first", "gemini-first"])
def test_ocr_provider_legacy_gemini_fails_closed_to_ollama(monkeypatch, legacy):
    monkeypatch.setenv("INTAKE_OCR_PROVIDER", legacy)
    assert cls._ocr_provider() == "ollama"


@pytest.mark.asyncio
async def test_ocr_pages_legacy_gemini_env_blocks_cloud_and_uses_ollama(monkeypatch):
    calls = []

    async def fake_ollama(model, b64):
        calls.append(model)
        return ("NOMOR POKOK WAJIB PAJAK", "")

    monkeypatch.setenv("INTAKE_OCR_PROVIDER", "gemini")
    monkeypatch.setattr(cls, "_note_cloud_ocr_blocked", lambda context: calls.append(context))
    monkeypatch.setattr(cls, "_ollama_vision", fake_ollama)

    out = await cls.ocr_pages([_FakePage(0, b"x")])

    assert out[0]["via"] == "response"
    assert out[0]["model"] == cls._OCR_FALLBACK
    assert out[0]["text"] == "NOMOR POKOK WAJIB PAJAK"
    assert calls[0] == "intake.classify.ocr_pages"
    assert calls[1:] == [cls._OCR_FALLBACK]
    assert not hasattr(cls, "_gemini_vision")


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# preprocess -- mime detection (no model)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_preprocess_detects_png_and_returns_page(tmp_path):
    from PIL import Image

    p = tmp_path / "doc.png"
    Image.new("RGB", (200, 100), "white").save(p, format="PNG")
    r = await pre.preprocess_blob(str(p))
    assert r.mime == "image/png"
    assert r.n_pages == 1
    assert r.pages[0].png_bytes


@pytest.mark.asyncio
async def test_preprocess_missing_file_graceful():
    r = await pre.preprocess_blob("/nonexistent/path/blob.pdf")
    assert r.n_pages == 0
    assert r.notes and "read_failed" in r.notes


# ---------------------------------------------------------------------------
# Cloud OCR guard (local default, explicit opt-in only)
# ---------------------------------------------------------------------------

_SOURCE_FILES = [
    Path(cls.__file__),
    Path(pre.__file__),
]
_BANNED_CLOUD_TOKENS = re.compile(r"openai|anthropic|googleapis", re.IGNORECASE)


def test_intake_source_uses_cloud_only_through_gate():
    """Intake is strict-local again: no cloud endpoint and no GenAI client.

    Cloud Gemini OCR was removed (owner order 2026-11-27). A legacy
    INTAKE_OCR_PROVIDER=gemini* value only reports to the shared
    cloud_vision_gate audit signal, then runs the local Ollama cascade.
    """
    for f in _SOURCE_FILES:
        text = f.read_text()
        for lineno, line in enumerate(text.splitlines(), 1):
            m = _BANNED_CLOUD_TOKENS.search(line)
            assert m is None, f"raw cloud token '{m.group(0)}' in {f.name}:{lineno}: {line.strip()}"
    assert cls._ocr_provider() == "ollama"
    src = Path(cls.__file__).read_text()
    assert "genai_client" not in src
    assert "_gemini_vision" not in src
    assert "_note_cloud_ocr_blocked" in src


# ---------------------------------------------------------------------------
# Antibody Debt #10 (2026-06-13) -- OCR primary model invariants
# ---------------------------------------------------------------------------


def test_ocr_primary_default_invariant():
    """CLAUDE.md S9: vision = qwen2.5vl:7b ONLY. Until 2026-06-13 the
    hardcoded default was qwen3-vl:8b, so a missing/unreadable
    MODEL_TOPOLOGY.json silently resurrected the documented-broken primary
    (empty response, thinking-leak; the 2026-06-12 backlog run poisoned
    782/812 review_pending proposals -- PR #1359). Do NOT flip this back
    without re-reading the HISTORY section in classify.py."""
    assert cls._OCR_PRIMARY_DEFAULT == "qwen2.5vl:7b"
    assert cls._OCR_FALLBACK == "qwen2.5vl:7b"


def test_topology_ocr_vision_role_matches_invariant():
    """MODEL_TOPOLOGY.json (the runtime source for the ocr_vision role) must
    agree with the S9 invariant -- guards a config-side regression that the
    hardcoded-default test above cannot see."""
    if not (model_roles._topology_path().exists()):
        pytest.skip("MODEL_TOPOLOGY.json not in Rakyat")
    topo = json.loads(model_roles._topology_path().read_text())
    assert topo["roles"]["ocr_vision"] == "qwen2.5vl:7b"
