"""Prior payer evidence in the matcher and lights, using invented bank lines."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from backend.services.accounting.lights import GREEN, RECORDED, YELLOW, classify_transfer
from backend.services.accounting.matcher import (
    PAYER_LINE_CHARS,
    OpenInvoice,
    payer_memory_key,
    rank_candidates,
)
from backend.services.accounting.payer_memory import build_payer_memory
from backend.tests.cpu_time import least_cpu_seconds

DAY = date(2026, 6, 25)
MEMO = "TRF DARI PT Example Base BANK DEMO ATM"
MEMORY = {"pt example base": 17}
REASON = "payer paid for this client before"
INVOICE = OpenInvoice(1, 11, "Contoh Klien", 4_000_000)
OTHER = replace(INVOICE, invoice_id=2, practice_id=12, client_name="Fiktif Dua")


def _transfer(memo=MEMO):
    return {"transfer_amount_idr": INVOICE.amount_idr, "transfer_date": DAY, "payer_memo": memo}


@pytest.mark.parametrize(
    ("slot", "key"),
    [
        ("INV-202611-900", ""),
        ("inv-2 Example Base", ""),
        ("INV 2 Example Base", ""),
        ("Inv2 Example Base", ""),
        ("PY80000001 261", ""),
        ("Example 4512 Base", ""),
        ("Lumo", ""),
        ("CASH", ""),
        ("PT", ""),
        ("CV Base", ""),
        ("Lumo  Nivari", "lumo nivari"),
        ("PT Example Base", "pt example base"),
    ],
)
def test_memory_key_requires_a_name(slot, key):
    assert payer_memory_key(f"20261204CENAIDJA010O0000000001 BFS FR DEMOIDJA UN {slot}") == key


def test_memory_key_bounds_bank_pattern_work():
    line = "ATM Prima TRF FR Lumo" + " " * 60_000 + "Nivari 99999999"

    def read() -> None:
        assert payer_memory_key(line) == ""

    assert least_cpu_seconds(read) < 1.0
    assert payer_memory_key(" " * PAYER_LINE_CHARS + MEMO) == ""


def test_history_requires_distinct_transfers_and_a_single_client():
    first = (41, MEMO, 17)
    second = (42, "PB DARI pt   EXAMPLE base New PeB 11:04:03", 17)
    assert build_payer_memory([first]) == {}
    assert build_payer_memory([first, first]) == {}
    assert build_payer_memory([first, second]) == MEMORY
    assert build_payer_memory([first, second, (43, MEMO, 18)]) == {}


def test_a_guessed_permata_name_neither_builds_nor_borrows_payer_history():
    ours = [(51, "PB DARI ANA RE New PeB 10:00:00", 17), (52, "PB DARI ANA RE PeB 11:00:00", 17)]
    memory = build_payer_memory(ours)
    assert memory == {"ana re": 17}
    # "ANA RENEW" before "PeB" reads the same as "ANA RE" glued to "New PeB": neither has a key.
    guessed = ["PB DARI ANA RENEW PeB 10:00:00", "PB DARI ANA RENew PeB 10:00:00"]
    for line in guessed:
        assert payer_memory_key(line) == ""
        args = {**_transfer(line), "open_invoices": [replace(INVOICE, client_id=17)]}
        assert rank_candidates(**args, payer_memory=memory) == rank_candidates(**args)
        light = classify_transfer(**args, recorded_invoices=[], payer_memory=memory)
        assert (light.open_strong, light.suggestion) == (0, None)
    others = [(53 + i, line, 18) for i, line in enumerate(guessed)]
    assert build_payer_memory([*ours, *others]) == memory


def test_unique_memory_strengthens_only_that_clients_invoice():
    invoices = [replace(OTHER, client_id=18), replace(INVOICE, client_id=17)]
    transfer = _transfer("TRF DARI pt   EXAMPLE  BASE BANK DEMO ATM")
    baseline = rank_candidates(**transfer, open_invoices=invoices)
    supported, weak = rank_candidates(**transfer, open_invoices=invoices, payer_memory=MEMORY)
    assert (supported.invoice_id, supported.name_score, supported.confidence) == (1, 95, 0.938)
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
        (MEMO, {}),
        (MEMO, {"another payer": 17}),
        ("unstructured description", {"": 17}),
        ("", {"": 17}),
        (" " * PAYER_LINE_CHARS + MEMO, MEMORY),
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


def test_another_clients_full_name_ranks_first_and_both_candidates_are_strong():
    transfer = _transfer("20261204CENAIDJA010O0000000001 BFS FR DEMOIDJA UN LUMO NIVARI")
    memory = {"lumo nivari": 17}
    invoices = [
        replace(INVOICE, client_id=17),
        replace(OTHER, client_id=18, client_name="Lumo Nivari"),
    ]
    light = classify_transfer(
        **transfer, open_invoices=invoices, recorded_invoices=[], payer_memory=memory
    )
    assert (light.light, light.open_strong, light.suggestion) == (YELLOW, 2, None)
    recorded = classify_transfer(
        **transfer, open_invoices=[], recorded_invoices=invoices, payer_memory=memory
    )
    assert (recorded.light, recorded.recorded_strong) == (RECORDED, 2)
    direct, remembered = recorded.recorded_ranked
    assert (direct.invoice_id, direct.name_score) == (2, 97)
    assert (remembered.invoice_id, remembered.name_score) == (1, 95)
    assert recorded.suggestion == direct and direct.confidence > remembered.confidence


def test_remembered_clients_own_name_keeps_its_name_reason():
    inv = replace(INVOICE, client_id=17, client_name="PT Example Base")
    (candidate,) = rank_candidates(**_transfer(), open_invoices=[inv], payer_memory=MEMORY)
    assert candidate.reasons == ["exact amount match", "payer name ~ client (97%)"]


def test_shared_gateway_invoice_prefix_keeps_equal_amounts_to_choose():
    envelope = "20261204CENAIDJA010O0000000001 "
    prefix = "BFS FR DEMOIDJA UN INV-202606-012"
    rows = [(51, "INV-202606-01231 "), (52, "INV-202606-01232 ")]
    memory = build_payer_memory([(tx, envelope + ref + prefix, 17) for tx, ref in rows])
    light = classify_transfer(
        **_transfer(envelope + prefix),
        open_invoices=[replace(INVOICE, client_id=17), replace(OTHER, client_id=18)],
        recorded_invoices=[],
        payer_memory=memory,
    )
    assert (light.light, light.open_candidates, light.open_strong, light.suggestion) == (
        YELLOW,
        2,
        0,
        None,
    )


def test_memory_respects_the_date_window_and_the_amount_gate():
    old = replace(INVOICE, client_id=17, generated_at=DAY - timedelta(days=61))
    too_large = replace(INVOICE, client_id=17, amount_idr=100_000_000)
    args = {**_transfer(), "open_invoices": [old, too_large], "payer_memory": MEMORY}
    (candidate,) = rank_candidates(**args)
    assert candidate.name_score == 95 and candidate.confidence == 0.469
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
