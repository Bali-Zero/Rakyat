"""Context and object boundaries for short catalogue lookups."""

import pytest

from backend.services.rag.agentic.fast_answer import _resolve_kbli_codes
from backend.services.rag.agentic.fast_answer_pricing import price_category


def history(previous):
    return [{"role": "user", "content": previous}, {"role": "assistant", "content": "OK."}]


@pytest.mark.parametrize(
    ("prior", "question", "expected"),
    [
        ("Setting up a company in Bali.", "What would that set me back?", "business_setup"),
        ("I want to start a company in Bali.", "What would that set me back?", "business_setup"),
        ("Can I register a company?", "How much should I set aside for that?", "business_setup"),
        ("Sto avviando una società.", "Quanto verrebbe?", "business_setup"),
        (
            "Saya mau buka perusahaan di Bali.",
            "Kira-kira siapkan anggaran berapa ya?",
            "business_setup",
        ),
        ("Saya ingin bikin perusahaan.", "Kira-kira siapkan anggaran berapa ya?", "business_setup"),
        ("", "Can I log in and make the payment for my KITAS and get a receipt?", "kitas"),
        (
            "",
            "Before I enter Indonesia, can I make the payment for my KITAS and get a receipt?",
            "kitas",
        ),
        ("", "Can I put my payment toward my KITAS and get a receipt?", "kitas"),
        ("", "How should I log the payment from receipt 12345 in the ledger?", None),
        ("Investor KITAS", "My employer is paying for it", None),
        ("PT PMA", "I am already paying for that", None),
        ("Investor KITAS", "Our sponsor is paying for it", None),
        ("Investor KITAS", "Who is in charge to handle it for me", None),
        ("Investor KITAS", "Who is in charge of that application we discussed", None),
        ("PT PMA", "The notary charged me for that", None),
        ("", "What is your service quote for company setup?", "business_setup"),
        ("", "What is the service quote for setting up a company?", "business_setup"),
        ("", "What would be your service quote for a company in Bali?", "business_setup"),
        ("", "What is your service quote for a perusahaan?", "business_setup"),
        ("", "Can I put a payment down on my KITAS and get a receipt?", "kitas"),
        ("My company is open on Sunday.", "What should I put aside for that?", None),
        (
            "Setting up a PT PMA, can you translate my documents?",
            "What should I set aside for that?",
            None,
        ),
        (
            "Sto avviando una PT PMA e vi affido la traduzione dei documenti.",
            "Che budget dovrei mettere in conto?",
            None,
        ),
        ("PT PMA", "What should I put aside to get that sorted? Thank you.", "business_setup"),
        ("PT PMA", "How much should we set aside for the whole thing?", "business_setup"),
        ("Investor KITAS", "What would you charge for what we just talked about?", "kitas"),
        ("Investor KITAS", "What are we looking at cost-wise for that?", "kitas"),
        ("Investor KITAS", "How much would you charge for a new laptop?", "all"),
        ("PT PMA", "How much should I set aside for my holiday?", "all"),
        ("PT PMA", "I don't want to know what I should set aside for that.", None),
        ("Ho visto la villa.", "Quanto verrebbe?", None),
        ("Our company needs a printer.", "What should I budget for that?", None),
        (
            "Sto aprendo una PT PMA.",
            "Quanto mi conviene mettere da parte per sistemare tutto?",
            "business_setup",
        ),
        ("Investor KITAS", "Quanto mi viene quello di cui parlavamo?", "kitas"),
        ("PT PMA", "Quanto dovrei mettere da parte per la bicicletta?", None),
        ("PT PMA", "Quanto ci vuole per completare la pratica?", None),
        ("Investor KITAS", "Yang tadi kita bahas, kira-kira kena berapa ya?", "kitas"),
        ("PT PMA", "Perlu nyiapin duit berapa biar urusan tadi beres?", "business_setup"),
        ("PT PMA", "Kalau yang tadi, berapa dana yang perlu saya siapkan?", "business_setup"),
        ("PT PMA", "Yang tadi perlu waktu berapa hari?", None),
        ("KITAS", "How do I enter the payment for receipt 12345 in my ledger?", None),
        ("", "Can I book a payment plan for my KITAS and get a receipt?", "kitas"),
        ("", "Could you give me a quote for setting up a PT PMA?", "business_setup"),
        ("PT PMA", "Can you quote us for an investor KITAS?", "kitas"),
        ("", "I received a quote for a PT PMA.", None),
        ("", "Can you send a quote for a coffee machine to our company?", None),
        ("", "What is the government fee for a KITAS?", None),
        ("PT PMA", "What sort of budget should I set aside to get that done?", "business_setup"),
        ("PT PMA", "I need two days to finish, what should I set aside for that?", None),
        ("KITAS", "What would the fees be for what we discussed? Thanks.", "kitas"),
        ("PT PMA and a KITAS", "What should we put aside for that?", None),
    ],
)
def test_budget_scope(prior, question, expected):
    got = price_category(question, history(prior))
    assert got == expected


@pytest.mark.parametrize(
    ("question", "codes"),
    [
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
