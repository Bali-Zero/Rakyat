"""Prior payer evidence in the matcher and lights, using invented bank lines."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from backend.services.accounting.lights import GREEN, YELLOW, classify_transfer
from backend.services.accounting.matcher import OpenInvoice, rank_candidates
from backend.services.accounting.payer_memory import build_payer_memory

DAY = date(2026, 6, 25)
MEMO = "TRF DARI PT Example Base BANK DEMO ATM"
MEMORY = {"pt example base": frozenset({17})}
REASON = "payer paid for this client before"
INVOICE = OpenInvoice(1, 11, "Contoh Klien", 4_000_000)
OTHER = replace(INVOICE, invoice_id=2, practice_id=12, client_name="Fiktif Dua")


def _transfer(memo=MEMO):
    return {"transfer_amount_idr": INVOICE.amount_idr, "transfer_date": DAY, "payer_memo": memo}


def test_history_groups_distinct_clients_by_the_extracted_payer():
    rows = [
        (MEMO, 17),
        ("PB DARI pt   EXAMPLE base New PeB 11:04:03", 17),
        ("TRF DARI PT EXAMPLE BASE BANK DEMO ATM", 18),
        ("TRF DARI PT Sample Orchard BANK DEMO ATM", 17),
        ("", 19),
        ("unstructured description", 19),
    ]
    memory = build_payer_memory(rows)
    assert memory == {"pt example base": frozenset({17, 18}), "pt sample orchard": frozenset({17})}
    assert all(isinstance(clients, frozenset) for clients in memory.values())


def test_unique_memory_strengthens_only_that_clients_invoice():
    invoices = [replace(OTHER, client_id=18), replace(INVOICE, client_id=17)]
    transfer = _transfer("TRF DARI pt   EXAMPLE  BASE BANK DEMO ATM")
    baseline = rank_candidates(**transfer, open_invoices=invoices)
    supported, weak = rank_candidates(**transfer, open_invoices=invoices, payer_memory=MEMORY)
    assert (supported.invoice_id, supported.name_score, supported.confidence) == (1, 100, 0.95)
    assert supported.reasons == ["exact amount match", REASON]
    assert weak == next(candidate for candidate in baseline if candidate.invoice_id == 2)
    light = classify_transfer(
        **transfer, open_invoices=invoices, recorded_invoices=[], payer_memory=MEMORY
    )
    assert (light.light, light.open_candidates, light.open_strong, light.suggestion) == (
        GREEN,
        2,
        1,
        supported,
    )


@pytest.mark.parametrize(
    ("memo", "memory"),
    [
        (MEMO, {"pt example base": frozenset({17, 18})}),
        (MEMO, {"another payer": frozenset({17})}),
        ("unstructured description", {"": frozenset({17})}),
        ("", {"": frozenset({17})}),
    ],
)
def test_ambiguous_absent_or_empty_payer_preserves_every_candidate(memo, memory):
    args = {**_transfer(memo), "open_invoices": [replace(INVOICE, client_id=17), OTHER]}
    assert rank_candidates(**args, payer_memory=memory) == rank_candidates(**args)


@pytest.mark.parametrize(
    ("number", "company", "reason"),
    [
        ("INV-202606-00001", "PT Example Base", "invoice number in bank memo"),
        (None, "PT Example Base", "payer matches the company on the invoice"),
    ],
)
def test_number_and_company_evidence_take_precedence(number, company, reason):
    inv = replace(INVOICE, client_id=17, invoice_number=number, bill_to_company=company)
    args = {**_transfer(MEMO + " INV-202606-00001"), "open_invoices": [inv]}
    (candidate,) = rank_candidates(**args, payer_memory=MEMORY)
    assert candidate.reasons == ["exact amount match", reason]
    assert candidate == rank_candidates(**args)[0]


def test_another_clients_matching_name_still_requires_a_choice():
    invoices = [
        replace(INVOICE, client_id=17),
        replace(OTHER, client_id=18, client_name="PT Example Base"),
    ]
    light = classify_transfer(
        **_transfer(), open_invoices=invoices, recorded_invoices=[], payer_memory=MEMORY
    )
    assert (light.light, light.open_strong, light.suggestion) == (YELLOW, 2, None)


def test_memory_respects_the_date_window_and_the_amount_gate():
    old = replace(INVOICE, client_id=17, generated_at=DAY - timedelta(days=61))
    too_large = replace(INVOICE, client_id=17, amount_idr=100_000_000)
    args = {**_transfer(), "open_invoices": [old, too_large], "payer_memory": MEMORY}
    (candidate,) = rank_candidates(**args)
    assert candidate.name_score == 100 and candidate.confidence == 0.475
    assert not candidate.in_window
    light = classify_transfer(**args, recorded_invoices=[])
    assert (light.light, light.open_candidates, light.open_strong) == (YELLOW, 1, 0)


def test_a_strong_recorded_invoice_still_prevents_green():
    light = classify_transfer(
        **_transfer(),
        open_invoices=[replace(INVOICE, client_id=17)],
        recorded_invoices=[replace(OTHER, client_id=17)],
        payer_memory=MEMORY,
    )
    assert (light.light, light.open_strong, light.recorded_strong) == (YELLOW, 1, 1)
