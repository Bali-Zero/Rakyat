"""Scope five-digit entries to their own document or form field."""

import pytest

from backend.services.rag.agentic.fast_answer import _resolve_kbli_codes


@pytest.mark.parametrize(
    ("question", "codes"),
    [
        ("Is KBLI 56101 the same as my invoice code, number 56303?", ["56101", "56303"]),
        ("Is KBLI 56101 the same as the one on my invoice, number 56303?", ["56101", "56303"]),
        ("Il KBLI 56101 è uguale al codice della fattura, numero 56303?", ["56101", "56303"]),
        ("KBLI 56101 sama dengan kode faktur saya, nomor 56303?", ["56101", "56303"]),
        ("Can I open 56101 in the postal code of Ubud?", ["56101"]),
        ("Can I open 56101 in a postal code outside Denpasar?", ["56101"]),
        ("What is KBLI 56101 compared to invoice ref. 56303?", ["56101", "56303"]),
        ("I use KBLI 56101. My invoice number is 12345.", ["56101"]),
        ("Can I open 56101 in our postal code?", ["56101"]),
        ("Can I run 56101 in Ubud's postal code?", ["56101"]),
        ("Is KBLI 56101 the same as the code on my invoice, number 56303?", ["56101", "56303"]),
        ("KBLI 56101 dan kode di faktur saya, nomor 56303, sama?", ["56101", "56303"]),
        ("Indicate 12345 in our postal code field.", []),
        ("Enter 12345 in the school's postal code box.", []),
        ("Enter 12345 straight into the postal code box?", []),
        ("Apa KBLI untuk nomor faktur saya 12345?", []),
        ("Apa KBLI untuk nomor kuitansi saya 12345?", []),
        ("Can I use 56101 for my warung, and what do I put in the postal code field?", ["56101"]),
        ("Can I use 56101 for a shop and also enter the zip code field?", ["56101"]),
        ("KBLI on receipt ref. 56101?", ["56101"]),
        ("Check KBLI 56101, invoice ref. 12345.", ["56101"]),
        ("How do I file invoice ref. 12345?", []),
        ("KBLI di faktur saya, nomor 56101, kegiatan apa?", ["56101"]),
        ("Qual è il KBLI riportato sulla ricevuta, numero 56101?", ["56101"]),
        ("Which KBLI is printed on my invoice, number 56101?", ["56101"]),
        ("What is the KBLI on my invoice, number 56101?", ["56101"]),
        ("The KBLI on the receipt, ref 56101, is it allowed for PMA?", ["56101"]),
        ("Faktur lain 56101 itu KBLI apa?", ["56101"]),
        ("The KBLI on my separate invoice, number 56101", ["56101"]),
        ("Nomor faktur 12345 untuk kegiatan 56101", ["56101"]),
        ("Fattura non pertinente: 12345. Denominazione del KBLI 56101?", ["56101"]),
        ("Nomor invoice lain: 12345. Judul KBLI 56303?", ["56303"]),
        ("Numero fattura (non c'entra): 12345. Poi KBLI 56101 e KBLI 56303", ["56101", "56303"]),
        ("Can I open 56101 in the postal code area of Ubud?", ["56101"]),
        ("Do I enter 12345 into the box marked Postal Code?", []),
        ("Can I enter 12345 in the form’s postal code box?", []),
        ("Kolom formulirnya bertuliskan kode pos, 12345 dimasukkan di sana?", []),
        ("KBLI 56101 in the postal code field?", ["56101"]),
        ("Is 56101 a KBLI or a postal code?", ["56101"]),
        ("I chose KBLI 56101 for my shop, invoice reference 12345.", ["56101"]),
        ("Invoice for supplies, reference 12345", []),
        ("How should I put 12345 in the school's postal code field?", []),
        ("Nel modulo cosa scrivo nel campo del CAP, 12345?", []),
        ("I lost the invoice. Is 56101 the right classification?", ["56101"]),
    ],
)
def test_numeric_context(question, codes):
    assert _resolve_kbli_codes(question, []) == codes
