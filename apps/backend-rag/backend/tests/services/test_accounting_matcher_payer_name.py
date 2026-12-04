"""Payer-name extraction and invoice-number evidence in the reconciliation matcher (synthetic data)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from rapidfuzz import fuzz

from backend.services.accounting.lights import GREEN, YELLOW, classify_transfer
from backend.services.accounting.matcher import (
    NAME_HINT_FLOOR,
    OpenInvoice,
    _name_score,
    extract_payer_name,
    name_tokens,
    payer_and_raw_length,
    payer_line_names_client,
    rank_candidates,
)

CIMB = "20261104BBBAIDJA010O0290704618 BFS        FR BBBAIDJA UN MARIO ROSSINELL"
ATM = "ATM Prima TRF FR MARIO ROSSINELLI 9999999999979803 BANK PERMATA TRANSFER RINTIS"
SKN = "INCOMING SKN NISPIDJA/AP. 1/MARIO ROSSINELLI K036404079240 /PURP/IVPT///ROC/x"
SWIFT = "INCOMING SWIFT 2026111300218668 MARIO ROSSINELLI /ROC/ref/URI/x"
GATEWAY = "20261102SAHMIDJA010O0223071847 INV-202611-01382 BFS FR SAHMIDJA UN INV-202611-013"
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


@pytest.mark.parametrize(
    "line, expected",
    [
        (CIMB, "MARIO ROSSINELL"),
        (ATM, "MARIO ROSSINELLI"),
        (SKN, "MARIO ROSSINELLI"),
        (SWIFT, "MARIO ROSSINELLI"),
        ("AtmBersama TRF FR 9999999999999999 BRI", ""),
        ("API TRF FR 803777000900 API_TXN ref", ""),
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
    ],
)
def test_extract_payer_name_per_bank_line_shape(line: str, expected: str) -> None:
    assert extract_payer_name(line) == expected


def test_a_bank_code_inside_a_note_or_another_shape_is_not_a_bank_mandiri_payer() -> None:
    # The sender's note of a same-bank transfer can itself look like the interbank shape.
    noted = "CENAIDJA/AL LI 123456 MCM InhouseTrf DARI EXAMPLE BASE GROUP Transfer Fee CENAIDJA/AL LI 123456"
    assert extract_payer_name(noted) == ""
    # ... or repeat the bank's own same-bank wording: no payer is read from a free note.
    quoting = "MCM InhouseTrf DARI AL LI Transfer Fee " + MANDIRI_INHOUSE
    assert extract_payer_name(quoting) == ""
    assert extract_payer_name(MANDIRI + " MCM InhouseTrf DARI AL LI Transfer Fee") == "MARIO ROSSINELLI"
    # Another bank's line that carries "<bank code>/" keeps giving no name.
    assert extract_payer_name("INCOMING SKN NISPIDJA/AP. 123456/INV-202611-01382 K036404079240 x") == ""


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
    line = "20261104BBBAIDJA010O0290704618 BFS FR BBBAIDJA UN ANNA DI ROSSET"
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
    line = "20261028SAHMIDJA010O0222355481 BFS FR SAHMIDJA UN Paolo Brambila"
    assert _name_score(line, "Paolo Brambilla") >= NAME_HINT_FLOOR


def test_a_two_word_payer_against_a_one_word_client_stays_below_the_floor() -> None:
    line = "20261109BBBAIDJA010O0290704618 BFS FR BBBAIDJA UN GIULIANA BERTOL"
    assert _name_score(line, "Giuliana") < NAME_HINT_FLOOR


def test_a_line_without_a_name_keeps_the_whole_line_score() -> None:
    line = "AtmBersama TRF FR 9999999999999999 BRI Mario Rossinelli"
    old = float(fuzz.token_set_ratio(line.lower(), "mario rossinelli"))
    assert old >= NAME_HINT_FLOOR
    assert _name_score(line, "Mario Rossinelli") == old


def test_invoice_number_exact_makes_the_only_candidate_green() -> None:
    res = _classify(GATEWAY, _inv(1, "Unrelated Client", number="INV-202611-01382"))
    assert res.light == GREEN
    assert REASON in res.suggestion.reasons


def test_a_truncated_invoice_number_matches_nothing() -> None:
    inv = _inv(1, "Unrelated Client", number="INV-202611-01382")
    memo = "20261102SAHMIDJA010O0223071847 BFS FR SAHMIDJA UN INV-202611-013"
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
    return f"TRF FR {name} 12345678901"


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
        ("INCOMING NOTHING NAMED HERE", "Ana Sari"),  # no payer extracted
        ("", "Ana Sari"),
    ],
)
def test_any_other_payer_is_not_the_same_name(line, client) -> None:
    assert payer_line_names_client(line, client) is False
