"""Tests for the reconciliation matcher (pure logic, no DB).

Covers the panel-mandated behavior: exact match, PPh23-net detection, partial
and overpayment signals, fuzzy name boost, date-window gate, ranking, and the
critical "nothing plausible -> empty" contract (no phantom matches).

Also covers the pure Sheets-export row formatter (cashout_service.build_export_rows).
"""

from __future__ import annotations

from datetime import date
from itertools import permutations
from pathlib import Path

import pytest

from backend.services.accounting.cashout_service import (
    EXPORT_HEADERS,
    SYSTEM_NOTES,
    build_export_rows,
)
from backend.services.accounting.lights import classify_transfer
from backend.services.accounting.matcher import (
    OpenInvoice,
    _amount_signals,
    rank_candidates,
)


def _inv(invoice_id: int, amount: int, name: str, gen: date | None = None, pph: int = 0) -> OpenInvoice:
    return OpenInvoice(
        invoice_id=invoice_id,
        practice_id=invoice_id * 10,
        client_name=name,
        amount_idr=amount,
        generated_at=gen,
        pph_expected_idr=pph,
    )


class TestExactMatch:
    def test_exact_amount_is_top_candidate(self) -> None:
        invs = [_inv(1, 4_000_000, "Pugu Bishibekova"), _inv(2, 9_000_000, "John Smith")]
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="PUGU B",
            open_invoices=invs,
        )
        assert out
        assert out[0].invoice_id == 1
        assert "exact amount match" in out[0].reasons[0]
        assert out[0].confidence >= 0.7

    def test_within_tolerance_still_exact(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=4_000_500,  # 500 IDR noise
            transfer_date=date(2026, 6, 25),
            payer_memo="",
            open_invoices=[_inv(1, 4_000_000, "X")],
        )
        assert out and "exact amount match" in out[0].reasons[0]


class TestPPh23:
    def test_net_of_pph23_detected(self) -> None:
        # gross 10M, B2B withholds 2% -> transfer 9.8M
        out = rank_candidates(
            transfer_amount_idr=9_800_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="PT KLIEN",
            open_invoices=[_inv(1, 10_000_000, "PT Klien")],
        )
        assert out
        assert out[0].likely_withheld is True
        assert any("PPh23" in r for r in out[0].reasons)


class TestPartialAndOverpay:
    def test_partial_payment_low_confidence(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=5_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="",
            open_invoices=[_inv(1, 12_500_000, "X")],
        )
        assert out and out[0].confidence < 0.5
        assert any("partial" in r for r in out[0].reasons)

    def test_overpayment_flagged(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=20_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="",
            open_invoices=[_inv(1, 5_000_000, "X")],
        )
        assert out and any("exceeds" in r for r in out[0].reasons)


class TestNameBoost:
    def test_name_match_boosts_confidence(self) -> None:
        # two invoices, same exact amount; payer name should break the tie
        invs = [_inv(1, 4_000_000, "Marina Pinyaylova"), _inv(2, 4_000_000, "Bajem Bebafab")]
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="MARINA PINYAYLOVA",
            open_invoices=invs,
        )
        assert out[0].invoice_id == 1
        assert out[0].confidence > out[1].confidence


class TestDateWindow:
    def test_outside_window_penalized(self) -> None:
        old = _inv(1, 4_000_000, "X", gen=date(2026, 1, 1))
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),  # ~175 days later
            payer_memo="",
            open_invoices=[old],
        )
        assert out and any("date window" in r for r in out[0].reasons)
        assert out[0].confidence < 0.7  # halved from exact 0.7


class TestNoPhantom:
    def test_tiny_transfer_below_partial_floor_no_candidate(self) -> None:
        # 50k vs 3M = 1.6% < 10% MIN_PARTIAL_FRACTION -> noise, not surfaced.
        out = rank_candidates(
            transfer_amount_idr=50_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="ZZZ",
            open_invoices=[_inv(1, 3_000_000, "X")],
        )
        assert out == []

    def test_meaningful_partial_is_candidate(self) -> None:
        # 50% deposit IS a plausible installment -> surfaced, low confidence.
        out = rank_candidates(
            transfer_amount_idr=1_500_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="X",
            open_invoices=[_inv(1, 3_000_000, "X")],
        )
        assert out and any("partial" in r for r in out[0].reasons)

    def test_empty_invoices_empty_result(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="X",
            open_invoices=[],
        )
        assert out == []


class TestZeroAmountGuard:
    """D6: a zero/non-positive transfer or zero-amount invoice must NEVER
    phantom-match as 'exact' (0 == 0 within tolerance would otherwise score 0.7)."""

    def test_zero_transfer_no_candidate(self) -> None:
        # A 0 IDR "transfer" against a real invoice is not a payment.
        out = rank_candidates(
            transfer_amount_idr=0,
            transfer_date=date(2026, 6, 25),
            payer_memo="X",
            open_invoices=[_inv(1, 4_000_000, "X")],
        )
        assert out == []

    def test_zero_amount_invoice_no_phantom_exact(self) -> None:
        # The dangerous case: transfer 0 against a 0-amount invoice would match
        # "exact" (abs(0) <= tolerance) without the guard. Must stay empty.
        out = rank_candidates(
            transfer_amount_idr=0,
            transfer_date=date(2026, 6, 25),
            payer_memo="X",
            open_invoices=[_inv(1, 0, "X")],
        )
        assert out == []

    def test_negative_transfer_no_candidate(self) -> None:
        # A debit (money out) should never be offered as an invoice payment.
        out = rank_candidates(
            transfer_amount_idr=-4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="X",
            open_invoices=[_inv(1, 4_000_000, "X")],
        )
        assert out == []

    def test_zero_amount_invoice_ignored_real_transfer_other_matches(self) -> None:
        # A 0-amount junk invoice is skipped, but a real invoice still matches.
        invs = [_inv(1, 0, "Junk Row"), _inv(2, 4_000_000, "Real Client")]
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="REAL CLIENT",
            open_invoices=invs,
        )
        assert out and out[0].invoice_id == 2
        assert all(c.invoice_id != 1 for c in out)


class TestExportRows:
    """build_export_rows — pure formatter for the Google Sheets P3 export."""

    def test_header_first_then_one_row_per_entry(self) -> None:
        rows = [
            {
                "movement_date": "2026-06-25",
                "week_label": "2026-W26",
                "client_name": "Pugu B",
                "category": "KITAS",
                "pnbp_idr": 1_000_000,
                "urgent_idr": 0,
                "rptka_imta_idr": 0,
                "margin_idr": 3_000_000,
                "final_price_idr": 4_000_000,
                "description": "ref CIMB-1",
            }
        ]
        out = build_export_rows(rows)
        assert out[0] == EXPORT_HEADERS
        assert len(out) == 2
        # NAME / PROCESS / MARGIN / FINAL PRICE land in the right columns
        assert out[1][2] == "Pugu B"
        assert out[1][3] == "KITAS"
        assert out[1][7] == "3000000"  # margin, plain int (USER_ENTERED stays numeric)
        assert out[1][8] == "4000000"  # final price

    def test_empty_input_is_header_only(self) -> None:
        out = build_export_rows([])
        assert out == [EXPORT_HEADERS]

    def test_header_and_an_ordinary_row_are_pinned_exactly(self) -> None:
        # Asya's sheet today: same header, same column order, same values.
        row = {
            "movement_date": "2026-06-25",
            "week_label": "2026-W26",
            "client_name": "Placeholder Client B",
            "category": "KITAS",
            "pnbp_idr": 1_000_000,
            "urgent_idr": 200_000,
            "rptka_imta_idr": 300_000,
            "margin_idr": 3_000_000,
            "final_price_idr": 4_500_000,
            "description": "ref CIMB-1",
        }
        out = build_export_rows([row])
        assert out[0] == [
            "DATE", "WEEK", "NAME", "PROCESS", "PNBP", "URGENT",
            "RPTKA-IMTA", "MARGIN", "FINAL PRICE", "NOTE",
        ]  # fmt: skip
        assert out[1] == [
            "2026-06-25", "2026-W26", "Placeholder Client B", "KITAS", "1000000", "200000",
            "300000", "3000000", "4500000", "ref CIMB-1",
        ]  # fmt: skip

    @pytest.mark.parametrize("trigger", ["=", "+", "-", "@", "\t", "\r"])
    @pytest.mark.parametrize("field", ["client_name", "category", "description"])
    def test_a_text_cell_starting_with_a_formula_character_is_quoted(
        self, trigger: str, field: str
    ) -> None:
        value = f"{trigger}SUM(A1)"
        out = build_export_rows([{field: value}])
        col = {"client_name": 2, "category": 3, "description": 9}[field]
        assert out[1][col] == "'" + value

    def test_a_counterparty_fallback_name_is_quoted_too(self) -> None:
        out = build_export_rows([{"counterparty": "=cmd|' /C calc'!A0"}])
        assert out[1][2] == "'=cmd|' /C calc'!A0"

    def test_date_and_week_text_are_quoted_when_they_start_with_a_trigger(self) -> None:
        out = build_export_rows([{"movement_date": "=1+1", "week_label": "-W1"}])
        assert out[1][0] == "'=1+1"
        assert out[1][1] == "'-W1"

    def test_a_negative_amount_stays_a_plain_unquoted_number(self) -> None:
        out = build_export_rows([{"margin_idr": -5000, "pnbp_idr": -1, "amount_idr": -7}])
        assert out[1][7] == "-5000"
        assert out[1][4] == "-1"
        assert out[1][8] == "-7"

    def test_ordinary_text_is_not_quoted(self) -> None:
        out = build_export_rows([{"client_name": "Anna-Maria Lee", "description": "ref a=b @home"}])
        assert out[1][2] == "Anna-Maria Lee"
        assert out[1][9] == "ref a=b @home"

    def test_falls_back_final_price_to_amount_and_counterparty(self) -> None:
        # final_price_idr 0 -> use amount_idr; no client_name -> counterparty.
        rows = [
            {
                "amount_idr": 2_500_000,
                "final_price_idr": 0,
                "counterparty": "Vendor X",
                "type": "expense",
            }
        ]
        out = build_export_rows(rows)
        assert out[1][2] == "Vendor X"  # counterparty fallback
        assert out[1][3] == "Expense"  # the type in words when there is nothing else
        assert out[1][8] == "2500000"  # amount_idr fallback for final price

    def test_all_cells_are_strings(self) -> None:
        rows = [{"movement_date": "2026-06-25", "pnbp_idr": 5, "amount_idr": 5}]
        out = build_export_rows(rows)
        assert all(isinstance(cell, str) for row in out for cell in row)

    def test_note_column_keeps_the_accountants_note(self) -> None:
        out = build_export_rows([{"description": "ref CIMB-1"}])
        assert out[0][9] == "NOTE"
        assert out[1][9] == "ref CIMB-1"

    def test_note_column_leaves_out_migration_374s_system_note(self) -> None:
        rows = [
            {
                "description": "older link, added to the cash-out by migration 374",
                "amount_idr": 5_000_000,
            }
        ]
        out = build_export_rows(rows)
        assert out[1][9] == ""
        assert out[1][8] == "5000000"  # the row itself is still exported

    def test_a_note_that_only_contains_the_system_note_is_kept(self) -> None:
        note = "older link, added to the cash-out by migration 374; checked by hand"
        out = build_export_rows([{"description": note}])
        assert out[1][9] == note

    def test_process_is_the_service_of_the_linked_case(self) -> None:
        # A linked invoice payment has no category: the export wrote "invoice_payment".
        rows = [{"type": "invoice_payment", "category": None, "service_name": "KITAS Investor"}]
        out = build_export_rows(rows)
        assert out[0][3] == "PROCESS"
        assert out[1][3] == "KITAS Investor"

    def test_process_category_comes_before_the_service(self) -> None:
        rows = [
            {
                "type": "cashout_worksheet",
                "category": "D12 1 Year",
                "service_name": "KITAS Investor",
            }
        ]
        assert build_export_rows(rows)[1][3] == "D12 1 Year"

    def test_process_says_the_type_in_words_never_the_stored_type(self) -> None:
        rows = [
            {"type": "invoice_payment"},
            {"type": "tax_payment", "category": "", "service_name": ""},
            {"type": "cashout_worksheet"},
        ]
        cells = [row[3] for row in build_export_rows(rows)[1:]]
        assert cells == ["Invoice payment", "Tax payment", "Worksheet"]

    def test_process_is_empty_when_the_row_has_nothing_to_say(self) -> None:
        assert build_export_rows([{"amount_idr": 5}])[1][3] == ""

    def test_system_note_is_the_text_migration_374_stores(self) -> None:
        # Byte for byte, or the export would write the stored note again.
        sql = (
            Path(__file__).resolve().parents[2]
            / "db"
            / "migrations_v2"
            / "374_link_cashout_backfill.sql"
        ).read_text()
        assert SYSTEM_NOTES
        for note in SYSTEM_NOTES:
            assert f"'{note}'" in sql


class TestEqualConfidenceClosestAmountFirst:
    """Equal confidence ranks the closest amount first (2026-11-21: one large undated invoice
    headed the partial-payment list of every smaller transfer)."""

    def test_partial_candidates_closest_amount_first(self) -> None:
        invs = [
            _inv(1, 15_000_000, "Contoh Satu"),  # undated, large: escapes the date gate
            _inv(2, 3_500_000, "Contoh Dua", date(2026, 11, 1)),
            _inv(3, 5_000_000, "Contoh Tiga", date(2026, 11, 2)),
        ]
        out = rank_candidates(
            transfer_amount_idr=3_400_000,
            transfer_date=date(2026, 11, 19),
            payer_memo="20261204CENAIDJA010O0000000001 BFS FR CENAIDJA UN SESEORANG LAIN",
            open_invoices=invs,
        )
        assert [(c.invoice_id, c.confidence, c.amount_relation) for c in out] == [
            (2, 0.2, "partial"),
            (3, 0.2, "partial"),
            (1, 0.2, "partial"),
        ]

    def test_confidence_still_comes_first(self) -> None:
        invs = [
            _inv(1, 3_450_000, "Contoh Satu", date(2026, 11, 1)),  # closest, partial
            _inv(2, 3_400_000, "Contoh Dua", date(2026, 11, 1)),  # exact
            _inv(3, 2_000_000, "Contoh Tiga", date(2026, 11, 1)),  # over
        ]
        out = rank_candidates(
            transfer_amount_idr=3_400_000,
            transfer_date=date(2026, 11, 19),
            payer_memo="20261204CENAIDJA010O0000000001 BFS FR CENAIDJA UN SESEORANG LAIN",
            open_invoices=invs,
        )
        assert [c.invoice_id for c in out] == [2, 1, 3]

    def test_overpayments_closest_first(self) -> None:
        invs = [
            _inv(1, 1_000_000, "Contoh Satu", date(2026, 11, 1)),
            _inv(2, 9_000_000, "Contoh Dua", date(2026, 11, 1)),
            _inv(3, 5_000_000, "Contoh Tiga", date(2026, 11, 1)),
        ]
        out = rank_candidates(
            transfer_amount_idr=10_000_000,
            transfer_date=date(2026, 11, 19),
            payer_memo="",
            open_invoices=invs,
        )
        assert [c.invoice_id for c in out] == [2, 3, 1]


class TestSameAmountNearestDateFirst:
    """Invoices nothing else tells apart come nearest invoice date first (owner, 2026-12-28)."""

    DAY = date(2026, 12, 22)

    def _ids(self, invs: list[OpenInvoice], **over) -> list[int]:
        given = {
            "transfer_amount_idr": 7_500_000,
            "transfer_date": self.DAY,
            "payer_memo": "",
            "open_invoices": invs,
        }
        return [c.invoice_id for c in rank_candidates(**{**given, **over})]

    def test_before_and_after_count_the_same_and_no_date_is_last(self) -> None:
        invs = [
            _inv(1, 7_500_000, "Contoh Satu"),
            _inv(2, 7_500_000, "Contoh Dua", date(2026, 11, 12)),
            _inv(3, 7_500_000, "Contoh Tiga", date(2026, 12, 26)),
            _inv(4, 7_500_000, "Contoh Empat", date(2026, 12, 19)),
        ]
        assert self._ids(invs) == [4, 3, 2, 1]

    def test_the_order_never_depends_on_how_the_rows_arrived(self) -> None:
        invs = [
            _inv(8, 7_500_000, "Contoh Satu", date(2026, 12, 20)),
            _inv(5, 7_500_000, "Contoh Dua", date(2026, 12, 24)),  # two days too: lowest id first
            _inv(9, 7_500_000, "Contoh Tiga"),
            _inv(6, 7_500_000, "Contoh Empat"),
        ]
        for rows in permutations(invs):
            assert self._ids(list(rows)) == [5, 8, 6, 9]

    def test_no_date_comes_after_any_date(self) -> None:
        invs = [
            _inv(1, 7_500_000, "Contoh Satu"),
            _inv(2, 7_500_000, "Contoh Dua", date(9999, 12, 31)),
        ]
        assert self._ids(invs, transfer_amount_idr=100, manual_search=True) == [2, 1]

    def test_the_list_is_cut_after_the_nearest(self) -> None:
        invs = [_inv(i, 7_500_000, "Contoh", date(2026, 12, 22 - i)) for i in range(20, 0, -1)]
        assert self._ids(invs, limit=3) == [1, 2, 3]

    def test_who_paid_and_the_amount_still_come_before_the_date(self) -> None:
        invs = [
            _inv(1, 7_600_000, "Contoh Satu", self.DAY),  # nearest date, amount in the FX band
            _inv(2, 7_500_000, "Contoh Dua", date(2026, 12, 21)),
            _inv(3, 7_500_000, "Budi Pengirim", date(2026, 11, 2)),  # far, but the payer
        ]
        assert self._ids(invs, payer_memo="BUDI PENGIRIM") == [3, 2, 1]


def _paid_inv(amount: int, paid: int, pph: int = 0) -> OpenInvoice:
    return OpenInvoice(
        invoice_id=1,
        practice_id=10,
        client_name="Contoh Klien",
        amount_idr=amount,
        pph_expected_idr=pph,
        paid_idr=paid,
    )


class TestInstalmentAgainstWhatIsStillOwed:
    """10M invoice, 6M already received: a transfer is judged against the 4M still owed."""

    def test_the_remaining_balance_is_exact(self) -> None:
        _, reasons, delta, withheld, relation = _amount_signals(4_000_000, _paid_inv(10_000_000, 6_000_000))
        assert (relation, delta, withheld) == ("exact", 0, False)
        assert reasons == ["exact remaining balance (Rp 6,000,000 already paid)"]

    def test_less_than_the_balance_is_partial_with_delta_against_the_balance(self) -> None:
        _, _, delta, _, relation = _amount_signals(3_000_000, _paid_inv(10_000_000, 6_000_000))
        assert (relation, delta) == ("partial", -1_000_000)

    def test_more_than_the_balance_is_over(self) -> None:
        _, _, delta, _, relation = _amount_signals(5_000_000, _paid_inv(10_000_000, 6_000_000))
        assert (relation, delta) == ("over", 1_000_000)

    def test_the_old_whole_invoice_amount_is_no_longer_exact(self) -> None:
        _, _, _, _, relation = _amount_signals(10_000_000, _paid_inv(10_000_000, 6_000_000))
        assert relation == "over"

    def test_the_net_of_pph_branch_is_off_once_something_is_paid(self) -> None:
        # 9.8M = 10M - 2% would be "net" on an unpaid invoice; with 1M paid it is just an over-payment
        _, _, _, withheld, relation = _amount_signals(9_800_000, _paid_inv(10_000_000, 1_000_000))
        assert (relation, withheld) == ("over", False)
        _, _, _, withheld, relation = _amount_signals(9_800_000, _paid_inv(10_000_000, 0))
        assert (relation, withheld) == ("net", True)

    def test_a_part_paid_invoice_owes_its_balance_net_of_the_recorded_pph(self) -> None:
        # 10M, PPh 200k, 5M paid: the final instalment is 4.8M, as the cash list reckons it
        inv = _paid_inv(10_000_000, 5_000_000, pph=200_000)
        _, reasons, delta, withheld, relation = _amount_signals(4_800_000, inv)
        assert (relation, delta, withheld) == ("exact", 0, False)
        assert reasons == ["exact remaining balance (Rp 5,000,000 already paid, PPh Rp 200,000 withheld)"]

    @pytest.mark.parametrize(("paid", "offered"), [(9_700_000, [100_000]), (9_800_000, []), (9_900_000, [])])
    def test_a_manual_search_offers_only_what_is_still_owed_net_of_the_pph(self, paid, offered) -> None:
        out = rank_candidates(
            transfer_amount_idr=3_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="",
            open_invoices=[_paid_inv(10_000_000, paid, pph=200_000)],
            manual_search=True,
        )
        assert [c.balance_idr for c in out] == offered

    def test_the_old_gross_balance_is_over_by_the_pph(self) -> None:
        _, _, delta, _, relation = _amount_signals(5_000_000, _paid_inv(10_000_000, 5_000_000, pph=200_000))
        assert (relation, delta) == ("over", 200_000)

    def test_the_candidate_and_the_light_read_the_net_balance(self) -> None:
        inv = _paid_inv(10_000_000, 5_000_000, pph=200_000)
        out = rank_candidates(
            transfer_amount_idr=4_800_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="CONTOH KLIEN",
            open_invoices=[inv],
        )
        assert (out[0].balance_idr, out[0].amount_relation) == (4_800_000, "exact")
        result = classify_transfer(
            transfer_amount_idr=4_800_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="CONTOH KLIEN",
            open_invoices=[inv],
            recorded_invoices=[],
        )
        assert result.light == "green"

    def test_an_unpaid_invoice_with_a_recorded_pph_keeps_the_whole_amount_and_the_net_rule(self) -> None:
        inv = _paid_inv(10_000_000, 0, pph=200_000)
        assert _amount_signals(10_000_000, inv)[4] == "exact"
        _, reasons, _, withheld, relation = _amount_signals(9_800_000, inv)
        assert (relation, withheld) == ("net", True)
        out = rank_candidates(
            transfer_amount_idr=9_800_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="CONTOH KLIEN",
            open_invoices=[inv],
        )
        assert out[0].balance_idr == 10_000_000

    @pytest.mark.parametrize("pph", [0, None])
    def test_part_paid_without_a_pph_is_unchanged(self, pph) -> None:
        inv = _paid_inv(10_000_000, 6_000_000, pph=pph)
        _, reasons, delta, _, relation = _amount_signals(4_000_000, inv)
        assert (relation, delta) == ("exact", 0)
        assert reasons == ["exact remaining balance (Rp 6,000,000 already paid)"]

    def test_a_pph_that_leaves_nothing_to_pay_never_matches(self) -> None:
        score, _, _, _, relation = _amount_signals(500_000, _paid_inv(10_000_000, 9_700_000, pph=300_000))
        assert (score, relation) == (0.0, "none")

    def test_the_overpayment_band_keeps_working_against_the_net_balance(self) -> None:
        _, _, delta, _, relation = _amount_signals(5_500_000, _paid_inv(10_000_000, 5_000_000, pph=200_000))
        assert (relation, delta) == ("over", 700_000)

    @pytest.mark.parametrize("paid", [10_000_000, 12_000_000])
    def test_nothing_left_to_pay_never_matches(self, paid: int) -> None:
        score, _, _, _, relation = _amount_signals(4_000_000, _paid_inv(10_000_000, paid))
        assert (score, relation) == (0.0, "none")

    def test_paid_zero_keeps_every_relation(self) -> None:
        inv = _paid_inv(10_000_000, 0)
        for transfer, relation in [
            (10_000_000, "exact"),
            (9_800_000, "net"),
            (6_000_000, "partial"),
            (10_500_000, "over"),
            (500_000, "none"),
        ]:
            assert _amount_signals(transfer, inv)[4] == relation
        assert _amount_signals(10_000_000, inv)[1] == ["exact amount match"]

    def test_the_candidate_carries_paid_and_balance(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=4_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="CONTOH KLIEN",
            open_invoices=[_paid_inv(10_000_000, 6_000_000)],
        )
        assert (out[0].paid_idr, out[0].balance_idr, out[0].amount_relation) == (6_000_000, 4_000_000, "exact")
        assert out[0].invoice_amount_idr == 10_000_000
        assert out[0].amount_delta_idr == 0

    def test_an_unpaid_candidate_balance_is_the_whole_invoice(self) -> None:
        out = rank_candidates(
            transfer_amount_idr=10_000_000,
            transfer_date=date(2026, 6, 25),
            payer_memo="CONTOH KLIEN",
            open_invoices=[_paid_inv(10_000_000, 0)],
        )
        assert (out[0].paid_idr, out[0].balance_idr) == (0, 10_000_000)
