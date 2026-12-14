"""Budget continuations, timing and commercial scope."""

import pytest

from backend.services.rag.agentic.fast_answer_pricing import price_category


def history(previous):
    return [{"role": "user", "content": previous}, {"role": "assistant", "content": "OK."}]


@pytest.mark.parametrize(
    ("prior", "question", "expected"),
    [
        ("I need my company documents translated.", "What should I set aside for that?", None),
        ("I need to register my company car.", "What should I set aside for that?", None),
        ("I found a company that does my bookkeeping.", "What should I set aside for that?", None),
        ("I need a company that issues receipts.", "What should I set aside for that?", None),
        ("Our company paid its staff.", "What should I set aside for that?", None),
        ("", "How should I account for the payment towards receipt number 12345?", None),
        ("PT PMA", "How should I account for a payment plan documented by a receipt?", None),
        (
            "",
            "How do I record a payment towards an invoice from receipt 12345 in our ledger?",
            None,
        ),
        ("", "How do I reconcile a payment plan with my receipts?", None),
        ("", "Can I book a payment plan for a KITAS and get my receipt?", "kitas"),
        ("Investor KITAS", "We're planning a holiday, what should we set aside for that?", None),
        ("Investor KITAS", "When will it be ready, and what would you charge for it?", "all"),
        ("", "Could you give me a quote for setting up a company?", "business_setup"),
        ("", "Could you send a quote for setting up a company website?", None),
        ("", "Could you give me a quote for company formation?", "business_setup"),
        ("Investor KITAS", "Yang tadi kita bahas, kena berapa pekan?", None),
        ("PT PMA", "Urusan tadi habis berapa pekan?", None),
        ("Investor KITAS", "Yang tadi kita bahas, kena berapa lamanya?", None),
        ("Investor KITAS", "Proses tadi kena berapa bln?", None),
        ("Investor KITAS", "Proses tadi kena berapa thn?", None),
        ("Investor KITAS", "Yang tadi kita bahas, kena berapa kuartal?", None),
        ("Investor KITAS", "What if my sponsor is paying for it?", None),
        ("Investor KITAS", "What if my employer is paying for that?", None),
        (
            "My employer is a company registered in Jakarta.",
            "What should I set aside for that?",
            None,
        ),
        ("Our company sent me a form.", "What should I set aside for that?", None),
        ("Our company launched a new website.", "How much should we set aside for that?", "all"),
        ("Our company starts a new project.", "What should I set aside for that?", None),
        (
            "I need help with company formation.",
            "How much should we set aside for that?",
            "business_setup",
        ),
        (
            "Saya butuh pendirian perusahaan.",
            "Yang tadi kita bahas, kena berapa ya?",
            "business_setup",
        ),
        ("I work for a company.", "What should I set aside for that?", None),
        ("I need a company in Bali.", "What would that set me back?", "business_setup"),
        (
            "Saya butuh perusahaan di Bali.",
            "Kira-kira siapkan anggaran berapa ya?",
            "business_setup",
        ),
        ("Quanto costa una società in Indonesia?", "Quanto mi verrebbe?", "business_setup"),
        ("I would like to open up a company.", "What should I budget for that?", "business_setup"),
        ("Investor KITAS", "Yang tadi kita bahas, kira-kira kena berapa bulan?", None),
        ("Investor KITAS", "Yang tadi kita bahas, kira-kira kena berapa tahun?", None),
        ("Investor KITAS", "Yang tadi kita bahas, kena berapa menit?", None),
        ("PT PMA", "Urusan tadi habis berapa jam?", None),
        ("PT PMA", "What should I set aside for that in hours?", None),
        ("PT PMA", "How much is that service and how long does it take?", "all"),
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
    "unit", ["detik", "menit", "jam", "hari", "minggu", "bulan", "tahun", "orang", "kali"]
)
def test_time_and_count_are_not_cost(unit):
    assert (
        price_category(f"Yang tadi kita bahas, kena berapa {unit}?", history("Investor KITAS"))
        is None
    )
