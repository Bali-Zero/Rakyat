"""A company's own paper is filed alone only when Kita has both its number and its whole name."""

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

from backend.services.intake import auto_attach, company_attach, family_attach, routing
from backend.services.intake import writer as intake_writer
from backend.services.intake.company_attach import Company, assess

NIB = "1234567890123"
NPWP = "012345678901234"
ALFA = Company(1, "PT Alfa Sample Studio", NIB, NPWP)
BETA = Company(2, "PT. BETA SAMPLE TRADING", "", "9876543210987654")
BOOK = [ALFA, BETA]
NAME_DIFFERS = "the_name_is_not_this_company_s"
OTHER = "another_company_is_on_the_paper"


# The words with which each office issues its paper, as the reader gives them back.
ISSUED = {
    "nib": f"""PERIZINAN BERUSAHA BERBASIS RISIKO
        NOMOR INDUK BERUSAHA: {NIB}
        Pemerintah Republik Indonesia menerbitkan Nomor Induk
        Berusaha (NIB) kepada: 1. Nama Pelaku Usaha : PT ALFA SAMPLE STUDIO""",
    "npwp": "KPP PRATAMA EXAMPLE 01.234.567.8-901.234 ALFA SAMPLE STUDIO Tanggal Terdaftar 01/02/2023",
    "skt": """SURAT KETERANGAN TERDAFTAR
        Nomor : S-1234/KT/KPP.000000/2023 1. NPWP : 01.234.567.8-901.234 2. Nama : PT ALFA SAMPLE STUDIO""",
}
FOOT = "1. Dokumen ini diterbitkan sistem OSS berdasarkan data dari Pelaku Usaha."
ANNEX = f"""{FOOT} LAMPIRAN NOMOR INDUK BERUSAHA: {NIB}
    Lampiran berikut ini memuat daftar bidang usaha untuk PT. ALFA SAMPLE STUDIO: 1 56101 Bali"""
NOTES = f"{FOOT} 5. Lampiran ini merupakan bagian tidak terpisahkan dari dokumen NIB tersebut."
BACK = "www.pajak.go.id Pajak Kita Untuk Kita. Seluruh layanan perpajakan tidak dipungut biaya"
NOT_THE_PAPER = "not_the_paper_itself"

REAL_PLAN = intake_writer.plan_commit


def paper(name="PT Alfa Sample Studio", **numbers):
    values = {"company_name": name, **numbers}
    return {
        key: {"value": value, "confidence": 0.9, "source_page": 1} for key, value in values.items()
    }


@pytest.mark.parametrize(
    ("doc_type", "fields"),
    [
        ("nib", paper(nib_number=NIB)),
        ("nib", paper("PT. ALFA SAMPLE STUDIO", nib_number="1234 5678 90123", npwp_number=NPWP)),
        ("npwp", paper(npwp_number="01.234.567.8-901.234")),
        ("skt", paper(npwp_number="0" + NPWP)),
        ("npwp", {"npwp_number": NPWP, "name": "Alfa Sample Studio"}),
    ],
)
def test_the_number_and_the_whole_name_are_the_company(doc_type, fields):
    pages = [f"{ISSUED[doc_type]} PT Alfa Sample Studio, NPWP 01.234.567.8-901.234, ADA EXAMPLE."]
    assert assess(BOOK, set(), doc_type, fields, pages) == (ALFA, "number_and_name")


@pytest.mark.parametrize("doc_type", ["akta_pendirian", "sk_kemenkumham", "profil_perseroan", None])
def test_a_paper_that_names_several_companies_is_for_a_person(doc_type):
    fields = paper(nib_number=NIB, npwp_number=NPWP)
    assert assess(BOOK, set(), doc_type, fields, ["NIB"]) == (None, "no_number_of_its_own")


@pytest.mark.parametrize(
    ("doc_type", "fields", "text", "why"),
    [
        ("nib", paper(), "", "no_number_of_its_own"),
        ("nib", paper(npwp_number=NPWP), "", "no_number_of_its_own"),
        ("nib", paper(nib_number="123456789012"), "", "no_number_of_its_own"),
        ("nib", paper(nib_number="9" * 13), "", "number_in_kita_on_no_company"),
        ("nib", {"nib_number": NIB}, "", NAME_DIFFERS),
        # A subsidiary, a name that is cut, a short name, one wrong letter.
        ("nib", paper("PT Alfa Sample Studio Bali", nib_number=NIB), "", NAME_DIFFERS),
        ("nib", paper("PT Alfa Sample", nib_number=NIB), "", NAME_DIFFERS),
        ("nib", paper("PT Bali", nib_number=NIB), "", NAME_DIFFERS),
        ("nib", paper("PT Alfa Simple Studio", nib_number=NIB), "", NAME_DIFFERS),
        ("nib", paper("PT Alfa Sample Studio PMAX", nib_number=NIB), "", NAME_DIFFERS),
        ("npwp", paper(npwp_number=NPWP) | {"name": "Ada Example"}, "", NAME_DIFFERS),
        # The second number on the paper is not this company's.
        (
            "nib",
            paper(nib_number=NIB, npwp_number="9" * 15),
            "",
            "a_second_number_disagrees",
        ),
        ("npwp", paper(npwp_number=NPWP, nib_number="9" * 13), "", "a_second_number_disagrees"),
        ("nib", paper(nib_number=NIB), "NPWP 01.234.567.8-999.234", "a_second_number_disagrees"),
        ("nib", paper(nib_number=NIB), "NPWP : 9999 9999 9999 9999", "a_second_number_disagrees"),
        ("nib", paper(nib_number=NIB), "NIB : 9999999999999", "a_second_number_disagrees"),
        ("npwp", paper(npwp_number=NPWP), "9999999999999999", "a_second_number_disagrees"),
        # Another company that Kita knows is in the text, by name or by number.
        ("nib", paper(nib_number=NIB), "Pemegang saham: Pt. Beta\nSample Trading", OTHER),
        ("nib", paper(nib_number=NIB), "NPWP 9876.5432.1098.7654", OTHER),
    ],
)
def test_any_doubt_stays_in_review(doc_type, fields, text, why):
    assert assess(BOOK, set(), doc_type, fields, [f"{ISSUED[doc_type]} {text}"]) == (None, why)


@pytest.mark.parametrize(
    ("doc_type", "pages"),
    [
        ("nib", [ISSUED["nib"], ANNEX]),
        ("nib", [ISSUED["nib"], ANNEX.replace(" PT. ALFA SAMPLE STUDIO", ""), NOTES]),
        ("nib", [ISSUED["nib"].replace("Nomor Induk\n        Berusaha (NIB)", "NIB")]),
        ("npwp", [ISSUED["npwp"], BACK]),
        (
            "npwp",
            [
                "Kantor Pelayanan Pajak Madya Example 0012 3456 7890 1234 ALFA SAMPLE STUDIO"
                " TANGGAL TERDAFTAR 01/02/2025"
            ],
        ),
        ("skt", [ISSUED["skt"].replace("/KT/", "/SKT-WP-CT/")]),
    ],
)
def test_the_paper_its_office_issued_files_itself(doc_type, pages):
    fields = paper(nib_number=NIB) if doc_type == "nib" else paper(npwp_number=NPWP)
    assert assess(BOOK, set(), doc_type, fields, pages) == (ALFA, "number_and_name")


WHO = f"PT ALFA SAMPLE STUDIO {NIB} 01.234.567.8-901.234"


@pytest.mark.parametrize(
    ("doc_type", "pages"),
    [
        ("nib", []),
        ("nib", [""]),
        # The portal on a screen, a declaration, a letter, a licence: they quote the number.
        ("nib", [f"Detail Data Pelaku Usaha NIB {WHO} Status Dicabut"]),
        ("nib", [f"SURAT PERNYATAAN Nomor Induk Berusaha (NIB) : {WHO}"]),
        ("nib", [f"Lampiran : NIB. Nomor Induk Berusaha (NIB) : {WHO}"]),
        ("nib", [f"menerbitkan Sertifikat Standar kepada: {WHO}"]),
        # The annex alone, before the certificate, or somebody else's.
        ("nib", [ANNEX]),
        ("nib", [ANNEX, ISSUED["nib"]]),
        ("nib", [ISSUED["nib"], ANNEX.replace(NIB, "9" * 13)]),
        ("nib", [ISSUED["nib"], ANNEX.replace("ALFA SAMPLE", "GAMMA SAMPLE")]),
        # A page that is not of this NIB. The portal prints the same foot under all its papers.
        ("nib", [ISSUED["nib"], ""]),
        ("nib", [ISSUED["nib"], NOTES]),
        ("nib", [ISSUED["nib"], f"{FOOT} LAMPIRAN SERTIFIKAT STANDAR : {'9' * 20}"]),
        ("nib", [ISSUED["nib"], ANNEX, f"{FOOT} PERSETUJUAN KEGIATAN PEMANFAATAN RUANG Nomor: 1"]),
        ("nib", [ISSUED["nib"], ANNEX, f"{FOOT} NIB {'9' * 13}"]),
        ("nib", [ISSUED["nib"], ANNEX, "PT GAMMA SAMPLE"]),
        ("nib", [ISSUED["nib"], ANNEX, NOTES, NOTES]),
        # Two papers on one page.
        ("nib", [f"{FOOT} {ISSUED['nib']} {FOOT} SERTIFIKAT STANDAR"]),
        ("nib", [f"{ISSUED['nib']} menerbitkan NIB kepada: PT GAMMA SAMPLE"]),
        ("nib", [ISSUED["nib"], f"{ANNEX} {FOOT} SERTIFIKAT STANDAR PT GAMMA SAMPLE"]),
        ("npwp", [f"{ISSUED['npwp']} GAMMA SAMPLE Tanggal Terdaftar 01/02/2023"]),
        ("skt", [f"{ISSUED['skt']} SURAT KETERANGAN TERDAFTAR Nomor : S-9/KT/KPP GAMMA SAMPLE"]),
        # The number or the name that was read is not on the certificate, or much more is.
        ("nib", [ISSUED["nib"].replace(NIB, "")]),
        ("nib", [ISSUED["nib"].replace(NIB, ""), ANNEX]),
        ("nib", [ISSUED["nib"].replace("ALFA", "GAMMA")]),
        ("nib", [ISSUED["nib"] + " KBLI" * 800]),
        ("npwp", [f"BUKTI PENERIMAAN NEGARA Tanggal {WHO}"]),
        ("npwp", [f"KPP PRATAMA EXAMPLE {WHO}"]),
        ("npwp", [f"Tanggal Terdaftar {WHO}"]),
        ("npwp", [ISSUED["skt"]]),
        ("npwp", [ISSUED["npwp"], f"{BACK} {NPWP}"]),
        ("npwp", [ISSUED["npwp"], "PT GAMMA SAMPLE"]),
        ("npwp", [ISSUED["npwp"], BACK, BACK]),
        # One photo of the card and of a person's identity card, or of the card in a long text.
        ("npwp", [ISSUED["npwp"] + " NIK : 0000000000000000"]),
        ("npwp", [ISSUED["npwp"] + " lembar" * 100]),
        ("skt", [ISSUED["npwp"]]),
        ("skt", [ISSUED["skt"], BACK]),
        ("skt", [f"SURAT KETERANGAN SAKIT Nomor : 12/SKT/2026 {WHO}"]),
    ],
)
def test_a_text_that_only_quotes_the_number_is_for_a_person(doc_type, pages):
    fields = paper(nib_number=NIB) if doc_type == "nib" else paper(npwp_number=NPWP)
    assert assess(BOOK, set(), doc_type, fields, pages) == (None, NOT_THE_PAPER)


def test_a_very_long_text_is_read_at_once():
    begin = time.perf_counter()
    for doc_type, number in (("nib", NIB), ("npwp", NPWP), ("skt", NPWP)):
        company_attach.is_the_paper_itself(
            doc_type, [f"{number} KPP PRATAMA {'PT ALFA SAMPLE STUDIO ' * 20000}"], number, "ALFA"
        )
    assert time.perf_counter() - begin < 5


def test_a_number_on_two_companies_or_on_a_person_stays_in_review():
    twin = Company(3, "PT Alfa Sample Studio", NIB, "")
    fields = paper(nib_number=NIB, npwp_number=NPWP)
    why = "number_in_kita_on_several_companies"
    assert assess([*BOOK, twin], set(), "nib", fields, [ISSUED["nib"]]) == (None, why)
    why = "a_person_holds_this_number"
    assert assess(BOOK, {NPWP}, "nib", fields, [ISSUED["nib"]]) == (None, why)
    only_printed = paper(nib_number=NIB), [f"{ISSUED['nib']} NPWP 01.234.567.8-901.234"]
    assert assess(BOOK, {NPWP}, "nib", *only_printed) == (None, why)


def test_two_tax_numbers_stop_a_company_without_one_in_kita():
    book = [Company(1, ALFA.name, NIB, ""), BETA]
    fields = paper(nib_number=NIB)
    same = f"{ISSUED['nib']} NPWP 01.234.567.8-901.234 NPWP16 0012 3456 7890 1234"
    assert assess(book, set(), "nib", fields, [same]) == (book[0], "number_and_name")
    why = "a_second_number_disagrees"
    assert assess(book, set(), "nib", fields, [f"{same} 9999999999999999"]) == (None, why)


@pytest.mark.parametrize("name", ["PT Alfa Sample Studio", "PT. ALFA SAMPLE STUDIO (PMA)"])
def test_two_companies_with_one_name_are_for_a_person(name):
    other = Company(3, name, "", "")
    why = "several_companies_with_this_name"
    assert assess([*BOOK, other], set(), "nib", paper(nib_number=NIB), [ISSUED["nib"]]) == (
        None,
        why,
    )


def test_a_persons_tax_card_is_never_a_company_s():
    # "PT." can be a first name cut short, and the sender can own the company: no number, no file.
    book = [Company(7, "PT Example Kusuma", "", "")]
    for fields in (
        paper("PT. EXAMPLE KUSUMA", npwp_number="9" * 15),
        {"npwp_number": "9" * 15, "name": "Example Kusuma"},
    ):
        assert assess(book, set(), "npwp", fields, ["NPWP"])[0] is None


def test_a_parent_in_its_subsidiarys_name_is_not_another_company():
    parent = Company(3, "PT Alfa Sample", "", "")
    fields = paper(nib_number=NIB)
    assert assess([*BOOK, parent], set(), "nib", fields, [ISSUED["nib"]])[0] == ALFA
    longer = Company(4, "PT Alfa Sample Studio Bali", "", "")
    text = f"{ISSUED['nib']} Bali"
    assert assess([*BOOK, longer], set(), "nib", fields, [text]) == (None, OTHER)


@pytest.fixture
def gate(monkeypatch):
    """The gate with a waiting NIB of ALFA; the writer and the delivery are doubles."""
    monkeypatch.setenv("INTAKE_AUTO_ATTACH_ENABLED", "true")
    monkeypatch.setenv("INTAKE_WRITER_ENABLED", "true")
    monkeypatch.delenv("INTAKE_COMPANY_AUTO_ATTACH_ENABLED", raising=False)
    row = {
        "id": 5,
        "queue_id": 6,
        "status": "review_pending",
        "routing": {"doc_type": "nib", "client_id": 11, "company_id": None},
        "entity_resolution": {"decision": "LINK_CANDIDATE"},
        "stage_output": {
            "extract": {"fields": paper("PT ALFA SAMPLE STUDIO", nib_number=NIB)},
            "classify": {"ocr_text_per_page": [{"page": 0, "text": ISSUED["nib"]}]},
        },
    }
    conn = AsyncMock()
    conn.transaction = MagicMock()
    conn.fetchrow.return_value = row
    conn.fetchval.return_value = None  # the company has no such paper yet
    pool = MagicMock()
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    plan = SimpleNamespace(blocked=False, block_reasons=[], payload={}, queue_id=6)
    done = SimpleNamespace(outcome="committed", doc_id=None)
    calls = SimpleNamespace(
        plan=AsyncMock(return_value=plan),
        commit=AsyncMock(return_value=done),
        deliver=AsyncMock(return_value={"status": "pushed"}),
    )
    monkeypatch.setattr(company_attach, "_book", AsyncMock(return_value=(BOOK, set())))
    monkeypatch.setattr(company_attach.intake_writer, "plan_commit", calls.plan)
    monkeypatch.setattr(company_attach.intake_writer, "execute_commit", calls.commit)
    monkeypatch.setattr(
        company_attach.intake_crm_delivery, "deliver_committed_to_crm", calls.deliver
    )
    return SimpleNamespace(row=row, conn=conn, pool=pool, plan=plan, calls=calls)


async def test_the_document_is_filed_on_the_company_and_on_no_client(gate):
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["committed"] is True
    assert (verdict["company_id"], verdict["status"]) == (1, "auto_routed")
    assert "FOR UPDATE OF p" in gate.conn.fetchrow.await_args.args[0]
    planned = gate.calls.plan.await_args.kwargs
    assert (planned["override_company_id"], planned["company_explicit"]) == (1, True)
    assert (planned["override_client_id"], planned["client_explicit"]) == (None, True)
    assert (planned["override_practice_id"], planned["practice_explicit"]) == (None, True)
    assert gate.calls.commit.await_args.kwargs == {
        "dry_run": False,
        "advance_from": "review_pending",
        "advance_to": "auto_routed",
    }
    gate.calls.deliver.assert_awaited_once()


@pytest.mark.parametrize(
    ("env", "row", "why"),
    [
        ({"INTAKE_COMPANY_AUTO_ATTACH_ENABLED": "false"}, {}, "company_killswitch_off"),
        ({"INTAKE_AUTO_ATTACH_ENABLED": ""}, {}, "company_killswitch_off"),
        ({"INTAKE_WRITER_ENABLED": ""}, {}, "writer_off"),
        ({}, {"status": "review_claimed"}, "not_review_pending"),
        ({}, {"routing": {"doc_type": "passport"}}, "not_a_company_document"),
        ({}, {"stage_output": {"extract": {"fields": {"nib_number": NIB}}}}, NOT_THE_PAPER),
    ],
)
async def test_nothing_is_planned_without_the_switches_or_the_proofs(
    gate, monkeypatch, env, row, why
):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    gate.row.update(row)
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["committed"], verdict["skipped"]) == (False, why)
    # A switch stops the filing on the company. It does not hand the paper to the person gates.
    assert verdict.get("not_for_a_person", False) is (
        why in ("company_killswitch_off", NOT_THE_PAPER)
    )
    gate.calls.plan.assert_not_awaited()


async def test_a_second_paper_of_a_kind_is_for_a_person(gate):
    gate.conn.fetchval.return_value = 1
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["skipped"], verdict["not_for_a_person"]) == ("the_company_has_one", True)
    assert gate.conn.fetchval.await_args.args[1:] == (1, "nib")
    gate.calls.plan.assert_not_awaited()


async def test_the_book_that_counts_is_the_locked_one(gate, monkeypatch):
    moved = [Company(1, ALFA.name, "", NPWP), Company(2, BETA.name, NIB, "")]
    books = AsyncMock(side_effect=[(BOOK, set()), (moved, set())])
    monkeypatch.setattr(company_attach, "_book", books)
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["skipped"], verdict["not_for_a_person"]) == (NOT_THE_PAPER, True)
    asked = [call.args[0] for call in gate.conn.execute.await_args_list]
    assert asked == [
        "SET LOCAL lock_timeout = '5s'",
        "LOCK TABLE clients, companies IN SHARE MODE",
    ]
    gate.calls.plan.assert_not_awaited()


@pytest.mark.parametrize("error", [asyncpg.LockNotAvailableError, asyncpg.DeadlockDetectedError])
async def test_a_book_that_stays_busy_leaves_the_paper_in_review(gate, error):
    gate.conn.execute.side_effect = error("busy")
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["skipped"], verdict["not_for_a_person"]) == ("the_book_is_changing", True)
    gate.calls.plan.assert_not_awaited()


@pytest.mark.parametrize(
    ("doc_type", "fields", "people", "not_for_a_person"),
    [
        ("npwp", {"npwp_number": "9" * 15, "name": "Ada Example"}, set(), False),
        ("npwp", {"npwp_number": "9" * 15, "name": "Ada Cvetkova Ptak"}, set(), False),
        ("npwp", {"name": "Ada Example"}, set(), False),
        # The paper, or Kita, says that the number is a company's.
        ("npwp", {"npwp_number": "9" * 15, "name": "CV Example"}, set(), True),
        ("npwp", {"npwp_number": "9" * 15, "name": "PT. Example"}, set(), True),
        ("npwp", paper("Example", npwp_number="9" * 15), set(), True),
        ("npwp", {"npwp_number": NPWP, "name": "Ada Example"}, set(), True),
        ("npwp", {"npwp_number": NPWP, "name": "Alfa Sample Studio"}, {NPWP}, True),
        ("npwp", {"npwp_number": "9" * 15, "name": "ALFA SAMPLE STUDIO"}, set(), True),
        # These two are only ever a company's.
        ("nib", {"nib_number": "9" * 13, "name": "Ada Example"}, set(), True),
        ("skt", {"name": "Ada Example"}, set(), True),
    ],
)
async def test_what_a_company_holds_is_not_offered_to_a_person(
    gate, monkeypatch, doc_type, fields, people, not_for_a_person
):
    gate.row["routing"]["doc_type"] = doc_type
    gate.row["stage_output"]["extract"]["fields"] = fields
    monkeypatch.setattr(company_attach, "_book", AsyncMock(return_value=(BOOK, people)))
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert verdict["committed"] is False
    assert verdict["not_for_a_person"] is not_for_a_person


async def test_a_blocked_plan_leaves_the_proposal_in_review(gate):
    gate.plan.blocked, gate.plan.block_reasons = True, ["company 1 is deleted"]
    verdict = await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    assert (verdict["skipped"], verdict["not_for_a_person"]) == ("plan_blocked", True)
    assert gate.calls.commit.await_args.kwargs == {"dry_run": False}
    gate.calls.deliver.assert_not_awaited()


async def test_the_real_plan_is_not_blocked_by_a_case_of_the_linked_client(gate, monkeypatch):
    """Routing adds the company's first client and their open case; neither belongs here."""
    gate.row["routing"] = {"doc_type": "nib", "company_id": 1, "client_id": 11, "practice_id": 77}
    gate.row |= {"queue_id": 9, "doc_index": 0, "pipeline_version": "v2", "commit_gate": None}
    gate.row["entity_resolution"] = {"decision": "AUTO_ATTACH", "candidates": []}
    filed = gate.conn.fetchrow

    async def fetchrow(sql, *args):
        if "FROM companies" in sql:
            return {"id": 1, "status": "active"}
        return await filed(sql, *args) if "FOR UPDATE" in sql else None

    gate.conn.fetchrow = fetchrow
    monkeypatch.setattr(company_attach.intake_writer, "plan_commit", REAL_PLAN)
    await company_attach.try_company_auto_attach({"id": 5}, gate.pool)
    plan = gate.calls.commit.await_args.args[0]
    assert (plan.client_id, plan.company_id, plan.practice_id) == (None, 1, None)
    assert not [why for why in plan.block_reasons if "practice" in why or "client" in why]


@pytest.mark.parametrize(
    ("doc_type", "decision", "client_id", "answer", "expected"),
    [
        ("nib", "LINK_CANDIDATE", 11, {"committed": True}, ["company"]),
        ("nib", "LINK_CANDIDATE", 11, {}, ["company", "direct_phone"]),
        ("nib", "LINK_CANDIDATE", 11, {"not_for_a_person": True}, ["company"]),
        ("nib", "NO_MATCH", None, {}, ["company"]),
        ("nib", "AUTO_ATTACH", 11, {"committed": True}, ["company"]),
        ("npwp", "AUTO_ATTACH", 11, {"not_for_a_person": False}, ["company", "person"]),
        ("npwp", "AUTO_ATTACH", 11, {"not_for_a_person": True}, ["company"]),
        ("akta_pendirian", "LINK_CANDIDATE", 11, {"committed": True}, ["direct_phone"]),
        ("passport", "LINK_CANDIDATE", 11, {"committed": True}, ["direct_phone"]),
    ],
)
async def test_a_company_paper_is_offered_to_the_company_before_the_sender(
    monkeypatch, doc_type, decision, client_id, answer, expected
):
    calls = []

    def record(name, verdict):
        async def called(*_args, **_kwargs):
            calls.append(name)
            return verdict

        return called

    no = {"committed": False, "skipped": "test"}
    monkeypatch.setattr(
        company_attach, "try_company_auto_attach", record("company", {"committed": False} | answer)
    )
    monkeypatch.setattr(auto_attach, "try_auto_attach", record("person", no))
    monkeypatch.setattr(auto_attach, "try_direct_phone_auto_attach", record("direct_phone", no))
    monkeypatch.setattr(family_attach, "a_person_decided", AsyncMock(return_value=False))
    await routing._try_auto_attach_after_route(
        proposal_id=5,
        proposal={
            "pipeline_version": "v2",
            "routing": {"doc_type": doc_type, "client_id": client_id},
            "entity_resolution": {"decision": decision},
        },
        pool=None,
        sender_phone=None,
        source_context=None,
        effective_status="review_pending",
    )
    assert calls == expected
