"""Payer-name extraction and invoice-number evidence in the reconciliation matcher (synthetic data)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from rapidfuzz import fuzz

from backend.services.accounting.lights import GREEN, YELLOW, classify_transfer
from backend.services.accounting.matcher import (
    NAME_HINT_FLOOR,
    PAYER_LINE_CHARS,
    OpenInvoice,
    _envelope_field,
    _name_score,
    extract_payer_name,
    is_permata_transfer,
    name_tokens,
    payer_and_raw_length,
    payer_line,
    payer_line_names_client,
    payer_memory_key,
    rank_candidates,
    shown_payer_name,
    statement_sender,
)

CIMB = "20261104BBBAIDJA010O0200000005 BFS        FR BBBAIDJA UN MARIO ROSSINELL"
ATM = "ATM Prima TRF FR MARIO ROSSINELLI 9999999999979803 BANK PERMATA TRANSFER RINTIS"
SKN = "INCOMING SKN NISPIDJA/AP. 1/MARIO ROSSINELLI K012345678901 /PURP/IVPT///ROC/x"
SWIFT = "INCOMING SWIFT 2026111300000017 MARIO ROSSINELLI /ROC/ref/URI/x"
GATEWAY = "20261102SAHMIDJA010O0200000003 INV-202611-90001 BFS FR SAHMIDJA UN INV-202611-900"
MANDIRI = "20261118CENAIDJA010O0200000001 CENAIDJA/MARIO ROSSINELLI 770000000099102"
MANDIRI_INHOUSE = (
    "Working Permit Working Permit MCM InhouseTrf DARI EXAMPLE BASE GROUP"
    " Transfer Fee Working Permit99102"
)
DAY = date(2026, 11, 4)
REASON = "invoice number in bank memo"


def _inv(i: int, name: str, number: str | None = None, amount: int = 5_000_000) -> OpenInvoice:
    return OpenInvoice(
        invoice_id=i, practice_id=i * 10, client_name=name, amount_idr=amount, invoice_number=number
    )


def _classify(memo: str, inv: OpenInvoice):
    return classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=memo,
        open_invoices=[inv],
        recorded_invoices=[],
    )


@pytest.mark.parametrize(
    "memo",
    [
        "TRF DARI EXAMPLE WORKSHOP BANK DEMO ATM PRIMA (BANK PERMATA TBK) 11:39:38",
        "TRF INCOMING BIFAST DARI EXAMPLE WORKSHOP 0123456789 BANK DEMO 12:00:00",
        "PB DARI EXAMPLE WORKSHOP New PeB 11:04:03 report",
        "PB DARI EXAMPLE WORKSHOP PermataME06:50:04 report",
        "PB DARI EXAMPLE WORKSHOP PeB 09:00:43 report 0897000000000001",
        "PB DARI EXAMPLE WORKSHOP NewPeB 11:12:42 report 0805000000000001",
        "PB DARI EXAMPLE WORKSHOP New  PeB 11:12:42 report",
    ],
)
def test_permata_matches_explicit_payer_to_billed_company(memo: str) -> None:
    inv = replace(_inv(1, "Example Director"), bill_to_company="PT Example Workshop")
    assert extract_payer_name(memo) == "EXAMPLE WORKSHOP"
    result = _classify(memo, inv)
    assert result.suggestion is not None
    assert result.suggestion.client_name == inv.bill_to_company
    assert "payer matches the company on the invoice" in result.suggestion.reasons


@pytest.mark.parametrize(
    "memo",
    [SKN.replace("MARIO ROSSINELLI", "EXAMPLE WORKSHOP"),
     CIMB.replace("MARIO ROSSINELL", "EXAMPLE WORKSHOP")],
)
def test_other_bank_formats_do_not_promote_a_company_only_match(memo: str) -> None:
    invoice = replace(_inv(1, "Unrelated Person"), bill_to_company="PT Example Workshop")
    assert extract_payer_name(memo) == "EXAMPLE WORKSHOP"
    assert _classify(memo, replace(invoice, generated_at=date(2026, 11, 5))).suggestion is None
    result = classify_transfer(
        transfer_amount_idr=5_000_000, transfer_date=DAY, payer_memo=memo,
        open_invoices=[], recorded_invoices=[invoice, replace(invoice, invoice_id=2)],
    )
    assert result.suggestion is None


def test_legal_form_and_numbers_remain_distinct_from_other_companies() -> None:
    inv = replace(_inv(1, "Unrelated Person"), bill_to_company="PT Invented Outlet 2")
    for payer in ("CV INVENTED OUTLET 2", "INVENTED OUTLET 3", "INVENTED OUTLET"):
        memo = f"PB DARI {payer} New PeB 11:04:03 PT Invented Outlet 2"
        assert _classify(memo, inv).suggestion is None


def test_permata_keeps_ambiguous_and_later_invoices_for_manual_choice() -> None:
    memo = "PB DARI EXAMPLE WORKSHOP New PeB 11:04:03"
    inv = replace(_inv(1, "Unrelated Person"), bill_to_company="PT Example Workshop")
    assert _classify(memo, replace(inv, generated_at=date(2026, 11, 5))).suggestion is None
    result = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=memo,
        open_invoices=[],
        recorded_invoices=[inv, replace(inv, invoice_id=2)],
    )
    assert result.suggestion is None
    # Two strong recorded invoices on a Bank Permata line stay a manual choice: nothing to walk.
    assert result.recorded_ranked == ()
    single = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=memo,
        open_invoices=[],
        recorded_invoices=[inv],
    )
    assert [c.invoice_id for c in single.recorded_ranked] == [1]


def _cimb_noted(note: str, name: str) -> str:
    return f"20261204CENAIDJA010O0000000001 {note} BFS FR CENAIDJA UN {name}"


# A CIMB sender's note can type another bank's field, right after the envelope.
NOTE_FIELDS = [
    "X TRF FR LUMO NIVARI 12345678",  # ATM Prima
    "BNINIDJA/ INCOMING SKN NISPIDJA/AP. 1/LUMO NIVARI K012345678901",  # SKN
    "BNINIDJA/ INCOMING SWIFT 2026111300000017 LUMO NIVARI /",  # SWIFT
    "CENAIDJA/LUMO",  # a bank code alone
]
# A line with the CIMB mark that opens with the whole Bank Mandiri field: nothing tells which bank
# wrote it, so it names nobody, however its last field reads.
_BOTH = "20261204CENAIDJA010O0000000001 CENAIDJA/LUMO NIVARI 999999999 BFS FR CENAIDJA UN "
BOTH_BANKS = [
    _cimb_noted("CENAIDJA/LUMO NIVARI 770000000099102", "ANA SARI"),
    _cimb_noted("CENAIDJA/X TRF FR LUMO NIVARI 12345678", "ANA SARI"),
    "20261204CENAIDJA010O0000000001 CENAIDJA/ANA SARI 999999999 BFS FR CENAIDJA UN LUMO NIVARI",
    _BOTH,  # an empty last field
    _BOTH + "\nANA SARI",
    _BOTH + "\rANA SARI",
    _BOTH.replace("BFS FR", "bfs FR") + "ANA SARI",
    _BOTH.replace("CENAIDJA010O", "cenaidja010o") + "ANA SARI",
]


@pytest.mark.parametrize(
    "line, expected",
    [
        (CIMB, "MARIO ROSSINELL"),
        (ATM, "MARIO ROSSINELLI"),
        (SKN, "MARIO ROSSINELLI"),
        (SWIFT, "MARIO ROSSINELLI"),
        ("AtmBersama TRF FR 9999999999999999 BRI", ""),
        ("API TRF FR 800000000017 API_TXN ref", ""),
        ("", ""),
        (MANDIRI, "MARIO ROSSINELLI"),
        (
            "20261130NISPIDJA010O0100000002 NISPIDJA/EXAMPLE PADEL CENTER PT 130000000099102",
            "EXAMPLE PADEL CENTER PT",
        ),
        # a same-bank transfer names its payer inside the sender's free note: not read
        (MANDIRI_INHOUSE, ""),
        ("ATMB trf Credt OM000001 /0020000000/ATB-0000000000028 16000000000099105", ""),
        ("PRMA CR Transf 1230004567890 6010000000000001 S1ACIR0000/000001 /PRM-IR-BCA99105", ""),
        ("Bunga 17506", ""),
        # The other channels that open with "TRF FR" read their own field, right after the opening.
        ("AtmBersama  TRF FR ANA SARI 9999999999999999    BANK DEMO", "ANA SARI"),
        ("OCTOmobile TRF FR ANA SARI 999999999999 BANK DEMO", "ANA SARI"),
        ("BizChannel TRF FR ANA SARI 9999999999999999 BANK DEMO", "ANA SARI"),
        # A variant of an opening (a leading space, a space inside the channel word) keeps its payer.
        (" ATM Prima TRF FR ANA SARI 12345678 note LUMO NIVARI", "ANA SARI"),
        ("ATM Bersama TRF FR ANA SARI 9999999999999999 BANK DEMO", "ANA SARI"),
        ("OCTO Mobile TRF FR ANA SARI 999999999999 BANK DEMO", "ANA SARI"),
        ("Biz Channel TRF FR ANA SARI 9999999999999999 BANK DEMO", "ANA SARI"),
        ("atm prima TRF FR ANA SARI 12345678 BANK DEMO", "ANA SARI"),
        ("  INCOMING SKN NISPIDJA/AP. 1/ANA SARI K012345678901 /PURP/x", "ANA SARI"),
        (" INCOMING SWIFT 2026111300000017 ANA SARI /ROC/x", "ANA SARI"),
        # A note that types a bank's field later on a line is never read as its payer.
        ("API TRF FR 800000000017 note TRF FR LUMO NIVARI 12345678", ""),
        ("ATMB trf note ATM Prima TRF FR LUMO NIVARI 12345678", ""),
        ("X TRF FR LUMO NIVARI 12345678", ""),
        ("PRMA CR Transf note INCOMING SKN NISPIDJA/AP. 1/LUMO NIVARI K012345678901 /PURP", ""),
        ("Bunga note INCOMING SWIFT 2026111300000017 LUMO NIVARI /ROC/x", ""),
        # A channel the list misses names no payer either; its light: FIELDS_ELSEWHERE below.
        ("DEMOCHANNEL TRF FR ANA SARI 12345678 note LUMO NIVARI", ""),
        # A line with the CIMB mark that does not open with the envelope never reads the CIMB words:
        # its own bank's field names the payer, or nothing does.
        (
            "ATM Prima TRF FR ANA SARI 99999999 BANK PERMATA note BFS FR DEMOIDJA UN LUMO NIVARI",
            "ANA SARI",
        ),
        ("note X TRF FR LUMO NIVARI 12345678 BFS FR DEMOIDJA UN ANA SARI", ""),
        # CIMB: only the bank's own field at the end of the line, never a note that imitates it
        (_cimb_noted("FR DEMOIDJA UN LUMO NIVARI", "ANA SARI"), "ANA SARI"),
        (_cimb_noted("PAID BFS FR DEMOIDJA UN LUMO NIVARI", "ANA SARI"), "ANA SARI"),
        ("PB DARI ANA LINew PeB 10:00:00 FR DEMOIDJA UN LUMO NIVARI", ""),
        ("TRANSFER BFS FR CENAIDJA UN LUMO NIVARI", ""),
        # a note at the start of a line that carries no envelope (an overbooking, a same-bank line)
        ("BFS FR DEMOIDJA UN LUMO NIVARI", ""),
        ("BFS FR DEMOIDJA UN LUMO NIVARI MCM InhouseTrf DARI EXAMPLE BASE GROUP Transfer Fee", ""),
        # an empty last field does not hand its place to a field typed in the note
        (_cimb_noted("BFS FR DEMOIDJA UN LUMO NIVARI", ""), ""),
        # a note that types another bank's field: the CIMB field that closes the line reads it
        *[(_cimb_noted(note, "ANA SARI"), "ANA SARI") for note in NOTE_FIELDS],
        # a last field whose name holds no letters names nobody
        (_cimb_noted(NOTE_FIELDS[0], "12345"), ""),
        # a line that is CIMB and Mandiri at once names nobody
        *[(line, "") for line in BOTH_BANKS],
        # the envelope and the CIMB field are read in any case
        (_cimb_noted("NOTE", "ANA SARI").replace("CENAIDJA010O", "cenaidja010o"), "ANA SARI"),
        (_cimb_noted("NOTE", "ANA SARI").replace("BFS FR", "bfs fr"), "ANA SARI"),
        (_cimb_noted("NOTE", "ANA SARI").replace("CENAIDJA UN", "cenaidja un"), "ANA SARI"),
        # an envelope line with no field of its own gives no payer, whatever its note types
        ("20261204CENAIDJA010O0000000001 X TRF FR LUMO NIVARI 12345678", ""),
        ("20261204CENAIDJA010O0000000001 INCOMING SWIFT 2026111300000017 LUMO NIVARI /", ""),
        # the Mandiri field is read right after the envelope only
        ("TRANSFER " + MANDIRI, ""),
        # a note may span lines
        (_cimb_noted("line one\nline two", "ANA SARI"), "ANA SARI"),
        # the name stands on the line of its field
        (_cimb_noted("NOTE", "") + "\nANA SARI", ""),
        (_cimb_noted("NOTE", "") + "\rANA SARI", ""),
        # an envelope that does not open the line is a note
        ("TRANSFER 20261204CENAIDJA010O0000000001 BFS FR CENAIDJA UN LUMO NIVARI", ""),
        # an empty field typed in the note just before the bank's own
        (_cimb_noted("BFS FR DEMOIDJA UN", "ANA SARI"), "ANA SARI"),
        (_cimb_noted("BFS FR DEMOIDJA UN", ""), ""),
        # a name may hold "BFS" when no "FR" follows
        (_cimb_noted("NOTE", "PT BFS BALI"), "PT BFS BALI"),
        # a Mandiri line keeps its payer with more than one space after the envelope
        (MANDIRI.replace("01 CENAIDJA/", "01   CENAIDJA/"), "MARIO ROSSINELLI"),
    ],
)
def test_extract_payer_name_per_bank_line_shape(line: str, expected: str) -> None:
    assert extract_payer_name(line) == expected


# A field typed where no bank writes it: a channel the list misses, a bare opening, a note later on
# the line. main read a payer from each; this head reads none, and the line's words never reach the
# whole-line score, so neither the field's name nor the client the note names is suggested.
FIELDS_ELSEWHERE = [
    "DEMOCHANNEL TRF FR ANA SARI 12345678 note LUMO NIVARI",
    "Demo Bank Channel TRF FR ANA SARI 12345678 note LUMO NIVARI",
    "TRF FR ANA SARI 12345678 note LUMO NIVARI",
    "DEMOCHANNEL INCOMING SKN NISPIDJA/AP. 1/ANA SARI K012345678901 note LUMO NIVARI",
    "DEMOCHANNEL INCOMING SWIFT 2026111300000017 ANA SARI / note LUMO NIVARI",
    "API TRF FR 800000000017 note TRF FR LUMO NIVARI 12345678",
    "ATMB trf note ATM Prima TRF FR LUMO NIVARI 12345678",
    "PRMA CR Transf note INCOMING SKN NISPIDJA/AP. 1/LUMO NIVARI K012345678901 /PURP",
    "Bunga note INCOMING SWIFT 2026111300000017 LUMO NIVARI /ROC/x",
]


@pytest.mark.parametrize("line", FIELDS_ELSEWHERE)
def test_a_field_typed_where_no_bank_writes_it_suggests_no_one(line: str) -> None:
    assert payer_and_raw_length(line) == ("", 0)
    assert _name_score(line, "Lumo Nivari") == _name_score(line, "Ana Sari") == 0.0
    for invoices in ([_inv(2, "Lumo Nivari")], [_inv(1, "Ana Sari"), _inv(2, "Lumo Nivari")]):
        light = classify_transfer(
            transfer_amount_idr=5_000_000,
            transfer_date=DAY,
            payer_memo=line,
            open_invoices=invoices,
            recorded_invoices=[],
        )
        assert (light.light, light.suggestion) == (YELLOW, None)


# A field at its bank's opening that names no one (a number in place of the name): the line is
# scored as a whole, as on main (ledger row L2-b).
@pytest.mark.parametrize(
    "line",
    [
        "API TRF FR 800000000017 note LUMO NIVARI",
        " atm prima TRF FR 12345678 note LUMO NIVARI",
        "AtmBersama  TRF FR 9999999999999999 BRI note LUMO NIVARI",
        "OCTO Mobile TRF FR 999999999999 note LUMO NIVARI",
        "Biz Channel TRF FR 9999999999999999 note LUMO NIVARI",
        " INCOMING SKN NISPIDJA/AP. 1/ note LUMO NIVARI",
        "INCOMING SWIFT 2026111300000017 / note LUMO NIVARI",
    ],
)
def test_a_field_at_its_banks_opening_leaves_the_line_to_the_whole_line_score(line: str) -> None:
    assert payer_and_raw_length(line) == ("", 0)
    assert _name_score(line, "Lumo Nivari") == fuzz.token_set_ratio(line.lower(), "lumo nivari")


def test_a_bank_code_inside_a_note_or_another_shape_is_not_a_bank_mandiri_payer() -> None:
    # The sender's note of a same-bank transfer can itself look like the interbank shape.
    noted = "CENAIDJA/AL LI 123456 MCM InhouseTrf DARI EXAMPLE BASE GROUP Transfer Fee CENAIDJA/AL LI 123456"
    assert extract_payer_name(noted) == ""
    # ... or repeat the bank's own same-bank wording: no payer is read from a free note.
    quoting = "MCM InhouseTrf DARI AL LI Transfer Fee " + MANDIRI_INHOUSE
    assert extract_payer_name(quoting) == ""
    assert extract_payer_name(MANDIRI + " MCM InhouseTrf DARI AL LI Transfer Fee") == "MARIO ROSSINELLI"
    # Another bank's line that carries "<bank code>/" keeps giving no name.
    assert extract_payer_name("INCOMING SKN NISPIDJA/AP. 123456/INV-202611-90001 K012345678901 x") == ""


def test_a_long_run_of_spaces_costs_the_bank_mandiri_patterns_nothing() -> None:
    import time

    lines = [
        "20261118CENAIDJA010O0200000001 CENAIDJA/A" + " " * 60_000 + "X",
        "20261118CENAIDJA010O0200000001 CENAIDJA/A " * 4_000 + "X",
        "MCM InhouseTrf DARI A " * 4_000 + "X",
    ]
    started = time.process_time()
    assert [extract_payer_name(line) for line in lines] == ["", "", ""]
    # Processor time, not wall time: linear work takes milliseconds, quadratic work half a minute.
    assert time.process_time() - started < 5.0


def test_a_long_run_of_spaces_costs_the_cimb_pattern_nothing() -> None:
    import time

    envelope = "20261204CENAIDJA010O0000000001 "
    lines = [
        envelope + " " * 60_000 + "X",
        envelope + "BFS " * 15_000 + "X",
        envelope + "BFS FR CENAIDJA UN" + " " * 60_000,
        envelope + "BFS FR CENAIDJA UN" + " " * 60_000 + "A\nB",
        envelope + "BFS FR CENAIDJA UN A\nB " * 4_000,
        envelope + "CENAIDJA/" + "A " * 30_000 + "X",
        envelope + "CENAIDJA/A" + " " * 60_000 + "1234567X BFS FR CENAIDJA UN",
        envelope + "BFS FR " * 20_000,
        envelope + "BFS" + " " * 60_000 + "FRX",
        envelope + "BFS FR CENAIDJA UN A" + " " * 60_000 + "\rX",
    ]
    started = time.process_time()
    assert [extract_payer_name(line) for line in lines] == [""] * 10
    assert time.process_time() - started < 5.0


def test_a_long_run_of_spaces_costs_the_other_banks_patterns_nothing() -> None:
    import time

    spaces = " " * 30_000
    lines = [
        ("PB DARI A" + spaces + "X", ""),
        ("PB DARI A" + spaces + "PeB", ""),
        ("PB DARI A New" + spaces + "X", ""),
        ("TRF DARI A" + spaces + "X", ""),
        ("TRF DARI A BANK X" + spaces + "Y", ""),
        ("TRF DARI " + "A BANK " * 5_000 + "X", ""),
        ("TRF DARI A BANK " + "X " * 15_000, ""),
        ("TRF DARI A BANK" + " \n" * 15_000 + "X", ""),
        ("TRF INCOMING BIFAST DARI A" + spaces + "X", ""),
        ("ATM Prima TRF FR A" + spaces + "X", ""),
        ("X TRF FR A" + spaces + "X", ""),
        # A channel word repeated along the line (quadratic when the pattern was read anywhere).
        ("X TRF FR A " * 6_000, ""),
        ("TRF FR A " * 7_000, ""),
        ("ATM Prima " + "TRF FR A " * 7_000, ""),
        ("INCOMING SKN NISPIDJA/AP. 1/A" + spaces + "X", ""),
        ("INCOMING SWIFT 2026110000000009 A" + spaces + "X", ""),
        # The same runs inside a line that names its payer.
        ("PB DARI ANA SARI" + spaces + "New PeB 10:00:00", "ANA SARI"),
        ("TRF DARI ANA SARI BANK DEMO" + spaces + "ATM PRIMA", "ANA SARI"),
        ("ATM Prima TRF FR ANA SARI" + spaces + "99999999 BANK PERMATA", "ANA SARI"),
        ("INCOMING SWIFT 2026110000000009 ANA SARI" + spaces + "/ROC/x", "ANA SARI"),
    ]
    started = time.process_time()
    assert [extract_payer_name(line) for line, _ in lines] == [name for _, name in lines]
    # Processor time: each line is read in milliseconds; read quadratically, in seconds each.
    assert time.process_time() - started < 5.0


# "TRF DARI <NAME> BANK <bank> ATM": the name runs to the first "BANK" that a space follows, and
# the bank text holds no line break (a break around it is a space like any other).
PERMATA_ATM_LINES = [
    ("TRF DARI ANA SARI BANK DEMO ATM PRIMA (BANK PERMATA TBK) 11:39:38", "ANA SARI"),
    ("TRF DARI ANA BANKS LTD BANK DEMO ATM", "ANA BANKS LTD"),
    ("TRF DARI ANA SARI BANK\nDEMO ATM", "ANA SARI"),
    ("TRF DARI ANA SARI BANK DEMO\nATM", "ANA SARI"),
    ("TRF DARI ANA SARI BANK   ATM", "ANA SARI"),
    ("TRF DARI ANA SARI BANK \n\t ATM", "ANA SARI"),
    ("TRF DARI ANA SARI BANK \n ATM", ""),
    ("TRF DARI ANA SARI BANK DEMO\nX ATM", ""),
    ("TRF DARI ANA BANK X\nBANK DEMO ATM", ""),
    ("TRF DARI ANA BANK X BANK\nDEMO ATM", ""),
    ("TRF DARI ANA SARI BANK DEMO", ""),
]


@pytest.mark.parametrize(("line", "name"), PERMATA_ATM_LINES)
def test_a_permata_atm_line_names_the_sender_before_its_first_bank(line: str, name: str) -> None:
    assert extract_payer_name(line) == name
    assert is_permata_transfer(line) is bool(name)


def test_a_permata_name_is_the_shortest_before_its_closing_field() -> None:
    # A Permata name may hold digits: the shortest is read, and one letter is no name.
    assert extract_payer_name("TRF INCOMING BIFAST DARI A 1234567 BANK X 7654321 BANK") == ""
    assert extract_payer_name("TRF INCOMING BIFAST DARI ANA 1234567 BANK X 7654321 BANK") == "ANA"


# The field is read after the LAST mark and must fill the rest of the line, on that line.
TERMINAL_MARKS = [
    _cimb_noted("NOTE", "LUMO NIVARI BFS FR"),
    _cimb_noted("NOTE", "LUMO NIVARI BFS fr"),
    _cimb_noted("NOTE", "LUMO NIVARI BFS\tFR"),
    _cimb_noted("NOTE", "LUMO NIVARI BFS FR "),
    _cimb_noted("NOTE", "LUMO NIVARI BFS FR\n"),
]
BROKEN_FIELDS = [
    "20261204CENAIDJA010O0000000001 NOTE BFS\nFR CENAIDJA UN LUMO NIVARI",
    "20261204CENAIDJA010O0000000001 NOTE BFS FR\nCENAIDJA UN LUMO NIVARI",
    "20261204CENAIDJA010O0000000001 NOTE BFS FR CENAIDJA\nUN LUMO NIVARI",
    "20261204CENAIDJA010O0000000001 NOTE BFS FR CENAIDJA\u2028UN LUMO NIVARI",
    _cimb_noted("NOTE", "LUMO NIVARI\nTHANKS"),
]


@pytest.mark.parametrize("line", TERMINAL_MARKS + BROKEN_FIELDS)
def test_a_field_that_does_not_fill_the_line_after_its_last_mark_names_nobody(line: str) -> None:
    assert payer_and_raw_length(line) == ("", 0)
    assert shown_payer_name(line) == payer_memory_key(line) == statement_sender(line) == ""
    assert _name_score(line, "Lumo Nivari") == 0.0
    assert not payer_line_names_client(line, "Lumo Nivari")
    light = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=line,
        open_invoices=[_inv(1, "Lumo Nivari")],
        recorded_invoices=[],
    )
    assert light.light != GREEN


def test_the_field_after_the_last_mark_is_read_whatever_the_note_types_before_it() -> None:
    noted = _cimb_noted("X BFS FR CENAIDJA UN LUMO NIVARI BFS FR", "ANA SARI")
    assert payer_and_raw_length(noted) == ("ANA SARI", 8)
    tabbed = "20261204CENAIDJA010O0000000001 BFS\tFR\tCENAIDJA\tUN\tANA SARI"
    assert payer_and_raw_length(tabbed) == ("ANA SARI", 8)


def test_no_field_is_read_on_a_line_that_does_not_open_with_the_envelope() -> None:
    assert _envelope_field("TRANSFER " + _cimb_noted("NOTE", "ANA SARI")) is None
    assert _envelope_field("TRANSFER " + MANDIRI) is None
    found = _envelope_field(_cimb_noted("NOTE", "ANA SARI"))
    assert found is not None and found.group(1) == "ANA SARI"


def test_a_cimb_line_gives_no_statement_sender_as_before() -> None:
    # The CIMB name follows the sender's note: it is never the leading field the sender rule reads.
    assert statement_sender(_cimb_noted("PT CONTOH JAYA", "PT CONTOH JAYA")) == ""
    assert extract_payer_name(_cimb_noted("PT CONTOH JAYA", "PT CONTOH JAYA")) == "PT CONTOH JAYA"


@pytest.mark.parametrize("note", NOTE_FIELDS)
def test_a_note_that_types_another_banks_field_never_suggests_its_name(note: str) -> None:
    line = _cimb_noted(note, "ANA SARI")
    light = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=line,
        open_invoices=[_inv(1, "Ana Sari"), _inv(2, "Lumo Nivari")],
        recorded_invoices=[],
    )
    assert (light.light, light.suggestion.client_name) == (GREEN, "Ana Sari")
    assert (statement_sender(line), payer_memory_key(line)) == ("", "ana sari")


@pytest.mark.parametrize("line", BOTH_BANKS)
def test_a_line_of_both_banks_names_nobody_and_lights_no_one(line: str) -> None:
    assert extract_payer_name(line) == statement_sender(line) == payer_memory_key(line) == ""
    assert _name_score(line, "Lumo Nivari") == _name_score(line, "Ana Sari") == 0.0
    for invoices in ([_inv(2, "Lumo Nivari")], [_inv(1, "Ana Sari"), _inv(2, "Lumo Nivari")]):
        light = classify_transfer(
            transfer_amount_idr=5_000_000,
            transfer_date=DAY,
            payer_memo=line,
            open_invoices=invoices,
            recorded_invoices=[],
        )
        assert light.light != GREEN


# What Python reads as a line break (str.splitlines): a CIMB name never spans one, and the gap
# after UN never crosses one.
LINE_BREAKS = ["\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


@pytest.mark.parametrize("brk", LINE_BREAKS)
@pytest.mark.parametrize("name", ["ANA{}SARI", "{}ANA SARI", "ANA SARI{}X"])
def test_a_cimb_name_broken_by_a_line_break_names_nobody(brk: str, name: str) -> None:
    line = _cimb_noted("NOTE", name.format(brk))
    assert payer_and_raw_length(line) == ("", 0)
    assert shown_payer_name(line) == payer_memory_key(line) == ""
    assert _name_score(line, "Ana Sari") == 0.0
    assert not payer_line_names_client(line, "Ana Sari")
    light = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=line,
        open_invoices=[_inv(1, "Ana Sari")],
        recorded_invoices=[],
    )
    assert light.light != GREEN


@pytest.mark.parametrize("end", ["\r", "\r\n", "\n"])
def test_a_cimb_name_that_ends_its_line_keeps_its_payer(end: str) -> None:
    line = _cimb_noted("NOTE", "ANA SARI") + end
    assert payer_and_raw_length(line) == ("ANA SARI", 8)
    assert payer_memory_key(line) == "ana sari"


def test_an_envelope_line_that_names_nobody_gives_no_name_score() -> None:
    # Its payer stands in its own field or nowhere: the rest is the sender's note.
    assert _name_score("20261204CENAIDJA010O0000000001 LUMO NIVARI THANKS", "Lumo Nivari") == 0.0
    assert _name_score("LUMO NIVARI THANKS", "Lumo Nivari") == 100.0


def test_the_mandiri_field_is_the_sender_only_on_a_line_without_the_cimb_mark() -> None:
    assert statement_sender(MANDIRI) == "MARIO ROSSINELLI"
    noted = _cimb_noted("CENAIDJA/PT LUMO NIVARI 770000000099102", "ANA SARI")
    assert statement_sender(noted) == ""


def test_a_longer_envelope_line_is_read_whole_or_not_at_all() -> None:
    # Cut at PAYER_LINE_CHARS it would lose the CIMB field that closes it and keep the note.
    line = _cimb_noted("CENAIDJA/LUMO NIVARI 7700" + "9" * PAYER_LINE_CHARS, "ANA SARI")
    assert (payer_line(line), payer_memory_key(line), statement_sender(line)) == ("", "", "")
    long_cimb = _cimb_noted("NOTE " * 60, "ANA SARI")
    assert (payer_line(long_cimb), extract_payer_name(long_cimb)) == ("", "ANA SARI")
    other = "PB DARI ANA SARI PeB 11:04:03 " + "X" * PAYER_LINE_CHARS
    assert payer_line(other) == other[:PAYER_LINE_CHARS]


def test_a_bank_mandiri_interbank_line_is_judged_by_its_payer() -> None:
    # The bank glues its code to the first name ("CENAIDJA/MARIO"): the payer alone reads whole.
    whole_line = fuzz.token_set_ratio(MANDIRI.lower(), "mario rossinelli")
    assert _name_score(MANDIRI, "Mario Rossinelli") > whole_line
    # INNOCENCE: the light a named interbank transfer already had
    assert _classify(MANDIRI, _inv(1, "Mario Rossinelli")).light == GREEN
    assert _classify(MANDIRI, _inv(1, "Unrelated Client")).light == YELLOW


def test_a_cut_surname_reaches_the_floor_where_the_whole_line_did_not() -> None:
    assert fuzz.token_set_ratio(CIMB.lower(), "mario rossinelli") < NAME_HINT_FLOOR
    assert _name_score(CIMB, "Mario Rossinelli") >= NAME_HINT_FLOOR


def test_a_long_name_cut_by_the_bank_is_matched_by_its_words_not_by_fuzz() -> None:
    line = "20261104BBBAIDJA010O0200000005 BFS FR BBBAIDJA UN ANNA DI ROSSET"
    client = "Anna Di Rossetti Lombardini Montalcini"
    assert fuzz.token_sort_ratio("anna di rosset", client.lower()) < NAME_HINT_FLOOR
    assert _name_score(line, client) >= NAME_HINT_FLOOR


def test_word_order_is_free() -> None:
    assert _name_score(CIMB, "Rossinelli Mario") >= NAME_HINT_FLOOR


def test_a_lone_first_name_client_stays_below_the_floor() -> None:
    assert _name_score(CIMB, "Mario") < NAME_HINT_FLOOR


def test_a_different_person_with_the_same_first_name_stays_below_the_floor() -> None:
    assert _name_score(CIMB, "Mario Bianchi") < NAME_HINT_FLOOR


def test_a_misspelt_surname_on_two_words_still_reaches_the_floor() -> None:
    line = "20261028SAHMIDJA010O0200000004 BFS FR SAHMIDJA UN Paolo Brambila"
    assert _name_score(line, "Paolo Brambilla") >= NAME_HINT_FLOOR


def test_a_two_word_payer_against_a_one_word_client_stays_below_the_floor() -> None:
    line = "20261109BBBAIDJA010O0200000005 BFS FR BBBAIDJA UN GIULIANA BERTOL"
    assert _name_score(line, "Giuliana") < NAME_HINT_FLOOR


def test_a_line_without_a_name_keeps_the_whole_line_score() -> None:
    line = "AtmBersama TRF FR 9999999999999999 BRI Mario Rossinelli"
    old = float(fuzz.token_set_ratio(line.lower(), "mario rossinelli"))
    assert old >= NAME_HINT_FLOOR
    assert _name_score(line, "Mario Rossinelli") == old


def test_invoice_number_exact_makes_the_only_candidate_green() -> None:
    res = _classify(GATEWAY, _inv(1, "Unrelated Client", number="INV-202611-90001"))
    assert res.light == GREEN
    assert REASON in res.suggestion.reasons


def test_a_truncated_invoice_number_matches_nothing() -> None:
    inv = _inv(1, "Unrelated Client", number="INV-202611-90001")
    memo = "20261102SAHMIDJA010O0200000003 BFS FR SAHMIDJA UN INV-202611-900"
    assert _classify(memo, inv).light == YELLOW
    (c,) = rank_candidates(
        transfer_amount_idr=5_000_000, transfer_date=DAY, payer_memo=memo, open_invoices=[inv]
    )
    assert REASON not in c.reasons


def test_the_invoice_number_of_another_invoice_gives_no_evidence() -> None:
    inv = _inv(1, "Unrelated Client", number="INV-202611-09999")
    (c,) = rank_candidates(
        transfer_amount_idr=5_000_000, transfer_date=DAY, payer_memo=GATEWAY, open_invoices=[inv]
    )
    assert c.name_score < NAME_HINT_FLOOR


def test_a_payer_with_only_a_first_name_does_not_reach_the_floor_on_a_first_name_client() -> None:
    line = "ATM Prima TRF FR MARIO 9999999999979803 BANK PERMATA TRANSFER RINTIS"
    assert extract_payer_name(line) == "MARIO"
    assert _name_score(line, "Mario") < NAME_HINT_FLOOR


def test_atm_transfer_for_billed_company_is_a_suggestion_until_reconciled():
    memo = "ATM Prima TRF FR EXAMPLE HOLDINGS 000000000 BANK DEMO"
    inv = replace(_inv(1, "Individual Holder"), bill_to_company="PT Example Holdings")
    assert "payer matches the company on the invoice" in _classify(memo, inv).suggestion.reasons
    assert _classify(memo, replace(inv, generated_at=date(2026, 11, 5))).suggestion is None
    ambiguous = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=memo,
        open_invoices=[],
        recorded_invoices=[inv, replace(inv, invoice_id=2, practice_id=20)],
    )
    assert ambiguous.suggestion is None


def _line(name: str) -> str:
    return f"ATM Prima TRF FR {name} 12345678901"


def _cimb(name: str) -> str:
    return f"20261204CENAIDJA010O0000000001 BFS FR CENAIDJA UN {name}"


def _permata_atm(name: str) -> str:
    return f"TRF DARI {name} BANK EXAMPLE ATM 12345"


def _bifast(name: str) -> str:
    return f"TRF INCOMING BIFAST DARI {name} 123456789 BANK EXAMPLE"


def _mandiri(name: str) -> str:
    return f"20261118CENAIDJA010O0200000001 CENAIDJA/{name} 770000000099102"


def _permata(name: str) -> str:
    return f"PB DARI {name} NEW PEB 11:04:03"


GLUED = "PB DARI PT EXAMPLE WORKSHOP BALINew PeB 14:11:36 report 0805000000000002"


def test_a_name_glued_to_its_channel_is_shown_and_read_by_no_rule() -> None:
    assert shown_payer_name(GLUED) == "PT EXAMPLE WORKSHOP BALI"
    assert shown_payer_name("PB DARI ANA SARIPermataME06:50:04 x") == "ANA SARI"
    # Where the name ends is a guess: the matcher reads the line as it did before.
    assert payer_and_raw_length(GLUED) == ("", 0)
    assert payer_memory_key(GLUED) == ""
    assert statement_sender(GLUED) == ""
    assert is_permata_transfer(GLUED) is False
    company = "PT Example Workshop Bali"
    assert _name_score(GLUED, company) == float(fuzz.token_set_ratio(GLUED.lower(), company.lower()))
    inv = replace(_inv(1, "Unrelated Person"), bill_to_company=company)
    assert _classify(GLUED, inv).suggestion is None
    spaced = GLUED.replace("BALINew PeB", "BALI NewPeB")
    assert shown_payer_name(spaced) == extract_payer_name(spaced) == "PT EXAMPLE WORKSHOP BALI"
    assert statement_sender(spaced) == "PT EXAMPLE WORKSHOP BALI"
    assert is_permata_transfer(spaced) is True
    assert _classify(spaced, inv).light == GREEN


def test_a_line_the_matcher_reads_is_shown_as_the_matcher_reads_it() -> None:
    for line in (CIMB, ATM, SKN, SWIFT, MANDIRI, "PB DARI EXAMPLE WORKSHOP PeB 09:00:43 report"):
        assert shown_payer_name(line) == extract_payer_name(line) != ""
    for line in ("nothing here", "", "PB DARI EXAMPLE WORKSHOP PeB no hour here"):
        assert shown_payer_name(line) == ""


@pytest.mark.parametrize("channel", ["PeB", "NewPeB"])
def test_every_spelling_of_the_channel_gets_the_permata_rules(channel: str) -> None:
    memo = f"PB DARI EXAMPLE WORKSHOP {channel} 11:04:03"
    inv = replace(_inv(1, "Unrelated Person"), bill_to_company="PT Example Workshop")
    later = replace(inv, generated_at=date(2026, 11, 5))
    # An invoice issued after the transfer is not proposed, and says why.
    assert _classify(memo, later).suggestion is None
    (candidate,) = rank_candidates(
        transfer_amount_idr=5_000_000, transfer_date=DAY, payer_memo=memo, open_invoices=[later]
    )
    assert "invoice issued after the bank transfer" in candidate.reasons
    # Two recorded invoices of the paying company stay a manual choice: nothing to walk.
    result = classify_transfer(
        transfer_amount_idr=5_000_000,
        transfer_date=DAY,
        payer_memo=memo,
        open_invoices=[],
        recorded_invoices=[inv, replace(inv, invoice_id=2)],
    )
    assert result.suggestion is None
    assert result.recorded_ranked == ()


def test_peb_alone_is_a_channel_only_before_the_hour_and_not_after_new() -> None:
    assert extract_payer_name("PB DARI PT PEB EXAMPLE Permata ME 10:00:00") == "PT PEB EXAMPLE"
    assert extract_payer_name("PB DARI EXAMPLE WORKSHOP PeB no hour here") == ""
    # A name that ends in "new" before "PeB" cannot be told from a name glued to "New PeB": the
    # matcher reads no payer, and the name shown loses those letters. One space or two.
    for line in ("PB DARI PT EXAMPLE RENEW PeB 10:00:00", "PB DARI PT EXAMPLE RENEW  PeB 10:00:00"):
        assert extract_payer_name(line) == ""
        assert shown_payer_name(line) == "PT EXAMPLE RE"
        assert statement_sender(line) == ""
        assert is_permata_transfer(line) is False


def test_name_tokens_keep_every_token_and_fold_accents_case_and_punctuation() -> None:
    assert name_tokens("PT. Contoh-Klien, Tbk") == ["pt", "contoh", "klien", "tbk"]
    assert name_tokens("Bpk. I Wayan Contoh 3") == ["bpk", "i", "wayan", "contoh", "3"]
    assert name_tokens("Zoë Contoh") == ["zoe", "contoh"]
    assert name_tokens(None) == []  # type: ignore[arg-type]


def test_the_raw_length_counts_internal_spaces_and_swallowed_leading_spaces() -> None:
    assert payer_and_raw_length(_cimb("PT  BALI JAYA")) == ("PT BALI JAYA", 13)
    assert payer_and_raw_length(_line("ANA DA SILV").replace("FR ", "FR   ")) == ("ANA DA SILV", 13)
    assert payer_and_raw_length(_line("ANA DA SILV")) == ("ANA DA SILV", 11)
    assert payer_and_raw_length("nothing here") == ("", 0)


@pytest.mark.parametrize(
    ("line", "client"),
    [
        (_line("CONTOH KLIEN"), "Contoh Klien"),
        (_line("Contoh-Klien"), "CONTOH KLIEN"),
        (_permata("PT SARI JAYA"), "Sari Jaya"),
        (_permata("SARI JAYA"), "PT Sari Jaya"),
        (_permata("PT AB CD TBK"), "PT Ab Cd"),
        (_line("BPK ANA SARI"), "Ana Sari"),
        (_line("HJ ANA SARI"), "Ana Sari"),
        (_line("JOHN A SMITH"), "John A Smith"),
        (_permata("PT AB SHOP 3"), "PT Ab Shop 3"),
        (_cimb("ANA DA SILVA"), "Ana Da Silva"),  # 12 characters, CIMB
        (_permata_atm("ANA DA SILVA"), "Ana Da Silva"),  # Permata ATM
        (_bifast("ANA DA SILVA"), "Ana Da Silva"),  # Permata BI-FAST
        (_mandiri("ANA DA SILVA"), "Ana Da Silva"),  # Bank Mandiri interbank
        ("PB DARI ANA DA SILVA PeB 11:04:03", "Ana Da Silva"),  # Permata, channel "PeB"
        ("PB DARI ANA DA SILVA NewPeB 11:04:03", "Ana Da Silva"),  # Permata, "NewPeB"
        (_cimb_noted("FR DEMOIDJA UN LUMO NIVARI", "ANA SARI"), "Ana Sari"),  # CIMB, after a note
    ],
)
def test_the_payer_that_is_the_clients_name_is_the_same_name(line, client) -> None:
    assert payer_line_names_client(line, client) is True


@pytest.mark.parametrize(
    ("line", "client"),
    [
        (_line("ANA SARI WIJ"), "Ana Sari"),  # an extra payer word
        (_line("ANA"), "Ana Sari"),  # a missing word
        (_line("SARI ANA"), "Ana Sari"),  # reordered
        (_line("ANA SAR"), "Ana Sari"),  # a cut last word
        (_permata("ANA SARI 1"), "Ana Sari 2"),  # digits differ
        (_permata("PT AB SHOP 3"), "PT Ab Shop 2"),  # a single digit differs
        (_permata("PT AB CD 1"), "PT Ab Cd"),  # an extra digit
        (_permata("CV SARI JAYA"), "PT Sari Jaya"),  # another legal form
        (_permata("UD SARI JAYA"), "PT Sari Jaya"),
        (_line("JOHN A SMITH"), "John B Smith"),  # another initial
        (_permata("PT AB GRP A"), "PT Ab Grp B"),
        (_line("D SILVA"), "Silva Contoh"),
        (_line("ANA BPK SARI"), "Ana Sari"),  # an honorific in the middle is a name token
        (_line("ANA"), "Ana"),  # a one-word client
        (_line("A B"), "A B"),  # initials only
        (_line("H ANA SARI"), "Ana Sari"),  # "h" may be an initial
        (_permata("AB CD CO LTD"), "Ab Cd Co Inc"),  # neither set holds the other
        (_permata("CV AB CD TBK"), "PT Ab Cd Tbk"),
        (_line("ANI SARI"), "Ana Sari"),  # a near name
        (_cimb("I MADE SUDARMA"), "I Made Sudarma"),  # 14: the bank may have cut it
        (_cimb("JOAO DA SILVA"), "Joao Da Silva"),  # 13: a cut on a word boundary
        (_cimb("PT  BALI JAYA"), "PT Bali Jaya"),  # 13 raw, 12 once the double space is joined
        (_line("ANA DA SILV").replace("FR ", "FR   "), "Ana Da Silv"),  # 11 + 2 swallowed spaces
        (_permata_atm("SARI PUTRI ANAS"), "Sari Putri Anas"),  # 15
        (_line("AGUS SETIAWAN PUTRA"), "Agus Setiawan Putra"),  # 19
        (_bifast("ANA DA SILVAS"), "Ana Da Silvas"),  # 13 on a shape with no fixed cut
        (_mandiri("AGUS SETIAWAN PUTRA WIDODO SARI"), "Agus Setiawan Putra Widodo Sari"),  # 31
        (_line("ANA SARI") + " X" * 150, "Ana Sari"),  # longer than the window read
        ("PB DARI ANA SARINew PeB 11:04:03", "Ana Sari"),  # glued to its channel: shown only
        ("PB DARI ANA SARIPermataME06:50:04", "Ana Sari"),  # glued
        ("PB DARI ANA SARI RENEW PeB 11:04:03", "Ana Sari Re"),  # ends in "new": shown only
        ("PB DARI ANA SARIPeB 11:04:03", "Ana Sari"),  # glued to a bare "PeB": no payer
        ("PB DARI ANA LINew PeB 10:00:00 FR DEMOIDJA UN LUMO NIVARI", "Lumo Nivari"),  # a note
        ("BFS FR DEMOIDJA UN LUMO NIVARI", "Lumo Nivari"),  # a note with no envelope
        *[(_cimb_noted(note, "ANA SARI"), "Lumo Nivari") for note in NOTE_FIELDS],  # a note
        *[(line, "Lumo Nivari") for line in BOTH_BANKS],
        ("TRANSFER 20261204CENAIDJA010O0000000001 BFS FR CENAIDJA UN LUMO NIVARI", "Lumo Nivari"),
        ("INCOMING NOTHING NAMED HERE", "Ana Sari"),  # no payer extracted
        ("", "Ana Sari"),
    ],
)
def test_any_other_payer_is_not_the_same_name(line, client) -> None:
    assert payer_line_names_client(line, client) is False
